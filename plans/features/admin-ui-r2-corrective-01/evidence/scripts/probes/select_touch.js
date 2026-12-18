'use strict';
const {chromium}=require('playwright'); const fs=require('fs');
const BASE='http://127.0.0.1:8895'; const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const b=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader']});
 const ctx=await b.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1});
 const p=await ctx.newPage(); const errs=[]; p.on('pageerror',e=>errs.push(String(e)));
 await p.goto(BASE+'/web/#/',{waitUntil:'networkidle'}); await p.waitForTimeout(1300);
 // scroll to logs select
 await p.evaluate(()=>{ const m=document.querySelector('.nc-main'); const l=document.querySelector('#status-logs'); if(l) m.scrollTop=l.offsetTop-40; });
 await p.waitForTimeout(300);
 const info=await p.evaluate(()=>{ const s=[...document.querySelectorAll('select')].find(x=>x.getAttribute('aria-label')==='Уровень логов'); if(!s) return null; s.nextElementSibling.setAttribute('data-log-root','1'); return {options:s.options.length, root:s.nextElementSibling.className}; });
 const trg=p.locator('[data-log-root] .cui-ps-trigger').first();
 let box=await trg.boundingBox();
 if(box){ await p.touchscreen.tap(box.x+box.width/2, box.y+box.height/2); await sleep(500); }
 const open=await p.evaluate(()=>{ const root=document.querySelector('[data-log-root]'); const pop=root?.querySelector('.cui-ps-popup'); const r=pop?.getBoundingClientRect(); return {expanded:root?.querySelector('.cui-ps-trigger')?.getAttribute('aria-expanded'), popVisible:!!pop&&getComputedStyle(pop).display!=='none'&&getComputedStyle(pop).visibility!=='hidden', rect:r?{l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom)}:null, within:!!r&&r.left>=0&&r.right<=innerWidth+.5&&r.top>=0&&r.bottom<=innerHeight+.5, options:pop?.querySelectorAll('.cui-ps-option').length};});
 const opt=p.locator('[data-log-root] .cui-ps-option').filter({hasText:/^WARNING$/}).first();
 if(await opt.count()){ const ob=await opt.boundingBox(); if(ob) await p.touchscreen.tap(ob.x+ob.width/2, ob.y+ob.height/2); await sleep(500); }
 const picked=await p.evaluate(()=>{ const s=[...document.querySelectorAll('select')].find(x=>x.getAttribute('aria-label')==='Уровень логов'); return {value:s?.value, expanded:document.querySelector('[data-log-root] .cui-ps-trigger')?.getAttribute('aria-expanded'), oneNativeHidden:!!s?.classList.contains('nc-native-select-hidden')}; });
 const out={info,open,picked,errs}; fs.writeFileSync('/tmp/opencode/select_touch.json',JSON.stringify(out,null,2)); console.log(JSON.stringify(out,null,2)); await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
