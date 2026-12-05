"""Render the Voynich numbers study from the pinned marginal transcription."""

import re
from functools import lru_cache
from html import escape
from string import Template
from urllib.parse import urlencode

from .language_views import ROOT, STATIC, folio_images


MARGINAL_SOURCE = ROOT / 'EXTERNALRESEARCH/corpora/ivtff/ZL3b-n.txt'
MARGINAL_RECORD = re.compile(r'^<((f49v|f76r)\.\d+,[@*]L0)>[ \t]+(\S+)[ \t]*$', re.M)


@lru_cache(maxsize=1)
def marginal_readings():
    result = {'f49v': [], 'f76r': []}
    for locus, folio, sign in MARGINAL_RECORD.findall(MARGINAL_SOURCE.read_text(encoding='utf-8')):
        result[folio].append((locus, sign))
    return {folio: tuple(readings) for folio, readings in result.items()}


def facsimile_href(locus):
    query = urlencode({'folio': locus.split('.')[0], 'locus': locus})
    return escape(f'/facsimiles?{query}')


def sign_link(locus, sign):
    sign = escape(sign)
    glyph = f'<span class="eva-glyph eva-companion" aria-hidden="true" data-voynich-reading="{sign}"></span>'
    return f'<a href="{facsimile_href(locus)}"><code>{sign}</code>{glyph}</a>'


def count_series(readings, pattern):
    return sum(readings[start:start + len(pattern)] == pattern for start in range(len(readings) - len(pattern) + 1))


def numbers_page():
    readings = marginal_readings()
    number_rows = ''.join(
        f'<tr><th scope="row">{digit}</th><td>{sign_link(locus, sign)}</td></tr>'
        for digit, (locus, sign) in enumerate(readings['f49v'][1:6], 1)
    )
    series = tuple(sign for _, sign in readings['f49v'])
    scans = folio_images()
    return Template((STATIC / 'numbers.html').read_text(encoding='utf-8')).substitute(
        scan49=scans['f49v'], scan76=scans['f76r'],
        number_rows=number_rows,
        series49=''.join(sign_link(locus, sign) for locus, sign in readings['f49v']),
        series76=''.join(sign_link(locus, sign) for locus, sign in readings['f76r']),
        total49=len(readings['f49v']), total76=len(readings['f76r']),
        numbered_matches=count_series(series, ('o', 'r', 'y', 'e', '@140;')),
        variant_matches=count_series(series, ('o', '@192;', 'y', 'e', '@140;')),
    )
