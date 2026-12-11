"""Recount robustness statistics from the archived bytes with a separate parser and compare with the report.

Nothing here imports the project's reader or its statistics, so an error in either one shows up as a mismatch.
"""

import json
import math
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "EXTERNALRESEARCH/corpora/ivtff"
REPORT = ROOT / "data/robustness.json"
_ROW = re.compile(r"^<(f\w+)\.(\w+),(.)(..)(?:;(.))?>\s*(.*)$")
_PAGE = re.compile(r"^<(f\w+)>\s*(.*)$")


def _lines(name, reader=None):
    page_vars, rows, pending = {}, [], None
    for line in (SOURCES / name).read_bytes().decode("latin-1").split("\n"):
        line = line.rstrip()
        if pending is not None:
            pending[-1] = pending[-1][:-1].rstrip() + line[1:].strip()
            if not pending[-1].endswith("/"):
                rows.append(tuple(pending))
                pending = None
            continue
        if not line.strip() or line.startswith("#"):
            continue
        page = _PAGE.match(line)
        if page:
            page_vars = dict(re.findall(r"\$(\w)=(\w)", page[2]))
            continue
        row = _ROW.match(line)
        if reader and row[5] != reader:
            continue
        record = [row[1], row[4][0], dict(page_vars), row[6]]
        if row[6].endswith("/"):
            pending = record
        else:
            rows.append(tuple(record))
    return rows


def _words(raw, split, legacy):
    text = re.sub(r"<!.*?>|<%>|<\$>|<@.*?>", "", raw).replace("<->", ".").replace("<~>", ".")
    text = "".join(re.sub(r"\[([^:\]]*)(:[^\]]*)?\]", r"\1", text).split())
    if legacy:
        text = text.replace("!", "").replace("%", "")
    return [word for word in text.replace(",", "." if split else "").split(".") if word]


def _characters(word):
    return re.findall(r"@\d\d\d;|.", word.replace("{", "").replace("}", ""))


def _glyphs(word):
    return re.findall(r"\{[^}]*\}|@\d\d\d;|c[fkpt]h|[cs]h|.", word)


def _entropy(counts):
    total = sum(counts.values())
    return -sum(count / total * math.log2(count / total) for count in counts.values())


def _divergence(p, q):
    np, nq = sum(p.values()), sum(q.values())
    middle = Counter()
    for key, count in p.items():
        middle[key] += count / np / 2
    for key, count in q.items():
        middle[key] += count / nq / 2
    return _entropy(middle) - (_entropy(p) + _entropy(q)) / 2


