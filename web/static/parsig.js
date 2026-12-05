'use strict';

async function buildParsigComparison(page) {
  const find = (selector) => page.querySelector(selector);
  const script = find('#parsig-script');
  const transform = find('#parsig-transform');
  const profile = find('#parsig-profile');
  const measured = find('#parsig-glyph-metric');
  const pahlaviGrid = find('#parsig-signs');
  const evaGrid = find('#eva-comparison-signs');
  const positionRows = find('#parsig-position-chart').children;
  const number = new Intl.NumberFormat('en-US');
  const share = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 });
  const credits = {
    book: 'Farsi et al., 2025, fig. 3 · CC BY 4.0',
    inscriptional: 'Unicode 17 · Noto Sans',
    psalter: 'Unicode 17 · Noto Sans'
  };
  const response = await fetch(workspacePath('/assets/parsig-data.json'));
  if (!response.ok) throw new Error('Could not load comparison data');
  const data = await response.json();
  let pahlaviIndex = 3;
  let evaIndex = data.inventory.eva.findIndex((entry) => entry.label === 'o');

  function renderFace(entry, encoding) {
    const shape = document.createElement('span');
    shape.className = 'sign-face ' + (encoding === 'eva' ? 'sign-face-eva' : 'parsig-face-' + encoding);
    shape.setAttribute('aria-hidden', 'true');
    if (encoding === 'book') {
      shape.style.setProperty('--parsig-sprite-position', `${entry.index * 100 / (data.inventory.book.length - 1)}%`);
    } else if (encoding === 'eva') {
      window.VoynichGlyphs?.set(shape, entry.glyph);
    } else {
      shape.textContent = entry.glyph;
      shape.dir = 'rtl';
    }
    return shape;
  }

  function fillGrid(grid, encoding, selection) {
    const buttons = data.inventory[encoding].map((entry, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'sign';
      button.dataset.index = index;
      button.setAttribute('aria-pressed', String(index === selection));
      const name = document.createElement('span');
      name.className = 'sign-name';
      name.textContent = entry.label;
      button.append(renderFace(entry, encoding), name);
      return button;
    });
    grid.replaceChildren(...buttons);
  }

  function markPressed(grid, index) {
    for (const button of grid.children) {
      button.setAttribute('aria-pressed', String(Number(button.dataset.index) === index));
    }
  }

  function displaySelection(announce = true) {
    const current = data.inventory[script.value][pahlaviIndex];
    const eva = data.inventory.eva[evaIndex];
    find('#parsig-chosen-face').replaceChildren(renderFace(current, script.value));
    find('#eva-chosen-face').replaceChildren(renderFace(eva, 'eva'));
    find('#parsig-chosen-name').textContent = current.label;
    find('#parsig-chosen-detail').textContent = current.detail || current.codepoint;
    find('#eva-chosen-name').textContent = `EVA ${eva.label}`;
    find('#eva-chosen-detail').textContent = `${number.format(eva.count)} occurrences in the Basic EVA subset of ZL3b`;
    find('#parsig-find-glyph').href = route('/', { alphabet: 'eva', edition: 'ZL3b', kind: 'glyphs', query: eva.label }) + '#rankings';
    if (announce) find('#parsig-selection').textContent = `${current.label} and EVA ${eva.label} selected`;
  }

  function updateScript() {
    find('#parsig-inventory-credit').textContent = credits[script.value];
    fillGrid(pahlaviGrid, script.value, pahlaviIndex);
  }

  function displayCounts() {
    const entry = data.metrics[profile.value];
    const glyph = measured.value;
    const counts = entry.glyphs[glyph];
    const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
    for (const row of positionRows) {
      const meter = row.querySelector('progress');
      const count = counts[meter.dataset.position];
      meter.max = total || 1;
      meter.value = count;
      row.querySelector('strong').textContent = number.format(count);
    }
    const sign = document.createElement('code');
    sign.textContent = glyph;
    if (window.VoynichGlyphs?.append(sign, glyph)) sign.className = 'eva-pair';
    const summary = find('#parsig-metric-summary');
    if (total) summary.replaceChildren(`${number.format(total)} occurrences of `, sign, `. ${share.format(counts.interior / total)} are internal.`);
    else summary.replaceChildren('No ', sign, ' in this sample.');
    find('#parsig-metric-scope').textContent = `${number.format(entry.basic)} readable Basic EVA groups out of ${number.format(entry.readable)} readable groups. ${number.format(entry.all_units)} glyph units counted.`;
  }

  pahlaviGrid.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    pahlaviIndex = Number(button.dataset.index);
    markPressed(pahlaviGrid, pahlaviIndex);
    displaySelection();
  });
  evaGrid.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    evaIndex = Number(button.dataset.index);
    markPressed(evaGrid, evaIndex);
    displaySelection();
    measured.value = data.inventory.eva[evaIndex].label;
    displayCounts();
  });
  script.addEventListener('change', () => {
    pahlaviIndex = script.value === 'book' ? 3 : 5;
    updateScript();
    displaySelection();
  });
  transform.addEventListener('change', () => { find('#parsig-chosen-face').dataset.orientation = transform.value; });
  profile.addEventListener('change', displayCounts);
  measured.addEventListener('change', displayCounts);
  updateScript();
  fillGrid(evaGrid, 'eva', evaIndex);
  const measuredOrder = [...new Set([...data.highlighted, ...data.inventory.eva.map((entry) => entry.label)])];
  measured.replaceChildren(...measuredOrder.map((glyph) => new Option(glyph, glyph)));
  displaySelection(false);
  displayCounts();
  find('.sign-inspector').removeAttribute('aria-busy');
}

{
  const parsigComparisonPage = document.querySelector('#parsig[data-view="/parsig"]');
  if (parsigComparisonPage && !parsigComparisonPage.hidden) {
    buildParsigComparison(parsigComparisonPage).catch(() => {
      const status = parsigComparisonPage.querySelector('#parsig-lab-status');
      status.textContent = 'The local comparison data could not be loaded. The source references remain available below.';
      status.hidden = false;
      parsigComparisonPage.querySelector('.sign-inspector').removeAttribute('aria-busy');
    });
  }
}
