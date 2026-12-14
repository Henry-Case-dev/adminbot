# R3-07 staging patch: pause/resume in `runtime.mjs`

Status: **staging only, not applied**. Owner config, product code, queue and VPS untouched.

The patch is against `/etc/opencode/plugins/continuation-guard/runtime.mjs` (v8.0.0).
It adds a repo-scoped persistent pause marker, blocks every automatic resume path,
stops active sessions through the real V2 API, and resumes with reconciliation.
It does not edit task status, checkpoint, assignments or any owner-authored prompt.

Copy `pause-core.mjs` next to `runtime.mjs` first.

## 1. Imports

```js
import { queueProgress, closed, deliveryRecorded, acceptanceState, taskIndex,
  certifiedReadyQueueIds, focusScope, evaluateWork } from './core.mjs';
// add:
import { pauseStorageKey, isPaused, makePauseRecord, normalizeSnapshot,
  reconcileSnapshot, stopPlan, resumeGate, resumeMessageID,
  PAUSE_RESUME_TEXT, pauseSummary } from './pause-core.mjs';
```

## 2. Module state (near `let s=empty(),disposed=false,...`)

```js
const pauseKey = pauseStorageKey(repo);
let pauseRecord = null;
let pauseReadError = false;
let pauseSkipLogged = false;
let pausing = false;
```

## 3. Storage helpers (place after `async function save()`)

```js
async function readPause() {
  try {
    const raw = await ctx.storage.get(pauseKey);
    let value = raw;
    if (typeof value === 'string') {
      try { value = JSON.parse(value); } catch { value = null; }
    }
    pauseRecord = value && typeof value === 'object' && !Array.isArray(value) ? value : null;
    pauseReadError = false;
  } catch {
    // Fail closed: an unreadable marker must not license an automatic resume.
    pauseRecord = null;
    pauseReadError = true;
  }
  return pauseRecord;
}
async function writePause(record) {
  pauseRecord = record;
  await ctx.storage.set(pauseKey, record);
  pauseReadError = false;
}
async function clearPause() {
  if (typeof ctx.storage.remove === 'function') await ctx.storage.remove(pauseKey);
  else await ctx.storage.set(pauseKey, { ...(pauseRecord ?? {}), paused: false, clearedAt: now() });
  pauseRecord = null;
  pauseReadError = false;
}
async function pausedNow() {
  if (pauseReadError) return true;
  if (pauseRecord !== null) return isPaused(pauseRecord);
  const loaded = await readPause();
  if (pauseReadError) return true; // fail closed after a failed read
  return isPaused(loaded);
}
```

## 4. Block every automatic resume path

### `check()`

After `const cfg=await config();lastConfig=cfg;if(!cfg.enabled)return;` insert:

```js
if (pausing || await pausedNow()) {
  if (!pauseSkipLogged) {
    pauseSkipLogged = true;
    await logEvent('paused-skip-auto-resume', { sessionId: s.armedSessionId ?? null });
  }
  return;
}
pauseSkipLogged = false;
```

### `notifyLiveness()`

First line of the function body:

```js
if (pausing || await pausedNow()) return;
```

### `modelContext()`

After the report-instruction block and before `if(!cfg.enabled||!coordinator)return;`:

```js
if (pausing || await pausedNow()) return;
```

This prevents arming/clearing guard state while paused. It does not block the
owner's own `session.prompt`: the OpenCode server still runs a manual turn.

### `workflow_tasks` mutation fence

In the tool `execute`, after `const readOnly=[...].includes(input.action);`:

```js
if (!readOnly && await pausedNow()) {
  throw Error('WORKFLOW_PAUSED: workflow is paused by the owner; no state mutation. Read-only inspect is allowed; resume first.');
}
```

This is defense in depth: an Orchestrator turn started manually while paused can
read (`list/get/dispatch/export/integrity/diagnose`) but cannot `add/update/claim/
bind/finish/recover/adopt/init/begin/checkpoint/intake/focus/presentation`.

## 5. Pause / resume / status methods

Add before `return {init,check,onEvent,modelContext,promptAdmission,dashboard,getState:...}`:

