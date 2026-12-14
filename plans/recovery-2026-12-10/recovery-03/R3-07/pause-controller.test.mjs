import test from 'node:test';
import assert from 'node:assert/strict';
import { createPauseController } from './pause-controller.mjs';

const repo = '/workspace/adminbot';
const scope = (rows, focus = null) => ({ tasks: rows, focus: focus ? { task_id: focus } : null });
const rows = [
  { id: 'T1', status: 'IN_PROGRESS', assignment: { child_session: 'ses_child', role: 'Builder' }, blocked_by: [] },
  { id: 'T2', status: 'READY', assignment: null, blocked_by: ['T1'] },
];

function makeStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    map,
    async get(key) { return map.get(key); },
    async set(key, value) { map.set(key, value); },
    async remove(key) { map.delete(key); },
  };
}

function makeSession({ infos = {}, wait = async () => {}, interrupt = async () => ({ interrupted: true }), prompt = async () => ({}), list = async () => ({ data: [] }) } = {}) {
  return {
    calls: { interrupt: [], prompt: [], list: [] },
    async get({ sessionID }) {
      const info = infos[sessionID];
      if (!info) throw new Error('not found');
      return { data: info };
    },
    async wait(args) { return wait(args); },
    async interrupt(args) { this.calls.interrupt.push(args); return interrupt(args); },
    async prompt(args) { this.calls.prompt.push(args); return prompt(args); },
    async list(args) { this.calls.list.push(args); return list(args); },
  };
}

function baseInfos(extra = {}) {
  return {
    ses_root: { id: 'ses_root', agent: 'Orchestrator', directory: repo },
    ses_child: { id: 'ses_child', parentID: 'ses_root', agent: 'Builder', directory: repo },
    ...extra,
  };
}

function makeController({ storage, session, jobs = [], cancelJob = null, removeShell = null, decide = () => ({ ok: true }), state = { backend: 'sqlite', scope: scope(rows), workflow: 'Status: in_progress' }, agent = 'Orchestrator' } = {}) {
  let currentJobs = jobs;
  return createPauseController({
    repo,
    storage,
    session,
    listJobs: async () => currentJobs,
    cancelJob: cancelJob ?? (async (id) => { currentJobs = currentJobs.filter((j) => j.id !== id); }),
    removeShell: removeShell ?? (async (id) => { currentJobs = currentJobs.filter((j) => (j.shellID ?? j.id) !== id); }),
    stateReader: async () => state,
    decide: () => decide(state),
    agent,
  });
}

test('pause writes the marker before the first interrupt', async () => {
  const order = [];
  const storage = makeStorage();
  const originalSet = storage.set;
  storage.set = async (k, v) => { order.push('marker'); return originalSet(k, v); };
  const session = makeSession({ infos: baseInfos() });
  const originalInterrupt = session.interrupt;
  session.interrupt = async (a) => { order.push(`interrupt:${a.sessionID}`); return originalInterrupt.call(session, a); };
  const ctl = makeController({ storage, session });
  const r = await ctl.pause('ses_root', { reason: 'test' });
  assert.equal(r.paused, true);
  assert.equal(order[0], 'marker');
  assert.equal(order[1], 'interrupt:ses_root');
  const marker = await ctl.readPause();
  assert.equal(marker.paused, true);
  assert.equal(marker.rootSessionID, 'ses_root');
});

test('pause stops root, child, subagent, shell and codemode without duplicates', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const removed = [];
  const cancelled = [];
  const ctl = makeController({
    storage,
    session,
    jobs: [
      { kind: 'subagent', id: 'ses_child', childSessionID: 'ses_child', status: 'running' },
      { kind: 'shell', id: 'job_shell', shellID: 'sh_1', status: 'running' },
      { kind: 'codemode', id: 'job_code', status: 'running' },
    ],
    cancelJob: async (id) => { cancelled.push(id); },
    removeShell: async (id) => { removed.push(id); },
  });
  const r = await ctl.pause('ses_root');
  const stop = JSON.parse(r.stop);
  assert.ok(session.calls.interrupt.some((a) => a.sessionID === 'ses_root'));
  assert.ok(session.calls.interrupt.some((a) => a.sessionID === 'ses_child'));
  assert.deepEqual(removed, ['sh_1']);
  assert.deepEqual(cancelled, ['job_code']);
  assert.equal(new Set(stop.interrupted.map((x) => x.sessionID)).size, stop.interrupted.length);
  assert.equal(stop.unknown.length, 0);
});

test('resume stays paused while a job is still running', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  let jobs = [{ kind: 'codemode', id: 'job_code', status: 'running' }];
  const ctl = makeController({
    storage,
    session,
    jobs,
    cancelJob: async () => { /* still running */ },
  });
  await ctl.pause('ses_root');
  const r = await ctl.resume('ses_root');
  assert.equal(r.paused, true);
  assert.equal(r.prompted, false);
  assert.match(r.text, /отложено/);
  assert.equal((await ctl.readPause()).paused, true);
  assert.equal(session.calls.prompt.length, 0);
});

