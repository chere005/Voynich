"""Recount descriptive Voynich glyph positions used by the Parsīg comparison."""

import argparse
import json
import sqlite3
from pathlib import Path

from voynich.ivtff import BASIC_GLYPHS, is_basic_word, units


ROOT = Path(__file__).resolve().parents[1]
UNICODE_DATA = ROOT / 'EXTERNALRESEARCH/parsig/pahlavi-letter-data-17.txt'
MEASURED_GLYPHS = ('o', 'q', 'y', 'a', 'ch', 'sh', 'k', 't', 'p', 'f')
POSITIONS = ('initial', 'interior', 'final', 'standalone')
PROFILES = {
    'zl3b': ('ZL3b', None, 'ZL3b · whole transcription'),
    'it2a': ('IT2a', None, 'IT2a · whole transcription'),
    'f16r': ('ZL3b', 'f16r', 'ZL3b · f16r'),
    'f31r': ('ZL3b', 'f31r', 'ZL3b · f31r'),
    'f116v': ('ZL3b', 'f116v', 'ZL3b · f116v'),
}
BOOK_PAHLAVI = (
    ('Aleph–heth', 'One graphic family can represent historical aleph and heth.'),
    ('Beth', 'One of the comparatively distinct letter forms.'),
    ('Gimel–daleth–yodh', 'A merged graphic family. The figure shows two forms.'),
    ('Waw–ayin–nun–resh', 'A merged family represented by a short stroke.'),
    ('Zayin', 'A relatively distinctive form, with contextual variation in the proposal.'),
    ('Kaph', 'The figure shows alternate forms.'),
    ('Lamedh', 'The figure shows alternate forms.'),
    ('Mem–qoph', 'An older letter distinction has merged in the written form.'),
    ('Samekh', 'The figure shows alternate forms.'),
    ('Pe', 'English transliteration conventions distinguish the sign name from its readings.'),
    ('Sadhe', 'The appearance may overlap with other signs in certain joining contexts.'),
    ('Shin', 'Listed here as one conventional letter category.'),
    ('Taw', 'Listed here as one conventional letter category.'),
    ('Heterogram form E', 'The source labels this a form used in heterograms.'),
)


def unicode_letters(path):
    inventories = {}
    for profile, prefix in (
        ('inscriptional', 'INSCRIPTIONAL PAHLAVI LETTER '),
        ('psalter', 'PSALTER PAHLAVI LETTER '),
    ):
        letters = []
        for line in path.read_text(encoding='utf8').splitlines():
            if not line or line.startswith('#'):
                continue
            value, name, *_ = line.split(';')
            if name.startswith(prefix):
                letters.append({'label': name[len(prefix):].title().replace('-', '–'),
                                'codepoint': f'U+{value}', 'glyph': chr(int(value, 16))})
        inventories[profile] = letters
    return inventories


def basic_stats(rows):
    by_glyph = {glyph: dict.fromkeys(POSITIONS, 0) for glyph in BASIC_GLYPHS}
    readable_groups = 0
    basic_groups = 0
    all_units = 0
    for (word,) in rows:
        readable_groups += 1
        if not is_basic_word(word):
            continue
        glyphs, _ = units(word, 'eva')
        basic_groups += 1
        all_units += len(glyphs)
        for column, glyph in enumerate(glyphs):
            if len(glyphs) == 1:
                position = 'standalone'
            elif column == 0:
                position = 'initial'
            elif column == len(glyphs)-1:
                position = 'final'
            else:
                position = 'interior'
            by_glyph[glyph][position] += 1
    return {'readable': readable_groups, 'basic': basic_groups, 'all_units': all_units, 'glyphs': by_glyph}


def compare(path, unicode_path=UNICODE_DATA):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as database:
        metrics = {}
        for profile, (edition, folio, label) in PROFILES.items():
            rows = database.execute('''SELECT w.word FROM word_occurrences AS w
                JOIN loci AS l ON l.id = w.locus_id
                WHERE l.edition = ? AND w.readable = 1 AND (? IS NULL OR l.folio = ?)''',
                                    (edition, folio, folio))
            metrics[profile] = {'label': label, **basic_stats(rows)}
    inventories = unicode_letters(unicode_path)
    inventories['book'] = [{'label': letter, 'detail': detail, 'index': index}
                           for index, (letter, detail) in enumerate(BOOK_PAHLAVI)]
    inventories['eva'] = [{'label': glyph, 'glyph': glyph,
                           'count': sum(metrics['zl3b']['glyphs'][glyph].values())}
                          for glyph in BASIC_GLYPHS]
    return {'inventory': inventories, 'metrics': metrics, 'highlighted': MEASURED_GLYPHS}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=ROOT / 'data/eva.sqlite3')
    parser.add_argument('--output', type=Path, default=ROOT / 'web/static/parsig-data.json')
    arguments = parser.parse_args()
    data = compare(arguments.database)
    arguments.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
