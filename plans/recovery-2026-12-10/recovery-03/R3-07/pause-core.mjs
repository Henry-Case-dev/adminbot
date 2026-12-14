/**
 * R3-07 staging prototype: pure pause/resume decision core for the continuation guard.
 *
 * No imports from @opencode/plugin, no filesystem, no network. The runtime patch
 * wires these functions to ctx.storage / ctx.session / ctx.rpc. This module is
 * deliberately pure so the state machine can be tested without touching the
 * owner configuration or a live OpenCode session.
 */
import { createHash, randomUUID } from 'node:crypto';

export const PAUSE_SCHEMA = 1;
export const PAUSE_KEY_PREFIX = 'guard/pause/v1/';

export const PAUSE_RESUME_TEXT = [
  'Продолжение после осознанной паузы workflow (не новое поручение и не разрешение).',
  'Сверь фактические назначения, результаты и checkpoint через workflow_tasks (dispatch/get/list).',
  'Не дублируй исполнителей и не повторяй уже выполненные внешние эффекты.',
  'Продолжи только допущенную независимую работу в текущем фокусе по AGENTS.md.',
  'Владельцу сообщи только существенный результат или конкретный вопрос.',
].join(' ');

/** Stable storage key for a project root. Mirrors guard/v4/<hash> scoping. */
export function pauseStorageKey(repo) {
  const raw = String(repo ?? '')
    .trim()
    .replaceAll('\\', '/')
    .replace(/\/+$/, '');
  // Match the guard's normalizePath: Windows drive letters are case-insensitive.
  const normalized = /^[a-zA-Z]:\//.test(raw) ? raw.toLowerCase() : raw;
  const hash = createHash('sha256').update(normalized).digest('hex').slice(0, 20);
  return `${PAUSE_KEY_PREFIX}${hash}`;
}

/**
 * Compact, comparable projection of workflow state. Not a permission or an
 * acceptance fact: only enough data to explain what changed during a pause.
 */
export function normalizeSnapshot(scope, checkpoint = '') {
  const tasks = Array.isArray(scope?.tasks) ? scope.tasks : [];
  const rows = tasks
    .filter((row) => row && typeof row.id === 'string' && row.id)
    .map((row) => ({
      id: row.id,
      status: String(row.status ?? '').toUpperCase(),
      // No assignment token: the pause marker is a control-plane fact and must
      // not duplicate a capability value. Child/role are enough to explain a
      // changed assignment to the owner.
      assignment: row.assignment
        ? {
            child: row.assignment.child_session ?? null,
            role: row.assignment.role ?? null,
          }
        : null,
      blocked_by: Array.isArray(row.blocked_by) ? [...row.blocked_by].sort() : [],
      execution_state: row.execution_state ?? null,
    }))
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return {
    checkpoint: String(checkpoint ?? ''),
    focus: scope?.focus?.task_id ?? null,
    rows,
  };
}

/** Deterministic digest of a snapshot for resume reconciliation. */
export function snapshotDigest(snapshot) {
  return createHash('sha256').update(JSON.stringify(snapshot)).digest('hex');
}

export function makePauseRecord({
  rootSessionID,
  reason = 'Остановка владельцем',
  by = 'owner',
  snapshot,
  now = Date.now(),
  pauseID = randomUUID(),
} = {}) {
  if (typeof rootSessionID !== 'string' || !rootSessionID) {
    throw new Error('pause requires a verified root session id');
  }
  return {
    schema: PAUSE_SCHEMA,
    paused: true,
    pauseID,
    rootSessionID,
    pausedAt: now,
    reason: String(reason || 'Остановка владельцем').slice(0, 500),
    by: String(by || 'owner').slice(0, 80),
    digest: snapshot ? snapshotDigest(snapshot) : null,
    snapshot: snapshot ?? null,
    stop: null,
    resume: null,
  };
}

export function isPaused(record) {
  return Boolean(record && record.schema === PAUSE_SCHEMA && record.paused === true);
}

