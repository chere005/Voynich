"""Glyph confusion graph: which STA glyph distinctions the transcribers reproduce on the lines they all read."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from itertools import combinations
from pathlib import Path

from .build import ROOT
from .conversion import _published_rules
from .ivtff import UNKNOWN_CODES
from .robustness import REFERENCE_EDITIONS, _scope_sets

VERSION = 1
SPACE, UNCERTAIN = ".", ","
SPACES = (SPACE, UNCERTAIN)
UNREADABLE = frozenset(UNKNOWN_CODES)
# Left out of the pooled counts: VT0e is generated from the interlinear file, mainly from Takahashi's reading.
FLAGGED = {("IT2a", "VT0e"): "VT0e is derived from Takahashi’s reading"}
# Pooled, but not counted as independent readers of a shared split: RF1b is generated from ZL3b and GC2a.
DERIVED = {("ZL3b", "RF1b"): "RF1b is generated from ZL3b and GC2a",
           ("RF1b", "GC2a-0"): "RF1b is generated from ZL3b and GC2a"}
MIN_COUNT = 100
THRESHOLDS = (0.0, 0.2, 0.4, 0.6, 0.8)
MERGE_THRESHOLD = 0.2
_STA_CODE = re.compile(r"[A-Z][0-9a-z]|z0|[?.,]")
_READING = re.compile(r"\[([^\[\]]*)\]")
_CONTROL = re.compile(r"<[^>]*>")


def sequence(raw):
    """Glyphs and space marks of one STA line.

    Each bracketed alternative contributes its first reading. A drawing break counts as a word space. A run of
    space marks is one space, uncertain only if every mark in it is uncertain. Spaces at either end are dropped."""
    text = _CONTROL.sub(lambda m: SPACE if m[0] in ("<->", "<~>") else "", raw)
    text = _READING.sub(lambda m: m[1].split(":")[0], "".join(text.split()))
    codes = _STA_CODE.findall(text)
    if "".join(codes) != text:
        raise ValueError(f"Invalid STA-1 line: {raw}")
    symbols = []
    for code in codes:
        if code in SPACES:
            if not symbols:
                continue
            if symbols[-1] in SPACES:
                if code == SPACE:
                    symbols[-1] = SPACE
                continue
        symbols.append(code)
    while symbols and symbols[-1] in SPACES:
        symbols.pop()
    return tuple(symbols)


def align(x, y):
    """Unit-cost Needleman–Wunsch alignment as (x symbol, y symbol) columns, None for a gap.

    A match costs 0, a substitution or a gap 1. The traceback runs from the end and takes a match or substitution
    first, then a gap in y, then a gap in x, so alignments of equal cost always resolve the same way."""
    n, m = len(x), len(y)
    rows = [list(range(m + 1))]
    for i in range(1, n + 1):
        a = x[i - 1]
        above = rows[-1]
        row = [i] * (m + 1)
        left = i
        for j in range(1, m + 1):
            best = above[j - 1] + (a != y[j - 1])
            if above[j] + 1 < best:
                best = above[j] + 1
            if left + 1 < best:
                best = left + 1
            row[j] = left = best
        rows.append(row)
    columns = []
    i, j = n, m
    while i or j:
        here = rows[i][j]
        if i and j and here == rows[i - 1][j - 1] + (x[i - 1] != y[j - 1]):
            i, j = i - 1, j - 1
            columns.append((x[i], y[j]))
        elif i and here == rows[i - 1][j] + 1:
            i -= 1
            columns.append((x[i], None))
        else:
            j -= 1
            columns.append((None, y[j]))
    columns.reverse()
    return columns


def segments(columns):
    """Aligned word pairs: the stretches between columns where both editions have a space mark."""
    found, left, right = [], [], []
    for a, b in list(columns) + [(SPACE, SPACE)]:
        if a in SPACES and b in SPACES:
            if left or right:
                found.append((tuple(left), tuple(right)))
            left, right = [], []
            continue
        if a is not None:
            left.append(a)
        if b is not None:
            right.append(b)
    return found


def kappa(same_a, same_b, swapped):
    """Agreement on the distinction {a, b} beyond chance, from C(a,a), C(b,b) and C(a,b) + C(b,a).

    s = C(a,b)/N, p = (2C(a,a) + C(a,b))/2N and kappa = 1 - s/(2p(1-p)). 1 means the readings always agree,
    0 what independent choices at the pooled rates give, below 0 systematic swaps. None without both glyphs."""
    total = same_a + same_b + swapped
    p = (2 * same_a + swapped) / (2 * total) if total else 0
    if not 0 < p < 1:
        return None
    return 1 - (swapped / total) / (2 * p * (1 - p))


def minority(same_a, same_b, swapped):
    """Aligned occurrences of the rarer glyph in the distinction's own counts: the evidence available for it."""
    return min(2 * same_a + swapped, 2 * same_b + swapped)


