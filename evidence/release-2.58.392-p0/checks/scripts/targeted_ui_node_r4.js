'use strict';
/* Targeted r3 checks (candidate 915f5d29a) against web/app.js in Node.
 * Verifies secret-field mask input semantics, connection fingerprint/result
 * clearing, human admin_connection messages and modelTask dirty/check logic.
 * Writes JSON report and exits 1 if any check fails.
 */
const fs = require('fs');
const path = require('path');
const ROOT = process.env.CAND_ROOT || '/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0';
let captured = null;
global.__components = {};
global.Vue = {
  createApp: function (o) {
    captured = o;
    return { component(n, c) { global.__components[n] = c; },
             provide() {}, use() {}, mount() {} };
  },
};
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null,
                  confirm: function () { return true; } };
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() { return { style: {}, setAttribute() {}, remove() {}, focus() {} }; },
  body: { appendChild() {}, removeChild() {} },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
global.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
if (!captured) throw new Error('Vue.createApp was not called');
const methods = captured.methods;
const comp = global.__components['secret-field'];
if (!comp) throw new Error('secret-field component missing');

const checks = [];
const failures = [];
function check(name, cond, detail) {
  const ok = !!cond;
  checks.push({ name: name, passed: ok, detail: detail });
  if (!ok) {
    failures.push(name);
    console.log('FAIL', name, JSON.stringify(detail));
  } else {
    console.log('ok  ', name);
  }
  return ok;
}
function makeSecretCtx(last4) {
  const emitted = [];
  const c = Object.assign({}, comp.methods, {
    configured: true, last4: last4, draft: '', reveal: false, disabled: false,
    $emit: function (ev, v) {
      emitted.push(v);
      if (ev === 'update:draft') {
        this.draft = v;
        if (!v) this.reveal = false;
      }
    },
  });
  Object.defineProperty(c, 'maskText', {
    get: function () { return comp.computed.maskText.call(this); } });
  Object.defineProperty(c, 'hasNewValue', {
    get: function () { return comp.computed.hasNewValue.call(this); } });
  Object.defineProperty(c, 'displayValue', {
    get: function () { return comp.computed.displayValue.call(this); } });
  Object.defineProperty(c, 'inputType', {
    get: function () { return comp.computed.inputType.call(this); } });
  Object.defineProperty(c, 'canReveal', {
    get: function () { return comp.computed.canReveal.call(this); } });
  c._emitted = emitted;
  return c;
}
function netError() {
  return { name: 'ApiError', status: 0, message: 'network' };
}
function rawKeyPresent(obj, secret, skipKeys) {
  const skip = skipKeys || {};
  const seen = new Set();
  function walk(v, pathStr) {
    if (v == null) return false;
    if (typeof v === 'string') return v.indexOf(secret) >= 0;
    if (typeof v !== 'object') return false;
    if (seen.has(v)) return false;
    seen.add(v);
    if (Array.isArray(v)) {
      return v.some(function (x, i) {
        return walk(x, pathStr + '[' + i + ']');
      });
    }
    return Object.keys(v).some(function (k) {
      if (skip[pathStr + '.' + k] || skip[k]) return false;
      return walk(v[k], pathStr + '.' + k);
    });
  }
  return walk(obj, 'ctx');
}

