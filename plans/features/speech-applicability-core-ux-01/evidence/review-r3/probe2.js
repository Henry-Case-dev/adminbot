'use strict';
/* Reviewer counterexample probe (r3) for SAC-REV-R2-F1 corrective.
   Scenarios: S1 locked load settles; S2 server 401 settles (no infinite loader);
   S3 double retry duplicate counts; S4 global area keeps scope global;
   S5 explicit owner scope choice preserved. Run: node probe2.js */
const path = require('path');
let captured = null;
global.Vue = { createApp: function (opts) { captured = opts; return { component(){}, provide(){}, use(){}, mount(){} }; } };
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null };
global.window.CogVisual = require(path.join(process.cwd(), 'web', 'static', 'cog-visual.js'));
global.document = { addEventListener(){}, getElementById(){return null;}, querySelector(){return null;}, querySelectorAll(){return [];}, createElement(){return {style:{},setAttribute(){},remove(){},focus(){}};}, body:{appendChild(){},removeChild(){}}, execCommand(){return true;} };
Object.defineProperty(global, 'navigator', { configurable: true, value: { clipboard: { writeText: async function(){ throw new Error('no'); } } } });
global.sessionStorage = { _s:{ 'adminbot.initData':'test-init' }, getItem(k){return this._s[k]||null;}, setItem(k,v){this._s[k]=String(v);}, removeItem(k){delete this._s[k];} };
global.history = { replaceState(){} };
global.Chart = function(){};
global.fetch = async function(){ throw new Error('no fetch'); };
global.localStorage = { _s:{}, getItem(k){ return Object.prototype.hasOwnProperty.call(this._s,k)?this._s[k]:null; }, setItem(k,v){this._s[k]=String(v);}, removeItem(k){delete this._s[k];} };
require(path.join(process.cwd(), 'web', 'app.js'));
const methods = captured.methods;
const CHAT_ID = -100500;
const tick = function(){ return new Promise(function (r) { setImmediate(r); }); };
const out = [];
function line(k, v) { out.push(k + '=' + JSON.stringify(v)); }

function setLS(obj) { global.localStorage._s = Object.assign({}, obj); }
function ok(data) { return { status: 200, ok: true, json: async function(){ return data; } }; }
function resp(status, data) { return { status: status, ok: status >= 200 && status < 300, json: async function(){ return data; } }; }

function makeCtx() {
  const ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) { if (typeof methods[k] === 'function') ctx[k] = methods[k]; });
  ctx.$nextTick = function () {};
  ctx.toast = function (m, t) { ctx._toasts = (ctx._toasts || []).concat([{ m: m, t: t }]); };
  ctx.hasInitData = function () { return true; };
  ctx.canViewTab = function () { return false; };
  ctx.hasPerm = function () { return true; };
  ctx.loadConfig = function(){}; ctx.loadKeyStatus = function(){}; ctx.loadAdmins = function(){};
  ctx.loadRoles = function(){}; ctx.loadChats = function(){}; ctx.loadLocalAdmins = function(){};
  ctx.loadOversight = function(){}; ctx.loadBudgetsAuto = function(){}; ctx.applyRoute = function(){};
  ctx.loadPersonaHealth = function(){};
  ctx._syncBgLayer = function(){};
  return ctx;
}

function recordingFetch(log, handler) {
  return async function (p, init) {
    const h = (init && init.headers) || {};
    log.push({ p: p, chat: h['X-Chat-Id'] || null });
    return handler(p, h);
  };
}

