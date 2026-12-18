'use strict';
const { chromium } = require('playwright');
const BASE='http://127.0.0.1:8895';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function post(path,body={}){const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
async function visState(page){return page.evaluate(()=>{
 const app=document.querySelector('#app'); const splash=document.querySelector('.boot-splash');
 const cs=app?getComputedStyle(app):null; const ss=splash?getComputedStyle(splash):null;
 let moust=0, controls=0;
 if(app){ const w=document.createTreeWalker(app,NodeFilter.SHOW_TEXT); let n; while(n=w.nextNode()){ if(n.nodeValue&&n.nodeValue.includes('{{')){ const p=n.parentElement; const r=p.getBoundingClientRect(); const s=getComputedStyle(p); if(r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden') moust++; }} }
 if(app){ document.querySelectorAll('button,input,textarea,select,a[href]').forEach(e=>{ if(app.contains(e)){ const r=e.getBoundingClientRect(); const s=getComputedStyle(e); if(r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden') controls++; }}); }
 const fb=document.querySelector('[data-boot-fallback]'); const fbVis=!!(fb && !fb.hidden && getComputedStyle(fb).display!=='none');
 return {readyState:document.readyState, ts:Math.round(performance.now()), appDisplay:cs?cs.display:null, appVcloak:app?app.hasAttribute('v-cloak'):null, moustache:moust, visibleControls:controls,
  splashVisible:!!(splash&&ss.display!=='none'&&ss.visibility!=='hidden'), splashText:(document.querySelector('.boot-splash__text')||{}).innerText||null,
  fallback: fbVis?fb.innerText.replace(/\s+/g,' ').trim():null, appReady:document.body.classList.contains('app-ready'), shell:!!document.querySelector('.app-shell')};
});}
async function scenario(browser,label,opts){
 const context=await browser.newContext({viewport:{width:1440,height:900}});
 const page=await context.newPage();
 const errs=[]; page.on('pageerror',e=>errs.push(String(e)));
 if(opts.delay) for(const [pat,ms] of opts.delay){ await page.route(pat, async route=>{ await sleep(ms); await route.continue(); }); }
 if(opts.abort) for(const pat of opts.abort) await page.route(pat, route=>route.abort());
 if(opts.prefs) await context.addInitScript(p=>{ try{Object.keys(p).forEach(k=>localStorage.setItem(k,p[k]));}catch(e){} }, opts.prefs);
 await page.goto(BASE+'/web/'+(opts.hash||'#/'), {waitUntil:'commit'});
 const samples=[];
 for(const t of opts.times||[300,1200,2500,4000]){ await sleep(t-(samples.length?samples[samples.length-1].at:0)); const s=await visState(page); s.at=t; samples.push(s); }
 let extra=null;
 if(opts.act) extra=await opts.act(page);
 if(opts.shot) await page.screenshot({path:'/tmp/opencode/'+opts.shot});
 await context.close();
 return {label,samples,extra,errs};
}
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']});
 await post('/__test/reset',{});
 const out=[];
 out.push(await scenario(browser,'delay app.js 3s',{delay:[[/\/web\/app\.js/,3000]],times:[400,1500,3400,4600]}));
 out.push(await scenario(browser,'delay vue 3s',{delay:[[/vue\.global/,3000]],times:[500,1600,3600,4800]}));
 out.push(await scenario(browser,'delay neural.css 3s',{delay:[[/neural\.css/,3000]],times:[500,1600,3600,4800]}));
 out.push(await scenario(browser,'abort app.js',{abort:[/\/web\/app\.js/],times:[300,900,1600]}));
 out.push(await scenario(browser,'abort graphics',{abort:[/canvas-ui\.js/,/html2canvas\.min\.js/],times:[600,1500,2500],act:async page=>page.evaluate(()=>{
   return {shell:!!document.querySelector('.app-shell'), selects:document.querySelectorAll('select').length, enhanced:document.querySelectorAll('.nc-native-select-root').length,
     canvasUI:window.NeuralVendor&&window.NeuralVendor.hasCanvasUI(), capture:window.NeuralVendor&&window.NeuralVendor.hasCapture(),
     vue:!!window.__adminbotVm, statusData:!!(window.__adminbotVm&&window.__adminbotVm.statusData), vhsBase:!!document.querySelector('.nc-vhs')};
 })}));
 // delay graphics 3s
 out.push(await scenario(browser,'delay graphics 3s',{delay:[[/canvas-ui\.js/,3000],[/html2canvas\.min\.js/,3000]],times:[600,1600,3600,4600],act:async page=>page.evaluate(()=>({ready:document.body.classList.contains('app-ready'), selects:document.querySelectorAll('select').length, enhanced:document.querySelectorAll('.nc-native-select-root').length, canvasUI:window.NeuralVendor&&window.NeuralVendor.hasCanvasUI(), capture:window.NeuralVendor&&window.NeuralVendor.hasCapture()}))}));
 console.log(JSON.stringify(out,null,2));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
