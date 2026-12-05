'use strict';

(() => {
  if (workspaceRoute() !== '/convert') return;
  const find = (selector) => document.querySelector(selector);
  const integer = new Intl.NumberFormat('en-US');
  const query = new URLSearchParams(location.search);
  const settings = {
    segment: ['EVA', 'Glyph units', 'daiin chody qokeedy', 'Middle dots separate glyphs. Spacing stays intact.'],
    join: ['Glyph units', 'EVA', 'd·a·i·i·n ch·o·d·y', 'Paste dotted units to recover EVA.'],
    'eva-cuva': ['EVA', 'Cuva', 'daiin chody ckh', 'Cuva merges signs, including a and u.'],
    'currier-eva': ['Currier', 'EVA', '8AM OFAD', 'Keep Currier case and digits.'],
    'fsg-eva': ['FSG', 'EVA', '8AM 2DZCG', 'Keep FSG case and digits. Longer rules apply first.'],
    'sta-eva': ['STA-1', 'Extended EVA', 'B1A3G1 K3DcG1', 'STA-1 is case-sensitive. EVA preserves rare codes.'],
    'sta-aaa': ['STA-1', 'AAA strokes', 'B1A3G1 K3DcG1', 'STA-1 is case-sensitive. AAA marks joins with : and adjacency with ~.'],
  };
  const readingModes = { eva: 'segment', currier: 'currier-eva', fsg: 'fsg-eva', sta: 'sta-eva' };
  const sourceNames = { eva: 'EVA', currier: 'Currier', fsg: 'FSG', sta: 'STA-1', v101: 'Voynich 101', slot: 'Slot', cuva: 'Cuva', aaa: 'AAA' };
  const systemAlphabet = { EVA: 'eva', 'Glyph units': 'eva', 'Extended EVA': 'eva', Currier: 'currier', FSG: 'fsg',
    'STA-1': 'sta', Cuva: 'cuva', 'AAA strokes': 'aaa' };
  const sourceAlphabet = Object.hasOwn(sourceNames, query.get('alphabet')) ? query.get('alphabet') : 'eva';
  const sourceEdition = query.get('edition') || (sourceAlphabet === 'eva' ? 'ZL3b' : undefined);
  const form = find('#conversion-form');
  const mode = find('#conversion-mode');
  const input = find('#conversion-input');
  const output = find('#conversion-output');
  const inputPreview = element('div', undefined, 'conversion-glyph-preview eva-pair eva-preview-block');
  const outputPreview = element('div', undefined, 'conversion-glyph-preview eva-pair eva-preview-block');
  input.after(inputPreview);
  output.after(outputPreview);
  const copyOutput = find('#conversion-copy');
  const reverse = find('#conversion-reverse');
  const conversionStatus = find('#conversion-status');
  const diagnostics = find('#conversion-diagnostics');
  const locus = find('#parallel-locus');
  const word = find('#parallel-word');
  const parallelStatus = find('#parallel-status');
  const wordStatus = find('#parallel-word-status');
  const readingResult = find('#parallel-result');
  const alphabet = find('#parallel-alphabet');
  const readings = find('#parallel-results');
  const wordHits = find('#parallel-word-hits');
  let conversionRevision = 0;
  let parallelRevision = 0;
  let wordRevision = 0;
  let parallel;

  function element(tag, text, className) {
    const result = document.createElement(tag);
    if (text) result.textContent = text;
    if (className) result.className = className;
    return result;
  }

  function status(target, text, failed = false) {
    target.textContent = text;
    target.classList.toggle('error', failed);
  }

  function preview(target, alphabet, text) {
    target.replaceChildren();
    target.hidden = !window.VoynichGlyphs?.append(target, text, { alphabet, unit: 'reading', partial: true });
  }

  function modePreview(target, system, text) {
    preview(target, systemAlphabet[system], text);
  }

  function glyphValue(text, alphabet, unit = 'reading') {
    const value = element('span', text);
    if (window.VoynichGlyphs?.append(value, text, { alphabet, unit, partial: true })) value.classList.add('eva-pair');
    return value;
  }

  function writeDiagnostics(target, items, render, separator, fallback) {
    target.replaceChildren();
    if (!items.length) target.textContent = fallback;
    else items.forEach((item, index) => {
      if (index) target.append(separator);
      target.append(...render(item));
    });
  }

  async function read(path, params) {
    const response = await fetch(route(path, params), { headers: { Accept: 'application/json' } });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'The local query failed.');
    return result;
  }

  function applyMode() {
    const [from, to, , hint] = settings[mode.value];
    find('#conversion-input-system').textContent = from;
    find('#conversion-output-system').textContent = to;
    find('#conversion-hint').textContent = hint;
    input.maxLength = mode.value === 'join' ? 10000 : 5000;
  }

  function clearOutput() {
    conversionRevision++;
    output.value = '';
    modePreview(inputPreview, settings[mode.value][0], input.value);
    preview(outputPreview, 'eva', '');
    copyOutput.disabled = true;
    reverse.hidden = true;
    diagnostics.hidden = true;
    status(conversionStatus, '');
  }

  async function convert() {
    const revision = ++conversionRevision;
    const [from, to] = settings[mode.value];
    status(conversionStatus, 'Converting…');
    try {
      const result = await read('/api/convert', { mode: mode.value, text: input.value });
      if (revision !== conversionRevision) return;
      output.value = result.output;
      modePreview(outputPreview, to, result.output);
      copyOutput.disabled = false;
      reverse.hidden = result.words === undefined;
      diagnostics.hidden = result.words !== undefined;
      if (result.words !== undefined) {
        status(conversionStatus, `${integer.format(result.words)} ${result.words === 1 ? 'word' : 'words'} · ${integer.format(result.glyphs)} glyph units · reversible`);
        return;
      }
      status(conversionStatus, `${result.rule_file} · forward conversion`);
      writeDiagnostics(find('#conversion-unmapped'), result.unmapped, (item) => [glyphValue(item.value, systemAlphabet[from], 'glyph'),
        ` × ${integer.format(item.count)}`], ', ', 'All input matched a rule.');
      writeDiagnostics(find('#conversion-mergers'), result.mergers, (item) => [
        ...item.inputs.flatMap((value, index) => (index ? [' / ', glyphValue(value, systemAlphabet[from])] : [glyphValue(value, systemAlphabet[from])])),
        ' → ', glyphValue(item.output, systemAlphabet[to]),
      ], ' · ', 'No directly shared output rule was used. Keep the original for exact recovery.');
    } catch (error) {
      if (revision === conversionRevision) status(conversionStatus, error.message, true);
    }
  }

  async function copy(value, messageTarget) {
    try {
      await navigator.clipboard.writeText(value);
      status(messageTarget, 'Copied to clipboard.');
    } catch {
      const field = element('textarea', undefined, 'sr-only');
      field.value = value;
      document.body.append(field);
      const focused = document.activeElement;
      field.select();
      let copied = false;
      try { copied = document.execCommand('copy'); } catch { /* browser clipboard restrictions */ }
      field.remove();
      focused.focus();
      status(messageTarget, copied ? 'Copied to clipboard.' : 'Clipboard is unavailable. The output text can be selected directly.', !copied);
    }
  }

  function button(text, handler) {
    const control = element('button', text, 'button secondary small');
    control.type = 'button';
    control.addEventListener('click', handler);
    return control;
  }

  function useAsInput(reading, system) {
    mode.value = readingModes[system];
    input.value = reading.text;
    clearOutput();
    applyMode();
    input.focus();
    convert();
  }

  function readingCard(reading, group) {
    const card = element('article', undefined, 'parallel-reading');
    if (group.alphabet === 'eva' && reading.edition === 'ZL3b') card.classList.add('is-reference');
    const title = element('div', undefined, 'parallel-reading-head');
    const titleGroup = element('div');
    titleGroup.append(element('p', group.label, 'parallel-system'), element('h3', reading.label));
    const identifier = element('code', reading.locus, 'parallel-locus-code');
    identifier.title = locusNotation(reading.locus);
    title.append(titleGroup, identifier);
    const actions = element('div', undefined, 'parallel-reading-actions');
    const feedback = element('span', undefined, 'parallel-copy-status');
    feedback.setAttribute('role', 'status');
    if (reading.text) actions.append(button('Copy text', () => copy(reading.text, feedback)));
    actions.append(button('Copy IVTFF', () => copy(`<${reading.locus}${reading.profile ? ';' + reading.profile : ''}> ${reading.raw}`, feedback)));
    if (reading.text && readingModes[group.alphabet]) actions.append(button('Use in converter', () => useAsInput(reading, group.alphabet)));
    const source = element('a', `Source · line ${integer.format(reading.source_line)} ↗`, 'text-link');
    source.href = reading.source_url;
    source.target = '_blank';
    source.rel = 'noopener';
    actions.append(source, feedback);
    const details = element('details', undefined, 'parallel-raw');
    details.append(element('summary', 'IVTFF notation'), element('code', reading.raw || 'Empty reading'));
    const text = element('div', reading.text || 'No word tokens in this reading.', 'parallel-text');
    if (reading.text) {
      const glyphs = element('div', undefined, 'parallel-glyph-preview eva-preview-block');
      preview(glyphs, group.alphabet, reading.text);
      if (!glyphs.hidden) {
        text.append(glyphs);
        details.append(glyphs.cloneNode(true));
      }
    }
    card.append(title, text, actions, details);
    return card;
  }

  function displayReadings() {
    if (!parallel) return;
    const selected = alphabet.value;
    const groups = selected.startsWith('@') ? parallel.groups : parallel.groups.filter((group) => group.alphabet === selected);
    const cards = groups.flatMap((group) => (selected === '@featured' ? group.readings.slice(0, 1) : group.readings).map((reading) => readingCard(reading, group)));
    readings.replaceChildren(...cards);
  }

  function shareLocation(fullLocus) {
    const next = new URL(location.href);
    next.searchParams.set('locus', fullLocus);
    history.replaceState(null, '', next);
  }

  async function findReadings() {
    const revision = ++parallelRevision;
    const search = locus.value.trim();
    readingResult.hidden = true;
    status(parallelStatus, 'Finding archived readings…');
    try {
      const result = await read('/api/parallel', { locus: search });
      if (revision !== parallelRevision) return;
      parallel = result;
      const options = [new Option('One reading per system', '@featured'), new Option(`Every reading (${result.count})`, '@all')];
      for (const group of result.groups) options.push(new Option(`${group.label} (${group.readings.length})`, group.alphabet));
      alphabet.replaceChildren(...options);
      displayReadings();
      const link = find('#parallel-facsimile');
      link.href = route('/facsimiles', { folio: result.folio, locus: result.locus });
      readingResult.hidden = false;
      status(parallelStatus, `${integer.format(result.count)} readings across ${result.groups.length} writing ${result.groups.length === 1 ? 'system' : 'systems'} · ${result.locus}`);
      shareLocation(result.locus);
    } catch (error) {
      if (revision === parallelRevision) status(parallelStatus, error.message, true);
    }
  }

  async function findWord() {
    const revision = ++wordRevision;
    wordHits.hidden = true;
    status(wordStatus, 'Finding archived occurrences…');
    try {
      const options = { word: word.value.trim(), alphabet: sourceAlphabet, limit: 40 };
      if (sourceEdition) options.edition = sourceEdition;
      const result = await read('/api/occurrences', options);
      if (revision !== wordRevision) return;
      const distinct = [...new Set(result.rows.map((row) => row.locus))].slice(0, 12);
      const choices = distinct.map((hit) => {
        const control = button(hit, () => { locus.value = hit; findReadings(); });
        if (window.VoynichGlyphs?.append(control, result.word, { alphabet: sourceAlphabet, unit: 'reading', partial: true })) control.classList.add('eva-pair');
        return control;
      });
      wordHits.replaceChildren(...choices);
      wordHits.hidden = !choices.length;
      status(wordStatus, result.total ? `${integer.format(result.total)} ${result.edition} occurrences. Select a location below.` : `No ${result.edition} occurrences for this word.`);
    } catch (error) {
      if (revision === wordRevision) status(wordStatus, error.message, true);
    }
  }

  form.addEventListener('submit', (event) => { event.preventDefault(); convert(); });
  mode.addEventListener('change', () => { clearOutput(); applyMode(); });
  input.addEventListener('input', clearOutput);
  find('#conversion-example').addEventListener('click', () => { input.value = settings[mode.value][2]; clearOutput(); convert(); });
  copyOutput.addEventListener('click', () => copy(output.value, conversionStatus));
  reverse.addEventListener('click', () => {
    mode.value = mode.value === 'segment' ? 'join' : 'segment';
    input.value = output.value;
    clearOutput();
    applyMode();
    convert();
  });
  alphabet.addEventListener('change', displayReadings);
  find('#parallel-form').addEventListener('submit', (event) => { event.preventDefault(); findReadings(); });
  find('#parallel-word-form').addEventListener('submit', (event) => { event.preventDefault(); findWord(); });
  locus.addEventListener('input', () => { parallelRevision++; readingResult.hidden = true; status(parallelStatus, ''); });
  word.addEventListener('input', () => { wordRevision++; wordHits.hidden = true; status(wordStatus, ''); });
  find('label[for="parallel-word"]').textContent = `Find a locus by ${sourceNames[sourceAlphabet]} word`;
  if (sourceAlphabet !== 'eva') word.placeholder = 'Exact word from this system';
  mode.value = readingModes[sourceAlphabet] || 'segment';
  applyMode();
  const selectedWord = readingModes[sourceAlphabet] && query.get('word');
  input.value = (query.get('text') || selectedWord || settings[mode.value][2]).slice(0, input.maxLength);
  modePreview(inputPreview, settings[mode.value][0], input.value);
  convert();
  if (query.has('word')) {
    word.value = query.get('word').slice(0, word.maxLength);
    if (!query.has('locus')) findWord();
  }
  if (query.has('locus') || !query.has('word')) {
    locus.value = (query.get('locus') || 'f1r.12').slice(0, locus.maxLength);
    findReadings();
  }
})();
