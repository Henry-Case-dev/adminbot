'use strict';
const {chromium}=require('playwright'); const fs=require('fs');
const BASE='http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader']});
 const ctx=await b.newContext({viewport:{width:1440,height:900}}); const p=await ctx.newPage();
 const errs=[]; p.on('pageerror',e=>errs.push(String(e))); p.on('console',m=>{if(m.type()==='error')errs.push(m.text().slice(0,200));});
 await p.route(/(canvas-ui\.js|html2canvas\.min\.js|prisma-atlas\.png)/, async route=>{ await sleep(10000); route.continue(); });
 const t0=Date.now();
 await p.goto(BASE+'/web/#/modules',{waitUntil:'domcontentloaded'});
 await p.waitForSelector('[data-boot-loading]',{state:'attached',timeout:3000});
 await p.waitForFunction(()=>document.body.classList.contains('app-ready'),{timeout:8000});
 const shellMs=Date.now()-t0;
 const early=await p.evaluate(()=>({
   appReady:document.body.classList.contains('app-ready'),
   splashVisible:getComputedStyle(document.querySelector('[data-boot-loading]')).display!=='none',
   modules:document.querySelectorAll('.module-card').length,
   canvasUI:!!(window.CanvasUI), capture:!!window.html2canvas, atlasReady:!!window.NeuralScene?.current?.atlasReady,
   enhancedNative:document.querySelectorAll('.nc-native-select-root').length,
   selects:document.querySelectorAll('select').length,
   search:!!document.querySelector('.module-search')
 }));
 // real action while graphics still pending: type search
 await p.locator('.module-search').fill('саммар');
 await sleep(150);
 const action=await p.evaluate(()=>({value:document.querySelector('.module-search').value, shown:document.querySelectorAll('.module-card').length, title:document.querySelector('.module-card .module-title')?.innerText}));
 // open workspace settings with form while graphics pending (click card open)
 const openBtn=p.locator('.module-card [data-module-open]').first();
 if(await openBtn.count()){ await openBtn.click(); await sleep(400); }
 // wait until delayed graphics arrive
 await p.waitForFunction(()=>document.querySelectorAll('.nc-native-select-root').length>0,{timeout:14000}).catch(()=>{});
 const after=await p.evaluate(()=>({
   canvasUI:!!window.CanvasUI, capture:!!window.html2canvas, atlasReady:!!window.NeuralScene?.current?.atlasReady,
   enhancedNative:document.querySelectorAll('.nc-native-select-root').length,
   nativeSelects:document.querySelectorAll('select').length,
   scene: window.NeuralScene?.stats? window.NeuralScene.stats(): null
 }));
 const out={shellMs, tReady:Date.now()-t0, early, action, after, errs};
 fs.writeFileSync('/tmp/opencode/p02_graphics10.json',JSON.stringify(out,null,2));
 console.log(JSON.stringify(out,null,2)); await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
