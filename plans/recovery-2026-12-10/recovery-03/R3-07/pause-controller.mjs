/**
 * R3-07 staging: executable pause controller with dependency injection.
 *
 * This is the same logic as runtime.patch.md, but without importing the
 * OpenCode runtime. Tests inject storage/session/job/shell/workflow adapters.
 * The real plugin wires these to ctx.storage / ctx.session / ctx.client.
 */
import {
  pauseStorageKey,
  isPaused,
  makePauseRecord,
  normalizeSnapshot,
  reconcileSnapshot,
  stopPlan,
  resumeGate,
  resumeMessageID,
  PAUSE_RESUME_TEXT,
  pauseSummary,
} from './pause-core.mjs';

const normalize = (value) => {
  const raw = String(value ?? '').trim().replaceAll('\\', '/').replace(/\/+$/, '');
  return /^[a-zA-Z]:\//.test(raw) ? raw.toLowerCase() : raw;
};

export function createPauseController({
  repo,
  storage,
  session,
  listJobs = async () => [],
  cancelJob = null,
  removeShell = null,
  stateReader = async () => ({ backend: 'legacy', scope: null, workflow: '' }),
  decide = () => ({ ok: false, reason: 'workflow-unavailable' }),
  agent = 'Orchestrator',
  now = Date.now,
  logger = async () => {},
} = {}) {
  if (!repo || !storage || !session) throw new Error('pause controller needs repo, storage and session');

  const pauseKey = pauseStorageKey(repo);
  let record = null;
  let readError = false;
  let pausing = false;

  async function readPause() {
    try {
      const raw = await storage.get(pauseKey);
      let value = raw;
      if (typeof value === 'string') {
        try { value = JSON.parse(value); } catch { value = null; }
      }
      record = value && typeof value === 'object' && !Array.isArray(value) ? value : null;
      readError = false;
    } catch {
      record = null;
      readError = true; // fail closed
    }
    return record;
  }
  async function writePause(next) {
    record = next;
    await storage.set(pauseKey, next);
    readError = false;
  }
  async function clearPause() {
    if (typeof storage.remove === 'function') await storage.remove(pauseKey);
    else await storage.set(pauseKey, { ...(record ?? {}), paused: false, clearedAt: now() });
    record = null;
    readError = false;
  }
  async function pausedNow() {
    if (readError) return true;
    if (record !== null) return isPaused(record);
    const loaded = await readPause();
    if (readError) return true; // fail closed after a failed read
    return isPaused(loaded);
  }

  async function sessionInfo(id) {
    const raw = await session.get({ sessionID: id });
    return raw?.data ?? raw;
  }
  function isCanonicalRoot(info, id) {
    if (!info || info.id !== id || info.parentID) return false;
    const dir = info.directory ?? info.location?.directory;
    return !dir || normalize(dir) === normalize(repo);
  }
  async function verifiedRoot(id) {
    const seen = new Set();
    let cursor = id;
    for (;;) {
      if (typeof cursor !== 'string' || !cursor || seen.has(cursor) || seen.size >= 64) {
        throw new Error('pause requires a verified session');
      }
      seen.add(cursor);
      const info = await sessionInfo(cursor);
      if (!info || info.id !== cursor) throw new Error('pause requires a verified session');
      if (!info.parentID) {
        if (!isCanonicalRoot(info, cursor)) throw new Error('pause requires the canonical project root');
        return info;
      }
      cursor = info.parentID;
    }
  }
  async function knownChildren(rootID) {
    const ids = new Set();
    if (typeof session.list === 'function') {
      try {
        const r = await session.list({ directory: repo, parentID: rootID, limit: 100 });
        const rows = Array.isArray(r) ? r : (r?.items ?? r?.data?.items ?? r?.sessions ?? r?.data?.sessions ?? []);
        for (const item of rows) if (typeof item?.id === 'string' && item.parentID === rootID) ids.add(item.id);
      } catch {}
    }
    return [...ids];
  }
  async function runningSessions(ids) {
    const active = [];
    await Promise.all(ids.filter(Boolean).map(async (id) => {
      let timer;
      try {
        await Promise.race([
          session.wait({ sessionID: id }),
          new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('timeout')), 50); }),
        ]);
      } catch { active.push(id); }
      finally { clearTimeout(timer); }
    }));
    return active;
  }
  async function cancelJobs(rootID, result) {
    const jobs = await listJobs(rootID);
    const seen = new Set([
      ...(result.cancelled ?? []).map((x) => `job:${x.id}`),
      ...(result.removed ?? []).map((x) => `shell:${x.id}`),
      ...(result.unknown ?? []).map((x) => `${x.kind}:${x.id}`),
    ]);
    for (const job of jobs) {
      if (String(job?.status ?? '').toLowerCase() !== 'running') continue;
      // Subagent jobs are sessions; stopWork already interrupted them.
      if (job.kind === 'subagent') continue;
      if (job.kind === 'shell') {
        const id = job.shellID ?? job.id;
        if (seen.has(`shell:${id}`)) continue;
        seen.add(`shell:${id}`);
        if (typeof removeShell !== 'function') { result.unknown.push({ kind: 'shell', id }); continue; }
        try { await removeShell(id, repo); result.removed.push({ id }); }
        catch (e) { result.failed.push({ kind: 'shell', id, error: String(e?.message ?? e) }); }
        continue;
      }
      const id = job.id;
      if (seen.has(`job:${id}`)) continue;
      seen.add(`job:${id}`);
      if (typeof cancelJob !== 'function') { result.unknown.push({ kind: job.kind ?? 'job', id }); continue; }
      try { await cancelJob(id); result.cancelled.push({ id, kind: job.kind ?? 'unknown' }); }
      catch (e) { result.failed.push({ kind: 'job', id, error: String(e?.message ?? e) }); }
    }
  }
  async function stopWork(rootID) {
    const jobs = await listJobs(rootID);
    const children = await knownChildren(rootID);
    const actions = stopPlan({ rootSessionID: rootID, childSessionIDs: children, jobs });
    const result = { at: now(), attempted: actions.length, interrupted: [], cancelled: [], removed: [], failed: [], unknown: [] };
    for (const action of actions.filter((a) => a.kind === 'session')) {
      try {
        const r = await session.interrupt({ sessionID: action.sessionID });
        result.interrupted.push({ sessionID: action.sessionID, role: action.role, interrupted: r?.interrupted ?? null });
      } catch (e) { result.failed.push({ kind: 'session', sessionID: action.sessionID, error: String(e?.message ?? e) }); }
    }
    await cancelJobs(rootID, result);
    await cancelJobs(rootID, result);
    return result;
  }

  async function status(sessionID) {
    const current = await verifiedRoot(sessionID);
    const marker = await readPause();
    const rootID = isPaused(marker) ? marker.rootSessionID : current.id;
    let jobs = [];
    try { jobs = await listJobs(rootID); } catch {}
    const active = await runningSessions([rootID, ...(await knownChildren(rootID))]);
    const summary = pauseSummary(marker, {
      activeSessions: active,
      runningJobs: jobs.filter((j) => String(j?.status ?? '').toLowerCase() === 'running').map((j) => j.id),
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
      active: JSON.stringify(active),
    };
  }

  async function pause(sessionID, { reason } = {}) {
    const info = await verifiedRoot(sessionID);
    const existing = await readPause();
    if (isPaused(existing)) {
      pausing = true;
      let stop;
      try {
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
      await logger('pause-idempotent', { sessionId: info.id, pauseID: existing.pauseID, failed: stop.failed.length });
      return { text: pauseSummary(existing).text, paused: true, pauseID: existing.pauseID, pausedAt: existing.pausedAt, reason: existing.reason, changed: false, prompted: false, stop: JSON.stringify(stop), active: '' };
    }

    const data = await stateReader(repo).catch(() => null);
    const snapshot = data?.scope ? normalizeSnapshot(data.scope, data.workflow) : null;
    const marker = makePauseRecord({ rootSessionID: info.id, reason: reason || 'Остановка владельцем', by: 'owner', snapshot });
    pausing = true;
    try {
      await writePause(marker); // marker before any interrupt
      const stop = await stopWork(info.id);
      marker.stop = stop;
      await writePause(marker);
      await logger('paused', { sessionId: info.id, pauseID: marker.pauseID, attempted: stop.attempted, failed: stop.failed.length, unknown: stop.unknown.length });
      return { text: pauseSummary(marker).text, paused: true, pauseID: marker.pauseID, pausedAt: marker.pausedAt, reason: marker.reason, changed: false, prompted: false, stop: JSON.stringify(stop), active: '' };
    } finally { pausing = false; }
  }

  async function resume(sessionID) {
    const current = await verifiedRoot(sessionID);
    const marker = await readPause();
    if (!isPaused(marker)) {
      return { text: 'Workflow не на паузе', paused: false, pauseID: '', pausedAt: 0, reason: '', changed: false, prompted: false, stop: '', active: '' };
    }
    let target = null;
    try { target = await sessionInfo(marker.rootSessionID); } catch {}
    if (!target || target.id !== marker.rootSessionID || target.parentID ||
        !isCanonicalRoot(target, marker.rootSessionID) ||
        String(target.agent ?? '').toLowerCase() !== agent.toLowerCase()) {
      await clearPause();
      await logger('resume-root-unavailable', { sessionId: current.id, pauseID: marker.pauseID });
      return { text: 'Исходная сессия паузы недоступна; пауза снята. Продолжите в текущей сессии.', paused: false, pauseID: marker.pauseID, pausedAt: marker.pausedAt, reason: '', changed: true, prompted: false, stop: '', active: '' };
    }

    const data = await stateReader(repo).catch(() => null);
    const currentSnapshot = data?.scope ? normalizeSnapshot(data.scope, data.workflow) : null;
    const diff = reconcileSnapshot(marker.snapshot, currentSnapshot);
    const jobs = await listJobs(target.id);
    const runningJobIDs = jobs.filter((j) => String(j?.status ?? '').toLowerCase() === 'running').map((j) => j.id);
    const active = await runningSessions([target.id, ...(await knownChildren(target.id))]);
    const decision = decide(data);
    const gate = resumeGate({ record: marker, activeSessionIDs: active, runningJobIDs, decision });

    if (!gate.ok) {
      const stop = await stopWork(target.id);
      return { text: `Продолжение отложено: ${gate.reason}. Пауза сохранена.`, paused: true, pauseID: marker.pauseID, pausedAt: marker.pausedAt, reason: marker.reason, changed: diff.changed, prompted: false, stop: JSON.stringify(stop), active: JSON.stringify(active) };
    }
    if (!gate.prompt) {
      await clearPause();
      await logger('resumed-no-turn', { sessionId: target.id, pauseID: marker.pauseID, reason: gate.reason, changes: diff.changes.length });
      return { text: `Пауза снята. Продолжать нечего: ${gate.reason}.`, paused: false, pauseID: marker.pauseID, pausedAt: marker.pausedAt, reason: '', changed: diff.changed, prompted: false, stop: '', active: '' };
    }

    const requestID = resumeMessageID({ rootSessionID: target.id, pauseID: marker.pauseID });
    await session.prompt({ sessionID: target.id, id: requestID, text: PAUSE_RESUME_TEXT, delivery: 'queue', resume: true });
    await clearPause();
    await logger('resumed', { sessionId: target.id, pauseID: marker.pauseID, requestID, changes: diff.changes.length });
    return { text: `Продолжение запущено. Сверка: ${diff.changed ? `изменений ${diff.changes.length}` : 'состояние не изменилось'}.`, paused: false, pauseID: marker.pauseID, pausedAt: marker.pausedAt, reason: '', changed: diff.changed, prompted: true, stop: '', active: '' };
  }

  return { status, pause, resume, pausedNow, readPause, getRecord: () => record, pauseKey };
}
