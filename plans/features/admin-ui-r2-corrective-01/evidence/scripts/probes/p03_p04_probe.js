'use strict';
const { chromium } = require('playwright');
const BASE='http://127.0.0.1:8895';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function post(path,body={}){const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
async function snap(page){return page.evaluate(()=>{
 const vm=window.__adminbotVm||{};
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect();const s=getComputedStyle(el);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&Number(s.opacity)>0;};
 const q=s=>document.querySelector(s);
 const frame=q('.nc-page-frame');
 return {
  ts:Math.round(performance.now()),
  vm:{statusData:!!vm.statusData, partial:vm.statusPartial, loading:vm.statusLoading, refreshing:vm.statusRefreshing, delayed:vm.statusDelayed, err:vm.statusError||null, detailErr:vm.statusDetailError||null, state:vm.neuralStatusState, label:vm.neuralStatusLabel, detail:vm.neuralStatusDetail, problem:vm.neuralStatusProblem, problemText:vm.neuralProblemText||null, detailBusy:vm.statusDetailBusy},
  dom:{line:q('.nc-status-line')?.innerText.replace(/\s+/g,' ').trim(), frameState:frame?.getAttribute('data-state'), waitNote:q('.nc-wait-note')?.innerText||null, wait:q('.nc-wait')?.innerText.replace(/\s+/g,' ').slice(0,80)||null, problem:q('.nc-problem')?.innerText.replace(/\s+/g,' ').trim()||null, errBanner:q('[data-status-error]')?.innerText.replace(/\s+/g,' ').trim()||null, retry:!!q('[data-status-retry],[data-status-error-retry]'), kpis:[...document.querySelectorAll('.nc-kpi__value')].map(e=>e.textContent.trim()), refresh:q('.nc-home-summary__head button')?.innerText.trim(), partialNote:q('.nc-detail-note')?.innerText.replace(/\s+/g,' ').trim()||null,
  spinners:Array.from(document.querySelectorAll('.spinner')).filter(vis).length,
  asciiSpinners:Array.from(document.querySelectorAll('.nc-wait neural-ascii .nc-ascii, .nc-wait pre')).filter(vis).length,
  checked:[...document.querySelectorAll('[data-status-checked-at],[data-status-version]')].map(e=>e.textContent.trim()),
  errCard:q('[data-status-error]')?.className||null
 }}
});}
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 const out={};
 // A: slow full, fast summary
 await post('/__test/reset',{}); await post('/__test/fault',{status_delay_ms:12000});
 {
  const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
  const reqs=[]; page.on('request',r=>{ if(r.url().includes('/api/status')) reqs.push(r.url().replace(BASE,'')); });
  const errs=[]; page.on('pageerror',e=>errs.push(String(e)));
  await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'});
  await sleep(900); const a1=await snap(page);
  // click refresh while full pending
  await page.click('.nc-home-summary__head button'); await sleep(200);
  const a2=await snap(page);
  // navigate away while full pending
  await page.click('.sidebar-link[title="Модули"]'); await sleep(500);
  const reqsAfterLeave=reqs.slice();
  await page.click('.sidebar-link[title="Статус"]'); await sleep(900);
  const a3=await snap(page);
  out.A={a1,a2,reqsAfterLeave,reqs,a3,errs}; await ctx.close();
 }
 // B: slow summary -> wait/delayed/timeout -> retry
 await post('/__test/reset',{}); await post('/__test/fault',{summary_delay_ms:12000});
 {
  const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
  const reqs=[]; page.on('request',r=>{ if(r.url().includes('/api/status')) reqs.push(r.url().replace(BASE,'')); });
  await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'});
  await sleep(700); const b1=await snap(page);
  await sleep(3000); const b2=await snap(page);
  await sleep(4200); const b3=await snap(page);
  await post('/__test/fault',{summary_delay_ms:0});
  await page.click('[data-status-retry],[data-status-error-retry]'); await sleep(800); const b4=await snap(page);
  out.B={b1,b2,b3,b4,reqs}; await ctx.close();
 }
 // C: 503 -> reason + retry -> recovery
 await post('/__test/reset',{}); await post('/__test/fault',{summary_http:503});
 {
  const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
  await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'}); await sleep(900); const c1=await snap(page);
  await post('/__test/fault',{summary_http:0});
  await page.click('[data-status-error-retry]'); await sleep(800); const c2=await snap(page);
  out.C={c1,c2}; await ctx.close();
 }
 // D: scope change while summary delayed -> late ignored, re-request
 await post('/__test/reset',{}); await post('/__test/fault',{summary_delay_ms:1500});
 {
  const ctx=await browser.newContext({viewport:{width:1440,height:900}}); const page=await ctx.newPage();
  const reqs=[]; page.on('request',r=>{ if(r.url().includes('/api/status')) reqs.push({url:r.url().replace(BASE,''),t:Math.round(performance.now())}); });
  await page.goto(BASE+'/web/#/',{waitUntil:'domcontentloaded'});
  await sleep(300);
  const before=await snap(page);
  const res=await page.evaluate(()=>{ const vm=window.__adminbotVm; if(!vm) return 'no-vm'; try{ vm.setActiveChat('-1001987654322'); const s1={epoch:vm.scopeEpoch, loading:vm.statusLoading, promise:!!vm._statusPromise}; return s1; }catch(e){ return String(e); } });
  await sleep(2500); const after=await snap(page);
  out.D={before,res,after,reqs}; await ctx.close();
 }
 console.log(JSON.stringify(out,null,2));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
