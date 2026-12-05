"""Serve the manuscript workspace on loopback."""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import sqlite3
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from voynich import BASIC_GLYPHS, Research
from voynich.conversion import convert, parallel_readings
from voynich.facsimile_text import corpus_text, page_text
from voynich.graphs import corpus_hypergraph, word_graph
from voynich.language_research import compare

from .language_views import COMPARISONS, LANGUAGE_PAGES, comparison_page, picker
from .numbers_view import numbers_page

_ROOT = Path(__file__).resolve().parent.parent
_STATIC = Path(__file__).resolve().parent / "static"
_FACSIMILE = _ROOT / "facsimile"
_PREVIEW_ARCHIVE = _ROOT / "notes/Voynich Manuscript — Beinecke MS 408.wm"
_FAIRFAX_EVA = _STATIC / "voynich-unicode.ttf"
_PAGES = {
    "/": "Corpus explorer",
    "/compose": "Composer",
    "/facsimiles": "Manuscript facsimiles",
    "/graph": "Text graphs",
    "/convert": "Convert notation",
    "/languages": "Language Research",
    **{path: f"{LANGUAGE_PAGES[path]} and Voynichese" for path in COMPARISONS},
    "/parsig": "Parsīg and Voynichese",
    "/numbers": "Numbers in the Voynich",
    "/guide": "Guide",
}
_FEATURES = {"/graph": "graph", "/convert": "conversion", "/facsimiles": "facsimile-text"}
_ASSETS = {
    "lab.css": (_STATIC / "lab.css", "text/css; charset=utf-8"),
    "lab.js": (_STATIC / "lab.js", "text/javascript; charset=utf-8"),
    "transcription-glyphs.js": (_STATIC / "transcription-glyphs.js", "text/javascript; charset=utf-8"),
    "corpus-graph.js": (_STATIC / "corpus-graph.js", "text/javascript; charset=utf-8"),
    "corpus-layout.js": (_STATIC / "corpus-layout.js", "text/javascript; charset=utf-8"),
    "corpus-wire.js": (_STATIC / "corpus-wire.js", "text/javascript; charset=utf-8"),
    "icon.svg": (_STATIC / "icon.svg", "image/svg+xml"),
    "favicon.ico": (_STATIC / "favicon.ico", "image/x-icon"),
    "apple-touch-icon.png": (_STATIC / "apple-touch-icon.png", "image/png"),
    "icon-192.png": (_STATIC / "icon-192.png", "image/png"),
    "icon-512.png": (_STATIC / "icon-512.png", "image/png"),
    "folio-2r.jpg": (_STATIC / "folio-2r.jpg", "image/jpeg"),
    "eva.ttf": (_FAIRFAX_EVA, "font/ttf"),
    "voynich-unicode.ttf": (_FAIRFAX_EVA, "font/ttf"),
    "parsig-inscriptional.ttf": (_STATIC / "parsig-inscriptional.ttf", "font/ttf"),
    "parsig-psalter.ttf": (_STATIC / "parsig-psalter.ttf", "font/ttf"),
    "parsig-book-signs.png": (_STATIC / "parsig-book-signs.png", "image/png"),
    "parsig-bundahishn.jpg": (_STATIC / "parsig-bundahishn.jpg", "image/jpeg"),
    "parsig.css": (_STATIC / "parsig.css", "text/css; charset=utf-8"),
    "parsig.js": (_STATIC / "parsig.js", "text/javascript; charset=utf-8"),
    "parsig-data.json": (_STATIC / "parsig-data.json", "application/json; charset=utf-8"),
    "language.css": (_STATIC / "language.css", "text/css; charset=utf-8"),
    "language.js": (_STATIC / "language.js", "text/javascript; charset=utf-8"),
    "numbers.css": (_STATIC / "numbers.css", "text/css; charset=utf-8"),
    **{f"language-{slug}.jpg": (_ROOT / f"EXTERNALRESEARCH/languages/media/{slug}.jpg", "image/jpeg")
       for slug in COMPARISONS.values()},
}
for _feature in _FEATURES.values():
    _ASSETS[f"{_feature}.css"] = (_STATIC / f"{_feature}.css", "text/css; charset=utf-8")
    _ASSETS[f"{_feature}.js"] = (_STATIC / f"{_feature}.js", "text/javascript; charset=utf-8")
