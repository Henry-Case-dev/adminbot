'use strict';
const { chromium } = require('playwright');
const BASE=process.env.FIXTURE_BASE || 'http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function post(path,body={}){const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 const out={};
 await post('/__test/reset',{});
 const ctx=await browser.newContext({viewport:{width:1440,height:900}});
 await ctx.addInitScript(()=>{ try{ localStorage.setItem('neural.vhs','0'); }catch(e){} });
 const page=await ctx.newPage();
 const errs=[]; page.on('pageerror',e=>errs.push(String(e.stack||e))); page.on('console',m=>{if(m.type()==='error') errs.push('CONSOLE '+m.text().slice(0,300));});
 await page.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(1200);
 // wrap snapshot after load
 await page.evaluate(()=>{
   window.__snapLog=[];
   let nv=window.NeuralVendor;
   if(nv && nv.snapshot){ const orig=nv.snapshot; nv.snapshot=function(el,extra){ let target=el?(el.tagName+'.'+String(el.className||'').split(/\s+/).slice(0,2).join('.')):'null'; window.__snapLog.push(target); return orig.apply(this,arguments); }; }
   window.__pointerMoves=0;
   document.addEventListener('pointermove', e=>{ if(!e.isTrusted) window.__pointerMoves++; }, true);
   window.__changeCount=0;
   document.addEventListener('change', ()=>{ window.__changeCount++; }, true);
 });
 const vhs0=await page.evaluate(()=>{
  const box=document.querySelector('.nc-vhs'); const out=document.querySelector('.nc-vhs-output'); const shell=document.querySelector('.app-shell');
  const cs=box?getComputedStyle(box):null; const co=out?getComputedStyle(out):null;
  return {buttons:document.querySelectorAll('.nc-vhs-btn').length, vhsTextButtons:[...document.querySelectorAll('button')].filter(b=>(b.innerText||'').trim()==='VHS').length,
   box:box?{cls:box.className,opacity:cs.opacity,vis:cs.visibility,before:getComputedStyle(box,'::before').display,after:getComputedStyle(box,'::after').display,track:document.querySelector('.nc-vhs__track')?getComputedStyle(document.querySelector('.nc-vhs__track')).display:null}:null,
   out:out?{vis:co.visibility,disp:co.display,op:co.opacity}:null, dataVhs:shell?.getAttribute('data-vhs'), vmNeuralVhs:window.__adminbotVm?.neuralVhs, snapCount:window.__snapLog.length, snapLog:window.__snapLog.slice(0,10)};
 });
 // invalidate + mutation stress
 await page.evaluate(()=>{ window.NeuralScene.current.invalidateVhs(); });
 const inv=await page.evaluate(()=>({outVis:document.querySelector('.nc-vhs-output')?.style.visibility, base:getComputedStyle(document.querySelector('.nc-vhs'),'::before').display}));
 for(let i=0;i<10;i++){ await page.evaluate((i)=>{ const d=document.createElement('span'); d.textContent='m'+i; d.style.display='none'; document.querySelector('.nc-home-summary').appendChild(d); setTimeout(()=>d.remove(),80); }, i); await sleep(160); }
 const mut=await page.evaluate(()=>{
  const box=document.querySelector('.nc-vhs'); const out=document.querySelector('.nc-vhs-output'); const cs=box?getComputedStyle(box):null; const co=out?getComputedStyle(out):null;
  return {boxOpacity:cs?.opacity, before:getComputedStyle(box,'::before').display, outVis:out?.style.visibility, outComputedVis:co?.visibility, outDisp:co?.display, snapCount:window.__snapLog.length};
 });
 // brain metrics
 const brain=await page.evaluate(()=>{
  const sc=window.NeuralScene.current; const img=sc.atlas;
  const seq=[]; const saved=sc.brainFrame;
  for(let k=0;k<=64;k++){ sc._drawBrain(k/8,true); seq.push(sc.brainFrame); }
  sc.brainFrame=saved;
  const repeats=[]; for(let i=1;i<seq.length;i++) if(seq[i]===seq[i-1]) repeats.push(i);
  const c=document.querySelector('[data-neural-brain-noise]');
  let noiseVar=0; if(c&&c.getContext){ const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let min=255,max=0; for(let i=0;i<d.length;i+=4){ const v=d[i+1]; if(v<min)min=v; if(v>max)max=v;} noiseVar=max-min; }
  const bc=document.querySelector('[data-neural-brain]'); let brainPix=0; if(bc){ const d=bc.getContext('2d').getImageData(0,0,bc.width,bc.height).data; for(let i=3;i<d.length;i+=4) if(d[i]>20) brainPix++; }
  return {atlas:img?{w:img.naturalWidth,h:img.naturalHeight,src:img.src.split('?')[1]}:null, frames:window.NeuralScene.brainFrames,
   seqLen:seq.length, unique:new Set(seq).size, repeats, first10:seq.slice(0,10), last:seq.slice(-3),
   noise:!!c, noiseW:c?.width, noiseH:c?.height, noiseRange:noiseVar, brainPixels:brainPix,
   canvasStyle:bc?{blend:getComputedStyle(bc).mixBlendMode,filter:getComputedStyle(bc).filter}:null};
 });
 // off/reduced static VHS checks
 await page.evaluate(()=>window.__adminbotVm.setNeuralQuality('off')); await sleep(250);
 const off=await page.evaluate(()=>{ const box=document.querySelector('.nc-vhs'); const out=document.querySelector('.nc-vhs-output'); const cs=box?getComputedStyle(box):null; const co=out?getComputedStyle(out):null;
  return {quality:document.querySelector('.app-shell')?.getAttribute('data-quality'), boxOpacity:cs?.opacity, boxVis:cs?.visibility, beforeDisplay:getComputedStyle(box,'::before').display, afterAnim:getComputedStyle(box,'::after').animationName, trackAnim:document.querySelector('.nc-vhs__track')?getComputedStyle(document.querySelector('.nc-vhs__track')).animationName:null, outDisplay:co?.display, outVis:co?.visibility, sceneEffective:window.NeuralScene.current._mode(), frames:window.NeuralScene.stats().frames}; });
 await sleep(700); const off2=await page.evaluate(()=>window.NeuralScene.stats().frames);
 await page.evaluate(()=>window.__adminbotVm.setNeuralQuality('auto')); await sleep(600);
 await page.emulateMedia({reducedMotion:'reduce'}); await sleep(500);
 const reduced=await page.evaluate(()=>{ const box=document.querySelector('.nc-vhs'); const cs=getComputedStyle(box); const m=window.NeuralScene.current._mode(); const f1=window.NeuralScene.stats().frames; return {mode:m, boxOpacity:cs.opacity, boxVis:cs.visibility, before:getComputedStyle(box,'::before').display, afterAnim:getComputedStyle(box,'::after').animationName, outDisplay:document.querySelector('.nc-vhs-output')?getComputedStyle(document.querySelector('.nc-vhs-output')).display:null, frames:f1}; });
 await sleep(700); const reduced2=await page.evaluate(()=>window.NeuralScene.stats().frames);
 await page.emulateMedia({reducedMotion:'no-preference'}); await sleep(500);

 // snapshot local isolation test
 const snap=await page.evaluate(async()=>{
  const target=document.querySelector('.nc-home-summary');
  const beforeStyles=[...document.querySelectorAll('style')].map(s=>s.textContent).join('').length;
  const links=[...document.querySelectorAll('link[rel=stylesheet]')].map(l=>l.disabled);
  const input=document.createElement('input'); input.value='SECRET'; input.style.position='absolute'; input.style.left='20px'; input.style.top='20px'; input.style.width='80px'; input.style.height='24px'; target.appendChild(input);
  const price=document.createElement('span'); price.setAttribute('data-price','1'); price.textContent='999 XTR'; price.style.position='absolute'; price.style.left='120px'; price.style.top='20px'; target.appendChild(price);
  const snapCv=await window.NeuralVendor.snapshot(target,{scale:1});
  const tr=target.getBoundingClientRect(); const sx=snapCv.width/tr.width, sy=snapCv.height/tr.height;
  const ctx=snapCv.getContext('2d'); const ir=input.getBoundingClientRect(), pr=price.getBoundingClientRect();
  const alphaAt=(r)=>ctx.getImageData(Math.max(0,Math.floor((r.left-tr.left+2)*sx)),Math.max(0,Math.floor((r.top-tr.top+2)*sy)),2,2).data[3];
  const afterStyles=[...document.querySelectorAll('style')].map(s=>s.textContent).join('').length;
  const linksAfter=[...document.querySelectorAll('link[rel=stylesheet]')].map(l=>l.disabled);
  input.remove(); price.remove();
  return {w:snapCv.width,h:snapCv.height, inputAlpha:alphaAt(ir), priceAlpha:alphaAt(pr), stylesUnchanged:beforeStyles===afterStyles, linksUnchanged:JSON.stringify(links)===JSON.stringify(linksAfter)};
 });

 // scroll + decrypt + select + button tests on status page
 await page.evaluate(()=>window.__adminbotVm.setNeuralQuality('auto')); await sleep(200);
 await page.evaluate(()=>window.scrollTo(0,0));
 const preScrollSnap=await page.evaluate(()=>{window.__preSnap=window.__snapLog.length; return window.__preSnap;});
 const main=page.locator('.nc-main');
 await page.evaluate(()=>{ window.__main=document.querySelector('.nc-main'); });
 // scroll down smoothly
 const scrollLog=[];
 await page.evaluate(()=>{ window.__scrollOverlays=[]; const ov=new MutationObserver(()=>{ document.querySelectorAll('.nc-scroll-overlay').forEach(o=>{ if(!o.__seen){o.__seen=true; window.__scrollOverlays.push({t:Math.round(performance.now()), rect:o.getBoundingClientRect().toJSON(), vis:o.style.visibility, cls:o.className});} }); }); ov.observe(document.body,{childList:true,subtree:true}); });
 for(let i=0;i<18;i++){ await page.evaluate((i)=>{ const m=document.querySelector('.nc-main'); m.scrollTop += 140; m.dispatchEvent(new Event('scroll')); }, i); await sleep(45); }
 await sleep(250);
 const duringScroll=await page.evaluate(()=>({overlays:[...document.querySelectorAll('.nc-scroll-overlay')].map(o=>({rect:o.getBoundingClientRect().toJSON(),vis:o.style.visibility})), scrollOverlays:(window.__scrollOverlays||[]).slice(0,5), snaps:window.__snapLog.slice(window.__preSnap||0), mainRect:document.querySelector('.nc-main').getBoundingClientRect().toJSON(), mainScrollH:document.querySelector('.nc-main').scrollHeight}));
 await sleep(1300);
 const afterScroll=await page.evaluate(()=>({overlays:document.querySelectorAll('.nc-scroll-overlay').length, snaps:window.__snapLog.length}));
 // redirect to logs area? scroll bottom
 await page.evaluate(()=>{ const m=document.querySelector('.nc-main'); m.scrollTop=m.scrollHeight; m.dispatchEvent(new Event('scroll')); }); await sleep(800);
 const logsScroll=await page.evaluate(()=>({overlays:[...document.querySelectorAll('.nc-scroll-overlay')].map(o=>({rect:o.getBoundingClientRect().toJSON()})), snaps:window.__snapLog.slice(-4), logsRect:document.querySelector('#status-logs')?.getBoundingClientRect().toJSON()}));
 // decrypt navigate modules
 await page.evaluate(()=>{ window.__decryptSeen=[]; new MutationObserver(()=>{ document.querySelectorAll('.nc-decrypt-overlay').forEach(o=>{ if(!o.__seen){o.__seen=true; window.__decryptSeen.push({t:Math.round(performance.now()), rect:o.getBoundingClientRect().toJSON()});} }); }).observe(document.body,{childList:true,subtree:true}); });
 await page.click('.sidebar-link[title="Модули"]');
 await sleep(120); const decMid=await page.evaluate(()=>({count:document.querySelectorAll('.nc-decrypt-overlay').length, seen:window.__decryptSeen||[], pm:window.__pointerMoves}));
 await sleep(900); const decEnd=await page.evaluate(()=>({count:document.querySelectorAll('.nc-decrypt-overlay').length, seen:window.__decryptSeen||[], pm:window.__pointerMoves, snaps:window.__snapLog.slice(-4), frameTitle:document.querySelector('.nc-frame__title')?.innerText, toolbarOverlay:!!document.querySelector('.nc-decrypt-overlay')}));
 // select
 await sleep(500);
 const selBefore=await page.evaluate(()=>({enhanced:document.querySelectorAll('.nc-native-select-root').length, nativeHidden:document.querySelectorAll('select.nc-native-select-hidden').length}));
 // click first enhanced trigger
 const trg=page.locator('.nc-top-quality .cui-ps-trigger').first();
 await trg.click(); await sleep(350);
 const selOpen=await page.evaluate(()=>{ const root=document.querySelector('.nc-top-quality'); const pop=root?.querySelector('.cui-ps-popup'); const cv=root?.querySelector('.cui-ps-canvas'); const tr=root?.querySelector('.cui-ps-trigger');
  return {expanded:tr?.getAttribute('aria-expanded'), popup:!!pop, popupVisible:pop?getComputedStyle(pop).visibility!=='hidden'&&getComputedStyle(pop).display!=='none'&&getComputedStyle(pop).opacity!=='0':false, canvas:!!cv, canvasSize:cv?[cv.width,cv.height]:null, sceneOwner:window.NeuralScene.current._transitionOwner, options:pop?pop.querySelectorAll('.cui-ps-option').length:0}; });
 await page.keyboard.press('Escape'); await sleep(250);
 const selEsc=await page.evaluate(()=>{ const tr=document.querySelector('.nc-top-quality .cui-ps-trigger'); return {expanded:tr?.getAttribute('aria-expanded'), owner:window.NeuralScene.current._transitionOwner}; });
 // select open & choose second option if exists
 await trg.click(); await sleep(200);
 const opt=page.locator('.nc-top-quality .cui-ps-option').nth(1); let selChosen=null;
 if(await opt.count()){ await opt.click(); await sleep(300); selChosen=await page.evaluate(()=>({change:window.__changeCount, expanded:document.querySelector('.nc-top-quality .cui-ps-trigger')?.getAttribute('aria-expanded')})); }
 // button impulse
 const btnCount=await page.evaluate(()=>{ const b=[...document.querySelectorAll('.nc-home-summary__head button')][0]; if(!b) return {err:'no btn'};
   window.__btnClicks=0; b.addEventListener('click',()=>window.__btnClicks++);
   b.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:0,clientY:0,button:0,pointerType:'mouse'}));
   return {impulseImmediately:document.querySelectorAll('.nc-btn-impulse').length, clickCount:window.__btnClicks}; });
 await sleep(350); const btnAfter=await page.evaluate(()=>({impulseAfter:document.querySelectorAll('.nc-btn-impulse').length, clickCount:window.__btnClicks}));
 // hidden tab simulate via visibility?
 const hiddenTest=await page.evaluate(async()=>{ const sc=window.NeuralScene.current; const before={running:sc.running, frames:window.NeuralScene.stats().frames};
   Object.defineProperty(document,'hidden',{configurable:true,get:()=>true}); Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'}); document.dispatchEvent(new Event('visibilitychange'));
   const mid={running:sc.running}; const f=window.NeuralScene.stats().frames; await new Promise(r=>setTimeout(r,700)); const after=window.NeuralScene.stats().frames;
   Object.defineProperty(document,'hidden',{configurable:true,get:()=>false}); Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'visible'}); document.dispatchEvent(new Event('visibilitychange'));
   await new Promise(r=>setTimeout(r,400)); const resumed=window.NeuralScene.stats().frames;
   return {before,mid,stoppedDelta:after-f,resumedDelta:resumed-after, runningAfter:window.NeuralScene.current.running}; });
 out.main={vhs0,inv,mut,brain,off,off2,reduced,reduced2,snap,duringScroll,afterScroll,logsScroll,decMid,decEnd,selBefore,selOpen,selEsc,selChosen,btnCount,btnAfter,hiddenTest,errs};
 // static fallback context: block atlas
 const ctx2=await browser.newContext({viewport:{width:1440,height:900}});
 await ctx2.route(/prisma-atlas\.png/, r=>r.abort());
 const p2=await ctx2.newPage(); const e2=[]; p2.on('pageerror',e=>e2.push(String(e)));
 await p2.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await sleep(1200);
 const fallback=await p2.evaluate(()=>{ const bc=document.querySelector('[data-neural-brain]'); let pix=0; if(bc){ const d=bc.getContext('2d').getImageData(0,0,bc.width,bc.height).data; for(let i=3;i<d.length;i+=4) if(d[i]>20) pix++; }
  return {atlasReady:window.NeuralScene.current.atlasReady, staticFile:'/static/neural/brain/prisma-static.png?v=7', brainPixels:pix, noise:!!document.querySelector('[data-neural-brain-noise]')}; });
 await ctx2.close();
 out.fallback=fallback; out.fallbackErrors=e2;
 console.log(JSON.stringify(out,null,2));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
