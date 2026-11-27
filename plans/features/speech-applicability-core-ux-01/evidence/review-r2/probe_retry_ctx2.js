'use strict';
/* Reviewer counterexample probe #2 (faithful network timing):
   late-Telegram-context -> retryInitData() starts loadAccessCtx() and then
   synchronously setTab() (which starts the speech loader). api() is a
   controllable deferred, so we can reproduce realistic latency:
   access/me and speech/core are in flight together; access/me comes back
   first, core comes back before access/chats. */
const path = require('path');
const assert = require('assert');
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
const pending = {};
const order = [];
function deferred(pathname, value) {
  let resolve;
  const p = new Promise(function (r) { resolve = r; });
  pending[pathname] = { resolve: function () { order.push(pathname); resolve(value); } };
  return p;
}
function makeCtx() {
  const ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) { if (typeof methods[k] === 'function') ctx[k] = methods[k]; });
  ctx.$nextTick = function(){};
  ctx.toast = function(){};
  ctx.api = function (p) {
    if (p === '/api/access/me') return deferred(p, { is_global_admin: true });
    if (p === '/api/access/chats') return deferred(p, [{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
    if (p === '/api/speech/core') return deferred(p, { scope:'chat', chat_id:CHAT_ID, inheritance:'chat', can_edit:true, block_ids:{full:'f',compact:'c'}, selection:{level:'compact',reason:'owner_setting'}, editions:{full:{text:'F'},compact:{text:'C'}}, permanent_note:'' });
    return Promise.resolve({});
  };
  ctx.hasInitData = function(){ return true; };
  ctx.loadMe = async function(){ this.me = { user_id: 1 }; };
  ctx.setTab = function(){ ctx._loadSpeechCore(); };
  ctx.canViewTab = function(){ return false; };
  ctx.hasPerm = function(){ return false; };
  return ctx;
}
const tick = function(){ return new Promise(function (r) { setImmediate(r); }); };
(async function () {
  const ctx = makeCtx();
  ctx.chatCtxReady = false;
  ctx.lockAuth('нет контекста');
  ctx.authLocked = false;
  ctx.retryInitData();
  await tick(); // retryInitData .then -> loadAccessCtx starts, setTab starts Core loader
  const stateAfterStart = { activeChatId: ctx.activeChatId, sent: Object.keys(pending).slice() };
  pending['/api/access/me'].resolve();
  await tick();
  // core response arrives before access/chats
  pending['/api/speech/core'].resolve();
  await tick();
  const scopeAtCore = ctx.speechScopeFor('core');
  const chatIdAtCore = ctx.activeChatId;
  pending['/api/access/chats'].resolve();
  await tick();
  await tick();
  console.log('SENT_BEFORE_CTX=' + JSON.stringify(stateAfterStart.sent));
  console.log('ORDER=' + JSON.stringify(order));
  console.log('activeChatId when core applied=' + chatIdAtCore);
  console.log('activeChatId final=' + ctx.activeChatId);
  console.log('speechScope.core right after core load=' + scopeAtCore);
  console.log('speechScope.core final=' + ctx.speechScopeFor('core'));
  const idxCore = order.indexOf('/api/speech/core');
  const idxChats = order.indexOf('/api/access/chats');
  const bad = idxCore >= 0 && idxCore < idxChats;
  console.log('PROBE=' + (bad ? 'CORE_REQUESTED_BEFORE_CHAT_CTX' : 'OK'));
  process.exit(bad ? 2 : 0);
})().catch(function (e) { console.error(e && e.stack || e); process.exit(1); });
