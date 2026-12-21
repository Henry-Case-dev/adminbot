'use strict';
/* R05-UX — Status / AI Models / Connections / Modules screen contracts.
 * Runs against the real web/app.js, web/index.html and neural CSS.
 * Launch: node tests/js/r05_ux_screens_test.js
 */
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const ROOT = path.join(__dirname, '..', '..');
const INDEX = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');
const APP = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
const CSS_NEURAL = fs.readFileSync(path.join(ROOT, 'web', 'static', 'neural', 'neural.css'), 'utf8');
const CSS_APP = fs.readFileSync(path.join(ROOT, 'web', 'static', 'app.css'), 'utf8');
const FRAME_JS = path.join(ROOT, 'web', 'static', 'neural', 'neural-frame.js');

let captured = null;
global.Vue = {
  createApp: function (opts) {
    captured = opts;
    return { component() {}, provide() {}, use() {}, mount() {} };
  },
};
const _storage = {
  _s: {},
  getItem(k) { return Object.prototype.hasOwnProperty.call(this._s, k) ? this._s[k] : null; },
  setItem(k, v) { this._s[k] = String(v); },
  removeItem(k) { delete this._s[k]; },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  matchMedia: function () { return { matches: false, addEventListener() {} }; },
  localStorage: _storage, confirm: function () { return true; },
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement(tag) {
    return { tagName: tag, className: '', value: '', style: {},
      setAttribute() {}, focus() {}, select() {}, remove() {},
      getContext() { return null; } };
  },
  body: { appendChild() {}, removeChild() {} },
  querySelector() { return null; }, querySelectorAll() { return []; },
  execCommand() { return true; },
};
Object.defineProperty(global, 'navigator', {
  configurable: true, value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = _storage;
global.localStorage = _storage;
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
assert(captured, 'Vue.createApp должен быть вызван');
const computed = captured.computed || {};
const methods = captured.methods || {};

function near(a, b, eps) { assert.ok(Math.abs(a - b) <= (eps || 1e-9), a + ' != ' + b); }

// ── 1. Flat brain frame without title tab / gap; other frames intact ───────
{
  require(FRAME_JS);
  const NF = globalThis.NeuralFrame || global.window.NeuralFrame;
  assert.ok(NF && typeof NF.paths === 'function');
  const flat = NF.paths(320, 200, 'vertical-flat');
  const vert = NF.paths(320, 200, 'vertical');
  assert.notStrictEqual(flat.topBand, vert.topBand, 'flat frame drops title protrusion');
  assert.notStrictEqual(flat.inner, vert.inner, 'flat frame inner contour has no cap step');
  assert.ok((flat.inner.match(/L/g) || []).length < (vert.inner.match(/L/g) || []).length,
    'flat inner contour has no title step');
  assert.ok(flat.bottomBand && flat.bottomBand.length > 0, 'frame remains intact');
  assert.ok(INDEX.indexOf('class="nc-home-brain-frame" variant="vertical-flat"') >= 0,
    'brain frame uses flat variant');
  assert.ok(INDEX.indexOf('title="Мозг"') < 0, 'brain title removed');
  assert.ok(INDEX.indexOf('class="nc-page-frame"') >= 0 &&
    INDEX.indexOf(':title="neuralFrameTitle"') >= 0,
    'other frame titles untouched');
  assert.ok(/nc-home-brain-frame\s*\{[^}]*padding:\s*28px 14px 20px|nc-home-hero \.nc-home-brain-frame \{[^}]*padding:\s*28px 14px 20px/.test(CSS_NEURAL),
    'flat brain frame keeps compact padding without title strip');
}

// ── 2. Status layout: top alignment, links under brain, models below ───────
{
  assert.ok(/grid-template-areas:\s*\n?\s*"summary brain"\s*\n?\s*"links brain"\s*\n?\s*"models models"/.test(CSS_NEURAL),
    'wide desktop grid places quick links under summary, brain aligned right, models below');
  assert.ok(/grid-template-areas:\s*"summary" "links" "brain" "models"/.test(CSS_NEURAL),
    'mobile puts status/problems/links before brain');
  const hero = INDEX.slice(INDEX.indexOf('class="nc-home-hero'), INDEX.indexOf('status-grid'));
  const brainAt = hero.indexOf('nc-home-brain-frame');
  const linksAt = hero.indexOf('class="nc-quick-links"');
  const modelsAt = hero.indexOf('data-status-models');
  assert.ok(brainAt > 0 && linksAt > brainAt && modelsAt > linksAt,
    'quick links sit under brain; models table is after them');
  assert.ok(INDEX.indexOf('Сводка ключей/гейтов/бюджетов по всем чатам (только global admin)') < 0,
    'analytics card copy updated');
  assert.ok(INDEX.indexOf('Расходы и лимиты по чатам') >= 0, 'analytics human purpose');
  assert.ok(INDEX.indexOf('data-analytics-denied') >= 0 && INDEX.indexOf('Доступ закрыт') >= 0,
    'closed analytics access explained in action state');
}

// ── 3. Status rows, empty optional values, errors/period, heartbeat, actions
{
  const llmCtx = {
    healthTechnicalCode: function (h) { return h && h.error_code || ''; },
    healthLabel: function (h) { return h && h.ok ? 'OK' : 'Ошибка'; },
    healthBadge: function (h) { return h && h.ok ? 'badge-ok' : 'badge-err'; },
    statusData: { llm: [
      { module_title: 'Основной диалог', provider: 'nano-gpt.com',
        base_url: 'https://user:pass@nano-gpt.com/v1/chat/completions?token=x',
        model: 'deepseek-v4.1-flash-long-model-id-0001',
        health: { ok: true, status: 'ok' } },
    ] },
  };
  const rows = computed.neuralLlmRows.call(llmCtx);
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].model, 'deepseek-v4.1-flash-long-model-id-0001',
    'model ID column contains only model ID');
  assert.strictEqual(rows[0].providerAddress, 'https://nano-gpt.com/v1/chat/completions',
    'provider address separated from model ID and credentials/query removed');
  assert.ok(rows[0].providerAddress.indexOf('pass') < 0 &&
    rows[0].providerAddress.indexOf('token') < 0, 'credentials/query not shown');

  assert.strictEqual(computed.neuralBotVersion.call({ statusData: {} }),
    'версия не сообщена', 'missing required data has a human reason');
  assert.strictEqual(computed.neuralStartedAtLabel.call({ statusData: {} }),
    'время запуска неизвестно', 'missing start time has a reason');
  assert.strictEqual(computed.neuralLastActionVisible.call({
    statusData: { intents: {} }, neuralLastAction: '—',
  }), false, 'empty optional last action hidden');
  assert.strictEqual(computed.neuralContextTextVisible.call({
    statusData: {}, neuralContextText: '—',
  }), false, 'empty optional context hidden');

  // key availability: object + period + % from raw samples; 288 retained; gaps not success
  const samples = [];
  const base = 2000000000;
  for (let i = 0; i < 288; i++) {
    if (i === 41 || i === 98 || i === 203) samples.push({ ts: base + i * 300, ok: null });
    else if (i === 2) samples.push({ ts: base + i * 300, ok: false });
    else samples.push({ ts: base + i * 300, ok: true });
  }
  const availCtx = {
    keyHistory: { providers: [{ module_title: 'Резерв памяти', provider: 'apinet.cloud',
      model: 'deepseek', samples: samples }] },
    viewportWidth: 390,
    statusLoading: false,
    _neuralKeyHistoryAxis: methods._neuralKeyHistoryAxis,
    _neuralDurationRu: methods._neuralDurationRu,
  };
  const av = computed.keyAvailabilityView.call(availCtx);
  assert.strictEqual(av.ready, true);
  assert.ok(av.title.indexOf('Резерв памяти') >= 0 && av.title.indexOf('доступность за') >= 0,
    'availability headline names object and period: ' + av.title);
  near(av.percent, 287 / 288 * 100, 0.15);
  assert.strictEqual(av.total, 288, 'all 288 intervals retained');
  assert.strictEqual(av.gapCount, 3, '3 gaps counted separately');
  assert.ok(av.details.indexOf('Точек: 288') >= 0 &&
    av.details.indexOf('шаг') >= 0 && av.details.indexOf('покрытие') >= 0 &&
    av.details.indexOf('агрегация') >= 0,
    'details keep step/coverage/points/aggregation: ' + av.details);
  assert.ok(av.details.indexOf('пропуски не считаются успехом') >= 0);
  assert.ok(av.bars.length <= 48 && av.bars.indexOf('▄') >= 0,
    'gaps are partial/blank rather than full success');

  const uptimeList = [];
  for (let i = 0; i < 288; i++) {
    uptimeList.push({ ts: base + i * 300,
      status: i < 3 ? 'unknown' : (i === 10 ? 'down' : 'up') });
  }
  const upView = computed.statusUptimeView.call({
    statusUptimeBuckets: uptimeList,
    statusData: { uptime: {} },
    _neuralDurationRu: methods._neuralDurationRu,
    viewportWidth: 390,
  });
  assert.strictEqual(upView.ready, true);
  assert.ok(upView.title.indexOf('Доступность бота за') >= 0);
  assert.ok(upView.details.indexOf('пропусков 3') >= 0 && upView.details.indexOf('288') >= 0);
  near(upView.percent, 284 / 285 * 100, 0.1);
  assert.ok(upView.percent < 100, 'unknown/down are not 100% success');
  assert.ok(upView.bars.indexOf('▁') >= 0 && upView.bars.indexOf('▄') >= 0,
    'down shown as failure and gaps partial, not success');

  // error periods and no clock debug line
  assert.ok(INDEX.indexOf('Время проверки на часах') < 0, 'debug clock line removed');
  assert.ok(INDEX.indexOf('Ошибки:') >= 0 && INDEX.indexOf('Предупреждения:') >= 0);
  assert.ok(INDEX.indexOf('Ошибки с запуска') >= 0 && INDEX.indexOf('Ошибок с момента старта') < 0);
  assert.ok(INDEX.indexOf('data-log-period') >= 0 && INDEX.indexOf('logPeriodLabel') >= 0);
  assert.ok(INDEX.indexOf("logLevel = 'ERROR'; logSummaryOnly = false; scrollToLogs()") >= 0);
  assert.ok(INDEX.indexOf("logLevel = 'WARNING'; logSummaryOnly = false; scrollToLogs()") >= 0);
  const period = computed.logPeriodLabel.call({ logPeriod: {
    oldest_ts: '2026-12-18T21:27:00+00:00', newest_ts: '2026-12-20T22:25:00+00:00',
  } });
  assert.ok(period.indexOf('журнал:') === 0 && period.indexOf(' — ') > 0,
    'concrete journal period shown: ' + period);
  assert.strictEqual(computed.logPeriodLabel.call({ logPeriod: null }),
    'период журнала не сообщён');

  // heartbeat wording + stale state not normal
  const hbNote = computed.heartbeatLoadNote.call({
    heartbeatTip: { cpu: '23.4%', updated: '20.12.2026, 22:34:12' },
    neuralStatusFreshness: { stale: true, error: false },
  });
  assert.ok(hbNote.indexOf('CPU, 23.4%') >= 0 && hbNote.indexOf('устарели') >= 0 &&
    hbNote.indexOf('ритм ЭКГ условный') >= 0, 'heartbeat separates CPU/load/time/rhythm');
  const staleRes = methods._heartbeatTransition.call({}, { stale: true, reason: 'телеметрия устарела' },
    { state: 'healthy', ema: 0.2 });
  assert.strictEqual(staleRes.state, 'unknown', 'stale telemetry never shows norm');

  const runActs = computed.botControlActions.call({
    statusData: { bot: { state: 'polling' } },
  });
  assert.deepStrictEqual(runActs.map(a => a.id), ['restart', 'stop']);
  assert.deepStrictEqual(runActs.map(a => a.label), ['Перезапустить', 'Остановить']);
  const stopActs = computed.botControlActions.call({
    statusData: { bot: { state: 'stopped' } },
  });
  assert.deepStrictEqual(stopActs.map(a => a.id), ['start']);
  assert.strictEqual(stopActs[0].label, 'Запустить');
  assert.strictEqual(INDEX.indexOf("requestControl(act.id)") >= 0 &&
    INDEX.indexOf('confirmAction') >= 0, true, 'dangerous confirm preserved');
}