def components(nodes, edges, weight):
    """Connected components, each led by its most frequent member (code order on ties)."""
    parent = {node: node for node in nodes}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups = {}
    for node in sorted(nodes):
        groups.setdefault(find(node), []).append(node)
    named = []
    for members in groups.values():
        head = min(members, key=lambda glyph: (-weight.get(glyph, 0), glyph))
        named.append([head] + [glyph for glyph in members if glyph != head])
    return sorted(named, key=lambda group: (-sum(weight.get(g, 0) for g in group), group[0]))


def _lines(db, edition, keys):
    lines = {}
    for locus, raw in db.execute("SELECT locus, raw FROM loci WHERE edition = ? ORDER BY id", (edition,)):
        key = locus.partition(",")[0]
        if key in keys:
            lines[key] = sequence(raw)
    return lines


def _pair(job):
    """Aligned column counts and aligned word pairs for one pair of editions over the shared lines."""
    path, left, right, keys = job
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        x, y = _lines(db, left, keys), _lines(db, right, keys)
    counts, words = Counter(), Counter()
    for key in sorted(keys):
        columns = align(x[key], y[key])
        counts.update(columns)
        words.update(segments(columns))
    return counts, words


def _identical(words, mapping):
    """Identical aligned word pairs and all aligned word pairs, leaving out pairs with an unreadable sign."""
    same = total = 0
    for (left, right), count in words.items():
        if UNREADABLE.intersection(left) or UNREADABLE.intersection(right):
            continue
        total += count
        if [mapping.get(s, s) for s in left] == [mapping.get(s, s) for s in right]:
            same += count
    return same, total


def _share(same, total):
    return same / total if total else None


def _lookup(table, left, right):
    return table.get((left, right)) or table.get((right, left))


def _table(counter, a, b):
    return counter[a, a], counter[b, b], counter[a, b] + counter[b, a]


def _measure_pair(left, right, counts, words, base):
    """Agreement of one pair of editions, before any pooling."""
    glyph_columns = matches = within = across = variant_columns = variant_matches = 0
    spaces = Counter()
    gaps = {left: 0, right: 0}
    glyphs = Counter()
    for (a, b), count in counts.items():
        if a is None or b is None:
            gaps[left if b is None else right] += count
            if (a or b) in SPACES:
                spaces["against_gap"] += count
            continue
        if a in SPACES or b in SPACES:
            if a in SPACES and b in SPACES:
                spaces[a + b] += count
            elif a not in UNREADABLE and b not in UNREADABLE:
                spaces["against_glyph"] += count
            continue
        if a in UNREADABLE or b in UNREADABLE:
            continue
        glyphs[a, b] += count
        glyph_columns += count
        matches += count * (a == b)
        within += count * (a != b and a[0] == b[0])
        across += count * (a[0] != b[0])
        if a not in base or b not in base:
            variant_columns += count
            variant_matches += count * (a == b)
    same, total = _identical(words, {})
    record = {
        "editions": [left, right], "flagged": _lookup(FLAGGED, left, right), "derived": _lookup(DERIVED, left, right),
        "glyph_columns": glyph_columns, "glyph_agreement": _share(matches, glyph_columns),
        "variant_columns": variant_columns, "variant_agreement": _share(variant_matches, variant_columns),
        "substitutions": {"same_family": within, "other_family": across}, "gaps": gaps,
        "spaces": {"same": spaces[".."] + spaces[",,"], "certain_uncertain": spaces[".,"] + spaces[",."],
                   "against_glyph": spaces["against_glyph"], "against_gap": spaces["against_gap"]},
        "words": {"pairs": total, "identical": same, "share": _share(same, total)},
    }
    return record, glyphs, spaces


