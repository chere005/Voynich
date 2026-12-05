import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from voynich import Research
from voynich.build import SCHEMA
from voynich.conversion import convert, parallel_readings
from voynich.sources import ALPHABETS


class ReversibleConversionTests(unittest.TestCase):
    def test_eva_round_trip_preserves_ligatures_codes_boundaries_and_case(self):
        text = "\tchedy. {q@207;}aiin\nIol,dy?  "
        expected = "\tch·e·d·y. {q@207;}·a·i·i·n\nI·o·l,d·y·?  "
        segmented = convert(text)
        self.assertEqual((segmented["output"], segmented["words"], segmented["glyphs"]), (expected, 4, 15))
        self.assertEqual(convert(expected, "join")["output"], text)

    def test_complete_folio_can_be_round_tripped(self):
        text = "daiin " * 750
        self.assertEqual(convert(convert(text)["output"], "join")["output"], text)

    def test_rejects_invalid_codes_and_inconsistent_segmentation(self):
        for text, mode in [("@300;", "segment"), ("fail[]", "segment"), ("c·h", "join"), ("d··y", "join"),
                           ("daiin", "translate"), ("[a:o]", "eva-cuva")]:
            with self.subTest(text=text, mode=mode), self.assertRaises(ValueError):
                convert(text, mode)

    def test_published_rule_examples(self):
        cases = {
            "eva-cuva": ("iiiin daiin cph chh ol\ntee,teeee.ou\n", "INN DAM PS Sh OL\nTU,TUU.OA\n"),
            "currier-eva": ("8AM.OFAD\n0248 M v\n", "daiin.okan\niiirsqd iin v\n"),
            "fsg-eva": ("DZ4ODAM\nHZ PZ FZ\n", "ckhqokaiin\ncth cph cfh\n"),
            "sta-eva": ("K3DcG1\nA1B2 Q1Y8 Z1\n", "{ee}{q@207;}iin\nol kY8 ?\n"),
            "sta-aaa": ("B1A3G1\nA1B2 Q1Y8 Z1\n", "d0a0i0~i0~i0:b0\no0e0 l2:p1d0 z0\n"),
        }
        for mode, (text, expected) in cases.items():
            with self.subTest(mode=mode):
                self.assertEqual(convert(text, mode)["output"], expected)

    def test_mergers_and_unmapped_fragments_are_distinct(self):
        result = convert("a u @145; {ch}", "eva-cuva")
        self.assertEqual(result["output"], "A A @145; {ch}")
        self.assertEqual(result["unmapped"], [{"value": "@145;", "count": 1}, {"value": "{ch}", "count": 1}])
        self.assertEqual(result["mergers"], [{"output": "A", "inputs": ["a", "u"], "used": 2}])


class ParallelReadingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        for alphabet in ALPHABETS:
            with closing(sqlite3.connect(self.data / f"{alphabet}.sqlite3")) as connection:
                connection.executescript(SCHEMA)
        self.research = Research(self.data)
        self.add_reading("eva", "ZL3b", "f1r.12,+P0", "doiin.ol", ["doiin", "ol"])
        self.add_reading("currier", "CD2a", "f1r.12,+P0", "8OMOE", ["8OMOE"])
        self.add_reading("fsg", "FG2a", "f1r.12,*P0", "DOE", ["DOE"])
        self.add_reading("eva", "LSI0d-C", "f1r.120,+P0", "doiin", ["doiin"], "C")

    def add_reading(self, alphabet, edition, locus, raw, words, profile=""):
        with closing(sqlite3.connect(self.data / f"{alphabet}.sqlite3")) as connection, connection:
            connection.execute("""INSERT INTO editions VALUES (?, ?, ?, ?, '', '', 1, 1, 1, 1, 1, 1, 1, 1, ?, 1)""",
                               (edition, edition, 'https://example.org/source', 'test.txt', profile))
            cursor = connection.execute("INSERT INTO loci VALUES (NULL, ?, 'f1r', ?, ?, 55, ?, '{}')",
                                        (edition, locus, profile or None, raw))
            connection.executemany("INSERT INTO word_occurrences VALUES (?, ?, ?, ?, 1, 1, 0)",
                                   [(cursor.lastrowid, i, word, word) for i, word in enumerate(words)])

    def test_aligns_full_locus_without_assuming_equal_tokens(self):
        result = parallel_readings(self.research, "<f1r.12,+P0>")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["folio"], "f1r")
        self.assertEqual([group["alphabet"] for group in result["groups"]], ["eva", "currier"])
        self.assertEqual(result["groups"][0]["readings"][0]["text"], "doiin ol")
        self.assertEqual(result["groups"][0]["readings"][0]["raw"], "doiin.ol")
        self.assertEqual(result["groups"][1]["readings"][0]["text"], "8OMOE")

    def test_short_locus_reports_distinct_classifications(self):
        result = parallel_readings(self.research, "f1r.12")
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["groups"][2]["readings"][0]["locus"], "f1r.12,*P0")
        self.assertEqual(result["groups"][2]["readings"][0]["source_line"], 55)

    def test_invalid_or_missing_locus_is_reported(self):
        for locus in ("f1r.14", "f1r.%", "f1r.12' OR 1=1"):
            with self.subTest(locus=locus), self.assertRaises(ValueError):
                parallel_readings(self.research, locus)