// ── 4. Cognitive map counters / load-more honesty ──────────────────────────
{
  const parts = computed.cogCounterParts.call({ cogCounts: {
    db: { nodes: 120, edges: 80, known: true },
    api: { nodes: 24, edges: 25 },
    screen: { nodes: 24, edges: 25, aggregates: 0, aggregated: 0 },
    filter: { nodes: 24, edges: 25, ofNodes: 24, ofEdges: 25 },
  } });
  assert.deepStrictEqual(parts.map(p => p.key), ['db', 'api', 'screen'],
    'db total, loaded fragment and shown nodes separated');
  assert.ok(parts[0].text.indexOf('в базе') >= 0);
  assert.ok(parts[1].text.indexOf('загружено') >= 0);
  assert.ok(parts[2].text.indexOf('на экране') >= 0);
  const canMoreCtx = {
    cognitionGraphData: { nodes: [{ id: 'n1' }] },
    cogMapCoreActive: true, cogMapFullAvailable: true,
    cogLoadMoreNoResult: false, cogEmpty: false, cogFilterEmpty: false,
  };
  assert.strictEqual(computed.cogCanLoadMore.call(canMoreCtx), true);
  assert.strictEqual(computed.cogCanLoadMore.call(Object.assign({}, canMoreCtx,
    { cogEmpty: true })), false, 'no load-more on empty map');
  assert.strictEqual(computed.cogCanLoadMore.call(Object.assign({}, canMoreCtx,
    { cogFilterEmpty: true })), false, 'no load-more when filter hides all');
  assert.strictEqual(computed.cogCanLoadMore.call(Object.assign({}, canMoreCtx,
    { cogLoadMoreNoResult: true })), false, 'no load-more when previous load added nothing');
  assert.ok(INDEX.indexOf('data-cog-load-more-empty') >= 0 &&
    INDEX.indexOf('v-if="cogCanLoadMore"') >= 0);
}

