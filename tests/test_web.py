"""Exercise the local workspace routes with disposable fixtures."""

import http.client
import json
import tempfile
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from web.__main__ import LabServer


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data_dir = Path(self.directory.name)
        self.server = LabServer(0, self.data_dir)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.03})
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, path, method="GET", headers=None):
        with closing(http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)) as connection:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()

    def test_each_workspace_page_is_addressable(self):
        for route, heading in [
            ("/", "Corpus explorer"), ("/compose", "Composer"),
            ("/facsimiles", "Manuscript facsimiles"), ("/guide", "Guide"),
            ("/graph", "Text graphs"), ("/convert", "Convert notation"), ("/parsig", "Parsīg and Voynichese"),
            ("/languages", "Language Research"), ("/languages/latin", "Latin and Voynichese"),
            ("/languages/hebrew", "Hebrew and Voynichese"), ("/languages/italian", "Italian and Voynichese"),
            ("/numbers", "Numbers in the Voynich"),
        ]:
            with self.subTest(route=route):
                status, headers, body = self.request(route)
                self.assertEqual(status, 200)
                self.assertIn(f'data-route="{route}" aria-current="page"'.encode(), body)
                self.assertNotIn(f'data-view="{route}" hidden'.encode(), body)
                self.assertIn(heading, body.decode())
                self.assertIn(b'id="eva-glyph-switch" type="button" aria-pressed="true"', body)
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
                self.assertNotIn(b'Voynich Lab', body)

    def test_numbers_page_links_to_pinned_marginal_loci(self):
        status, _, page = self.request("/numbers")
        self.assertEqual(status, 200)
        page = page.decode()
        self.assertIn('/facsimile/preview/1006171.jpg', page)
        self.assertIn('/facsimile/preview/1006210.jpg', page)
        self.assertIn('folio=f49v&amp;locus=f49v.3%2C%2AL0', page)
        self.assertIn('folio=f76r&amp;locus=f76r.37%2C%2AL0', page)
        self.assertIn('folio=f15v&amp;locus=f15v.2%2C%2BP0', page)
        self.assertIn('poror.orshy', page)
        self.assertIn('occurs 1 time', page)
        self.assertIn('occurs 2 times', page)
        self.assertIn('records 9 detached signs', page)
        status, _, docs = self.request("/docs/numbers")
        self.assertEqual(status, 200)
        self.assertIn(b'f49v.33,*L0', docs)

    def test_transcription_glyph_assets_are_available_from_the_loopback_server(self):
        status, headers, js = self.request('/assets/transcription-glyphs.js')
        self.assertEqual(status, 200)
        self.assertIn('text/javascript', headers['Content-Type'])
        self.assertIn(b'window.VoynichTranscriptionGlyphs', js)
        status, headers, font = self.request('/assets/voynich-unicode.ttf')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'font/ttf')
        self.assertEqual(font[:4], b'\x00\x01\x00\x00')
        status, headers, typed_eva = self.request('/assets/eva.ttf')
        self.assertEqual((status, headers['Content-Type'], typed_eva), (200, 'font/ttf', font))

    def test_parallel_graph_asset_requests_reach_the_loopback_server(self):
        assets = ['/assets/graph.js', '/assets/graph.css', '/assets/lab.js', '/assets/transcription-glyphs.js'] * 4
        start = threading.Barrier(len(assets), timeout=4)

        def fetch(path):
            start.wait()
            return self.request(path)[0]

        with ThreadPoolExecutor(max_workers=len(assets)) as workers:
            self.assertEqual(list(workers.map(fetch, assets)), [200] * len(assets))

    def test_readonly_routes_keep_parameters_and_unicode(self):
        with patch.object(self.server.research, "parse", return_value={"valid": False}) as parse:
            status, _, body = self.request("/api/parse?text=daiin%20%E1%B5%AB")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"valid": False})
            parse.assert_called_once_with("daiin ᵫ")
        with patch.object(self.server.research, "context", return_value={"generated": "daiin ol"}) as context:
            status, _, body = self.request("/api/generate?word=daiin&before=0&after=1&exclude=f1r&seed=42")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["generated"], "daiin ol")
            context.assert_called_once_with("daiin", exclude="f1r", before=0, after=1, seed=42)

    def test_keyboard_inventory_exposes_joined_glyphs(self):
        status, _, body = self.request("/api/keyboard")
        self.assertEqual(status, 200)
        glyphs = json.loads(body)["glyphs"]
        self.assertIn("cph", glyphs)
        self.assertIn("'", glyphs)
        self.assertNotIn("w", glyphs)

    def test_download_and_request_validation(self):
        (self.data_dir / "eva.sqlite3").write_bytes(b"test database")
        status, headers, body = self.request("/download/sqlite?alphabet=eva")
        self.assertEqual((status, body), (200, b"test database"))
        self.assertEqual(headers["Content-Disposition"], 'attachment; filename="eva.sqlite3"')
        status, headers, body = self.request("/download/sqlite?alphabet=eva", method="HEAD")
        self.assertEqual((status, headers["Content-Length"], body), (200, "13", b""))
        self.assertEqual(self.request("/download/sqlite?alphabet=..%2F..%2Fprivate")[0], 400)
        self.assertEqual(self.request("/api/rankings?offset=0&offset=2")[0], 400)
        self.assertEqual(self.request("/api/generate?word=daiin&seed=one")[0], 400)
        self.assertEqual(self.request("/assets/../index.html")[0], 404)
        self.assertEqual(self.request("/", headers={"Host": "untrusted.example"})[0], 400)

    def test_facsimile_can_read_offline_preview_from_notemind_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            archive = fixture / "Manuscript.wm"
            asset = "assets/001-123456.jpg"
            (fixture / "pages.json").write_text('[{"id": "123456"}]', encoding="utf8")
            (fixture / "notepad-images.json").write_text(json.dumps([{"id": "123456", "asset": asset}]), encoding="utf8")
            with zipfile.ZipFile(archive, "w") as volume:
                volume.writestr(asset, b"test image")
            with patch("web.__main__._FACSIMILE", fixture), patch("web.__main__._PREVIEW_ARCHIVE", archive):
                status, _, body = self.request("/api/facsimiles")
                expected = "/facsimile/preview/123456.jpg"
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)[0]["preview_local"], expected)
                status, headers, body = self.request(expected)
                self.assertEqual((status, headers["Content-Type"], body), (200, "image/jpeg", b"test image"))
