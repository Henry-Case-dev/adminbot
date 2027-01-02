'use strict';
/* Independent r4 Node checks (candidate 915f5d29a) against web/app.js.
 * Focus: modelTask stale verification invalidation / late responses and
 * BYOK saveOwnKey/deleteOwnKey human network errors.
 */
const fs = require('fs');
const path = require('path');
const ROOT = process.env.CAND_ROOT ||
  '/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0';
let captured = null;
global.__components = {};
global.Vue = {
  createApp: function (o) {
    captured = o;
    return { component(n, c) { global.__components[n] = c; },
             provide() {}, use() {}, mount() {} };
  },
};
global.window = {
  location: { hash: '' }, addEventListener() {}, Telegram: null,
  confirm: function () { return true; },
};
global.document = {
  addEventListener() {}, getElementById() { return null; },
  createElement() {
    return { style: {}, setAttribute() {}, remove() {}, focus() {} };
  },
  body: { appendChild() {}, removeChild() {} },
};
Object.defineProperty(global, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async function () {} } },
});
global.sessionStorage = {
  getItem() { return null; }, setItem() {}, removeItem() {},
};
global.localStorage = {
  getItem() { return null; }, setItem() {}, removeItem() {},
};
global.history = { replaceState() {} };
global.Chart = function () {};
global.fetch = async function () { throw new Error('no fetch in test'); };

require(path.join(ROOT, 'web', 'app.js'));
if (!captured) throw new Error('Vue.createApp was not called');
const methods = captured.methods;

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

function netError() {
  return { name: 'ApiError', status: 0, message: 'network' };
}

function ownTask() {
  return {
    id: 'task.own', source: 'own', role: 'answers',
    assignment: { mode: 'own', primary: 'answers.primary', reserve: '' },
    supports_reserve: false,
  };
}

function legacyTask() {
  return {
    id: 'task.legacy', source: 'legacy', role: 'answers',
    legacy: { base_url: 'https://a.example/v1', model: 'm1',
              display_name: 'Old' },
  };
}

function makeTaskCtx(task) {
  const ctx = Object.assign({}, methods, {
    modelTaskId: task.id,
    textTasks: [task],
    modelTaskEditorTask: task,
    modelTaskDraft: task.legacy
      ? { mode: 'own', primary: '', reserve: '',
          base_url: task.legacy.base_url, model: task.legacy.model,
          display_name: task.legacy.display_name, secret: '' }
      : { mode: 'own',
          primary: (task.assignment && task.assignment.primary) || '',
          reserve: (task.assignment && task.assignment.reserve) || '',
          base_url: '', model: '', display_name: '', secret: '' },
    modelTaskDirty: false,
    modelTaskTesting: false,
    modelTaskSaving: false,
    modelTaskCheck: null,
    modelTaskRequest: null,
    modelTaskFingerprint: '',
    modelTaskError: '',
    $nextTick: function (fn) { fn(); },
  });
  // emulate openModelTaskEditor() initialization
  ctx.modelTaskFingerprint = ctx.modelTaskDraftFingerprint();
  return ctx;
}

