"""Analyze word positions and attested transitions in one transcription edition."""

from collections import Counter, defaultdict, deque
from contextlib import closing
from itertools import groupby
from json import dumps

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
_TOKENS = f"""
SELECT t.locus_id, t.position, t.word, t.readable, t.certain, t.break_before, l.folio, l.locus
FROM word_occurrences AS t JOIN loci AS l ON l.id = t.locus_id
WHERE {_SCOPE}
"""
_TOKEN_ORDER = "ORDER BY t.locus_id, t.position"
_CONTEXTS = _TOKENS + """
AND t.locus_id IN (
    SELECT w.locus_id FROM word_occurrences AS w WHERE w.word = :word AND w.readable = 1
      AND (:include_uncertain OR w.certain)
)
""" + _TOKEN_ORDER
_COUNT_READABLE_WORDS = f"""
SELECT w.word, COUNT(*) AS count
FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
WHERE {_SCOPE} AND w.readable = 1 AND (:include_uncertain OR w.certain)
"""
_WORD_COUNTS = _COUNT_READABLE_WORDS + "GROUP BY w.word ORDER BY count DESC, w.word"
_VISIBLE_WORD_COUNTS = _COUNT_READABLE_WORDS + """
AND w.word IN (SELECT value FROM json_each(:visible_words))
GROUP BY w.word ORDER BY count DESC, w.word
"""


def _windows(rows, window, include_uncertain):
    minimum = window or 2
    maximum = window or 5
    for _, locus_rows in groupby(rows, key=lambda row: row['locus_id']):
        recent = deque(maxlen=maximum)
        for row in locus_rows:
            if row['break_before'] or (recent and row['position'] != recent[-1]['position'] + 1):
                recent.clear()
            if not row['readable'] or (not include_uncertain and not row['certain']):
                recent.clear()
                continue
            recent.append(row)
            if len(recent) >= minimum:
                tokens = tuple(recent)
                for width in range(minimum, len(tokens) + 1):
                    yield tokens[-width:]


def _hyperedges(db, options, window):
    groups = {}
    word = options['word']
    for tokens in _windows(db.execute(_CONTEXTS, options), window, options['include_uncertain']):
        sequence = [token['word'] for token in tokens]
        members = tuple(sorted(set(sequence)))
        if word not in members or len(members) < 3:
            continue
        first = tokens[0]
        group = groups.setdefault(members, {'members': members, 'count': 0, 'examples': {}})
        group['count'] += 1
        group['examples'].setdefault(first['folio'], {
            'folio': first['folio'], 'locus': first['locus'], 'position': first['position'],
            'anchor_position': tokens[sequence.index(word)]['position'], 'sequence': sequence,
        })
    ranked = [{**group, 'folios': len(group['examples']), 'examples': list(group['examples'].values())[:5]}
              for group in groups.values()]
    return sorted(ranked, key=lambda group: (-group['count'], -group['folios'], group['members']))


def _validate_folio(db, edition, folio):
    if folio and not db.execute("SELECT 1 FROM loci WHERE edition = ? AND folio = ? LIMIT 1", (edition, folio)).fetchone():
        raise ValueError("That folio is absent from the selected edition")


def _corpus_evidence(windows, members, ordered):
    key = tuple if ordered else set
    members = key(members)
    count = 0
    folios = set()
    examples = []
    for tokens in windows:
        sequence = [token['word'] for token in tokens]
        if key(sequence) != members:
            continue
        count += 1
        first = tokens[0]
        folio = first['folio']
        if folio not in folios and len(examples) < 5:
            examples.append({'folio': folio, 'locus': first['locus'], 'position': first['position'],
                             'sequence': sequence})
        folios.add(folio)
    return {'count': count, 'folios': len(folios), 'examples': examples}