// ── 5. Modules: enabled vs work, group scope/time once, honest states ──────
{
  const ctx = {
    fmtLogTs: methods.fmtLogTs,
    moduleReasonText: methods.moduleReasonText,
    moduleCanRead: methods.moduleCanRead,
    modulePermissions: methods.modulePermissions,
    moduleStateAxes: methods.moduleStateAxes,
    moduleFreshness: methods.moduleFreshness,
    moduleGroupCheckedShort: methods.moduleGroupCheckedShort,
    moduleScopeLabel: function () { return 'Весь бот'; },
  };
  function mod(id, state) {
    return { id: 'mod_' + id, title: id, subtitle: 'desc', permissions: { can_read: true, can_edit: true },
      state: Object.assign({ desired: true, effective_runtime: true, source: 'global',
        checked_at: '2026-12-20T10:00:00Z' }, state || {}) };
  }
  const mWork = mod('work', { observed: true, last_activity_at: '2026-12-20T10:00:00Z' });
  const mNoRuns = mod('idle', { observed: false });
  const mUnknown = mod('unknown', { observed: null });
  const mErr = mod('err', { ready: false, reason_code: 'provider_missing' });
  const mOff = mod('off', { desired: false, effective_runtime: false });
  assert.strictEqual(methods.moduleCardWork.call(ctx, mWork).text, 'Работает');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mNoRuns).text, 'Пока нет запусков');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mUnknown).text, 'Нет данных о работе');
  assert.ok(methods.moduleCardWork.call(ctx, mUnknown).title.length > 0,
    'absent check discloses a human reason');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mErr).text, 'Не удалось проверить');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mErr).title, 'нет провайдера');
  assert.strictEqual(methods.moduleCardWork.call(ctx, mOff).text, 'Не выполняется');
  assert.strictEqual(methods.moduleCardEnabled.call(ctx, mOff).text, 'Выключено');
  assert.strictEqual(methods.moduleCardEnabled.call(ctx, mWork).text, 'Включено');

  // group freshness: common time once; local exception still shown
  const g = { items: [mWork, mNoRuns] };
  const common = methods.moduleGroupCheckedShort.call(ctx, g);
  assert.ok(common && common.length > 0, 'group common checked time derived');
  assert.strictEqual(methods.moduleCardShowsChecked.call(ctx, mWork, g), false,
    'same time not repeated per card');
  const other = JSON.parse(JSON.stringify(mNoRuns));
  other.state.checked_at = '2026-12-19T10:00:00Z';
  assert.strictEqual(methods.moduleGroupCheckedShort.call(ctx, { items: [mWork, other] }), '',
    'different times are not collapsed into one group time');
  assert.ok(INDEX.indexOf('data-module-group-scope') >= 0 &&
    INDEX.indexOf('data-module-group-checked') >= 0 &&
    INDEX.indexOf('data-module-enabled') >= 0 &&
    INDEX.indexOf('data-module-work') >= 0,
    'group scope/time once and card enabled/work separated');
  assert.ok(APP.indexOf("if (this.moduleSearch) return 'Ничего не найдено.';") >= 0,
    'empty search copy does not duplicate the clear button');
  assert.ok(INDEX.indexOf('<span class="module-control-row__label sr-only">Весь бот</span>') >= 0,
    'repeated global scope label removed from cards');
  assert.ok(/grid-template-columns:\s*repeat\(auto-fit,\s*minmax\(min\(100%,\s*300px\),\s*1fr\)\)\s*!important/.test(CSS_NEURAL),
    'module grid adapts by readable 300px minimum');
  assert.ok(/\.module-card \.module-control-row \{[^}]*flex-direction:\s*column/.test(CSS_NEURAL) &&
    /\.module-card \.module-control-row > \.module-tristate \{[^}]*flex-wrap:\s*wrap/.test(CSS_NEURAL),
    'chat-scope tri-state stacks under its label and wraps inside the card');
  assert.ok(/module-card \.module-title \{[^}]*white-space:\s*normal\s*!important/.test(CSS_NEURAL) &&
    /module-card-phrase \{[^}]*display:\s*block\s*!important/.test(CSS_NEURAL),
    'module title/phrase are not cut with ellipsis');
}

