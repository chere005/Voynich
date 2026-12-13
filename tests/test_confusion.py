import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from itertools import combinations
from pathlib import Path

from voynich import confusion
from voynich.build import SCHEMA
from voynich.confusion import align, compute, dependent, kappa, merge, minority, segments, sequence
from voynich.robustness import REFERENCE_EDITIONS

DATA = Path(__file__).resolve().parent.parent / "data"


class SequenceTests(unittest.TestCase):
    def test_controls_alternatives_and_spaces(self):
        self.assertEqual(sequence("<%>A1[B1:B2]C1,A3.<->Q1<!note>K1<$>"),
                         ("A1", "B1", "C1", ",", "A3", ".", "Q1", "K1"))
        self.assertEqual(sequence("A1.,B1,,C1<~>.D1."), ("A1", ".", "B1", ",", "C1", ".", "D1"))
        self.assertEqual(sequence(",A1 B1."), ("A1", "B1"))
        self.assertEqual(sequence("[U2:A1Q2A1]Z1"), ("U2", "Z1"))
        with self.assertRaises(ValueError):
            sequence("A1b")


class AlignmentTests(unittest.TestCase):
    def test_substitution_before_gap(self):
        self.assertEqual(align(("A", "B"), ("C",)), [("A", None), ("B", "C")])
        self.assertEqual(align(("A",), ("A", "A")), [(None, "A"), ("A", "A")])

    def test_gap_in_second_before_gap_in_first(self):
        self.assertEqual(align(tuple("ABA"), tuple("BAB")), [(None, "B"), ("A", "A"), ("B", "B"), ("A", None)])

    def test_alignment_is_an_edit_script(self):
        for x, y in [("", "AB"), ("AB", ""), ("ABCA", "ACBA"), ("A.B,C", "AB.C"), ("ABAB", "BABA")]:
            columns = align(tuple(x), tuple(y))
            self.assertEqual("".join(a for a, _ in columns if a), x)
            self.assertEqual("".join(b for _, b in columns if b), y)
            self.assertTrue(all(a or b for a, b in columns))

    def test_segments_split_where_both_have_a_space(self):
        columns = align(tuple("AB.CD,E"), tuple("AB.CDE"))
        self.assertEqual(segments(columns), [(("A", "B"), ("A", "B")), (("C", "D", ",", "E"), ("C", "D", "E"))])


class StatisticTests(unittest.TestCase):
    def test_kappa(self):
        self.assertEqual(kappa(10, 10, 0), 1)
        self.assertEqual(kappa(0, 0, 10), -1)
        self.assertIsNone(kappa(5, 0, 0))
        self.assertIsNone(kappa(0, 0, 0))
        # N = 60, s = 0.1, p = 114/120 = 0.95, 2p(1-p) = 0.095
        self.assertAlmostEqual(kappa(54, 0, 6), 1 - 0.1 / 0.095)
        # Independent choices at equal rates: C(a,a) = C(b,b) = C(a,b)/2 gives zero.
        self.assertAlmostEqual(kappa(25, 25, 50), 0)
        self.assertEqual(minority(54, 0, 6), 6)
        self.assertEqual(minority(3, 40, 7), 13)

    def test_groups_never_hold_a_reliable_distinction(self):
        weight = {"A1": 50, "A3": 30, "Aa": 2, "B1": 40, "Bb": 1, "C1": 5}
        measured = [(0.9, "A1", "A3"), (-0.01, "A3", "Aa"), (-0.02, "A1", "Aa"), (0.1, "B1", "Bb")]
        groups, weak, apart = merge(sorted(weight), measured, 0.2, weight)
        # A1/Aa is weaker, so Aa joins A1 first; A3/Aa would then put the reliable A1/A3 in one group.
        self.assertEqual(groups, [["A1", "Aa"], ["B1", "Bb"], ["A3"], ["C1"]])
        self.assertEqual((weak, apart), (3, [["A3", "Aa"]]))
        # At 0.95 the A1/A3 distinction is weak too, and nothing blocks the chain.
        groups, weak, apart = merge(sorted(weight), measured, 0.95, weight)
        self.assertEqual((groups[0], weak, apart), (["A1", "A3", "Aa"], 4, []))

    def test_unmeasured_pairs_neither_join_nor_block(self):
        weight = {"L1": 9, "La": 1, "Lb": 1}
        groups, _, apart = merge(sorted(weight), [(-0.1, "L1", "La"), (-0.1, "L1", "Lb")], 0.0, weight)
        self.assertEqual((groups, apart), ([["L1", "La", "Lb"]], []))

    def test_ties_are_taken_in_glyph_order(self):
        weight = {"A1": 3, "A2": 2, "A3": 1}
        measured = [(-0.1, "A2", "A3"), (-0.1, "A1", "A3"), (0.5, "A1", "A2")]
        groups, _, apart = merge(sorted(weight), measured, 0.2, weight)
        self.assertEqual((groups, apart), ([["A1", "A3"], ["A2"]], [["A2", "A3"]]))

    def test_dependent_pairs(self):
        self.assertTrue(dependent("IT2a", "VT0e") and dependent("ZL3b", "RF1b") and dependent("RF1b", "FG2a"))
        self.assertIsNone(dependent("ZL3b", "GC2a-0"))
        self.assertIsNone(dependent("IT2a", "GC2a-0"))