(async function main() {
  const mask = '\u2022'.repeat(8) + '1111';

  // ── 1. secret-field mask semantics ─────────────────────────────────────
  {
    const ctx = makeSecretCtx('1111');
    check('mask field renders mask inside input as text',
          ctx.maskText === mask && ctx.displayValue === mask
          && ctx.inputType === 'text' && ctx.hasNewValue === false
          && ctx.canReveal === false,
          {mask: ctx.maskText, display: ctx.displayValue,
           inputType: ctx.inputType});

    // Typing inside mask: beforeinput replaces the entire mask with the
    // exact typed value, preserving the 1111 suffix collision and case.
    const el = { value: mask, setSelectionRange(a, b) { this.sel = [a, b]; } };
    let prevented = false;
    comp.methods.onBeforeInput.call(ctx, {
      target: el, inputType: 'insertText', data: 'sk-NEW-1111',
      preventDefault() { prevented = true; },
    });
    check('beforeinput insertText sk-NEW-1111 replaces mask exactly',
          prevented && el.value === 'sk-NEW-1111'
          && ctx._emitted.pop() === 'sk-NEW-1111',
          {prevented: prevented, value: el.value});

    // Real paste of sk-PASTE-1111 over the mask (including selected tail).
    const ctx2 = makeSecretCtx('1111');
    const el2 = { value: mask };
    let pastePrevented = false;
    comp.methods.onPaste.call(ctx2, {
      target: el2,
      clipboardData: { getData() { return 'sk-PASTE-1111'; } },
      preventDefault() { pastePrevented = true; },
    });
    check('paste sk-PASTE-1111 over mask/selection replaces mask exactly',
          pastePrevented && el2.value === 'sk-PASTE-1111'
          && ctx2._emitted.pop() === 'sk-PASTE-1111',
          {prevented: pastePrevented, value: el2.value});

    // Fallback InputEvent path: exact key accepted, composite with a mask
    // residue is rejected, mask-only input is empty.
    const ctx3 = makeSecretCtx('1111');
    comp.methods.onInput.call(ctx3, { target: { value: 'sk-PASTE-1111' } });
    const direct = ctx3._emitted.pop();
    comp.methods.onInput.call(ctx3, {
      target: { value: '\u2022\u2022\u2022\u2022sk-NEW-1111\u2022\u2022\u2022\u2022' },
    });
    const composite = ctx3._emitted.pop();
    comp.methods.onInput.call(ctx3, { target: { value: mask } });
    const maskOnly = ctx3._emitted.pop();
    check('input fallback accepts exact key, rejects mask composite, mask-only empty',
          direct === 'sk-PASTE-1111' && composite === ''
          && maskOnly === '',
          {direct: direct, composite: composite, maskOnly: maskOnly});

    // Backspace/Delete inside mask: prevented, mask preserved, no draft.
    const ctx4 = makeSecretCtx('1111');
    const el4 = { value: mask };
    for (const inputType of ['deleteContentBackward', 'deleteContentForward',
                             'deleteWordBackward']) {
      let pv = false;
      comp.methods.onBeforeInput.call(ctx4, {
        target: el4, inputType: inputType,
        preventDefault() { pv = true; },
      });
      check('mask ' + inputType + ' prevented and keeps mask',
            pv && el4.value === mask && ctx4._emitted.length === 0,
            {prevented: pv, value: el4.value});
    }
    // Clearing input with delete input event keeps draft empty.
    comp.methods.onInput.call(ctx4, {
      target: { value: mask }, inputType: 'deleteContentBackward',
    });
    check('mask input delete event emits empty draft and restores mask',
          ctx4._emitted.pop() === '',
          {emitted: ctx4._emitted.slice()});

    // Clearing new value restores mask; blur restores mask; reveal only new.
    const ctx5 = makeSecretCtx('1111');
    ctx5.draft = 'sk-new';
    comp.methods.onInput.call(ctx5, { target: { value: '' } });
    check('clearing new key emits empty draft; mask returns',
          ctx5._emitted.pop() === '' && ctx5.hasNewValue === false
          && ctx5.displayValue === mask && ctx5.inputType === 'text'
          && ctx5.canReveal === false,
          {hasNew: ctx5.hasNewValue, display: ctx5.displayValue,
           inputType: ctx5.inputType});
    ctx5.reveal = true;
    const el5 = { value: '' };
    comp.methods.onBlur.call(ctx5, { target: el5 });
    check('blur restores mask display when draft is empty',
          el5.value === mask, {value: el5.value});
    ctx5.reveal = false;
    ctx5.draft = 'sk-new';
    check('new value is password and eye is available; mask reveal forbidden',
          ctx5.inputType === 'password' && ctx5.canReveal === true,
          {inputType: ctx5.inputType, canReveal: ctx5.canReveal});

    // Handlers are pure emits: no api/persistItems methods invoked.
    let apiCalls = 0;
    const ctx6 = makeSecretCtx('1111');
    ctx6.api = function () { apiCalls++; };
    ctx6.persistItems = function () { apiCalls++; };
    comp.methods.onInput.call(ctx6, { target: { value: 'sk-x-1111' } });
    comp.methods.onPaste.call(ctx6, {
      target: { value: mask },
      clipboardData: { getData() { return 'sk-y-1111'; } },
      preventDefault() {},
    });
    check('secret-field handlers never call persistItems/api themselves',
          apiCalls === 0, {apiCalls: apiCalls});
  }

  // ── 2. connectionFingerprintOf / testConnectionDraft / result clearing ──
  {
    const secret = 'sk-Con-Secret-7777';
    const conn = { id: 'c1', name: 'N', provider: 'custom',
      base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
      has_key: true, key_last4: '1234' };
    const draft = Object.assign({}, conn, { api_key: secret });
    async function fpOf(apiKey) {
      const f = Object.assign({}, methods, {
        connectionDraft: Object.assign({}, conn, { api_key: apiKey }),
        connectionEditingId: 'c1', connectionTesting: false,
        connectionSaving: false, connectionFieldErrors: {},
        connectionError: '', blockResults: {}, blockTestMeta: {},
        api: async function () {
          return { ok: true, http_status: 200, latency_ms: 12,
                   error_category: '', checked_at: '2026-12-25T07:00:00Z' };
        },
      });
      await methods.testConnectionDraft.call(f);
      return f;
    }
    const secretFresh = await fpOf(secret);
    const fp = secretFresh.connectionTestFingerprint;
    const otherFresh = await fpOf('sk-Con-Secret-7778');
    const savedFresh = await fpOf('');
    check('connectionFingerprintOf has no raw key, includes digest/presence',
          fp.indexOf(secret) === -1
          && fp.indexOf('"api_key_present":true') >= 0
          && savedFresh.connectionTestFingerprint.indexOf(
            '"api_key_present":false') >= 0
          && fp !== otherFresh.connectionTestFingerprint
          && fp !== savedFresh.connectionTestFingerprint,
          {fingerprint: fp,
           other: otherFresh.connectionTestFingerprint,
           saved: savedFresh.connectionTestFingerprint});
    check('connectionFingerprintOf raw key absent from reactive result storage',
          !rawKeyPresent(secretFresh, secret,
                         {connectionDraft: true, 'ctx.connectionDraft': true}),
          null);

    let presetCalls = 0;
    const ctx = Object.assign({}, methods, {
      connectionDraft: Object.assign({}, draft),
      connectionEditingId: 'c1', connectionTesting: false,
      connectionSaving: false, connectionFieldErrors: {}, connectionError: '',
      blockResults: {}, blockTestMeta: {},
      api: async function () {
        presetCalls++;
        return { ok: true, http_status: 200, latency_ms: 12,
                 error_category: '', checked_at: '2026-12-25T07:00:00Z' };
      },
    });
    await methods.testConnectionDraft.call(ctx);
    const reactiveSnapshot = {
      fn: ctx.connectionTestFingerprint,
      result: ctx.connectionTestResult,
      blockResults: ctx.blockResults,
      blockTestMeta: ctx.blockTestMeta,
    };
    check('testConnectionDraft stores no raw api_key in reactive/saved state',
          presetCalls === 1
          && !rawKeyPresent(reactiveSnapshot, secret)
          && ctx.connectionTestFingerprint.indexOf(secret) === -1,
          {calls: presetCalls, snapshot: reactiveSnapshot});

    // Cancel editor clears connection:c1 results and draft key.
    ctx.connectionEditorOpen = true;
    ctx.connectionDraft.api_key = secret;
    ctx.connectionReturnFocus = null;
    methods.closeConnectionEditor.call(ctx);
    check('cancel connection editor clears draft, result, blockResults/meta',
          ctx.connectionEditorOpen === false && ctx.connectionDraft === null
          && !ctx.blockResults['connection:c1']
          && !ctx.blockTestMeta['connection:c1'],
          {blockResults: ctx.blockResults, blockTestMeta: ctx.blockTestMeta});

    // Save without a matching tested result clears stale connection result,
    // clears raw key from reactive state, and keeps no raw key in snapshot.
    const snap = {
      connections: [{ id: 'c1', name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat',
        has_key: true, key_last4: '7777' }],
      text_routing: null, text_tasks: [],
    };
    const sctx = Object.assign({}, methods, {
      connectionEditorOpen: true, connectionEditingId: 'c1',
      connectionDraft: Object.assign({}, draft),
      connectionDraftBase: { name: 'N', provider: 'custom',
        base_url: 'https://a.example/v1', model: 'm1', purpose: 'chat' },
      connectionSaving: false, connectionTesting: false,
      connectionError: '', connectionFieldErrors: {},
      connectionTestResult: null, connectionTestFingerprint: '',
      modelConnections: [],
      blockResults: { 'connection:c1': { ok: true, text: 'OLD',
        fingerprint: 'old-fp' } },
      blockTestMeta: { 'connection:c1': { ok: true, fingerprint: 'old-fp' } },
      toast: function () {},
      api: async function () { return snap; },
      applyRoutingMutation: async function (data) {
        this.modelConnections = data.connections || [];
      },
    });
    await methods.saveConnection.call(sctx);
    check('save connection without transfer clears old result/meta and raw draft key',
          sctx.connectionDraft.api_key === ''
          && !sctx.blockResults['connection:c1']
          && !sctx.blockTestMeta['connection:c1'],
          {draftKey: sctx.connectionDraft.api_key,
           blockResults: sctx.blockResults, blockTestMeta: sctx.blockTestMeta});

    // Revoke key (confirm accepted) clears connection result and holds no key.
    const rctx = Object.assign({}, methods, {
      connectionEditingId: 'c1', connectionSaving: false,
      connectionTesting: false, connectionDraft: { api_key: secret },
      connectionError: '', connectionFieldErrors: {},
      connectionTestResult: { ok: true }, connectionTestFingerprint: 'fp',
      blockResults: { 'connection:c1': { ok: true, fingerprint: 'fp' } },
      blockTestMeta: { 'connection:c1': { ok: true, fingerprint: 'fp' } },
      toast: function () {},
      api: async function () { return snap; },
      applyRoutingMutation: async function (data) {
        this.modelConnections = data.connections || [];
      },
    });
    global.window.confirm = function () { return true; };
    await methods.revokeConnectionKey.call(rctx);
    check('revoke connection key clears result/meta and raw draft key',
          rctx.connectionDraft.api_key === ''
          && !rctx.blockResults['connection:c1']
          && !rctx.blockTestMeta['connection:c1'],
          {blockResults: rctx.blockResults});

    // Delete connection clears result/meta.
    const dctx = Object.assign({}, methods, {
      connectionSaving: false, connectionEditorOpen: false,
      blockResults: { 'connection:c1': { ok: true, fingerprint: 'fp' } },
      blockTestMeta: { 'connection:c1': { ok: true, fingerprint: 'fp' } },
      toast: function () {},
      api: async function () { return snap; },
      applyRoutingMutation: async function (data) {
        this.modelConnections = data.connections || [];
      },
    });
    await methods.deleteConnection.call(dctx, conn);
    check('delete connection clears result/meta',
          !dctx.blockResults['connection:c1']
          && !dctx.blockTestMeta['connection:c1'],
          {blockResults: dctx.blockResults});

    // saveConnection network error: human admin connection text, no 'network',
    // draft preserved.
    const nctx = Object.assign({}, methods, {
      connectionDraft: Object.assign({}, draft),
      connectionEditingId: null, connectionSaving: false,
      connectionTesting: false, connectionError: '', connectionFieldErrors: {},
      toast: function () {},
      api: async function () { throw netError(); },
    });
    await methods.saveConnection.call(nctx);
    check('saveConnection network error is human admin_connection, draft kept',
          nctx.connectionError.indexOf('Не удалось связаться с админкой') >= 0
          && nctx.connectionError.indexOf('network') === -1
          && nctx.connectionDraft.api_key === secret,
          {error: nctx.connectionError});
  }

  // ── 3. modelTask dirty / check invalidation ────────────────────────────
  {
    const task = { id: 'task.own', source: 'own', role: 'answers',
      assignment: { mode: 'own', primary: 'answers.primary', reserve: '' } };
    const ctx = Object.assign({}, methods, {
      modelTaskId: 'task.own', textTasks: [task],
      modelTaskEditorTask: task,
      modelTaskDraft: { mode: 'own', primary: 'answers.primary',
        reserve: '', base_url: '', model: '', display_name: '', secret: '' },
      modelTaskDirty: false, modelTaskCheck: null, modelTaskError: '',
    });
    methods.modelTaskDraftChanged.call(ctx);
    check('modelTask unchanged draft is not dirty', ctx.modelTaskDirty === false,
          {dirty: ctx.modelTaskDirty});
    // Use a new draft draft B and obtain a check result for it.
    ctx.modelTaskDraft.primary = 'connection:c1';
    methods.modelTaskDraftChanged.call(ctx);
    ctx.modelTaskCheck = { ok: true, text: 'OK B', error_category: '',
                           checked_saved: false };
    ctx.modelTaskDraft.primary = 'answers.primary';
    methods.modelTaskDraftChanged.call(ctx);
    const st = methods.modelTaskStatus.call(ctx);
    check('reverting dirty draft to saved clears stale modelTaskCheck/status',
          ctx.modelTaskDirty === false && ctx.modelTaskCheck === null
          && st.state !== 'available',
          {dirty: ctx.modelTaskDirty, check: ctx.modelTaskCheck, status: st});

    // Legacy task: secret mask is not dirty, new secret and clearing work;
    // check result on dirty draft must be cleared on any real value change.
    const legacy = { id: 'task.legacy', source: 'legacy', role: 'answers',
      legacy: { base_url: 'https://a.example/v1', model: 'm1',
                display_name: 'Old' } };
    const lctx = Object.assign({}, methods, {
      modelTaskId: 'task.legacy', textTasks: [legacy],
      modelTaskEditorTask: legacy,
      modelTaskDraft: { mode: 'own', primary: '', reserve: '',
        base_url: 'https://a.example/v1', model: 'm1',
        display_name: 'Old', secret: '' },
      modelTaskDirty: false, modelTaskCheck: null, modelTaskError: '',
    });
    methods.modelTaskDraftChanged.call(lctx);
    lctx.modelTaskDraft.model = 'm2';
    methods.modelTaskDraftChanged.call(lctx);
    lctx.modelTaskCheck = { ok: true, text: 'OK m2', error_category: '',
                            checked_saved: false };
    lctx.modelTaskDraft.model = 'm1';
    methods.modelTaskDraftChanged.call(lctx);
    const lst = methods.modelTaskStatus.call(lctx);
    check('legacy modelTask revert clears stale check/status',
          lctx.modelTaskDirty === false && lctx.modelTaskCheck === null
          && lst.state !== 'available',
          {dirty: lctx.modelTaskDirty, check: lctx.modelTaskCheck,
           status: lst});
    lctx.modelTaskDraft.secret = '\u2022'.repeat(8) + '1111';
    methods.modelTaskDraftChanged.call(lctx);
    check('legacy secret mask is not dirty', lctx.modelTaskDirty === false,
          {dirty: lctx.modelTaskDirty});
    lctx.modelTaskDraft.secret = 'sk-new-1111';
    methods.modelTaskDraftChanged.call(lctx);
    check('legacy new secret is dirty', lctx.modelTaskDirty === true,
          {dirty: lctx.modelTaskDirty});
    check('legacy modelTaskPayload strips mask and sends exact new secret',
          (function () {
            lctx.modelTaskCheck = { ok: true, text: 'OK' };
            lctx.modelTaskDraft.secret = '\u2022'.repeat(8) + '1111';
            const p1 = methods.modelTaskPayload.call(lctx);
            lctx.modelTaskDraft.secret = 'sk-exact-1111';
            const p2 = methods.modelTaskPayload.call(lctx);
            return p1.secret === '' && p2.secret === 'sk-exact-1111';
          })(), null);

    // testModelTask network error category/text & status.
    const ownTask = { id: 'task.own', source: 'own', role: 'answers',
      assignment: { mode: 'own', primary: 'connection:c1', reserve: '' },
      supports_reserve: false };
    const tctx = Object.assign({}, methods, {
      modelTaskId: 'task.own', textTasks: [ownTask],
      modelTaskEditorTask: ownTask,
      modelTaskDraft: { mode: 'own', primary: 'connection:c1', reserve: '',
        base_url: '', model: '', display_name: '', secret: '' },
      modelTaskDirty: false, modelTaskTesting: false,
      modelTaskSaving: false, modelTaskCheck: null, modelTaskError: '',
      api: async function () { throw netError(); },
    });
    await methods.testModelTask.call(tctx);
    const chk = tctx.modelTaskCheck;
    const tst = methods.modelTaskStatus.call(tctx);
    check('testModelTask network error -> admin_connection human status',
          chk && chk.ok === false && chk.error_category === 'admin_connection'
          && chk.text.indexOf('Не удалось связаться с админкой') >= 0
          && tst.text === 'Нет связи с админкой',
          {check: chk, status: tst});
  }

  // ── 4. model-picker and saveBlock network / error messages ─────────────
  {
    const mp = global.__components['model-picker'];
    const mctx = Object.assign({}, mp.methods, {
      baseUrl: 'https://api.example/v1', apiKey: '', block: 'direct_main',
      provider: '', purpose: 'chat', loading: false, loaded: false,
      open: false, models: [], filter: '', errorMessage: '',
      root: { api: async function () { throw netError(); } },
      $emit: function () {}, $nextTick: function (fn) { fn(); },
      $refs: {},
    });
    await mp.methods.loadModels.call(mctx);
    check('model-picker network error is human admin_connection, not raw network',
          mctx.errorMessage.indexOf('Не удалось связаться с админкой') >= 0
          && mctx.errorMessage.indexOf('network') === -1,
          {errorMessage: mctx.errorMessage});

    // model-picker never sends mask as api_key.
    const calls = [];
    const maskCtx = Object.assign({}, mp.methods, {
      baseUrl: 'https://api.example/v1',
      apiKey: '\u2022'.repeat(8) + '1111',
      block: 'direct_main', provider: '', purpose: 'chat', loading: false,
      loaded: false, open: false, models: [], filter: '', errorMessage: '',
      root: { api: async function (u, o) {
        calls.push(o);
        return { ok: true, models: ['m1'] };
      } },
      $emit: function () {}, $nextTick: function (fn) { fn(); },
      $refs: {},
    });
    await mp.methods.loadModels.call(maskCtx);
    const body = JSON.parse(calls[0].body);
    check('model-picker sends mask as empty api_key',
          body.api_key === '' && JSON.stringify(body).indexOf('\u2022') === -1,
          {body: body});

    // saveBlock / persistItems / deleteKeyItem network errors human.
    const block = { id: 'direct_main', title: 'Основная', fields: [
      { key: 'models.llm_model_name', role: 'model' }] };
    const saveCtx = Object.assign({}, methods, {
      blockDrafts: { 'models.llm_model_name': 'm2' },
      blockSaving: {}, blockSaveError: {}, blockFieldErrors: {},
      configItems: [{ key: 'models.llm_model_name', per_chat: false }],
      toast: function () {},
      persistItems: async function () { throw netError(); },
    });
    await methods.saveBlock.call(saveCtx, block);
    check('saveBlock network error human, draft preserved',
          saveCtx.blockSaveError.direct_main.indexOf(
            'Не удалось связаться с админкой') >= 0
          && saveCtx.blockSaveError.direct_main.indexOf('network') === -1
          && saveCtx.blockDrafts['models.llm_model_name'] === 'm2',
          {err: saveCtx.blockSaveError.direct_main});
    const dToasts = [];
    const dctx = Object.assign({}, methods, {
      keyDrafts: {}, blockDrafts: {}, configItems: [
        { key: 'keys.llm_api_key', title: 'Ключ LLM', secret: true }],
      _findConfigItem: methods._findConfigItem,
      toast: function (m, k) { dToasts.push([m, k]); },
      api: async function () { throw netError(); },
    });
    global.window.confirm = function () { return true; };
    const removed = await methods.deleteKeyItem.call(dctx, 'keys.llm_api_key');
    check('deleteKeyItem network error human, returns false',
          removed === false && dToasts.length > 0
          && dToasts[dToasts.length - 1][0].indexOf(
            'Не удалось связаться с админкой') >= 0
          && dToasts[dToasts.length - 1][0].indexOf('network') === -1,
          {removed: removed, toasts: dToasts});
  }

  const report = {
    candidate: '915f5d29a378f540cf2ba4b6ac5f4102e52dc05c',
    checks: checks, failures: failures, total: checks.length,
    failed: failures.length,
  };
  const out = process.env.OUT_JSON ||
    '/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0/evidence/release-2.58.392-p0/checks/targeted-ui-node.json';
  fs.writeFileSync(out, JSON.stringify(report, null, 2));
  console.log('TOTAL', checks.length, 'FAILURES', failures.length);
  process.exit(failures.length ? 1 : 0);
})().catch(function (e) {
  console.error(e);
  process.exit(2);
});