_DOCS = {
    "/docs/EXTERNALRESEARCH": _ROOT / "EXTERNALRESEARCH/README.md",
    "/docs/database": _ROOT / "README.md",
    "/docs/parsig": _ROOT / "EXTERNALRESEARCH/parsig/README.md",
    "/docs/languages": _ROOT / "EXTERNALRESEARCH/languages/README.md",
    "/docs/numbers": _ROOT / "EXTERNALRESEARCH/numbers/README.md",
    "/docs/voynich-font-license": _STATIC / "voynich-font-license.txt",
    "/docs/noto-font-license": _ROOT / "EXTERNALRESEARCH/parsig/OFL-Noto.txt",
    "/docs/unicode-data-license": _ROOT / "EXTERNALRESEARCH/parsig/Unicode-Data-License.txt",
    "/docs/slot-data-notice": _ROOT / "EXTERNALRESEARCH/specifications/slot-data-notice.txt",
    "/docs/slot-code-license": _ROOT / "EXTERNALRESEARCH/specifications/slot-code-license.txt",
    "/docs/research-source-lock": _ROOT / "EXTERNALRESEARCH/source-lock.json",
    "/docs/parsig-source-lock": _ROOT / "EXTERNALRESEARCH/parsig/source-lock.json",
    "/docs/wolfram-hypergraph.wls": _ROOT / "tools/wolfram_hypergraph.wls",
}
_POLICIES = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; connect-src 'self'; style-src 'self'; script-src 'self'; "
        "font-src 'self'; img-src 'self' https://collections.library.yale.edu; "
        "worker-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
}
_LOOPBACK = frozenset({"127.0.0.1", "localhost"})
_HOSTED_MOUNT = "/voynich"
_LOCAL_DESTINATION = re.compile(r'((?:href|src|action)=")/(?!/)')


def _parameters(query: str) -> dict[str, str]:
    values = parse_qs(query, keep_blank_values=True, max_num_fields=12)
    if any(len(items) != 1 for items in values.values()):
        raise ValueError("Each query field takes one value.")
    return {key: items[0] for key, items in values.items()}


def _integer(options: dict[str, str], key: str, fallback=None):
    value = options.get(key)
    if value is None:
        return fallback
    if not re.fullmatch(r"[+-]?[0-9]{1,16}", value):
        raise ValueError(f"Enter a whole number for {key}.")
    return int(value)


