"""Verify the browser crosswalk against the pinned source assets."""

import json
import unittest
from zipfile import ZipFile

from tools.build_transcription_glyphs import RESEARCH, STATIC, build_glyph_maps
from voynich.sources import ALPHABETS


class TranscriptionGlyphsTest(unittest.TestCase):
    def test_generated_asset_follows_the_published_maps_and_licensed_font(self):
        with ZipFile(RESEARCH / 'fonts/voynich-unicode.zip') as font, ZipFile(RESEARCH / 'specifications/bitfiles.zip') as bitrans:
            slot_source = (RESEARCH / 'specifications/SlotAlphabet.java').read_text(encoding='utf-8')
            maps = build_glyph_maps(font, bitrans, slot_source)
            self.assertEqual((STATIC / 'voynich-unicode.ttf').read_bytes(), font.read('Fairfax/FairfaxEVAHD.ttf'))
            license_lines = font.read('Fairfax/OFL.txt').decode('utf-8').splitlines()
            self.assertEqual((STATIC / 'voynich-font-license.txt').read_text(encoding='utf-8').splitlines(),
                             [line.rstrip() for line in license_lines])
        generated = (STATIC / 'transcription-glyphs.js').read_text(encoding='utf-8').split(' = ', 1)[1].rstrip().removesuffix(';')
        self.assertEqual(json.loads(generated), maps)
        self.assertEqual(set(maps), set(ALPHABETS))
        self.assertEqual(maps['eva']['extended']['@140;'], 'Œ')
        self.assertEqual(maps['eva']['extended']['@192;'], 'À')
        self.assertNotIn('@221;', maps['eva']['extended'])
        self.assertEqual(maps['currier']['glyphs']['M'], 'iin')
        self.assertEqual(maps['fsg']['glyphs']['DZ'], 'ckh')
        self.assertEqual(maps['fsg']['glyphs']['Z'], 'ch')
        self.assertEqual(maps['v101']['glyphs']['8'], chr(0xFF409))
        self.assertEqual(maps['sta']['glyphs']['B1'], 'd')
        self.assertEqual(maps['slot']['glyphs']['K'], 'ckh')
        self.assertEqual(maps['cuva']['glyphs']['M'], 'iin')
        group = maps['aaa']['context']['p1']
        self.assertIn('p1', group)
        self.assertEqual(maps['aaa']['characters']['p1'], maps['aaa']['glyphs'][group])
