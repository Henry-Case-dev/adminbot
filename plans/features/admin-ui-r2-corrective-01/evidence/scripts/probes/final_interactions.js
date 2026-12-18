'use strict';
const { chromium } = require('playwright');
const fs = require('fs');
const BASE='http://127.0.0.1:8895';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function post(path,body={}){const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 const out={errors:[]};
 await post('/__test/reset',{});
 const ctx=await browser.newContext({viewport:{width:1440,height:900}});
 const p=await ctx.newPage();
 p.on('console',m=>{if(m.type()==='error') out.errors.push('C:'+m.text().slice(0,220));});
 p.on('pageerror',e=>out.errors.push('P:'+String(e).slice(0,220)));
 // ---- Startup inert during delayed /api/me ---------------------------------
 await p.route('**/api/me', async route => { await sleep(1600); route.continue(); });
 await p.goto(BASE+'/web/#/',{waitUntil:'commit'});
 await p.waitForTimeout(900);
 const startup=await p.evaluate(()=>({
   splashVisible: !!document.querySelector('[data-boot-loading]') && getComputedStyle(document.querySelector('[data-boot-loading]')).display !== 'none',
   appInert: document.getElementById('app')?.hasAttribute('inert'),
   appDisplay: getComputedStyle(document.getElementById('app')).display,
   appVueReady: document.getElementById('app')?.getAttribute('data-vue-ready'),
   appBusy: document.getElementById('app')?.getAttribute('aria-busy'),
   activeInsideApp: !!(document.activeElement && document.getElementById('app')?.contains(document.activeElement))
 }));
 await p.keyboard.press('Tab'); await p.waitForTimeout(100);
 const afterTab=await p.evaluate(()=>({tag:document.activeElement?.tagName, insideApp:!!(document.activeElement && document.getElementById('app')?.contains(document.activeElement)), cls:document.activeElement?.className}));
 await p.waitForFunction(()=>document.body.classList.contains('app-ready') && !document.getElementById('app').hasAttribute('inert'),{timeout:10000});
 const ready=await p.evaluate(()=>({
   splashVisible: !!document.querySelector('[data-boot-loading]') && getComputedStyle(document.querySelector('[data-boot-loading]')).display !== 'none',
   appInert: document.getElementById('app')?.hasAttribute('inert'),
   appReady: document.body.classList.contains('app-ready'),
   appDisplay: getComputedStyle(document.getElementById('app')).display,
   appBusy: document.getElementById('app')?.getAttribute('aria-busy')
 }));
 await p.unroute('**/api/me');
 out.startup={startup,afterTab,ready};

 // ---- status clock/gauge details + native select keyboard -------------------
 await p.waitForTimeout(800);
 out.clock=await p.evaluate(async()=>{
   const d=document.querySelector('.nc-clock-details'); if(!d) return {present:false};
   d.open=true; await new Promise(r=>setTimeout(r,200));
   const pre=d.querySelector('.nc-ascii-recipe') || d.querySelector('.nc-ascii');
   return {present:true, open:d.open, text:pre?pre.innerText.replace(/\s+/g,' ').slice(0,160):null, lines:pre?pre.innerText.split('\n').length:0, hasBlocks:pre?/[█░]/.test(pre.innerText):false};
 });
 await p.screenshot({path:'/tmp/opencode/final_shots/status-clock-details-1440.png'});
 // log-level select: find native select by aria-label, then visible trigger
 const logSel=p.locator('select[aria-label="Уровень логов"]');
 const trigger=p.locator('.nc-native-select-root').filter({has:p.locator('select[aria-label="Уровень логов"]')}).locator('.cui-ps-trigger').first();
 // fallback locate by aria-controls mapping if filter above fails
 let trigCount=await trigger.count();
 if(!trigCount){
   // trigger is sibling root following the select's parent? use evaluate to add data attr
   await p.evaluate(()=>{const s=[...document.querySelectorAll('select')].find(x=>x.getAttribute('aria-label')==='Уровень логов'); const root=s&&s.nextElementSibling; if(root) root.setAttribute('data-log-select-root','1');});
 }
 const logRoot=trigCount?trigger:p.locator('[data-log-select-root] .cui-ps-trigger');
 const logTrigger=logRoot.first();
 await p.evaluate(()=>{ window.__changes=[]; const s=[...document.querySelectorAll('select')].find(x=>x.getAttribute('aria-label')==='Уровень логов'); if(s) s.addEventListener('change',e=>window.__changes.push({val:s.value, ts:performance.now()})); window.__logReq=[]; const oa=window.__adminbotVm.api.bind(window.__adminbotVm); window.__adminbotVm.api=function(u,o){ if(String(u).indexOf('/api/status/logs')===0) window.__logReq.push(String(u)); return oa(u,o); }; });
 await logTrigger.focus(); await p.keyboard.press('Enter'); await sleep(250);
 const selKeyOpen=await p.evaluate(()=>{const s=window.__adminbotVm; const root=document.querySelector('[data-log-select-root]')||[...document.querySelectorAll('.nc-native-select-root')].find(r=>r.querySelector('.cui-ps-trigger[aria-label="Уровень логов"]')); const pop=root?.querySelector('.cui-ps-popup'); const sc=window.NeuralScene.current; return {expanded:root?.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'), popup:!!pop, popupVisible:!!pop && getComputedStyle(pop).display!=='none' && getComputedStyle(pop).visibility!=='hidden' && Number(getComputedStyle(pop).opacity)!==0, options:pop?pop.querySelectorAll('.cui-ps-option').length:0, owner:sc?sc._transitionOwner:null};});
 await p.keyboard.press('ArrowDown'); await p.keyboard.press('ArrowDown'); await p.keyboard.press('Enter'); await sleep(650);
 const selPicked=await p.evaluate(()=>{const s=[...document.querySelectorAll('select')].find(x=>x.getAttribute('aria-label')==='Уровень логов'); const root=document.querySelector('[data-log-select-root]')||[...document.querySelectorAll('.nc-native-select-root')].find(r=>r.querySelector('.cui-ps-trigger[aria-label="Уровень логов"]')); return {nativeValue:s?.value, changes:window.__changes, triggerText:root?.querySelector('.cui-ps-trigger')?.innerText, expanded:root?.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'), logReqs:window.__logReq, owner:window.NeuralScene.current?._transitionOwner};});
 // reopen + Escape + Tab focus movement
 await p.keyboard.press('Space'); await sleep(150); await p.keyboard.press('Escape'); await sleep(180);
 const selEsc=await p.evaluate(()=>{const root=document.querySelector('[data-log-select-root]')||[...document.querySelectorAll('.nc-native-select-root')].find(r=>r.querySelector('.cui-ps-trigger[aria-label="Уровень логов"]')); return {expanded:root?.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'), owner:window.NeuralScene.current?._transitionOwner};});
 await logTrigger.focus(); await p.keyboard.press('Tab'); await sleep(100);
 const tabAfter=await p.evaluate(()=>({tag:document.activeElement?.tagName, text:(document.activeElement?.innerText||'').trim().slice(0,40), cls:document.activeElement?.className}));
 await p.keyboard.press('Shift+Tab'); await sleep(100);
 const tabBack=await p.evaluate(()=>({tag:document.activeElement?.tagName, role:document.activeElement?.getAttribute('role'), label:document.activeElement?.getAttribute('aria-label')}));
 out.nativeSelect={open:selKeyOpen,picked:selPicked,esc:selEsc,tabAfter,tabBack};

 // ---- injected groups/long/disabled/near-edge select through real adapter --
 const injected=await p.evaluate(async ()=>{
   const box=document.createElement('div');
   box.id='test-select-edge';
   box.style.cssText='position:fixed;right:4px;bottom:4px;width:220px;z-index:55;background:#0b0d11';
   box.innerHTML='<label for="test-sel">Модель провайдера</label><select id="test-sel" aria-label="Модель провайдера">'
     +'<optgroup label="Основные"><option value="1">Короткая</option><option value="2">Очень длинное название модели провайдера с переносом и уточнением версии</option><option value="3" disabled>Отключённый вариант</option></optgroup>'
     +'<optgroup label="Дополнительные"><option value="4">Вторая группа</option><option value="5">Пятая</option></optgroup></select>';
   document.body.appendChild(box);
   for(let i=0;i<30;i++) await new Promise(r=>requestAnimationFrame(r));
   const sel=document.getElementById('test-sel');
   const root=sel.nextElementSibling;
   return {enhanced:!!(root&&root.matches('.nc-native-select-root')), rootCls:root?.className, options:root?.querySelectorAll('.cui-ps-option').length, groups:[...root?.querySelectorAll('.cui-ps-group-label')||[]].map(g=>g.textContent)};
 });
 const edgeTrigger=p.locator('#test-select-edge .cui-ps-trigger');
 await edgeTrigger.click(); await sleep(280);
 const edgeOpen=await p.evaluate(()=>{const root=document.getElementById('test-select-edge'); const pop=root?.querySelector('.cui-ps-popup'); const r=pop?.getBoundingClientRect(); const vr=root?.querySelector('.cui-ps-value')?.innerText; const f=root?.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'); return {expanded:f, rect:r?{left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height}:null, withinViewport:!!r && r.left>=0 && r.right<=innerWidth+0.5 && r.top>=0 && r.bottom<=innerHeight+0.5, groups:[...pop?.querySelectorAll('.cui-ps-group-label')||[]].map(g=>g.textContent), opts:[...pop?.querySelectorAll('.cui-ps-option')||[]].map(o=>({t:o.innerText.slice(0,60),dis:o.getAttribute('aria-disabled')})), sceneOwner:window.NeuralScene.current?._transitionOwner};});
 await p.screenshot({path:'/tmp/opencode/final_shots/select-edge-1440.png'});
 // click disabled option should not change
 const disOpt=p.locator('#test-select-edge .cui-ps-option[aria-disabled="true"]').first();
 let disClick=null; if(await disOpt.count()){ await disOpt.click({force:true}); await sleep(150); disClick=await p.evaluate(()=>({val:document.getElementById('test-sel').value, expanded:document.querySelector('#test-select-edge .cui-ps-trigger')?.getAttribute('aria-expanded')})); }
 // keyboard skip disabled + choose long option
 await p.keyboard.press('ArrowDown'); await p.keyboard.press('ArrowDown'); await p.keyboard.press('Enter'); await sleep(300);
 const edgePick=await p.evaluate(()=>{const s=document.getElementById('test-sel'); return {val:s.value, text:s.options[s.selectedIndex].textContent.slice(0,60), expanded:document.querySelector('#test-select-edge .cui-ps-trigger')?.getAttribute('aria-expanded'), focusOnTrigger:document.activeElement?.classList.contains('cui-ps-trigger')};});
 // reopen then click outside closes
 await edgeTrigger.click(); await sleep(180); await p.mouse.click(400,300); await sleep(220);
 const outside=await p.evaluate(()=>({expanded:document.querySelector('#test-select-edge .cui-ps-trigger')?.getAttribute('aria-expanded'), owner:window.NeuralScene.current?._transitionOwner}));
 // cleanup injected
 await p.evaluate(()=>document.getElementById('test-select-edge')?.remove());
 out.injected={enhanced:injected,open:edgeOpen,disClick,pick:edgePick,outside};

 // ---- ordinary button impulse + single action ------------------------------
 await p.evaluate(()=>{ window.__refreshReqs=[]; const oa=window.__adminbotVm.api.bind(window.__adminbotVm); window.__adminbotVm.api=function(u,o){ if(String(u).indexOf('/api/status')===0) window.__refreshReqs.push(String(u)); return oa(u,o); }; });
 const refreshBtn=p.locator('[data-status-health] button', {hasText:'Обновить'}).first();
 // fallback to any refreshNeuralStatus button in status summary
 if(!(await refreshBtn.count())) await p.locator('.nc-home-summary button', {hasText:'Обновить'}).first();
 const rb = (await refreshBtn.count()) ? refreshBtn : p.locator('.nc-home-summary button', {hasText:'Обновить'}).first();
 const rbBox=await rb.boundingBox();
 await p.evaluate(()=>{ window.__impSeen=0; const mo=new MutationObserver(()=>{ const n=document.querySelectorAll('.nc-btn-impulse').length; if(n) window.__impSeen++; }); mo.observe(document.body,{childList:true,subtree:true}); window.__impMo=mo; });
 if(rbBox){ await p.mouse.move(rbBox.x+rbBox.width/2, rbBox.y+rbBox.height/2); await p.mouse.down(); await sleep(60); }
 const impulseNow=await p.evaluate(()=>({impulses:document.querySelectorAll('.nc-btn-impulse').length, seen:window.__impSeen}));
 if(rbBox) await p.mouse.up();
 await sleep(700);
 const btnAfter=await p.evaluate(()=>{ window.__impMo&&window.__impMo.disconnect(); return {impulses:document.querySelectorAll('.nc-btn-impulse').length, seen:window.__impSeen, reqs:window.__refreshReqs.slice(0,5)}; });
 out.button={impulseNow, btnAfter};

 // ---- D01/D02 transitions: single local target, cleanup, 50 routes ---------
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(900);
 await p.evaluate(()=>{
   window.__decLog=[]; window.__maxActive=0; window.__snapLog=[];
   if(window.NeuralVendor && window.NeuralVendor.snapshot){ const orig=window.NeuralVendor.snapshot; window.NeuralVendor.snapshot=function(el,ex){ const t=el?(el.tagName+'.'+String(el.className||'').split(/\s+/).slice(0,2).join('.')):'null'; window.__snapLog.push(t); return orig.apply(this,arguments); }; }
   const track=()=>{ const ovs=[...document.querySelectorAll('.nc-decrypt-overlay, .nc-vendor-overlay, .nc-scroll-overlay')]; window.__maxActive=Math.max(window.__maxActive,ovs.length); };
   window.__decMo=new MutationObserver(()=>{
     track();
     document.querySelectorAll('.nc-decrypt-overlay').forEach(o=>{ if(!o.__seen){o.__seen=true; const r=o.getBoundingClientRect(); window.__decLog.push({t:performance.now(), w:Math.round(r.width),h:Math.round(r.height), cls:o.className});} });
   });
   window.__decMo.observe(document.body,{childList:true,subtree:true});
 });
 // single transition: open Modules
 await p.click('.sidebar-link[title="Модули"]'); await sleep(800);
 const single=await p.evaluate(()=>({decs:window.__decLog.slice(), maxActive:window.__maxActive, overlays:document.querySelectorAll('.nc-decrypt-overlay,.nc-vendor-overlay,.nc-scroll-overlay').length, snaps:window.__snapLog.slice(-5), owner:window.NeuralScene.current?._transitionOwner, groupTitle:document.querySelector('.module-group-title')?.innerText.slice(0,30), toolbarRect:document.querySelector('.module-toolbar')?.getBoundingClientRect().toJSON()}));
 // input cancels mask: trigger route to Status then immediately focus/type search?
 await p.evaluate(()=>{window.__decLog=[]; window.__maxActive=0;});
 await p.click('.sidebar-link[title="Статус"]'); await sleep(70);
 await p.evaluate(()=>{ const inp=document.querySelector('input[type="search"], input[placeholder*="Поиск"], .module-search input'); if(inp){ inp.focus(); inp.value='x'; inp.dispatchEvent(new Event('input',{bubbles:true})); } });
 await sleep(600);
 const inputCancel=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-decrypt-overlay').length, owner:window.NeuralScene.current?._transitionOwner}));
 // dialog open/close mid-transition
 await p.goto(BASE+'/web/#/ai/llm',{waitUntil:'networkidle'}); await sleep(800);
 await p.evaluate(()=>{window.__decLog=[]; window.__maxActive=0;});
 const editBtn=p.locator('[data-model-task-edit]').first(); let midDialog=null;
 if(await editBtn.count()){
   await editBtn.click(); await sleep(60); await p.keyboard.press('Escape'); await sleep(650);
   midDialog=await p.evaluate(()=>({dialog:!!document.querySelector('[data-model-task-editor]'), overlays:document.querySelectorAll('.nc-decrypt-overlay').length, owner:window.NeuralScene.current?._transitionOwner, focusInside:!!(document.activeElement && document.activeElement.closest('[data-model-task-editor]'))}));
 }
 // 50 route transitions
 await p.evaluate(()=>{window.__decLog=[]; window.__maxActive=0; window.__snapLog=[];});
 const routes=['#/','#/modules','#/ai','#/memory','#/shop'];
 const t0=Date.now();
 for(let i=0;i<50;i++){
   await p.evaluate(r=>{ location.hash = r; }, routes[i%routes.length]);
   await sleep(55);
 }
 await sleep(1100);
 const after50=await p.evaluate(()=>({
   maxActive:window.__maxActive,
   decCount:window.__decLog.length,
   decMaxDur: window.__decLog.length? Math.max(...window.__decLog.map(x=>x.w)):0,
   overlays:document.querySelectorAll('.nc-decrypt-overlay,.nc-vendor-overlay,.nc-scroll-overlay').length,
   decLayerRects:[...document.querySelectorAll('.nc-decrypt-overlay')].map(e=>e.getBoundingClientRect().toJSON()),
   badSnaps:window.__snapLog.filter(t=>/nc-main|app-shell|module-toolbar/.test(t)).slice(0,5),
   snaps:window.__snapLog.slice(0,8),
   sceneDecrypts:window.NeuralScene.current?._sceneDecrypts ? window.NeuralScene.current._sceneDecrypts : null,
   sceneDecryptsLen:(window.NeuralScene.current?.decrypts||[]).length,
   sceneScrolls:(window.NeuralScene.current?.vendor?.scrollItems||[]).length,
   sceneReveals:(window.NeuralScene.current?.vendor?.revealCleanups||[]).length,
   owner:window.NeuralScene.current?._transitionOwner
 }));
 // module decrypt target is group heading not toolbar (fresh navigate and inspect overlay rect vs toolbar)
 await p.evaluate(()=>{ window.__decLog=[]; location.hash='#/'; });
 await sleep(300); await p.evaluate(()=>{ location.hash='#/modules'; });
 await sleep(130); // during appear window
 const modDuring=await p.evaluate(async()=>{
   const outs=[]; const start=performance.now();
   while(performance.now()-start<500){ document.querySelectorAll('.nc-decrypt-overlay').forEach(o=>{ if(!o.__seen){o.__seen=true; const r=o.getBoundingClientRect(); const tb=document.querySelector('.module-toolbar')?.getBoundingClientRect(); outs.push({t:Math.round(performance.now()-start), x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height), toolbarOverlap: tb? Math.max(0, Math.min(r.bottom,tb.bottom)-Math.max(r.top,tb.top)):null});} }); await new Promise(r=>setTimeout(r,16)); }
   return outs;
 });
 out.transitions={single,inputCancel,midDialog,after50,modDuring};

 // ---- S01 Particle Scroll: local overlay, exclusions, direction/jump, wheel --
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(900);
 await p.evaluate(()=>{
   window.__scrollSnap=[]; window.__scrollActiveMax=0; window.__wheelPrevented=[];
   if(window.NeuralVendor && window.NeuralVendor.snapshot){ const orig=window.NeuralVendor.snapshot; window.NeuralVendor.snapshot=function(el,ex){ const t=el?(el.tagName+'.'+String(el.className||'').split(/\s+/).slice(0,2).join('.')):'null'; window.__scrollSnap.push(t); return orig.apply(this,arguments); }; }
   const mo=new MutationObserver(()=>{ const n=document.querySelectorAll('.nc-scroll-overlay').length; if(n) window.__scrollActiveMax=Math.max(window.__scrollActiveMax,n); });
   mo.observe(document.body,{childList:true,subtree:true});
   window.__main=document.querySelector('.nc-main');
   window.__main.addEventListener('wheel', e=>{ window.__wheelPrevented.push(e.defaultPrevented); }, {passive:true});
 });
 const doScroll=async(seq)=>{ for(const to of seq){ await p.evaluate(v=>{const m=document.querySelector('.nc-main'); m.scrollTop=v; m.dispatchEvent(new Event('scroll'));},to); await sleep(45); } };
 await doScroll([180,360,540,720,900]); await sleep(250);
 const scrollMid=await p.evaluate(()=>({active:[...document.querySelectorAll('.nc-scroll-overlay')].map(o=>o.getBoundingClientRect().toJSON()), snaps:window.__scrollSnap.slice(), maxActive:window.__scrollActiveMax, owner:window.NeuralScene.current?._transitionOwner, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length}));
 // change direction + jump
 await doScroll([650,400,200,1800,3200]); await sleep(1300);
 const scrollAfter=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-scroll-overlay').length, snaps:window.__scrollSnap.slice(-12), maxActive:window.__scrollActiveMax, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length, bad:window.__scrollSnap.filter(t=>/nc-main|app-shell|status-logs|logs|graph|chart/.test(t)).slice(0,5)}));
 // logs region: excluded, no snapshots/overlay
 const logsBefore=await p.evaluate(()=>{ window.__scrollSnap=[]; window.__scrollActiveMax=0; const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); if(l && m) m.scrollTop = l.offsetTop - 80; return !!l; });
 await sleep(250); await doScroll([0,100,200,300].map(x=> logsBefore? (0+x):x));
 // above code reset scrollTop weird; instead set relative from logs area
 if(logsBefore){
   await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); m.scrollTop = l.offsetTop - 30; m.dispatchEvent(new Event('scroll')); });
   await sleep(150);
   for(let i=1;i<=6;i++){ await p.evaluate(i=>{ const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); m.scrollTop = l.offsetTop - 30 + i*35; m.dispatchEvent(new Event('scroll')); }, i); await sleep(35); }
 }
 await sleep(300);
 const logsScroll=await p.evaluate(()=>({overlays:[...document.querySelectorAll('.nc-scroll-overlay')].map(o=>o.getBoundingClientRect().toJSON()), snaps:window.__scrollSnap.slice(-5), maxActive:window.__scrollActiveMax}));
 // wheel default not prevented
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); m.scrollTop=0; m.dispatchEvent(new Event('scroll')); });
 await sleep(250);
 const wheelRes=await p.evaluate(async()=>{
   const m=document.querySelector('.nc-main'); const ev=new WheelEvent('wheel',{deltaY:120,bubbles:true,cancelable:true}); const ret=m.dispatchEvent(ev);
   return {defaultPrevented:ev.defaultPrevented, dispatchRet:ret};
 });
 // input focus cancels scroll overlay
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); m.scrollTop=500; m.dispatchEvent(new Event('scroll')); });
 await sleep(80);
 await p.evaluate(()=>{ const i=document.querySelector('#status-logs input, .nc-main input'); if(i){ i.focus(); i.dispatchEvent(new Event('input',{bubbles:true})); } });
 await sleep(350);
 const inputScroll=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-scroll-overlay').length, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length}));
 out.scroll={mid:scrollMid,after:scrollAfter,logs:logsScroll,wheel:wheelRes,inputFocus:inputScroll};

 // ---- Resize / WebGL loss / bfcache ----------------------------------------
 await p.setViewportSize({width:1000,height:700}); await sleep(500);
 const resizeRes=await p.evaluate(()=>({overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, w:window.NeuralScene.current.cssW, h:window.NeuralScene.current.cssH, phase:window.NeuralScene.current.sceneTime, running:window.NeuralScene.current.running}));
 // bfcache events
 await p.evaluate(()=>{ window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})); });
 await sleep(200);
 const hiddenBf=await p.evaluate(()=>({running:window.NeuralScene.current.running, paused:window.NeuralScene.current._bfcachePaused, visible:window.NeuralScene.current.visible}));
 await p.evaluate(()=>{ window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})); });
 await sleep(300);
 const shownBf=await p.evaluate(()=>({running:window.NeuralScene.current.running, paused:window.NeuralScene.current._bfcachePaused, visible:window.NeuralScene.current.visible, phase:window.NeuralScene.current.sceneTime}));
 // WebGL context loss / restore if extension available
 const glTest=await p.evaluate(async()=>{
   const sc=window.NeuralScene.current; const gl=sc.gl; if(!gl) return {avail:false};
   const ext=gl.getExtension('WEBGL_lose_context'); if(!ext) return {avail:false, hasGl:true};
   ext.loseContext(); await new Promise(r=>setTimeout(r,250));
   const lost={glLost:sc.glLost, overlay:!!document.querySelector('.nc-decrypt-overlay'), mainVisible:!!document.querySelector('.nc-main')&&getComputedStyle(document.querySelector('.nc-main')).display!=='none'};
   ext.restoreContext(); await new Promise(r=>setTimeout(r,400));
   return {avail:true, lost, restored:{glLost:sc.glLost, running:sc.running, frames:window.NeuralScene.stats().frames}};
 });
 out.resize=resizeRes; out.bfcache={hidden:hiddenBf,shown:shownBf}; out.gl=glTest;

 // ---- hidden tab scheduling ------------------------------------------------
 out.hidden=await p.evaluate(async()=>{
   const sc=window.NeuralScene.current; const before=sc.running; const f0=window.NeuralScene.stats().frames;
   Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
   Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'});
   document.dispatchEvent(new Event('visibilitychange'));
   await new Promise(r=>setTimeout(r,60)); const mid=sc.running;
   await new Promise(r=>setTimeout(r,500)); const f1=window.NeuralScene.stats().frames;
   Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});
   Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'visible'});
   document.dispatchEvent(new Event('visibilitychange'));
   await new Promise(r=>setTimeout(r,450));
   return {before,mid,stoppedDelta:f1-f0,runningAfter:sc.running,frames:window.NeuralScene.stats().frames};
 });
 fs.writeFileSync('/tmp/opencode/final_interactions.json',JSON.stringify(out,null,2));
 console.log(JSON.stringify(out,null,2));
 await ctx.close();
 await browser.close();
})().catch(e=>{ console.error(e); process.exit(1); });