def _fixture(directory, lines):
    with closing(sqlite3.connect(directory / "sta.sqlite3")) as db:
        db.executescript(SCHEMA)
        for edition in REFERENCE_EDITIONS:
            rows = lines[edition]
            db.execute("INSERT INTO editions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (edition, edition, "", "", "sha-" + edition, "STA1", 1, len(rows), 0, 1, 0, 0, 0, 0, "", 0))
            for number, (locus, raw) in enumerate(rows):
                db.execute("INSERT INTO loci(edition, folio, locus, transcriber, source_line, raw, metadata)"
                           " VALUES (?,?,?,?,?,?,?)", (edition, locus.split(".")[0], locus, None, number, raw, "{}"))
        db.commit()


def _lines():
    lines = {}
    for edition in REFERENCE_EDITIONS:
        lines[edition] = [("f1r.1,@P0", "<%>A3B1.C1" if edition == "GC2a-0" else "<%>A1B1.C1"),
                          ("f1r.2,+P0", "D1A1E1" if edition == "FG2a" else "D1A1.E1"),
                          ("f1r.3,+P0", "B1C1.A1" if edition == "ZL3b" else "B1C1,A1<$>")]
    lines["ZL3b"].append(("f2r.1,@P0", "A3"))
    return lines


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        _fixture(self.path, _lines())

    def test_counts_by_hand_and_worker_independence(self):
        args = dict(min_count=1, thresholds=(0.0, 0.5), merge_threshold=0.0)
        report = compute(self.path, workers=1, **args)
        self.assertEqual(report, compute(self.path, workers=2, **args))
        self.assertEqual(report["method"]["lines"], 3)
        self.assertEqual(len(report["pairs"]), 21)
        held = [p for p in report["pairs"] if p["dependent"]]
        self.assertEqual([p["editions"] for p in held],
                         [["ZL3b", "RF1b"], ["RF1b", "IT2a"], ["RF1b", "VT0e"], ["RF1b", "GC2a-0"], ["RF1b", "FG2a"],
                          ["RF1b", "CD2a-0"], ["IT2a", "VT0e"]])
        self.assertEqual(held[-1]["glyph_agreement"], 1)
        self.assertEqual(report["method"]["independent"], ["ZL3b", "IT2a", "VT0e", "GC2a-0", "FG2a", "CD2a-0"])
        (entry,) = [d for d in report["distinctions"] if d["glyphs"] == ["A1", "A3"]]
        # 14 pairs are pooled: the six independent editions less IT2a/VT0e. GC2a-0 reads A3 once against five of
        # them, the other 9 pairs agree on A1 in line 1, and all 14 agree on A1 in lines 2 and 3. The ZL3b line
        # outside the shared set is ignored.
        self.assertEqual((entry["same"], entry["swapped"], entry["minority"]), ([37, 0], 5, 5))
        self.assertAlmostEqual(entry["kappa"], kappa(37, 0, 5), places=6)
        self.assertEqual((entry["writers"], entry["lumped"], entry["split"]["pairs"]), (["GC2a-0"], 5, 0))
        spaces = report["spaces"]
        # FG2a and ZL3b each appear in five pooled pairs.
        self.assertEqual((spaces["same_certain"], spaces["same_uncertain"], spaces["certain_uncertain"],
                          spaces["against_gap"]), (23, 9, 5, 5))
        self.assertEqual(report["merged"]["map"], {"A3": "A1"})
        before, after = report["alphabets"][0]["words_before"], report["alphabets"][0]["words_after"]
        self.assertLess(before, after)
        self.assertEqual(report["glyphs"]["A3"], {"count": 1, "eva": "a", "writers": 1, "sta1r": None})

    def test_rare_distinctions_make_no_edges(self):
        report = compute(self.path, min_count=6, thresholds=(0.0,), merge_threshold=0.0)
        self.assertTrue(all(d["rare"] for d in report["distinctions"]))
        self.assertEqual((report["alphabets"][0]["weak"], report["merged"]["map"]), (0, {}))

    def test_missing_edition_is_an_error(self):
        with closing(sqlite3.connect(self.path / "sta.sqlite3")) as db:
            db.execute("DELETE FROM loci WHERE edition = 'CD2a-0'")
            db.commit()
        with self.assertRaises(ValueError):
            compute(self.path)


class CommittedReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((DATA / "confusion.json").read_text(encoding="utf-8"))

    def test_shape_and_sources(self):
        report = self.report
        self.assertEqual(report["method"]["lines"], 2185)
        self.assertEqual(report["method"]["editions"], list(REFERENCE_EDITIONS))
        self.assertEqual(len(report["pairs"]), 21)
        self.assertEqual([a["threshold"] for a in report["alphabets"]], list(confusion.THRESHOLDS))
        with closing(sqlite3.connect(f"file:{DATA / 'sta.sqlite3'}?mode=ro", uri=True)) as db:
            hashes = dict(db.execute("SELECT id, source_sha256 FROM editions"))
        for edition in report["editions"]:
            self.assertEqual(edition["source_sha256"], hashes[edition["id"]])

    def test_dependent_pairs_are_held_out(self):
        pairs = {tuple(p["editions"]): p for p in self.report["pairs"]}
        self.assertEqual(pairs["IT2a", "VT0e"]["glyph_agreement"], 1)
        self.assertEqual({pair for pair, p in pairs.items() if p["dependent"]},
                         {pair for pair in pairs if "RF1b" in pair} | {("IT2a", "VT0e")})
        self.assertGreater(pairs["RF1b", "GC2a-0"]["variant_agreement"], 5 * pairs["ZL3b", "GC2a-0"]["variant_agreement"])

    def test_pooled_substitutions_and_sta1r_reference(self):
        pooled = [p["substitutions"] for p in self.report["pairs"] if not p["dependent"]]
        self.assertEqual(self.report["substitutions"],
                         {key: sum(p[key] for p in pooled) for key in ("same_family", "other_family")})
        glyphs = self.report["glyphs"]
        self.assertEqual((glyphs["K3"]["sta1r"], glyphs["A1"]["sta1r"], glyphs["Ba"]["sta1r"]), ("K2", None, None))

    def test_kappa_and_merges_follow_from_the_counts(self):
        report = self.report
        for entry in report["distinctions"]:
            same_a, same_b = entry["same"]
            self.assertAlmostEqual(entry["kappa"], kappa(same_a, same_b, entry["swapped"]), places=5)
            self.assertEqual(entry["rare"], minority(same_a, same_b, entry["swapped"]) < report["method"]["min_count"])
        weight = {glyph: item["count"] for glyph, item in report["glyphs"].items()}
        measured = [(d["kappa"], *d["glyphs"]) for d in report["distinctions"] if not d["rare"]]
        kappas = {frozenset(d["glyphs"]): d["kappa"] for d in report["distinctions"] if not d["rare"]}
        for alphabet in report["alphabets"]:
            groups, weak, apart = merge(sorted(weight), measured, alphabet["threshold"], weight)
            self.assertEqual([g for g in groups if len(g) > 1], alphabet["groups"])
            self.assertEqual((len(groups), weak, weak - len(apart), apart),
                             (alphabet["size"], alphabet["weak"], alphabet["merged"], alphabet["apart"]))
            for group in groups:
                for pair in combinations(group, 2):
                    self.assertLess(kappas.get(frozenset(pair), -1), alphabet["threshold"], (pair, alphabet["threshold"]))
            self.assertFalse(any({"A1", "A3"} <= set(group) for group in groups), "o and a share a group")
        merged = next(a for a in report["alphabets"] if a["threshold"] == report["merged"]["threshold"])
        self.assertEqual(report["merged"]["map"], {m: g[0] for g in merged["groups"] for m in g[1:]})

    def test_robustness_report_uses_the_merged_alphabet(self):
        robustness = json.loads((DATA / "robustness.json").read_text(encoding="utf-8"))
        self.assertEqual(robustness["method"]["merged_sta"], self.report["merged"]["map"])


if __name__ == "__main__":
    unittest.main()