def _page_template(path: str, base_path: str = "") -> bytes:
    template = (_STATIC / "index.html").read_text(encoding="utf8")
    feature = _FEATURES.get(path)
    if feature:
        marker = "<!-- viewer-tools -->" if path == "/facsimiles" else "<!-- feature-view -->"
        template = template.replace(marker, (_STATIC / f"{feature}.html").read_text(encoding="utf8"), 1)
        assets = f'<link rel="stylesheet" href="/assets/{feature}.css">\n'
        if feature == "graph":
            assets += '<script src="/assets/corpus-wire.js" defer></script>\n'
            assets += '<script src="/assets/corpus-graph.js" defer></script>\n'
        assets += f'<script src="/assets/{feature}.js" defer></script>\n'
        template = template.replace("<!-- feature-assets -->", assets, 1)
    if path in LANGUAGE_PAGES:
        assets = '<link rel="stylesheet" href="/assets/language.css">'
        if path in COMPARISONS or path == "/parsig":
            template = template.replace("<!-- feature-view -->", comparison_page(path), 1)
            if path == "/parsig":
                assets += '\n<link rel="stylesheet" href="/assets/parsig.css">\n<script src="/assets/parsig.js" defer></script>'
            else:
                assets += '\n<script src="/assets/language.js" defer></script>'
        elif path == "/languages":
            template = template.replace("<!-- feature-view -->", (_STATIC / 'languages.html').read_text(encoding='utf-8'), 1)
        elif path == "/numbers":
            template = template.replace("<!-- feature-view -->", numbers_page(), 1)
            assets += '\n<link rel="stylesheet" href="/assets/numbers.css">'
        if path != "/languages":
            template = template.replace("<!-- language-picker -->", picker(), 1)
            template = template.replace('data-route="/languages"', 'data-route="/languages" aria-current="true"', 1)
        template = template.replace("<!-- feature-assets -->", assets, 1)

    def render_visibility(match):
        tag = re.sub(r"\s+hidden(?=\s|>)", "", match[0])
        return tag if match["route"] == path else tag[:-1] + " hidden>"

    template = re.sub(r'<section\b[^>]*\bdata-view="(?P<route>[^"]+)"[^>]*>', render_visibility, template)
    template = template.replace(f'data-route="{path}"', f'data-route="{path}" aria-current="page"', 1)
    template = template.replace("<title>The Voynich manuscript</title>", f"<title>{_PAGES[path]} · Beinecke MS 408</title>", 1)
    if base_path:
        template = template.replace('name="workspace-base" content=""', f'name="workspace-base" content="{base_path}"', 1)
        template = _LOCAL_DESTINATION.sub(lambda match: match[1] + base_path + '/', template)
    return template.encode("utf8")


def _manifest() -> list[dict]:
    return json.loads((_FACSIMILE / "pages.json").read_text(encoding="utf8"))


def _archived_previews() -> dict[str, str]:
    index = _FACSIMILE / "notepad-images.json"
    if not (_PREVIEW_ARCHIVE.is_file() and index.is_file()):
        return {}
    return {item["id"]: item["asset"] for item in json.loads(index.read_text(encoding="utf8"))}


class LabServer(ThreadingHTTPServer):
    request_queue_size = 64

    def __init__(self, port: int, data_dir: Path, base_path: str = ""):
        if base_path and not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)+", base_path):
            raise ValueError("Choose a URL mount such as /voynich or leave it empty")
        self.base_path = base_path
        self.research = Research(data_dir)
        super().__init__(("127.0.0.1", port), LabRequest)


