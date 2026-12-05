"""Query Voynich transliterations, parse Basic EVA, and synthesize attested contexts."""

from __future__ import annotations

import random
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .ivtff import BASIC_GLYPHS, is_basic_word, units
from .sources import ALPHABETS, DEFAULT_ALPHABET, DEFAULT_EDITION

__all__ = ["BASIC_GLYPHS", "Research"]
_DATA = Path(__file__).resolve().parent.parent / "data"
_KINDS = frozenset(("words", "glyphs", "characters"))
_INPUT_WORD = re.compile(r"[^\s.]+")


class Research:
    def __init__(self, data_dir: Path = _DATA):
        self.data_dir = Path(data_dir)

    def _open(self, alphabet):
        if alphabet not in ALPHABETS:
            raise ValueError("Unknown transliteration alphabet")
        uri = (self.data_dir / f"{alphabet}.sqlite3").resolve().as_uri()
        db = sqlite3.connect(uri + "?mode=ro&immutable=1", uri=True)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _edition(db, edition):
        if edition:
            row = db.execute("SELECT id FROM editions WHERE id = ?", (edition,)).fetchone()
        else:
            row = db.execute("SELECT id FROM editions WHERE is_default = 1").fetchone()
        if not row:
            raise ValueError("Unknown edition for this alphabet")
        return row[0]

    @staticmethod
    def _page(limit, offset):
        if not 1 <= limit <= 500 or offset < 0:
            raise ValueError("Use a page size of 1–500 and an offset of zero or greater")

    def catalog(self):
        alphabets = []
        for alphabet, label in ALPHABETS.items():
            with closing(self._open(alphabet)) as db:
                editions = [
                    dict(row)
                    for row in db.execute(
                        """SELECT id, label, source_url, folios, loci, readings, words, glyphs,
                                  characters, unique_words, unique_glyphs, is_default AS 'default',
                                  source_sha256, profile
                           FROM editions ORDER BY is_default DESC, rowid"""
                    )
                ]
            for edition in editions:
                edition["default"] = bool(edition["default"])
            alphabets.append({"id": alphabet, "label": label, "editions": editions})
        return {"default_alphabet": DEFAULT_ALPHABET, "default_edition": DEFAULT_EDITION, "alphabets": alphabets}

    def rankings(self, alphabet=DEFAULT_ALPHABET, edition=None, kind="words", limit=100, offset=0, query=""):
        self._page(limit, offset)
        if kind not in _KINDS:
            raise ValueError("Choose words, glyphs, or characters")
        with closing(self._open(alphabet)) as db:
            edition = self._edition(db, edition)
            total = db.execute(
                "SELECT COUNT(*) FROM frequency WHERE edition = ? AND kind = ? AND instr(value, ?) > 0",
                (edition, kind, query),
            ).fetchone()[0]
            rows = [
                dict(row)
                for row in db.execute(
                    """SELECT rank, value, count FROM frequency
                       WHERE edition = ? AND kind = ? AND instr(value, ?) > 0
                       ORDER BY rank, value LIMIT ? OFFSET ?""", (edition, kind, query, limit, offset)
                )
            ]
        return {"alphabet": alphabet, "edition": edition, "kind": kind, "total": total, "rows": rows}

    def occurrences(self, word, alphabet=DEFAULT_ALPHABET, edition=None, limit=25, offset=0):
        self._page(limit, offset)
        with closing(self._open(alphabet)) as db:
            edition = self._edition(db, edition)
            total = db.execute(
                """SELECT COUNT(*) FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
                   WHERE l.edition = ? AND w.word = ? AND w.readable = 1""", (edition, word)
            ).fetchone()[0]
            rows = [
                dict(row)
                for row in db.execute(
                    """SELECT l.folio, l.locus, l.raw AS text, w.position, w.certain, l.transcriber,
                              (SELECT group_concat(token.word, ' ') FROM (
                                  SELECT reading.word FROM word_occurrences AS reading
                                  WHERE reading.locus_id = l.id ORDER BY reading.position
                              ) AS token) AS reading
                       FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
                       WHERE l.edition = ? AND w.word = ? AND w.readable = 1
                       ORDER BY w.locus_id, w.position LIMIT ? OFFSET ?""", (edition, word, limit, offset)
                )
            ]
        return {"word": word, "alphabet": alphabet, "edition": edition, "total": total, "rows": rows}

    def parse(self, text):
        """Parse a Basic EVA word sequence and report its ZL3b attestations."""
        if not isinstance(text, str) or len(text) > 12000:
            raise ValueError("Enter at most 12,000 characters of Basic EVA")
        with closing(self._open(DEFAULT_ALPHABET)) as db:
            return self._parse(db, text)

    @staticmethod
    def _parse(db, text):
        words, errors = [], []
        for match in _INPUT_WORD.finditer(text):
            original = match[0]
            word = original.lower()
            if not original.isascii() or not is_basic_word(word):
                errors.append({"value": original, "position": match.start(),
                               "message": "Expected Basic EVA letters or the apostrophe glyph"})
                continue
            glyphs, _ = units(word, DEFAULT_ALPHABET)
            row = db.execute(
                "SELECT count FROM frequency WHERE edition = ? AND kind = 'words' AND value = ?",
                (DEFAULT_EDITION, word),
            ).fetchone()
            words.append({"value": word, "glyphs": list(glyphs), "known": bool(row),
                          "count": row[0] if row else 0, "position": match.start()})
        if not words and not errors:
            errors.append({"value": "", "position": 0, "message": "Enter at least one Basic EVA word"})
        return {"valid": not errors, "words": words, "errors": errors,
                "canonical": " ".join(word["value"] for word in words)}

    @staticmethod
    def _neighbors(db, direction, word, adjacent, exclude, used, keep_evidence=False):
        if adjacent is None:
            value, query = (
                ("first", "second = ?") if direction == "left" else ("second", "first = ?")
            )
            args = [word]
        else:
            value, query = (
                ("first", "second = ? AND third = ?") if direction == "left"
                else ("third", "second = ? AND first = ? AND third IS NOT NULL")
            )
            args = [word, adjacent]
        # The expressions above are fixed SQL column names and conditions.
        if exclude:
            query += " AND c.folio <> ?"
            args.append(exclude)
        rows = db.execute(
            f"""SELECT {value} AS word, c.folio, l.locus, c.position
                FROM context_evidence AS c JOIN loci AS l ON l.id = c.locus_id
                WHERE {query} ORDER BY c.folio, c.locus_id, c.position""", args,
        )
        grouped = defaultdict(CounterByFolio)
        for row in rows:
            grouped[row["word"]].add(row, direction == "right" and adjacent is not None)
        choices = []
        for neighbor, items in grouped.items():
            folios = sorted(items.examples)
            examples = [items.examples[page] for page in folios[:5]]
            choices.append({"word": neighbor, "count": items.count, "folios": folios, "examples": examples,
                            "order": 2 if adjacent is None else 3,
                            "new_folios": len(set(folios) - used)})
            if keep_evidence:
                choices[-1]["evidence"] = items.examples
        return sorted(choices, key=lambda item: (-len(item["folios"]), -item["count"], item["word"]))

    def context(self, word, exclude=None, before=3, after=3, seed=None):
        if not isinstance(word, str) or not word.strip().isascii() or not is_basic_word(word.strip().lower()):
            raise ValueError("Use one starting word in Basic EVA")
        if not all(isinstance(length, int) and 0 <= length <= 30 for length in (before, after)):
            raise ValueError("Use between zero and 30 words on each side")
        word = word.strip().lower()
        rng = random.Random(seed)
        with closing(self._open(DEFAULT_ALPHABET)) as db:
            parsed = self._parse(db, word)
            if not parsed["words"][0]["known"]:
                raise ValueError("The starting word does not occur in ZL3b")
            if exclude and not db.execute(
                "SELECT 1 FROM loci WHERE edition = ? AND folio = ? LIMIT 1", (DEFAULT_EDITION, exclude),
            ).fetchone():
                raise ValueError("Unknown ZL3b folio to exclude")
            message = [word]
            trace = []
            used = set()
            neighbors = {direction: self._neighbors(db, direction, word, None, exclude, used)
                         for direction in ("left", "right")}
            edges = list(db.execute(
                """SELECT DISTINCT first, second FROM context_evidence
                   WHERE ? IS NULL OR folio <> ?""", (exclude, exclude),
            )) if before or after else []
            for direction, length in (("left", before), ("right", after)):
                edge = 0 if direction == "left" else -1
                outward = edges if direction == "right" else [(right, left) for left, right in edges]
                paths = _path_lengths(outward, length)
                while length and word not in paths[length]:
                    length -= 1
                for remaining in range(length - 1, -1, -1):
                    previous = message[edge]
                    adjacent = message[1 if edge == 0 else -2] if len(message) > 1 else None
                    choices = self._neighbors(db, direction, previous, adjacent, exclude, used, True)
                    if remaining:
                        choices = [item for item in choices if item["word"] in paths[remaining]]
                    if adjacent is not None and not any(item["new_folios"] for item in choices):
                        pairs = self._neighbors(db, direction, previous, None, exclude, used, True)
                        if remaining:
                            pairs = [item for item in pairs if item["word"] in paths[remaining]]
                        if not choices or any(item["new_folios"] for item in pairs):
                            choices = pairs
                    if not choices:
                        break
                    fresh = [item for item in choices if item["new_folios"]]
                    if fresh:
                        choices = fresh
                    weights = [item["count"] ** 0.5 + 2 * item["new_folios"] for item in choices]
                    result = rng.choices(choices, weights=weights, k=1)[0]
                    candidates = [page for page in result["folios"] if page not in used]
                    page = rng.choice(candidates or result["folios"])
                    citation = result.pop("evidence")[page]
                    used.add(page)
                    if edge == 0:
                        message.insert(0, result["word"])
                    else:
                        message.append(result["word"])
                    trace.append({**result, "direction": direction, "from": previous, "to": result["word"],
                                  "context_word": adjacent if result["order"] == 3 else None,
                                  "selected_folio": page, "selected_evidence": citation})
            generated = " ".join(message)
            parsed = self._parse(db, generated)
            if not parsed["valid"] or not all(item["known"] for item in parsed["words"]):
                raise RuntimeError("Generated words failed the EVA round-trip")
        return {"anchor": word, **neighbors, "generated": generated, "trace": trace, "parse": parsed}


def _path_lengths(edges, length):
    """List words that have enough attested outgoing edges to finish each length."""
    paths = [set()]
    if length:
        paths.append({start for start, _ in edges})
    for _ in range(2, length + 1):
        previous = paths[-1]
        paths.append({start for start, end in edges if end in previous})
        if paths[-1] == previous:
            paths.extend([previous] * (length + 1 - len(paths)))
            break
    return paths


class CounterByFolio:
    def __init__(self):
        self.count = 0
        self.examples = {}

    def add(self, row, shift_position):
        self.count += 1
        page = row["folio"]
        if page not in self.examples:
            self.examples[page] = {"folio": page, "locus": row["locus"], "position": row["position"] + shift_position}
