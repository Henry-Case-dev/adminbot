'use strict';
/* Round-1 corrective status probe: real quick-projection merge + repeated
 * full 503, hidden abort clear/resume, first error states, stale severity and
 * 401 poll-timer stop. Writes raw/round2_status.json. */
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.FIXTURE_BASE || 'http://127.0.0.1:8895';
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function post(p, body) {
  const r = await fetch(BASE + p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  return r.json();
}
const snap = p => p.evaluate(() => {
  const vm = window.__adminbotVm || {}; const d = vm.statusData || {};
  return { has: !!vm.statusData, partial: vm.statusPartial, busy: vm.statusDetailBusy,
    err: vm.statusError || null, detailErr: vm.statusDetailError || null,
    state: vm.neuralStatusState, label: vm.neuralStatusLabel,
    detail: vm.neuralStatusDetail, problemText: vm.neuralProblemText || '',
    keys: Object.keys(d).filter(k => d[k] != null),
    random: d.random, experience: d.experience, intents: d.intents,
    permsoc: d.permsoc,
    buckets: Array.isArray(d.uptime && d.uptime.buckets) ? d.uptime.buckets.length : null,
    context: d.context,
    llmOk: (d.llm || []).map(x => x.health && x.health.status),
    timer: !!vm.statusTimer, authLocked: !!vm.authLocked,
    frame: document.querySelector('.nc-page-frame')?.getAttribute('data-state'),
    modelsText: document.querySelector('.nc-models .nc-empty')?.innerText || '',
    waitText: (document.querySelector('.nc-wait')?.innerText || '').replace(/\s+/g, ' ').slice(0, 100),
    waitIndicators: document.querySelectorAll('.nc-wait .nc-ascii-recipe').length,
    partialNotes: [...document.querySelectorAll('.nc-detail-note')].map(e => e.innerText.replace(/\s+/g, ' ').trim()),
    errorCard: (document.querySelector('[data-status-error]')?.innerText || '').replace(/\s+/g, ' ').slice(0, 220) };
});
(async () => {
  const b = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--disable-dev-shm-usage'] });
  const out = { base: BASE };
  const mk = async () => {
    const c = await b.newContext({ viewport: { width: 1440, height: 900 } });
    const p = await c.newPage(); const errs = [];
    p.on('pageerror', e => errs.push(String(e)));
    return { c, p, errs };
  };
  // 1. Merge with real quick shape (empty buckets/pending permsoc/global context/heavy null) + repeated full 503.
  await post('/__test/reset', {});
  {
    const { c, p, errs } = await mk();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1200);
    const full = await snap(p);
    await post('/__test/fault', { status_http: 503 });
    const reqs = []; p.on('request', r => { if (r.url().includes('/api/status')) reqs.push(r.url().replace(BASE, '')); });
    await p.evaluate(() => window.__adminbotVm.refreshNeuralStatus()); await sleep(550); const fail1 = await snap(p);
    await p.evaluate(() => window.__adminbotVm.refreshNeuralStatus()); await sleep(550); const fail2 = await snap(p);
    await post('/__test/fault', { status_http: 0 });
    await p.evaluate(() => window.__adminbotVm.refreshNeuralStatus()); await sleep(900); const recovered = await snap(p);
    out.merge = { full, fail1, fail2, recovered, reqs, errs };
    await c.close();
  }
  // 2. Hidden during slow full: clears busy; visible resumes and reconciles.
  await post('/__test/reset', {}); await post('/__test/fault', { status_delay_ms: 8000 });
  {
    const { c, p, errs } = await mk();
    const reqs = []; p.on('request', r => { if (r.url().includes('/api/status')) reqs.push(r.url().replace(BASE, '')); });
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(900);
    const before = await snap(p);
    await p.evaluate(() => { try { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); } catch (e) {} document.dispatchEvent(new Event('visibilitychange')); });
    await sleep(180); const hidden = await snap(p);
    await post('/__test/fault', { status_delay_ms: 0, status_http: 503 });
    const reqBefore = reqs.length;
    await p.evaluate(() => { try { Object.defineProperty(document, 'hidden', { value: false, configurable: true }); } catch (e) {} document.dispatchEvent(new Event('visibilitychange')); });
    await sleep(800); const visible = await snap(p);
    out.hidden = { before, hidden, visible, reqBefore, reqAfter: reqs.length, errs };
    await c.close();
  }
  // 3. Initial 503 error: no contradictory loading text; first wait single indicator.
  await post('/__test/reset', {}); await post('/__test/fault', { summary_http: 503 });
  {
    const { c, p, errs } = await mk();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(900);
    out.err503 = { state: await snap(p), errs };
    await c.close();
  }
  // 4. Stale telemetry uses warning severity and age copy, not red "unavailable".
  await post('/__test/reset', {}); await post('/__test/fault', { status_stale: true });
  {
    const { c, p, errs } = await mk();
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(1100);
    out.stale = { state: await snap(p), errs };
    await c.close();
  }
  // 4b. First wait + delayed: one indicator, neutral state, no ghost data.
  await post('/__test/reset', {});
  {
    const { c, p, errs } = await mk();
    await p.route('**/api/status/summary', async r => { await sleep(5500); await r.continue(); });
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(600);
    const early = await snap(p);
    await p.evaluate(() => {});
    await sleep(2900);
    const delayed = await snap(p);
    out.firstWait = { early, delayed, errs };
    await c.close();
  }
  // 5. 401 stops status poll timer.
  await post('/__test/reset', {});
  {
    const { c, p, errs } = await mk();
    await p.route('**/api/status/summary', r => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"expired"}' }));
    await p.goto(BASE + '/web/#/', { waitUntil: 'domcontentloaded' });
    await p.waitForSelector('.app-shell'); await sleep(900);
    out.auth401 = { state: await snap(p), errs };
    await c.close();
  }
  fs.writeFileSync(path.resolve(__dirname, '..', '..', 'raw', 'round2_status.json'), JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 1).slice(0, 4000));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
