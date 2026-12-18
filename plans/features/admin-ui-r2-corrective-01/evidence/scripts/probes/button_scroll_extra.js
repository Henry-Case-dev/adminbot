'use strict';
const {chromium}=require('playwright'); const fs=require('fs');
const BASE='http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader']});
 const ctx=await b.newContext({viewport:{width:1440,height:900}}); const p=await ctx.newPage();
 const errs=[]; p.on('pageerror',e=>errs.push(String(e))); p.on('console',m=>{if(m.type()==='error') errs.push(m.text().slice(0,200));});
 const reqs=[]; p.on('request',r=>{ const u=r.url(); if(u.includes('/api/status')) reqs.push(u.replace(BASE,'')); });
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(900);
 const out={};
 // find refresh button and click with mouse down/up
 const btn=await p.evaluate(()=>{ const bs=[...document.querySelectorAll('button')].filter(x=>x.innerText.trim()==='Обновить'); return bs.map(x=>({cls:x.className,rect:x.getBoundingClientRect().toJSON(),visible:!!(x.offsetWidth||x.offsetHeight)})); });
 out.buttons=btn;
 const target=p.locator('.nc-home-summary button', {hasText:'Обновить'}).first();
 const box=await target.boundingBox();
 await p.evaluate(()=>{ window.__impEvents=[]; const mo=new MutationObserver(()=>{ const n=document.querySelectorAll('.nc-btn-impulse').length; if(n) window.__impEvents.push({t:Math.round(performance.now()),n}); }); mo.observe(document.body,{childList:true,subtree:true}); });
 reqs.length=0;
 if(box){ await p.mouse.move(box.x+box.width/2, box.y+box.height/2); await p.mouse.down(); await sleep(40); }
 out.duringDown=await p.evaluate(()=>({imp:document.querySelectorAll('.nc-btn-impulse').length, events:window.__impEvents.slice()}));
 if(box) await p.mouse.up();
 await sleep(550);
 out.afterClick=await p.evaluate(()=>({imp:document.querySelectorAll('.nc-btn-impulse').length, events:window.__impEvents.slice(), expandedLess:true}));
 await sleep(500);
 out.reqs=reqs;
 // keyboard button impulse: focus refresh, Enter
 reqs.length=0;
 await p.evaluate(()=>{ window.__impEvents=[]; });
 await target.focus(); await p.keyboard.press('Enter'); await sleep(80);
 out.kbdImp=await p.evaluate(()=>({imp:document.querySelectorAll('.nc-btn-impulse').length, events:window.__impEvents.slice()}));
 await sleep(600);
 out.kbdAfter=await p.evaluate(()=>({imp:document.querySelectorAll('.nc-btn-impulse').length, events:window.__impEvents.slice()}));
 out.kbdReqs=reqs;
 // typeahead in injected select
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(600);
 await p.evaluate(async()=>{
   const box=document.createElement('div'); box.id='ta'; box.style.cssText='position:fixed;left:20px;top:100px;width:240px;z-index:60;background:#101216';
   box.innerHTML='<select id="tasel" aria-label="Провайдер"><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="gemini">Gemini</option><option value="mistral">Mistral</option></select>';
   document.body.appendChild(box);
   for(let i=0;i<20;i++) await new Promise(r=>requestAnimationFrame(r));
 });
 const ta=p.locator('#ta .cui-ps-trigger'); await ta.click(); await sleep(180); await p.keyboard.type('mist'); await sleep(120);
 out.typeahead=await p.evaluate(()=>({expanded:document.querySelector('#ta .cui-ps-trigger')?.getAttribute('aria-expanded'), active:(document.querySelector('#ta .cui-ps-option[aria-selected="true"], #ta .cui-ps-option.is-active')?.innerText||'').trim(), opts:[...document.querySelectorAll('#ta .cui-ps-option')].map(o=>({t:o.innerText,sel:o.getAttribute('aria-selected'),aria:o.getAttribute('aria-activedescendant')}))}));
 await p.keyboard.press('Enter'); await sleep(150); out.typeaheadPick=await p.evaluate(()=>document.getElementById('tasel').value);
 await p.evaluate(()=>document.getElementById('ta').remove());
 // clean scroll logs test + input cancel
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(800);
 await p.evaluate(()=>{
   window.__ss=[]; window.__sa=0;
   if(window.NeuralVendor?.snapshot){ const orig=window.NeuralVendor.snapshot; window.NeuralVendor.snapshot=function(el,ex){ const t=el?(el.tagName+'.'+String(el.className||'').split(/\s+/).slice(0,2).join('.')):'null'; window.__ss.push(t); return orig.apply(this,arguments); }; }
   window.__smo=new MutationObserver(()=>{const n=document.querySelectorAll('.nc-scroll-overlay').length; if(n) window.__sa=Math.max(window.__sa,n);});
   window.__smo.observe(document.body,{childList:true,subtree:true});
 });
 // scroll into logs precisely
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); m.scrollTop=l.offsetTop-40; m.dispatchEvent(new Event('scroll')); });
 await sleep(200);
 await p.evaluate(()=>{ window.__ss=[]; window.__sa=0; });
 for(let i=1;i<=10;i++){ await p.evaluate(i=>{ const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); m.scrollTop=l.offsetTop-40+i*30; m.dispatchEvent(new Event('scroll')); }, i); await sleep(35); }
 await sleep(250);
 out.logsClean=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-scroll-overlay').length, snaps:window.__ss.slice(), maxActive:window.__sa, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length}));
 // input focus cancels scroll overlay at top section: scroll there, trigger transition, focus input
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); m.scrollTop=0; m.dispatchEvent(new Event('scroll')); });
 await sleep(150);
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); m.scrollTop=350; m.dispatchEvent(new Event('scroll')); const i=document.querySelector('#status-logs input'); if(i){ i.focus(); i.dispatchEvent(new Event('input',{bubbles:true})); } });
 await sleep(350);
 out.inputCancel=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-scroll-overlay').length, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length, activeTag:document.activeElement?.tagName}));
 // 50 slow transitions cleanup
 await p.evaluate(()=>{ window.__decOverlayMax=0; window.__decTimes=[]; window.__decCv=0; window.__smo2=new MutationObserver(()=>{ const ovs=[...document.querySelectorAll('.nc-decrypt-overlay')]; window.__decOverlayMax=Math.max(window.__decOverlayMax,ovs.length); ovs.forEach(o=>{ if(!o.__seen){ o.__seen=true; const r=o.getBoundingClientRect(); window.__decTimes.push({t:performance.now(),w:Math.round(r.width),h:Math.round(r.height),x:Math.round(r.x),y:Math.round(r.y)}); } }); }); window.__smo2.observe(document.body,{childList:true,subtree:true}); });
 const routes=['#/','#/modules','#/ai','#/memory','#/shop'];
 for(let i=0;i<50;i++){ await p.evaluate(r=>{location.hash=r;}, routes[i%routes.length]); await sleep(170); }
 await sleep(900);
 out.trans50=await p.evaluate(()=>({overlays:document.querySelectorAll('.nc-decrypt-overlay,.nc-vendor-overlay,.nc-scroll-overlay').length, maxActive:window.__decOverlayMax, created:window.__decTimes.length, sample:window.__decTimes.slice(0,6), decArrays:(window.NeuralScene.current?.decrypts||[]).length, scrollItems:(window.NeuralScene.current?.vendor?.scrollItems||[]).length, reveals:(window.NeuralScene.current?.vendor?.revealCleanups||[]).length, owner:window.NeuralScene.current?._transitionOwner, canvases:document.querySelectorAll('canvas').length}));
 out.errs=errs;
 fs.writeFileSync('/tmp/opencode/button_scroll_extra.json',JSON.stringify(out,null,2));
 console.log(JSON.stringify(out,null,2)); await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
