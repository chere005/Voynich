import json
import math
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path

from voynich import robustness
from voynich.build import SCHEMA
from voynich.ivtff import tokenize
from voynich.robustness import (REFERENCE_EDITIONS, adjacent, binomial_tvd, compute, conditional_entropy, jsd,
                                pair_counts, repeated_share)

REPORT = Path(__file__).resolve().parent.parent / "data" / "robustness.json"


class TokenizerFlagTests(unittest.TestCase):
    def test_comma_is_a_boundary_only_when_asked(self):
        raw = "dai,in.o[l,r:x].ch"
        joined = tokenize(raw, "eva", "Eva-")
        split = tokenize(raw, "eva", "Eva-", split_uncertain=True)
        self.assertEqual([t.text for t in joined], ["daiin", "olr", "ch"])
        self.assertEqual([t.text for t in split], ["dai", "in", "ol", "r", "ch"])
        self.assertEqual(joined, tokenize(raw, "eva", "Eva-", split_uncertain=False))
        self.assertEqual([t.certain for t in split], [False, False, False, False, True])


class StatisticTests(unittest.TestCase):
    def test_conditional_entropy(self):
        # streams "# a b #" and "# a c #" give six pairs: #a twice, ab, b#, ac, c#
        pairs = pair_counts([["#", "a", "b", "#"], ["#", "a", "c", "#"]])
        self.assertEqual(sum(pairs.values()), 6)
        # H(pairs): #a 2/6, others 1/6 each (ab, b#, ac, c#) -> -(1/3)log2(1/3) - 4(1/6)log2(1/6)
        h_pairs = -(1 / 3) * math.log2(1 / 3) - 4 * (1 / 6) * math.log2(1 / 6)
        # first elements: # x2, a x2, b x1, c x1 -> 2*(1/3)log + 2*(1/6)log
        h_first = -2 * (1 / 3) * math.log2(1 / 3) - 2 * (1 / 6) * math.log2(1 / 6)
        self.assertAlmostEqual(conditional_entropy(pairs), h_pairs - h_first)
        self.assertAlmostEqual(conditional_entropy(pairs), 2 / 6)  # only "a" splits: 2/6 of mass, 1 bit
        self.assertIsNone(conditional_entropy(Counter()))

    def test_adjacent_expectation(self):
        result = adjacent([["a", "a", "b"]])
        self.assertEqual((result["pairs"], result["identical"]), (2, 1))
        self.assertAlmostEqual(result["expected"], 2 / 3)  # a: 2*1/3
        self.assertAlmostEqual(result["ratio"], 1.5)
        self.assertIsNone(adjacent([["a"], ["b", "c"]])["ratio"])

    def test_repeated_share(self):
        share, windows = repeated_share([["a", "b", "a", "b", "c"]], 2)
        self.assertEqual(windows, 4)  # ab, ba, ab, bc -> the two ab windows repeat
        self.assertAlmostEqual(share, 2 / 4)
        self.assertEqual(repeated_share([["a"]], 2), (None, 0))

    def test_jensen_shannon(self):
        self.assertAlmostEqual(jsd(Counter(a=3, b=1), Counter(a=6, b=2)), 0.0)
        self.assertAlmostEqual(jsd(Counter(a=5), Counter(b=2)), 1.0)

    def test_binomial_fit(self):
        self.assertIsNone(binomial_tvd([1, 1, 5, 5]))  # variance 4 >= mean - 1 = 2
        self.assertIsNone(binomial_tvd([3, 3, 3]))  # zero variance
        # lengths-1 = 0,1,1,2: mean 1, variance 0.5 -> n = round(1 / 0.5) = 2, p = 0.5 -> pmf .25 .5 .25 (exact fit)
        self.assertAlmostEqual(binomial_tvd([1, 2, 2, 3]), 0.0)


def _fixture(directory):
    def make(alphabet, editions):
        with closing(sqlite3.connect(directory / f"{alphabet}.sqlite3")) as db:
            db.executescript(SCHEMA)
            for edition, header, rows in editions:
                db.execute("INSERT INTO editions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (edition, edition, "", "", "sha-" + edition, header, 1, len(rows),
                            0, 100, 0, 0, 0, 0, "", 0))
                for number, (folio, locus, raw, meta) in enumerate(rows):
                    db.execute("INSERT INTO loci(edition, folio, locus, transcriber, source_line, raw, metadata)"
                               " VALUES (?,?,?,?,?,?,?)", (edition, folio, locus, None, number, raw, json.dumps(meta)))
            db.commit()

    words = ["daiin", "chedy", "ol", "qokedy", "shol", "ar", "daiin", "ol,chedy", "?ain", "okal"]
    rows = []
    for page in range(1, 13):
        meta = {"L": "AB"[page % 2], "I": "BTS"[page % 3]}
        for line in range(1, 4):
            raw = ".".join(words[(page + line + i) % len(words)] for i in range(7))
            rows.append((f"f{page}r", f"f{page}r.{line},@P0", raw, meta))
        rows.append((f"f{page}r", f"f{page}r.4,&L0", "ol.daiin", meta))
    sta = [(f, k, ".".join("B1A3G1,A2Z1 A1B2 C1".split()[(i + n) % 3] for i in range(5)), m)
           for n, (f, k, _, m) in enumerate(rows)]
    make("eva", [("LSI0d-H", "Eva-", rows), ("ZL3b", "Eva-", rows[:40]), ("XX9", "Eva-", rows[:8])])
    make("sta", [(edition, "STA1", sta) for edition in REFERENCE_EDITIONS])


