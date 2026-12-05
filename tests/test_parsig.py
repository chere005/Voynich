from hashlib import sha256
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

from tools.build_parsig_comparison import basic_stats, compare


ROOT = Path(__file__).resolve().parents[1]


class ParsigComparisonTest(unittest.TestCase):
    def test_positions_use_basic_glyphs_and_preserve_standalone(self):
        stats = basic_stats([('ocho',), ('o',), ('chor',), ('@130;o',)])
        self.assertEqual(stats['readable'], 4)
        self.assertEqual(stats['basic'], 3)
        self.assertEqual(stats['all_units'], 7)
        self.assertEqual(stats['glyphs']['o'], {'initial': 1, 'interior': 1, 'final': 1, 'standalone': 1})
        self.assertEqual(stats['glyphs']['ch']['interior'], 1)
        self.assertEqual(stats['glyphs']['ch']['initial'], 1)

    def test_published_panel_matches_source_databases(self):
        saved = json.loads((ROOT / 'web/static/parsig-data.json').read_text())
        fresh = json.loads(json.dumps(compare(ROOT / 'data/eva.sqlite3')))
        self.assertEqual(saved, fresh)
        self.assertEqual([len(saved['inventory'][key]) for key in ('inscriptional', 'psalter', 'book')], [19, 18, 14])
        all_zl = saved['metrics']['zl3b']
        self.assertEqual(all_zl['basic'], 35972)
        self.assertEqual(all_zl['glyphs']['o'], {'initial': 8503, 'interior': 16053, 'final': 840, 'standalone': 77})
        self.assertEqual(saved['metrics']['it2a']['glyphs']['o']['interior'], 15778)

    def test_archived_source_hashes_and_container(self):
        source_dir = ROOT / 'EXTERNALRESEARCH/parsig'
        entries = json.loads((source_dir / 'source-lock.json').read_text())
        self.assertGreaterEqual(len(entries), 10)
        for entry in entries:
            with self.subTest(file=entry['path']):
                content = (ROOT / entry['path']).read_bytes()
                self.assertEqual(len(content), entry['bytes'])
                self.assertEqual(sha256(content).hexdigest(), entry['sha256'])
        with ZipFile(source_dir / 'parsipy-v0.1.zip') as archive:
            self.assertIsNone(archive.testzip())
            self.assertTrue(any(name.endswith('/parsipy/files/stems.csv') for name in archive.namelist()))
