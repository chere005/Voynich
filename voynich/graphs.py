"""Analyze neighboring words and per-folio frequency in one transcription edition."""

from contextlib import closing

from .sources import DEFAULT_ALPHABET

_SCOPE = "l.edition = :edition AND (:folio = '' OR l.folio = :folio) AND (:language = '' OR json_extract(l.metadata, '$.L') = :language)"
_EDGES = f"""
WITH anchor AS (
    SELECT w.locus_id, w.position, w.break_before, l.folio, l.locus
    FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
    WHERE {_SCOPE} AND w.word = :word AND w.readable = 1
      AND (:include_uncertain OR w.certain)
), neighbor AS (
    SELECT 'before' AS direction, w.word, a.folio, a.locus
    FROM anchor AS a JOIN word_occurrences AS w ON w.locus_id = a.locus_id AND w.position = a.position - 1
    WHERE NOT a.break_before AND w.readable = 1 AND (:include_uncertain OR w.certain)
    UNION ALL
    SELECT 'after', w.word, a.folio, a.locus
    FROM anchor AS a JOIN word_occurrences AS w ON w.locus_id = a.locus_id AND w.position = a.position + 1
    WHERE NOT w.break_before AND w.readable = 1 AND (:include_uncertain OR w.certain)
)
SELECT direction, word, COUNT(*) AS count, COUNT(DISTINCT folio) AS folios, MIN(locus) AS locus
FROM neighbor GROUP BY direction, word ORDER BY count DESC, word, direction
"""
_FOLIOS = f"""
SELECT l.folio, COUNT(w.position) AS tokens,
       COUNT(CASE WHEN w.word = :word THEN 1 END) AS count,
       COUNT(CASE WHEN w.word = :compare THEN 1 END) AS comparison_count
FROM loci AS l LEFT JOIN word_occurrences AS w
    ON w.locus_id = l.id AND w.readable = 1 AND (:include_uncertain OR w.certain)
WHERE {_SCOPE}
GROUP BY l.folio ORDER BY MIN(l.id)
"""


def _validate_folio(db, edition, folio):
    if folio and not db.execute("SELECT 1 FROM loci WHERE edition = ? AND folio = ? LIMIT 1", (edition, folio)).fetchone():
        raise ValueError("That folio is absent from the selected edition")


def word_graph(research, *, word, mode="neighbors", alphabet=DEFAULT_ALPHABET, edition=None, compare="",
               folio="", language="", include_uncertain=False, limit=7):
    if not word or len(word) > 160 or any(character.isspace() for character in word):
        raise ValueError("Enter a transcription word of up to 160 characters")
    if len(compare) > 160 or any(character.isspace() for character in compare):
        raise ValueError("Enter one comparison word of up to 160 characters")
    if mode not in ("neighbors", "folios") or language not in ("", "A", "B") or not 1 <= limit <= 12:
        raise ValueError("Choose a graph mode, Currier group, and a limit from 1 to 12")
    with closing(research._open(alphabet)) as db:
        edition = research._edition(db, edition)
        options = dict(edition=edition, word=word, compare=compare, folio=folio, language=language,
                       include_uncertain=include_uncertain)
        _validate_folio(db, edition, folio)
        pages = [dict(row) for row in db.execute(_FOLIOS, options)]
        edges = list(db.execute(_EDGES, options)) if mode == "neighbors" else []
    for page in pages:
        page["rate"] = 1000 * page["count"] / page["tokens"] if page["tokens"] else 0
        page["comparison_rate"] = 1000 * page["comparison_count"] / page["tokens"] if page["tokens"] else 0
    return {
        "mode": mode, "alphabet": alphabet, "edition": edition, "word": word, "compare": compare,
        "folio": folio, "language": language, "include_uncertain": include_uncertain,
        "occurrences": sum(page["count"] for page in pages), "compared_occurrences": sum(page["comparison_count"] for page in pages),
        "surfaces": sum(page["count"] > 0 for page in pages), "tokens": sum(page["tokens"] for page in pages),
        "folios": pages if mode == "folios" else [],
        "before": [dict(row) for row in edges if row["direction"] == "before"][:limit],
        "after": [dict(row) for row in edges if row["direction"] == "after"][:limit],
    }
