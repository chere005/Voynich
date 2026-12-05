#!/usr/bin/env python3
"""Check external source bytes, archival containers, and published locus benchmarks."""
import gzip
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCUS = re.compile(rb'^<(f[^<>.]+\.\d+),', re.M)
TABLE_9 = {'CD2a-n': 2196, 'FG2a-n': 4060, 'IT2a-n': 5215, 'ZL3b-n': 5385,
           'GC2a-n': 5367, 'RF1b-e': 5385, 'RF1b-er': 5385, 'RF1b': 5385}


def verify_container(path):
    if path.suffix == '.zip':
        with zipfile.ZipFile(path) as archive:
            invalid = archive.testzip()
        if invalid:
            raise ValueError(f'{path.name}: invalid ZIP member {invalid}')
    elif path.suffix in ('.gz', '.tgz'):
        with gzip.open(path, 'rb') as archive:
            while archive.read(1024 * 1024):
                pass
    elif path.suffix in ('.parquet', '.pdf'):
        with path.open('rb') as file:
            if path.suffix == '.pdf':
                valid = file.read(4) == b'%PDF'
            else:
                valid = file.read(4) == b'PAR1'
                file.seek(-4, 2)
                valid = valid and file.read(4) == b'PAR1'
        if not valid:
            raise ValueError(f'{path.name}: invalid file signature')


def digest(path):
    sha256 = hashlib.sha256()
    with path.open('rb') as file:
        while chunk := file.read(1024 * 1024):
            sha256.update(chunk)
    return sha256.hexdigest()


def verify():
    manifest = json.loads((ROOT / 'source-lock.json').read_text())
    tracked = local = 0
    for item in manifest:
        reference = item.get('path') or item.get('local_cache')
        if not reference:
            continue
        path = ROOT / reference
        if not item.get('path') and not path.exists():
            continue
        if path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
            raise ValueError(f'{path.name}: source lock mismatch')
        verify_container(path)
        if item.get('path'):
            tracked += 1
        else:
            local += 1
    loci = {}
    files = ROOT / 'corpora' / 'ivtff'
    for edition, expected in TABLE_9.items():
        values = set(LOCUS.findall((files / f'{edition}.txt').read_bytes()))
        if len(values) != expected:
            raise ValueError(f'{edition}: expected {expected} loci, found {len(values)}')
        loci[edition] = len(values)
    original = set(LOCUS.findall((files / 'ZL3b.txt').read_bytes()))
    for derived in ('AAA_ZL3b', 'CUVA_ZL3b'):
        values = set(LOCUS.findall((files / f'{derived}.txt').read_bytes()))
        if values != original or len(values) != TABLE_9['ZL3b-n']:
            raise ValueError(f'{derived}: loci differ from the source STA edition')
        loci[derived] = len(values)
    print(f'Verified {tracked} archived sources and {local} local research downloads.')
    for edition, count in loci.items():
        print(f'{edition}: {count:,} loci')


if __name__ == '__main__':
    verify()
