"""Exercise mounted CGI routing without using the live host."""

import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools.build_hosted_payload import main as build_hosted_payload
from web.__main__ import _PAGES
from web.hosted import HostedRequest


class HostedTest(unittest.TestCase):
    def request(self, path, *, method='GET', query='', research=None):
        output = io.BytesIO()
        environment = {'REQUEST_URI': path, 'QUERY_STRING': query, 'REQUEST_METHOD': method}
        HostedRequest(environment, output, research).dispatch()
        head, body = output.getvalue().split(b'\r\n\r\n', 1)
        headers = dict(line.decode().split(': ', 1) for line in head.split(b'\r\n'))
        return int(headers['Status'].split()[0]), headers, body

    def test_every_page_keeps_its_links_under_the_mount(self):
        for page in _PAGES:
            with self.subTest(page=page):
                status, headers, content = self.request('/voynich' + page)
                self.assertEqual(status, 200)
                self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
                html = content.decode()
                self.assertIn('name="workspace-base" content="/voynich"', html)
                self.assertRegex(html, r'src="/voynich/assets/lab\.js\?v=[0-9a-f]{12}"')
                self.assertIn(f'data-view="{page}"', html)
                internal = re.findall(r'(?:href|src|action)="(/(?!/)[^"]*)"', html)
                self.assertTrue(internal)
                self.assertTrue(all(target.startswith('/voynich/') for target in internal))
                self.assertIn('https://', html)

    def test_hypergraph_assets_and_download_under_the_mount(self):
        home = self.request('/voynich/')[2]
        hero = home.split(b'class="hero-actions"', 1)[1].split(b'</div>', 1)[0]
        self.assertIn(b'href="/voynich/graph?mode=hypergraph"', hero)
        status, headers, page = self.request('/voynich/graph')
        self.assertEqual(status, 200)
        self.assertIn(b'name="mode" value="hypergraph"', page)
        self.assertIn(b'name="mode" value="corpus"', page)
        self.assertIn("worker-src 'self'", headers['Content-Security-Policy'])
        self.assertRegex(page, rb'data-layout-src="/voynich/assets/corpus-layout\.js\?v=[0-9a-f]{12}"')
        self.assertIn(b'href="/voynich/docs/wolfram-hypergraph.wls"', page)
        status, _, script = self.request('/voynich/docs/wolfram-hypergraph.wls')
        self.assertEqual(status, 200)
        self.assertIn(b'WolframModelPlot', script)

    def test_hypergraph_requests_keep_the_requested_context_and_order(self):
        with patch('web.__main__.word_graph', return_value={'hyperedges': []}) as graph:
            status, _, body = self.request('/voynich/api/graph', query='mode=hypergraph&word=daiin&window=4')
            self.assertEqual((status, json.loads(body)), (200, {'hyperedges': []}))
            self.assertEqual(graph.call_args.kwargs['mode'], 'hypergraph')
            self.assertEqual(graph.call_args.kwargs['window'], 4)
        with patch('web.__main__.corpus_hypergraph', return_value={'edges': []}) as graph:
            path = '/voynich/api/corpus-hypergraph'
            query = 'alphabet=sta&edition=ZL3b&folio=f2r&window=0&ordered=1&uncertain=0'
            self.assertEqual(self.request(path, query=query)[0], 200)
            self.assertEqual(graph.call_args.kwargs, dict(alphabet='sta', edition='ZL3b', folio='f2r',
                             language='', window=0, ordered=True, include_uncertain=False, members=None))
            self.assertEqual(self.request(path + '/evidence', query=query + '&members=3,2,3')[0], 200)
            self.assertEqual(graph.call_args.kwargs['members'], (3, 2, 3))
            self.assertEqual(self.request(path + '/evidence', query='members=1,,2')[0], 400)

    def test_scope_and_read_only_method_boundary(self):
        for path in ['/voynich-other/', '/api/catalog', '/voynich/workspace.cgi']:
            self.assertEqual(self.request(path)[0], 404)
        status, headers, _ = self.request('/voynich/api/catalog', method='POST')
        self.assertEqual(status, 405)
        self.assertEqual(headers['Allow'], 'GET, HEAD')
        status, headers, body = self.request('/voynich/guide', method='HEAD')
        self.assertEqual(status, 200)
        self.assertGreater(int(headers['Content-Length']), 1000)
        self.assertEqual(body, b'')

    def test_preserves_query_string_and_prefixes_facsimile_image_urls(self):
        research = Mock()
        research.rankings.return_value = {'rows': []}
        status, _, body = self.request('/voynich/api/rankings?ignored', query='query=daiin+%E1%B5%AB', research=research)
        self.assertEqual((status, json.loads(body)), (200, {'rows': []}))
        research.rankings.assert_called_once_with(alphabet='eva', edition=None, kind='words', query='daiin ᵫ',
                                                  limit=100, offset=0)
        status, _, body = self.request('/voynich/api/facsimiles')
        self.assertEqual(status, 200)
        pages = json.loads(body)
        self.assertEqual(len(pages), 213)
        self.assertTrue(all(page['thumbnail'].startswith('/voynich/facsimile/thumbnails/') for page in pages))
        self.assertTrue(all(page['preview_local'].startswith('/voynich/facsimile/preview/') for page in pages))
        self.assertTrue(all(page['full'].startswith('https://collections.library.yale.edu/') for page in pages))

    def test_robustness_report_is_served_under_the_mount(self):
        status, headers, body = self.request('/voynich/api/robustness')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(len(json.loads(body)['cells']), 204)

    def test_confusion_report_is_served_under_the_mount(self):
        status, headers, body = self.request('/voynich/api/confusion')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'application/json; charset=utf-8')
        report = json.loads(body)
        self.assertEqual(len(report['pairs']), 21)
        self.assertEqual(report['merged']['threshold'], 0.2)

    def test_public_font_is_the_licensed_face(self):
        status, headers, body = self.request('/voynich/assets/eva.ttf')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'font/ttf')
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(body, (root / 'web/static/voynich-unicode.ttf').read_bytes())

    def test_credits_link_to_bundled_license_texts(self):
        status, _, guide = self.request('/voynich/guide')
        self.assertEqual(status, 200)
        self.assertIn(b'href="/voynich/guide#credits"', guide)
        for filename, fragment in (
            ('explorer-notice', b'Ryan Allen'),
            ('slot-code-license', b'GNU GENERAL PUBLIC LICENSE'),
        ):
            path = '/voynich/docs/' + filename
            with self.subTest(path=path):
                self.assertIn(path.encode(), guide)
                status, headers, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers['Content-Type'], 'text/plain; charset=utf-8')
                self.assertIn(fragment, body)

    def test_packaging_keeps_the_remote_installation_path(self):
        with patch('sys.argv', ['package', '.']), patch('tools.build_hosted_payload.build') as build:
            build_hosted_payload()
        self.assertEqual(build.call_args.args[1], Path('/home/protected/voynich-app'))
