"""Load historical samples and compare their units with equally sized EVA samples."""

from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
from itertools import groupby, islice
import json
from pathlib import Path
import re
from unicodedata import category, normalize

from .ivtff import is_basic_word, units

_ROOT = Path(__file__).resolve().parents[1] / 'EXTERNALRESEARCH/languages'
LANGUAGES = {'latin': 'Latin', 'hebrew': 'Hebrew', 'italian': 'Italian'}
EDITION_LIST = {'ZL3b': ('ZL3b', ''), 'IT2a': ('IT2a', ''), 'ZL3b-A': ('ZL3b', 'A'), 'ZL3b-B': ('ZL3b', 'B')}


@lru_cache(maxsize=len(LANGUAGES))
def study(slug):
    if slug not in LANGUAGES:
        raise ValueError('Choose Latin, Hebrew, or Italian')
    return json.loads((_ROOT / f'{slug}.json').read_text(encoding='utf-8'))


def historical_words(text, tokenizer):
    if tokenizer == 'hebrew':
        letters = ''.join(char for char in normalize('NFD', text) if not category(char).startswith('M'))
        return re.findall('[א-ת]+', letters)
    if tokenizer != 'latin':
        raise ValueError('Unknown rule for the historical sample')
    return [''.join(run) for alpha, run in groupby(normalize('NFC', text).lower(), str.isalpha) if alpha]


def describe(words):
    lengths, initial, final = Counter(), Counter(), Counter()
    positions = defaultdict(lambda: [0, 0, 0, 0])
    for word in words:
        size = len(word)
        lengths[min(10, size)] += 1
        initial[word[0]] += 1
        final[word[-1]] += 1
        if size == 1:
            positions[word[0]][3] += 1
            continue
        positions[word[0]][0] += 1
        for glyph in word[1:-1]:
            positions[glyph][1] += 1
        positions[word[-1]][2] += 1
    return {
        'lengths': [lengths[length] for length in range(1, 11)],
        'initial': initial.most_common(8),
        'final': final.most_common(8),
        'positions': dict(positions),
    }


def compare(research, slug, profile='ZL3b', limit=200):
    if profile not in EDITION_LIST or not 1 <= limit <= 500:
        raise ValueError('Choose an edition and a sample of 1–500 words')
    content = study(slug)
    sample = content['sample']
    historical = historical_words(sample['text'], sample['tokenizer'])[:limit]
    edition, dialect = EDITION_LIST[profile]
    locus = content['voynich_locus']
    with closing(research._open('eva')) as db:
        rows = db.execute(
            '''SELECT w.word FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
               WHERE l.edition = ? AND w.readable = 1 AND (? = '' OR json_extract(l.metadata, '$.L') = ?)
               ORDER BY l.id, w.position''', (edition, dialect, dialect),
        )
        eva = list(islice((units(word, 'eva')[0] for word, in rows if is_basic_word(word)), len(historical)))
        witness = [word for word, in db.execute(
            '''SELECT w.word FROM word_occurrences AS w JOIN loci AS l ON l.id = w.locus_id
               WHERE l.edition = 'ZL3b' AND l.locus = ? ORDER BY w.position''', (locus,),
        )]
    count = min(len(eva), len(historical))
    return {'count': count, 'historical': describe(historical[:count]), 'voynich': describe(eva[:count]),
            'witness': ' '.join(witness), 'profile': profile}
