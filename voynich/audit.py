"""Recount frequency tables from the archived corpus bytes and check research benchmarks."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from .build import ROOT, _inventories
from .sources import EDITIONS, REFERENCE

_UNKNOWN = {"?", "Z1", "Z5", "z0"}
_RECORD = re.compile(r"^<(f[^>.,]+\.\d+[a-z]?,[^>;]+)(?:;([^>]+))?>[ \t]*(.*)$")
_NON_TEXT = re.compile(r"<![^>]*>|<[%$]>|<@[^>]*>")
_ALT = re.compile(r"\[([^:\]]*)(?::[^\]]*)?\]")


def _assert_match(actual, expected, description):
    if actual != expected:
        raise AssertionError(f"{description}: expected {expected!r}, found {actual!r}")


def _read_archive(data):
    lines = data.decode("latin-1").split("\n")
    for line in lines:
        matched = _RECORD.fullmatch(line.removesuffix("\r"))
        if matched:
            yield matched.groups()


def _plaintext(form, legacy, lowercase):
    text = _NON_TEXT.sub("", form).replace("<->", ".").replace("<~>", ".")
    if "<" in text or ">" in text:
        raise AssertionError(f"Unaccounted inline control in {form!r}")
    text = _ALT.sub(r"\1", text)
    text = "".join(text.split())
    if legacy:
        text = text.replace("!", "").replace("%", "")
    return text.lower() if lowercase else text


def _units(word, alphabet):
    if alphabet == "sta":
        return [word[index:index + 2] for index in range(0, len(word), 2)]
    if alphabet == "aaa":
        # The links belong to the compound glyph. A new unlinked stroke starts a new glyph.
        return re.findall(r"[a-z]\d(?:(?::|~)[a-z]\d)*", word)
    if alphabet == "cuva":
        return ["?" if char in ("c", "h") else char for char in word]
    if alphabet != "eva":
        return re.findall(r"@\d{3};|.", word)

    groups = []
    while word:
        initial = word[0]
        if initial == "{":
            end = word.index("}") + 1
        elif initial == "@":
            end = 5
        elif initial in "cs" and word[1:2] == "h":
            end = 2
        elif initial == "c" and word[1:2] in ("f", "k", "p", "t") and word[2:3] == "h":
            end = 3
        else:
            end = 1
        groups.append(word[:end])
        word = word[end:]
    return groups


def _word_sources(ed, records):
    counts = {kind: Counter() for kind in ("words", "glyphs", "characters")}
    long_words = all_spaces = readable_split = literal_characters = normalized_characters = 0
    placeholders = 0
    split_vocabulary = set()
    for locus, profile, form in records:
        plain = _plaintext(form, bool(profile), ed.header == "EvaT")
        # Some early rows contain terminal alignment periods. Remove empty groups.
        split_words = [word for word in re.split("[.,]", plain) if word]
        all_spaces += len(split_words)
        for word in split_words:
            if _UNKNOWN.isdisjoint(_units(word, ed.alphabet)):
                readable_split += 1
                split_vocabulary.add(word)
        for word in filter(None, plain.replace(",", "").split(".")):
            glyphs = _units(word, ed.alphabet)
            if ed.alphabet == "eva":
                raw = word.replace("{", "").replace("}", "")
                characters = re.findall(r"@\d{3};|.", raw)
            else:
                raw = word
                characters = re.findall(r"[a-z]\d", word) if ed.alphabet == "aaa" else glyphs
            long_words += 1
            literal_characters += len(characters)
            if ed.alphabet == "sta":
                normalized_characters += len(re.sub(r"Z1Z1Z1", "Z1", word)) // 2
                placeholders += word == "Z1Z1Z1"
            counts["glyphs"].update(glyph for glyph in glyphs if glyph not in _UNKNOWN)
            counts["characters"].update(char for char in characters if char not in _UNKNOWN)
            if _UNKNOWN.isdisjoint(characters):
                counts["words"][raw] += 1
    return counts, {
        "long_words_including_unreadable": long_words,
        "words_splitting_uncertain_spaces_including_unreadable": all_spaces,
        "readable_words_splitting_uncertain_spaces": readable_split,
        "readable_word_types_splitting_uncertain_spaces": len(split_vocabulary),
        "literal_character_units_including_unreadable": literal_characters,
        "sta_character_units_collapsing_unknown_triples": normalized_characters if ed.alphabet == "sta" else None,
        "whole_sta_unknown_triples": placeholders if ed.alphabet == "sta" else None,
    }


def _table_rows(counter, declared):
    values = set(counter) | declared
    histogram = Counter(counter[value] for value in values)
    place_by_count = {}
    better = 0
    for count in sorted(histogram, reverse=True):
        place_by_count[count] = better + 1
        better += histogram[count]
    return sorted((place_by_count[counter[value]], value, counter[value]) for value in values)


def audit(source_dir, output_dir):
    editions = []
    for ed in EDITIONS:
        source = (source_dir / ed.filename).read_bytes()
        checksum = hashlib.sha256(source).hexdigest()
        records = list(_read_archive(source))
        loci = {loc for loc, _, _ in records}
        folios = {loc.split(".", 1)[0] for loc in loci}
        _assert_match((len(folios), len(loci)), (ed.folios, ed.loci), f"{ed.id} archived locus coverage")
        readings = defaultdict(list)
        for row in records:
            readings[row[1] or ""].append(row)

        with closing(sqlite3.connect(f"{(output_dir / (ed.alphabet + '.sqlite3')).resolve().as_uri()}?mode=ro", uri=True)) as db:
            _assert_match(db.execute("PRAGMA quick_check").fetchone()[0], "ok", ed.alphabet)
            _assert_match(list(db.execute("PRAGMA foreign_key_check")), [], ed.alphabet)
            for profile, subset in sorted(readings.items()):
                name = ed.id + ("-" + profile if profile else "")
                tag = f"{ed.alphabet}/{name}"
                _assert_match(db.execute("SELECT source_sha256, readings FROM editions WHERE id = ?", (name,)).fetchone(),
                              (checksum, len(subset)), tag + " source bytes")
                archived_keys = Counter((loc, reader) for loc, reader, form in subset)
                stored_keys = Counter(db.execute("SELECT locus, transcriber FROM loci WHERE edition = ?", (name,)))
                _assert_match(archived_keys == stored_keys, True, tag + " locus UUIDs and profiles")
                counts, raw_counts = _word_sources(ed, subset)
                report = {"alphabet": ed.alphabet, "edition": name, "source_sha256": checksum,
                          "folios": len({loc.split(".", 1)[0] for loc, _, _ in subset}),
                          "loci": len(archived_keys), **raw_counts}
                inventories = _inventories(ed.alphabet)
                for kind, counter in counts.items():
                    rows = list(db.execute(
                        "SELECT rank, value, count FROM frequency WHERE edition = ? AND kind = ? ORDER BY rank, value",
                        (name, kind),
                    ))
                    recomputed = _table_rows(counter, set(inventories.get(kind, ())))
                    if rows != recomputed:
                        failures = sorted(set(rows).symmetric_difference(recomputed))[:8]
                        raise AssertionError(f"{tag} {kind} ranks disagree: {failures}")
                    report[kind] = {
                        "sum": sum(counter.values()), "ranked_values": len(rows), "top": rows[:10],
                        "ranking_sha256": hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest(),
                    }
                _occurrences(db, counts["words"], name, tag)
                _reference(ed, report)
                if ed.alphabet == "slot" and profile == "c":
                    _assert_match((raw_counts["readable_words_splitting_uncertain_spaces"],
                                   raw_counts["readable_word_types_splitting_uncertain_spaces"]),
                                  (31317, 5105), "Slot concordance paper §2")
                    report["zattera_paper"] = {"readable_tokens": 31317, "readable_types": 5105}
                if ed.alphabet == "eva" and ed.id == "ZL3b":
                    comparison = source_dir.parent.parent / "datasets/simone-glyph-word-counts-v1.zip"
                    if comparison.is_file():
                        report["simone_evidence_atlas_v1"] = _simone_atlas(comparison, records)
                editions.append(report)
    return {"editions": editions}


def _occurrences(db, expected, name, tag):
    actual = dict(db.execute(
        """SELECT w.word, COUNT(*) FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
             WHERE l.edition = ? AND w.readable = 1 GROUP BY w.word""", (name,)
    ))
    _assert_match(actual == expected, True, tag + " word occurrence rows agree with archived source")


def _reference(ed, report):
    key = "CD2a" if ed.id == "CD2a-0" else ed.id
    if ed.alphabet != "sta" or key not in REFERENCE:
        return
    loci, words, characters = REFERENCE[key]
    _assert_match(report["loci"], loci, key + " research loci")
    token_count = report["long_words_including_unreadable"]
    omit_whole_triples = key == "CD2a"
    if omit_whole_triples:
        token_count -= report["whole_sta_unknown_triples"]
    _assert_match(token_count, words, key + " research long words")
    collapse = key in ("CD2a", "FG2a", "IT2a")
    mode = "sta_character_units_collapsing_unknown_triples" if collapse else "literal_character_units_including_unreadable"
    _assert_match(report[mode], characters, key + " research character units")
    report["published_table_9"] = {"loci": loci, "long_words": words, "sta_character_units": characters,
                                   "word_count_mode": ("omit_whole_unknown_triples" if omit_whole_triples
                                                       else "include_unreadable"),
                                   "character_count_mode": mode}


def _simone_atlas(path, records):
    """Compare every published word and unsegmented glyph under the atlas's policy."""
    plain = []
    for _, _, source in records:
        reading = _plaintext(source.replace("<~>", ""), False, False)
        reading = re.sub(r"@\d{3};", "?", reading).translate(str.maketrans("", "", "{}'"))
        plain.append(reading)

    def published(archive, filename, key, **fields):
        content = archive.read(f"voynich-glyph-word-counts-v1/{filename}").decode("utf-8")
        return {row[key]: int(row["count"]) for row in csv.DictReader(content.splitlines())
                if row["transliteration"] == "ZL3b" and all(row[name] == val for name, val in fields.items())}

    report = {}
    with ZipFile(path) as archive:
        for spacing, prefix in (("split_spaces", ""), ("join_uncertain", "certain_spaces/")):
            separator = "." if spacing == "split_spaces" else ""
            words = Counter(word for line in plain for word in line.replace(",", separator).split(".") if word)
            characters = Counter()
            for word, count in words.items():
                for glyph in word:
                    characters[glyph] += count
            external_words = published(archive, prefix + "word_by_all.csv", "word")
            external_chars = published(archive, prefix + "glyph_by_all.csv", "glyph", unit="U0")
            _assert_match(words == external_words, True, f"Simone Evidence Atlas {spacing} word counts")
            _assert_match(characters == external_chars, True, f"Simone Evidence Atlas {spacing} U0 character counts")
            report[spacing] = {"word_tokens": sum(words.values()), "distinct_word_values": len(words),
                               "u0_character_tokens": sum(characters.values()), "distinct_u0_values": len(characters)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "EXTERNALRESEARCH/corpora/ivtff")
    parser.add_argument("--database", type=Path, default=ROOT / "data")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = audit(args.source, args.database)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    benchmarks = sum("published_table_9" in edition for edition in report["editions"])
    print(f"Verified all word, glyph and character ranks across {len(report['editions'])} editions and profiles.")
    print(f"Matched the published loci, long-word, and STA character totals for {benchmarks} Table 9 editions.")


if __name__ == "__main__":
    main()
