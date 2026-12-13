"""Transliteration-robustness check: published statistics for every large edition, scope and spacing rule."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from .build import ROOT
from .ivtff import tokenize
from .sources import ALPHABETS

MIN_WORDS = 10000
SHUFFLES = 20
PERMUTATIONS = 200
H2_THRESHOLD = 2.77
VERSION = 1
BOUNDARY = "\x00"
MERGED = "sta-merged"

FAMILIES = {
    "ZL": ("Zandbergen–Landini 3b", [("eva", "ZL3b"), ("sta", "ZL3b"), ("cuva", "ZL3b-Cuva"), ("aaa", "ZL3b-AAA"),
                                     (MERGED, "ZL3b")]),
    "RF": ("Reference 1b", [("eva", "RF1b-e"), ("eva", "RF1b-er"), ("sta", "RF1b"), (MERGED, "RF1b")]),
    "IT": ("Takahashi 2a", [("eva", "IT2a"), ("sta", "IT2a"), ("eva", "LSI0d-H"), ("slot", "Slot1.5-H"),
                            (MERGED, "IT2a")]),
    "VT": ("Voynichese.com 0e, derived from Takahashi", [("eva", "VT0e"), ("sta", "VT0e"), (MERGED, "VT0e")]),
    "GC": ("Glen Claston 2a", [("v101", "GC2a"), ("sta", "GC2a-0"), ("sta", "GC2a-1"), (MERGED, "GC2a-0")]),
    "FG": ("First Study Group 2a", [("fsg", "FG2a"), ("sta", "FG2a"), ("eva", "LSI0d-F"), ("slot", "Slot1.5-F"),
                                    (MERGED, "FG2a")]),
    "CD": ("Currier–D’Imperio 2a", [("currier", "CD2a"), ("sta", "CD2a-0"), ("sta", "CD2a-1"), (MERGED, "CD2a-0")]),
    "LC": ("Currier, Landini–Stolfi interlinear", [("eva", "LSI0d-C"), ("slot", "Slot1.5-C")]),
    "SC": ("Slot concordance, consensus", [("slot", "Slot1.5-c")]),
    "SM": ("Slot majority, consensus", [("slot", "Slot1.5-m")]),
}
CELL_FAMILY = {cell: key for key, (_, cells) in FAMILIES.items() for cell in cells}
REFERENCE_EDITIONS = ("ZL3b", "RF1b", "IT2a", "VT0e", "GC2a-0", "FG2a", "CD2a-0")
SCOPES = {
    "all": "Whole edition",
    "shared": "Lines read by all seven transcriptions",
    "rk_b": "Biological and Stars pages (Reddy & Knight 2011)",
}
SPACINGS = ("joined", "split")
HEADLINES = (
    ("entropy.h2_characters", "below"), ("entropy.h2_glyphs", "below"),
    ("word_length.type_mean_characters", None), ("word_length.type_skewness_characters", None),
    ("word_length.type_mean_glyphs", None), ("word_length.type_skewness_glyphs", None),
    ("zipf.word_entropy", None), ("zipf.hapax_share", None), ("zipf.zipf_slope", None),
    ("adjacent.ratio", "above_one"),
    ("repeats.repeated_share_2", None), ("repeats.ratio_2", None), ("repeats.ratio_3", None),
    ("currier.words.observed", "exceeds_null"), ("currier.glyphs.observed", "exceeds_null"),
    ("line_edges.first.observed", "exceeds_null"), ("line_edges.last.observed", "exceeds_null"),
)
UNITS = ("characters", "glyphs")


class _Line(NamedTuple):
    folio: str
    key: str
    kind: str
    lang: str
    tokens: list
    runs: list


def entropy(counts):
    """Shannon entropy in bits of a Counter; None if empty. Summed in key order."""
    total = sum(counts.values())
    if not total:
        return None
    return 0.0 - sum(p * math.log2(p) for p in (counts[key] / total for key in sorted(counts)))


def conditional_entropy(pairs):
    """H(second | first) of a Counter of pairs, as H(pairs) - H(first); None if empty."""
    if not pairs:
        return None
    first = Counter()
    for (a, _), count in pairs.items():
        first[a] += count
    return entropy(pairs) - entropy(first)


def pair_counts(streams):
    pairs = Counter()
    for stream in streams:
        pairs.update(zip(stream, stream[1:]))
    return pairs


def unit_entropy(runs, unit):
    """Entropy block for one unit kind; streams run '#' word '#' word ... '#' within each run."""
    streams = []
    for run in runs:
        stream = [BOUNDARY]
        for token in run:
            stream.extend(getattr(token, unit))
            stream.append(BOUNDARY)
        streams.append(stream)
    pairs = pair_counts(streams)
    within = Counter({pair: count for pair, count in pairs.items() if BOUNDARY not in pair})
    second = Counter()
    for (_, b), count in pairs.items():
        second[b] += count
    symbols = {symbol for pair in pairs for symbol in pair} - {BOUNDARY}
    return {f"h2_{unit}": conditional_entropy(pairs), f"h1_{unit}": entropy(second),
            f"h2_within_{unit}": conditional_entropy(within), f"symbols_{unit}": len(symbols)}


def binomial_tvd(lengths):
    """Total variation distance between type lengths minus one and a method-of-moments binomial."""
    count = len(lengths)
    if not count:
        return None
    mean = sum(lengths) / count - 1
    variance = sum((length - 1 - mean) ** 2 for length in lengths) / count
    if not 0 < variance < mean:
        return None
    n = max(1, round(mean / (1 - variance / mean)))
    p = mean / n
    if p > 1:
        return None
    empirical = Counter(length - 1 for length in lengths)
    total = 0.0
    for k in range(max(n, max(empirical)) + 1):
        if k > n:
            model = 0.0
        elif p == 1:
            model = 1.0 if k == n else 0.0
        else:
            model = math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
                             + k * math.log(p) + (n - k) * math.log1p(-p))
        total += abs(empirical.get(k, 0) / count - model)
    return 0.5 * total


def word_length(tokens):
    result = {}
    for unit in UNITS:
        lengths, first = [], {}
        for token in tokens:
            first.setdefault(token.text, len(getattr(token, unit)))
        lengths = list(first.values())
        count = len(lengths)
        mean = sum(lengths) / count if count else None
        variance = sum((x - mean) ** 2 for x in lengths) / count if count else None
        m3 = sum((x - mean) ** 3 for x in lengths) / count if count else None
        result[f"type_mean_{unit}"] = mean
        result[f"type_variance_{unit}"] = variance
        result[f"type_skewness_{unit}"] = m3 / variance ** 1.5 if count and variance else None
        result[f"token_mean_{unit}"] = sum(len(getattr(t, unit)) for t in tokens) / len(tokens) if tokens else None
        result[f"binomial_tvd_{unit}"] = binomial_tvd(lengths)
    return result


def _ols(counts):
    """Slope and R squared of log10(count) on log10(rank) for the top 1000 ranks."""
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:1000]
    if len(ranked) < 3:
        return None, None
    xs = [math.log10(rank) for rank in range(1, len(ranked) + 1)]
    ys = [math.log10(count) for _, count in ranked]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / sxx, (sxy * sxy / (sxx * syy) if syy else None)


def zipf(tokens):
    words = Counter(token.text for token in tokens if token.readable)
    groups = Counter(token.text for token in tokens)
    slope, r2 = _ols(words)
    return {"tokens": sum(words.values()), "types": len(words),
            "hapax_share": sum(1 for c in words.values() if c == 1) / len(words) if words else None,
            "word_entropy": entropy(words), "groups": sum(groups.values()), "group_types": len(groups),
            "group_entropy": entropy(groups), "zipf_slope": slope, "zipf_r2": r2}


def adjacent(runs):
    pairs = identical = 0
    expected = 0.0
    for run in runs:
        n = len(run)
        pairs += max(0, n - 1)
        identical += sum(1 for a, b in zip(run, run[1:]) if a == b)
        if n >= 2:
            expected += sum(c * (c - 1) for c in Counter(run).values()) / n
    return {"pairs": pairs, "identical": identical, "expected": expected,
            "rate": identical / pairs if pairs else None, "ratio": identical / expected if expected else None}


def repeated_share(runs, n):
    """Share of n-gram windows whose ordered tuple occurs at least twice; None without windows."""
    windows = Counter()
    for run in runs:
        windows.update(tuple(run[i:i + n]) for i in range(len(run) - n + 1))
    total = sum(windows.values())
    return (sum(c for c in windows.values() if c >= 2) / total if total else None), total


def repeats(runs, shuffles, rng):
    result = {}
    for n in (2, 3):
        observed, windows = repeated_share(runs, n)
        shares = []
        for _ in range(shuffles):
            shuffled = []
            for run in runs:
                copy = list(run)
                rng.shuffle(copy)
                shuffled.append(copy)
            shares.append(repeated_share(shuffled, n)[0])
        shares = [s for s in shares if s is not None]
        mean = sum(shares) / len(shares) if shares else None
        result[f"windows_{n}"] = windows
        result[f"repeated_share_{n}"] = observed
        result[f"shuffled_mean_{n}"] = mean
        result[f"shuffled_max_{n}"] = max(shares) if shares else None
        result[f"ratio_{n}"] = observed / mean if observed is not None and mean else None
    return result


def _jsd_dense(a, b):
    na, nb = sum(a), sum(b)
    hm = hp = hq = 0.0
    log2 = math.log2
    for x, y in zip(a, b):
        p, q = x / na, y / nb
        m = (p + q) / 2
        if m:
            hm -= m * log2(m)
        if p:
            hp -= p * log2(p)
        if q:
            hq -= q * log2(q)
    return max(0.0, hm - (hp + hq) / 2)


def jsd(p, q):
    """Jensen-Shannon divergence in bits between two Counters (normalised internally)."""
    keys = sorted(set(p) | set(q))
    return _jsd_dense([p.get(k, 0) for k in keys], [q.get(k, 0) for k in keys])


def _null_summary(observed, nulls):
    return {"observed": observed, "null_mean": sum(nulls) / len(nulls), "null_max": max(nulls),
            "exceeds_null": observed > max(nulls)}


def _currier_kind(pages, labels, permutations, rng):
    """pages: per-page sparse count lists (index, count) over a shared vocabulary."""
    size = 1 + max((i for page in pages for i, _ in page), default=0)
    total = [0] * size
    for page in pages:
        for i, c in page:
            total[i] += c

    def divergence(assigned):
        a = [0] * size
        for page, label in zip(pages, assigned):
            if label == "A":
                for i, c in page:
                    a[i] += c
        return _jsd_dense(a, [t - x for t, x in zip(total, a)])

    observed = divergence(labels)
    nulls = []
    for _ in range(permutations):
        shuffled = list(labels)
        rng.shuffle(shuffled)
        nulls.append(divergence(shuffled))
    return _null_summary(observed, nulls)


def currier(lines, permutations, seed):
    pages = {}
    for line in lines:
        page = pages.setdefault(line.folio, {"lang": line.lang, "words": Counter(), "glyphs": Counter()})
        for token in line.tokens:
            if token.readable:
                page["words"][token.text] += 1
                page["glyphs"].update(token.glyphs)
    pages = [page for page in pages.values() if page["lang"] in ("A", "B") and page["words"]]
    labels = [page["lang"] for page in pages]
    if labels.count("A") < 5 or labels.count("B") < 5:
        return None
    result = {"pages_a": labels.count("A"), "pages_b": labels.count("B")}
    for kind in ("words", "glyphs"):
        vocab = {value: i for i, value in enumerate(sorted({v for page in pages for v in page[kind]}))}
        sparse = [sorted((vocab[v], c) for v, c in page[kind].items()) for page in pages]
        rng = random.Random(f"{seed}currier.{kind}")
        result[kind] = _currier_kind(sparse, labels, permutations, rng)
    return result


def line_edges(lines, permutations, seed):
    chosen = []
    for line in lines:
        if line.kind == "P":
            readable = [t for t in line.tokens if t.readable]
            if len(readable) >= 2:
                chosen.append(readable)
    if len(chosen) < 20:
        return None
    result = {"lines": len(chosen)}
    for edge, pick in (("first", 0), ("last", -1)):
        glyphs = [[t.glyphs[pick] for t in line] for line in chosen]
        vocab = {g: i for i, g in enumerate(sorted({g for line in glyphs for g in line}))}
        ids = [[vocab[g] for g in line] for line in glyphs]
        total = [0] * len(vocab)
        for line in ids:
            for i in line:
                total[i] += 1

        def divergence(picked):
            p = [0] * len(vocab)
            for i in picked:
                p[i] += 1
            return _jsd_dense(p, [t - x for t, x in zip(total, p)])

        observed = divergence(line[pick] for line in ids)
        rng = random.Random(f"{seed}line_edges.{edge}")
        nulls = [divergence(line[rng.randrange(len(line))] for line in ids) for _ in range(permutations)]
        result[edge] = _null_summary(observed, nulls)
    return result


def _merge(token, merge):
    glyphs = tuple(merge.get(glyph, glyph) for glyph in token.glyphs)
    return replace(token, text="".join(glyphs), glyphs=glyphs, characters=glyphs)


def _prepare(rows, alphabet, header, legacy, split, merge=None):
    lines = []
    for folio, locus, raw, metadata in rows:
        key, _, tail = locus.partition(",")
        tokens = tokenize(raw, alphabet, header, legacy=legacy, split_uncertain=split)
        if merge:
            tokens = [_merge(token, merge) for token in tokens]
        runs, run = [], []
        for token in tokens:
            if token.readable:
                run.append(token)
            elif run:
                runs.append(run)
                run = []
        if run:
            runs.append(run)
        lines.append(_Line(folio, key, tail[1:2], json.loads(metadata).get("L", ""), tokens, runs))
    return lines


def measure(lines, shuffles, permutations, seed):
    tokens = [token for line in lines for token in line.tokens]
    readable = [token for token in tokens if token.readable]
    runs = [run for line in lines for run in line.runs]
    word_runs = [[token.text for token in run] for run in runs]
    entropies = {}
    for unit in UNITS:
        entropies.update(unit_entropy(runs, unit))
    return {"entropy": entropies, "word_length": word_length(readable), "zipf": zipf(tokens),
            "adjacent": adjacent(word_runs), "repeats": repeats(word_runs, shuffles, random.Random(seed + "repeats")),
            "currier": currier(lines, permutations, seed), "line_edges": line_edges(lines, permutations, seed)}


def _round(value):
    if isinstance(value, float):
        return round(value, 6) + 0.0
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    return value


def _cell(job):
    """All scope and spacing records of one edition."""
    path, alphabet, edition, shared, folios, shuffles, permutations, family, merge = job
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        info = db.execute("SELECT label, source_sha256, header, profile FROM editions WHERE id = ?",
                          (edition,)).fetchone()
        rows = db.execute("SELECT folio, locus, raw, metadata FROM loci WHERE edition = ? ORDER BY id",
                          (edition,)).fetchall()
    label, sha, header, profile = info
    if merge:
        label += " · merged STA"
    scopes = {"all": rows}
    if shared is not None:
        scopes["shared"] = [row for row in rows if row[1].partition(",")[0] in shared]
    if folios is not None:
        scopes["rk_b"] = [row for row in rows if row[0] in folios]
    reader = "sta" if merge else alphabet
    joined = _prepare(rows, reader, header, bool(profile), False, merge)
    split = _prepare(rows, reader, header, bool(profile), True, merge)
    prepared = {"joined": joined, "split": split if split != joined else joined}
    records = []
    for scope, subset in scopes.items():
        wanted = {id(row) for row in subset}
        done = {}
        for spacing in SPACINGS:
            lines = [line for line, row in zip(prepared[spacing], rows) if id(row) in wanted]
            seed = f"{alphabet}|{edition}|{scope}|{spacing}|"
            if prepared[spacing] is joined and spacing == "split" and "joined" in done:
                measures = done["joined"]
            else:
                measures = _round(measure(lines, shuffles, permutations, seed))
            done[spacing] = measures
            records.append({"alphabet": alphabet, "edition": edition, "label": label, "family": family,
                            "source_sha256": sha, "scope": scope, "spacing": spacing, "loci": len(lines),
                            "measures": measures})
    return records


def _scope_sets(data_dir):
    shared = folios = None
    path = data_dir / "sta.sqlite3"
    if path.exists():
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
            keysets = []
            for edition in REFERENCE_EDITIONS:
                keys = {row[0].partition(",")[0] for row in db.execute("SELECT locus FROM loci WHERE edition = ?",
                                                                       (edition,))}
                if not keys:
                    break
                keysets.append(keys)
            if len(keysets) == len(REFERENCE_EDITIONS):
                shared = frozenset.intersection(*map(frozenset, keysets))
    path = data_dir / "eva.sqlite3"
    if path.exists():
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
            pages = {}
            query = "SELECT folio, metadata FROM loci WHERE edition = 'LSI0d-H' ORDER BY id"
            for folio, metadata in db.execute(query):
                pages.setdefault(folio, json.loads(metadata).get("I"))
            if pages:
                folios = frozenset(f for f, kind in pages.items() if kind in ("B", "S"))
    return shared, folios


def _merged_alphabet(data_dir):
    """Glyph merges from the confusion report, or None when the report is absent."""
    path = data_dir / "confusion.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["merged"]["map"]


def _dig(measures, dotted):
    value = measures
    for part in dotted.split("."):
        if value is None:
            return None
        value = value.get(part)
    return value


def _extremes(items):
    """items: (value, name) with value not None. Returns min and max with the first name on ties."""
    low = min(items, key=lambda item: item[0])
    high = max(items, key=lambda item: item[0])
    return low, high


def summarise(cells):
    index = {(c["alphabet"], c["edition"], c["scope"], c["spacing"]): c for c in cells}
    editions = list(dict.fromkeys((c["alphabet"], c["edition"]) for c in cells))
    summary = []
    for key, rule in HEADLINES:
        def value(alphabet, edition, scope, spacing):
            cell = index.get((alphabet, edition, scope, spacing))
            return _dig(cell["measures"], key) if cell else None

        reference = value("eva", "ZL3b", "all", "joined")
        def spread(alphabet):
            found = [(value(alphabet, e, "shared", "joined"), e) for e in REFERENCE_EDITIONS]
            found = [item for item in found if item[0] is not None]
            if not found:
                return None
            low, high = _extremes(found)
            return {"min": low[0], "max": high[0], "min_edition": low[1], "max_edition": high[1]}

        transcribers, merged = spread("sta"), spread(MERGED)
        alphabets = []
        for family, (_, members) in FAMILIES.items():
            present = [m for m in members if m in editions]
            if len(present) < 2:
                continue
            found = [(value(a, e, "shared", "joined"), f"{a}/{e}") for a, e in present]
            found = [item for item in found if item[0] is not None]
            low, high = _extremes(found) if found else ((None, None), (None, None))
            alphabets.append({"family": family, "min": low[0], "max": high[0], "min_cell": low[1], "max_cell": high[1]})
        changes = []
        for alphabet, edition in editions:
            before, after = value(alphabet, edition, "all", "joined"), value(alphabet, edition, "all", "split")
            if before is not None and after is not None:
                changes.append((round(abs(after - before), 6), f"{alphabet}/{edition}"))
        spacing = {"max_change": None, "cell": None}
        if changes:
            top = max(changes, key=lambda item: item[0])
            spacing = {"max_change": top[0], "cell": top[1]}
        check = None
        if rule:
            holds = total = 0
            for cell in cells:
                number = _dig(cell["measures"], key)
                if number is None:
                    continue
                total += 1
                if rule == "below":
                    holds += number < H2_THRESHOLD
                elif rule == "above_one":
                    holds += number > 1
                else:
                    holds += bool(_dig(cell["measures"], key.rsplit(".", 1)[0] + ".exceeds_null"))
            check = {"rule": rule, "holds": holds, "total": total}
        summary.append({"key": key, "reference": reference, "transcribers": transcribers,
                        "transcribers_merged": merged, "alphabets": alphabets, "spacing": spacing, "check": check})
    return summary


def compute(data_dir, *, min_words=MIN_WORDS, shuffles=SHUFFLES, permutations=PERMUTATIONS, workers=1,
            strict_families=True):
    data_dir = Path(data_dir)
    shared, folios = _scope_sets(data_dir)
    jobs = []
    for alphabet in ALPHABETS:
        path = data_dir / f"{alphabet}.sqlite3"
        if not path.exists():
            continue
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
            editions = [row[0] for row in db.execute("SELECT id FROM editions WHERE words >= ? ORDER BY rowid",
                                                     (min_words,))]
        for edition in editions:
            family = CELL_FAMILY.get((alphabet, edition))
            if family is None:
                if strict_families:
                    raise ValueError(f"No family defined for cell {alphabet}/{edition}")
                family = ""
            jobs.append((str(path), alphabet, edition, shared, folios, shuffles, permutations, family, None))
    merge = _merged_alphabet(data_dir)
    if merge is not None and (data_dir / "sta.sqlite3").exists():
        for edition in REFERENCE_EDITIONS:
            jobs.append((str(data_dir / "sta.sqlite3"), MERGED, edition, shared, folios, shuffles, permutations,
                         CELL_FAMILY[MERGED, edition], merge))
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_cell, jobs))
    else:
        results = [_cell(job) for job in jobs]
    cells = [record for records in results for record in records]
    scopes = {"all": {"label": SCOPES["all"]}}
    if shared is not None:
        scopes["shared"] = {"label": SCOPES["shared"], "loci": len(shared)}
    if folios is not None:
        scopes["rk_b"] = {"label": SCOPES["rk_b"], "folios": len(folios)}
    method = {"min_words": min_words, "shuffles": shuffles, "permutations": permutations,
              "reference_editions": list(REFERENCE_EDITIONS), "h2_threshold": H2_THRESHOLD}
    if merge is not None:
        method["merged_sta"] = merge
    return {"version": VERSION, "method": method,
            "scopes": scopes, "families": {key: name for key, (name, _) in FAMILIES.items()},
            "cells": cells, "summary": _round(summarise(cells))}


def render(report):
    return json.dumps(report, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true", help="fail if the existing report differs")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args(argv)
    output = args.output or args.data / "robustness.json"
    text = render(compute(args.data, workers=args.workers)).encode("utf-8")
    if args.check:
        if not output.exists() or output.read_bytes() != text:
            print(f"{output} is missing or differs from the recomputed robustness report", file=sys.stderr)
            return 1
        print(f"Verified {output}")
        return 0
    output.write_bytes(text)
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
