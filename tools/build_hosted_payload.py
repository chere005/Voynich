"""Prepare the allowlisted CGI payload and static assets for the /voynich mount."""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from web.__main__ import _ASSETS, _DOCS

_HOSTED_FILES = (
    'EXTERNALRESEARCH/corpora/ivtff/ZL3b-n.txt',
    'EXTERNALRESEARCH/datasets/simone-explorer-v1.zip',
    'EXTERNALRESEARCH/specifications/bitfiles.zip',
    'facsimile/pages.json',
    'facsimile/notepad-images.json',
    'notes/Voynich Manuscript — Beinecke MS 408.wm',
)
_PUBLIC_PDF = 'EXTERNALRESEARCH/parsig/bundahishn-td2-1908.pdf'


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(0o644)


def build(target, install_root):
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError('Use an empty output directory for the hosted payload.')
    public = target / 'public/voynich'
    private = target / 'protected/voynich-app'
    private_files = [*(_DOCS.values()), *(ROOT / file for file in _HOSTED_FILES)]
    for dirname, pattern in [('web', '*.py'), ('web/static', '*.html'), ('voynich', '*.py'),
                             ('data', '*.sqlite3'), ('EXTERNALRESEARCH/languages', '*.json')]:
        private_files.extend(sorted((ROOT / dirname).glob(pattern)))
    for source in set(private_files):
        copy(source, private / source.relative_to(ROOT))
    for name, (source, _) in _ASSETS.items():
        copy(source, public / f'assets/{name}')
        copy(source, private / source.relative_to(ROOT))
    for thumbnail in sorted((ROOT / 'facsimile/thumbnails').glob('*.jpg')):
        copy(thumbnail, public / 'facsimile/thumbnails' / thumbnail.name)
    copy(ROOT / _PUBLIC_PDF, public / 'docs/parsig-bundahishn.pdf')
    copy(ROOT / 'tools/voynich-public.htaccess', public / '.htaccess')
    launcher = public / 'workspace.cgi'
    launcher.write_text(
        '#!/usr/local/bin/python3\nimport sys\nsys.dont_write_bytecode = True\n'
        f'sys.path.insert(0, {str(install_root)!r})\nfrom web.hosted import main\nmain()\n', encoding='utf-8')
    launcher.chmod(0o755)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('output', type=Path)
    args.add_argument('--install-root', type=Path, default=Path('/home/protected/voynich-app'))
    options = args.parse_args()
    # The installation path is interpreted on the remote host.
    build(options.output.resolve(), options.install_root.absolute())


if __name__ == '__main__':
    main()
