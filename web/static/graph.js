'use strict';

(() => {
  const form = document.querySelector('#graph-form');
  if (workspaceRoute() !== '/graph' || !form) return;
  const fields = form.elements;
  const visual = $('#graph-visual');
  const evidence = $('#graph-evidence-rows');
  const selection = $('#graph-selection');
  const status = $('#graph-status');
  const mode = fields.mode;
  const units = $('#graph-units');
  const corpusPane = $('#corpus-graph-results');
  const graphPane = $('#graph-results');
  const spatialPane = $('#graph-spatial-view');
  const corpusSpatialHost = $('#corpus-spatial-host');
  const wordSpatialHost = $('#word-spatial-host');
  const displaySwitch = $('#word-graph-display');
  const wordSpatialButton = $('#word-graph-spatial');
  const wordOrderedButton = $('#word-graph-ordered');
  const windowSize = $('#graph-window');
  const queryGlyphs = [fields.word, fields.compare].map(input => {
    const preview = node('span', undefined, 'graph-field-preview eva-preview-block');
    input.labels[0].append(preview);
    input.addEventListener('input', renderQueryGlyphs);
    return { input, preview };
  });
  let catalog;
  let result;
  let pending;
  let corpus;
  let wordGraph;
  let preferWordSpatial = true;

  function showWordDisplay(spatial) {
    preferWordSpatial = spatial;
    if (!wordGraph) return;
    wordSpatialButton.setAttribute('aria-pressed', String(spatial));
    wordOrderedButton.setAttribute('aria-pressed', String(!spatial));
    wordSpatialHost.hidden = !spatial;
    visual.hidden = spatial;
    if (spatial) wordGraph.reveal();
  }

  function disposeWordGraph() {
    wordGraph?.dispose();
    wordGraph = undefined;
    displaySwitch.hidden = true;
    wordSpatialHost.hidden = true;
    visual.hidden = false;
  }

  function options(select, entries, value) {
    select.replaceChildren(...entries.map(({ id, label }) => {
      const code = select === fields.alphabet ? id.toUpperCase() : id;
      return new Option(label.toUpperCase().startsWith(code) ? label : code + ' · ' + label, id);
    }));
    if (entries.some((entry) => entry.id === value)) select.value = value;
  }

  function editionOptions(value) {
    const alphabet = catalog.alphabets.find((entry) => entry.id === fields.alphabet.value);
    options(fields.edition, alphabet.editions, value);
  }

  function showFilters() {
    const folios = mode.value === 'folios';
    $('#graph-comparison').hidden = !folios;
    $('#graph-folio-filter').hidden = folios;
    fields.compare.disabled = !folios;
    fields.folio.disabled = folios;
    const full = mode.value === 'corpus';
    $('#graph-word-label').firstChild.nodeValue = full ? 'Find word' : 'Word';
    fields.word.required = !full;
    fields.word.placeholder = full ? 'Optional' : '';
    const context = full || mode.value === 'hypergraph';
    $('#graph-window-control').hidden = !context;
    windowSize.disabled = !context;
    for (const option of windowSize.options) {
      if (['0', '2'].includes(option.value)) {
        option.hidden = !full;
        option.disabled = !full;
      }
    }
    if (!full && ['0', '2'].includes(windowSize.value)) windowSize.value = '3';
  }

  function svg(tag, attributes = {}, text) {
    const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [attribute, value] of Object.entries(attributes)) element.setAttribute(attribute, value);
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function shortWord(word, limit = 12) {
    const characters = [...word];
    return characters.length > limit ? characters.slice(0, limit - 1).join('') + '…' : word;
  }

  function withGlyphs(label, reading, alphabet) {
    if (window.VoynichGlyphs?.append(label, reading, { alphabet, partial: true })) label.classList.add('eva-pair');
    return label;
  }

  function renderQueryGlyphs() {
    for (const { input, preview } of queryGlyphs) {
      preview.replaceChildren();
      window.VoynichGlyphs?.append(preview, input.value, { alphabet: fields.alphabet.value, partial: true });
    }
  }

  const wordBoxHeight = 52;
  const wordRowPitch = 60;

  function svgWord(word, alphabet, x, y, anchor = 'start') {
    const attributes = { x, y, 'text-anchor': anchor };
    const roman = svg('text', { ...attributes, class: 'graph-word-svg' }, shortWord(word));
    const handwriting = window.VoynichGlyphs?.text(word, { alphabet, partial: true });
    if (!handwriting) return [roman];
    roman.classList.add('graph-paired-roman');
    const { group, width } = window.VoynichGlyphs.group(handwriting);
    const scale = 19 / window.VoynichOutlines.units;
    const horizontal = Math.min(scale, (anchor === 'middle' ? 140 : 120) / width);
    const start = anchor === 'middle' ? x - width * horizontal / 2 : x;
    group.setAttribute('class', 'graph-word-svg graph-word-hand eva-companion');
    group.setAttribute('aria-hidden', 'true');
    group.setAttribute('transform', `translate(${start} ${y + 12}) scale(${horizontal} ${-scale})`);
    return [roman, group];
  }

  function resetWord(word) {
    fields.word.value = word;
    form.requestSubmit();
  }

  function drawConnections(data) {
    const width = 720;
    const height = Math.max(250, Math.max(data.before.length, data.after.length) * wordRowPitch + 64);
    const diagram = svg('svg', { viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': 'Immediate words before and after ' + data.word });
    const root = { x: 271, y: height / 2, width: 178 };
    const max = Math.max(1, ...data.before.map((row) => row.count), ...data.after.map((row) => row.count));
    const headings = svg('g', { 'aria-hidden': 'true' });
    headings.append(svg('text', { x: 31, y: 25, class: 'graph-small-svg' }, 'BEFORE'),
      svg('text', { x: 534, y: 25, class: 'graph-small-svg' }, 'AFTER'));
    diagram.append(headings);
    const nodes = [];
    for (const [name, x] of [['before', 22], ['after', 523]]) {
      data[name].forEach((row, index) => {
        const y = 44 + (height - 64) * (index + .5) / data[name].length;
        const from = name === 'before' ? x + 175 : root.x + root.width;
        const to = name === 'before' ? root.x : x;
        const startY = name === 'before' ? y : root.y;
        const endY = name === 'before' ? root.y : y;
        const middle = (from + to) / 2;
        diagram.append(svg('path', { class: 'graph-connector', 'aria-hidden': 'true', d: `M${from},${startY} C${middle},${startY} ${middle},${endY} ${to},${endY}`, 'stroke-width': 1 + 5 * Math.sqrt(row.count / max) }));
        const item = svg('a', { class: 'graph-node', href: route('/graph', { ...query(), word: row.word }), 'aria-label': `${row.word}, ${row.count} occurrences ${name}. Graph this word.` });
        item.append(svg('rect', { x, y: y - wordBoxHeight / 2, width: 175, height: wordBoxHeight, rx: 7 }),
          ...svgWord(row.word, data.alphabet, x + 11, y + 4),
          svg('text', { x: x + 163, y: y + 4, 'text-anchor': 'end', class: 'graph-small-svg' }, number.format(row.count)),
          svg('title', {}, `${row.word} · ${number.format(row.folios)} folios`));
        item.addEventListener('click', (event) => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          resetWord(row.word);
          fields.word.focus();
        });
        nodes.push(item);
      });
    }
    diagram.append(...nodes);
    const center = svg('g', { class: 'graph-root' });
    center.append(svg('rect', { x: root.x, y: root.y - 37, width: root.width, height: 74, rx: 9 }),
      ...svgWord(data.word, data.alphabet, width / 2, root.y - 2, 'middle'),
      svg('text', { x: width / 2, y: root.y + 29, 'text-anchor': 'middle', class: 'graph-small-svg graph-root-count' }, `${number.format(data.occurrences)} attested`));
    diagram.append(center);
    visual.replaceChildren(diagram);
    selection.replaceChildren(withGlyphs(node('code', data.word), data.word, data.alphabet), ' · Select a word to recenter.');
  }

  function drawHypergraph(data) {
    const groups = data.hyperedges;
    if (!groups.length) {
      visual.replaceChildren(node('p', 'No word groups match.', 'graph-empty'));
      evidence.replaceChildren();
      message(selection, '');
      return;
    }
    const related = [...new Set(groups.flatMap(group => group.members.filter(word => word !== data.word)))];
    const width = 720;
    const height = Math.max(244, 72 + Math.max(related.length * wordRowPitch, groups.length * 46));
    const diagonal = (x1, y1, x2, y2) => `M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`;
    const pitch = (index, size) => 52 + (height - 72) * (index + .5) / size;
    const graph = svg('svg', { viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': 'Hypergraph of word groups around ' + data.word });
    const layers = [svg('g'), svg('g'), svg('g'), svg('g')];
    const [labels, lines, diamonds, vertices] = layers;
    graph.append(...layers);
    for (const [x, text] of [[24, 'ANCHOR'], [306, 'GROUPS'], [535, 'WORDS']]) labels.append(svg('text', { x, y: 25, class: 'graph-small-svg' }, text));
    const anchorY = height / 2;
    const anchor = svg('g', { class: 'graph-root' });
    anchor.append(svg('rect', { x: 21, y: anchorY - wordBoxHeight / 2, width: 159, height: wordBoxHeight, rx: 8 }),
      ...svgWord(data.word, data.alphabet, 100, anchorY + 4, 'middle'));
    vertices.append(anchor);
    const wordRows = new Map(related.map((word, index) => [word, pitch(index, related.length)]));
    const groupList = node('ol', undefined, 'hypergraph-list');
    const examples = node('div', undefined, 'hypergraph-examples');

    function select(index, showEvidence = false, fromSpatial = false, manual = false) {
      const group = groups[index];
      for (const entry of graph.querySelectorAll('[data-hyper-group]')) entry.classList.toggle('is-active', Number(entry.dataset.hyperGroup) === index);
      for (const entry of diamonds.children) entry.setAttribute('aria-current', String(Number(entry.dataset.hyperGroup) === index));
      for (const entry of groupList.querySelectorAll('button')) entry.setAttribute('aria-pressed', String(Number(entry.dataset.hyperGroup) === index));
      if (!fromSpatial) wordGraph?.selectGroup(index, manual);
      if (!group) {
        examples.replaceChildren();
        selection.replaceChildren(withGlyphs(node('code', data.word), data.word, data.alphabet), ' · Select a group for evidence.');
        return;
      }
      const list = node('ul');
      const precise = data.alphabet === 'eva' && data.edition === 'ZL3b';
      for (const example of group.examples) {
        const item = node('li');
        const sequence = example.sequence.join(' ');
        item.append(withGlyphs(node('code', sequence), sequence, data.alphabet),
          folioLink(example.folio, example.locus, example.locus, precise ? example.anchor_position : null));
        list.append(item);
      }
      examples.replaceChildren(node('h3', `Group ${index + 1} · ${number.format(group.count)} matches`), list);
      selection.replaceChildren(withGlyphs(node('code', group.members.join(' · ')), group.members.join(' '), data.alphabet));
      if (showEvidence && matchMedia('(max-width: 800px)').matches) examples.scrollIntoView({ block: 'nearest' });
    }

    groups.forEach((group, index) => {
      const y = pitch(index, groups.length);
      const attrs = { class: 'hypergraph-line', 'data-hyper-group': index, 'aria-hidden': 'true' };
      lines.append(svg('path', { ...attrs, d: diagonal(180, anchorY, 310, y) }));
      for (const word of group.members) if (word !== data.word) {
        lines.append(svg('path', { ...attrs, d: diagonal(350, y, 525, wordRows.get(word)) }));
      }
      const entry = svg('a', { class: 'hypergraph-diamond', href: `#hypergraph-group-${index + 1}`, 'data-hyper-group': index,
        'aria-label': `Group ${index + 1}: ${group.members.join(', ')}. ${group.count} matches.` });
      entry.append(svg('path', { d: `M330,${y - 19} L350,${y} L330,${y + 19} L310,${y} Z` }),
        svg('text', { x: 330, y: y + 4, 'text-anchor': 'middle' }, index + 1),
        svg('title', {}, `${group.count} matches on ${group.folios} ${group.folios === 1 ? 'folio' : 'folios'}`));
      entry.addEventListener('click', event => { event.preventDefault(); select(index, true, false, true); });
      diamonds.append(entry);
      const button = node('button', undefined, 'hypergraph-choice');
      button.id = `hypergraph-group-${index + 1}`;
      button.type = 'button';
      button.dataset.hyperGroup = index;
      button.addEventListener('click', () => select(index, false, false, true));
      const members = withGlyphs(node('code', group.members.join(' · ')), group.members.join(' '), data.alphabet);
      button.append(node('span', `Group ${index + 1}`), members, node('span', `${number.format(group.count)} matches · ${number.format(group.folios)} ${group.folios === 1 ? 'folio' : 'folios'}`));
      const item = node('li');
      item.append(button);
      groupList.append(item);
    });
    for (const [word, y] of wordRows) {
      const target = svg('a', { class: 'graph-node', href: route('/graph', { ...query(), word }), 'aria-label': `Graph ${word}` });
      target.append(svg('rect', { x: 525, y: y - wordBoxHeight / 2, width: 174, height: wordBoxHeight, rx: 6 }),
        ...svgWord(word, data.alphabet, 536, y + 4));
      target.addEventListener('click', event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        resetWord(word);
        fields.word.focus();
      });
      vertices.append(target);
    }
    visual.replaceChildren(graph);
    evidence.replaceChildren(examples, groupList);
    const counts = new Map([[data.word, 0], ...related.map(word => [word, 0])]);
    const countBasis = data.word_counts ? 'occurrences' : 'matching windows';
    if (data.word_counts) {
      for (const [word, count] of data.word_counts) counts.set(word, count);
    } else {
      for (const group of groups) for (const member of new Set(group.members)) counts.set(member, counts.get(member) + group.count);
    }
    const words = [...counts];
    const indices = new Map(words.map(([word], index) => [word, index]));
    const edges = groups.map(group => [group.members.map(word => indices.get(word)), group.count, group.folios]);
    displaySwitch.hidden = false;
    wordSpatialHost.append(spatialPane);
    wordSpatialHost.hidden = !preferWordSpatial;
    wordGraph = corpusHypergraph({ words, edges, alphabet: data.alphabet, anchor: data.word, countBasis }, {},
      word => { if (word !== data.word) resetWord(word); }, index => select(index, false, true));
    showWordDisplay(preferWordSpatial);
    select(-1);
  }

  function drawFolios(data) {
    const width = 760;
    const height = 276;
    const bounds = { left: 54, top: 23, right: 738, bottom: 232 };
    const measure = units.value;
    const values = [row => row[measure]];
    if (data.compare) values.push(row => row['comparison_' + measure]);
    const exact = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
    const maximum = Math.max(1, ...values.flatMap((value) => data.folios.map(value)));
    const x = (index) => bounds.left + index / Math.max(1, data.folios.length - 1) * (bounds.right - bounds.left);
    const y = (value) => bounds.bottom - value / maximum * (bounds.bottom - bounds.top);
    const diagram = svg('svg', { viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': 'Occurrence rates in the source folio sequence. Use arrow keys to inspect folios.' });
    for (let step = 0; step <= 4; step++) {
      const value = maximum * step / 4;
      diagram.append(svg('line', { class: 'graph-grid-line', x1: bounds.left, x2: bounds.right, y1: y(value), y2: y(value) }),
        svg('text', { class: 'graph-small-svg', x: bounds.left - 8, y: y(value) + 4, 'text-anchor': 'end' }, exact.format(value)));
    }
    const labels = new Set([0, Math.floor((data.folios.length - 1) / 2), data.folios.length - 1]);
    for (const index of labels) if (data.folios[index]) {
      diagram.append(svg('text', { class: 'graph-small-svg', x: x(index), y: height - 21,
        'text-anchor': index === 0 ? 'start' : index === data.folios.length - 1 ? 'end' : 'middle' }, data.folios[index].folio));
    }
    values.forEach((value, series) => {
      diagram.append(svg('polyline', { class: 'graph-series' + (series ? ' graph-series-comparison' : ''),
        points: data.folios.map((page, index) => `${x(index)},${y(value(page))}`).join(' ') }));
    });
    const cursor = svg('line', { class: 'graph-cursor', y1: bounds.top, y2: bounds.bottom, visibility: 'hidden' });
    diagram.append(cursor);
    const hit = svg('rect', { class: 'graph-hit', x: bounds.left, y: bounds.top, width: bounds.right - bounds.left, height: bounds.bottom - bounds.top });
    diagram.append(hit);
    let index = 0;
    const details = node('span');
    const imageLink = folioLink(data.folios[0]?.folio || '', 'Open scan');
    const select = (i) => {
      if (!data.folios[i]) return;
      index = i;
      const page = data.folios[index];
      cursor.setAttribute('x1', x(index));
      cursor.setAttribute('x2', x(index));
      cursor.setAttribute('visibility', 'visible');
      const current = withGlyphs(node('code', data.word), data.word, data.alphabet);
      details.replaceChildren(`${page.folio} · `, current, ` ${exact.format(values[0](page))}`);
      if (data.compare) {
        const comparison = withGlyphs(node('code', data.compare), data.compare, data.alphabet);
        details.append(' · ', comparison, ` ${exact.format(values[1](page))}`);
      }
      details.append(' · ');
      imageLink.href = route('/facsimiles', { folio: page.folio });
      if (!selection.contains(details)) selection.replaceChildren(details, imageLink);
    };
    hit.addEventListener('click', (event) => {
      const box = hit.getBoundingClientRect();
      select(Math.round((event.clientX - box.left) / box.width * (data.folios.length - 1)));
    });
    visual.onkeydown = (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      if (event.key === 'Home') select(0);
      else if (event.key === 'End') select(data.folios.length - 1);
      else select(Math.min(data.folios.length - 1, Math.max(0, index + (event.key === 'ArrowLeft' ? -1 : 1))));
    };
    visual.replaceChildren(diagram);
    message(selection, data.folios.length ? 'Click or use arrow keys to inspect folios.' : 'No matching folios.');
  }

  function renderEvidence(data) {
    const lists = [];
    const neighbors = data.mode === 'neighbors';
    const groups = neighbors ? [['Before', data.before], ['After', data.after]]
      : [['Folios with matches', data.folios.filter((row) => row.count || row.comparison_count)]];
    for (const [label, rows] of groups) {
      const group = node('section');
      const list = node('ol', undefined, 'graph-evidence-list');
      group.append(node('h3', label), list);
      for (const row of rows) {
        const item = node('li');
        const count = data.compare && !neighbors ? `${number.format(row.count)} / ${number.format(row.comparison_count)}` : number.format(row.count);
        if (neighbors) {
          const use = node('button', undefined, 'transliterated');
          use.append(withGlyphs(node('span', row.word), row.word, data.alphabet));
          use.type = 'button';
          use.addEventListener('click', () => resetWord(row.word));
          const source = folioLink(row.locus.split('.')[0], `${number.format(row.folios)} ${row.folios === 1 ? 'folio' : 'folios'} · ${row.locus}`, row.locus);
          source.classList.add('graph-locus');
          item.append(use, node('span', count), source);
        } else item.append(folioLink(row.folio), node('span', count));
        list.append(item);
      }
      if (!rows.length) group.append(node('p', 'No matching evidence.', 'muted'));
      lists.push(group);
    }
    evidence.replaceChildren(...lists);
  }

  function render(data) {
    const folios = data.mode === 'folios';
    const hypergraph = data.mode === 'hypergraph';
    graphPane.hidden = false;
    $('#graph-scale').hidden = !folios;
    const legend = $('#graph-legend');
    legend.hidden = !folios;
    legend.replaceChildren(...[data.word, data.compare].filter(Boolean).map(word => {
      const entry = node('span');
      entry.append(withGlyphs(node('code', word), word, data.alphabet));
      return entry;
    }));
    $('#graph-title').textContent = { folios: 'Frequency by folio', neighbors: 'Word connections', hypergraph: 'Word hypergraph' }[data.mode];
    $('#graph-description').textContent = { folios: 'Folios follow edition order.', neighbors: 'Links count adjacent words in one locus.',
      hypergraph: 'Diamonds link groups of consecutive words.' }[data.mode];
    const caseQuery = { word: data.word, alphabet: data.alphabet, edition: data.edition };
    $('#graph-concordance').href = route('/', caseQuery) + '#rankings';
    $('#graph-convert').href = route('/convert', caseQuery);
    if (hypergraph) drawHypergraph(data);
    else {
      if (folios) drawFolios(data);
      else drawConnections(data);
      renderEvidence(data);
    }
  }

  function query() {
    const values = Object.fromEntries(new FormData(form));
    if (!fields.uncertain.checked) values.uncertain = '0';
    return Object.fromEntries(Object.entries(values).map(([name, value]) => [name, value.trim()]).filter(([, value]) => value));
  }

  async function update() {
    renderQueryGlyphs();
    const options = query();
    pending = options;
    message(status, 'Loading graph…');
    try {
      if (options.mode === 'corpus') {
        const scope = { ...options };
        delete scope.mode;
        delete scope.word;
        scope.ordered = '1';
        const key = new URLSearchParams(scope).toString();
        if (corpus?.key !== key) {
          const data = await read('/api/corpus-hypergraph', scope);
          if (pending !== options) return;
          corpus?.view.dispose();
          disposeWordGraph();
          graphPane.hidden = true;
          corpusPane.hidden = false;
          corpusSpatialHost.append(spatialPane);
          const view = corpusHypergraph(data, scope, focusedWord => {
            if (mode.value !== 'corpus') return;
            fields.word.value = focusedWord;
            if (pending?.mode === 'corpus') {
              if (focusedWord) pending.word = focusedWord;
              else delete pending.word;
            }
            renderQueryGlyphs();
            history.replaceState(null, '', route('/graph', query()));
          });
          corpus = { key, data, view };
        }
        const { data, view } = corpus;
        corpusPane.hidden = false;
        view.focusWord(options.word || '');
        $('#corpus-graph-totals').textContent = `${number.format(data.words.length)} words · ${number.format(data.edges.length)} ordered relations · ${number.format(data.windows)} windows`;
        message(status, '');
      } else {
        const data = await read('/api/graph', options);
        if (pending !== options) return;
        corpus?.view.dispose();
        corpus = undefined;
        corpusPane.hidden = true;
        disposeWordGraph();
        result = data;
        render(result);
        message(status, result.mode === 'hypergraph'
          ? `${number.format(result.hyperedges.length)} of ${number.format(result.group_total)} word ${result.group_total === 1 ? 'group' : 'groups'}`
          : `${number.format(result.occurrences)} occurrences on ${number.format(result.surfaces)} folios`);
      }
      history.replaceState(null, '', route('/graph', options));
    } catch (error) {
      if (pending !== options) return;
      graphPane.hidden = true;
      corpusPane.hidden = true;
      corpus?.view.dispose();
      corpus = undefined;
      disposeWordGraph();
      message(status, error.message, true);
    } finally {
      if (pending === options) pending = undefined;
    }
  }

  function cell(value) {
    let string = String(value);
    if (typeof value === 'string' && /^\s*[=+\-@\t\r]/.test(string)) string = "'" + string;
    return `"${string.replaceAll('"', '""')}"`;
  }

  function exportCSV() {
    if (!result) return;
    const header = ['edition', 'anchor'];
    const rows = result.mode === 'hypergraph'
      ? [[...header, 'window_size', 'group', 'windows', 'folios', 'example_locus', 'window_position', 'anchor_position', 'example_order'],
        ...result.hyperedges.flatMap(group => group.examples.map(example => [result.edition, result.word, result.window,
          group.members.join(' '), group.count, group.folios, example.locus, example.position, example.anchor_position, example.sequence.join(' ')]))]
      : result.mode === 'neighbors'
      ? [[...header, 'direction', 'word', 'occurrences', 'folios', 'example_locus'], ...[...result.before, ...result.after].map(row => [result.edition, result.word, row.direction, row.word, row.count, row.folios, row.locus])]
      : [[...header, 'comparison', 'folio', 'words', 'occurrences', 'comparison_occurrences', 'rate_per_1000', 'comparison_rate_per_1000'],
        ...result.folios.map(row => [result.edition, result.word, result.compare, row.folio, row.tokens, row.count, row.comparison_count, row.rate, row.comparison_rate])];
    saveCSV(rows, 'voynich-graph.csv');
  }

  function saveCSV(rows, filename) {
    save(rows.map(row => row.map(cell).join(',')).join('\r\n') + '\r\n', 'text/csv;charset=utf-8', filename);
  }

  function save(content, type, filename) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const download = link('Download graph', url);
    download.download = filename;
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportCorpus(format) {
    if (!corpus) return;
    const { data } = corpus;
    const filename = 'voynich-hypergraph-' + data.edition;
    if (format === 'json') {
      save(JSON.stringify({ ...data, positions: corpus.view.coordinates(), spatial_positions: corpus.view.spatialCoordinates() }),
        'application/json;charset=utf-8', filename + '.json');
      return;
    }
    const rows = [['alphabet', 'edition', 'window', 'word_sequence', 'windows', 'folios']];
    for (const [members, count, folios] of data.edges) {
      rows.push([data.alphabet, data.edition, data.window || '2–5', members.map(index => data.words[index][0]).join(' '), count, folios]);
    }
    saveCSV(rows, filename + '.csv');
  }

  form.addEventListener('submit', (event) => { event.preventDefault(); update(); });
  fields.alphabet.addEventListener('change', () => { editionOptions(); renderQueryGlyphs(); });
  $('#graph-mode').addEventListener('change', () => {
    if (mode.value === 'corpus') {
      windowSize.value = '0';
      fields.word.value = '';
    } else if (!fields.word.value.trim()) fields.word.value = result?.word || 'daiin';
    showFilters();
    if (form.checkValidity()) update();
  });
  windowSize.addEventListener('change', () => { if (form.checkValidity()) update(); });
  wordSpatialButton.addEventListener('click', () => showWordDisplay(true));
  wordOrderedButton.addEventListener('click', () => showWordDisplay(false));
  units.addEventListener('change', () => { if (result?.mode === 'folios') drawFolios(result); });
  $('#graph-export').addEventListener('click', exportCSV);
  $('#corpus-graph-csv').addEventListener('click', () => exportCorpus('csv'));
  $('#corpus-graph-json').addEventListener('click', () => exportCorpus('json'));
  read('/api/catalog').then((data) => {
    catalog = data;
    options(fields.alphabet, catalog.alphabets, params.get('alphabet') || catalog.default_alphabet);
    editionOptions(params.get('edition'));
    for (const name of ['word', 'mode', 'compare', 'folio', 'language']) if (params.has(name)) fields[name].value = params.get(name);
    if (!mode.value) mode.value = 'neighbors';
    const width = params.get('window');
    if (['0', '2', '3', '4', '5'].includes(width)) windowSize.value = width;
    else if (mode.value === 'corpus') windowSize.value = '0';
    if (mode.value === 'corpus' && !params.has('word')) fields.word.value = '';
    fields.uncertain.checked = params.get('uncertain') !== '0';
    $('#graph-filters').open = ['compare', 'folio', 'language'].some(name => params.has(name)) || !fields.uncertain.checked;
    showFilters();
    update();
  }).catch((error) => message(status, error.message, true));
})();