class WorkspaceRoutes:
    def _body(self, status: int, mime: str, body: bytes, **headers) -> None:
        self._head(status, mime, len(body), **headers)
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf8")
        self._body(status, "application/json; charset=utf-8", body)

    def _file(self, path: Path, mime: str, **headers) -> None:
        try:
            source = path.open("rb")
        except FileNotFoundError:
            self._json({"error": "File not available."}, HTTPStatus.NOT_FOUND)
            return
        with source:
            source.seek(0, 2)
            self._head(HTTPStatus.OK, mime, source.tell(), **headers)
            if self.command != "HEAD":
                source.seek(0)
                shutil.copyfileobj(source, self.wfile)

    def _api(self, path: str, options: dict[str, str]) -> None:
        research = self.research
        if path == "/api/catalog":
            self._json(research.catalog())
        elif path == "/api/rankings":
            self._json(research.rankings(
                alphabet=options.get("alphabet", "eva"), edition=options.get("edition"),
                kind=options.get("kind", "words"), query=options.get("query", "")[:1000],
                limit=_integer(options, "limit", 100), offset=_integer(options, "offset", 0),
            ))
        elif path == "/api/occurrences":
            self._json(research.occurrences(
                options.get("word", ""), alphabet=options.get("alphabet", "eva"), edition=options.get("edition"),
                limit=_integer(options, "limit", 25), offset=_integer(options, "offset", 0),
            ))
        elif path == "/api/keyboard":
            self._json({"glyphs": sorted(BASIC_GLYPHS)})
        elif path == "/api/parse":
            self._json(research.parse(options.get("text", "")))
        elif path == "/api/generate":
            self._json(research.context(
                options.get("word", ""), exclude=options.get("exclude") or None,
                before=_integer(options, "before", 3), after=_integer(options, "after", 3),
                seed=_integer(options, "seed"),
            ))
        elif path == "/api/graph":
            self._json(word_graph(research, word=options.get("word", ""), mode=options.get("mode", "neighbors"),
                                  alphabet=options.get("alphabet", "eva"), edition=options.get("edition"),
                                  compare=options.get("compare", ""), folio=options.get("folio", ""),
                                  language=options.get("language", ""), include_uncertain=options.get("uncertain", "1") == "1",
                                  limit=_integer(options, "limit", 7), window=_integer(options, "window", 3)))
        elif path in ("/api/corpus-hypergraph", "/api/corpus-hypergraph/evidence"):
            members = None
            if path.endswith("/evidence"):
                indices = options.get("members", "")
                if not re.fullmatch(r"[0-9]{1,9}(?:,[0-9]{1,9}){0,4}", indices):
                    raise ValueError("Enter comma-separated word indices for the selected context")
                members = tuple(map(int, indices.split(",")))
            self._json(corpus_hypergraph(
                research, alphabet=options.get("alphabet", "eva"), edition=options.get("edition"),
                window=_integer(options, "window", 3), folio=options.get("folio", ""),
                language=options.get("language", ""), include_uncertain=options.get("uncertain", "1") == "1",
                members=members, ordered=options.get("ordered", "0") == "1",
            ))
        elif path == "/api/convert":
            self._json(convert(options.get("text", ""), options.get("mode", "segment")))
        elif path == "/api/parallel":
            self._json(parallel_readings(research, options.get("locus", "")))
        elif path == "/api/language-comparison":
            self._json(compare(research, options.get("language", ""), options.get("edition", "ZL3b"),
                               _integer(options, "limit", 200)))
        elif path == "/api/facsimile-text":
            scan = next((page for page in _manifest() if page["id"] == options.get("page")), None)
            if scan is None:
                raise ValueError("Choose a scan from the Yale catalogue")
            self._json(page_text(research, scan))
        elif path == "/api/facsimiles":
            pages = _manifest()
            archived = _archived_previews()
            for page in pages:
                if self.base_path and "thumbnail" in page:
                    page["thumbnail"] = self.base_path + page["thumbnail"]
                if page["id"] in archived or (_FACSIMILE / ".cache" / f'{page["id"]}.jpg').is_file():
                    page["preview_local"] = f'{self.base_path}/facsimile/preview/{page["id"]}.jpg'
            self._json(pages)
        else:
            self._json({"error": "Unknown API route."}, HTTPStatus.NOT_FOUND)

    def _download(self, options: dict[str, str]) -> None:
        alphabet = options.get("alphabet", "eva")
        if not re.fullmatch(r"[a-z0-9]{2,16}", alphabet):
            raise ValueError("Unknown transliteration alphabet.")
        # The only files exposed here are sibling SQLite collections in the configured data directory.
        name = f"{alphabet}.sqlite3"
        self._file(self.research.data_dir / name, "application/vnd.sqlite3",
                   **{"Content-Disposition": f'attachment; filename="{name}"'})

    def _preview(self, name: str) -> None:
        archived = _archived_previews().get(name.removesuffix(".jpg"))
        if archived:
            with zipfile.ZipFile(_PREVIEW_ARCHIVE) as volume:
                self._body(HTTPStatus.OK, "image/jpeg", volume.read(archived))
        else:
            self._file(_FACSIMILE / ".cache" / name, "image/jpeg")

    def _download_transcription(self, format_name: str) -> None:
        if format_name not in ("txt", "ivtff"):
            raise ValueError("Choose txt or ivtff as the transcription format")
        content = corpus_text(self.research, raw=format_name == "ivtff").encode("utf8")
        self._body(HTTPStatus.OK, "text/plain; charset=utf-8", content,
                   **{"Content-Disposition": f'attachment; filename="voynich-zl3b.{format_name}"'})

    def _get(self) -> None:
        request = urlsplit(self.path)
        path = request.path
        if self.base_path:
            if path != self.base_path and not path.startswith(self.base_path + "/"):
                self._json({"error": "Page not found."}, HTTPStatus.NOT_FOUND)
                return
            path = path[len(self.base_path):] or "/"
        options = _parameters(request.query)
        if path in _PAGES:
            self._body(HTTPStatus.OK, "text/html; charset=utf-8", _page_template(path, self.base_path))
        elif path.startswith("/api/"):
            self._api(path, options)
        elif path == "/download/sqlite":
            self._download(options)
        elif path == "/download/transcription":
            self._download_transcription(options.get("format", "txt"))
        elif path in _DOCS:
            self._file(_DOCS[path], "text/plain; charset=utf-8")
        elif path == "/docs/explorer-notice":
            with zipfile.ZipFile(_ROOT / "EXTERNALRESEARCH/datasets/simone-explorer-v1.zip") as archive:
                self._body(HTTPStatus.OK, "text/plain; charset=utf-8", archive.read("NOTICE.md"))
        elif path == "/docs/parsig-bundahishn.pdf":
            self._file(_ROOT / "EXTERNALRESEARCH/parsig/bundahishn-td2-1908.pdf", "application/pdf")
        elif path == "/favicon.ico":
            self._file(*_ASSETS["favicon.ico"])
        elif path.startswith("/assets/") and path[8:] in _ASSETS:
            self._file(*_ASSETS[path[8:]])
        else:
            image = re.fullmatch(r"/facsimile/(thumbnails|preview)/(\d{6,12}\.jpg)", path)
            if image and image[1] == "preview":
                self._preview(image[2])
            elif image:
                self._file(_FACSIMILE / "thumbnails" / image[2], "image/jpeg")
            else:
                self._json({"error": "Page not found."}, HTTPStatus.NOT_FOUND)

    def dispatch(self) -> None:
        if self.command not in ("GET", "HEAD"):
            self._body(HTTPStatus.METHOD_NOT_ALLOWED, "text/plain; charset=utf-8", b"Use GET or HEAD.\n",
                       Allow="GET, HEAD")
            return
        try:
            self._get()
        except ValueError as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (sqlite3.OperationalError, FileNotFoundError):
            logging.exception("Local data unavailable")
            self._json({"error": "Local research data is unavailable. Check the repository’s build instructions."},
                       HTTPStatus.SERVICE_UNAVAILABLE)
        except Exception:
            logging.exception("Manuscript workspace request failed")
            self._json({"error": "The local request failed."}, HTTPStatus.INTERNAL_SERVER_ERROR)


