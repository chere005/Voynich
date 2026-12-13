'use strict';

(() => {
  const form = document.querySelector('#robustness-form');
  if (workspaceRoute() !== '/robustness' || !form) return;
  const fields = form.elements;
  const status = $('#robustness-status');
  const percent = 'percent';
  const chance = (key) => [['Chance mean', key.replace(/observed$/, 'null_mean'), 4], ['Chance maximum', key.replace(/observed$/, 'null_max'), 4]];
  // key, label, digits, what the number means, companion columns
  const statistics = [
    ['entropy.h2_characters', 'Character entropy, characters', 3, 'Bits needed for a character once the one before it is known, with the word break counted. Lower is more predictable.', [['Signs', 'entropy.symbols_characters', 0], ['Within words', 'entropy.h2_within_characters', 3]]],
    ['entropy.h2_glyphs', 'Character entropy, glyphs', 3, 'The same entropy over glyphs, where the alphabet groups strokes or joins into larger signs.', [['Signs', 'entropy.symbols_glyphs', 0], ['Within words', 'entropy.h2_within_glyphs', 3]]],
    ['word_length.type_mean_characters', 'Mean word length, characters', 2, 'Mean length of distinct words in the alphabet’s characters.', [['Variance', 'word_length.type_variance_characters', 2], ['Running text', 'word_length.token_mean_characters', 2]]],
    ['word_length.type_skewness_characters', 'Word length skewness, characters', 2, 'Zero is symmetric. A binomial is close to zero. European languages have a long right tail.', [['Distance from binomial', 'word_length.binomial_tvd_characters', 3]]],
    ['word_length.type_mean_glyphs', 'Mean word length, glyphs', 2, 'Mean length of distinct words in glyphs.', [['Variance', 'word_length.type_variance_glyphs', 2], ['Running text', 'word_length.token_mean_glyphs', 2]]],
    ['word_length.type_skewness_glyphs', 'Word length skewness, glyphs', 2, 'Skewness of the length of distinct words in glyphs.', [['Distance from binomial', 'word_length.binomial_tvd_glyphs', 3]]],
    ['zipf.word_entropy', 'Word entropy', 3, 'Unigram entropy of readable words in bits. It grows with the size of the text, so compare within one set of lines.', [['Distinct words', 'zipf.types', 0], ['All groups', 'zipf.group_entropy', 3]]],
    ['zipf.hapax_share', 'Words occurring once', percent, 'Share of distinct words that occur a single time.', [['Distinct words', 'zipf.types', 0]]],
    ['zipf.zipf_slope', 'Rank–frequency slope', 3, 'Slope of log frequency against log rank over the 1,000 most frequent words. Zipf’s law gives about −1.', [['Fit R²', 'zipf.zipf_r2', 3]]],
    ['adjacent.ratio', 'Adjacent repeats ÷ shuffled', 2, 'Identical neighbouring words, divided by the number expected when each line is shuffled. One means no excess.', [['Repeats', 'adjacent.identical', 0], ['Expected', 'adjacent.expected', 1]]],
    ['repeats.repeated_share_2', 'Repeated word pairs', percent, 'Share of two-word sequences that occur more than once.', [['Shuffled', 'repeats.shuffled_mean_2', percent]]],
    ['repeats.ratio_2', 'Repeated pairs ÷ shuffled', 2, 'Repeated two-word sequences relative to the same lines with their words shuffled. One means word order adds nothing.', [['Observed', 'repeats.repeated_share_2', percent], ['Shuffled', 'repeats.shuffled_mean_2', percent]]],
    ['repeats.ratio_3', 'Repeated triples ÷ shuffled', 2, 'Repeated three-word sequences relative to shuffled lines.', [['Observed', 'repeats.repeated_share_3', percent], ['Shuffled', 'repeats.shuffled_mean_3', percent]]],
    ['currier.words.observed', 'A–B divergence, words', 3, 'Jensen–Shannon divergence in bits between the words of Currier’s A pages and B pages.', chance('currier.words.observed')],
    ['currier.glyphs.observed', 'A–B divergence, glyphs', 4, 'The same divergence over glyph frequencies.', chance('currier.glyphs.observed')],
    ['line_edges.first.observed', 'Line-start divergence', 3, 'Divergence between the first glyph of line-initial words and of all other words.', chance('line_edges.first.observed')],
    ['line_edges.last.observed', 'Line-end divergence', 3, 'Divergence between the last glyph of line-final words and of all other words.', chance('line_edges.last.observed')],
  ].map(([key, label, digits, meaning, companions]) => ({ key, label, digits, meaning, companions }));
  const alphabets = { eva: 'EVA', currier: 'Currier', fsg: 'FSG', v101: 'v101', sta: 'STA', slot: 'Slot', cuva: 'Cuva', aaa: 'AAA', 'sta-merged': 'STA merged' };
  const rules = { below: 'below 2.77 bits', above_one: 'above 1', exceeds_null: 'beyond chance' };
  let report;

  const pick = (cell, key) => key.split('.').reduce((value, part) => value?.[part], cell.measures);
  const known = (value) => typeof value === 'number';
  const cellName = (path) => { const [alphabet, edition] = path.split('/'); return `${edition}, ${alphabets[alphabet] || alphabet}`; };

  function shown(value, digits) {
    if (!known(value)) return '—';
    if (digits === percent) return (value * 100).toFixed(1) + '%';
    return (digits ? value.toFixed(digits) : number.format(value)).replace('-', '−');
  }

  function range(low, high, digits) {
    return known(low) && known(high) ? `${shown(low, digits)} to ${shown(high, digits)}` : '—';
  }

  function row(tag, values, numeric = []) {
    const line = node('tr');
    values.forEach((value, index) => {
      const item = value instanceof Node && value.matches('td, th') ? value : node(tag);
      if (item !== value) item.append(value instanceof Node ? value : document.createTextNode(value));
      if (tag === 'th') item.scope = 'col';
      if (numeric.includes(index)) item.classList.add('robustness-number');
      line.append(item);
    });
    return line;
  }

  function table(element, header, rows, numeric) {
    const head = node('thead');
    head.append(row('th', header, numeric));
    const body = node('tbody');
    body.append(...rows.map((values) => row('td', values, numeric)));
    element.replaceChildren(head, body);
  }

  function renderClaims() {
    const rows = report.summary.map((entry) => {
      const statistic = statistics.find((item) => item.key === entry.key);
      const choose = node('button', statistic.label, 'robustness-choose');
      choose.type = 'button';
      choose.addEventListener('click', () => {
        fields.statistic.value = statistic.key;
        renderCells();
        $('#robustness-cells').scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      const widest = (entry.alphabets || []).filter((item) => known(item.min))
        .reduce((best, item) => (!best || item.max - item.min > best.max - best.min ? item : best), undefined);
      const spread = (found) => {
        const item = node('td', found ? range(found.min, found.max, statistic.digits) : '—');
        if (found) item.title = `Lowest ${found.min_edition}, highest ${found.max_edition}`;
        return item;
      };
      const transcribers = spread(entry.transcribers);
      const merged = spread(entry.transcribers_merged);
      const alphabet = node('td', widest ? range(widest.min, widest.max, statistic.digits) : '—');
      if (widest) {
        alphabet.append(node('small', report.families[widest.family]));
        alphabet.title = `Lowest ${cellName(widest.min_cell)}, highest ${cellName(widest.max_cell)}`;
      }
      const spacing = node('td', entry.spacing && known(entry.spacing.max_change) ? '±' + shown(entry.spacing.max_change, statistic.digits) : '—');
      if (entry.spacing?.cell) spacing.append(node('small', cellName(entry.spacing.cell)));
      const check = node('td', entry.check ? `${entry.check.holds} of ${entry.check.total}` : '—');
      if (entry.check) {
        check.append(node('small', rules[entry.check.rule]));
        check.classList.toggle('robustness-partial', entry.check.holds !== entry.check.total);
      }
      return [choose, shown(entry.reference, statistic.digits), transcribers, merged, alphabet, spacing, check];
    });
    table($('#robustness-claim-table'), ['Statistic', 'ZL3b, EVA', 'Transcribers', 'Merged STA', 'Alphabets', 'Spaces', 'Check'], rows, [1, 2, 3, 4, 5, 6]);
    const editions = new Set(report.cells.map((cell) => cell.alphabet + '/' + cell.edition)).size;
    const parts = [`${editions} editions in ${new Set(report.cells.map((cell) => cell.alphabet)).size} alphabets`];
    if (report.scopes.shared) parts.push(`${number.format(report.scopes.shared.loci)} lines read by all seven transcriptions`);
    if (report.scopes.rk_b) parts.push(`${report.scopes.rk_b.folios} Biological and Stars pages`);
    $('#robustness-coverage').textContent = parts.join(' · ');
  }

  function selected() {
    return report.cells.filter((cell) => cell.scope === fields.scope.value && cell.spacing === fields.spacing.value);
  }

  function renderCells() {
    const statistic = statistics.find((item) => item.key === fields.statistic.value) || statistics[0];
    const families = Object.keys(report.families);
    const cells = selected().sort((a, b) => families.indexOf(a.family) - families.indexOf(b.family));
    const largest = Math.max(0, ...cells.map((cell) => Math.abs(pick(cell, statistic.key) ?? 0)));
    const rows = cells.map((cell) => {
      const value = pick(cell, statistic.key);
      const bar = node('td', undefined, 'robustness-bar');
      const fill = node('span');
      fill.style.inlineSize = known(value) && largest ? (Math.abs(value) / largest * 100).toFixed(1) + '%' : '0';
      bar.append(fill);
      const edition = node('td', cell.edition);
      edition.title = cell.label;
      return [report.families[cell.family] || cell.label, alphabets[cell.alphabet] || cell.alphabet, edition,
        shown(pick(cell, 'zipf.tokens'), 0), shown(value, statistic.digits), bar,
        ...statistic.companions.map(([, key, digits]) => shown(pick(cell, key), digits))];
    });
    const header = ['Reading', 'Alphabet', 'Edition', 'Words', 'Value', '', ...statistic.companions.map(([label]) => label)];
    table($('#robustness-cell-table'), header, rows, [3, 4, ...statistic.companions.map((_, index) => index + 6)]);
    $('#robustness-cell-table').setAttribute('aria-label', statistic.label);
    $('#robustness-cell-table th:nth-child(6)').setAttribute('aria-label', 'Relative size');
    $('#robustness-definition').textContent = statistic.meaning;
    const query = new URLSearchParams({ statistic: statistic.key, scope: fields.scope.value, spacing: fields.spacing.value });
    history.replaceState(null, '', window.location.pathname + '?' + query);
  }

  function flatten(value, prefix, out) {
    for (const [key, item] of Object.entries(value || {})) {
      if (item && typeof item === 'object') flatten(item, prefix + key + '.', out);
      else out[prefix + key] = item;
    }
    return out;
  }

  function cell(value) {
    let string = value === null || value === undefined ? '' : String(value);
    if (typeof value === 'string' && /^\s*[=+\-@\t\r]/.test(string)) string = "'" + string;
    return `"${string.replaceAll('"', '""')}"`;
  }

  function exportCSV() {
    const cells = selected().map((item) => ({ item, values: flatten(item.measures, '', {}) }));
    const columns = [...new Set(cells.flatMap(({ values }) => Object.keys(values)))];
    const rows = [['family', 'alphabet', 'edition', 'scope', 'spacing', 'loci', ...columns],
      ...cells.map(({ item, values }) => [item.family, item.alphabet, item.edition, item.scope, item.spacing, item.loci, ...columns.map((key) => values[key])])];
    const url = URL.createObjectURL(new Blob([rows.map((line) => line.map(cell).join(',')).join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' }));
    const download = link('Download statistics', url);
    download.download = `voynich-robustness-${fields.scope.value}-${fields.spacing.value}.csv`;
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function start() {
    message(status, 'Loading the report…');
    try {
      report = await read('/api/robustness');
    } catch (error) {
      message(status, error.message, true);
      return;
    }
    fields.statistic.replaceChildren(...statistics.map((item) => new Option(item.label, item.key)));
    fields.scope.replaceChildren(...Object.entries(report.scopes).map(([id, scope]) => new Option(scope.label, id)));
    for (const name of ['statistic', 'scope', 'spacing']) {
      const wanted = params.get(name);
      if ([...fields[name].options].some((option) => option.value === wanted)) fields[name].value = wanted;
    }
    renderClaims();
    renderCells();
    message(status, '');
    $('#robustness-claims').hidden = false;
    $('#robustness-cells').hidden = false;
  }

  form.addEventListener('change', renderCells);
  form.addEventListener('submit', (event) => event.preventDefault());
  $('#robustness-export').addEventListener('click', exportCSV);
  start();
})();
