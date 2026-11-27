'use strict';
/* Probe #4: late-auth retry path with a prior locked navigation to «Личность».
   Logs EVERY api() call and the scope state visible after loadAccessCtx. */
const path = require('path');
let captured = null;
global.Vue = { createApp: function (opts) { captured = opts; return { component(){}, provide(){}, use(){}, mount(){} }; } };
global.window = { location: { hash: '' }, addEventListener() {}, Telegram: null };
global.window.CogVisual = require(path.join(process.cwd(), 'web', 'static', 'cog-visual.js'));
global.document = { addEventListener(){}, getElementById(){return null;}, querySelector(){return null;}, querySelectorAll(){return [];}, createElement(){return {style:{},setAttribute(){},remove(){},focus(){}};}, body:{appendChild(){},removeChild(){}}, execCommand(){return true;} };
Object.defineProperty(global, 'navigator', { configurable: true, value: { clipboard: { writeText: async function(){ throw new Error('no'); } } } });
global.sessionStorage = { _s:{}, getItem(k){return this._s[k]||null;}, setItem(k,v){this._s[k]=String(v);}, removeItem(k){delete this._s[k];} };
global.history = { replaceState(){} };
global.Chart = function(){};
global.fetch = async function(){ throw new Error('no fetch'); };
const CHAT_ID = -100500;
global.localStorage = { _s: { 'adminbot.active_chat_id': String(CHAT_ID) }, getItem(k){ return Object.prototype.hasOwnProperty.call(this._s,k)?this._s[k]:null; }, setItem(k,v){this._s[k]=String(v);}, removeItem(k){delete this._s[k];} };
require(path.join(process.cwd(), 'web', 'app.js'));
const methods = captured.methods;
const order = [];
const pending = {};
function deferred(p, value) {
  let resolve; const pr = new Promise(function (r) { resolve = r; });
  order.push({ p: p, at: 'sent' });
  pending[p] = { promise: pr, resolve: function () { resolve(value); } };
  return pr;
}
function build() {
  const ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) { if (typeof methods[k] === 'function') ctx[k] = methods[k]; });
  ctx.$nextTick = function(){}; ctx.toast = function(){};
  ctx.api = function (p) {
    if (ctx.authLocked) { const e = new Error('401'); e.status = 401; order.push({p:p, at:'401'}); return Promise.reject(e); }
    if (p === '/api/access/me') return deferred(p, { is_global_admin: true });
    if (p === '/api/access/chats') return deferred(p, [{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
    if (p === '/api/speech/overview') return deferred(p, { scope: 'global', chat_id: null, sections: [] });
    if (p === '/api/persona') return deferred(p, { scope: 'global', chat_id: null, values: { name: 'ГЛОБАЛЬНОЕ ИМЯ' }, is_global: true });
    return Promise.resolve({});
  };
  ctx.hasInitData = function(){ return true; };
  ctx.loadMe = async function(){ this.me = { user_id: 1 }; };
  ctx.canViewTab = function(){ return false; }; ctx.hasPerm = function(){ return false; };
  ctx.loadChats = function(){}; ctx.loadAdmins = function(){}; ctx.loadRoles = function(){};
  ctx.loadLocalAdmins = function(){}; ctx.loadConfig = function(){}; ctx.loadKeyStatus = function(){};
  ctx.applyRoute = function(){};
  return ctx;
}
const tick = function(){ return new Promise(function (r) { setImmediate(r); }); };
(async function () {
  const ctx = build();
  ctx.chatCtxReady = false;
  ctx.lockAuth('нет контекста');
  // user opens «Личность» while the lock banner is shown (nav is outside main v-else)
  ctx.setTab('speech');
  await tick(); await tick();
  // «Попробовать снова»
  ctx.authLocked = false;
  ctx.retryInitData();
  await tick();
  const sentBeforeCtx = order.filter(function (e) { return e.at === 'sent'; }).map(function (e) { return e.p; });
  pending['/api/access/me'].resolve(); await tick();
  pending['/api/access/chats'].resolve(); await tick();
  if (pending['/api/speech/overview']) pending['/api/speech/overview'].resolve();
  if (pending['/api/persona']) pending['/api/persona'].resolve();
  await tick(); await tick();
  console.log('SENT_BEFORE_ACCESS_CTX=' + JSON.stringify(sentBeforeCtx));
  console.log('FULL_ORDER=' + JSON.stringify(order));
  console.log('activeChatId=' + ctx.activeChatId);
  console.log('scope.core=' + ctx.speechScopeFor('core') + ' scope.style=' + ctx.speechScopeFor('style'));
  console.log('personaDraft.name=' + JSON.stringify(ctx.personaDraft && ctx.personaDraft.name));
  console.log('personaMeta.scope=' + JSON.stringify(ctx.personaMeta && ctx.personaMeta.scope));
  const bad = sentBeforeCtx.indexOf('/api/speech/overview') >= 0 || sentBeforeCtx.indexOf('/api/persona') >= 0;
  console.log('PROBE=' + (bad ? 'SPEECH_PERSONA_BEFORE_ACCESS_CTX' : 'OK'));
})().catch(function (e) { console.error(e && e.stack || e); process.exit(1); });