(async function () {
  // ── S1: locked load settles, context NOT marked ready ─────────────────
  {
    const ctx = makeCtx();
    ctx.chatCtxReady = false;
    ctx.lockAuth('нет контекста');
    ctx.setTab('speech');
    await tick(); await tick(); await tick();
    line('S1_speechLoading', ctx.speechLoading);
    line('S1_speechSectionLoading', ctx.speechSectionLoading);
    line('S1_personaLoading', ctx.personaLoading);
    line('S1_waiters', (ctx._chatCtxWaiters || []).length);
    line('S1_chatCtxReady', ctx.chatCtxReady);
    line('S1_speechError', ctx.speechError);
    line('S1_toasts', (ctx._toasts || []).length);
  }

  // ── S2: retry, server 401 on speech endpoints → settles, no storm ─────
  {
    const log = [];
    global.fetch = recordingFetch(log, function (p) {
      if (p === '/api/me') return ok({ user_id: 1 });
      if (p === '/api/access/me') return ok({ is_global_admin: true });
      if (p === '/api/access/chats') return ok([{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
      if (p === '/api/speech/overview' || p === '/api/persona'
          || p === '/api/persona/self-model' || p === '/api/speech/core') {
        return resp(401, { detail: 'invalid init data' });
      }
      return ok({});
    });
    setLS({ 'adminbot.active_chat_id': String(CHAT_ID) });
    const ctx = makeCtx();
    ctx.activeTab = 'speech';
    ctx.chatCtxReady = false;
    ctx.lockAuth('нет контекста');
    ctx.authLocked = false;
    ctx.retryInitData();
    await tick(); await tick(); await tick(); await tick(); await tick();
    const n1 = log.length;
    await tick(); await tick(); await tick(); await tick(); await tick(); await tick();
    line('S2_speechLoading', ctx.speechLoading);
    line('S2_speechSectionLoading', ctx.speechSectionLoading);
    line('S2_personaLoading', ctx.personaLoading);
    line('S2_speechError', ctx.speechError);
    line('S2_toasts', (ctx._toasts || []).length);
    line('S2_fetch_stable', log.length === n1);
    line('S2_paths', log.map(function (e) { return e.p + (e.chat ? '@chat' : ''); }));
  }
  // ── S3: two retries after success → duplicate request counts ──────────
  async function s3() {
    const log = [];
    global.fetch = recordingFetch(log, function (p) {
      if (p === '/api/me') return ok({ user_id: 1 });
      if (p === '/api/access/me') return ok({ is_global_admin: true, role_name: 'owner' });
      if (p === '/api/access/chats') return ok([{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
      if (p === '/api/speech/overview') return ok({ scope: 'chat', chat_id: CHAT_ID, sections: [] });
      if (p === '/api/persona') return ok({ scope: 'chat', chat_id: CHAT_ID, is_global: false, values: { name: 'ЧАТ' } });
      if (p === '/api/speech/core') return ok({ editions: {}, selection: { level: 'full' }, inheritance: 'chat', scope: 'chat' });
      return ok({});
    });
    setLS({ 'adminbot.active_chat_id': String(CHAT_ID) });
    const ctx = makeCtx();
    ctx.chatCtxReady = false;
    ctx.activeTab = 'speech';
    ctx.lockAuth('нет контекста');
    ctx.authLocked = false;
    ctx.retryInitData();
    await tick(); await tick(); await tick(); await tick();
    const afterFirst = log.map(function (e) { return e.p; });
    ctx.retryInitData();          // late Telegram `ready` / double click
    await tick(); await tick(); await tick(); await tick();
    const all = log.map(function (e) { return e.p; });
    const count = function (arr, p) { return arr.filter(function (x) { return x === p; }).length; };
    line('S3_first_retry', afterFirst);
    line('S3_all', all);
    line('S3_cnt_access_me', count(all, '/api/access/me'));
    line('S3_cnt_overview', count(all, '/api/speech/overview'));
    line('S3_cnt_persona', count(all, '/api/persona'));
    line('S3_cnt_core', count(all, '/api/speech/core'));
    line('S3_second_retry_new_requests', all.length - afterFirst.length);
  }

  // ── S4: global area (owner «Весь бот») keeps scope global, no X-Chat-Id ─
  async function s4() {
    const log = [];
    global.fetch = recordingFetch(log, function (p) {
      if (p === '/api/me') return ok({ user_id: 1 });
      if (p === '/api/access/me') return ok({ is_global_admin: true });
      if (p === '/api/access/chats') return ok([{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
      if (p === '/api/speech/overview') return ok({ scope: 'global', chat_id: null, sections: [] });
      if (p === '/api/persona') return ok({ scope: 'global', chat_id: null, is_global: true, values: { name: 'ГЛОБ' } });
      if (p === '/api/speech/core') return ok({ editions: {}, selection: { level: 'full' }, inheritance: '', scope: 'global' });
      return ok({});
    });
    setLS({});                    // no saved chat => «Весь бот»
    const ctx = makeCtx();
    ctx.activeTab = 'speech';
    ctx.chatCtxReady = false;
    ctx.lockAuth('нет контекста');
    ctx.authLocked = false;
    ctx.retryInitData();
    await tick(); await tick(); await tick(); await tick(); await tick();
    const ov = log.filter(function (e) { return e.p === '/api/speech/overview'; })[0];
    const pe = log.filter(function (e) { return e.p === '/api/persona'; })[0];
    line('S4_activeChatId', ctx.activeChatId);
    line('S4_overview_chat_header', ov && ov.chat);
    line('S4_persona_chat_header', pe && pe.chat);
    line('S4_scope_core', ctx.speechScopeFor('core'));
    line('S4_scope_style', ctx.speechScopeFor('style'));
    line('S4_personaMeta_scope', ctx.personaMeta && ctx.personaMeta.scope);
  }

  // ── S5: explicit owner choice (touched) is not overwritten by retry ────
  async function s5() {
    const log = [];
    global.fetch = recordingFetch(log, function (p) {
      if (p === '/api/me') return ok({ user_id: 1 });
      if (p === '/api/access/me') return ok({ is_global_admin: false });
      if (p === '/api/access/chats') return ok([{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
      if (p === '/api/speech/overview') return ok({ scope: 'chat', chat_id: CHAT_ID, sections: [] });
      if (p === '/api/persona') return ok({ scope: 'chat', chat_id: CHAT_ID, is_global: false, values: { name: 'ЧАТ' } });
      if (p === '/api/speech/core') return ok({ editions: {}, selection: { level: 'full' }, inheritance: 'chat', scope: 'chat' });
      return ok({});
    });
    setLS({ 'adminbot.active_chat_id': String(CHAT_ID) });
    const ctx = makeCtx();
    ctx.activeTab = 'speech';
    ctx.chatCtxReady = false;
    ctx.speechScope = { core: 'global', style: 'global' };
    ctx.speechScopeTouched = { core: true, style: true };
    ctx.lockAuth('нет контекста');
    ctx.authLocked = false;
    ctx.retryInitData();
    await tick(); await tick(); await tick(); await tick(); await tick();
    line('S5_scope_core_after', ctx.speechScopeFor('core'));
    line('S5_scope_style_after', ctx.speechScopeFor('style'));
    line('S5_touched', ctx.speechScopeTouched);
    line('S5_core_chat_header', (log.filter(function(e){return e.p==='/api/speech/core';})[0] || {}).chat);
  }

  await s3(); await s4(); await s5();
  console.log(out.join('\n')); process.exit(0);
})().catch(function (e) { console.error(e && e.stack || e); process.exit(1); });