```js
async function sessionInfo(sessionID) {
  const raw = await bounded(ctx.session.get({ sessionID }), 10000, 'pause-session');
  return raw?.data ?? raw;
}
async function verifiedRoot(sessionID) {
  const seen = new Set();
  let id = sessionID;
  for (;;) {
    if (typeof id !== 'string' || !id || seen.has(id) || seen.size >= 64)
      throw Error('Pause requires a verified session');
    seen.add(id);
    const info = await sessionInfo(id);
    if (!info || info.id !== id) throw Error('Pause requires a verified session');
    if (!info.parentID) {
      if (!sessionMatches(info, id, repo, String(info.agent || '')))
        throw Error('Pause requires the canonical project root');
      return info;
    }
    id = info.parentID;
  }
}
async function listJobs(rootID) {
  const api = ctx.experimental?.job?.list ?? ctx.client?.experimental?.job?.list;
  if (typeof api !== 'function') return [];
  try {
    const r = await bounded(api.call(ctx.experimental?.job ?? ctx.client.experimental.job,
      { sessionID: rootID, descendants: true }), 10000, 'pause-job-list');
    return Array.isArray(r) ? r : (r?.data ?? []);
  } catch { return []; }
}
async function knownChildren(rootID) {
  const ids = new Set(Object.keys(s.childSessions ?? {}));
  if (typeof ctx.session.list === 'function') {
    try {
      const r = await bounded(ctx.session.list({ directory: repo, parentID: rootID, limit: 100 }),
        10000, 'pause-list');
      const rows = Array.isArray(r) ? r
        : (r?.items ?? r?.data?.items ?? r?.sessions ?? r?.data?.sessions ?? []);
      for (const item of rows)
        if (typeof item?.id === 'string' && item.parentID === rootID) ids.add(item.id);
    } catch {}
  }
  return [...ids];
}
async function runningSessions(ids) {
  const active = [];
  await Promise.all(ids.filter(Boolean).map(async (id) => {
    const ac = new AbortController();
    try { await bounded(ctx.session.wait({ sessionID: id }, { signal: ac.signal }), 1200, 'pause-wait', ac); }
    catch { active.push(id); }
  }));
  return active;
}
async function cancelJobs(rootID, result) {
  const api = ctx.experimental?.job?.cancel ?? ctx.client?.experimental?.job?.cancel;
  const shell = ctx.client?.shell?.remove;
  const jobs = await listJobs(rootID);
  const seen = new Set([
    ...(result.cancelled ?? []).map((x) => `job:${x.id}`),
    ...(result.removed ?? []).map((x) => `shell:${x.id}`),
    ...(result.unknown ?? []).map((x) => `${x.kind}:${x.id}`),
  ]);
  for (const job of jobs) {
    if (String(job.status ?? '').toLowerCase() !== 'running') continue;
    // Subagent jobs are sessions; stopWork already interrupted them.
    if (job.kind === 'subagent') continue;
    if (job.kind === 'shell') {
      const id = job.shellID ?? job.id;
      if (seen.has(`shell:${id}`)) continue;
      seen.add(`shell:${id}`);
      if (typeof shell !== 'function') { result.unknown.push({ kind: 'shell', id }); continue; }
      try { await bounded(shell.call(ctx.client.shell, { id, location: { directory: repo } }), 10000, 'pause-shell'); result.removed.push({ id }); }
      catch (e) { result.failed.push({ kind: 'shell', id, error: safeError(e) }); }
      continue;
    }
    if (seen.has(`job:${job.id}`)) continue;
    seen.add(`job:${job.id}`);
    if (typeof api !== 'function') { result.unknown.push({ kind: job.kind ?? 'job', id: job.id }); continue; }
    try { await bounded(api.call(ctx.experimental?.job ?? ctx.client.experimental.job, { id: job.id }), 10000, 'pause-job'); result.cancelled.push({ id: job.id, kind: job.kind ?? 'unknown' }); }
    catch (e) { result.failed.push({ kind: 'job', id: job.id, error: safeError(e) }); }
  }
}
async function stopWork(rootID) {
  const jobs = await listJobs(rootID);
  const children = await knownChildren(rootID);
  const actions = stopPlan({ rootSessionID: rootID, childSessionIDs: children, jobs });
  const result = { at: now(), attempted: actions.length, interrupted: [], cancelled: [], removed: [], failed: [], unknown: [] };
  for (const action of actions.filter(a => a.kind === 'session')) {
    try {
      const r = await bounded(ctx.session.interrupt({ sessionID: action.sessionID }), 10000, 'pause-interrupt');
      result.interrupted.push({ sessionID: action.sessionID, role: action.role, interrupted: r?.interrupted ?? null });
    } catch (e) { result.failed.push({ kind: 'session', sessionID: action.sessionID, error: safeError(e) }); }
  }
  await cancelJobs(rootID, result);
  // one bounded second pass catches work spawned while the root was interrupted
  await cancelJobs(rootID, result);
  return result;
}

async function pauseStatus(sessionID) {
  const current = await verifiedRoot(sessionID);
  const record = await readPause();
  const rootID = isPaused(record) ? record.rootSessionID : current.id;
  let active = [];
  let jobs = [];
  try { jobs = await listJobs(rootID); } catch {}
  try { active = await runningSessions([rootID, ...(await knownChildren(rootID))]); } catch {}
  const summary = pauseSummary(record, {
    activeSessions: active,
    runningJobs: jobs.filter(j => String(j.status ?? '').toLowerCase() === 'running').map(j => j.id),
  });
  return {
    text: summary.text,
    paused: summary.paused,
    pauseID: summary.pauseID ?? '',
    pausedAt: summary.pausedAt ?? 0,
    reason: summary.reason ?? '',
    changed: false,
    prompted: false,
    stop: '',
    active: JSON.stringify(summary.activeSessions ?? []),
  };
}

async function pause(sessionID, { reason } = {}) {
  const info = await verifiedRoot(sessionID);
  const existing = await readPause();
  if (isPaused(existing)) {
    pausing = true;
    let stop;
    try {
      s.suspended = true; s.suspendedAt = now(); s.pendingOwnerPrompt = false; s.lastSucceededAt = 0;
      await save();
      stop = await stopWork(existing.rootSessionID);
      if (info.id !== existing.rootSessionID) {
        const extra = await stopWork(info.id);
        stop.interrupted.push(...extra.interrupted);
        stop.cancelled.push(...extra.cancelled);
        stop.removed.push(...extra.removed);
        stop.failed.push(...extra.failed);
        stop.unknown.push(...extra.unknown);
      }
      existing.stop = stop;
      await writePause(existing);
    } finally { pausing = false; }
    await logEvent('workflow-pause-idempotent', { sessionId: info.id, pauseID: existing.pauseID, failed: stop.failed.length, unknown: stop.unknown.length });
    return { text: pauseSummary(existing).text, paused: true, pauseID: existing.pauseID, pausedAt: existing.pausedAt, reason: existing.reason, changed: false, prompted: false, stop: JSON.stringify(stop), active: '' };
  }

  const data = await stateReader(repo).catch(() => null);
  const snapshot = data?.scope ? normalizeSnapshot(data.scope, data.workflow) : null;
  const record = makePauseRecord({ rootSessionID: info.id, reason: reason || 'Остановка владельцем', by: 'owner', snapshot });
  pausing = true;
  // Close the in-flight check() window before any await. Fail closed even if
  // the marker write fails: an unreadable/unwritable control state must not
  // silently allow automatic continuation.
  s.suspended = true; s.suspendedAt = now(); s.pendingOwnerPrompt = false; s.lastSucceededAt = 0;
  try {
    await writePause(record);                  // marker first: no new auto-resume
    await save();                              // fence in-flight check()
    const stop = await stopWork(info.id);
    record.stop = stop;
    await writePause(record);
    await logEvent('workflow-paused', {
      sessionId: info.id, pauseID: record.pauseID, attempted: stop.attempted,
      interrupted: stop.interrupted.length, failed: stop.failed.length, unknown: stop.unknown.length,
    });
    return { text: pauseSummary(record).text, paused: true, pauseID: record.pauseID, pausedAt: record.pausedAt, reason: record.reason, changed: false, prompted: false, stop: JSON.stringify(stop), active: '' };
  } finally { pausing = false; }
}

async function resume(sessionID) {
  const current = await verifiedRoot(sessionID); // validates the canonical project
  const record = await readPause();
  if (!isPaused(record)) {
    return { text: 'Workflow не на паузе', paused: false, pauseID: '', pausedAt: 0, reason: '', changed: false, prompted: false, stop: '', active: '' };
  }
  const cfg = await config();
  let target = null;
  try { target = await sessionInfo(record.rootSessionID); } catch {}
  if (!target || target.id !== record.rootSessionID || target.parentID ||
      !sessionMatches(target, record.rootSessionID, repo, String(target.agent || '')) ||
      String(target.agent || '').toLowerCase() !== cfg.agent.toLowerCase()) {
    await clearPause();
    s.suspended = false; s.pendingOwnerPrompt = false; s.lastSucceededAt = 0; await save();
    await logEvent('workflow-resume-root-unavailable', { sessionId: current.id, pauseID: record.pauseID });
    return { text: 'Исходная сессия паузы недоступна; пауза снята. Продолжите в текущей сессии.', paused: false, pauseID: record.pauseID, pausedAt: record.pausedAt, reason: '', changed: true, prompted: false, stop: '', active: '' };
  }

  const data = await stateReader(repo).catch(() => null);
  const currentSnapshot = data?.scope ? normalizeSnapshot(data.scope, data.workflow) : null;
  const diff = reconcileSnapshot(record.snapshot, currentSnapshot);
  const jobs = await listJobs(target.id);
  const runningJobIDs = jobs.filter(j => String(j.status ?? '').toLowerCase() === 'running').map(j => j.id);
  const active = await runningSessions([target.id, ...(await knownChildren(target.id))]);
  const decision = data?.backend === 'sqlite' ? evaluateWork(data.scope, data.workflow) : { ok: false, reason: 'workflow-unavailable' };
  const gate = resumeGate({ record, activeSessionIDs: active, runningJobIDs, decision });

  if (!gate.ok) {
    const stop = await stopWork(target.id);
    const reasonText = gate.reason === 'jobs-running' ? 'фоновые jobs ещё выполняются'
      : gate.reason === 'root-running' ? 'Orchestrator ещё выполняется'
      : 'дочерние сессии ещё выполняются';
    return { text: `Продолжение отложено: ${reasonText}. Пауза сохранена.`, paused: true, pauseID: record.pauseID, pausedAt: record.pausedAt, reason: record.reason, changed: diff.changed, prompted: false, stop: JSON.stringify(stop), active: JSON.stringify(active) };
  }

  if (!gate.prompt) {
    await clearPause();
    s.suspended = false; s.pendingOwnerPrompt = false; s.lastSucceededAt = 0; await save();
    await logEvent('workflow-resumed-no-turn', { sessionId: target.id, pauseID: record.pauseID, reason: gate.reason, changes: diff.changes.length });
    return { text: `Пауза снята. Продолжать нечего: ${gate.reason}.`, paused: false, pauseID: record.pauseID, pausedAt: record.pausedAt, reason: '', changed: diff.changed, prompted: false, stop: '', active: '' };
  }

  const requestID = resumeMessageID({ rootSessionID: target.id, pauseID: record.pauseID });
  s.suspended = false; s.pendingOwnerPrompt = false; s.lastSucceededAt = 0; await save();
  automaticPromptInFlight = true;
  try {
    await bounded(ctx.session.prompt({ sessionID: target.id, id: requestID, text: PAUSE_RESUME_TEXT, delivery: 'queue', resume: true }), 20000, 'pause-resume');
  } catch (e) {
    automaticPromptInFlight = false;
    await logEvent('workflow-resume-admission-failed', { sessionId: target.id, pauseID: record.pauseID, message: safeError(e) });
    throw e;
  } finally { automaticPromptInFlight = false; }
  await clearPause();
  s.suspended = false; s.pendingOwnerPrompt = false; s.lastSucceededAt = 0; await save();
  await logEvent('workflow-resumed', { sessionId: target.id, pauseID: record.pauseID, requestID, changes: diff.changes.length });
  return { text: `Продолжение запущено. Сверка: ${diff.changed ? `изменений ${diff.changes.length}` : 'состояние не изменилось'}.`, paused: false, pauseID: record.pauseID, pausedAt: record.pausedAt, reason: '', changed: diff.changed, prompted: true, stop: '', active: '' };
}
```

