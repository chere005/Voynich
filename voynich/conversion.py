"""Reversible EVA segmentation and source-backed notation conversion."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import re
from zipfile import ZipFile

from .ivtff import BASIC_CHARACTERS, units
from .sources import ALPHABETS

_SEPARATOR = re.compile(r"([.,\s]+)")
_ESCAPE_OR_LIGATURE = re.compile(r"\{[^{}]+\}|@[12][0-9]{2};")
_EVA_CHARACTERS = frozenset(BASIC_CHARACTERS + "I?")
_LOCUS = re.compile(r"(f(?:[0-9]{1,3}[rv][0-9]{0,3}|Ros))\.[0-9]{1,3}[a-z]?(?:,[!@+*=&~/][A-Z][a-z0-9])?")
_RULE_ARCHIVE = Path(__file__).resolve().parent.parent / "EXTERNALRESEARCH/specifications/bitfiles.zip"
_PLAIN_LIMIT = 5000
_RULES = {
    "eva-cuva": ("Eva-Cuva.bit", "EVA", "Cuva"),
    "currier-eva": ("Curr-Eva_def.bit", "Currier", "EVA"),
    "fsg-eva": ("FSG-Eva_def.bit", "FSG", "EVA"),
    "sta-eva": ("STA-Eva_def.bit", "STA-1", "Extended EVA"),
    "sta-aaa": ("STA-aaa.bit", "STA-1", "AAA strokes"),
}


def _glyphs(word):
    glyphs, characters = units(word, "eva")
    if any(char not in _EVA_CHARACTERS and not _ESCAPE_OR_LIGATURE.fullmatch(char) for char in characters):
        raise ValueError(f"Invalid EVA word {word!r}. Use transliterated letters, ? or an IVTFF @nnn; code.")
    return glyphs


def _segments(text):
    words = 0
    glyphs = 0
    parts = _SEPARATOR.split(text)
    for at in range(0, len(parts), 2):
        word = parts[at]
        if not word:
            continue
        grouped = _glyphs(word)
        parts[at] = "·".join(grouped)
        words += 1
        glyphs += len(grouped)
    if not words:
        raise ValueError("Enter at least one EVA word.")
    return "".join(parts), words, glyphs


def convert(text, mode="segment"):
    """Return a reversible EVA representation or a published forward substitution."""
    limit = _PLAIN_LIMIT * 2 if mode == "join" else _PLAIN_LIMIT
    if not isinstance(text, str) or not text.strip() or len(text) > limit:
        raise ValueError(f"Enter between 1 and {limit:,} characters.")
    if mode == "segment":
        output, words, glyphs = _segments(text)
        return {"mode": mode, "output": output, "eva": text, "words": words, "glyphs": glyphs}
    if mode == "join":
        output = text.replace("·", "")
        if len(output) > _PLAIN_LIMIT:
            raise ValueError(f"The joined EVA text exceeds {_PLAIN_LIMIT:,} characters.")
        segmented, words, glyphs = _segments(output)
        if segmented != text:
            raise ValueError("Use one middle dot (·) between EVA glyphs. Joined signs such as ch stay together.")
        return {"mode": mode, "output": output, "eva": output, "words": words, "glyphs": glyphs}
    if mode not in _RULES:
        raise ValueError("Choose a supported conversion.")
    return _apply_rules(text, mode)


@lru_cache(maxsize=len(_RULES))
def _published_rules(filename):
    with ZipFile(_RULE_ARCHIVE) as archive:
        rows = archive.read(filename).decode("ascii").splitlines()[4:]
    pairs = [tuple(row.split()) for row in rows if row.strip()]
    if any(len(pair) != 2 or not re.fullmatch(r"[a-zA-Z0-9]+", pair[0]) for pair in pairs):
        raise RuntimeError("Unsupported structure in the archived Bitrans rule file")
    if len({pair[0] for pair in pairs}) != len(pairs):
        raise RuntimeError("Duplicate inputs in the archived Bitrans rule file")
    return sorted(pairs, key=lambda pair: -len(pair[0]))


def _word_substitution(word, rules, residual, merged):
    # Bitrans tries every occurrence of each rule in decreasing priority before
    # moving to a shorter rule. Covered bytes are unavailable to subsequent rules.
    used = [False] * len(word)
    applied = {}
    for special in _ESCAPE_OR_LIGATURE.finditer(word):
        start, end = special.span()
        used[start:end] = [True] * (end - start)
        applied[start] = (end, special[0])
        residual[special[0]] += 1
    for source, target in rules:
        start = word.find(source)
        while start >= 0:
            end = start + len(source)
            if not any(used[start:end]):
                used[start:end] = [True] * len(source)
                applied[start] = (end, target)
                if target in merged:
                    merged[target]["used"] += 1
            start = word.find(source, end)
    result = []
    at = 0
    while at < len(word):
        if at in applied:
            at, target = applied[at]
        else:
            target = word[at]
            at += 1
            residual[target] += 1
        result.append(target)
    return "".join(result)


def _apply_rules(text, mode):
    if re.search(r"[<>\[\]]", text):
        raise ValueError("Use the plain transcription for substitution. Parallel readings keep the full IVTFF markup.")
    filename, source, target = _RULES[mode]
    rules = _published_rules(filename)
    target_inputs = {}
    for key, value in rules:
        target_inputs.setdefault(value, []).append(key)
    merged = {value: {"output": value, "inputs": keys, "used": 0}
              for value, keys in target_inputs.items() if len(keys) > 1}
    parts = _SEPARATOR.split(text)
    residual = Counter()
    for at in range(0, len(parts), 2):
        parts[at] = _word_substitution(parts[at], rules, residual, merged)
    # The archived AAA edition retains ~ between close strokes. The generic
    # Bitrans renderer otherwise expands its separator marker to a word space.
    return {"mode": mode, "input_system": source, "output_system": target, "rule_file": filename,
            "output": "".join(parts), "reversible": False,
            "unmapped": [{"value": value, "count": count} for value, count in residual.most_common()],
            "mergers": [item for item in merged.values() if item["used"]]}


_READING_QUERY = """
SELECT l.id, l.folio, l.locus, l.raw, l.source_line,
       e.id AS edition, e.label, e.source_url, e.profile, e.source_file
