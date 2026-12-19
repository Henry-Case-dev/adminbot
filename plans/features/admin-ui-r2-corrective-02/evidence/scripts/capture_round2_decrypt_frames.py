#!/usr/bin/env python3
"""Capture normal-speed shader overlay phase frames for Memory route, command
palette shell and model-task drawer header (real candidate + local fixture)."""
import subprocess, time, sys, json, base64, pathlib, urllib.request
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path('/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-02-423ea4196431-7b98cfb0')
EV = ROOT / 'plans/features/admin-ui-r2-corrective-02/evidence'
SHOTS = EV / 'shots'; RAW = EV / 'raw'
PORT = 8961
BASE = f'http://127.0.0.1:{PORT}/web/'
API = f'http://127.0.0.1:{PORT}'
ARGS = ['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-dev-shm-usage']
HOOK = """(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts) {
    if (type === 'webgl2') opts = Object.assign({}, opts || {}, { preserveDrawingBuffer: true });
    return orig.call(this, type, opts);
  };
})();"""
def post(path, body=b'{}'):
    req = urllib.request.Request(API + path, data=body, headers={'Content-Type':'application/json'}, method='POST')
    try: return urllib.request.urlopen(req, timeout=5).read().decode()
    except Exception as e: return str(e)

srv = subprocess.Popen([sys.executable, str(EV/'scripts/fixture_server.py'), '--port', str(PORT)],
                       stdout=open('/tmp/opencode/decrypt_frames_fixture.log','w'), stderr=subprocess.STDOUT)
time.sleep(1.2)
out = {}
try:
  with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', args=ARGS)
    post('/__test/reset')
    c = b.new_context(viewport={'width':1440,'height':900})
    c.add_init_script(HOOK)
    pg = c.new_page(); errs=[]; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(BASE, wait_until='domcontentloaded')
    pg.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
    pg.wait_for_timeout(2600)
    pg.evaluate("""() => {
      window.__revFrames = [];
      const orig = window.NeuralVendor.createDecryptReveal;
      window.NeuralVendor.createDecryptReveal = function(elements, opts) {
        const inst = orig.apply(this, arguments);
        if (inst && inst.setReveal) {
          const os = inst.setReveal.bind(inst);
          let lastProg = -1;
          inst.setReveal = function(prog, x, y, mr) {
            const r = os(prog, x, y, mr);
            if (Math.abs(prog - lastProg) >= 0.07 || prog >= 1) {
              lastProg = prog;
              try {
                const oc = elements.output;
                const sc = document.createElement('canvas');
                sc.width = Math.min(600, oc.width); sc.height = Math.min(400, oc.height);
                const sx = sc.getContext('2d'); sx.drawImage(oc, 0, 0, sc.width, sc.height);
                const d = sx.getImageData(0, 0, sc.width, sc.height).data;
                let full=0, zero=0, semi=0, sum=0;
                for (let i=0;i<d.length;i+=4){const a=d[i+3]; sum+=a; if(a===0)zero++; else if(a>=250)full++; else semi++;}
                const n = d.length/4;
                if (zero === n) return r;
                let src=null;
                try { const s=elements.source; const sd=s.getContext('2d').getImageData(0,0,s.width,s.height).data;
                  let sz=0,ss=0,sf=0; for(let i=3;i<sd.length;i+=4){const a=sd[i]; if(a===0)sz++; else if(a>=250)sf++; else ss++;}
                  const sn=sd.length/4; src={w:s.width,h:s.height,zero:+(sz/sn).toFixed(2),semi:+(ss/sn).toFixed(2),full:+(sf/sn).toFixed(2)};
                } catch(e2){}
                window.__revFrames.push({prog:+prog.toFixed(2), target:String(elements.content.className||'').slice(0,70),
                  outW:oc.width, outH:oc.height, full:+(full/n).toFixed(2), semi:+(semi/n).toFixed(2), zero:+(zero/n).toFixed(2),
                  meanA:+(sum/n/255).toFixed(2), src, png: oc.toDataURL('image/jpeg',0.82)});
              } catch(e) { window.__revFrames.push({prog:+prog.toFixed(2), err:String(e)}); }
            }
            return r;
          };
        }
        return inst;
      };
    }""")
    def drain(tag):
      frames = pg.evaluate("() => { const f=window.__revFrames||[]; window.__revFrames=[]; return f; }")
      meta=[]
      for i,f in enumerate(frames):
        m={k:v for k,v in f.items() if k!='png'}
        if f.get('png'):
          path = SHOTS / f'round2_decrypt_{tag}_{i:02d}_p{int(round(f["prog"]*100)):02d}.jpg'
          path.write_bytes(base64.b64decode(f['png'].split(',',1)[1])); m['file']=path.name
        meta.append(m)
      return {'frames':meta, 'distinctProgress': sorted(set(x.get('prog') for x in meta if 'prog' in x))}
    # Memory route via real sidebar click
    pg.locator('.sidebar-link', has_text='Память').first.click()
    pg.wait_for_timeout(1400)
    out['decrypt_memory'] = drain('memory')
    out['decrypt_memory']['settled'] = pg.evaluate("() => ({overlays:document.querySelectorAll('.nc-decrypt-overlay').length, items:NeuralScene.current.vendor.revealItems.length})")
    pg.screenshot(path=str(SHOTS/'round2_decrypt_memory_clear_1440.jpg'), type='jpeg', quality=78)
    # Palette shell
    pg.keyboard.press('Control+k'); pg.wait_for_timeout(950)
    out['decrypt_palette'] = drain('palette')
    out['decrypt_palette']['typing'] = pg.evaluate("() => ({palette:!!document.querySelector('.palette-panel'), active:document.activeElement?.id, overlays:document.querySelectorAll('.nc-decrypt-overlay').length, inputRect:(()=>{const i=document.querySelector('#palette-input'); if(!i) return null; const r=i.getBoundingClientRect(); return {w:Math.round(r.width),h:Math.round(r.height)};})()})")
    pg.keyboard.type('модул'); pg.wait_for_timeout(150)
    out['decrypt_palette']['typed'] = pg.evaluate("() => ({value:document.querySelector('#palette-input')?.value, overlays:document.querySelectorAll('.nc-decrypt-overlay').length, results:document.querySelectorAll('.palette-row').length})")
    pg.keyboard.press('Escape'); pg.wait_for_timeout(450)
    # Model drawer
    pg.locator('.sidebar-link', has_text='ИИ').first.click(); pg.wait_for_timeout(700)
    pg.locator('button', has_text='Открыть →').first.click(); pg.wait_for_timeout(1200)
    pg.evaluate("() => { window.__revFrames = []; }")
    btn = pg.locator('.model-task-row button', has_text='Настроить').first
    out['model_drawer_button'] = btn.count()
    if btn.count():
      btn.click(); pg.wait_for_timeout(900)
      out['decrypt_model_drawer'] = drain('model_drawer')
      out['decrypt_model_drawer']['dialog'] = pg.evaluate("() => ({dialog:!!document.querySelector('.model-task-drawer__panel'), items:NeuralScene.current.vendor.revealItems.length})")
      pg.keyboard.press('Escape'); pg.wait_for_timeout(450)
    out['errors'] = errs[:8]
    c.close(); b.close()
finally:
  try: srv.terminate()
  except Exception: pass
(RAW/'decrypt_frames.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps({k:({kk:vv for kk,vv in out[k].items() if kk!='frames'} | {'frames':[{kk:vv for kk,vv in f.items() if kk!='png'} for f in out[k].get('frames',[])]}) for k in out if k.startswith('decrypt_')}, ensure_ascii=False, indent=1)[:6000])
