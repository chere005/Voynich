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
        self.assertEqual(maps['eva']['extended']['@173;'], chr(0xFF46D))
        self.assertEqual(maps['eva']['extended']['@192;'], 'À')
        self.assertNotIn('@221;', maps['eva']['extended'])
        self.assertEqual(maps['eva']['glyphs']['@240;'], maps['sta']['glyphs']['Ag'])
        self.assertEqual(maps['eva']['glyphs']['c@245;h'], maps['v101']['glyphs']['@240;'])
        self.assertNotIn('@245;', maps['eva']['glyphs'])
        self.assertEqual(maps['currier']['glyphs']['M'], 'iin')
        self.assertEqual(maps['fsg']['glyphs']['DZ'], 'cKh')
        self.assertEqual(maps['fsg']['glyphs']['Z'], 'ch')
        self.assertEqual(maps['v101']['glyphs']['8'], chr(0xFF409))
        self.assertEqual(maps['sta']['glyphs']['B1'], 'd')
        self.assertEqual(maps['slot']['glyphs']['K'], 'cKh')
        self.assertEqual(maps['cuva']['glyphs']['M'], 'iin')
        group = maps['aaa']['context']['p1']
        self.assertIn('p1', group)
        self.assertEqual(maps['aaa']['characters']['p1'], maps['aaa']['glyphs'][group])

    def test_display_forms_distinguish_implicit_and_explicit_eva_joins(self):
        with ZipFile(RESEARCH / 'fonts/voynich-unicode.zip') as font, ZipFile(RESEARCH / 'specifications/bitfiles.zip') as bitrans:
            slot_source = (RESEARCH / 'specifications/SlotAlphabet.java').read_text(encoding='utf-8')
            maps = build_glyph_maps(font, bitrans, slot_source)
        self.assertEqual(maps['eva']['joins'], {
            'sh': 'Sh', 'ckh': 'cKh', 'cth': 'cTh', 'cph': 'cPh', 'cfh': 'cFh',
        })
        self.assertEqual(maps['eva']['connectors'], {c: c.upper() for c in 'aefhikopsty'})
        self.assertEqual(maps['currier']['glyphs']['Z'], 'Sh')
        self.assertEqual(maps['cuva']['glyphs']['PS'], 'cPh')
        sta = maps['sta']['glyphs']
        self.assertEqual((sta['K1'], sta['K2'], sta['K3']), ('ch', 'ee', 'Ee'))
        self.assertEqual((sta['M3'], sta['M4'], sta['M5']), ('EEe', 'eEe', 'Eee'))
        self.assertEqual((sta['L1'], sta['U3'], sta['V1']), ('Sh', 'IKh', 'cPHh'))
        self.assertEqual(sta['Ta'], 'c' + maps['eva']['extended']['@132;'] + 'h')