test('resume admits one deterministic turn, clears the marker, and does not duplicate', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const ctl = makeController({ storage, session, jobs: [] });
  const paused = await ctl.pause('ses_root');
  const first = await ctl.resume('ses_root');
  assert.equal(first.paused, false);
  assert.equal(first.prompted, true);
  assert.equal(session.calls.prompt.length, 1);
  assert.match(session.calls.prompt[0].id, /^msg_[0-9a-f]{24}$/);
  assert.equal(session.calls.prompt[0].delivery, 'queue');
  assert.equal(session.calls.prompt[0].resume, true);
  assert.equal(await ctl.readPause(), null);
  const second = await ctl.resume('ses_root');
  assert.equal(second.paused, false);
  assert.equal(second.prompted, false);
  assert.equal(session.calls.prompt.length, 1);
  // The pause id is still available in the first result for audit.
  assert.equal(first.pauseID, paused.pauseID);
});

test('resume releases a non-runnable workflow without a model turn', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const ctl = makeController({ storage, session, jobs: [], decide: () => ({ ok: false, reason: 'no-actionable-work' }) });
  await ctl.pause('ses_root');
  const r = await ctl.resume('ses_root');
  assert.equal(r.paused, false);
  assert.equal(r.prompted, false);
  assert.match(r.text, /Продолжать нечего/);
  assert.equal(session.calls.prompt.length, 0);
  assert.equal(await ctl.readPause(), null);
});

test('a new controller restores the marker after a simulated restart', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const a = makeController({ storage, session });
  await a.pause('ses_root');
  const b = makeController({ storage, session: makeSession({ infos: baseInfos() }) });
  assert.equal(await b.pausedNow(), true);
  const status = await b.status('ses_root');
  assert.equal(status.paused, true);
  assert.match(status.text, /Пауза/);
});

test('resume from a missing root clears the pause and does not prompt', async () => {
  const storage = makeStorage();
  const infos = baseInfos();
  const session = makeSession({ infos });
  const ctl = makeController({ storage, session });
  await ctl.pause('ses_root');
  delete infos.ses_root; // root deleted after pause
  const other = { id: 'ses_other', agent: 'Orchestrator', directory: repo };
  infos.ses_other = other;
  const r = await ctl.resume('ses_other');
  assert.equal(r.paused, false);
  assert.equal(r.prompted, false);
  assert.match(r.text, /недоступна/);
  assert.equal(session.calls.prompt.length, 0);
  assert.equal(await ctl.readPause(), null);
});

test('idempotent pause keeps one marker and stops work again', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const ctl = makeController({ storage, session });
  const first = await ctl.pause('ses_root');
  const second = await ctl.pause('ses_root');
  assert.equal(first.pauseID, second.pauseID);
  assert.equal((await ctl.readPause()).pauseID, first.pauseID);
  assert.ok(session.calls.interrupt.length >= 2);
});

test('non-canonical session is rejected', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: { ses_foreign: { id: 'ses_foreign', agent: 'Orchestrator', directory: '/other/project' } } });
  const ctl = makeController({ storage, session });
  await assert.rejects(() => ctl.pause('ses_foreign'), /canonical project root/);
  assert.equal(session.calls.interrupt.length, 0);
  assert.equal((await ctl.readPause()), null);
});

test('a failed resume admission keeps the marker for a safe retry', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos(), prompt: async () => { throw new Error('admission failed'); } });
  const ctl = makeController({ storage, session, jobs: [] });
  await ctl.pause('ses_root');
  await assert.rejects(() => ctl.resume('ses_root'), /admission failed/);
  assert.equal((await ctl.readPause()).paused, true);
  assert.equal(session.calls.prompt.length, 1);
});

test('unreadable storage fails closed for automatic continuation', async () => {
  const storage = { async get() { throw new Error('unavailable'); }, async set() {}, async remove() {} };
  const ctl = makeController({ storage, session: makeSession({ infos: baseInfos() }) });
  assert.equal(await ctl.pausedNow(), true);
});

test('status never exposes the stored snapshot or assignment details', async () => {
  const storage = makeStorage();
  const session = makeSession({ infos: baseInfos() });
  const ctl = makeController({ storage, session, jobs: [{ kind: 'codemode', id: 'job_code', status: 'running' }] });
  await ctl.pause('ses_root');
  const r = await ctl.status('ses_root');
  const text = JSON.stringify(r);
  assert.equal(text.includes('T1'), false);
  assert.equal(text.includes('ses_child'), false);
  assert.equal(text.includes('job_code'), false);
});