class FixtureTests(unittest.TestCase):
    def test_end_to_end_is_deterministic_and_worker_independent(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            _fixture(directory)
            args = dict(min_words=1, shuffles=3, permutations=5, strict_families=False)
            first = compute(directory, workers=1, **args)
            self.assertEqual(first, compute(directory, workers=1, **args))
            self.assertEqual(first, compute(directory, workers=2, **args))
            self.assertEqual(len(first["cells"]), (3 + 7) * 3 * 2)
            self.assertEqual(set(first["scopes"]), {"all", "shared", "rk_b"})
            self.assertEqual(first["scopes"]["shared"]["loci"], 48)
            self.assertEqual([c["scope"] for c in first["cells"][:6]],
                             ["all", "all", "shared", "shared", "rk_b", "rk_b"])
            joined, split = first["cells"][0], first["cells"][1]
            self.assertEqual((joined["spacing"], split["spacing"]), ("joined", "split"))
            self.assertGreater(split["measures"]["zipf"]["groups"], joined["measures"]["zipf"]["groups"])
            with self.assertRaises(ValueError):
                compute(directory, min_words=1, shuffles=1, permutations=1)
            self.assertEqual(len(first["summary"]), len(robustness.HEADLINES))

    def test_merged_alphabet_cells_come_from_the_confusion_report(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            _fixture(directory)
            (directory / "confusion.json").write_text(json.dumps({"merged": {"map": {"B2": "A1"}}}), encoding="utf-8")
            report = compute(directory, min_words=1, shuffles=2, permutations=3, strict_families=False, workers=2)
            self.assertEqual(len(report["cells"]), (3 + 7 + 7) * 3 * 2)
            self.assertEqual(report["method"]["merged_sta"], {"B2": "A1"})
            cells = {(c["alphabet"], c["edition"], c["scope"], c["spacing"]): c for c in report["cells"]}
            plain = cells["sta", "ZL3b", "all", "joined"]["measures"]["entropy"]["symbols_glyphs"]
            merged = cells[robustness.MERGED, "ZL3b", "all", "joined"]
            self.assertEqual(merged["measures"]["entropy"]["symbols_glyphs"], plain - 1)
            self.assertEqual(merged["family"], "ZL")
            self.assertTrue(merged["label"].endswith("merged STA"))
            self.assertIsNotNone(report["summary"][0]["transcribers_merged"])


class CommittedReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text(encoding="utf-8"))
        cls.cells = {(c["alphabet"], c["edition"], c["scope"], c["spacing"]): c["measures"]
                     for c in cls.report["cells"]}

    def test_shape(self):
        self.assertEqual(len(self.report["cells"]), 204)
        self.assertEqual(len({(a, e) for a, e, _, _ in self.cells}), 34)
        self.assertEqual(sum(1 for a, _, _, _ in self.cells if a == robustness.MERGED), 42)
        self.assertEqual(self.report["scopes"]["shared"]["loci"], 2185)
        self.assertEqual(self.report["scopes"]["rk_b"]["folios"], 43)

    def test_published_counts(self):
        zipf = lambda *key: self.cells[key]["zipf"]
        self.assertEqual(zipf("eva", "ZL3b", "all", "joined")["groups"], 36278)
        self.assertEqual(zipf("eva", "ZL3b", "all", "joined")["tokens"], 36128)
        self.assertEqual(zipf("eva", "ZL3b", "all", "joined")["types"], 9297)
        self.assertEqual(zipf("eva", "ZL3b", "all", "split")["groups"], 39026)
        self.assertEqual(zipf("slot", "Slot1.5-c", "all", "split")["tokens"], 31317)
        self.assertEqual(zipf("slot", "Slot1.5-c", "all", "split")["types"], 5105)
        self.assertEqual(zipf("eva", "LSI0d-H", "all", "joined")["groups"], 37919)
        rk = zipf("eva", "LSI0d-H", "rk_b", "joined")
        self.assertEqual((rk["groups"], rk["group_types"], round(rk["group_entropy"], 3)), (17597, 3924, 9.666))


if __name__ == "__main__":
    unittest.main()
