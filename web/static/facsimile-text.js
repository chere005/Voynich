'use strict';

(() => {
  const panel = document.getElementById('folio-text');
  if (!panel || workspaceRoute() !== '/facsimiles') return;
  const get = (id) => document.getElementById(id);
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
  const views = new Map();
  let current;
  let surface;
  let selected;
  let visibleTier = 'safe';
  const number = new Intl.NumberFormat();

  function tokenKey(locus, position) {
    return `${locus}:${position}`;
  }

  function buildIndexes(surface) {
    const tokens = new Map();
    const matches = new Map();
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
        matches.set(match.id, { match, entry });
      }
    }
    return { tokens, matches, surface };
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

  function setBoxMode(mode) {
    if (mode !== 'off') visibleTier = mode;
    boxControl.value = mode;
    drawBoxes();
  }

  function drawLayer(view) {
    const { layer, pane, index } = view;
    const { image } = pane;
    layer.hidden = !index || boxControl.value === 'off' || image.hidden || !image.complete || !image.naturalWidth;
    if (layer.hidden) {
      layer.replaceChildren();
      view.drawn = undefined;
      return;
    }
    // Keep keyboard focus when the facing scan finishes loading or becomes active.
    const safe = boxControl.value === 'safe' && index.surface.default_boxes > 0;
    if (view.drawn === index && view.safe === safe) {
      if (view !== current || !selected) {
        for (const box of layer.querySelectorAll('[aria-pressed="true"]')) box.setAttribute('aria-pressed', 'false');
      }
      return;
    }
    view.drawn = index;
    view.safe = safe;
    const { width, height } = view.packet.scan;
    const fragment = document.createDocumentFragment();
    for (const [id, { match, entry }] of index.matches) {
      const box = safe ? match.safe_box : match.box || match.safe_box;
      if (!box) continue;
      const [x0, y0, x1, y1] = box;
      const button = node('button', undefined, 'folio-word-box');
      button.type = 'button';
      button.dataset.key = entry.key;
      button.dataset.match = id;
      button.setAttribute('aria-label', `${match.word || 'Unreadable word'}, ${entry.line.locus}`);
      button.setAttribute('aria-pressed', String(view === current && selected?.key === entry.key));
      button.tabIndex = fragment.firstChild ? -1 : 0;
      Object.assign(button.style, {
        left: `${100 * x0 / width}%`, top: `${100 * y0 / height}%`,
        width: `${100 * (x1 - x0) / width}%`, height: `${100 * (y1 - y0) / height}%`,
      });
      fragment.append(button);
    }
    layer.replaceChildren(fragment);
  }

  function drawBoxes() {
    boxToggle.disabled = ![...views.values()].some(view => view.index?.surface.located);
    boxToggle.title = boxToggle.disabled ? 'No word boxes on this scan' : 'Show or hide word boxes';
    boxToggle.setAttribute('aria-pressed', String(boxControl.value !== 'off' && !boxToggle.disabled));
    for (const view of views.values()) drawLayer(view);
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
    for (const container of [current.layer, lineList]) {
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
    const entry = current.index.tokens.get(key);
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

  function activateSurface(folio, keepTier = false) {
    surface = current.packet.surfaces.find((item) => item.folio === folio);
    selected = undefined;
    detail.hidden = true;
    if (current.index?.surface !== surface) current.index = buildIndexes(surface);
    if (!keepTier || !surface.default_boxes) visibleTier = surface.default_boxes ? 'safe' : 'all';
    boxControl.disabled = !surface.located;
    boxControl.querySelector('[value="safe"]').disabled = !surface.default_boxes;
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

  // The sidebar follows the selected page. Each visible scan has its own
  // transcription request and coordinate system, including the facing page.
  function displayPage(match) {
    const data = current.packet;
    if (!data?.surfaces.length) {
      status.textContent = data ? 'No ZL3b text for this scan.' : current.error || 'Loading transcription…';
      drawBoxes();
      return;
    }
    surfaceSelect.replaceChildren(...data.surfaces.map((item) => new Option(item.folio, item.folio)));
    const location = new URLSearchParams(window.location.search);
    const requested = location.get('folio');
    if (data.surfaces.some((item) => item.folio === requested)) surfaceSelect.value = requested;
    get('folio-surface-control').hidden = data.surfaces.length === 1;
    get('folio-text-controls').hidden = false;
    copy.disabled = false;
    activateSurface(surfaceSelect.value, Boolean(current.index));
    const target = current.index.matches.get(match);
    if (target) inspect(target.entry.key, match);
    else restoreSourceLink(location);
  }

  function mount(pane) {
    const layer = node('div', undefined, 'folio-word-layer');
    layer.hidden = true;
    layer.setAttribute('role', 'group');
    layer.setAttribute('aria-label', 'Word boxes on ' + pane.page.label);
    pane.stage.append(layer);
    const controller = new AbortController();
    const { signal } = controller;
    const view = { pane, layer, controller };
    views.set(pane, view);
    bindWords(layer, view);
    pane.image.addEventListener('load', () => drawLayer(view), { signal });
    pane.image.addEventListener('error', () => { layer.hidden = true; }, { signal });
    const query = new URLSearchParams({ page: pane.page.id });
    fetch(workspacePath(`/api/facsimile-text?${query}`), { signal }).then((response) => {
      if (!response.ok) throw new Error('Could not load transcription.');
      return response.json();
    }).then((data) => {
      if (signal.aborted || data.scan.id !== pane.page.id) return;
      view.packet = data;
      if (view === current) displayPage();
      else if (data.surfaces.length) {
        view.index = buildIndexes(data.surfaces[0]);
        drawBoxes();
      }
    }).catch((error) => {
      if (signal.aborted) return;
      view.error = error.message;
      if (view === current) status.textContent = view.error;
    });
  }

  function openPage(layout) {
    const panes = layout?.panes || [];
    for (const [pane, view] of views) {
      if (panes.includes(pane)) continue;
      view.controller.abort();
      views.delete(pane);
    }
    for (const pane of panes) if (!views.has(pane)) mount(pane);
    const next = views.get(panes.find(pane => pane.page === layout.active));
    if (current === next) {
      drawBoxes();
      return;
    }
    current = next;
    surface = selected = undefined;
    lineList.replaceChildren();
    plain.value = '';
    for (const reset of [lineList, textPair, detail, get('folio-text-controls')]) reset.hidden = true;
    copy.disabled = true;
    copy.textContent = 'Copy text';
    panel.scrollTop = 0;
    if (current) displayPage(layout.match);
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
  function bindWords(container, view) {
    container.addEventListener('keydown', keyboardMove);
    container.addEventListener('click', (event) => {
      const button = event.target.closest('[data-key]');
      if (!button || (view && view !== current)) return;
      const previous = container.querySelector('[tabindex="0"]');
      if (previous) previous.tabIndex = -1;
      button.tabIndex = 0;
      inspect(button.dataset.key, button.dataset.match);
    });
  }
  bindWords(lineList);
  showWord.addEventListener('click', () => {
    if (!selected) return;
    const { layer } = current;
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
