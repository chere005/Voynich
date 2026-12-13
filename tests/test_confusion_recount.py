"""Recount the glyph confusion report from the archived STA files with a separate parser and aligner.

Nothing here imports the project's reader, database or alignment, so an error in any of them shows up as a mismatch.
"""

import json
import re
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "EXTERNALRESEARCH/corpora/ivtff"
REPORT = ROOT / "data/confusion.json"
FILES = {"ZL3b": "ZL3b.txt", "RF1b": "RF1b.txt", "IT2a": "IT2a.txt", "VT0e": "VT0e.txt",
         "GC2a-0": "GC2a_0.txt", "FG2a": "FG2a.txt", "CD2a-0": "CD2a_0.txt"}
UNKNOWN = {"?", "Z1", "Z5", "z0"}
GAP = "-"


def _read(name):
    """Line key and STA symbols (glyphs, '.' and ',') for every locus of one archived file."""
    lines = {}
    for line in (SOURCES / name).read_bytes().decode("ascii").splitlines():
        found = re.match(r"<(f\w+\.\w+),[^>]*>\s*(.*)$", line)
        if not found:
            continue
        text = found[2].replace("<->", ".").replace("<~>", ".")
        text = re.sub(r"<[^>]*>|\s", "", text)
        text = re.sub(r"\[([^\]:]*)(:[^\]]*)?\]", r"\1", text)
        symbols = []
        position = 0
        while position < len(text):
            if text[position] in ".,":
                mark = text[position]
                if symbols and symbols[-1] in ".,":
                    symbols[-1] = "." if "." in (mark, symbols[-1]) else ","
                elif symbols:
                    symbols.append(mark)
                position += 1
            else:
                symbols.append(text[position:position + 2])
                position += 2
        while symbols and symbols[-1] in ".,":
            symbols.pop()
        assert all(re.fullmatch(r"[A-Za-z][0-9a-z]|[.,]", s) for s in symbols), (name, line)
        lines[found[1]] = symbols
    return lines


def _edit_script(x, y):
    """Needleman–Wunsch with unit costs, recording at each cell the first optimal move in the order
    diagonal, up (gap in y), left (gap in x)."""
    cost = [[0] * (len(y) + 1) for _ in range(len(x) + 1)]
    move = [[""] * (len(y) + 1) for _ in range(len(x) + 1)]
    for i in range(1, len(x) + 1):
        cost[i][0], move[i][0] = i, "up"
    for j in range(1, len(y) + 1):
        cost[0][j], move[0][j] = j, "left"
    for i in range(1, len(x) + 1):
        previous, current, moves, symbol = cost[i - 1], cost[i], move[i], x[i - 1]
        for j in range(1, len(y) + 1):
            diagonal = previous[j - 1] + (symbol != y[j - 1])
            up, left = previous[j] + 1, current[j - 1] + 1
            if diagonal <= up and diagonal <= left:
                current[j], moves[j] = diagonal, "diagonal"
            elif up <= left:
                current[j], moves[j] = up, "up"
            else:
                current[j], moves[j] = left, "left"
    pairs, i, j = [], len(x), len(y)
    while i > 0 or j > 0:
        step = move[i][j]
        pairs.append((x[i - 1] if step != "left" else GAP, y[j - 1] if step != "up" else GAP))
        i -= step != "left"
        j -= step != "up"
    return pairs[::-1]


def _kappa(aa, bb, ab):
    n = aa + bb + ab
    p = (2 * aa + ab) / (2 * n)
    return 1 - (ab / n) / (2 * p * (1 - p))


class IndependentRecountTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text(encoding="utf-8"))
        texts = {edition: _read(name) for edition, name in FILES.items()}
        keys = sorted(set.intersection(*(set(lines) for lines in texts.values())))
        cls.keys = keys
        cls.glyphs = {edition: Counter(s for key in keys for s in texts[edition][key]) for edition in FILES}
        cls.columns, cls.words = {}, {}
        for left, right in combinations(FILES, 2):
            columns, words = Counter(), Counter()
            for key in keys:
                pairs = _edit_script(texts[left][key], texts[right][key])
                columns.update(pairs)
                word = ([], [])
                for a, b in pairs + [(".", ".")]:
                    if a in ".," and b in ".,":
                        if word[0] or word[1]:
                            words[tuple(word[0]), tuple(word[1])] += 1
                        word = ([], [])
                    else:
                        if a != GAP:
                            word[0].append(a)
                        if b != GAP:
                            word[1].append(b)
            cls.columns[left, right], cls.words[left, right] = columns, words

    def test_shared_lines_and_inventories(self):
        self.assertEqual(len(self.keys), self.report["method"]["lines"])
        for edition in self.report["editions"]:
            counts = self.glyphs[edition["id"]]
            written = {g for g in counts if g not in UNKNOWN and g not in ".,"}
            self.assertEqual(len(written), edition["types"])
            self.assertEqual(sum(counts[g] for g in written), edition["glyphs"])
            self.assertEqual((counts["."], counts[","]), (edition["spaces"], edition["uncertain"]))

    def test_every_pair(self):
        for record in self.report["pairs"]:
            columns = self.columns[tuple(record["editions"])]
            readable = {(a, b): n for (a, b), n in columns.items()
                        if a not in UNKNOWN and b not in UNKNOWN and GAP not in (a, b) and a not in ".," and b not in ".,"}
            with self.subTest(pair=record["editions"]):
                self.assertEqual(sum(readable.values()), record["glyph_columns"])
                agreement = sum(n for (a, b), n in readable.items() if a == b) / sum(readable.values())
                self.assertAlmostEqual(agreement, record["glyph_agreement"], places=5)
                left, right = record["editions"]
                self.assertEqual(sum(n for (a, b), n in columns.items() if b == GAP), record["gaps"][left])
                self.assertEqual(sum(n for (a, b), n in columns.items() if a == GAP), record["gaps"][right])
                family = {"same_family": 0, "other_family": 0}
                for (a, b), n in readable.items():
                    if a != b:
                        family["same_family" if a[0] == b[0] else "other_family"] += n
                self.assertEqual(family, record["substitutions"])

    def test_every_distinction(self):
        pooled = Counter()
        for pair, columns in self.columns.items():
            if pair != ("IT2a", "VT0e"):
                for (a, b), n in columns.items():
                    if {a, b}.isdisjoint(UNKNOWN | {GAP, ".", ","}):
                        pooled[a, b] += n
        expected = {}
        for a, b in pooled:
            if a != b:
                low, high = sorted((a, b))
                aa, bb, ab = pooled[low, low], pooled[high, high], pooled[low, high] + pooled[high, low]
                expected[low, high] = (aa, bb, ab)
        reported = {tuple(d["glyphs"]): d for d in self.report["distinctions"]}
        self.assertEqual(set(expected), set(reported))
        for key, (aa, bb, ab) in expected.items():
            with self.subTest(distinction=key):
                self.assertEqual((reported[key]["same"], reported[key]["swapped"]), ([aa, bb], ab))
                self.assertAlmostEqual(reported[key]["kappa"], _kappa(aa, bb, ab), places=5)

    def test_merged_alphabets_and_word_identity(self):
        weight = Counter()
        for counts in self.glyphs.values():
            weight.update({g: n for g, n in counts.items() if g not in UNKNOWN and g not in ".,"})
        words = Counter()
        for pair, counted in self.words.items():
            if pair != ("IT2a", "VT0e"):
                words.update(counted)
        minimum = self.report["method"]["min_count"]
        for alphabet in self.report["alphabets"]:
            group = {g: g for g in weight}

            def root(g):
                while group[g] != g:
                    g = group[g]
                return g

            for d in self.report["distinctions"]:
                aa, bb = d["same"]
                if min(2 * aa, 2 * bb) + d["swapped"] >= minimum and d["kappa"] < alphabet["threshold"]:
                    a, b = root(d["glyphs"][0]), root(d["glyphs"][1])
                    group[max(a, b)] = min(a, b)
            members = {}
            for g in weight:
                members.setdefault(root(g), []).append(g)
            lead = {g: max(m, key=lambda x: (weight[x], [-ord(c) for c in x])) for m in members.values() for g in m}
            with self.subTest(threshold=alphabet["threshold"]):
                self.assertEqual(len(members), alphabet["size"])
                self.assertEqual(sorted(sorted(m) for m in members.values() if len(m) > 1),
                                 sorted(sorted(g) for g in alphabet["groups"]))
                for wanted, mapping in (("words_before", {}), ("words_after", lead)):
                    same = total = 0
                    for (x, y), n in words.items():
                        if UNKNOWN.isdisjoint(x) and UNKNOWN.isdisjoint(y):
                            total += n
                            same += n * ([mapping.get(s, s) for s in x] == [mapping.get(s, s) for s in y])
                    self.assertAlmostEqual(same / total, alphabet[wanted], places=5)


if __name__ == "__main__":
    unittest.main()
