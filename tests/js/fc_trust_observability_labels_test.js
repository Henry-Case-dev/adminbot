'use strict';
/* FCT-TRUST-01 observability UI labels/formatting:
 *  - semantic relations and evidence roles use their own human label maps;
 *  - aggregate summary renders relation/role labels (not raw enum keys) and
 *    preserves newline-separated lines;
 *  - claim_trace uses evidence-role mapper for fetched passages and semantic
 *    relation mapper for semantic relations;
 *  - summary/trace markup has real wrapping classes/rules at narrow widths.
 * Run: node tests/js/fc_trust_observability_labels_test.js
 *      -> FC-TRUST-OBSERVABILITY-LABELS-OK
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  matchMedia: function () { return { matches: false, addEventListener() {} }; },
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement(tag) {
    return {
      tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {},
      getContext() { return null; },
    };
  },
  body: { appendChild() {}, removeChild() {} },
  execCommand() { return true; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true, value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = {
  _s: {},
  getItem(k) { return this._s[k] || null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
assert.ok(captured, 'app.js must create Vue app');
const methods = captured.methods || {};
assert.strictEqual(typeof methods.temporalRelationLabel, 'function');
assert.strictEqual(typeof methods.temporalEvidenceRoleLabel, 'function');
assert.strictEqual(typeof methods.temporalAggregateText, 'function');
assert.strictEqual(typeof methods.temporalTraceLines, 'function');

const vm = Object.create(methods);

// Semantic relation enum: every real value has an honest human label.
assert.strictEqual(vm.temporalRelationLabel('support'), 'подтверждает');
assert.strictEqual(vm.temporalRelationLabel('refute'), 'опровергает');
assert.strictEqual(vm.temporalRelationLabel('partial'), 'частично подтверждает');
assert.strictEqual(vm.temporalRelationLabel('context'), 'контекст');
assert.strictEqual(vm.temporalRelationLabel('no_relation'), 'не относится к тезису');
assert.strictEqual(vm.temporalRelationLabel('unknown'), 'неизвестно');
assert.strictEqual(vm.temporalRelationLabel('weird'), 'неизвестно');

// Evidence role enum: distinct mapper; must not collapse to «контекст».
assert.strictEqual(vm.temporalEvidenceRoleLabel('supports'), 'подтверждает');
assert.strictEqual(vm.temporalEvidenceRoleLabel('contradicts'), 'опровергает');
assert.strictEqual(vm.temporalEvidenceRoleLabel('qualifies'), 'уточняет');
assert.strictEqual(vm.temporalEvidenceRoleLabel('background_only'), 'только фон');
assert.strictEqual(vm.temporalEvidenceRoleLabel('irrelevant'), 'нерелевантно');
assert.strictEqual(vm.temporalEvidenceRoleLabel('weird'), 'неизвестно');
assert.notStrictEqual(vm.temporalEvidenceRoleLabel('contradicts'), 'контекст');
assert.notStrictEqual(vm.temporalEvidenceRoleLabel('background_only'), 'контекст');

vm.temporalAggregate = {
  runs: 2,
  execution_status: { complete: 1, partial: 1, technical_unverified: 0 },
  evidence_decisions: {
    relations: {
      support: 1, refute: 2, partial: 1, context: 1,
      no_relation: 3, unknown: 1,
    },
    roles: {
      supports: 1, contradicts: 1, qualifies: 1,
      background_only: 2, irrelevant: 1,
    },
    part_reasons: { provider_timeout: 1 },
    accepted_blocks: 2, rejected_writer_runs: 1,
  },
  latency: null,
  model_usage: null,
};
const aggregateText = vm.temporalAggregateText();
assert.ok(aggregateText.indexOf('\n') >= 0,
          'aggregate text must keep newline-separated lines');
for (const raw of ['no_relation', 'background_only', 'contradicts',
                   'irrelevant']) {
  assert.strictEqual(aggregateText.indexOf(raw), -1,
    'raw enum "' + raw + '" must not be shown in aggregate text: ' +
    aggregateText);
}
assert.ok(aggregateText.indexOf('не относится к тезису ×3') >= 0,
          'no_relation mapped: ' + aggregateText);
assert.ok(aggregateText.indexOf('только фон ×2') >= 0,
          'background_only role mapped: ' + aggregateText);
assert.ok(aggregateText.indexOf('нерелевантно ×1') >= 0,
          'irrelevant role mapped: ' + aggregateText);
assert.ok(aggregateText.indexOf('опровергает ×2') >= 0,
          'refute relation mapped: ' + aggregateText);

vm.temporalDetail = {
  run: {
    claim_trace: {
      target: { chat_id: 1, target_tg_message_id: 2, claim_digest: 'abc',
                claim_chars: 3, source_type: 'text' },
      claims: [{
        claim_id: 'c1', claim_digest: 'def', queries: [],
        candidates: [{ doc_id: 'd1', url: 'https://example.org/x',
                       opened: true }],
        fetched_passages: [{
          evidence_id: 'ev-1', relation: 'contradicts', strength: 'direct',
          opened: true, passage_digest: 'd', passage_chars: 4,
        }],
        semantic_relations: [{
          relation: 'no_relation', doc_id: 'd1',
          rationale_digest: 'r', rationale_chars: 5,
        }],
        part_verdict: { factual_verdict: 'supported' },
      }],
      writer: { text_source: 'writer', payload_digest: 'p',
                payload_chars: 1, accepted_blocks: 1,
                verdict_text_digest: 'v' },
    },
    stage_trace: [{ stage: 'deliver', sent: { text_digest: 's', chars: 1 } }],
  },
};
const traceLines = vm.temporalTraceLines();
const traceText = traceLines.join('\n');
assert.ok(traceText.indexOf('опровергает') >= 0,
          'fetched passage role uses evidence role mapper: ' + traceText);
assert.ok(traceText.indexOf('не относится к тезису') >= 0,
          'semantic relation uses semantic relation mapper: ' + traceText);
assert.strictEqual(traceText.indexOf('contradicts'), -1,
                   'raw role leaked into trace: ' + traceText);
assert.strictEqual(traceText.indexOf('no_relation'), -1,
                   'raw relation leaked into trace: ' + traceText);

// Markup/CSS contract: real wrapping CSS exists (not an undefined Tailwind
// utility), summary uses pre-wrap, trace lines wrap long URLs/tokens.
const html = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf-8');
const css = fs.readFileSync(path.join(ROOT, 'web', 'static', 'app.css'), 'utf-8');
const aggIdx = html.indexOf('data-fc-aggregate');
const aggTag = html.slice(aggIdx - 240, aggIdx);
assert.ok(aggTag.indexOf('whitespace-pre-line') === -1,
          'undefined whitespace-pre-line must not be used on aggregate');
assert.ok(aggTag.indexOf('whitespace-pre-wrap fc-summary-lines') >= 0,
          'summary must use pre-wrap + wrapping class');
assert.ok(html.indexOf('temporalEvidenceRoleLabel(ev.relation)') >= 0,
          'evidence card badge must use role mapper');
assert.ok(html.indexOf('class="fc-trace-line"') >= 0,
          'trace lines must have wrapping class');
assert.ok(html.indexOf('fc-trace-block') >= 0,
          'trace block must have wrapping class');
for (const cls of ['.fc-summary-lines', '.fc-trace-block', '.fc-trace-line',
                   '.fc-break-anywhere']) {
  assert.ok(css.indexOf(cls) >= 0, 'app.css missing rule for ' + cls);
}
assert.ok(/\.fc-summary-lines[\s\S]*?overflow-wrap:\s*anywhere/.test(css),
          'summary wrap css must use overflow-wrap:anywhere');
assert.ok(/\.fc-trace-block[\s\S]*?white-space:\s*pre-wrap/.test(css),
          'trace block css must preserve newlines');

console.log('FC-TRUST-OBSERVABILITY-LABELS-OK');
process.exit(0);
