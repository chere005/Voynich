'use strict';

(() => {
  const panel = document.getElementById('folio-text');
  if (!panel || workspaceRoute() !== '/facsimiles') return;
  const get = (id) => document.getElementById(id);
  const stage = get('scan-stage');
  const image = get('folio-image');
  const surfaceSelect = get('folio-surface');
  const viewControl = get('folio-text-mode');
  const boxControl = get('folio-overlay-mode');
  const boxToggle = get('toggle-boxes');
  const textToggle = get('toggle-transcript');
  const lineList = get('folio-text-lines');
  const textPair = get('folio-text-pair');
  const plain = get('folio-text-plain');
  const preview = get('folio-text-glyphs');
  const detail = get('folio-word-detail');
  const status = get('folio-text-status');
  const copy = get('copy-folio-text');
  const showWord = get('show-folio-word');
  const layer = document.createElement('div');
  layer.id = 'folio-word-layer';
  layer.className = 'folio-word-layer';
  layer.setAttribute('role', 'group');
  layer.setAttribute('aria-label', 'Word boxes on the scan');
  stage.append(layer);

  let packet;
  let surface;
  let selected;
  let pending;
  let visibleTier = 'safe';
  let tokens = new Map();
  let matches = new Map();
  const number = new Intl.NumberFormat();

  function tokenKey(locus, position) {
    return `${locus}:${position}`;
  }

  function buildIndexes() {
    tokens = new Map();
    matches = new Map();
    for (const line of surface.loci) {
      for (const token of line.tokens) {
        const key = tokenKey(line.locus, token.position);
        tokens.set(key, { key, line, token, matches: [] });
      }
      for (const match of line.matches) {
        const key = match.position === null ? match.id : tokenKey(line.locus, match.position);
        if (!tokens.has(key)) tokens.set(key, { key, line, matches: [] });
        const entry = tokens.get(key);
        entry.matches.push(match);
        matches.set(match.id, entry);
      }
    }
  }

  function plainText(mode = viewControl.value) {
    return surface.loci.map((line) => mode === 'raw' ? `<${line.locus}> ${line.raw}` :
      line.tokens.map((token) => mode === 'preview' ? token.word || '?' : token.word).join(' ')).join('\n');
  }

  function refreshText() {
    const reading = viewControl.value === 'reading';
    lineList.hidden = !reading;
    textPair.hidden = reading;
    if (!reading) plain.value = plainText();
  }

  function drawTranscript() {
    const fragment = document.createDocumentFragment();
    let first = true;
    for (const line of surface.loci) {
      const row = document.createElement('li');
      row.dataset.locus = line.locus;
      const label = node('div', undefined, 'folio-locus-label');
      label.append(node('code', line.locus));
      const notation = locusNotation(line.locus);
      if (notation) label.append(node('span', notation));
      row.append(label);
      for (const token of line.tokens) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `folio-transcript-word${token.certain ? '' : ' is-uncertain'}`;
        button.dataset.key = tokenKey(line.locus, token.position);
        button.textContent = token.word;
        window.VoynichGlyphs.append(button, token.word || '?', { unit: 'word', partial: true });
        if (!token.certain) button.title = token.form;
        button.setAttribute('aria-pressed', 'false');
        button.tabIndex = first ? 0 : -1;
        first = false;
        row.append(button, ' ');
      }
      fragment.append(row);
    }
    lineList.replaceChildren(fragment);
    lineList.scrollTop = 0;
    window.VoynichGlyphs.set(preview, plainText('preview'), { partial: true });
    preview.scrollTop = 0;
    refreshText();
  }

  function boxFor(match) {
    return boxControl.value === 'safe' ? match.safe_box : match.box || match.safe_box;
  }

  function setBoxMode(mode) {
    if (mode !== 'off') visibleTier = mode;
    boxControl.value = mode;
    boxToggle.setAttribute('aria-pressed', String(mode !== 'off' && !boxToggle.disabled));
    drawBoxes();
  }

  function drawBoxes() {
    layer.replaceChildren();
    layer.hidden = !surface || boxControl.value === 'off' || image.hidden || !image.complete || !image.naturalWidth;
    if (layer.hidden) return;
    const { width, height } = packet.scan;
    const fragment = document.createDocumentFragment();
    for (const [id, entry] of matches) {
      const match = entry.matches.find((candidate) => candidate.id === id);
      const box = boxFor(match);
      if (!box) continue;
      const [x0, y0, x1, y1] = box;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'folio-word-box';
      button.dataset.key = entry.key;
      button.dataset.match = id;
      button.setAttribute('aria-label', `${match.word || 'Unreadable word'}, ${entry.line.locus}`);
      button.setAttribute('aria-pressed', String(selected?.key === entry.key));
      button.tabIndex = fragment.firstChild ? -1 : 0;
      Object.assign(button.style, {
        left: `${100 * x0 / width}%`, top: `${100 * y0 / height}%`,
        width: `${100 * (x1 - x0) / width}%`, height: `${100 * (y1 - y0) / height}%`,
      });
      fragment.append(button);
    }
    layer.append(fragment);
  }

  function addAction(fragment, caption, path, options) {
    const a = document.createElement('a');
    a.href = route(path, options);
    a.textContent = caption;
    fragment.append(a);
    return a;
  }

  function addCopyWord(fragment, word) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'folio-copy-word';
    button.textContent = 'Copy word';
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(word);
        button.textContent = 'Copied';
        get('folio-copy-status').textContent = 'Word copied.';
      } catch {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(get('folio-selected-word'));
        selection.removeAllRanges();
        selection.addRange(range);
        get('folio-copy-status').textContent = 'Word selected.';
      }
    });
    fragment.append(button);
  }

  function highlight(entry) {
    for (const container of [layer, lineList]) {
      for (const active of container.querySelectorAll('[aria-pressed="true"]')) active.setAttribute('aria-pressed', 'false');
      for (const picked of container.querySelectorAll(`[data-key="${CSS.escape(entry.key)}"]`)) picked.setAttribute('aria-pressed', 'true');
    }
    highlightLine(entry.line);
  }

  function highlightLine(line) {
    lineList.querySelector('.is-selected')?.classList.remove('is-selected');
    const row = lineList.querySelector(`[data-locus="${CSS.escape(line.locus)}"]`);
    row?.classList.add('is-selected');
    if (row && !panel.hidden && !lineList.hidden) {
      const edge = lineList.getBoundingClientRect();
      const bounds = row.getBoundingClientRect();
      if (bounds.bottom > edge.bottom || bounds.top < edge.top) lineList.scrollTop += bounds.top - edge.top - 12;
    }
  }

  function inspect(key, matchId) {
    const entry = tokens.get(key);
    if (!entry) return;
    const match = matchId ? entry.matches.find((candidate) => candidate.id === matchId) : null;
    selected = entry;
    const word = entry.token?.word || match?.word || '';
    get('folio-selected-word').textContent = word || 'Unreadable word';
    window.VoynichGlyphs.set(get('folio-selected-glyphs'), word || '?', { unit: 'word', partial: true });
    const annotation = match ? ` · Image tiers ${match.tiers.join(', ')}` + (entry.token ? '' : ' · Alignment reading') : '';
    const detailText = !entry.matches.length ? ' · No word box on this scan' : annotation;
    get('folio-word-reference').textContent = `${entry.line.locus}${detailText}`;
    const notation = get('folio-word-notation');
    notation.textContent = locusNotation(entry.line.locus);
    notation.hidden = !notation.textContent;
    const other = [];
    if (match?.takahashi && match.takahashi !== match.word) other.push(['Takahashi', match.takahashi]);
    if (match?.reference && match.reference !== match.word) other.push(['Reference', match.reference]);
    if (match && match.word !== word) other.unshift(['Boxed segment', match.word]);
    const variants = get('folio-word-variants');
    variants.replaceChildren();
    for (const [index, [label, reading]] of other.entries()) {
      if (index) variants.append(' · ');
      const value = node('span', `${label} ${reading}`, 'eva-pair');
      window.VoynichGlyphs.append(value, reading, { unit: 'word', partial: true });
      variants.append(value);
    }
    variants.hidden = !other.length;
    const actions = document.createDocumentFragment();
    if (word) addCopyWord(actions, word);
    if (word && !word.includes('?') && entry.token?.readable !== false) {
      const args = { word, alphabet: 'eva', edition: 'ZL3b' };
      const concordance = addAction(actions, 'Find in corpus', '/', args);
      concordance.hash = 'rankings';
      addAction(actions, 'Graph', '/graph', args);
    }
    addAction(actions, 'Compare editions', '/convert', { locus: entry.line.locus, text: word });
    get('folio-word-actions').replaceChildren(actions);
    showWord.hidden = !entry.matches.length;
    detail.hidden = false;
    highlight(entry);
    if (match && !panel.hidden) detail.scrollIntoView({ block: 'nearest' });
  }

  function activateSurface(folio) {
    surface = packet.surfaces.find((item) => item.folio === folio);
    selected = undefined;
    detail.hidden = true;
    buildIndexes();
    visibleTier = surface.default_boxes ? 'safe' : 'all';
    boxToggle.disabled = boxControl.disabled = !surface.located;
    boxControl.querySelector('[value="safe"]').disabled = !surface.default_boxes;
    boxToggle.title = surface.located ? 'Show or hide word boxes on the scan' : 'No word boxes on this surface';
    const itemLabel = surface.loci.length === 1 ? 'text item' : 'text items';
    status.textContent = `${surface.folio} · ${number.format(surface.loci.length)} ${itemLabel} · ` +
      `${number.format(surface.located)} boxed word segments` +
      (surface.grade ? ` · Alignment grade ${surface.grade}` : '') +
      (surface.located ? '' : '. The text is available below.');
    drawTranscript();
    setBoxMode(boxControl.value === 'off' ? 'off' : visibleTier);
  }

  function restoreSourceLink(query) {
    const locus = query.get('locus');
    if (!locus) return;
    const line = surface.loci.find((item) => item.locus === locus || item.locus.split(',')[0] === locus.split(',')[0]);
    if (!line) return;
    const position = Number(query.get('position'));
    const word = query.get('word');
    const token = line.tokens.find((item) => item.position === position && (!word || item.word === word))
      || line.tokens.find((item) => item.word === word);
    if (token) inspect(tokenKey(line.locus, token.position));
    else highlightLine(line);
  }

  function openPage(scan) {
    pending?.abort();
    packet = surface = selected = undefined;
    layer.replaceChildren();
    lineList.replaceChildren();
    plain.value = '';
    for (const reset of [layer, lineList, textPair, detail, get('folio-text-controls')]) reset.hidden = true;
    copy.disabled = true;
    copy.textContent = 'Copy text';
    boxToggle.disabled = true;
    boxToggle.setAttribute('aria-pressed', 'false');
    boxToggle.title = 'No word boxes on this scan';
    panel.scrollTop = 0;
    if (!scan) return;
    status.textContent = 'Loading transcription…';
    const request = new AbortController();
    pending = request;
    const query = new URLSearchParams({ page: scan.id });
    fetch(workspacePath(`/api/facsimile-text?${query}`), { signal: request.signal }).then((response) => {
      if (!response.ok) throw new Error('Could not load transcription.');
      return response.json();
    }).then((data) => {
      if (request.signal.aborted || data.scan.id !== scan.id) return;
      packet = data;
      if (!data.surfaces.length) {
        status.textContent = 'No ZL3b text for this scan.';
        return;
      }
      surfaceSelect.replaceChildren(...data.surfaces.map((item) => new Option(item.folio, item.folio)));
      const location = new URLSearchParams(window.location.search);
      const requested = location.get('folio');
      if (data.surfaces.some((item) => item.folio === requested)) surfaceSelect.value = requested;
      get('folio-surface-control').hidden = data.surfaces.length === 1;
      get('folio-text-controls').hidden = false;
      copy.disabled = false;
      activateSurface(surfaceSelect.value);
      restoreSourceLink(location);
    }).catch((error) => {
      if (!request.signal.aborted) status.textContent = error.message;
    });
  }

  function keyboardMove(event) {
    const button = event.target.closest('[data-key]');
    if (!button) return;
    const keys = [...event.currentTarget.querySelectorAll('[data-key]')];
    const current = keys.indexOf(button);
    const offsets = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? keys.length - 1 : current + offsets[event.key];
    if (!Number.isInteger(next)) return;
    event.preventDefault();
    const target = keys[Math.max(0, Math.min(next, keys.length - 1))];
    button.tabIndex = -1;
    target.tabIndex = 0;
    target.focus();
  }

  document.addEventListener('facsimile:scan', (event) => openPage(event.detail));
  surfaceSelect.addEventListener('change', () => activateSurface(surfaceSelect.value));
  viewControl.addEventListener('change', refreshText);
  boxControl.addEventListener('change', () => setBoxMode(boxControl.value));
  boxToggle.addEventListener('click', () => setBoxMode(boxControl.value === 'off' ? visibleTier : 'off'));
  textToggle.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    textToggle.setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden && selected) {
      highlightLine(selected.line);
      panel.scrollTop = 0;
    }
  });
  image.addEventListener('load', drawBoxes);
  image.addEventListener('error', () => { layer.hidden = true; });
  for (const container of [layer, lineList]) {
    container.addEventListener('keydown', keyboardMove);
    container.addEventListener('click', (event) => {
      const button = event.target.closest('[data-key]');
      if (!button) return;
      const previous = container.querySelector('[tabindex="0"]');
      if (previous) previous.tabIndex = -1;
      button.tabIndex = 0;
      inspect(button.dataset.key, button.dataset.match);
    });
  }
  showWord.addEventListener('click', () => {
    if (!selected) return;
    let box = layer.querySelector(`[data-key="${CSS.escape(selected.key)}"]`);
    if (!box) {
      setBoxMode('all');
      box = layer.querySelector(`[data-key="${CSS.escape(selected.key)}"]`);
    }
    if (box) {
      box.scrollIntoView({ block: 'nearest', inline: 'center' });
      box.focus({ preventScroll: true });
    }
  });
  copy.addEventListener('click', async () => {
    if (!surface) return;
    const text = plainText();
    try {
      await navigator.clipboard.writeText(text);
      get('folio-copy-status').textContent = 'Transcription copied.';
      copy.textContent = 'Copied';
      setTimeout(() => { copy.textContent = 'Copy text'; }, 1200);
    } catch {
      if (viewControl.value === 'reading') viewControl.value = 'plain';
      refreshText();
      plain.focus();
      plain.select();
      get('folio-copy-status').textContent = 'Text selected.';
    }
  });
})();
