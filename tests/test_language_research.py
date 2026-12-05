import unittest
from collections import Counter
from html.parser import HTMLParser

from voynich import Research
from voynich.language_research import LANGUAGES, compare, describe, historical_words, study
from web.__main__ import _ASSETS, _page_template


class IDs(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids = Counter()
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        identity = dict(attrs).get('id')
        if identity:
            self.ids[identity] += 1


class LanguageResearchTest(unittest.TestCase):
    def test_split_formats_and_count_long_words(self):
        self.assertEqual(historical_words('Éra e\u0300, 12 d’Italia', 'latin'), ['éra', 'è', 'd', 'italia'])
        self.assertEqual(historical_words('שְׁמַע־יִשְׂרָאֵל; סוֹף', 'hebrew'), ['שמע', 'ישראל', 'סוף'])
        summary = describe([('ch', 'o'), ('a',) * 12])
        self.assertEqual(summary['lengths'][1], 1)
        self.assertEqual(summary['lengths'][9], 1)
        self.assertEqual(summary['initial'], [('ch', 1), ('a', 1)])
        self.assertEqual(summary['positions'], {'ch': [1, 0, 0, 0], 'o': [0, 0, 1, 0], 'a': [1, 10, 1, 0]})
        self.assertEqual(describe(['שמע', 'א', 'ראש'])['positions']['ש'], [1, 0, 1, 0])
        self.assertEqual(describe(['שמע', 'א', 'ראש'])['positions']['א'], [0, 1, 0, 1])

    def test_every_historical_sample_matches_the_voynich_sample_size(self):
        research = Research()
        for slug in LANGUAGES:
            with self.subTest(slug=slug):
                default = compare(research, slug, limit=100)
                full = compare(research, slug, profile='ZL3b-B', limit=500)
                self.assertEqual(default['count'], 100)
                data = study(slug)['sample']
                self.assertEqual(full['count'], len(historical_words(data['text'], data['tokenizer'])))
                self.assertGreaterEqual(full['count'], 200)
                self.assertEqual(sum(full['historical']['lengths']), full['count'])
                self.assertEqual(sum(full['voynich']['lengths']), full['count'])
                for side in ('historical', 'voynich'):
                    positions = list(zip(*full[side]['positions'].values()))
                    for index in (0, 2):
                        self.assertEqual(sum(positions[index]), full['count'] - full[side]['lengths'][0])
                    self.assertEqual(sum(positions[3]), full[side]['lengths'][0])
                self.assertTrue(full['witness'])
                self.assertNotEqual(default['voynich'], compare(research, slug, profile='IT2a', limit=100)['voynich'])

    def test_invalid_comparison_options_are_rejected(self):
        for slug, profile, size in (('../parsig', 'ZL3b', 100), ('latin', 'arbitrary', 100), ('hebrew', 'ZL3b', 501)):
            with self.subTest(slug=slug, profile=profile), self.assertRaises(ValueError):
                compare(Research(), slug, profile, size)

    def test_picker_and_independent_specimens_render(self):
        hub = _page_template('/languages').decode()
        for link in ('/languages/latin', '/languages/hebrew', '/languages/italian', '/parsig'):
            with self.subTest(link=link):
                self.assertIn(f'href="{link}"', hub)
                template = _page_template(link).decode()
                self.assertIn('aria-label="Language comparisons"', template)
                self.assertIn(f'data-route="{link}" aria-current="page"', template)
                self.assertFalse([key for key, count in IDs(template).ids.items() if count > 1])
                headings = ('Specimens', 'Compare signs', 'Writing systems', 'Published evidence', 'Corpus checks', 'Sources')
                offsets = [template.index(f'{heading}</h2>', template.index(f'data-view="{link}"')) for heading in headings]
                self.assertEqual(offsets, sorted(offsets))
                if link != '/parsig':
                    slug = link.rsplit('/', 1)[1]
                    photo = f'language-{slug}.jpg'
                    self.assertIn(f'src="/assets/{photo}"', template)
                    self.assertEqual(_ASSETS[photo][0].read_bytes()[:3], b'\xff\xd8\xff')
                    self.assertIn('data-sign-system="historical"', template)
                    self.assertIn('value="position"', template)
        self.assertIn('dir="rtl" lang="he"', _page_template('/languages/hebrew').decode())