Return them:

```js
return { init, check, onEvent, modelContext, promptAdmission, dashboard,
  pause, resume, pauseStatus, getState: () => ({ ...s }) };
```

## 6. `init()`: restore the marker, never auto-resume

After `const cfg=await config();lastConfig=cfg;` and before loading the old state:

```js
const restored = await readPause();
if (isPaused(restored)) {
  pauseSkipLogged = false;
  await logEvent('pause-restored', { sessionId: restored.rootSessionID, pauseID: restored.pauseID });
}
```

Do not clear it. A server restart must keep the workflow paused.

## 7. `dashboard()`: expose the marker read-only

In the `dashboardReader.snapshot({...})` argument add:

```js
paused: await readPause(),
```

In `dashboard.mjs` `projectDashboard` return object add:

```js
paused: state.paused ?? null,
```

The GUI can render `d.paused?.paused` and `d.paused?.reason` without any
second RPC. This is a projection, not an authorization.

## 8. Crash / compaction / restart semantics

- Marker is written before any interrupt. Crash after marker → paused on restart.
- Marker is deleted only after a successful resume admission or when the workflow
  has nothing runnable. Crash after admission but before delete → marker remains;
  a second resume uses the same deterministic `msg_` id and is deduped by the server.
- Compaction does not touch `ctx.storage`; the marker survives.
- A new session does not inherit the pause from task status; it is repo-scoped.
- `init()` never imports a pause from a task/checkpoint value. There is no
  "false pause" from `BLOCKED`, `WAITING_OWNER` or a stale checkpoint.
