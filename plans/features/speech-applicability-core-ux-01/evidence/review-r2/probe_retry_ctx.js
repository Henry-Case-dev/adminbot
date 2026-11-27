'use strict';
/* Reviewer independent counterexample (SAC-REV-R2 probe):
   late-Telegram-context path: mounted runs without initData -> lockAuth()
   releases the wait (chatCtxReady=true, loaders get 401). Then Telegram
   `ready` arrives -> retryInitData(): authLocked=false, loadMe succeeds,
   loadAccessCtx() starts (async), and setTab() is called synchronously.
   Question: does the speech loader still wait for loadAccessCtx here? */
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
const log = [];
function makeCtx() {
  const ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) { if (typeof methods[k] === 'function') ctx[k] = methods[k]; });
  ctx.$nextTick = function(){};
  ctx.toast = function(){};
  ctx.api = async function (p, o) {
    log.push({ path: p, options: o || {} });
    if (p === '/api/me') return { user_id: 1 };
    if (p === '/api/access/me') return { is_global_admin: true };
    if (p === '/api/access/chats') return [{ chat_id: CHAT_ID, title: 'ЧАТ' }];
    if (p === '/api/speech/core') return { scope:'chat', chat_id:CHAT_ID, inheritance:'chat', can_edit:true, block_ids:{full:'f',compact:'c'}, selection:{level:'compact',reason:'owner_setting'}, editions:{full:{text:'F'},compact:{text:'C'}}, permanent_note:'' };
    return {};
  };
  ctx.hasInitData = function(){ return true; };
  ctx.loadMe = async function(){ this.me = { user_id: 1 }; };
  // setTab is what triggers the speech loader after auth (real path: setTab -> loadSpeechOverview / openSpeechSection('persona'))
  ctx.setTab = function(){ ctx._loadSpeechCore(); };
  ctx.canViewTab = function(){ return false; };
  ctx.hasPerm = function(){ return false; };
  ctx.loadChats = function(){};
  ctx.loadAdmins = function(){};
  ctx.loadRoles = function(){};
  ctx.loadLocalAdmins = function(){};
  ctx.loadConfig = function(){};
  ctx.loadKeyStatus = function(){};
  return ctx;
}
(async function () {
  const ctx = makeCtx();
  // 1) mount with no Telegram context
  ctx.chatCtxReady = false;
  ctx.lockAuth('нет контекста');
  assert.strictEqual(ctx.chatCtxReady, true, 'lockAuth releases waiters');
  log.length = 0;
  ctx.authLocked = false;
  // 2) late `ready` -> retryInitData
  ctx.retryInitData();
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  await new Promise(function (r) { setImmediate(r); });
  const order = log.map(function (e) { return e.path; });
  const iMe = order.indexOf('/api/me');
  const iCtx = order.indexOf('/api/access/chats');
  const iCore = order.indexOf('/api/speech/core');
  console.log('ORDER=' + JSON.stringify(order));
  console.log('activeChatId=' + ctx.activeChatId);
  console.log('speechScope.core=' + ctx.speechScopeFor('core'));
  if (iCore >= 0 && (iCtx < 0 || iCore < iCtx)) {
    console.log('PROBE=CHAT_CTX_NOT_APPLIED_BEFORE_CORE');
  } else {
    console.log('PROBE=OK');
  }
})().catch(function (e) { console.error(e && e.stack || e); process.exit(1); });

