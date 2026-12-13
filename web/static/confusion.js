'use strict';

(() => {
  const form = document.querySelector('#confusion-form');
  if (workspaceRoute() !== '/confusion' || !form) return;
  const fields = form.elements;
  const status = $('#confusion-status');
  let report;
  let threshold;

  const known = (value) => typeof value === 'number';
  const signed = (text) => text.replace('-', '−');
  const decimal = (value, digits = 2) => (known(value) ? signed(value.toFixed(digits)) : '—');
  const percent = (value, digits = 1) => (known(value) ? (value * 100).toFixed(digits) + '%' : '—');
  const below = (value) => `κ < ${signed(String(value))}`;

  function glyph(code) {
    const info = report.glyphs[code] || {};
    const item = node('span', undefined, 'confusion-glyph');
    item.append(node('code', code));
    if (info.eva) item.append(node('small', info.eva));
    window.VoynichGlyphs?.append(item, code, { alphabet: 'sta', unit: 'glyph' });
    item.title = `${code}${info.eva ? ', EVA ' + info.eva : ''} · ${number.format(info.count || 0)} occurrences · used by ${info.writers || 0} of 7`;
    return item;
  }

  function cell(content, className) {
    const item = node('td', undefined, className);
    for (const part of [].concat(content)) {
      if (part === undefined || part === null) continue;
      item.append(part instanceof Node ? part : document.createTextNode(part));
    }
    return item;
  }

  function table(element, header, rows, numeric = []) {
    const head = node('thead');
    const line = node('tr');
    header.forEach((label, index) => {
      const item = node('th', label);
      item.scope = 'col';
      if (numeric.includes(index)) item.classList.add('confusion-number');
      line.append(item);
    });
    head.append(line);
    const body = node('tbody');
    for (const { cells, className } of rows) {
      const row = node('tr', undefined, className);
      cells.forEach((value, index) => {
        const item = value instanceof Node && value.matches('td') ? value : cell(value);
        if (numeric.includes(index)) item.classList.add('confusion-number');
        row.append(item);
      });
      body.append(row);
    }
    element.replaceChildren(head, body);
  }

  const alphabetAt = (value) => report.alphabets.find((item) => item.threshold === value);
  const merges = (alphabet) => alphabet.groups.flatMap(([lead, ...members]) => members.map((member) => [member, lead]));
  const leads = (alphabet) => Object.fromEntries(alphabet.groups.flatMap((group) => group.map((member) => [member, group[0]])));
  const together = (alphabet, [a, b]) => {
    const lead = leads(alphabet);
    return (lead[a] || a) === (lead[b] || b);
  };
  const named = ([a, b]) => [a, b].map((code) => report.glyphs[code]?.eva || code).join(' / ');

  function renderAlphabets() {
    const editions = report.method.editions;
    const base = { cells: ['No merging', '—', '—', number.format(Object.keys(report.glyphs).length),
      ...report.editions.map((item) => number.format(item.types)), percent(report.alphabets[0].words_before)] };
    const rows = [base, ...report.alphabets.map((item) => {
      const label = [below(item.threshold)];
      if (item.threshold === report.merged.threshold) label.push(node('small', 'Robustness checks'));
      return { className: item.threshold === threshold ? 'confusion-current' : '',
        cells: [cell(label), number.format(item.merged), number.format(item.apart.length), number.format(item.size),
          ...editions.map((edition) => number.format(item.types[edition])), percent(item.words_after)] };
    })];
    const header = ['Merge', 'Pairs merged', 'Kept apart', 'All glyphs', ...editions, 'Identical words'];
    table($('#confusion-alphabet-table'), header, rows, header.map((_, index) => index).slice(1));
  }

  function renderGroups() {
    const alphabet = alphabetAt(threshold);
    const rows = alphabet.groups.map(([lead, ...members]) => {
      const merged = cell(undefined, 'confusion-members');
      for (const member of members) {
        const item = glyph(member);
        if (report.glyphs[member]?.sta1r === lead) item.append(node('small', 'also STA1R'));
        merged.append(item);
      }
      const total = [lead, ...members].reduce((sum, code) => sum + (report.glyphs[code]?.count || 0), 0);
      return { cells: [cell(glyph(lead)), merged, number.format(total)] };
    });
    table($('#confusion-group-table'), ['Glyph', 'Merged into it', 'Occurrences'], rows, [2]);
    const pairs = merges(alphabet);
    const shared = pairs.filter(([member, lead]) => report.glyphs[member]?.sta1r === lead).length;
    const apart = alphabet.apart.length
      ? ` Kept apart because the group would hold a distinction at or above the threshold: ${alphabet.apart.map(named).join(', ')}`
      : '';
    $('#confusion-group-note').textContent = pairs.length
      ? `${pairs.length} glyphs merge into ${alphabet.groups.length} at ${below(threshold)}. STA1R makes ${shared} of the same merges.${apart}`
      : `No distinction is below ${below(threshold)}.`;
  }

  function wanted(entry) {
    const query = fields.glyph.value.trim();
    if (!query) return true;
    return entry.glyphs.some((code) => (/^[A-Z]/.test(query) ? code.startsWith(query) : report.glyphs[code]?.eva === query));
  }

  function renderDistinctions() {
    const show = fields.show.value;
    const minimum = report.method.min_count;
    const alphabet = alphabetAt(threshold);
    let entries = report.distinctions.filter((entry) => (show === 'rare' ? entry.rare : !entry.rare));
    if (show === 'merged') entries = entries.filter((entry) => entry.kappa < threshold);
    entries = entries.filter(wanted).sort(show === 'rare'
      ? (a, b) => b.swapped - a.swapped
      : (a, b) => a.kappa - b.kappa || b.swapped - a.swapped);
    const rows = entries.map((entry) => {
      const pair = cell([glyph(entry.glyphs[0]), node('span', '/', 'confusion-versus'), glyph(entry.glyphs[1])], 'confusion-pair');
      const low = !entry.rare && entry.kappa < threshold;
      const score = cell(entry.rare ? 'too rare' : decimal(entry.kappa, 3), low ? 'confusion-low' : (entry.rare ? 'muted' : ''));
      if (entry.rare) score.title = `κ ${decimal(entry.kappa, 3)} from ${number.format(entry.minority)} occurrences`;
      if (low) score.append(node('small', together(alphabet, entry.glyphs) ? 'merged' : 'kept apart'));
      const writers = cell(`${entry.writers.length} of 7`);
      if (entry.writers.length && entry.writers.length < 4) writers.append(node('small', entry.writers.join(', ')));
      writers.title = entry.writers.join(', ') || 'No transcription uses both glyphs';
      const split = entry.split;
      let both = '—';
      if (split.pairs && split.minority >= minimum) both = decimal(split.kappa, 3);
      else if (split.pairs) both = 'too rare';
      return { cells: [pair, score, number.format(entry.swapped), number.format(entry.minority), writers, both,
        percent(entry.lumped / entry.swapped, 0)] };
    });
    table($('#confusion-distinction-table'), ['Glyphs', 'κ', 'Swaps', 'Rarer glyph', 'Used by', 'Both written', 'Lumping'],
      rows, [1, 2, 3, 5, 6]);
    $('#confusion-distinction-table').setAttribute('aria-label', fields.show.selectedOptions[0].textContent);
    const measured = report.distinctions.filter((entry) => !entry.rare);
    $('#confusion-distinction-note').textContent = `${number.format(measured.length)} glyph pairs with enough evidence, `
      + `${alphabet.weak} of them below ${below(threshold)}, ${alphabet.apart.length} of those kept apart. `
      + `${number.format(report.distinctions.length - measured.length)} too rare to tell.` + (rows.length ? '' : ' None match.');
  }

  function renderPairs() {
    const alphabet = alphabetAt(threshold);
    const rows = report.pairs.map((pair, index) => {
      const words = cell(percent(pair.words.share));
      words.append(node('small', `${percent(alphabet.pairs[index])} merged`));
      const glyphs = cell(percent(pair.glyph_agreement));
      glyphs.append(node('small', number.format(pair.glyph_columns)));
      const variants = cell(percent(pair.variant_agreement));
      variants.append(node('small', number.format(pair.variant_columns)));
      const { same_family: same, other_family: other } = pair.substitutions;
      const [first, second] = pair.editions;
      const names = cell([node('span', first + ' ·', 'confusion-edition'), ' ', node('span', second, 'confusion-edition')]);
      return { className: pair.dependent ? 'confusion-dependent' : '',
        cells: [names, glyphs, variants, percent(same + other ? same / (same + other) : null, 0),
          number.format(pair.spaces.against_gap), words,
          cell(pair.dependent ? `Held out of pooled counts. ${pair.dependent}.` : '', 'confusion-note')] };
    });
    table($('#confusion-pair-table'), ['Pair', 'Glyphs', 'Variants', 'Same family', 'Spaces against none', 'Identical words', 'Note'],
      rows, [1, 2, 3, 4, 5]);
    const spaces = report.spaces;
    const unpaired = Object.entries(report.unpaired).filter(([code]) => report.glyphs[code])
      .sort((a, b) => b[1] - a[1]).slice(0, 5)
      .map(([code, count]) => `${report.glyphs[code].eva || code} ${number.format(count)}`);
    $('#confusion-space-note').textContent = `Pooled word spaces: ${number.format(spaces.same_certain + spaces.same_uncertain)} agree, `
      + `${number.format(spaces.against_gap)} face no space, ${number.format(spaces.certain_uncertain)} are certain against uncertain `
      + `(κ ${decimal(spaces.kappa)}). Glyphs most often aligned against nothing, in EVA: ${unpaired.join(', ')}.`;
  }

  function renderMethod() {
    const method = report.method;
    const pooled = report.pairs.filter((pair) => !pair.dependent);
    const reach = Math.max(...method.independent.map((edition) => pooled.filter((pair) => pair.editions.includes(edition)).length));
    $('#confusion-minimum').textContent = `A distinction needs at least ${method.min_count} aligned occurrences of its rarer glyph. `
      + `The pooled counts repeat a position once per transcriber pair, so for a glyph one transcriber uses that is about `
      + `${Math.ceil(method.min_count / reach)} places in the text. Rarer distinctions are listed but never merged.`;
    $('#confusion-dependent').textContent = 'Held out of the pooled counts: ' + method.dependent.map(({ editions, reason }) =>
      (editions.length === 1 ? `every ${editions[0]} pair` : editions.join('–')) + `, because ${reason}`)
      .join('; ') + '.';
    const { same_family: same, other_family: other } = report.substitutions;
    $('#confusion-family').textContent = `Over the pooled pairs here, ${percent(same / (same + other), 0)} of glyph disagreements keep the family letter.`;
    const merged = Object.entries(report.merged.map);
    const shared = merged.filter(([member, lead]) => report.glyphs[member]?.sta1r === lead).length;
    $('#confusion-sta1r').textContent = `${shared} of the ${merged.length} merges at ${below(report.merged.threshold)} are also STA1R merges.`;
    $('#confusion-coverage').textContent = `${number.format(method.lines)} lines read by all seven transcriptions · `
      + `${pooled.length} independent transcriber pairs pooled · ${Object.keys(report.glyphs).length} glyph types`;
  }

  function choose(value) {
    threshold = value;
    for (const button of $('#confusion-threshold').children) button.setAttribute('aria-pressed', String(Number(button.value) === value));
    render();
  }

  function render() {
    renderAlphabets();
    renderGroups();
    renderDistinctions();
    renderPairs();
    const query = new URLSearchParams({ threshold: String(threshold), show: fields.show.value });
    if (fields.glyph.value.trim()) query.set('glyph', fields.glyph.value.trim());
    history.replaceState(null, '', window.location.pathname + '?' + query);
  }

  async function start() {
    message(status, 'Loading the report…');
    try {
      report = await read('/api/confusion');
    } catch (error) {
      message(status, error.message, true);
      return;
    }
    const thresholds = report.method.thresholds;
    $('#confusion-threshold').replaceChildren(...thresholds.map((value) => {
      const button = node('button', below(value));
      button.type = 'button';
      button.value = String(value);
      button.addEventListener('click', () => choose(value));
      return button;
    }));
    const asked = Number(params.get('threshold'));
    const show = params.get('show');
    if ([...fields.show.options].some((option) => option.value === show)) fields.show.value = show;
    fields.glyph.value = params.get('glyph') || '';
    renderMethod();
    choose(params.has('threshold') && thresholds.includes(asked) ? asked : report.merged.threshold);
    message(status, '');
    for (const id of ['#confusion-alphabets', '#confusion-distinctions', '#confusion-pairs']) $(id).hidden = false;
  }

  form.addEventListener('input', render);
  form.addEventListener('submit', (event) => event.preventDefault());
  start();
})();
