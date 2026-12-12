'use strict';

const $ = (selector) => document.querySelector(selector);
const number = new Intl.NumberFormat('en-US');
const params = new URLSearchParams(window.location.search);
const pageSize = 12;
const occurrencePageSize = 25;
const workspaceBase = $('meta[name="workspace-base"]')?.content || '';

function workspacePath(path) {
  return workspaceBase + path;
}

function workspaceRoute() {
  return window.location.pathname.slice(workspaceBase.length) || '/';
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function link(text, href, className) {
  const element = node('a', text, className);
  element.href = href;
  return element;
}

const glyphPreference = 'voynich-eva-glyphs';
const glyphsAvailable = Boolean(window.VoynichOutlines && window.VoynichTranscriptionGlyphs);
const evaGroups = /\{([^{}]+)\}|(c@\d{3};h)|@\d{3};|c[kfpt]h|sh|./gu;
const unknownGlyph = '⋯';
const unknownGlyphHint = 'Unmapped manuscript glyphs are shown as ⋯.';
const strokeGlyphHint = 'Sign containing stroke ';
const glyphKeys = new WeakMap();

function mappedGlyph(map, key) {
  return map && Object.hasOwn(map, key) ? map[key] : undefined;
}

// The transcription stays intact. Fairfax uses selected capitals to join strokes.
function evaHand(word, maps) {
  function sign(unit) {
    if (/^[a-vx-zAEFHIKOPSTY']$/.test(unit)) return unit;
    return mappedGlyph(maps.extended, unit) || mappedGlyph(maps.glyphs, unit) || unknownGlyph;
  }
  return word.replace(evaGroups, (unit, explicit, bench) => {
    const group = explicit || bench;
    if (!group) return mappedGlyph(maps.joins, unit) || sign(unit);
    const equivalent = mappedGlyph(maps.glyphs, group);
    if (equivalent) return equivalent;
    const parts = group.match(/@\d{3};|./gu);
    return parts.map((part, index) =>
      sign(index < parts.length - 1 ? mappedGlyph(maps.connectors, part) || part : part)).join('');
  });
}

function glyphUnit(unit, alphabet, maps, kind) {
  if (alphabet === 'eva') return evaHand(unit, maps);
  const direct = mappedGlyph(kind === 'character' ? maps?.characters : undefined, unit) || mappedGlyph(maps?.glyphs, unit);
  return direct || unknownGlyph;
}

function glyphWord(word, alphabet, maps) {
  if (alphabet === 'eva') return evaHand(word, maps);
  const whole = mappedGlyph(maps?.glyphs, word);
  if (whole) return whole;

  let units;
  if (alphabet === 'sta') units = word.match(/[A-Z][a-z0-9]|@\d{3};|./gu);
  else if (alphabet === 'aaa') units = word.match(/[a-z]\d(?:[:~][a-z]\d)*|@\d{3};|./gu);
  else if (maps?.glyphs) {
    let keys = glyphKeys.get(maps.glyphs);
    if (!keys) {
      keys = Object.keys(maps.glyphs).filter(Boolean).sort((left, right) => right.length - left.length);
      glyphKeys.set(maps.glyphs, keys);
    }
    units = [];
    let offset = 0;
    while (offset < word.length) {
      const key = keys.find((candidate) => word.startsWith(candidate, offset));
      const literal = word[offset] === '@' && /^@\d{3};/.exec(word.slice(offset))?.[0];
      const unit = literal || key || String.fromCodePoint(word.codePointAt(offset));
      units.push(unit);
      offset += unit.length;
    }
  }
  return units?.map((unit) => glyphUnit(unit, alphabet, maps, 'glyph')).join('') || unknownGlyph;
}

function glyphText(text, { alphabet = 'eva', unit = 'reading', partial = false } = {}) {
  if (!glyphsAvailable || typeof text !== 'string' || !text.trim()) return '';
  const maps = window.VoynichTranscriptionGlyphs?.[alphabet];
  if (!maps) return unknownGlyph;
  const encoded = text.trim();
  let shown;
  if (unit === 'glyph' || unit === 'character') shown = glyphUnit(encoded, alphabet, maps, unit);
  else if (unit === 'word') shown = glyphWord(encoded, alphabet, maps);
  else shown = encoded.split(/([.·\s]+)/).map((part, index) => {
    if (index % 2) return part.replace(/[.·]/g, ' ');
    return part ? glyphWord(part, alphabet, maps) : '';
  }).join('');
  if (!shown.trim() || (!partial && shown.includes(unknownGlyph))) return unknownGlyph;
  return shown.replace(/⋯+/g, unknownGlyph);
}

// Use the same contours and advances in inline readings, diagrams, and canvas
// labels. A browser that blocks downloadable fonts must never show Latin text here.
const glyphSVG = 'http://www.w3.org/2000/svg';
const missingSign = [840, 'M60 250h120v120H60zM360 250h120v120H360zM660 250h120v120H660z'];

function layoutGlyphs(face, draw) {
  let offset = 0;
  for (const sign of face) {
    const [advance, path] = window.VoynichOutlines.signs[sign] || missingSign;
    if (path) draw(offset, path);
    offset += advance;
  }
  return offset;
}

function glyphGroup(face) {
  const group = document.createElementNS(glyphSVG, 'g');
  const width = layoutGlyphs(face, (offset, data) => {
    const path = document.createElementNS(glyphSVG, 'path');
    path.setAttribute('d', data);
    path.setAttribute('transform', `translate(${offset} 0)`);
    group.append(path);
  });
  return { group, width };
}

function inlineGlyphs(face) {
  const { ascent, descent, units } = window.VoynichOutlines;
  const fragment = document.createDocumentFragment();
  for (const part of face.match(/\s+|\S+/gu) || []) {
    if (!part.trim()) {
      fragment.append(part);
      continue;
    }
    const svg = document.createElementNS(glyphSVG, 'svg');
    const { group, width } = glyphGroup(part);
    svg.setAttribute('viewBox', `0 ${-ascent} ${width} ${ascent + descent}`);
    svg.setAttribute('width', `${width / units}em`);
    group.setAttribute('transform', 'scale(1 -1)');
    svg.append(group);
    fragment.append(svg);
  }
  return fragment;
}

const signPaths = new Map();
function canvasGlyphs(face, size) {
  const path = new Path2D();
  const scale = size / window.VoynichOutlines.units;
  const width = layoutGlyphs(face, (offset, data) => {
    if (!signPaths.has(data)) signPaths.set(data, new Path2D(data));
    path.addPath(signPaths.get(data), new DOMMatrix([scale, 0, 0, -scale, offset * scale, 0]));
  });
  return { path, width: width * scale };
}

function setGlyphs(element, text, options) {
  const face = glyphText(text, options);
  element.classList.add('eva-companion');
  element.setAttribute('aria-hidden', 'true');
  element.replaceChildren();
  if (face) element.append(inlineGlyphs(face));
  element.hidden = !face;
  const group = face && options?.alphabet === 'aaa' && options.unit === 'character'
    && mappedGlyph(window.VoynichTranscriptionGlyphs?.aaa?.context, text.trim());
  if (face.includes(unknownGlyph)) element.title = unknownGlyphHint;
  else if (group) element.title = `${strokeGlyphHint}${text.trim()} (${group})`;
  else if (element.title === unknownGlyphHint || element.title.startsWith(strokeGlyphHint)) element.removeAttribute('title');
  return face;
}

function appendGlyphs(parent, text, options) {
  const element = node('span', undefined, 'eva-glyph');
  if (!setGlyphs(element, text, options)) return null;
  parent.append(element);
  return element;
}

window.VoynichGlyphs = Object.freeze({
  append: appendGlyphs, set: setGlyphs, text: glyphText, group: glyphGroup, canvas: canvasGlyphs,
});

function installGlyphPreference() {
  const toggle = $('#eva-glyph-switch');
  if (!toggle) return;
  const root = document.documentElement;
  function apply(enabled) {
    root.dataset.evaGlyphs = enabled ? 'on' : 'off';
    toggle.setAttribute('aria-pressed', String(enabled));
  }
  if (!glyphsAvailable) {
    apply(false);
    toggle.disabled = true;
    toggle.textContent = 'Glyphs unavailable';
    return;
  }
  let saved;
  try { saved = localStorage.getItem(glyphPreference); } catch { /* The toggle still works in this tab. */ }
  apply(saved !== 'off');
  toggle.addEventListener('click', () => {
    apply(root.dataset.evaGlyphs === 'off');
    try { localStorage.setItem(glyphPreference, root.dataset.evaGlyphs); } catch { /* No persistent storage. */ }
  });
  window.addEventListener('storage', (event) => {
    if (event.key === glyphPreference) apply(event.newValue !== 'off');
  });
}

function external(text, href) {
  const element = link(text, href, 'text-link');
  element.target = '_blank';
  element.rel = 'noopener';
  return element;
}

function message(element, text, error = false) {
  element.textContent = text;
  element.classList.toggle('error', error);
}

async function read(path, query = {}) {
  const search = new URLSearchParams(Object.entries(query).filter(([, value]) => value !== undefined && value !== ''));
  const response = await fetch(workspacePath(path) + (search.toString() ? '?' + search : ''), { headers: { Accept: 'application/json' } });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || 'The local query failed.');
  return payload;
}

function route(path, query) {
  return workspacePath(path) + '?' + new URLSearchParams(query);
}

const locusPositions = {
  '@': 'relative position unspecified',
  '+': 'below the previous item',
  '*': 'next line at the left margin',
  '=': 'same line with a gap',
  '&': 'same circular line with a gap',
  '~': 'near the same line with a gap',
  '/': 'above and to the right of the previous item',
  '!': 'text absent from the manuscript',
};

const locusTypes = {
  P0: 'left-aligned paragraph text',
  P1: 'indented paragraph text',
  Pb: 'freestanding lines',
  Pc: 'centered line',
  Pr: 'right-aligned line',
  Pt: 'right-aligned title',
  L0: 'unattached label or short text',
  La: 'astronomical or cosmological label',
  Lb: 'legacy label',
  Lc: 'container label',
  Lf: 'herb fragment label',
  Ln: 'nymph label',
  Lp: 'plant label',
  Ls: 'star label',
  Lt: 'tube or tub label',
  Lx: 'additional writing',
  Lz: 'zodiac label',
  Ca: 'counterclockwise text',
  Cc: 'clockwise text',
  Ri: 'inward radial text',
  Ro: 'outward radial text',
};

function locusNotation(locus) {
  if (typeof locus !== 'string') return '';
  const raw = locus.trim().replace(/^<([^<>]+)>$/, '$1');
  const match = /^(?:f(\d+)([rv])(\d*)|fRos)\.(\d{1,3}[a-z]?),([!@+*=&~/])([A-Z][a-z0-9])(?:;([^>]))?$/.exec(raw);
  if (!match) return '';
  const [, folio, side, panel, item, locator, type, transcriber] = match;
  const page = folio ? `Folio ${folio} ${side === 'r' ? 'front' : 'back'}` + (panel ? `, panel ${panel}` : '') : 'Rosettes foldout';
  const position = locator === '@' && item === '1' ? '' : locusPositions[locator];
  return [page, `item ${item}`, locusTypes[type] || `text type ${type}`, position, transcriber && `Transcriber ${transcriber}`]
    .filter(Boolean).join(' · ');
}

function folioLink(folio, text = folio, locus, position, transcriber) {
  const query = { folio };
  if (locus) query.locus = locus;
  if (position) query.position = position;
  const target = link(text, route('/facsimiles', query));
  const title = [locusNotation(locus), transcriber && `Transcriber ${transcriber}`].filter(Boolean).join(' · ');
  if (title) target.title = title;
  return target;
}

function installTheme() {
  const root = document.documentElement;
  const toggle = $('#theme-switch');
  function apply(theme) {
    root.dataset.theme = theme;
    toggle.setAttribute('aria-label', theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
  }
  const saved = localStorage.getItem('voynich-theme');
  apply(saved === 'dark' || saved === 'light' ? saved : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  toggle.addEventListener('click', () => {
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    apply(next);
    localStorage.setItem('voynich-theme', next);
  });
}

function corpus() {
  const alphabet = $('#alphabet');
  const edition = $('#edition');
  const filter = $('#rank-query');
  const rows = $('#rank-rows');
  const status = $('#rank-status');
  const prev = $('#rank-prev');
  const next = $('#rank-next');
  const concordance = $('#concordance');
  const concordanceMore = $('#concordance-more');
  const concordanceRows = $('#concordance-rows');
  const concordanceStatus = $('#concordance-status');
  const kindControl = $('#kind');
  const valueLabel = $('#rank-value-label');
  const catalogStatus = $('#catalog-status');
  let metadata;
  let offset = 0;
  let rankRequest = 0;
  let occurrenceRequest = 0;
  let currentWord = '';
  let occurrenceOffset = 0;
  let kind = 'words';
  let timeout;

  $('#hero-photo').src = workspacePath('/assets/folio-2r.jpg');
  $('#hero-caption').append(node('span', 'Folio 2r · Yale'));

  const notes = {
    words: 'Select a word for its concordance.',
    glyphs: 'Grouped glyphs.',
    characters: 'Individual characters.'
  };
  const headings = { words: 'Word', glyphs: 'Glyph', characters: 'Character' };

  function selectedAlphabet() {
    return metadata.alphabets.find((item) => item.id === alphabet.value);
  }

  function displayMetadata() {
    const system = selectedAlphabet();
    const current = system.editions.find((item) => item.id === edition.value);
    alphabet.title = system.label;
    edition.title = current.label + ' · ' + current.id;
    const summary = $('#edition-summary');
    const sources = $('#source-links');
    summary.replaceChildren();
    sources.replaceChildren();
    const counts = [
      ['Folios', current.folios], ['Text loci', current.loci],
      ['Readings', current.readings === current.loci ? undefined : current.readings], ['Word count', current.words],
      ['Unique words', current.unique_words], ['Glyph count', current.glyphs], ['Unique glyphs', current.unique_glyphs]
    ];
    for (const [label, count] of counts) {
      if (count === undefined) continue;
      const stat = node('div');
      stat.append(node('dt', label), node('dd', number.format(count)));
      summary.append(stat);
    }
    const source = current.url || current.source_url || current.source;
    if (typeof source === 'string' && /^https:\/\//.test(source)) sources.append(external('Source edition ↗', source));
    const download = link('Download SQLite database ↓', route('/download/sqlite', { alphabet: alphabet.value }), 'text-link');
    download.download = '';
    sources.append(download);
    if (alphabet.value === metadata.default_alphabet && current.id === metadata.default_edition) {
      sources.append(link('Download full transcription ↓', workspacePath('/download/transcription?format=txt'), 'text-link'));
    }
  }

  function displayEditions(preferredEdition) {
    const editions = selectedAlphabet().editions;
    edition.replaceChildren(...editions.map((item) => new Option(item.label + ' · ' + item.id, item.id)));
    edition.value = editions.find((item) => item.id === preferredEdition)?.id || editions.find((item) => item.default)?.id || editions[0].id;
  }

  async function showOccurrences(append = false) {
    const request = ++occurrenceRequest;
    const word = currentWord;
    concordanceMore.disabled = true;
    if (!append) {
      occurrenceOffset = 0;
      concordanceRows.replaceChildren();
      concordanceMore.hidden = true;
      concordance.hidden = false;
      const heading = $('#concordance-word');
      heading.textContent = word;
      appendGlyphs(heading, word, { alphabet: alphabet.value, unit: 'word', partial: true });
      const graphQuery = { word, alphabet: alphabet.value, edition: edition.value };
      $('#graph-word-link').href = route('/graph', graphQuery);
      $('#hypergraph-word-link').href = route('/graph', { ...graphQuery, mode: 'hypergraph' });
    }
    message(concordanceStatus, 'Loading occurrences…');
    try {
      const result = await read('/api/occurrences', {
        alphabet: alphabet.value, edition: edition.value, word, offset: occurrenceOffset, limit: occurrencePageSize
      });
      if (request !== occurrenceRequest) return;
      const precise = alphabet.value === metadata.default_alphabet && edition.value === metadata.default_edition;
      for (const occurrence of result.rows) {
        const locus = node('li');
        const reading = node('div', undefined, 'eva-pair');
        reading.append(node('code', occurrence.text));
        appendGlyphs(reading, occurrence.reading, { alphabet: result.alphabet, partial: true });
        locus.append(folioLink(occurrence.folio, occurrence.locus || occurrence.folio, occurrence.locus,
          precise ? occurrence.position : null, occurrence.transcriber),
          reading);
        concordanceRows.append(locus);
      }
      occurrenceOffset += result.rows.length;
      concordanceMore.hidden = occurrenceOffset >= result.total;
      message(concordanceStatus, result.total
        ? `${number.format(occurrenceOffset)} of ${number.format(result.total)} occurrences shown.`
        : 'No occurrences in this edition.');
    } catch (error) {
      if (request === occurrenceRequest) message(concordanceStatus, error.message, true);
    } finally {
      if (request === occurrenceRequest) concordanceMore.disabled = false;
    }
  }

  async function updateRanks() {
    const request = ++rankRequest;
    prev.disabled = next.disabled = true;
    concordance.hidden = true;
    ++occurrenceRequest;
    valueLabel.textContent = headings[kind];
    message($('#ranking-note'), notes[kind]);
    message(status, 'Loading ranks…');
    rows.replaceChildren();
    try {
      const result = await read('/api/rankings', {
        alphabet: alphabet.value, edition: edition.value, kind, query: filter.value.trim(), limit: pageSize, offset
      });
      if (request !== rankRequest) return;
      const maximum = result.rows[0]?.count || 1;
      const unit = { words: 'word', glyphs: 'glyph', characters: 'character' }[kind];
      for (const row of result.rows) {
        const tr = node('tr');
        const identity = node('td');
        const value = node('div', undefined, 'rank-value');
        const term = node(kind === 'words' ? 'button' : 'span', row.value, 'rank-term');
        if (kind === 'words') {
          term.type = 'button';
          term.dataset.word = row.value;
          term.setAttribute('aria-controls', 'concordance');
        }
        value.append(term);
        appendGlyphs(value, row.value, { alphabet: result.alphabet, unit, partial: true });
        identity.append(value);
        const countCell = node('td');
        const count = node('div', undefined, 'count-cell');
        const meter = node('meter');
        meter.max = maximum;
        meter.value = row.count;
        meter.setAttribute('aria-hidden', 'true');
        count.append(meter, node('span', number.format(row.count)));
        countCell.append(count);
        tr.append(node('td', number.format(row.rank)), identity, countCell);
        rows.append(tr);
      }
      if (!result.rows.length) message(status, 'No matching ranks.');
      else message(status, `${number.format(offset + 1)}–${number.format(offset + result.rows.length)} of ${number.format(result.total)} entries`);
      prev.disabled = offset === 0;
      next.disabled = offset + result.rows.length >= result.total;
    } catch (error) {
      if (request === rankRequest) message(status, error.message, true);
    }
  }

  function restartRanks() {
    clearTimeout(timeout);
    offset = 0;
    updateRanks();
  }

  alphabet.addEventListener('change', () => {
    displayEditions();
    displayMetadata();
    restartRanks();
  });
  edition.addEventListener('change', () => {
    displayMetadata();
    restartRanks();
  });
  filter.addEventListener('input', () => {
    clearTimeout(timeout);
    ++rankRequest;
    ++occurrenceRequest;
    concordance.hidden = true;
    prev.disabled = next.disabled = true;
    rows.replaceChildren();
    message(status, 'Filtering ranks…');
    timeout = setTimeout(restartRanks, 145);
  });
  kindControl.addEventListener('click', (event) => {
    const button = event.target.closest('[data-kind]');
    if (!button || button.dataset.kind === kind) return;
    kind = button.dataset.kind;
    for (const other of kindControl.querySelectorAll('button')) other.setAttribute('aria-pressed', String(button === other));
    restartRanks();
  });
  prev.addEventListener('click', () => {
    offset = Math.max(0, offset - pageSize);
    updateRanks();
  });
  next.addEventListener('click', () => {
    offset += pageSize;
    updateRanks();
  });
  rows.addEventListener('click', (event) => {
    const word = event.target.closest('[data-word]')?.dataset.word;
    if (!word) return;
    currentWord = word;
    showOccurrences();
    $('#concordance-word').focus({ preventScroll: true });
    concordance.scrollIntoView({ block: 'start' });
  });
  concordanceMore.addEventListener('click', () => showOccurrences(true));

  catalogStatus.hidden = false;
  message(catalogStatus, 'Loading transcriptions…');
  read('/api/catalog').then(async (catalog) => {
    metadata = catalog;
    alphabet.replaceChildren(...catalog.alphabets.map((item) => new Option(item.label, item.id)));
    const incomingAlphabet = params.get('alphabet');
    alphabet.value = catalog.alphabets.some((item) => item.id === incomingAlphabet) ? incomingAlphabet : catalog.default_alphabet;
    displayEditions(params.get('edition') || catalog.default_edition);
    displayMetadata();
    catalogStatus.hidden = true;
    const incomingKind = params.get('kind');
    if (Object.hasOwn(headings, incomingKind)) {
      kind = incomingKind;
      for (const button of kindControl.querySelectorAll('button')) button.setAttribute('aria-pressed', String(button.dataset.kind === kind));
    }
    const incomingWord = params.get('word');
    filter.value = (incomingWord || params.get('query') || '').slice(0, 160);
    await updateRanks();
    if (kind === 'words' && incomingWord && filter.value === incomingWord) {
      currentWord = incomingWord;
      showOccurrences();
    }
  }).catch((error) => message(catalogStatus, error.message, true));
}

function installFullScreen(viewer) {
  const toggle = $('#folio-fullscreen');
  const dialog = $('#folio-dialog');

  function sync() {
    const expanded = document.fullscreenElement === viewer || dialog.open;
    viewer.classList.toggle('is-fullscreen', expanded);
    toggle.querySelector('span').textContent = expanded ? 'Exit full screen' : 'Full screen';
    if (viewer.hidden) return;
    if (!expanded) viewer.scrollIntoView({ block: 'start' });
    toggle.focus({ preventScroll: true });
  }

  function exit() {
    if (document.fullscreenElement === viewer) document.exitFullscreen();
    if (dialog.open) dialog.close();
  }

  toggle.addEventListener('click', async () => {
    if (viewer.classList.contains('is-fullscreen')) return exit();
    if (document.fullscreenEnabled) {
      try {
        await viewer.requestFullscreen();
        return;
      } catch { /* Fall back to a viewport-sized dialog when the browser declines. */ }
    }
    if (viewer.hidden) return;
    dialog.append(viewer);
    dialog.showModal();
    sync();
  });
  viewer.addEventListener('fullscreenchange', sync);
  dialog.addEventListener('close', () => {
    dialog.before(viewer);
    sync();
  });
  return exit;
}

function installScanDrag(body) {
  let drag;
  body.addEventListener('pointerdown', (event) => {
    // Touch scrolling already pans the scan. Leave clicks on word boxes intact.
    if (event.pointerType !== 'mouse' || event.button !== 0 || !body.classList.contains('can-pan')) return;
    drag = { x: event.clientX, y: event.clientY, left: body.scrollLeft, top: body.scrollTop };
  });
  body.addEventListener('pointermove', (event) => {
    if (!drag || !(event.buttons & 1)) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!body.hasPointerCapture(event.pointerId)) {
      if (Math.hypot(dx, dy) < 4) return;
      body.setPointerCapture(event.pointerId);
      body.classList.add('panning');
    }
    body.scrollTo(drag.left - dx, drag.top - dy);
  });
  function stop() {
    drag = undefined;
    body.classList.remove('panning');
  }
  body.addEventListener('pointerup', stop);
  body.addEventListener('pointercancel', stop);
  body.addEventListener('pointerleave', stop);
}

function facsimiles() {
  const container = $('#folio-grid');
  const status = $('#folio-status');
  const search = $('#folio-query');
  const viewer = $('#folio-view');
  const body = $('#scan-body');
  const spread = $('#scan-spread');
  const panel = $('#folio-text');
  const title = $('#folio-title');
  const zoom = $('#zoom');
  const preceding = $('#folio-prev');
  const following = $('#folio-next');
  const loadFull = $('#load-full');
  const exitFullScreen = installFullScreen(viewer);
  installScanDrag(body);
  let entries = [];
  let active;
  let panes = [];
  let centerX = .5;
  let centerY = .5;

  // Pair adjacent verso and recto scans in the manifest. A scan of an
  // unfolded sheet can already show several folios and needs the whole viewer.
  function isSide(page, side) {
    if (!page || page.width >= page.height) return false;
    if (!page.folios.length) return page.label === (side === 'v' ? '[Inside front cover]' : '[Back flyleaf recto]');
    return page.folios.length === 1 && /^f\d+[rv]1?$/.test(page.folios[0]) && page.folios[0].includes(side);
  }

  function visiblePages(width, height, gap) {
    if (!panel.hidden) return [active];
    const index = entries.indexOf(active);
    const start = isSide(active, 'v') ? index : index - 1;
    const left = entries[start];
    const right = entries[start + 1];
    if (!isSide(left, 'v') || !isSide(right, 'r')) return [active];
    const a = left.width / left.height;
    const b = right.width / right.height;
    // Reserve 340px of horizontal space per leaf and at least 80% of
    // the single-page height. A short viewport or zoom should not cost a page.
    const availableHeight = (width - gap) / (a + b);
    return availableHeight * Math.min(a, b) >= 340 && availableHeight >= height * .8 ? [left, right] : [active];
  }

  function updateLoadButton() {
    const loading = panes.some(pane => pane.loading);
    const loaded = panes.every(pane => pane.original);
    const retry = panes.some(pane => pane.failed);
    const multiple = panes.length > 1;
    loadFull.disabled = loading || loaded;
    if (loading) loadFull.textContent = multiple ? 'Loading originals…' : 'Loading original…';
    else if (loaded) loadFull.textContent = multiple ? 'Originals loaded' : 'Original loaded';
    else loadFull.textContent = (retry ? 'Retry' : 'Load') + (multiple ? ' originals in viewer' : ' original in viewer');
  }

  function createPane(page) {
    const stage = node('div', undefined, 'scan-stage');
    stage.dataset.scan = page.id;
    const image = node('img');
    image.draggable = false;
    image.alt = 'Manuscript scan ' + page.label;
    const error = node('p', `Scan ${page.label} unavailable. Try the Yale record.`, 'scan-message');
    error.setAttribute('role', 'status');
    error.hidden = true;
    stage.append(image, error);
    const pane = { page, stage, image, preview: page.preview_local || page.preview, previewSize: 0 };
    image.addEventListener('load', () => {
      error.hidden = true;
      if (pane.loading) {
        pane.loading = false;
        pane.original = true;
      } else pane.previewSize = image.naturalWidth;
      updateLoadButton();
    });
    image.addEventListener('error', () => {
      if (pane.loading) {
        pane.loading = false;
        pane.failed = true;
        image.src = pane.preview;
        updateLoadButton();
      } else if (pane.preview !== page.thumbnail) {
        pane.preview = page.thumbnail;
        image.src = pane.preview;
      } else {
        image.hidden = true;
        error.hidden = false;
      }
    });
    image.src = pane.preview;
    stage.addEventListener('click', (event) => focusPage(page, event.target.closest('[data-match]')?.dataset.match));
    return pane;
  }

  function openFull(pane) {
    if (pane.loading || pane.original) return;
    pane.loading = true;
    pane.failed = false;
    pane.image.hidden = false;
    pane.image.src = pane.page.full;
    updateLoadButton();
  }

  function updateCaption(match) {
    const first = entries.indexOf(panes[0].page);
    const last = first + panes.length - 1;
    preceding.disabled = first === 0;
    following.disabled = last === entries.length - 1;
    const scans = panes.length === 2 ? `Scans ${first + 1}–${last + 1}` : `Scan ${first + 1}`;
    message($('#folio-index'), `${scans} of ${number.format(entries.length)}`);
    if (panes.length === 1) message(title, active.label);
    for (const { page, stage, image, tab } of panes) {
      const current = page === active;
      stage.dataset.active = String(current);
      image.id = current ? 'folio-image' : 'facing-image';
      if (tab) tab.setAttribute('aria-pressed', String(current));
    }
    for (const card of container.querySelectorAll('[data-page]')) card.setAttribute('aria-pressed', String(card.dataset.page === active.id));
    $('#open-full').href = active.full;
    $('#open-source').href = active.source;
    updateLoadButton();
    document.dispatchEvent(new CustomEvent('facsimile:scan', { detail: { panes, active, match } }));
  }

  function focusPage(page, match) {
    if (page === active) return;
    active = page;
    history.pushState(null, '', route('/facsimiles', { page: page.id }));
    updateCaption(match);
  }

  function showPages(pages) {
    panes = pages.map(page => panes.find(pane => pane.page === page) || createPane(page));
    spread.replaceChildren(...panes.map(pane => pane.stage));
    title.replaceChildren();
    for (const pane of panes) {
      pane.tab = undefined;
      if (panes.length === 1) continue;
      const tab = node('button', pane.page.label);
      tab.type = 'button';
      tab.setAttribute('aria-label', 'Select ' + pane.page.label);
      tab.addEventListener('click', () => focusPage(pane.page));
      title.append(tab);
      pane.tab = tab;
    }
    updateCaption();
  }

  // Remember the focal point within the scan or spread, independent of zoom.
  body.addEventListener('scroll', () => {
    const { clientWidth, clientHeight, scrollWidth, scrollHeight } = body;
    if (!clientWidth || !clientHeight) return;
    centerX = (body.scrollLeft + clientWidth / 2) / scrollWidth;
    centerY = (body.scrollTop + clientHeight / 2) / scrollHeight;
  });

  function sizeScan(reset = false) {
    if (!active || !body.clientWidth || !body.clientHeight) return;
    const width = body.clientWidth;
    const height = body.clientHeight;
    const gutter = parseFloat(getComputedStyle(spread).columnGap);
    const pages = visiblePages(width, height, gutter);
    const changed = pages.length !== panes.length || pages.some((page, i) => page !== panes[i].page);
    const refocus = changed && !reset && zoom.value !== zoom.min;
    // Keep the zoomed-in point on the selected leaf as the sidebar changes.
    const previous = panes.find(pane => pane.page === active);
    let pageX = centerX;
    if (refocus && previous && panes.length === 2) {
      const x = spread.clientWidth * centerX - (previous === panes[0] ? 0 : panes[0].stage.clientWidth + gutter);
      pageX = x > 0 && x < previous.stage.clientWidth ? x / previous.stage.clientWidth : .5;
    }
    if (changed) showPages(pages);
    else if (reset) updateCaption();
    const gap = pages.length === 2 ? gutter : 0;
    const ratio = pages.reduce((sum, page) => sum + page.width / page.height, 0);
    const scanHeight = Math.min(height, (width - gap) / ratio) * Number(zoom.value) / 100;
    const scanWidth = scanHeight * ratio + gap;
    for (const { stage, page } of panes) {
      stage.style.width = scanHeight * page.width / page.height + 'px';
      stage.style.height = scanHeight + 'px';
    }
    if (reset) centerX = centerY = .5;
    if (refocus) {
      const offset = pages[0] === active ? 0 : panes[0].stage.clientWidth + gap;
      centerX = (offset + pageX * scanHeight * active.width / active.height) / scanWidth;
    }
    body.scrollTo(scanWidth * centerX - width / 2, scanHeight * centerY - height / 2);
    body.classList.toggle('can-pan', zoom.value !== zoom.min);
    $('#zoom-out').disabled = zoom.value === zoom.min;
    $('#zoom-in').disabled = zoom.value === zoom.max;
    $('#zoom-value').value = zoom.value + '%';
  }

  function select(id, navigate = true, scroll = true) {
    const selected = entries.find((page) => page.id === id);
    if (!selected) return;
    active = selected;
    if (navigate) history.pushState(null, '', route('/facsimiles', { page: id }));
    viewer.hidden = false;
    zoom.value = zoom.min;
    sizeScan(true);
    if (scroll && !viewer.classList.contains('is-fullscreen')) {
      title.focus({ preventScroll: true });
      viewer.scrollIntoView({ block: 'start' });
    }
  }

  function close(navigate = true) {
    if (navigate) history.pushState(null, '', workspacePath('/facsimiles'));
    const previous = active;
    exitFullScreen();
    viewer.hidden = true;
    active = undefined;
    document.dispatchEvent(new CustomEvent('facsimile:scan', { detail: null }));
    panes = [];
    spread.replaceChildren();
    for (const card of container.querySelectorAll('[data-page]')) card.setAttribute('aria-pressed', 'false');
    if (navigate && previous) container.querySelector(`[data-page="${CSS.escape(previous.id)}"]`)?.focus();
  }

  function match(query, page) {
    return [page.label, page.id, ...page.folios].some((value) => value.toLowerCase().includes(query));
  }

  function renderGrid() {
    const query = search.value.trim().toLowerCase();
    const listed = entries.filter((page) => match(query, page));
    const fragment = document.createDocumentFragment();
    for (const page of listed) {
      const card = node('button', undefined, 'folio-card');
      card.type = 'button';
      card.dataset.page = page.id;
      card.setAttribute('aria-controls', 'folio-view');
      card.setAttribute('aria-pressed', String(active?.id === page.id));
      const image = node('img');
      image.loading = 'lazy';
      image.decoding = 'async';
      image.alt = '';
      image.src = page.thumbnail;
      card.append(image, node('span', page.label));
      fragment.append(card);
    }
    container.replaceChildren(fragment);
    message(status, listed.length === entries.length ? `${number.format(entries.length)} digitized scans`
      : `${number.format(listed.length)} of ${number.format(entries.length)} scans match`);
  }

  function navigateURL() {
    const location = new URLSearchParams(window.location.search);
    const folio = location.get('folio');
    const page = location.get('page');
    const target = page ? entries.find((entry) => entry.id === page)
      : folio ? entries.find((entry) => entry.folios.some((value) => value.toLowerCase() === folio.toLowerCase())) : null;
    if (target) select(target.id, false);
    else close(false);
    if (!target && (page || folio)) {
      search.value = page || folio;
      renderGrid();
      message(status, 'No scan matches ' + search.value + '.');
    }
  }

  function updateZoom() {
    sizeScan();
    for (const pane of panes) {
      if (zoom.value !== zoom.min && pane.previewSize && pane.image.clientWidth > pane.previewSize && !pane.failed) openFull(pane);
    }
  }
  zoom.addEventListener('input', updateZoom);
  $('#zoom-in').addEventListener('click', () => { zoom.stepUp(); updateZoom(); });
  $('#zoom-out').addEventListener('click', () => { zoom.stepDown(); updateZoom(); });
  $('#zoom-fit').addEventListener('click', () => { zoom.value = zoom.min; sizeScan(true); });
  let lastWheelTime = -Infinity;
  let wheelDistance = 0;
  body.addEventListener('wheel', (event) => {
    if (!active || !event.ctrlKey || !event.deltaY) return;
    event.preventDefault();

    // Respond immediately, then group fine trackpad deltas into zoom steps.
    const continuing = event.timeStamp - lastWheelTime < 150 && wheelDistance * event.deltaY > 0;
    lastWheelTime = event.timeStamp;
    if (continuing && event.deltaMode === WheelEvent.DOM_DELTA_PIXEL) {
      wheelDistance += event.deltaY;
      if (Math.abs(wheelDistance) < 50) return;
    }
    wheelDistance = Math.sign(event.deltaY);

    const previous = zoom.value;
    if (event.deltaY < 0) zoom.stepUp();
    else zoom.stepDown();
    if (zoom.value === previous) return;

    // Anchor to the hovered leaf so the fixed gap between pages doesn't drift.
    const leaf = event.target.closest('.scan-stage') || spread;
    const before = leaf.getBoundingClientRect();
    const x = (event.clientX - before.left) / before.width;
    const y = (event.clientY - before.top) / before.height;
    updateZoom();
    const after = leaf.getBoundingClientRect();
    body.scrollBy(after.left + x * after.width - event.clientX, after.top + y * after.height - event.clientY);
  }, { passive: false });
  new ResizeObserver(() => sizeScan()).observe(body);
  new MutationObserver(() => sizeScan()).observe(panel, { attributes: true, attributeFilter: ['hidden'] });
  document.addEventListener('keydown', (event) => {
    if (!active || (!viewer.contains(event.target) && !viewer.classList.contains('is-fullscreen'))) return;
    if (event.key === 'Escape') return exitFullScreen();
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey ||
        event.target === body || event.target.closest('input, textarea, select, [data-key]')) return;
    if (event.key === 'ArrowLeft') preceding.click();
    else if (event.key === 'ArrowRight') following.click();
    else return;
    event.preventDefault();
  });
  preceding.addEventListener('click', () => select(entries[entries.indexOf(panes[0].page) - 1]?.id, true, false));
  following.addEventListener('click', () => select(entries[entries.indexOf(panes.at(-1).page) + 1]?.id, true, false));
  $('#close-folio').addEventListener('click', () => close());
  loadFull.addEventListener('click', () => panes.forEach(openFull));
  container.addEventListener('click', (event) => {
    const id = event.target.closest('[data-page]')?.dataset.page;
    if (id) select(id);
  });
  search.addEventListener('input', renderGrid);
  window.addEventListener('popstate', navigateURL);
  message(status, 'Loading scans…');
  read('/api/facsimiles').then((result) => {
    entries = result;
    renderGrid();
    navigateURL();
  }).catch((error) => message(status, error.message, true));
}

function guide() {
  if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
}

document.addEventListener('DOMContentLoaded', () => {
  installGlyphPreference();
  installTheme();
  for (const companion of document.querySelectorAll('[data-voynich-reading]')) {
    setGlyphs(companion, companion.dataset.voynichReading, {
      alphabet: companion.dataset.voynichAlphabet, unit: companion.dataset.voynichUnit, partial: true,
    });
  }
  const path = workspaceRoute();
  const initialize = { '/': corpus, '/facsimiles': facsimiles, '/guide': guide };
  initialize[path]?.();
}, { once: true });