(async function main() {
  // ── 1. own modelTask: probe B then revert to saved A clears stale OK ───
  {
    const ctx = makeTaskCtx(ownTask());
    methods.modelTaskDraftChanged.call(ctx);
    check('modelTask initial saved state is clean/unchecked',
          ctx.modelTaskDirty === false && ctx.modelTaskCheck === null
          && methods.modelTaskStatus.call(ctx).state === 'unchecked',
          {dirty: ctx.modelTaskDirty,
           status: methods.modelTaskStatus.call(ctx)});

    ctx.modelTaskDraft.primary = 'connection:c1';
    methods.modelTaskDraftChanged.call(ctx);
    check('modelTask real draft change is dirty',
          ctx.modelTaskDirty === true
          && methods.modelTaskStatus.call(ctx).state === 'changed',
          {dirty: ctx.modelTaskDirty,
           status: methods.modelTaskStatus.call(ctx)});

    ctx.api = async function () {
      return { ok: true, user_message: 'OK B', error_category: '' };
    };
    await ctx.testModelTask();
    check('modelTask probe of B shows available OK B',
          ctx.modelTaskCheck && ctx.modelTaskCheck.ok === true
          && ctx.modelTaskCheck.text === 'OK B'
          && methods.modelTaskStatus.call(ctx).state === 'available'
          && ctx.modelTaskTesting === false,
          {check: ctx.modelTaskCheck,
           status: methods.modelTaskStatus.call(ctx)});

    // unchanged event does not drop completed probe result
    methods.modelTaskDraftChanged.call(ctx);
    check('modelTask unchanged event keeps current probe result',
          ctx.modelTaskCheck && ctx.modelTaskCheck.ok === true,
          {check: ctx.modelTaskCheck});

    // revert to saved assignment A: result for B must not stay green
    ctx.modelTaskDraft.primary = 'answers.primary';
    methods.modelTaskDraftChanged.call(ctx);
    const st = methods.modelTaskStatus.call(ctx);
    check('revert modelTask B->A clears stale OK B (no green available)',
          ctx.modelTaskDirty === false && ctx.modelTaskCheck === null
          && st.state !== 'available' && st.text !== 'Доступна'
          && st.text !== 'OK B',
          {dirty: ctx.modelTaskDirty, check: ctx.modelTaskCheck,
           status: st});
  }

  // ── 2. legacy modelTask revert clears stale OK ─────────────────────────
  {
    const ctx = makeTaskCtx(legacyTask());
    methods.modelTaskDraftChanged.call(ctx);
    ctx.modelTaskDraft.model = 'm2';
    methods.modelTaskDraftChanged.call(ctx);
    ctx.api = async function () {
      return { ok: true, user_message: 'OK m2', error_category: '' };
    };
    await ctx.testModelTask();
    check('legacy modelTask probe of m2 shows available OK m2',
          ctx.modelTaskCheck && ctx.modelTaskCheck.ok === true
          && ctx.modelTaskCheck.text === 'OK m2'
          && methods.modelTaskStatus.call(ctx).state === 'available',
          {check: ctx.modelTaskCheck});
    ctx.modelTaskDraft.model = 'm1';
    methods.modelTaskDraftChanged.call(ctx);
    const lst = methods.modelTaskStatus.call(ctx);
    check('legacy modelTask revert m2->m1 clears stale check/status',
          ctx.modelTaskDirty === false && ctx.modelTaskCheck === null
          && lst.state !== 'available' && lst.text !== 'Доступна',
          {dirty: ctx.modelTaskDirty, check: ctx.modelTaskCheck,
           status: lst});
  }

  // ── 3. late response from superseded probe never sticks ────────────────
  {
    const ctx = makeTaskCtx(ownTask());
    methods.modelTaskDraftChanged.call(ctx);
    ctx.modelTaskDraft.primary = 'connection:c1';
    methods.modelTaskDraftChanged.call(ctx);

    let resolveOld;
    const oldPromise = new Promise(function (res) { resolveOld = res; });
    ctx.api = function () { return oldPromise; };
    const pOld = ctx.testModelTask();
    check('superseded probe starts in testing state',
          ctx.modelTaskTesting === true && ctx.modelTaskCheck === null,
          {testing: ctx.modelTaskTesting});

    // user changes draft C while B probe is in flight
    ctx.modelTaskDraft.primary = 'connection:c2';
    methods.modelTaskDraftChanged.call(ctx);
    check('draft change cancels in-flight modelTask probe state',
          ctx.modelTaskTesting === false && ctx.modelTaskCheck === null
          && ctx.modelTaskRequest === null,
          {testing: ctx.modelTaskTesting, req: ctx.modelTaskRequest});

    let resolveNew;
    const newPromise = new Promise(function (res) { resolveNew = res; });
    ctx.api = function () { return newPromise; };
    const pNew = ctx.testModelTask();
    check('new probe C is in testing state',
          ctx.modelTaskTesting === true && ctx.modelTaskCheck === null,
          {testing: ctx.modelTaskTesting});

    // old B probe resolves OK *after* C probe started -> must be ignored
    resolveOld({ ok: true, user_message: 'late OK B', error_category: '' });
    await pOld;
    check('late OK B response does not set check or stop C testing',
          ctx.modelTaskCheck === null && ctx.modelTaskTesting === true
          && ctx.modelTaskRequest !== null,
          {check: ctx.modelTaskCheck, testing: ctx.modelTaskTesting});

    // C probe resolves auth failure -> only C failure shown
    resolveNew({ ok: false, user_message: 'Провайдер отклонил API-ключ.',
                 error_category: 'auth' });
    await pNew;
    const cst = methods.modelTaskStatus.call(ctx);
    check('new failure C is shown; late OK B never reappears',
          ctx.modelTaskCheck && ctx.modelTaskCheck.ok === false
          && ctx.modelTaskCheck.error_category === 'auth'
          && cst.state === 'auth_error' && ctx.modelTaskTesting === false,
          {check: ctx.modelTaskCheck, status: cst});

    // pending probe superseded by revert to saved A
    ctx.modelTaskDraft.primary = 'connection:c3';
    methods.modelTaskDraftChanged.call(ctx);
    let resolveRevert;
    ctx.api = function () {
      return new Promise(function (res) { resolveRevert = res; });
    };
    const pRevert = ctx.testModelTask();
    ctx.modelTaskDraft.primary = 'answers.primary';
    methods.modelTaskDraftChanged.call(ctx);
    resolveRevert({ ok: true, user_message: 'late OK C', error_category: '' });
    await pRevert;
    const rst = methods.modelTaskStatus.call(ctx);
    check('pending probe superseded by revert to A ignored; status unchecked',
          ctx.modelTaskCheck === null && ctx.modelTaskTesting === false
          && ctx.modelTaskDirty === false && rst.state === 'unchecked',
          {check: ctx.modelTaskCheck, status: rst,
           dirty: ctx.modelTaskDirty});
  }

  // ── 4. fingerprint hides raw new secret and invalidates on secret change
  {
    const ctx = makeTaskCtx(legacyTask());
    methods.modelTaskDraftChanged.call(ctx);
    const secret = 'sk-R4-SYNTH-SECRET-5555';
    ctx.modelTaskDraft.secret = secret;
    methods.modelTaskDraftChanged.call(ctx);
    ctx.api = async function () {
      return { ok: true, user_message: 'OK secret', error_category: '' };
    };
    await ctx.testModelTask();
    check('legacy secret probe fingerprint contains no raw secret',
          ctx.modelTaskFingerprint.indexOf(secret) === -1
          && ctx.modelTaskCheck && ctx.modelTaskCheck.ok === true,
          {fingerprint: ctx.modelTaskFingerprint});
    ctx.modelTaskDraft.secret = 'sk-R4-SYNTH-OTHER-6666';
    methods.modelTaskDraftChanged.call(ctx);
    check('changing new secret invalidates previous probe result',
          ctx.modelTaskCheck === null,
          {check: ctx.modelTaskCheck});
  }

  // ── 5. BYOK saveOwnKey/deleteOwnKey network errors are human ───────────
  {
    for (const action of ['saveOwnKey', 'deleteOwnKey']) {
      const notices = [];
      const ctx = Object.assign({}, methods, {
        ownKeySaving: false,
        ownKeyDraft: 'new-byok-draft-key',
        ownKeyError: '',
        api: async function () { throw netError(); },
        toast: function (text) { notices.push(text); },
        loadKeyStatus: async function () {},
      });
      global.window.confirm = function () { return true; };
      await ctx[action]();
      check(action + ' network error is human admin_connection, no network',
            ctx.ownKeyError.indexOf('Не удалось связаться с админкой') >= 0
            && ctx.ownKeyError.indexOf('network') === -1
            && notices.length === 1
            && notices[0] === ctx.ownKeyError
            && notices[0].indexOf('network') === -1
            && ctx.ownKeySaving === false
            && ctx.ownKeyDraft === 'new-byok-draft-key',
            {action: action, error: ctx.ownKeyError, notices: notices,
             saving: ctx.ownKeySaving, draft: ctx.ownKeyDraft});
    }
    // mask value in BYOK save is refused locally, no api call, no raw mask toast
    const notices = [];
    let apiCalled = false;
    const mask = '\u2022'.repeat(8) + '5555';
    const mctx = Object.assign({}, methods, {
      ownKeySaving: false, ownKeyDraft: mask, ownKeyError: '',
      api: async function () { apiCalled = true; return {}; },
      toast: function (text) { notices.push(text); },
      loadKeyStatus: async function () {},
    });
    await mctx.saveOwnKey();
    check('saveOwnKey refuses secret mask locally without network',
          apiCalled === false
          && mctx.ownKeyError.indexOf('маску') >= 0
          && notices.length === 0,
          {apiCalled: apiCalled, error: mctx.ownKeyError});
  }

  const report = {
    candidate: '915f5d29a378f540cf2ba4b6ac5f4102e52dc05c',
    checks: checks, failures: failures, total: checks.length,
    failed: failures.length,
  };
  const out = process.env.OUT_JSON ||
    '/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-RELEASE-2027-01-02-7d94947277c7-d4e7e2d0/evidence/release-2.58.392-p0/checks/r4-properties-node.json';
  fs.writeFileSync(out, JSON.stringify(report, null, 2));
  console.log('TOTAL', checks.length, 'FAILURES', failures.length);
  process.exit(failures.length ? 1 : 0);
})().catch(function (e) {
  console.error(e);
  process.exit(2);
});
