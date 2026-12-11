"""Read Intermediate Voynich Transliteration File Format sources without losing the readings."""

from __future__ import annotations

import re
from dataclasses import dataclass

BASIC_CHARACTERS = "'abcdefghijklmnopqrstuvxyz"
JOINS = ("cfh", "ckh", "cph", "cth", "ch", "sh")

_HEADER = re.compile(r"^#=IVTFF (\S{4}) ([12]\.\d)(?: .*)?$")
_PAGE = re.compile(r"^<(f\d+[rv]\d*|fRos)>\s*(.*)$")
_LOCUS = re.compile(r"^<((f\d+[rv]\d*|fRos)\.\d{1,3}[a-z]?,[!@+*=&~/][A-Z][a-z0-9])(?:;([^>]))?>\s*(.*)$")
_VARS = re.compile(r"\$([A-Z])=([A-Za-z0-9@])")
_TAGS = re.compile(r"<@([A-Z])=([A-Za-z0-9@])>")
_EVA_CODES = re.compile(r"@[1-2]\d{2};|.", re.DOTALL)
_READING = re.compile(r"\[([^\[\]]*)\]")
_CONTROLS = re.compile(r"<[^>]*>")
_STA_CODE = re.compile(r"[A-Z][0-9a-z]")
_AAA_STROKE = r"[a-z][0-9]"
_AAA_STROKES = re.compile(_AAA_STROKE)
_AAA_GLYPHS = re.compile(_AAA_STROKE + r"(?:[:~]" + _AAA_STROKE + r")*")
_EVA_GLYPH = re.compile(r"\{[^{}]+\}|@[1-2]\d{2};|" + "|".join(JOINS) + r"|.", re.DOTALL)
UNKNOWN_CODES = ("?", "Z1", "Z5", "z0")


@dataclass(frozen=True)
class Locus:
    id: str
    folio: str
    transcriber: str | None
    raw: str
    source_line: int
    metadata: dict[str, str]


@dataclass(frozen=True)
class Token:
    raw: str
    text: str
    glyphs: tuple[str, ...]
    characters: tuple[str, ...]
    certain: bool
    readable: bool
    break_before: bool


def read_ivtff(data: bytes, expected_header: str) -> list[Locus]:
    """Decode corpus rows. Fail with a source line if a noncomment would be lost."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    source = iter(enumerate(text.split("\n"), 1))
    header = _HEADER.fullmatch(next(source, (1, ""))[1].rstrip("\r"))
    if not header or header[1] != expected_header:
        raise ValueError(f"Expected IVTFF alphabet {expected_header} in the first line")

    folio = None
    metadata = {}
    loci = []
    seen = set()
    for number, physical in source:
        line = physical.rstrip()
        if not line.strip() or line.startswith("#"):
            continue
        page = _PAGE.fullmatch(line)
        if page:
            folio = page[1]
            metadata = dict(_VARS.findall(page[2]))
            continue
        reading = _LOCUS.fullmatch(line)
        if not reading or reading[2] != folio:
            raise ValueError(f"Line {number}: invalid IVTFF locus or missing page header: {line[:100]}")
        key, _, transcriber, raw = reading.groups()
        if (key, transcriber) in seen:
            raise ValueError(f"Line {number}: duplicate locus {key}, {transcriber}")
        seen.add((key, transcriber))
        while raw.endswith("/"):
            _, continuation = next(source, (0, ""))
            if not continuation.startswith("/"):
                raise ValueError(f"Line {number}: missing IVTFF continuation")
            raw = raw[:-1].rstrip() + continuation[1:].strip()
        metadata.update(_TAGS.findall(raw))
        loci.append(Locus(key, folio, transcriber, raw, number, metadata.copy()))
    return loci


def tokenize(raw: str, alphabet: str, header: str, legacy: bool = False, split_uncertain: bool = False) -> list[Token]:
    """Apply preferred readings and count only definite separators as word boundaries.

    With split_uncertain, a comma (uncertain space) also ends a word."""
    line = _CONTROLS.sub(lambda m: "\x01" if m[0] in ("<->", "<~>") else "", raw)
    if legacy:
        line = line.translate(str.maketrans("", "", "!%"))
    line = re.sub(r"\s+", "", line)
    # Protect preferred alternatives from the split. Some contain a word space.
    alternatives = []

    def choose(match):
        alternatives.append(match[0])
        return "\x02" + str(len(alternatives) - 1) + "\x03"

    line = _READING.sub(choose, line)
    if "[" in line or "]" in line:
        raise ValueError(f"Unclosed IVTFF alternative reading: {raw}")
    groups = re.split(r"([.\x01])", line)
    tokens = []
    interrupted = False
    for group in groups:
        if group == "\x01":
            interrupted = True
            continue
        if not group or group == ".":
            continue
        original = re.sub(r"\x02(\d+)\x03", lambda m: alternatives[int(m[1])], group)
        preferred = _READING.sub(lambda m: m[1].split(":")[0], original)
        for word in re.split(r"[.,]", preferred) if split_uncertain else preferred.split("."):
            cleaned = word if split_uncertain else word.replace(",", "")
            if not cleaned:
                continue
            if header == "EvaT":
                cleaned = cleaned.lower()
            glyphs, characters = units(cleaned, alphabet)
            readable = not any(code in UNKNOWN_CODES for code in characters)
            tokens.append(Token(original, cleaned.replace("{", "").replace("}", ""), glyphs, characters,
                                readable and "[" not in original and "," not in original,
                                readable, interrupted))
            interrupted = False
    return tokens


def units(word: str, alphabet: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if alphabet == "sta":
        pairs = tuple(_STA_CODE.findall(word))
        if "".join(pairs) != word:
            raise ValueError(f"Invalid STA-1 code sequence: {word}")
        return pairs, pairs
    if alphabet == "aaa":
        glyphs = tuple(_AAA_GLYPHS.findall(word))
        if "".join(glyphs) != word:
            raise ValueError(f"Invalid AAA stroke sequence: {word}")
        return glyphs, tuple(_AAA_STROKES.findall(word))
    if alphabet == "cuva":
        # The published conversion sometimes passes isolated EVA c or h
        # through unchanged. Preserve the source word but mark those positions unreadable in Cuva.
        codes = tuple(char if char not in "ch" else "?" for char in word)
        return codes, codes
    if alphabet == "eva":
        glyphs = tuple(_EVA_GLYPH.findall(word))
        if any(glyph in ("{", "}") for glyph in glyphs):
            raise ValueError(f"Unclosed EVA ligature: {word}")
        characters = tuple(_EVA_CODES.findall(word.replace("{", "").replace("}", "")))
    else:
        characters = tuple(_EVA_CODES.findall(word))
        glyphs = characters
    if any(c in "[]{}:;@<>/" for c in characters):
        raise ValueError(f"Invalid IVTFF character escape: {word}")
    for code in characters:
        if code.startswith("@") and not 128 <= int(code[1:4]) <= 255:
            raise ValueError(f"Out-of-range IVTFF character escape: {code}")
    return glyphs, characters
