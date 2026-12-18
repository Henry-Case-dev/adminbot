'use strict';
const { chromium } = require('playwright');
const fs = require('fs');
const BASE='http://127.0.0.1:8895';
const SHOTS='/tmp/opencode/final_shots';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function post(path,body={}){const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 const out={errors:[],views:{},dialogs:{},checks:{}};
 async function newPage(w,h,mobile=false){
   const ctx=await browser.newContext({viewport:{width:w,height:h},deviceScaleFactor:1,isMobile:mobile,hasTouch:mobile});
   const p=await ctx.newPage();
   p.on('console',m=>{if(m.type()==='error') out.errors.push('C:'+m.text().slice(0,240));});
   p.on('pageerror',e=>out.errors.push('P:'+String(e).slice(0,240)));
   return {ctx,p};
 }
 await post('/__test/reset',{});
 await post('/__test/fault',{status_problem:true});
 // Desktop 1440
 {
  const {ctx,p}=await newPage(1440,900);
  await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(1400);
  await p.screenshot({path:SHOTS+'/home-1440.png'});
  out.views.home1440=await p.evaluate(()=>({
    overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
    mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(),
    brainOrder:getComputedStyle(document.querySelector('.nc-home-brain-frame')).order,
    progress:[...document.querySelectorAll('.nc-home-summary .nc-progress')].map(e=>({lines:e.innerText.split('\n').length, w:e.scrollWidth,cw:e.clientWidth})),
    brainNoise:!!document.querySelector('[data-neural-brain-noise]'),
    vhsButtons:document.querySelectorAll('.nc-vhs-btn').length,
    vhs:!!document.querySelector('.nc-vhs.has-engine'),
    summaryText:document.querySelector('.nc-home-summary')?.innerText.slice(0,300)
  }));
  // Status scroll slices with fault data
  await p.evaluate(()=>{const m=document.querySelector('.nc-main'); const map=document.querySelector('[data-cog-map]'); if(map) m.scrollTop=map.offsetTop-80;});
  await p.waitForTimeout(800); await p.screenshot({path:SHOTS+'/status-map-1440.png'});
  const logs=await p.$('#status-logs');
  if(logs) await logs.scrollIntoViewIfNeeded(); await p.waitForTimeout(500); await p.screenshot({path:SHOTS+'/status-logs-1440.png'});
  out.views.status1440=await p.evaluate(()=>({
    overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
    mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(),
    logs:document.querySelectorAll('#status-logs tbody tr, #status-logs .log-row').length,
    mapSkeleton:!!document.querySelector('.nc-map-skeleton'),
    mapCanvas:!!document.querySelector('.cognition-graph canvas, [data-cog-map] canvas'),
    gauge:!!document.querySelector('.nc-gauge-details .nc-ascii-recipe'),
    clock:!!document.querySelector('[data-status-clock] .nc-ascii-recipe, .nc-status-clock .nc-ascii-recipe'),
    asciiEls:document.querySelectorAll('.nc-ascii-recipe').length
  }));
  // Modules
  await p.goto(BASE+'/web/#/modules',{waitUntil:'networkidle'}); await sleep(1400);
  await p.screenshot({path:SHOTS+'/modules-1440.png'});
  out.views.modules1440=await p.evaluate(()=>{
    const cat=document.querySelector('.module-catalog'); const groups=[...document.querySelectorAll('.module-group')].map(g=>({t:g.querySelector('.module-group-title')?.innerText, n:g.querySelectorAll('.module-card').length, cols:getComputedStyle(g.querySelector('.module-list')).gridTemplateColumns.split(' ').length, cardW:Math.round(g.querySelector('.module-card')?.getBoundingClientRect().width||0)}));
    const checked=document.querySelector('.module-card-checked');
    return {overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(), catW:cat?Math.round(cat.getBoundingClientRect().width):null, groups, checked:checked?{text:checked.innerText,title:checked.title,full:checked.getAttribute('data-full-date')}:null, toolbar:(()=>{const t=document.querySelector('.module-toolbar');return t?{h:Math.round(t.getBoundingClientRect().height),cols:getComputedStyle(t).gridTemplateColumns}:null})()};
  });
  // AI & Memory
  await p.goto(BASE+'/web/#/ai',{waitUntil:'networkidle'}); await sleep(1200);
  await p.screenshot({path:SHOTS+'/ai-1440.png'});
  await p.goto(BASE+'/web/#/memory',{waitUntil:'networkidle'}); await sleep(1500);
  await p.screenshot({path:SHOTS+'/memory-1440.png'});
  out.views.memory1440=await p.evaluate(()=>{
    const items=[...document.querySelectorAll('.mem-item')];
    return {overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(), n:items.length, first:items[0]?{title:items[0].querySelector('.mem-item__title')?.innerText, bodyH:Math.round(items[0].querySelector('.mem-item__body')?.getBoundingClientRect().height||0), text:items[0].innerText.slice(0,180)}:null, filters:[...document.querySelectorAll('.mem-filter-btn')].map(b=>({t:b.innerText,active:b.classList.contains('active'),bg:getComputedStyle(b).backgroundColor}))};
  });
  // memory click expand & search
  if(out.views.memory1440.n){
    await p.locator('.mem-item').first().click(); await sleep(500);
    await p.screenshot({path:SHOTS+'/memory-record-1440.png'});
    out.views.memoryExpand=await p.evaluate(()=>{const dlg=document.querySelector('.modal-card[role="dialog"], [data-sfeed-modal]'); const it=document.querySelector('.mem-item'); const body=it?.querySelector('.mem-item__body'); return {dialog:!!dlg, dialogTitle:dlg?.querySelector('.modal-title,.sfeed-rec__title,h3,h2')?.innerText||'', dialogText:(dlg?.innerText||'').slice(0,320), inline:!!it?.querySelector('[data-memory-inline]'), bodyH:body?Math.round(body.getBoundingClientRect().height):0, bodyScrollW:it?it.scrollWidth-it.clientWidth:0};});
    await p.keyboard.press('Escape'); await sleep(350);
    await p.locator('.mem-search input').fill('релиз'); await sleep(400);
    out.views.memorySearch=await p.evaluate(()=>({n:document.querySelectorAll('.mem-item').length, first:document.querySelector('.mem-item__title')?.innerText}));
    await p.locator('.mem-search input').fill('');
    await p.locator('.mem-filter-btn').nth(1).click(); await sleep(300);
    out.views.memoryFilter=await p.evaluate(()=>({n:document.querySelectorAll('.mem-item').length, empty:!!document.querySelector('[data-memory-empty]'), active:[...document.querySelectorAll('.mem-filter-btn')].filter(b=>b.classList.contains('active')).map(b=>b.innerText)}));
  }
  // Model task editor
  await p.goto(BASE+'/web/#/ai/llm',{waitUntil:'networkidle'}); await sleep(1500);
  const edit=p.locator('[data-model-task-edit]').first();
  if(await edit.count()){
    await edit.click(); await p.waitForTimeout(700);
    out.dialogs.model=await p.evaluate(()=>{const d=document.querySelector('[data-model-task-editor]'); if(!d)return null; const panel=d.querySelector('[data-model-task-editor] .model-task-drawer__panel')||document.querySelector('.model-task-drawer__panel'); const body=panel?.querySelector('.model-task-drawer__body'); const r=panel?.getBoundingClientRect(); const cs=panel?getComputedStyle(panel):null; return {rect:r?.toJSON(), overflowY:cs?.overflowY, scrollH:panel?.scrollHeight, clientH:panel?.clientHeight, transform:cs?.transform, bodyH:body?.getBoundingClientRect().height, accent:getComputedStyle(panel,'::after').width, accentDisplay:getComputedStyle(panel,'::after').display, corner:getComputedStyle(panel,'::before').display};});
    await p.screenshot({path:SHOTS+'/model-editor-1440.png'});
    // scroll panel inside
    if(out.dialogs.model) { await p.evaluate(()=>{const panel=document.querySelector('.model-task-drawer__panel'); if(panel) panel.scrollTop=200;}); await sleep(200); out.dialogs.model.scrolled=await p.evaluate(()=>document.querySelector('.model-task-drawer__panel')?.scrollTop||0); }
    await p.keyboard.press('Escape'); await sleep(300);
  }
  // Shop admin
  await p.goto(BASE+'/web/#/shop',{waitUntil:'networkidle'}); await sleep(1300);
  await p.screenshot({path:SHOTS+'/shop-1440.png'});
  const adminBtn=p.locator('[data-shop-admin-open]').first();
  if(await adminBtn.count()){
    await adminBtn.click(); await p.waitForTimeout(1300);
    const prod=p.locator('[data-shop-admin-product="moderation"] [data-shop-admin-open-editor]').first();
    if(await prod.count()){
      await prod.click(); await p.waitForTimeout(1000);
      out.dialogs.shop=await p.evaluate(()=>{const e=document.querySelector('[data-shop-admin-editor]'); if(!e)return null; const panel=e.querySelector('.shop-modal__panel'); const body=e.querySelector('.shop-modal__body'); const r=panel?.getBoundingClientRect(); const cs=panel?getComputedStyle(panel):null; return {rect:r?.toJSON(), overflow:cs?.overflow, overflowY:cs?.overflowY, bodyScrollH:body?.scrollHeight, bodyClientH:body?.clientHeight, accent:getComputedStyle(panel,'::after').width, corner:getComputedStyle(panel,'::before').display};});
      await p.screenshot({path:SHOTS+'/shop-editor-1440.png'});
      await p.keyboard.press('Escape'); await sleep(300);
    }
  }
  // Palette popover
  await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(1200);
  await p.keyboard.press('Control+k'); await sleep(400);
  await p.screenshot({path:SHOTS+'/palette-1440.png'});
  out.dialogs.palette=await p.evaluate(()=>{const p=document.querySelector('.palette-panel'); if(!p)return null; const r=p.getBoundingClientRect(); const cs=getComputedStyle(p); return {rect:r.toJSON(), overflow:cs.overflow, accent:getComputedStyle(p,'::after').width, corner:getComputedStyle(p,'::before').display};});
  await p.keyboard.press('Escape'); await sleep(200);
  // Scope popover
  const scopeBtn=p.locator('.scope-trigger, button[aria-controls="scope-panel"]').first();
  if(await scopeBtn.count()){ await scopeBtn.click(); await sleep(350); await p.screenshot({path:SHOTS+'/scope-panel-1440.png'}); await p.keyboard.press('Escape'); await sleep(200); }
  await ctx.close();
 }
 // Mobile 390 & 320
 for (const w of [390,320]) {
  const {ctx,p}=await newPage(w,w===390?844:568,true);
  await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(1400);
  await p.screenshot({path:SHOTS+`/home-${w}.png`});
  out.views['home'+w]=await p.evaluate(()=>({overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(), brainOrder:getComputedStyle(document.querySelector('.nc-home-brain-frame')).order, progress:[...document.querySelectorAll('.nc-home-summary .nc-progress')].map(e=>({lines:e.innerText.split('\n').length, w:e.scrollWidth,cw:e.clientWidth,fs:getComputedStyle(e).fontSize})), brainW:document.querySelector('.nc-home-brain-frame')?.getBoundingClientRect().width}));
  await p.goto(BASE+'/web/#/modules',{waitUntil:'networkidle'}); await sleep(1400);
  await p.screenshot({path:SHOTS+`/modules-${w}.png`});
  out.views['modules'+w]=await p.evaluate(()=>({overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(), cols:[...document.querySelectorAll('.module-group .module-list')].map(l=>getComputedStyle(l).gridTemplateColumns.split(' ').length), toolbar:document.querySelector('.module-toolbar')?.getBoundingClientRect().height, toolbarOverflow:(()=>{const t=document.querySelector('.module-toolbar');return t?t.scrollWidth-t.clientWidth:null})(), checked:document.querySelector('.module-card-checked')?.innerText}));
  await p.goto(BASE+'/web/#/memory',{waitUntil:'networkidle'}); await sleep(1400);
  await p.screenshot({path:SHOTS+`/memory-${w}.png`});
  out.views['memory'+w]=await p.evaluate(()=>({overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth, mainOverflow:(()=>{const m=document.querySelector('.nc-main');return m?m.scrollWidth-m.clientWidth:null})(), n:document.querySelectorAll('.mem-item').length}));
  await ctx.close();
 }
 fs.writeFileSync('/tmp/opencode/final_gallery.json',JSON.stringify(out,null,2));
 console.log(JSON.stringify(out,null,2));
 await browser.close();
})();