def corpus_hypergraph(research, *, alphabet=DEFAULT_ALPHABET, edition=None, window=3, folio='', language='',
                      include_uncertain=False, members=None, ordered=False):
    """Count contiguous windows by membership or by exact sequence, with optional evidence."""
    if window not in (0, 2, 3, 4, 5):
        raise ValueError('Choose all contexts or a context of 2, 3, 4, or 5 words')
    if language not in ('', 'A', 'B'):
        raise ValueError('Choose Currier A, Currier B, or all groups')
    with closing(research._open(alphabet)) as db:
        edition = research._edition(db, edition)
        _validate_folio(db, edition, folio)
        options = dict(edition=edition, folio=folio, language=language, include_uncertain=include_uncertain)
        words = [list(row) for row in db.execute(_WORD_COUNTS, options)]
        metadata = {'alphabet': alphabet, 'edition': edition, 'folio': folio, 'language': language,
                    'include_uncertain': include_uncertain, 'window': window, 'ordered': ordered}
        windows = _windows(db.execute(_TOKENS + _TOKEN_ORDER, options), window, include_uncertain)
        if members is not None:
            if not 1 <= len(members) <= (window or 5) or any(not 0 <= index < len(words) for index in members):
                raise ValueError('Choose word indices from this corpus')
            if ordered and (len(members) < 2 or (window and len(members) != window)):
                raise ValueError('Choose an ordered sequence that matches the context size')
            if not ordered and len(set(members)) != len(members):
                raise ValueError('Choose distinct word indices from this corpus')
            return {**metadata, **_corpus_evidence(windows, (words[index][0] for index in members), ordered)}

        word_ids = {word: index for index, (word, _) in enumerate(words)}
        counts = Counter()
        folios_by_group = defaultdict(set)
        surfaces = set()
        for tokens in windows:
            indices = tuple(word_ids[token['word']] for token in tokens)
            if not ordered:
                indices = tuple(sorted(set(indices)))
            folio = tokens[0]['folio']
            counts[indices] += 1
            folios_by_group[indices].add(folio)
            surfaces.add(folio)

    edges = [[list(indices), count, len(folios_by_group[indices])] for indices, count in counts.items()]
    edges.sort(key=lambda edge: (-edge[1], -edge[2], edge[0]))
    return {**metadata, 'words': words, 'edges': edges, 'windows': sum(counts.values()),
            'tokens': sum(count for _, count in words), 'surfaces': len(surfaces)}


def word_graph(research, *, word, mode="neighbors", alphabet=DEFAULT_ALPHABET, edition=None, compare="",
               folio="", language="", include_uncertain=False, limit=7, window=3):
    if not word or len(word) > 160 or any(character.isspace() for character in word):
        raise ValueError("Enter a transcription word of up to 160 characters")
    if len(compare) > 160 or any(character.isspace() for character in compare):
        raise ValueError("Enter one comparison word of up to 160 characters")
    if mode not in ("neighbors", "folios", "hypergraph") or language not in ("", "A", "B") or not 1 <= limit <= 12:
        raise ValueError("Choose a graph mode, Currier group, and a limit from 1 to 12")
    if mode == 'hypergraph' and window not in (3, 4, 5):
        raise ValueError('Choose a context of 3, 4, or 5 words')
    with closing(research._open(alphabet)) as db:
        edition = research._edition(db, edition)
        options = dict(edition=edition, word=word, compare=compare, folio=folio, language=language,
                       include_uncertain=include_uncertain)
        _validate_folio(db, edition, folio)
        pages = [dict(row) for row in db.execute(_FOLIOS, options)]
        edges = list(db.execute(_EDGES, options)) if mode == "neighbors" else []
        hyperedges = _hyperedges(db, options, window) if mode == 'hypergraph' else []
        visible_groups = hyperedges[:limit]
        visible_words = sorted({member for group in visible_groups for member in group['members']})
        word_counts = [list(row) for row in db.execute(_VISIBLE_WORD_COUNTS, {
            **options, 'visible_words': dumps(visible_words),
        })] if visible_words else []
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
        "window": window, "group_total": len(hyperedges), "hyperedges": visible_groups, "word_counts": word_counts,
    }
