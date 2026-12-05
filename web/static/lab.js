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
const supportedEVA = /^[a-vx-z']+$/i;
const unknownGlyph = '⋯';
const unknownGlyphHint = 'Unmapped manuscript glyphs are shown as ⋯.';
const strokeGlyphHint = 'Sign containing stroke ';
const glyphKeys = new WeakMap();

function mappedGlyph(map, key) {
  return map && Object.hasOwn(map, key) ? map[key] : undefined;
}

function glyphUnit(unit, alphabet, maps, kind) {
  const direct = mappedGlyph(kind === 'character' ? maps?.characters : undefined, unit) || mappedGlyph(maps?.glyphs, unit);
  if (direct) return direct;
  if (alphabet === 'eva') {
    if (supportedEVA.test(unit)) return unit;
    if (unit.startsWith('{') && unit.endsWith('}')) return glyphWord(unit.slice(1, -1), alphabet, maps);
    return mappedGlyph(maps?.extended, unit) || unknownGlyph;
  }
  return unknownGlyph;
}

function glyphWord(word, alphabet, maps) {
  const whole = mappedGlyph(maps?.glyphs, word);
  if (whole) return whole;
  if (alphabet === 'eva' && supportedEVA.test(word)) return word;

  let units;
  if (alphabet === 'eva') units = word.match(/\{[^{}]+\}|@\d{3};|./gu);
  else if (alphabet === 'sta') units = word.match(/[A-Z][a-z0-9]|@\d{3};|./gu);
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
  if (typeof text !== 'string' || !text.trim()) return '';
  const maps = window.VoynichTranscriptionGlyphs?.[alphabet];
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

function setGlyphs(element, text, options) {
  const face = glyphText(text, options);
  element.classList.add('eva-companion');
  element.setAttribute('aria-hidden', 'true');
  element.dataset.evaText = face;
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

window.VoynichGlyphs = Object.freeze({ append: appendGlyphs, set: setGlyphs, text: glyphText });

function installGlyphPreference() {
  const toggle = $('#eva-glyph-switch');
  if (!toggle) return;
  const root = document.documentElement;
  function apply(enabled) {
    root.dataset.evaGlyphs = enabled ? 'on' : 'off';
    toggle.setAttribute('aria-pressed', String(enabled));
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
      const composerLink = $('#compose-word');
      composerLink.hidden = alphabet.value !== metadata.default_alphabet;
      composerLink.href = route('/compose', { word });
      $('#graph-word-link').href = route('/graph', { word, alphabet: alphabet.value, edition: edition.value });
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

function composer() {
  const keyboard = $('#eva-keys');
  const field = $('#eva-text');
  const parseStatus = $('#parse-status');
  const parseResults = $('#parse-results');
  const form = $('#generate-form');
  const anchor = $('#anchor');
  const generatorStatus = $('#generator-status');
  const generated = $('#generated');
  const generateButton = form.querySelector('button[type=submit]');
  let joinedGlyphs = [];
  let generatedText;
  let parseRequest = 0;
  let timer;

  function renderParse(result) {
    if (result.valid) {
      const count = result.words.length;
      message(parseStatus, count ? `${number.format(count)} valid EVA ${count === 1 ? 'word' : 'words'}` : 'Enter EVA.');
    } else message(parseStatus, 'Check highlighted words.', true);
    const items = [];
    for (const word of result.words) {
      const item = node('li', undefined, 'parsed-word');
      const attestation = word.known ? number.format(word.count) + ' in ZL3b' : 'unattested';
      const reading = node('span', undefined, 'eva-pair parsed-reading');
      reading.append(node('code', word.value));
      appendGlyphs(reading, word.value, { unit: 'word' });
      const segments = node('span', undefined, 'parsed-segments');
      for (const glyph of word.glyphs) {
        const segment = node('span', undefined, 'parsed-segment');
        appendGlyphs(segment, glyph, { unit: 'glyph' });
        segment.append(node('code', glyph));
        segments.append(segment, ' ');
      }
      item.append(reading, segments, node('span', attestation, 'parsed-count'));
      items.push(item);
    }
    for (const error of result.errors) {
      const item = node('li');
      item.append(node('strong', error.value, 'error'), node('span', error.message));
      items.push(item);
    }
    parseResults.replaceChildren(...items);
  }

  function updateEditor() {
    const request = ++parseRequest;
    clearTimeout(timer);
    const text = field.value;
    sessionStorage.setItem('voynich-eva', text);
    setGlyphs($('#eva-preview'), text.toLowerCase(), { partial: true });
    $('#preview-empty').hidden = Boolean(text.trim());
    if (!text.trim()) {
      renderParse({ valid: true, words: [], errors: [] });
      return;
    }
    message(parseStatus, 'Parsing…');
    parseResults.replaceChildren();
    timer = setTimeout(async () => {
      try {
        const result = await read('/api/parse', { text });
        if (request === parseRequest) renderParse(result);
      } catch (error) {
        if (request !== parseRequest) return;
        parseResults.replaceChildren();
        message(parseStatus, error.message, true);
      }
    }, 140);
  }

  function edit(text, remove = false) {
    let start = field.selectionStart;
    const end = field.selectionEnd;
    if (remove && start === end && start > 0) {
      const prefix = field.value.substring(0, start);
      const glyph = joinedGlyphs.find((value) => prefix.endsWith(value));
      start -= glyph?.length || 1;
    }
    if (field.value.length - (end - start) + text.length > field.maxLength) return;
    field.setRangeText(text, start, end, 'end');
    updateEditor();
    field.focus();
  }

  function renderKeyboard(glyphs) {
    const available = new Set(glyphs);
    joinedGlyphs = glyphs.filter((glyph) => glyph.length > 1).sort((one, other) => other.length - one.length);
    const rows = [
      ['top', 'qwertyuiop'],
      ['home', "asdfghjkl'"],
      ['bottom', 'zxcvbnm'],
      ['joined', joinedGlyphs],
    ];
    for (const [name, keys] of rows) {
      const row = node('div', undefined, `key-row key-row-${name}`);
      for (const glyph of keys) {
        const key = node('button', undefined, 'key');
        key.type = 'button';
        key.disabled = !available.has(glyph);
        if (key.disabled) {
          key.title = `${glyph.toUpperCase()} is unavailable in Basic EVA`;
          key.setAttribute('aria-label', key.title);
        } else {
          key.dataset.glyph = glyph;
          key.setAttribute('aria-label', 'Insert ' + glyph);
          appendGlyphs(key, glyph);
        }
        key.append(node('small', glyph));
        row.append(key);
      }
      keyboard.append(row);
    }
  }

  function renderNeighbors(target, entries) {
    target.replaceChildren();
    for (const neighbor of entries.slice(0, 8)) {
      const item = node('li');
      const button = node('button', neighbor.word, 'transliterated');
      button.type = 'button';
      button.title = 'Use ' + neighbor.word + ' as starting word';
      button.dataset.anchor = neighbor.word;
      appendGlyphs(button, neighbor.word);
      item.append(button, node('span', number.format(neighbor.count)));
      target.append(item);
    }
    if (!entries.length) target.append(node('li', 'No eligible neighbors.', 'muted'));
  }

  function renderEvidence(entries) {
    const trace = $('#trace');
    trace.replaceChildren();
    for (const step of entries) {
      const item = node('li');
      const words = step.direction === 'left' ? [step.to, step.from] : [step.from, step.to];
      if (step.context_word) {
        if (step.direction === 'left') words.push(step.context_word);
        else words.unshift(step.context_word);
      }
      const examples = node('span', undefined, 'trace-examples');
      const selected = step.selected_evidence || (step.examples || []).find((source) => source.folio === step.selected_folio);
      if (step.selected_folio) {
        const chosen = folioLink(step.selected_folio, selected?.locus || step.selected_folio, selected?.locus);
        chosen.className = 'selected-evidence';
        chosen.title ||= 'Selected source folio ' + step.selected_folio;
        examples.append(chosen);
      }
      const sources = (step.examples || []).filter((source) => source.folio !== step.selected_folio).slice(0, 5);
      for (const source of sources) examples.append(folioLink(source.folio, source.locus || source.folio, source.locus));
      const type = step.context_word ? 'triple' : 'pair';
      const reading = node('span', undefined, 'eva-pair');
      reading.append(node('code', words.join(' → ')));
      appendGlyphs(reading, words.join(' '));
      item.append(reading, document.createTextNode(` · ${number.format(step.count)} attested · ${type} · `), examples);
      trace.append(item);
    }
    if (!entries.length) trace.append(node('li', 'No eligible transitions.', 'muted'));
  }

  keyboard.addEventListener('click', (event) => {
    const button = event.target.closest('[data-glyph]');
    if (button) edit(button.dataset.glyph);
  });
  $('.keyboard-actions').addEventListener('click', (event) => {
    const action = event.target.closest('[data-edit]')?.dataset.edit;
    if (action === 'space') edit(' ');
    else if (action === 'backspace') edit('', true);
  });
  $('#quick-words').addEventListener('click', (event) => {
    const word = event.target.closest('[data-word]')?.dataset.word;
    if (!word) return;
    const before = field.value.substring(0, field.selectionStart);
    const after = field.value.substring(field.selectionEnd);
    const prefix = before && /[^\s.]$/.test(before) ? ' ' : '';
    const suffix = !after || /^[^\s.]/.test(after) ? ' ' : '';
    edit(prefix + word + suffix);
  });
  field.addEventListener('input', updateEditor);
  $('#clear').addEventListener('click', () => {
    field.value = '';
    updateEditor();
    field.focus();
  });
  $('#use-generated').addEventListener('click', () => {
    field.value = generatedText;
    updateEditor();
    field.focus();
  });
  $('.nearby').addEventListener('click', (event) => {
    const word = event.target.closest('[data-anchor]')?.dataset.anchor;
    if (word) {
      anchor.value = word;
      anchor.focus();
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    message(generatorStatus, 'Finding neighbors…');
    generated.hidden = true;
    generateButton.disabled = true;
    try {
      const options = Object.fromEntries(new FormData(form));
      for (const key of Object.keys(options)) options[key] = options[key].trim();
      const result = await read('/api/generate', options);
      generatedText = result.generated;
      setGlyphs($('#generated-script'), generatedText);
      $('#generated-text').textContent = generatedText;
      renderNeighbors($('#left-context'), result.left);
      renderNeighbors($('#right-context'), result.right);
      renderEvidence(result.trace);
      message(generatorStatus, result.parse.valid ? 'Valid EVA phrase.' : 'Invalid EVA phrase.', !result.parse.valid);
      $('#use-generated').disabled = !result.parse.valid;
      generated.hidden = false;
    } catch (error) {
      message(generatorStatus, error.message, true);
    } finally {
      generateButton.disabled = false;
    }
  });

  const startingWord = params.get('word');
  if (startingWord) anchor.value = startingWord;
  field.value = (sessionStorage.getItem('voynich-eva') || startingWord || '').slice(0, field.maxLength);
  read('/api/keyboard').then((result) => renderKeyboard(result.glyphs))
    .catch((error) => message(keyboard, error.message, true));
  read('/api/rankings', { kind: 'words', limit: 20 }).then((result) => {
    const common = result.rows.filter((row) => /^[a-vx-z']+$/.test(row.value)).slice(0, 8);
    for (const row of common) {
      const word = node('button', row.value, 'button secondary small transliterated');
      word.type = 'button';
      word.dataset.word = row.value;
      appendGlyphs(word, row.value);
      $('#quick-words').append(word);
    }
    $('#quick-word-row').hidden = !common.length;
  }).catch(() => {});
  updateEditor();
}

function facsimiles() {
  const container = $('#folio-grid');
  const status = $('#folio-status');
  const search = $('#folio-query');
  const viewer = $('#folio-view');
  const body = $('#scan-body');
  const img = $('#folio-image');
  const zoom = $('#zoom');
  const preceding = $('#folio-prev');
  const following = $('#folio-next');
  const loadFull = $('#load-full');
  let entries = [];
  let active;
  let previewSize = 0;
  let fallbackWasTried = false;
  let loadingFull = false;

  function sizeScan(reset = false) {
    if (!active) return;
    const ratio = active.width / active.height;
    const fitWidth = Math.min(body.clientWidth, body.clientHeight * ratio);
    img.style.width = Math.ceil(fitWidth * Number(zoom.value) / 100) + 'px';
    $('#zoom-value').value = zoom.value + '%';
    if (reset) body.scrollTo(0, 0);
  }

  function select(id, navigate = true, scroll = true) {
    const selected = entries.find((page) => page.id === id);
    if (!selected) return;
    active = selected;
    if (navigate) history.pushState(null, '', route('/facsimiles', { page: id }));
    for (const card of container.querySelectorAll('[data-page]')) card.setAttribute('aria-pressed', String(card.dataset.page === id));
    const index = entries.indexOf(active);
    viewer.hidden = false;
    message($('#folio-title'), active.label);
    message($('#folio-index'), `Scan ${number.format(index + 1)} of ${number.format(entries.length)}`);
    $('#open-full').href = active.full;
    $('#open-source').href = active.source;
    $('#folio-error').hidden = true;
    preceding.disabled = index === 0;
    following.disabled = index === entries.length - 1;
    zoom.value = '100';
    previewSize = 0;
    fallbackWasTried = false;
    loadingFull = false;
    img.hidden = false;
    img.alt = 'Manuscript scan ' + active.label;
    img.src = active.preview_local || active.preview;
    loadFull.disabled = false;
    loadFull.textContent = 'Load original in viewer';
    sizeScan(true);
    document.dispatchEvent(new CustomEvent('facsimile:scan', { detail: active }));
    if (scroll) {
      $('#folio-title').focus({ preventScroll: true });
      viewer.scrollIntoView({ block: 'start' });
    }
  }

  function close(navigate = true) {
    if (navigate) history.pushState(null, '', workspacePath('/facsimiles'));
    const previous = active;
    viewer.hidden = true;
    active = undefined;
    document.dispatchEvent(new CustomEvent('facsimile:scan', { detail: null }));
    img.removeAttribute('src');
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

  function openFull() {
    if (!active || loadingFull || img.src === active.full) return;
    loadingFull = true;
    loadFull.disabled = true;
    loadFull.textContent = 'Loading original…';
    img.src = active.full;
  }

  img.addEventListener('load', () => {
    if (!active) return;
    if (loadingFull) {
      loadFull.textContent = 'Original loaded';
      loadingFull = false;
    } else previewSize = img.naturalWidth;
    sizeScan();
  });
  img.addEventListener('error', () => {
    if (!active) return;
    if (loadingFull) {
      loadingFull = false;
      loadFull.disabled = false;
      loadFull.textContent = 'Retry original in viewer';
      img.src = fallbackWasTried ? active.thumbnail : active.preview_local || active.preview;
      return;
    }
    if (!fallbackWasTried) {
      fallbackWasTried = true;
      img.src = active.thumbnail;
      return;
    }
    img.hidden = true;
    $('#folio-error').hidden = false;
  });
  zoom.addEventListener('input', () => {
    sizeScan();
    if (previewSize && img.clientWidth > previewSize) openFull();
  });
  window.addEventListener('resize', () => sizeScan());
  preceding.addEventListener('click', () => select(entries[entries.indexOf(active) - 1]?.id, true, false));
  following.addEventListener('click', () => select(entries[entries.indexOf(active) + 1]?.id, true, false));
  $('#close-folio').addEventListener('click', () => close());
  loadFull.addEventListener('click', openFull);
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
  const initialize = { '/': corpus, '/compose': composer, '/facsimiles': facsimiles, '/guide': guide };
  initialize[path]?.();
}, { once: true });
