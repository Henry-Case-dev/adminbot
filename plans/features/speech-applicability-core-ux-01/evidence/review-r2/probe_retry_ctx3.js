'use strict';
/* Probe #3: reachable two-tap path.
   Boot without initData -> lockAuth (chatCtxReady latch = true).
   Nav is outside <main v-else>, so the user can open "Личность" while locked
   -> speech loaders fire immediately and hit 401 (authLocked).
   Then "Попробовать снова" -> retryInitData(): loadAccessCtx() starts and
   setTab('speech') runs synchronously -> Core/overview requests go out before
   the chat context is applied. */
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
function build() {
  const pending = {};
  const order = [];
  let ctx;
  function deferred(p, value) {
    let resolve;
    const pr = new Promise(function (r) { resolve = r; });
    pending[p] = { resolve: function () { order.push(p); resolve(value); } };
    return pr;
  }
  ctx = Object.assign({}, captured.data());
  Object.keys(methods).forEach(function (k) { if (typeof methods[k] === 'function') ctx[k] = methods[k]; });
  ctx.$nextTick = function(){};
  ctx.toast = function(){};
  ctx.api = function (p) {
    if (ctx.authLocked) { const e = new Error('401'); e.status = 401; return Promise.reject(e); }
    if (!pending[p]) {
      // record send order even for deferred requests
      if (p === '/api/access/me') return deferred(p, { is_global_admin: true });
      if (p === '/api/access/chats') return deferred(p, [{ chat_id: CHAT_ID, title: 'ЧАТ' }]);
      if (p === '/api/speech/core') return deferred(p, { scope:'chat', chat_id:CHAT_ID, inheritance:'chat', can_edit:true, block_ids:{full:'f',compact:'c'}, selection:{level:'compact',reason:'owner_setting'}, editions:{full:{text:'F'},compact:{text:'C'}}, permanent_note:'' });
    }
    return pending[p] ? pending[p].promise : Promise.resolve({});
  };
  ctx.hasInitData = function(){ return true; };
  ctx.loadMe = async function(){ this.me = { user_id: 1 }; };
  ctx.canViewTab = function(){ return false; };
  ctx.hasPerm = function(){ return false; };
  ctx.loadChats = function(){}; ctx.loadAdmins = function(){}; ctx.loadRoles = function(){};
  ctx.loadLocalAdmins = function(){}; ctx.loadConfig = function(){}; ctx.loadKeyStatus = function(){};
  ctx.applyRoute = function(){};
  return { ctx, pending, order };
}
const tick = function(){ return new Promise(function (r) { setImmediate(r); }); };
(async function () {
  const { ctx, pending, order } = build();
  // --- boot without Telegram context
  ctx.chatCtxReady = false;
  ctx.lockAuth('нет контекста');
  // --- user taps «Личность» while locked (nav is outside <main v-else>)
  ctx.activeTab = 'speech';
  ctx.setTab('speech');
  await tick(); await tick();
  console.log('after locked tab click: speechError=' + JSON.stringify(ctx.speechError) + ' loading=' + ctx.speechLoading);
  // --- user taps «Попробовать снова»
  ctx.authLocked = false;
  pending['/api/access/me'] = undefined;
  delete pending['/api/access/me']; delete pending['/api/speech/core']; delete pending['/api/access/chats'];
  ctx.retryInitData();
  await tick();
  const sentNow = Object.keys(pending);
  // realistic latency: access/me first, core response before access/chats
  pending['/api/access/me'].resolve(); await tick();
  if (pending['/api/speech/core']) { pending['/api/speech/core'].resolve(); await tick(); }
  const scopeAfterCore = ctx.speechScopeFor('core');
  const chatAtCore = ctx.activeChatId;
  if (pending['/api/access/chats']) { pending['/api/access/chats'].resolve(); await tick(); }
  await tick(); await tick();
  console.log('REQUESTS_BEFORE_CTX=' + JSON.stringify(sentNow));
  console.log('ORDER=' + JSON.stringify(order));
  console.log('activeChatId at core apply=' + chatAtCore + ' final=' + ctx.activeChatId);
  console.log('scope.core after core=' + scopeAfterCore + ' final=' + ctx.speechScopeFor('core'));
  console.log('speechCoreLoaded=' + JSON.stringify(!!ctx.speechCore));
  const idxCore = order.indexOf('/api/speech/core');
  const idxChats = order.indexOf('/api/access/chats');
  const bad = idxCore >= 0 && (idxChats < 0 || idxCore < idxChats);
  console.log('PROBE=' + (bad ? 'CORE_BEFORE_CHAT_CTX_REACHABLE' : 'OK'));
})().catch(function (e) { console.error(e && e.stack || e); process.exit(1); });