def compute(data_dir, *, min_count=MIN_COUNT, thresholds=THRESHOLDS, merge_threshold=MERGE_THRESHOLD,
            editions=REFERENCE_EDITIONS, workers=1):
    data_dir = Path(data_dir)
    if merge_threshold not in thresholds:
        raise ValueError("The merged alphabet must use one of the reported thresholds")
    shared, _ = _scope_sets(data_dir)
    if shared is None:
        raise ValueError("The STA database lacks one of the seven reference editions")
    path = data_dir / "sta.sqlite3"
    keys = frozenset(shared)
    pairs = list(combinations(editions, 2))
    jobs = [(str(path), left, right, keys) for left, right in pairs]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_pair, jobs))
    else:
        results = [_pair(job) for job in jobs]

    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        info = {row[0]: row[1:] for row in db.execute("SELECT id, label, source_sha256 FROM editions")}
        inventories = {edition: Counter() for edition in editions}
        for edition in editions:
            for line in _lines(db, edition, keys).values():
                inventories[edition].update(line)
    writes = {e: {g for g in inventory if g not in SPACES and g not in UNREADABLE} for e, inventory in inventories.items()}
    weight = Counter()
    for edition in editions:
        weight.update({g: c for g, c in inventories[edition].items() if g in writes[edition]})
    base = set.intersection(*writes.values())

    pooled, unpaired, space_counts, words_pooled, family = Counter(), Counter(), Counter(), Counter(), Counter()
    records, pooled_pairs = [], []
    for (left, right), (counts, words) in zip(pairs, results):
        record, glyphs, spaces = _measure_pair(left, right, counts, words, base)
        records.append((record, words))
        if record["flagged"]:
            continue
        pooled.update(glyphs)
        family.update(record["substitutions"])
        space_counts.update(spaces)
        words_pooled.update(words)
        for (a, b), count in counts.items():
            if a is None or b is None:
                unpaired[a or b] += count
        pooled_pairs.append((left, right, glyphs, bool(record["derived"])))

    distinctions = []
    for a, b in sorted({tuple(sorted(key)) for key in pooled if key[0] != key[1]}):
        same_a, same_b, swapped = _table(pooled, a, b)
        split, used, lumped = Counter(), 0, 0
        for left, right, glyphs, derived in pooled_pairs:
            if not ({a, b} <= writes[left] and {a, b} <= writes[right]):
                lumped += glyphs[a, b] + glyphs[b, a]
            elif not derived:
                used += 1
                for key in ((a, a), (b, b), (a, b), (b, a)):
                    split[key] += glyphs[key]
        split_a, split_b, split_swapped = _table(split, a, b)
        distinctions.append({
            "glyphs": [a, b], "same": [same_a, same_b], "swapped": swapped,
            "minority": minority(same_a, same_b, swapped), "kappa": kappa(same_a, same_b, swapped),
            "rare": minority(same_a, same_b, swapped) < min_count, "same_family": a[0] == b[0],
            "writers": [e for e in editions if {a, b} <= writes[e]], "lumped": lumped,
            "split": {"pairs": used, "same": [split_a, split_b], "swapped": split_swapped,
                      "minority": minority(split_a, split_b, split_swapped),
                      "kappa": kappa(split_a, split_b, split_swapped)},
        })

    nodes = sorted(weight)
    before = _identical(words_pooled, {})
    alphabets = []
    for threshold in thresholds:
        edges = [tuple(d["glyphs"]) for d in distinctions if not d["rare"] and d["kappa"] < threshold]
        groups = components(nodes, edges, weight)
        mapping = {member: group[0] for group in groups for member in group}
        alphabets.append({
            "threshold": threshold, "edges": len(edges), "size": len(groups),
            "types": {e: len({mapping[g] for g in writes[e]}) for e in editions},
            "words_before": _share(*before), "words_after": _share(*_identical(words_pooled, mapping)),
            "pairs": [_share(*_identical(words, mapping)) for _, words in records],
            "groups": [group for group in groups if len(group) > 1],
        })
    merged = next(item for item in alphabets if item["threshold"] == merge_threshold)

    eva = dict(_published_rules("STA-Eva_def.bit"))
    reduced = dict(_published_rules("STA1R.bit"))
    same_certain, same_uncertain = space_counts[".."], space_counts[",,"]
    certain_uncertain = space_counts[".,"] + space_counts[",."]
    return _rounded({
        "version": VERSION,
        "method": {"editions": list(editions), "lines": len(keys), "min_count": min_count,
                   "thresholds": list(thresholds), "merge_threshold": merge_threshold,
                   "unreadable": sorted(UNREADABLE),
                   "flagged": [{"editions": list(pair), "reason": reason} for pair, reason in FLAGGED.items()],
                   "derived": [{"editions": list(pair), "reason": reason} for pair, reason in DERIVED.items()]},
        "editions": [{"id": e, "label": info[e][0], "source_sha256": info[e][1],
                      "glyphs": sum(inventories[e][g] for g in writes[e]), "types": len(writes[e]),
                      "unreadable": sum(c for g, c in inventories[e].items() if g in UNREADABLE),
                      "spaces": inventories[e][SPACE], "uncertain": inventories[e][UNCERTAIN]} for e in editions],
        "pairs": [record for record, _ in records],
        "spaces": {"same_certain": same_certain, "same_uncertain": same_uncertain,
                   "certain_uncertain": certain_uncertain, "against_glyph": space_counts["against_glyph"],
                   "against_gap": space_counts["against_gap"],
                   "kappa": kappa(same_certain, same_uncertain, certain_uncertain)},
        "substitutions": {"same_family": family["same_family"], "other_family": family["other_family"]},
        "unpaired": {symbol: unpaired[symbol] for symbol in sorted(unpaired)},
        "glyphs": {g: {"count": weight[g], "eva": eva.get(g), "writers": sum(g in writes[e] for e in editions),
                       "sta1r": reduced.get(g)} for g in nodes},
        "distinctions": distinctions,
        "alphabets": alphabets,
        "merged": {"threshold": merge_threshold, "size": merged["size"],
                   "map": {member: group[0] for group in merged["groups"] for member in group[1:]}},
    })


def _rounded(value):
    if isinstance(value, float):
        return round(value, 6) + 0.0
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(item) for item in value]
    return value


def render(report):
    return json.dumps(report, ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true", help="fail if the existing report differs")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args(argv)
    output = args.output or args.data / "confusion.json"
    text = render(compute(args.data, workers=args.workers)).encode("utf-8")
    if args.check:
        if not output.exists() or output.read_bytes() != text:
            print(f"{output} is missing or differs from the recomputed confusion report", file=sys.stderr)
            return 1
        print(f"Verified {output}")
        return 0
    output.write_bytes(text)
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
