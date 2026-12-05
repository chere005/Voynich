"""Render the language picker and four comparisons with a shared page layout."""

import json
from functools import lru_cache
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlencode, urlsplit

from voynich import BASIC_GLYPHS
from voynich.language_research import LANGUAGES, study

STATIC = Path(__file__).resolve().parent / 'static'
ROOT = STATIC.parent.parent
RESEARCH = ROOT / 'EXTERNALRESEARCH/languages'
COMPARISONS = {f'/languages/{slug}': slug for slug in LANGUAGES}
LANGUAGE_PAGES = {
    '/languages': 'Overview',
    **{path: LANGUAGES[slug] for path, slug in COMPARISONS.items()},
    '/parsig': 'Parsīg',
    '/numbers': 'Numbers',
}
LANGUAGE_TAGS = {'latin': 'la', 'hebrew': 'he', 'italian': 'it'}
SECTION_NAMES = ('Specimens', 'Signs', 'Writing', 'Evidence', 'Corpus checks', 'Sources')
STANDARD_SECTIONS = tuple(f'language-{key}' for key in ('specimens', 'signs', 'writing', 'evidence', 'sample', 'sources'))
PARSIG_SECTIONS = ('language-specimens', 'signs', 'writing-systems', 'pahlavi-hypothesis', 'position-test', 'parsig-sources')


def picker():
    links = ''.join(f'<a href="{url}" data-route="{url}">{label}</a>' for url, label in LANGUAGE_PAGES.items())
    return f'<nav class="wrap language-picker" aria-label="Language comparisons">{links}</nav>'


def source(title, url):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError('Invalid language source URL')
    return f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(title)}</a>'


def card(title, body, citation):
    return (f'<article class="panel language-card"><h3>{escape(title)}</h3><p>{escape(body)}</p>'
            f'{citation}</article>')


@lru_cache(maxsize=1)
def folio_images():
    pages = json.loads((ROOT / 'facsimile/pages.json').read_text(encoding='utf-8'))
    return {folio: page['id'] for page in pages for folio in page['folios']}


def scanned_pair(slug, manuscript, folio, scan):
    title = f'Voynichese · Beinecke MS 408, {folio}'
    historical_link = source('Library record', manuscript['url'])
    credit = f'{manuscript["credit"]} · {manuscript["license"]}'
    return f'''<div class="language-pair language-scans">
      <figure class="panel">
        <img src="/assets/language-{slug}.jpg" loading="lazy" alt="{escape(manuscript['alt'])}">
        <figcaption><strong>{escape(manuscript['title'])}</strong><span>{escape(manuscript['detail'])}</span>
          <span>{escape(credit)}</span>{historical_link}</figcaption>
      </figure>
      <figure class="panel">
        <img src="/facsimile/preview/{folio_images()[folio]}.jpg" loading="lazy" alt="Voynich manuscript, folio {escape(folio)}">
        <figcaption><strong>{escape(title)}</strong><span>Beinecke Rare Book and Manuscript Library, Yale</span>
          <a href="{escape(scan)}">Inspect and select words</a></figcaption>
      </figure>
    </div>'''


def sign_button(item, *, pressed=False, eva=False):
    glyph = escape(item['glyph'])
    label = escape(item['label'])
    detail = escape(item.get('detail', ''))
    face = 'sign-face sign-face-eva' if eva else 'sign-face'
    return (f'<button class="sign" type="button" aria-pressed="{str(pressed).lower()}" '
            f'data-glyph="{glyph}" data-label="{label}" data-detail="{detail}">'
            f'<span class="{face}" aria-hidden="true">{glyph}</span><span class="sign-name">{label}</span></button>')


def standard_sections(slug, content):
    details = json.loads((RESEARCH / f'{slug}-details.json').read_text(encoding='utf-8'))
    specimen = content['specimen']
    sample = content['sample']
    inventory = details['inventory']
    initial = inventory['items'][0]
    features = ''.join(f'<tr><th scope="row">{escape(row["feature"])}</th><td>{escape(row["language"])}</td>'
                       f'<td>{escape(row["voynich"])}</td></tr>' for row in content['features'])
    evidence = ''.join(card(row['title'], row['body'], source(row['title_source'], row['source']))
                       for row in content['evidence'])
    context = ''.join(card(row['title'], row['body'], source(**row['source'])) for row in details['context'])
    citations = ''.join(f'<li>{source(**row)}</li>' for row in content['sources'])
    locus = content['voynich_locus']
    folio = locus.split('.')[0]
    scan = '/facsimiles?' + urlencode({'folio': folio, 'locus': locus})
    return Template((STATIC / 'language-sections.html').read_text(encoding='utf-8')).substitute(
        language=LANGUAGES[slug], tag=LANGUAGE_TAGS[slug],
        scans=scanned_pair(slug, details['manuscript'], folio, scan),
        specimen_heading=escape(specimen['label']), specimen_text=escape(specimen['text']),
        specimen_direction='rtl' if specimen['dir'] == 'rtl' else 'ltr', specimen_source=source(specimen['title'], specimen['source']),
        locus=escape(locus), scan=escape(scan), features=features, context=context, evidence=evidence, citations=citations,
        inventory_title=escape(inventory['title']), inventory_note=escape(inventory['note']), inventory_source=source(**inventory['source']),
        historic_signs=''.join(sign_button(item, pressed=index == 0) for index, item in enumerate(inventory['items'])),
        eva_signs=''.join(sign_button({'glyph': sign, 'label': sign}, pressed=sign == 'o', eva=True) for sign in BASIC_GLYPHS),
        initial_sign=escape(initial['glyph']), initial_label=escape(initial['label']), initial_detail=escape(initial['detail']),
        test_title=escape(content['test']['title']), test_body=escape(content['test']['body']),
        sample_source=source(sample['title'], sample['url']), sample_policy=escape(sample['policy']),
    )


def comparison_page(path):
    if path == '/parsig':
        title = 'Parsīg and Voynichese'
        lede = 'Compare Pahlavi signs, manuscripts, and proposed readings.'
        sections = (STATIC / 'parsig.html').read_text(encoding='utf-8')
        anchors = PARSIG_SECTIONS
        extra_class = ' parsig'
        attributes = ' id="parsig"'
    else:
        slug = COMPARISONS[path]
        content = study(slug)
        title, lede = content['title'], content['lede']
        sections = standard_sections(slug, content)
        anchors = STANDARD_SECTIONS
        extra_class = ''
        attributes = f' data-language="{slug}" data-label="{LANGUAGES[slug]}"'
    jump = ''.join(f'<a href="#{key}">{label}</a>' for key, label in zip(anchors, SECTION_NAMES))
    return Template((STATIC / 'language.html').read_text(encoding='utf-8')).substitute(
        route=path, extra_class=extra_class, attributes=attributes, title=escape(title), lede=escape(lede),
        jump=jump, sections=sections,
    )
