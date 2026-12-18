'use strict';
const {chromium}=require('playwright'); const fs=require('fs');
const BASE='http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader']});
 const p=await b.newPage({viewport:{width:1440,height:900}}); const errs=[]; p.on('pageerror',e=>errs.push(String(e))); p.on('console',m=>{if(m.type()==='error')errs.push(m.text().slice(0,150));});
 await fetch(BASE+'/__test/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await p.waitForTimeout(1200);
 await p.evaluate(()=>{
   window.__snap=[]; if(window.NeuralVendor?.snapshot){const o=window.NeuralVendor.snapshot; window.NeuralVendor.snapshot=function(el,x){ window.__snap.push(el?(el.tagName+'.'+String(el.className||'').split(/\s+/).slice(0,2).join('.')):'null'); return o.apply(this,arguments); };}
 });
 async function sample(label){
   return await p.evaluate(label=>{
     const box=document.querySelector('.nc-vhs'); const out=document.querySelector('.nc-vhs-output');
     const cs=box?getComputedStyle(box):null; const before=box?getComputedStyle(box,'::before'):null; const after=box?getComputedStyle(box,'::after'):null;
     const track=document.querySelector('.nc-vhs__track'); const tr=track?getComputedStyle(track):null;
     const co=out?getComputedStyle(out):null;
     let outVariance=null, outAlphaPixels=null, outputContext='none';
     if(out){ try{ const c2=out.getContext('2d'); if(c2){ outputContext='2d'; const d=c2.getImageData(0,0,Math.min(out.width,256),Math.min(out.height,144)).data; let mn=255,mx=0; outAlphaPixels=0; for(let i=3;i<d.length;i+=4){ if(d[i]>0) outAlphaPixels++; if(d[i]<mn)mn=d[i]; if(d[i]>mx)mx=d[i]; } outVariance=mx-mn; } else if(out.getContext('webgl2')) outputContext='webgl2'; }catch(e){} }
     const outCv=out;
     const stats=window.NeuralScene?.stats?window.NeuralScene.stats():null;
     return {label, hasEngine:box?.classList.contains('has-engine'), boxOpacity:cs?.opacity, boxVis:cs?.visibility, beforeDisplay:before?.display, beforeOpacity:before?.opacity, afterDisplay:after?.display, afterOpacity:after?.opacity, afterAnim:after?.animationName, trackDisplay:tr?.display, trackAnim:tr?.animationName, outPresent:!!out, outDisplay:co?.display, outVis:co?.visibility, outOpacity:co?.opacity, outSize:out?[out.width,out.height]:null, outputContext, outAlphaPixels, outVariance, sceneFrames:stats?.frames, sceneEffective:stats?.effective, brainFrame:stats?.brainFrame, snaps:window.__snap.length, snapLast:window.__snap.slice(-3)};
   },label);
 }
 const s0=await sample('start');
 await sleep(30000);
 const s30=await sample('after_30s_idle');
 // 10s DOM updates every 150ms
 for(let i=0;i<66;i++){
   await p.evaluate(i=>{ const host=document.querySelector('.nc-home-summary'); if(!host) return; const d=document.createElement('span'); d.setAttribute('data-vhs-stress','1'); d.textContent='x'+i; d.style.display='none'; host.appendChild(d); setTimeout(()=>d.remove(),70); }, i);
   await sleep(150);
 }
 await sleep(250);
 const s40=await sample('after_10s_mutations');
 // click route and back ensure remains
 await p.evaluate(()=>{ location.hash='#/modules'; }); await sleep(800); const sMod=await sample('modules_route');
 await p.evaluate(()=>{ location.hash='#/'; }); await sleep(800); const sHome=await sample('home_return');
 const out={samples:[s0,s30,s40,sMod,sHome],errs}; fs.writeFileSync('/tmp/opencode/vhs_endurance.json',JSON.stringify(out,null,2));
 console.log(JSON.stringify(out,null,2)); await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
