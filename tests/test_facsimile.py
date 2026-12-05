from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import unittest
from zipfile import ZipFile

from tools.build_facsimile import FACSIMILE, NOTE


class FacsimileTests(unittest.TestCase):
    def setUp(self):
        self.pages = json.loads((FACSIMILE / 'pages.json').read_text())

    def test_all_yale_canvases_in_manifest_order(self):
        yale = json.loads((FACSIMILE / 'yale-2002046.json').read_text())
        pairs = [(canvas['id'].split('/')[-1], canvas['width'], canvas['height']) for canvas in yale['items']]
        self.assertEqual(len(pairs), 213)
        self.assertEqual(len({row['id'] for row in self.pages}), 213)
        self.assertEqual([(r['id'], r['width'], r['height']) for r in self.pages], pairs)
        self.assertEqual([r['ordinal'] for r in self.pages], list(range(1, 214)))
        for canvas, row in zip(yale['items'], self.pages):
            self.assertEqual(row['full'], canvas['rendering'][0]['id'])
            self.assertEqual(row['label'], canvas['label']['none'][0])

    def test_foldouts_and_offline_thumbnails(self):
        published = json.loads((FACSIMILE / 'corpus-map.json').read_text())['folios']
        derived = {folio: row['id'] for row in self.pages for folio in row['folios']}
        self.assertEqual(len(derived), 227)
        self.assertEqual(derived, published)
        self.assertEqual(derived['fRos'], '1006231')
        self.assertEqual(derived['f67r1'], derived['f67r2'])
        self.assertNotEqual(derived['f70v1'], derived['f70v2'])
        self.assertEqual(sum(row['label'] == '70v (part)' for row in self.pages), 2)
        self.assertEqual({path.stem for path in (FACSIMILE / 'thumbnails').glob('*.jpg')},
                         {r['id'] for r in self.pages})
        for row in self.pages:
            data = (FACSIMILE.parent / row['thumbnail'].lstrip('/')).read_bytes()
            self.assertTrue(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'), row['id'])

    def test_every_transcription_folio_has_a_yale_image(self):
        mapped = {folio for row in self.pages for folio in row['folios']}
        database_paths = list((FACSIMILE.parent / 'data').glob('*.sqlite3'))
        self.assertTrue(database_paths)
        for path in database_paths:
            with self.subTest(database=path.name):
                database = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
                try:
                    folios = {folio for (folio,) in database.execute('SELECT DISTINCT folio FROM loci')}
                    self.assertFalse(folios - mapped)
                finally:
                    database.close()

    def test_notepad_has_every_scan_in_order_with_valid_digests_and_widths(self):
        dimensions = json.loads((FACSIMILE / 'notepad-images.json').read_text())
        with ZipFile(NOTE) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            markdown = archive.read('document.md').decode()
            actual_images = re.findall(r'^!\[.*\]\((assets/[^)]+)\)\{width=(\d+)\}$', markdown, re.MULTILINE)
            self.assertEqual(manifest['format'], 'notemind')
            self.assertEqual(manifest['kind'], 'notepad')
            self.assertEqual(manifest['meta']['markdownMetadata'], 1)
            self.assertEqual(manifest['content'], 'document.md')
            self.assertEqual(set(archive.namelist()) - {'manifest.json'}, set(manifest['files']))
            self.assertEqual(len(actual_images), len(self.pages))
            asset_ids = [Path(path).stem.partition('-')[2] for path, _ in actual_images]
            self.assertEqual(asset_ids, [r['id'] for r in self.pages])
            self.assertEqual(asset_ids, [r['id'] for r in dimensions])
            for (name, width), detail in zip(actual_images, dimensions):
                self.assertEqual(name, detail['asset'])
                self.assertEqual(manifest['files'][name], {'bytes': detail['bytes'], 'sha256': detail['sha256']})
                self.assertEqual(int(width), 680 if detail['width'] > detail['height'] else 520)
                self.assertIn(max(detail['width'], detail['height']), range(1500, 2049))
            for name, metadata in manifest['files'].items():
                contents = archive.read(name)
                self.assertEqual(len(contents), metadata['bytes'])
                self.assertEqual(sha256(contents).hexdigest(), metadata['sha256'])
        self.assertLess(NOTE.stat().st_size, 100 * 1024 * 1024)


if __name__ == '__main__':
    unittest.main()