FROM loci AS l JOIN editions AS e ON e.id = l.edition
WHERE l.folio = ? AND (l.locus = ? OR l.locus LIKE ?)
ORDER BY e.is_default DESC, e.rowid, l.id
"""


def parallel_readings(research, locus):
    """Find separate readings anchored to a whole IVTFF locus."""
    locus = locus.strip() if isinstance(locus, str) else ""
    if locus.startswith("<") and locus.endswith(">"):
        locus = locus[1:-1]
    match = _LOCUS.fullmatch(locus)
    if not match:
        raise ValueError("Enter an IVTFF locus such as f1r.12 or f1r.12,+P0.")
    folio = match[1]
    # A shortened identifier may match several classifications. Return each
    # full identifier so adjacent readings are never silently equated.
    prefix = locus + ",%" if "," not in locus else locus
    groups = []
    for alphabet, label in ALPHABETS.items():
        readings = []
        with closing(research._open(alphabet)) as database:
            for reading in database.execute(_READING_QUERY, (folio, locus, prefix)):
                record = dict(reading)
                source_id = record.pop("id")
                tokens = database.execute("SELECT word FROM word_occurrences WHERE locus_id = ? ORDER BY position",
                                          (source_id,))
                record["text"] = " ".join(token[0] for token in tokens)
                readings.append(record)
        if readings:
            groups.append({"alphabet": alphabet, "label": label, "readings": readings})
    if not groups:
        raise ValueError("No archived reading has that locus identifier.")
    return {"locus": locus, "folio": folio, "groups": groups,
            "count": sum(len(group["readings"]) for group in groups)}
