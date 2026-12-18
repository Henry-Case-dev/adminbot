'use strict';
const {chromium}=require('playwright'); const fs=require('fs'); const path=require('path');
const BASE=process.env.FIXTURE_BASE || 'http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 await fetch(BASE+'/__test/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
 const runs=[];
 async function measure(kind, idx, page, doGoto){
   const errors=[]; const onErr=e=>errors.push(String(e)); const onConsole=m=>{if(m.type()==='error') errors.push(m.text().slice(0,150));};
   page.on('pageerror',onErr); page.on('console',onConsole);
   const t0=Date.now();
   if(doGoto) await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'});
   else await page.reload({waitUntil:'domcontentloaded'});
   const res=await page.evaluate(async ()=>{
     const wait=async(fn,timeout=8000)=>{ const s=performance.now(); while(performance.now()-s<timeout){ let v=false; try{v=fn();}catch(e){} if(v) return {ms:Math.round(performance.now()), value:v}; await new Promise(r=>setTimeout(r,20)); } return {ms:null, value:null}; };
     const out={};
     out.shell=await wait(()=>document.body.classList.contains('app-ready') && document.querySelector('.nc-main'));
     out.splashHidden=await wait(()=>{const el=document.querySelector('[data-boot-loading]'); return el && getComputedStyle(el).display==='none';});
     out.summary=await wait(()=>window.__adminbotVm && window.__adminbotVm.statusData && window.__adminbotVm.statusData.bot ? true : false);
     out.graphics=await wait(()=>!!(window.NeuralVendor && window.NeuralVendor.hasCanvasUI && window.NeuralVendor.hasCanvasUI()));
     location.hash='#/modules';
     await wait(()=>document.querySelector('.module-card'),5000);
     const inp=document.querySelector('.module-search');
     if(inp){ inp.value='саммар'; inp.dispatchEvent(new Event('input',{bubbles:true})); }
     const actionOk=await wait(()=>{ const inp=document.querySelector('.module-search'); const cards=document.querySelectorAll('.module-card'); return inp && inp.value==='саммар' && cards.length===1 ? true : false; },4000);
     out.action={ms:Math.round(performance.now()), value:!!actionOk.value};
     const entries=performance.getEntriesByType('resource');
     out.resourceSummary={count:entries.length, decodedBytes:entries.reduce((a,e)=>a+(e.decodedBodySize||0),0), transferBytes:entries.reduce((a,e)=>a+(e.transferSize||0),0), scripts:entries.filter(e=>e.name.endsWith('.js') || e.name.includes('.js?')).length, atlas:entries.some(e=>e.name.includes('prisma-atlas')), canvasUI:entries.some(e=>e.name.includes('canvas-ui'))};
     out.rawTemplateMoustache=/\{\{/.test(document.body.innerText||'') ? 1 : 0;
     out.actionValue=actionOk.value;
     try { history.replaceState(null, '', '#/'); } catch(e) {}
     return out;
   });
   page.removeListener('pageerror',onErr); page.removeListener('console',onConsole);
   res.kind=kind; res.idx=idx; res.wallMs=Date.now()-t0; res.errors=errors;
   runs.push(res);
   console.log(kind, idx, JSON.stringify({shell:res.shell.ms,summary:res.summary.ms,action:res.action.ms,graphics:res.graphics.ms,errs:res.errors.length}));
 }
 for(let i=0;i<5;i++){
   const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
   await measure('cold',i,page,true); await ctx.close();
 }
 {
   const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
   await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'}); await sleep(800); await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'}); await sleep(800);
   for(let i=0;i<5;i++) await measure('warm',i,page,false);
   await ctx.close();
 }
 function med(a){ const s=a.filter(x=>x!=null).sort((x,y)=>x-y); return s.length? s[Math.floor(s.length/2)] : null; }
 const out={generated_at:new Date().toISOString(), base:BASE, env:'local fixture, headless Chromium SwiftShader, 1440x900 DPR1', runs, medians:{}};
 for(const k of ['cold','warm']){ const r=runs.filter(x=>x.kind===k); out.medians[k]={shell:med(r.map(x=>x.shell.ms)), splashHidden:med(r.map(x=>x.splashHidden.ms)), summary:med(r.map(x=>x.summary.ms)), action:med(r.map(x=>x.action.ms)), graphics:med(r.map(x=>x.graphics.ms)), worstShell:Math.max(...r.map(x=>x.shell.ms||0)), worstSummary:Math.max(...r.map(x=>x.summary.ms||0))}; }
 fs.writeFileSync(path.resolve(__dirname, '..', '..', 'raw', 'launch_bench.json'),JSON.stringify(out,null,2));
 console.log(JSON.stringify(out.medians,null,2));
 console.log('raw moustache', runs.map(x=>x.timings? x.timings.rawTemplateMoustache : x.rawTemplateMoustache), 'errors', runs.map(x=>x.errors.length));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