def _recount(rows, split=False, legacy=False, folios=None):
    groups, readable, runs, pages, labels = [], [], [], {}, {}
    first_edge, first_rest, last_edge, last_rest, lines = Counter(), Counter(), Counter(), Counter(), 0
    for folio, kind, variables, raw in rows:
        if folios is not None and folio not in folios:
            continue
        labels.setdefault(folio, variables.get("L"))
        run, legible = [], []
        for word in _words(raw, split, legacy):
            plain = word.replace("{", "").replace("}", "")
            groups.append(plain)
            if "?" in word:
                if run:
                    runs.append(run)
                run = []
            else:
                readable.append(plain)
                run.append(plain)
                legible.append(word)
                pages.setdefault(folio, []).append(word)
        if run:
            runs.append(run)
        if kind == "P" and len(legible) >= 2:
            lines += 1
            first_edge[_glyphs(legible[0])[0]] += 1
            last_edge[_glyphs(legible[-1])[-1]] += 1
            first_rest.update(_glyphs(word)[0] for word in legible[1:])
            last_rest.update(_glyphs(word)[-1] for word in legible[:-1])

    pairs, firsts = Counter(), Counter()
    for run in runs:
        stream = ["#"]
        for word in run:
            stream += _characters(word) + ["#"]
        for before, after in zip(stream, stream[1:]):
            pairs[before, after] += 1
            firsts[before] += 1
    types = Counter(readable)
    lengths = [len(_characters(word)) for word in types]
    mean = sum(lengths) / len(lengths)
    second = sum((length - mean) ** 2 for length in lengths) / len(lengths)
    third = sum((length - mean) ** 3 for length in lengths) / len(lengths)
    ranked = sorted(types.items(), key=lambda item: (-item[1], item[0]))[:1000]
    xs = [math.log10(rank) for rank in range(1, len(ranked) + 1)]
    ys = [math.log10(count) for _, count in ranked]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    bigrams = Counter(pair for run in runs for pair in zip(run, run[1:]))
    trigrams = Counter(triple for run in runs for triple in zip(run, run[1:], run[2:]))
    result = {
        "zipf.groups": len(groups), "zipf.group_types": len(set(groups)), "zipf.group_entropy": _entropy(Counter(groups)),
        "zipf.tokens": len(readable), "zipf.types": len(types), "zipf.word_entropy": _entropy(types),
        "zipf.hapax_share": sum(count == 1 for count in types.values()) / len(types),
        "zipf.zipf_slope": sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs),
        "entropy.h2_characters": _entropy(pairs) - _entropy(firsts),
        "word_length.type_mean_characters": mean, "word_length.type_variance_characters": second,
        "word_length.type_skewness_characters": third / second ** 1.5,
        "adjacent.pairs": sum(len(run) - 1 for run in runs),
        "adjacent.identical": sum(a == b for run in runs for a, b in zip(run, run[1:])),
        "adjacent.expected": sum(c * (c - 1) / len(run) for run in runs if len(run) > 1 for c in Counter(run).values()),
        "repeats.repeated_share_2": sum(c for c in bigrams.values() if c > 1) / sum(bigrams.values()),
        "repeats.repeated_share_3": sum(c for c in trigrams.values() if c > 1) / sum(trigrams.values()),
        "line_edges.lines": lines, "line_edges.first.observed": _divergence(first_edge, first_rest),
        "line_edges.last.observed": _divergence(last_edge, last_rest),
    }
    pooled = {"A": (Counter(), Counter()), "B": (Counter(), Counter())}
    for folio, words in pages.items():
        if labels[folio] in pooled:
            for word in words:
                pooled[labels[folio]][0][word.replace("{", "").replace("}", "")] += 1
                pooled[labels[folio]][1].update(_glyphs(word))
    if pooled["A"][0] and pooled["B"][0]:
        result["currier.words.observed"] = _divergence(pooled["A"][0], pooled["B"][0])
        result["currier.glyphs.observed"] = _divergence(pooled["A"][1], pooled["B"][1])
    return result


class IndependentRecountTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        cls.cells = {(c["alphabet"], c["edition"], c["scope"], c["spacing"]): c["measures"] for c in report["cells"]}
        cls.zl = _lines("ZL3b-n.txt")
        cls.takahashi = _lines("LSI_ivtff_0d.txt", reader="H")
        cls.pages = {folio for folio, _, variables, _ in cls.takahashi if variables.get("I") in ("B", "S")}

    def assert_matches(self, cell, recount):
        measures = self.cells[cell]
        for key, expected in recount.items():
            value = measures
            for part in key.split("."):
                value = value[part]
            with self.subTest(cell=cell, statistic=key):
                self.assertAlmostEqual(value, expected, places=5)

    def test_zandbergen_landini_with_joined_and_split_spaces(self):
        self.assert_matches(("eva", "ZL3b", "all", "joined"), _recount(self.zl))
        self.assert_matches(("eva", "ZL3b", "all", "split"), _recount(self.zl, split=True))

    def test_takahashi_reading_of_the_interlinear_file(self):
        self.assert_matches(("eva", "LSI0d-H", "all", "joined"), _recount(self.takahashi, legacy=True))

    def test_reddy_and_knight_pages(self):
        self.assertEqual(len(self.pages), 43)
        recount = _recount(self.takahashi, legacy=True, folios=self.pages)
        self.assertEqual((recount["zipf.groups"], recount["zipf.group_types"]), (17597, 3924))
        self.assertEqual(round(recount["zipf.group_entropy"], 3), 9.666)
        self.assert_matches(("eva", "LSI0d-H", "rk_b", "joined"), recount)
        self.assert_matches(("eva", "ZL3b", "rk_b", "joined"), _recount(self.zl, folios=self.pages))


if __name__ == "__main__":
    unittest.main()