class LabRequest(WorkspaceRoutes, BaseHTTPRequestHandler):
    server: LabServer
    server_version = "ManuscriptWorkspace"

    @property
    def base_path(self):
        return self.server.base_path

    @property
    def research(self):
        return self.server.research

    def _head(self, status: int, mime: str, size: int, **headers) -> None:
        self.send_response(status)
        for key, value in _headers(mime, size, headers).items():
            self.send_header(key, value)
        self.end_headers()

    def do_GET(self) -> None:
        host = self.headers.get("Host", "").lower().split(":", 1)[0]
        if host not in _LOOPBACK:
            self._json({"error": "This workspace accepts localhost requests."}, HTTPStatus.BAD_REQUEST)
            return
        self.dispatch()

    do_HEAD = do_GET

    def log_message(self, message: str, *args) -> None:
        # Queries can contain work in progress from the composer.
        pass


def _headers(mime, size, extra):
    return {"Content-Type": mime, "Content-Length": str(size), "Cache-Control": "no-store", **_POLICIES, **extra}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--base-path", default="", help="Mount the workspace under a path such as /voynich")
    parser.add_argument("--data-dir", type=Path, default=_ROOT / "data")
    args = parser.parse_args()
    with LabServer(args.port, args.data_dir.resolve(), args.base_path) as server:
        print(f"Manuscript workspace · http://127.0.0.1:{server.server_port}{server.base_path}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
