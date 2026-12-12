"""Check the shipped vector signs without requiring fontTools at test time."""

import hashlib
import json
import shutil
import subprocess
import unittest
from zipfile import ZipFile

from tools.build_transcription_glyphs import EVA_HAND, RESEARCH, STATIC, native_map


class GlyphOutlinesTest(unittest.TestCase):
    def setUp(self):
        source = (STATIC / 'glyph-outlines.js').read_text(encoding='utf-8')
        self.header, body = source.split('window.VoynichOutlines = ', 1)
        self.outlines = json.loads(body.rstrip().removesuffix(';'))

    def test_font_source_and_license(self):
        digest = hashlib.sha256((STATIC / 'voynich-unicode.ttf').read_bytes()).hexdigest()
        self.assertIn(f'SHA-256: {digest}', self.header)
        self.assertIn((STATIC / 'voynich-font-license.txt').read_text(encoding='utf-8'), self.header)
        self.assertEqual((self.outlines['units'], self.outlines['ascent'], self.outlines['descent']), (1200, 1100, 240))

    def test_every_display_sign_has_ink_and_an_advance(self):
        signs = self.outlines['signs']
        tables = (STATIC / 'transcription-glyphs.js').read_text(encoding='utf-8')
        maps = json.loads(tables.split(' = ', 1)[1].rstrip().removesuffix(';'))
        required = set(EVA_HAND)
        for alphabet in maps.values():
            for field in ('glyphs', 'characters', 'extended', 'joins', 'connectors'):
                required.update(''.join(alphabet.get(field, {}).values()))
        with ZipFile(RESEARCH / 'fonts/voynich-unicode.zip') as font:
            for name in ('EVA', 'V101'):
                required.update(native_map(font, name).values())
        self.assertFalse(required.difference(signs))
        self.assertEqual(signs[' '], [600, ''])
        for char in required:
            width, path = signs[char]
            self.assertGreater(width, 0, char)
            self.assertRegex(path, r'^M.+Z$', char)
        for char in 'aefhikopsty':
            self.assertNotEqual(signs[char], signs[char.upper()])

    @unittest.skipUnless(shutil.which('node'), 'Node is needed to run the browser renderer')
    def test_browser_display_forms_and_paths_without_fonts(self):
        subprocess.run(['node', '-e', r"""
            const assert = require('node:assert/strict');
            global.window = { location: { search: '' } };
            global.document = { querySelector() {}, addEventListener() {} };
            require('./transcription-glyphs.js');
            require('./glyph-outlines.js');
            require('./lab.js');
            const { text, canvas } = window.VoynichGlyphs;
            assert.equal(text('shol.ch.cky ckh cth cph cfh'), 'Shol ch cky cKh cTh cPh cFh');
            assert.equal(text('s h s·h {ao} {cthh}ey'), 's h s h Ao cTHhey');
            assert.equal(text('sh', { unit: 'glyph' }), 'Sh');
            assert.equal(text('{c@173;h}y'), 'c\u{FF46D}hy');
            assert.equal(text('c@245;hy {c@245;h}y'), '\u{FF4F4}y \u{FF4F4}y');
            assert.equal(text('@240; @242; @243;'), '\u{FF46D} \u{FF48D} \u{FF44F}');
            assert.equal(text('@241;'), '⋯');
            assert.equal(text('DZ', { alphabet: 'fsg' }), 'cKh');
            assert.equal(text('K3', { alphabet: 'sta' }), 'Ee');
            assert.equal(text('sh??y', { partial: true }), 'Sh⋯y');
            global.DOMMatrix = class { constructor(values) { this.values = values; } };
            global.Path2D = class {
              constructor(data) { this.data = data; this.parts = []; }
              addPath(sign, matrix) { this.parts.push([sign.data, matrix.values]); }
            };
            const { path, width } = canvas(text('shedy'), 20);
            const signs = window.VoynichOutlines.signs;
            assert.equal(width, 50);
            assert.deepEqual(path.parts.map(([data]) => data), [...'Shedy'].map(c => signs[c][1]));
            assert.deepEqual(path.parts.map(([, matrix]) => matrix[4]), [0, 10, 20, 30, 40]);
            assert.equal(canvas(text('@173;'), 20).path.parts.length, 1);
        """], cwd=STATIC, check=True)
