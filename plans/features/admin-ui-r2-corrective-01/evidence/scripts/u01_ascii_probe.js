'use strict';
// U01 probe: real vendor/ascii-rest.js + neural-ascii.js in one VM context (window=globalThis).
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const WT = path.resolve(__dirname, '../../../../..');
const VENDOR = path.join(WT, 'web/static/neural/vendor/ascii-rest.js');
const ADAPTER = path.join(WT, 'web/static/neural/neural-ascii.js');
const OUT = path.resolve(__dirname, '../raw/u01_ascii_probe.json');

const sandbox = { console, Math, Number, String, Array, Object, Boolean, Error, RegExp, JSON, globalThis: null };
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(VENDOR, 'utf8'), sandbox, { filename: 'ascii-rest.js' });
vm.runInContext(fs.readFileSync(ADAPTER, 'utf8'), sandbox, { filename: 'neural-ascii.js' });
const NA = sandbox.NeuralASCII;

function blankAnalysis(text) {
  const lines = String(text).split('\n');
  const isBlank = l => /^\s*$/.test(l);
  const leading = [], trailing = [];
  for (let i = 0; i < lines.length && isBlank(lines[i]); i++) leading.push({ index: i, len: lines[i].length, repr: JSON.stringify(lines[i]) });
  for (let j = lines.length - 1; j >= 0 && isBlank(lines[j]); j--) trailing.push({ index: j, len: lines[j].length, repr: JSON.stringify(lines[j]) });
  return {
    line_count: lines.length,
    line_lengths: Array.from(new Set(lines.map(l => l.length))),
    blank_line_count: lines.filter(isBlank).length,
    leading_blank: leading.length,
    leading_blank_repr: leading.map(x => x.repr),
    trailing_blank: trailing.length,
    trailing_blank_repr: trailing.map(x => x.repr),
    first_content_index: lines.findIndex(l => !isBlank(l)),
    last_content_index: lines.length - 1 - [...lines].reverse().findIndex(l => !isBlank(l)),
    preview: lines.map((l, i) => `${String(i).padStart(2)}|${l}`).join('\n').slice(0, 2500),
  };
}

const out = {
  generated_at: new Date().toISOString(),
  vendor: { path: VENDOR, sha256: require('crypto').createHash('sha256').update(fs.readFileSync(VENDOR)).digest('hex') },
  adapter: { path: ADAPTER, sha256: require('crypto').createHash('sha256').update(fs.readFileSync(ADAPTER)).digest('hex') },
  piece_names: NA.pieceNames,
  valuesProgress: {},
  sparkline: {},
  otherRecipes: {},
};
const cases = {
  one_indicator: [{ label: 'Контекст', value: 28.5 }],
  three_indicators: [{ label: 'Процессор', value: 23 }, { label: 'Память', value: 61 }, { label: 'Диск', value: 51 }],
  zero_indicators: [],
  zero_value: [{ label: 'Контекст', value: 0 }],
  cyrillic_long_label: [{ label: 'Заполнение контекста диалога', value: 100 }],
};
for (const [name, values] of Object.entries(cases)) {
  let text = '', err = null;
  try { text = NA.valuesProgress(values); } catch (e) { err = String(e && e.message || e); }
  out.valuesProgress[name] = { ...blankAnalysis(text), error: err };
}

// Raw recipe output for comparison with adapter trim.
for (const n of [1, 3]) {
  const vals = n === 1 ? cases.one_indicator : cases.three_indicators;
  const raw = NA.frameText('progress-bar', 0, { values: vals });
  out.valuesProgress[`raw_recipe_${n}`] = blankAnalysis(raw);
}

// Sparkline: real series, empty series, cyrillic label.
const series36 = Array.from({ length: 36 }, (_, i) => (i % 7 === 0 ? 0 : 1));
for (const [name, vals, opts] of [
  ['binary_36', series36, { min: 0, max: 1, label: 'Доступ', rate: 1 / 300, axis: 'ru', spanSeconds: 10800, spanText: '3 ч' }],
  ['numeric_12', [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], { min: 0, max: 12, label: 'Доступ', rate: 1 / 300, axis: 'ru', spanSeconds: 3600, spanText: '1 ч' }],
  ['empty', [], { min: 0, max: 1, label: 'Доступ', axis: 'ru' }],
]) {
  let r = null, err = null;
  try { r = NA.sparkline(vals, opts); } catch (e) { err = String(e && e.message || e); }
  out.sparkline[name] = { ...blankAnalysis(r ? r.text : ''), last: r && r.last, min: r && r.min, max: r && r.max, error: err };
}

// Inventory other recipes with minimal valid options as smoke evidence (not all are wired in UI).
const recipeCases = {
  spinners: { names: ['scan'], labels: false, speed: 1 },
  skeleton: { lines: 3, image: true, avatar: true },
  'progress-bar': { values: [{ label: 'Контекст', value: 28.5 }] },
  'digital-clock': {},
  kotlin: {},
  'wave-text': {},
  scramble: {},
  heartbeat: {},
  gauge: {},
  radar: {},
  sparkline: {},
  'not-found': {},
};
for (const piece of NA.pieceNames) {
  let text = '', err = null;
  try { text = NA.frameText(piece, 0, recipeCases[piece] || {}); } catch (e) { err = String(e && e.message || e); }
  out.otherRecipes[piece] = { nonempty: !!text, length: text.length, blank_lines: text ? text.split('\n').filter(l => /^\s*$/.test(l)).length : null, leading_blank: text ? blankAnalysis(text).leading_blank : null, trailing_blank: text ? blankAnalysis(text).trailing_blank : null, error: err };
}
fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
const brief = {
  valuesProgress: Object.fromEntries(Object.entries(out.valuesProgress).map(([k, v]) => [k, { lines: v.line_count, lengths: v.line_lengths, blank: v.blank_line_count, leading: v.leading_blank, trailing: v.trailing_blank, first_content_index: v.first_content_index, last_content_index: v.last_content_index, error: v.error }])),
  sparkline: Object.fromEntries(Object.entries(out.sparkline).map(([k, v]) => [k, { lines: v.line_count, lengths: v.line_lengths, blank: v.blank_line_count, leading: v.leading_blank, trailing: v.trailing_blank, last: v.last, error: v.error }])),
  recipes: out.otherRecipes,
};
console.log(JSON.stringify(brief, null, 2));
