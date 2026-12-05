'use strict';

(() => {
  const study = document.querySelector('.language-study[data-language]');
  if (!study) return;
  const edition = $('#language-profile');
  const limit = $('#language-size');
  const measure = $('#language-measure');
  const status = $('#language-count');
  const result = $('#language-result');
  const position = $('#language-position');
  const historicUnit = $('#language-historical-unit');
  const evaUnit = $('#language-eva-unit');
  const positionLabels = ['Initial', 'Interior', 'Final', 'Solo'];
  for (const face of study.querySelectorAll('.sign-face-eva')) {
    if (window.VoynichGlyphs?.set(face, face.textContent)) face.textContent = '';
  }
  let sample;
  let request = 0;

  function pairs(summary, unit) {
    if (measure.value === 'position') return summary.positions[unit].map((count, index) => [positionLabels[index], count]);
    if (measure.value !== 'lengths') return summary[measure.value];
    return summary.lengths.map((count, index) => [index === 9 ? '10+' : String(index + 1), count]);
  }

  function chart(label, rows, maximum, showGlyphs = false) {
    const group = node('section');
    const list = node('ul', undefined, 'language-metric-list');
    group.append(node('h3', label), list);
    for (const [term, count] of rows) {
      const item = node('li');
      const bar = node('progress');
      bar.max = maximum;
      bar.value = count;
      bar.setAttribute('aria-hidden', 'true');
      const name = node('div');
      name.append(node('bdi', term, 'transliterated'));
      if (showGlyphs) {
        const glyphs = node('div');
        window.VoynichGlyphs?.append(glyphs, term);
        name.append(glyphs);
      }
      item.append(name, bar, node('span', number.format(count)));
      list.append(item);
    }
    return group;
  }

  function render() {
    if (!sample) return;
    const byPosition = measure.value === 'position';
    position.hidden = !byPosition;
    result.classList.toggle('language-result-position', byPosition);
    const historical = pairs(sample.historical, historicUnit.value);
    const manuscript = pairs(sample.voynich, evaUnit.value);
    const max = Math.max(1, ...historical.concat(manuscript).map(([, count]) => count));
    const showGlyphs = measure.value === 'initial' || measure.value === 'final';
    result.replaceChildren(chart(study.dataset.label, historical, max), chart('Voynichese', manuscript, max, showGlyphs));
  }

  function listSigns(select, signs, preferred) {
    const glyphs = Object.keys(signs).sort((left, right) => left.localeCompare(right));
    const previous = select.value;
    select.replaceChildren(...glyphs.map((glyph) => new Option(glyph, glyph)));
    if (Object.hasOwn(signs, previous)) select.value = previous;
    else if (Object.hasOwn(signs, preferred)) select.value = preferred;
  }

  async function update() {
    const current = ++request;
    message(status, 'Loading samples…');
    try {
      const data = await read('/api/language-comparison', { language: study.dataset.language, edition: edition.value, limit: limit.value });
      if (current !== request) return;
      sample = data;
      listSigns(historicUnit, data.historical.positions);
      listSigns(evaUnit, data.voynich.positions, 'o');
      window.VoynichGlyphs?.set($('#language-witness'), data.witness, { partial: true });
      $('#language-witness-eva').textContent = data.witness;
      message(status, `${number.format(data.count)} words per sample.`);
      render();
    } catch (error) {
      if (current !== request) return;
      sample = undefined;
      position.hidden = true;
      result.replaceChildren();
      message(status, error.message, true);
    }
  }

  for (const grid of study.querySelectorAll('[data-sign-system]')) {
    grid.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button || !grid.contains(button)) return;
      const system = grid.dataset.signSystem;
      const sign = $('#language-' + system + '-sign');
      const { glyph, label, detail } = button.dataset;
      grid.querySelector('[aria-pressed="true"]').setAttribute('aria-pressed', 'false');
      button.setAttribute('aria-pressed', 'true');
      const face = sign.querySelector('.sign-face');
      if (system === 'eva') window.VoynichGlyphs?.set(face, glyph);
      else face.textContent = glyph;
      sign.querySelector('strong').textContent = system === 'eva' ? 'EVA ' + glyph : label;
      if (system === 'eva') {
        $('#language-find-sign').href = route('/', { alphabet: 'eva', edition: 'ZL3b', kind: 'glyphs', query: glyph }) + '#rankings';
      } else sign.querySelector('p').textContent = detail;
      message($('#language-sign-status'), sign.querySelector('strong').textContent + ' selected.');
    });
  }

  edition.addEventListener('change', update);
  limit.addEventListener('change', update);
  measure.addEventListener('change', render);
  historicUnit.addEventListener('change', render);
  evaUnit.addEventListener('change', render);
  update();
})();
