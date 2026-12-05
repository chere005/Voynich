"""Build the offline thumbnails and illustrated .wm from Yale's IIIF manifest."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FACSIMILE = ROOT / 'facsimile'
MANIFEST = FACSIMILE / 'yale-2002046.json'
CACHE = FACSIMILE / '.cache'
NOTE = ROOT / 'notes' / 'Voynich Manuscript — Beinecke MS 408.wm'
YALE = 'https://collections.library.yale.edu'
CATALOG = YALE + '/catalog/2002046'
ATTRIBUTION = 'Beinecke Rare Book and Manuscript Library, Yale University, Beinecke MS 408'
ASSET_BUDGET = 435 * 1024


def surfaces(manifest, folio_map):
    """Keep the manifest sequence and use stable image IDs for duplicate labels."""
    rows = []
    ids = set()
    mapped = defaultdict(list)
    for folio, identifier in folio_map.items():
        mapped[identifier].append(folio)
    for ordinal, canvas in enumerate(manifest['items'], 1):
        body = canvas['items'][0]['items'][0]['body']
        identifier = canvas['id'].rsplit('/', 1)[1]
        service = body['service'][0]['@id']
        if not identifier.isdecimal() or identifier in ids or service != f'{YALE}/iiif/2/{identifier}':
            raise ValueError(f'Unexpected or duplicate image identifier {identifier}')
        ids.add(identifier)
        label = next(iter(canvas['label'].values()))[0]
        rows.append({
            'id': identifier, 'ordinal': ordinal, 'label': label,
            'thumbnail': f'/facsimile/thumbnails/{identifier}.jpg',
            'preview': f'{service}/full/!2048,2048/0/default.jpg',
            'full': body['id'], 'source': f'{CATALOG}?child_oid={identifier}',
            'width': body['width'], 'height': body['height'],
            'folios': sorted(mapped[identifier]),
        })
    if not rows or manifest['id'] != f'{YALE}/manifests/2002046':
        raise ValueError('Unexpected Yale manifest')
    missing = set(mapped) - ids
    if missing:
        raise ValueError(f'Transcription folios map to absent images: {sorted(missing)}')
    return rows


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_bytes(data)
    temp.replace(path)


def download(url, path):
    if path.exists():
        return path.read_bytes()
    for attempt in range(4):
        try:
            request = Request(url, headers={'User-Agent': 'ManuscriptWorkspace/1.0 (Beinecke MS 408 research)'})
            with urlopen(request, timeout=60) as response:
                data = response.read()
            if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
                raise ValueError(f'Expected complete JPEG: {url}')
            write_atomic(path, data)
            return data
        except (URLError, TimeoutError, ConnectionError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def encode_jpeg(source, limit):
    from PIL import Image, ImageOps

    with Image.open(BytesIO(source)) as original:
        original.load()
        rgb = original.convert('RGB')
    for edge in (2048, 1920, 1800, 1680, 1560):
        picture = ImageOps.contain(rgb, (edge, edge), Image.Resampling.LANCZOS)
        for quality in (84, 78, 72, 66, 60):
            output = BytesIO()
            picture.save(output, format='JPEG', quality=quality, subsampling='4:2:0', progressive=True, optimize=True)
            if output.tell() <= limit:
                return output.getvalue(), picture.size
    raise ValueError('Could not encode this scan within the archive budget')


def prepare(row):
    identifier = row['id']
    source = download(row['preview'], CACHE / f'{identifier}.jpg')
    encoded, size = encode_jpeg(source, ASSET_BUDGET)
    from PIL import Image, ImageOps

    thumbnail = FACSIMILE / 'thumbnails' / f'{identifier}.jpg'
    with Image.open(BytesIO(encoded)) as image:
        smaller = ImageOps.contain(image, (300, 300), Image.Resampling.LANCZOS)
        output = BytesIO()
        smaller.save(output, format='JPEG', quality=82, optimize=True)
    write_atomic(thumbnail, output.getvalue())
    return encoded, size


def markdown_escape(value):
    return re.sub(r'([\\\[\]])', r'\\\1', value)


def make_note(rows, workers):
    title = 'Voynich Manuscript — Beinecke MS 408'
    lines = [f'# {title}', '',
             f'Facsimile from the {ATTRIBUTION}. The {len(rows)} scans follow the digital catalog order, including '
             'the covers, foldouts, partial views, and binding details.', '',
             'The images are embedded for offline reading. Each source link opens the original Yale entry.', '',
             f'[Yale digital catalog]({CATALOG})', '']
    details = []
    files = {}

    def write(zip_file, name, content):
        zip_file.writestr(name, content, compress_type=ZIP_STORED if name.endswith('.jpg') else ZIP_DEFLATED)
        files[name] = {'bytes': len(content), 'sha256': sha256(content).hexdigest()}

    NOTE.parent.mkdir(parents=True, exist_ok=True)
    temp = NOTE.with_suffix('.wm.tmp')
    with ZipFile(temp, 'w') as archive, ThreadPoolExecutor(max_workers=workers) as pool:
        for row, (encoded, size) in zip(rows, pool.map(prepare, rows)):
            label = markdown_escape(row['label'])
            name = f"assets/{row['ordinal']:03d}-{row['id']}.jpg"
            width = 680 if size[0] > size[1] else 520
            lines.extend((f"## {row['ordinal']:03d} · {label}", '',
                          f'![{label}]({name}){{width={width}}}', '',
                          f"[Yale source]({row['source']})", ''))
            write(archive, name, encoded)
            details.append({'id': row['id'], 'asset': name, 'width': size[0], 'height': size[1], **files[name]})
            if row['ordinal'] % 25 == 0:
                print(f"Prepared {row['ordinal']}/{len(rows)} scans", flush=True)
        body = ('\n'.join(lines) + '\n').encode()
        write(archive, 'document.md', body)
        moment = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
        manifest = {
            'format': 'notemind', 'version': 1, 'kind': 'notepad',
            'id': str(uuid5(NAMESPACE_URL, CATALOG)), 'title': title,
            'created': moment, 'modified': moment, 'meta': {'markdownMetadata': 1},
            'content': 'document.md', 'files': files,
        }
        archive.writestr('manifest.json', json.dumps(manifest, indent=2), compress_type=ZIP_DEFLATED)
    if temp.stat().st_size > 95 * 1024 * 1024:
        raise ValueError('Facsimile archive exceeds its repository budget')
    temp.replace(NOTE)
    write_atomic(FACSIMILE / 'notepad-images.json', (json.dumps(details, indent=2) + '\n').encode())


def main():
    args = ArgumentParser(description=__doc__)
    args.add_argument('--index-only', action='store_true', help='rebuild the web index without downloading images')
    args.add_argument('--workers', default=6, type=int, choices=range(1, 9), metavar='1–8')
    options = args.parse_args()
    folio_map = json.loads((FACSIMILE / 'corpus-map.json').read_text())['folios']
    rows = surfaces(json.loads(MANIFEST.read_text()), folio_map)
    write_atomic(FACSIMILE / 'pages.json', (json.dumps(rows, indent=2) + '\n').encode())
    if not options.index_only:
        make_note(rows, options.workers)


if __name__ == '__main__':
    main()