// ── 6. AI models: tabs, human names, cards, editor, compact rows, search ───
{
  assert.ok(APP.indexOf("label: 'Ответы'") >= 0 &&
    APP.indexOf("label: 'Сбои и повторы'") >= 0 &&
    APP.indexOf("label: 'Память'") >= 0 && APP.indexOf("hint: 'Таймауты, повторы и пауза после ошибок'") >= 0);
  assert.ok(INDEX.indexOf('model-center__head-text') < 0 &&
    INDEX.indexOf('Выберите модели для ответов, внутренних задач и медиа') < 0,
    'repeated page title/subtitle removed');
  assert.ok(INDEX.indexOf('data-model-pane-note="embed"') >= 0 &&
    INDEX.indexOf('Модели эмбеддингов') >= 0 &&
    INDEX.indexOf('data-model-tech-details') >= 0 &&
    INDEX.indexOf('circuit breaker') >= 0,
    'embed clarification and technical names details present');
  assert.ok(/\.model-center__tabs\s*\{[\s\S]{0,220}grid-template-columns:\s*repeat\(4,\s*minmax\(0,\s*1fr\)\)/.test(CSS_NEURAL) &&
    /@media \(max-width: 999px\)[\s\S]{0,140}grid-template-columns:\s*repeat\(2/.test(CSS_NEURAL) &&
    /@media \(max-width: 619px\)[\s\S]{0,140}grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(CSS_NEURAL),
    'tabs grid 4 / 2x2 / compact list');
  assert.ok(INDEX.indexOf('data-role-reserve') >= 0 && INDEX.indexOf('data-role-chain') >= 0 &&
    INDEX.indexOf('modelRoleReserveValue(roleId)') >= 0 &&
    INDEX.indexOf('data-model-role-check') >= 0,
    'one primary/reserve row, expandable chain, separate configured/verified badges');

  const roleCtx = {
    textRouting: { roles: [
      { role: 'answers', profiles: [{ configured: true, model: 'm1', provider: 'p1' },
        { configured: true, model: 'm2', provider: 'p2' }], chain: [] },
      { role: 'service', profiles: [{ configured: true, model: 's1', provider: 'p1' },
        { configured: false }], chain: [] },
    ] },
    textRoutingRole: function (id) {
      return this.textRouting.roles.filter(r => r.role === id)[0] || null;
    },
    modelRoleConfigured: function (id) {
      var r = this.textRoutingRole(id);
      return !!(r && r.profiles && r.profiles[0] && r.profiles[0].configured);
    },
    blockTesting: {}, blockResults: {}, blockTestMeta: {},
  };
  assert.strictEqual(methods.modelRoleTitle.call({}, 'answers'), 'Ответы в чате');
  assert.strictEqual(methods.modelRoleTitle.call({}, 'service'), 'Внутренние задачи');
  assert.strictEqual(methods.modelRoleReserveValue.call(roleCtx, 'answers'), 'm2 · p2');
  assert.ok(methods.modelRoleBadge.call(roleCtx, 'answers').text === 'Настроено');
  assert.strictEqual(methods.modelRoleCheckStatus.call(roleCtx, 'answers').text, 'Не проверено');
  roleCtx.blockResults = { direct_main: { ok: true, text: 'OK 200 · 5 мс' } };
  assert.strictEqual(methods.modelRoleCheckStatus.call(roleCtx, 'answers').text, 'Проверено');
  roleCtx.blockResults = { direct_main: { ok: false, text: '503' } };
  assert.strictEqual(methods.modelRoleCheckStatus.call(roleCtx, 'answers').text, 'Ошибка проверки');

  // human task names + technical names available in details/search
  assert.strictEqual(methods.modelTaskDisplayLabel.call({}, { id: 'direct.l1',
    label: 'Планировщик ответа (L1)' }), 'Когда отвечать');
  assert.strictEqual(methods.modelTaskDisplayLabel.call({}, { id: 'direct.writer',
    label: 'Финальный ответ (Writer)' }), 'Текст ответа');
  assert.ok(methods.modelTaskTechnicalLabel.call({}, { id: 'direct.l1',
    label: 'Планировщик ответа (L1)' }).indexOf('Планировщик ответа (L1)') >= 0);
  assert.ok(INDEX.indexOf('modelTaskDisplayLabel(t)') >= 0 &&
    INDEX.indexOf('data-model-task-technical') >= 0);
  assert.ok(APP.indexOf('circuit breaker') >= 0 &&
    APP.indexOf('CONFIG_ITEM_SEARCH_ALIASES') >= 0 &&
    APP.indexOf("'Пауза после ошибок'") >= 0);
  assert.ok(INDEX.indexOf('data-provider-edit') >= 0 &&
    INDEX.indexOf('data-role-editor-close') >= 0 &&
    INDEX.indexOf('data-provider-row') >= 0 &&
    INDEX.indexOf('v-if="connectionSettingsOpen[b.id]"') >= 0,
    'compact provider rows with inline editor/cancel/fields only in expanded row');
  assert.ok(INDEX.indexOf("provAdvancedOpen || !!String(configSearch || '').trim()") >= 0,
    'technical search results open the advanced parameters disclosure');
  assert.ok(INDEX.indexOf('data-model-connection-usage') >= 0 &&
    INDEX.indexOf('model-connection-row__service') >= 0 &&
    INDEX.indexOf('model-connection-row__purpose') >= 0 &&
    INDEX.indexOf('model-connection-row__state') >= 0,
    'connection rows use compact service/purpose/state/action columns');
  assert.ok(/prov-compact-row\s*\{[\s\S]{0,220}grid-template-columns:[\s\S]{0,160}auto auto/.test(CSS_NEURAL));

  // block state helpers
  const blockCtx = {
    configItems: [{ key: 'models.llm_base_url', value: 'https://x' },
      { key: 'models.llm_model_name', value: 'm' },
      { key: 'keys.llm_api_key', value: { configured: true, last4: '7f2a' } }],
    blockDrafts: {}, blockResults: {}, blockTestMeta: {},
    blockFieldValue: methods.blockFieldValue,
    blockFieldConfigured: methods.blockFieldConfigured,
    providerBlockConfigured: methods.providerBlockConfigured,
  };
  const pb = { id: 'direct', title: 'Прямые ответы', modules: 'Прямые ответы',
    fields: [{ key: 'models.llm_base_url' }, { key: 'models.llm_model_name' },
      { key: 'keys.llm_api_key', secret: true }] };
  assert.strictEqual(methods.providerBlockPurpose.call({}, pb), 'Ответы в чате',
    'compact purpose is not the repeated service title');
  assert.strictEqual(methods.providerBlockState.call(blockCtx, pb).text, 'Настроено');
  blockCtx.blockResults = { direct: { ok: true, text: 'OK' } };
  assert.strictEqual(methods.providerBlockState.call(blockCtx, pb).text, 'Проверено');
  blockCtx.blockResults = { direct: { ok: false, text: '503' } };
  assert.strictEqual(methods.providerBlockState.call(blockCtx, pb).text, 'Ошибка проверки');

  // dirty draft marker + role editor open/close focus return
  blockCtx.blockDrafts = { 'models.llm_model_name': 'draft' };
  assert.strictEqual(methods.blockHasDraft.call(blockCtx, pb), true);
  methods._clearBlockDrafts.call(blockCtx, pb);
  assert.strictEqual(methods.blockHasDraft.call(blockCtx, pb), false);

  const spent = [];
  const fakeBtn = { focus: function () { spent.push('button'); } };
  const fakeInput = { focus: function () { spent.push('input'); } };
  const fakeBlockEl = { scrollIntoView: function () {},
    querySelector: function () { return fakeInput; } };
  const oldDoc = global.document;
  global.document = Object.assign({}, oldDoc, {
    querySelector: function (sel) {
      if (sel === '[data-model-editors]') {
        return { querySelector: function (inner) {
          if (inner.indexOf('[data-block="') === 0) return fakeBlockEl;
          return null;
        } };
      }
      if (sel.indexOf('[data-block="') === 0) return fakeBlockEl;
      if (sel.indexOf('[data-model-role-settings="') === 0) return fakeBtn;
      return null;
    },
    activeElement: { tagName: 'BODY' },
  });
  try {
    const edCtx = {
      connectionSettingsOpen: {}, roleEditorReturnFocus: {},
      $nextTick: function (fn) { fn(); },
      modelRoleTitle: methods.modelRoleTitle,
      roleEditorRoleId: methods.roleEditorRoleId,
      focusRoleEditor: methods.focusRoleEditor,
      restoreRoleEditorFocus: methods.restoreRoleEditorFocus,
      roleEditorReturnButton: methods.roleEditorReturnButton,
    };
    methods.openTextRoleSettings.call(edCtx, 'answers', { currentTarget: fakeBtn });
    assert.strictEqual(edCtx.connectionSettingsOpen.direct, true);
    assert.ok(spent.indexOf('input') >= 0, 'editor receives focus on open');
    methods.closeRoleSettings.call(edCtx, 'answers');
    assert.strictEqual(edCtx.connectionSettingsOpen.direct, false);
    assert.strictEqual(spent[spent.length - 1], 'button',
      'cancel/close returns focus to original button');
    assert.ok(INDEX.indexOf('blockHasDraft(b)') >= 0 &&
      INDEX.indexOf('data-role-editor-dirty') >= 0,
      'unsaved edits indicator and preserved drafts');
  } finally {
    global.document = oldDoc;
  }
}

// ── 6c. Failed block save preserves draft/error; search false-empty removed ─
{
  assert.ok(INDEX.indexOf('!(activeTab === \'llm_providers\' && modelTaskGroups.length)') >= 0,
    'task-only search does not render false «Ничего не найдено» card');
  assert.ok(INDEX.indexOf('blockSaveError[sb.id]') >= 0 &&
    INDEX.indexOf('data-block-save-error') >= 0 &&
    APP.indexOf('blockSaveError[b.id] = errText') >= 0 &&
    APP.indexOf('blockSaveError[b.id] = catchMsg') >= 0,
    'failed block save keeps form open with inline retry error');
  assert.ok(/Object\.keys\(draftSnapshot\)\.forEach/.test(APP) &&
    APP.indexOf('if (savedN > 0)') >= 0,
    'failed save restores unsaved drafts instead of wiping them via unconditional reload');
  const r = methods._neuralDurationRu;
  assert.strictEqual(r.call({}, 86400), '1 день');
  assert.strictEqual(r.call({}, 2 * 86400), '2 дня');
  assert.strictEqual(r.call({}, 5 * 86400), '5 дней');
}

// ── 7. Header scope: one clear switcher; rights separated from scope ───────
{
  assert.ok(INDEX.indexOf('scope-trigger') >= 0);
  assert.ok(INDEX.indexOf(':data-scope-kind="scopeKind"') >= 0 &&
    CSS_APP.indexOf('.scope-trigger[data-scope-kind="global"] .scope-name') >= 0,
    'global scope keeps its label in tight header fit');
  assert.ok(INDEX.indexOf('v-if="scopeKind !== \'global\'" class="badge badge-info"') >= 0,
    'duplicate GLOBAL badge removed for global scope');
  assert.ok(APP.indexOf("badge: 'GLOBAL'") < 0, 'dropdown global option has no GLOBAL badge');
  assert.strictEqual((INDEX.slice(0, INDEX.indexOf('</header>')).match(/\{\{ scopeLabel \}\}/g) || []).length,
    1, 'one scope label source in header');
  assert.ok(INDEX.indexOf('class="nc-nav__label">В чате</p>') >= 0,
    'local nav group no longer duplicates «Доступы»');
  assert.ok(APP.indexOf("title: 'Весь бот'") >= 0 && APP.indexOf("label: 'Доступы'") >= 0);
}

// ── 8. Typography / touch / accessibility minimums ─────────────────────────
{
  const css = CSS_NEURAL + '\n' + CSS_APP;
  assert.ok(/\.nc-home-hero \[class\*="text-\[10px\]"\]/.test(CSS_NEURAL) &&
    /font-size:\s*12px\s*!important/.test(CSS_NEURAL),
    '12px minimum helper copy on changed screens');
  assert.ok(/@media \(pointer: coarse\), \(max-width: 767px\)[\s\S]{0,400}min-height:\s*44px/.test(CSS_NEURAL),
    '44px touch targets in coarse/mobile rules');
  assert.ok(/\.nc-copy-btn\s*\{[^}]*white-space:\s*nowrap/.test(CSS_NEURAL));
  assert.ok(/grid-template-columns: minmax\(120px, 1\.05fr\) minmax\(170px, 1\.4fr\) minmax\(190px, 1\.75fr\) minmax\(72px, 0\.35fr\)/.test(CSS_NEURAL),
    'table header and rows share the same fixed 4th track (aligned columns)');
  assert.ok(/@media \(max-width: 900px\) \{[\s\S]{0,900}\.nc-models \.nc-llm-row--head \{ display: none !important; \}[\s\S]{0,500}grid-column: 1 !important; grid-row: auto !important;/.test(CSS_NEURAL),
    '<=900 labeled model rows override legacy 2-column placement; 4-col table stays above');
  assert.ok(/grid-column:\s*1\s*!important;\s*grid-row:\s*auto\s*!important;/.test(CSS_NEURAL) &&
    /\.nc-models \.nc-llm-row__state \{[^}]*background:\s*transparent/.test(CSS_NEURAL),
    'mobile labeled model rows reset legacy grid placement and badge strip');
  assert.ok(INDEX.indexOf('data-copy-model') >= 0 &&
    INDEX.indexOf('copyText(m.model)') >= 0,
    'model ID copy action present');
  assert.ok(/focus-visible/.test(CSS_NEURAL) && /outline:\s*2px solid/.test(CSS_NEURAL),
    'visible focus for changed controls');
}

(async function () {
  // saveBlock failure: no reload, draft/input preserved, inline error set.
  const toasts = [];
  function saveCtx(persistResult) {
    let loadCalls = 0;
    const ctx = {
      configItems: [{ key: 'models.llm_display_name', title: 'Название модели',
        type: 'str', per_chat: false, value: 'Старое имя' }],
      blockDrafts: { 'models.llm_display_name': 'Несохранённая правка' },
      blockSaving: {}, blockSaveError: {}, blockResults: {}, blockTesting: {},
      $nextTick: function (fn) { if (typeof fn === 'function') fn(); },
      _clearBlockDrafts: methods._clearBlockDrafts,
      _findConfigItem: function (k) {
        return (this.configItems || []).filter(x => x.key === k)[0] || null;
      },
      toast: function (text, kind) { toasts.push({ text: text, kind: kind }); },
      _preserveScroll: async function (fn, ctx) { return await fn.call(ctx || this); },
      loadConfig: async function () { loadCalls += 1; this.blockDrafts = {}; },
      loadTextRouting: async function () {},
      persistItems: async function () { return persistResult; },
      getLoadCalls: function () { return loadCalls; },
    };
    return ctx;
  }
  const field = { key: 'models.llm_display_name', label: 'Название модели' };
  const block = { id: 'direct_main', title: 'Основная модель', fields: [field] };
  const failCtx = saveCtx({ state: 'error', saved: [], skipped: [],
    failed: [{ key: 'models.llm_display_name', reason: 'http_503' }] });
  await methods.saveBlock.call(failCtx, block);
  assert.strictEqual(failCtx.getLoadCalls(), 0,
    'failed role save must not reload config and wipe drafts');
  assert.strictEqual(failCtx.blockDrafts['models.llm_display_name'], 'Несохранённая правка',
    'failed role save preserves the current draft');
  assert.ok(failCtx.blockSaveError['direct_main'].indexOf('не сохранено') >= 0 &&
    failCtx.blockSaveError['direct_main'].indexOf('Сохранить') >= 0,
    'failed role save exposes inline error and retry hint');
  assert.ok(toasts.length && toasts[toasts.length - 1].kind === 'err',
    'failed role save still reports error toast');

  const okCtx = saveCtx({ state: 'saved', saved: ['models.llm_display_name'],
    skipped: [], failed: [] });
  await methods.saveBlock.call(okCtx, block);
  assert.strictEqual(okCtx.getLoadCalls(), 1,
    'successful role save reloads config');
  assert.strictEqual(okCtx.blockDrafts['models.llm_display_name'], undefined,
    'successful role save clears saved draft');
  assert.strictEqual(okCtx.blockSaveError['direct_main'], '',
    'successful role save clears inline error');
  console.log('R05-UX-SCREENS-OK');
})().catch(function (e) {
  console.error(e && e.stack || e);
  process.exit(1);
});