/** Compare the pause-time projection with current workflow state. */
export function reconcileSnapshot(before, after) {
  if (!before || !after) return { changed: true, changes: [{ field: 'snapshot', before: null, after: null }] };
  const changes = [];
  if (before.checkpoint !== after.checkpoint) {
    changes.push({ field: 'checkpoint', before: before.checkpoint, after: after.checkpoint });
  }
  if ((before.focus ?? null) !== (after.focus ?? null)) {
    changes.push({ field: 'focus', before: before.focus ?? null, after: after.focus ?? null });
  }
  const left = new Map(before.rows.map((row) => [row.id, row]));
  const right = new Map(after.rows.map((row) => [row.id, row]));
  for (const id of new Set([...left.keys(), ...right.keys()])) {
    const a = left.get(id);
    const b = right.get(id);
    if (!a || !b) {
      changes.push({ field: 'task', id, before: a ?? null, after: b ?? null });
      continue;
    }
    if (a.status !== b.status) changes.push({ field: 'status', id, before: a.status, after: b.status });
    if (JSON.stringify(a.assignment) !== JSON.stringify(b.assignment)) {
      changes.push({ field: 'assignment', id, before: a.assignment, after: b.assignment });
    }
    if (JSON.stringify(a.blocked_by) !== JSON.stringify(b.blocked_by)) {
      changes.push({ field: 'blocked_by', id, before: a.blocked_by, after: b.blocked_by });
    }
  }
  return { changed: changes.length > 0, changes };
}

/**
 * Build the smallest stop plan for a pause. Order matters:
 * root turn first (it can spawn more work), then known children, then jobs.
 * The caller executes each action through the real API and records failures.
 */
export function stopPlan({ rootSessionID, childSessionIDs = [], jobs = [] } = {}) {
  const actions = [];
  const seen = new Set();
  const add = (action) => {
    const key = `${action.kind}:${action.sessionID ?? action.id}`;
    if (seen.has(key)) return;
    seen.add(key);
    actions.push(action);
  };

  if (typeof rootSessionID === 'string' && rootSessionID) {
    add({ kind: 'session', sessionID: rootSessionID, role: 'root' });
  }
  for (const child of childSessionIDs) {
    if (typeof child === 'string' && child && child !== rootSessionID) {
      add({ kind: 'session', sessionID: child, role: 'child' });
    }
  }
  for (const job of jobs) {
    if (!job || typeof job !== 'object') continue;
    const kind = String(job.kind ?? '');
    if (kind === 'subagent') {
      const sessionID = job.childSessionID ?? job.childID ?? (job.sessionID !== rootSessionID ? job.sessionID : null);
      if (typeof sessionID === 'string' && sessionID) add({ kind: 'session', sessionID, role: 'subagent' });
      continue;
    }
    if (kind === 'shell') {
      const id = job.shellID ?? job.id;
      if (typeof id === 'string' && id) add({ kind: 'shell', id });
      continue;
    }
    if (typeof job.id === 'string' && job.id) {
      // codemode/image/video and any other cancellable background job
      add({ kind: 'job', id: job.id, jobKind: kind || 'unknown' });
    }
  }
  return actions;
}

/**
 * Decide whether a resume may be admitted. Pause is only released when no
 * known work can still be running; otherwise the caller must stop it and keep
 * the pause marker. A non-runnable workflow is unpaused without a model turn.
 */
export function resumeGate({ record, activeSessionIDs = [], runningJobIDs = [], decision } = {}) {
  if (!isPaused(record)) return { ok: false, reason: 'not-paused' };
  const active = new Set(activeSessionIDs.filter((id) => typeof id === 'string' && id));
  const running = runningJobIDs.filter((id) => typeof id === 'string' && id);
  if (running.length) return { ok: false, reason: 'jobs-running', runningJobIDs: running };
  if (active.has(record.rootSessionID)) return { ok: false, reason: 'root-running', sessionID: record.rootSessionID };
  if (active.size) return { ok: false, reason: 'sessions-running', sessionIDs: [...active] };
  if (decision && decision.ok === false) {
    return { ok: true, prompt: false, reason: decision.reason || 'workflow-not-runnable' };
  }
  return { ok: true, prompt: true, reason: 'quiescent' };
}

/** Idempotent admission id: repeated resume clicks inside one pause do not duplicate. */
export function resumeMessageID({ rootSessionID, pauseID }) {
  const digest = createHash('sha256')
    .update(`pause-resume:${rootSessionID}:${pauseID}`)
    .digest('hex')
    .slice(0, 24);
  return `msg_${digest}`;
}

/** Human-readable summary for the GUI; never contains tokens or child assignment secrets. */
export function pauseSummary(record, extra = {}) {
  if (!isPaused(record)) {
    return { paused: false, text: 'Workflow не на паузе', ...extra };
  }
  return {
    paused: true,
    pauseID: record.pauseID,
    pausedAt: record.pausedAt,
    reason: record.reason,
    by: record.by,
    rootSessionID: record.rootSessionID,
    text: `Пауза с ${new Date(record.pausedAt).toLocaleString('ru-RU')}: ${record.reason}`,
    ...extra,
  };
}
