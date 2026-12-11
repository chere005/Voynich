"""Query transliteration rankings and word occurrences from the built databases."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .sources import ALPHABETS, DEFAULT_ALPHABET, DEFAULT_EDITION

__all__ = ["Research"]
_DATA = Path(__file__).resolve().parent.parent / "data"
_KINDS = frozenset(("words", "glyphs", "characters"))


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
