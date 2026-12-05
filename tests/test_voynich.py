import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from voynich import BASIC_GLYPHS, Research
from voynich.build import SCHEMA, _store_edition
from voynich.ivtff import read_ivtff, tokenize
from voynich.sources import EDITIONS


EVA_FIXTURE = b"""#=IVTFF Eva- 2.0 M 5
<f1r> <! $L=A $H=1>
<f1r.1,@P0> <%>qokedy.daiin.chey.daiin<->ol.chedy<$>
<f1r.2,+P0> daiin.?ain.o[l:r]<! note>
<f1v> <! $L=B $H=@>
<f1v.1,@P0> <@H=2>ol.daiin.chedy.daiin.ol
<f1v.2,+P0> qokedy.daiin.chey
<f2r>
<f2r.1,@P0> ar.daiin.chedy.ar
"""


class FormatTests(unittest.TestCase):
    def test_inline_controls_and_extended_eva(self):
        tokens = tokenize("<%>do[l:r].{c@132;h}y<->dai,in.ol<! layout >.ch??<$>", "eva", "Eva-")
        self.assertEqual([token.text for token in tokens], ["dol", "c@132;hy", "daiin", "ol", "ch??"])
        self.assertEqual(tokens[1].glyphs, ("{c@132;h}", "y"))
        self.assertEqual(tokens[1].characters, ("c", "@132;", "h", "y"))
        self.assertEqual([token.certain for token in tokens], [False, True, False, True, False])
        self.assertTrue(tokens[2].break_before)
        self.assertFalse(tokens[4].readable)

    def test_literal_punctuation_depends_on_alphabet_and_edition(self):
        v101 = tokenize("!o.#c", "v101", "v101")
        legacy = tokenize("ch!e%dy", "eva", "Eva-", legacy=True)
        self.assertEqual([token.glyphs for token in v101], [("!", "o"), ("#", "c")])
        self.assertEqual(legacy[0].glyphs, ("ch", "e", "d", "y"))

    def test_sta_and_analytical_codes_are_atomic(self):
        sta = tokenize("B1A3G1.A1Z1", "sta", "STA1")
        aaa = tokenize("o0i0~i0:b0.z0o0", "aaa", "aaa-")
        self.assertEqual(sta[0].glyphs, ("B1", "A3", "G1"))
        self.assertEqual(aaa[0].glyphs, ("o0", "i0~i0:b0"))
        self.assertEqual(aaa[0].characters, ("o0", "i0", "i0", "b0"))
        self.assertFalse(sta[1].readable)
        self.assertFalse(aaa[1].readable)

    def test_page_metadata_and_continuation(self):
        data = b"#=IVTFF Eva- 2.0 M\n<f1r> <! $H=@>\n<f1r.1,@P0> <@H=1>daiin. /\n/ chey\n"
        locus = read_ivtff(data, "Eva-")[0]
        self.assertEqual((locus.raw, locus.metadata), ("<@H=1>daiin.chey", {"H": "1"}))
        with self.assertRaisesRegex(ValueError, "missing page header"):
            read_ivtff(data.replace(b"<f1r>", b"<f4r>"), "Eva-")


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.research = Research(Path(self.directory.name))
        edition = next(source for source in EDITIONS if source.id == "ZL3b" and source.default)
        with closing(sqlite3.connect(Path(self.directory.name) / "eva.sqlite3")) as db, db:
            db.executescript(SCHEMA)
            _store_edition(db, edition, EVA_FIXTURE, read_ivtff(EVA_FIXTURE, "Eva-"))

    def test_basic_parser_separates_attestation_from_notation(self):
        matches = self.research.parse("DAIIN. Ckhy qog")
        self.assertTrue(matches["valid"])
        self.assertEqual(matches["canonical"], "daiin ckhy qog")
        self.assertTrue(matches["words"][0]["known"])
        self.assertEqual(matches["words"][1]["glyphs"], ["ckh", "y"])
        self.assertFalse(matches["words"][2]["known"])
        self.assertIn("'", BASIC_GLYPHS)
        self.assertTrue(self.research.parse("o'y")["valid"])
        invalid = self.research.parse("daiin word ch?")
        self.assertFalse(invalid["valid"])
        self.assertEqual([error["position"] for error in invalid["errors"]], [6, 11])

    def test_generator_evidence_cites_exact_token_positions(self):
        result = self.research.context("daiin", exclude="f1r", before=4, after=4, seed=11)
        self.assertEqual(result, self.research.context("daiin", exclude="f1r", before=4, after=4, seed=11))
        self.assertEqual(result["generated"], result["parse"]["canonical"])
        self.assertTrue(all(word["known"] for word in result["parse"]["words"]))
        self.assertTrue(result["trace"])
        for step in result["trace"]:
            evidence = step["selected_evidence"]
            self.assertIn(evidence["folio"], step["folios"])
            self.assertNotIn("f1r", step["folios"])
            expected = [step["to"], step["from"]] if step["direction"] == "left" else [step["from"], step["to"]]
            with closing(self.research._open("eva")) as db:
                rows = db.execute(
                    """SELECT w.word FROM word_occurrences w JOIN loci l ON w.locus_id = l.id
                       WHERE l.locus = ? AND w.position IN (?, ?) ORDER BY w.position""",
                    (evidence["locus"], evidence["position"], evidence["position"] + 1),
                )
                self.assertEqual([row[0] for row in rows], expected)

    def test_context_respects_drawings_and_uncertain_words(self):
        context = self.research.context("daiin", before=0, after=0)
        common = {choice["word"]: choice for choice in context["right"]}
        self.assertEqual(common["ol"]["count"], 1)
        self.assertEqual(common["ol"]["folios"], ["f1v"])
        self.assertEqual(common["chey"]["folios"], ["f1r", "f1v"])
        self.assertGreater(len(context["left"]), 0)

    def test_rankings_and_occurrences_agree(self):
        words = self.research.rankings(kind="words", query="dai")
        self.assertEqual(words["rows"], [{"rank": 1, "value": "daiin", "count": 7}])
        occurrences = self.research.occurrences("daiin", limit=2)
        self.assertEqual(occurrences["total"], 7)
        self.assertEqual(len(occurrences["rows"]), 2)
        self.assertEqual(occurrences["rows"][0]["locus"], "f1r.1,@P0")
        self.assertEqual(self.research.rankings(kind="glyphs", query="@130;")["rows"][0]["count"], 0)

    def test_occurrence_exposes_raw_text_and_preferred_reading(self):
        occurrences = self.research.occurrences("daiin", limit=5)
        row = next(item for item in occurrences["rows"] if item["locus"] == "f1r.2,+P0")
        self.assertEqual(row["text"], "daiin.?ain.o[l:r]<! note>")
        self.assertEqual(row["reading"], "daiin ?ain ol")


if __name__ == "__main__":
    unittest.main()
