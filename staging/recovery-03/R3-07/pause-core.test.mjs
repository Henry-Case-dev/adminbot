import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PAUSE_SCHEMA,
  PAUSE_KEY_PREFIX,
  pauseStorageKey,
  normalizeSnapshot,
  snapshotDigest,
  makePauseRecord,
  isPaused,
  reconcileSnapshot,
  stopPlan,
  resumeGate,
  resumeMessageID,
  pauseSummary,
} from './pause-core.mjs';

const scope = (rows, focus = null) => ({
  tasks: rows,
  focus: focus ? { task_id: focus } : null,
});

const baseRows = [
  { id: 'T1', status: 'IN_PROGRESS', assignment: { token: 'tok1', child_session: 'ses_child', role: 'Builder' }, blocked_by: [] },
  { id: 'T2', status: 'READY', assignment: null, blocked_by: ['T1'] },
];

test('storage key is repo-scoped, normalized and stable', () => {
  const a = pauseStorageKey('/workspace/adminbot');
  const b = pauseStorageKey('/workspace/adminbot/');
  const c = pauseStorageKey('C:\\Work\\Adminbot');
  assert.equal(a, b);
  assert.notEqual(a, c);
  assert.ok(a.startsWith(PAUSE_KEY_PREFIX));
  assert.match(a, /[0-9a-f]{20}$/);
});

test('snapshot projection is order-independent and digest-stable', () => {
  const a = normalizeSnapshot(scope(baseRows.slice().reverse()), 'Status: in_progress');
  const b = normalizeSnapshot(scope(baseRows), 'Status: in_progress');
  assert.deepEqual(a, b);
  assert.equal(snapshotDigest(a), snapshotDigest(b));
  assert.equal(a.rows[0].id, 'T1');
});

test('pause record is a plain JSON value and survives serialization', () => {
  const snap = normalizeSnapshot(scope(baseRows), 'Status: in_progress');
  const rec = makePauseRecord({ rootSessionID: 'ses_root', snapshot: snap, now: 1000, pauseID: 'p1' });
  assert.equal(rec.schema, PAUSE_SCHEMA);
  assert.equal(isPaused(rec), true);
  const persisted = JSON.parse(JSON.stringify(rec));
  assert.deepEqual(persisted, rec);
  assert.equal(isPaused(persisted), true);
});

test('task status alone never creates or releases a pause', () => {
  assert.equal(isPaused(null), false);
  assert.equal(isPaused({}), false);
  assert.equal(isPaused({ paused: false }), false);
  // A DONE/BLOCKED task is not a pause marker.
  assert.equal(isPaused(scope([{ id: 'T', status: 'DONE' }])), false);
});

test('reconcile detects status, assignment, checkpoint, focus and add/remove', () => {
  const before = normalizeSnapshot(scope(baseRows), 'Status: in_progress');
  const same = normalizeSnapshot(scope(baseRows), 'Status: in_progress');
  assert.deepEqual(reconcileSnapshot(before, same), { changed: false, changes: [] });

  const changedRows = [
    { ...baseRows[0], status: 'REVIEW', assignment: null },
    { ...baseRows[1], status: 'IN_PROGRESS', assignment: { token: 'tok2', child_session: 'ses_child2', role: 'Builder' } },
    { id: 'T3', status: 'READY', assignment: null, blocked_by: [] },
  ];
  const after = normalizeSnapshot(scope(changedRows, 'T2'), 'Status: in_progress\nHuman gate: none\nNext execution: runnable');
  const diff = reconcileSnapshot(before, after);
  assert.equal(diff.changed, true);
  const fields = new Set(diff.changes.map((c) => c.field));
  assert.ok(fields.has('status'));
  assert.ok(fields.has('assignment'));
  assert.ok(fields.has('checkpoint'));
  assert.ok(fields.has('focus'));
  assert.ok(fields.has('task')); // T3 added
});

test('stop plan is deduplicated and maps real job kinds', () => {
  const plan = stopPlan({
    rootSessionID: 'ses_root',
    childSessionIDs: ['ses_child', 'ses_child', 'ses_root'],
    jobs: [
      { kind: 'subagent', id: 'ses_child', childSessionID: 'ses_child' },
      { kind: 'subagent', id: 'ses_grand', childSessionID: 'ses_grand' },
      { kind: 'shell', id: 'job_shell', shellID: 'sh_1' },
      { kind: 'codemode', id: 'job_code' },
      { kind: 'image', id: 'job_img' },
      { kind: 'unknown-kind', id: 'job_x' },
    ],
  });
  const keys = plan.map((a) => `${a.kind}:${a.sessionID ?? a.id}`);
  assert.deepEqual(keys, [
    'session:ses_root',
    'session:ses_child',
    'session:ses_grand',
    'shell:sh_1',
    'job:job_code',
    'job:job_img',
    'job:job_x',
  ]);
});

test('resume gate blocks while any known work is still active', () => {
  const rec = makePauseRecord({ rootSessionID: 'ses_root' });
  assert.deepEqual(resumeGate({ record: null }), { ok: false, reason: 'not-paused' });
  assert.equal(resumeGate({ record: rec, runningJobIDs: ['job1'] }).reason, 'jobs-running');
  assert.equal(resumeGate({ record: rec, activeSessionIDs: ['ses_root'] }).reason, 'root-running');
  assert.equal(resumeGate({ record: rec, activeSessionIDs: ['ses_child'] }).reason, 'sessions-running');
  assert.deepEqual(resumeGate({ record: rec }), { ok: true, prompt: true, reason: 'quiescent' });
});

test('resume releases pause without a model turn when workflow is not runnable', () => {
  const rec = makePauseRecord({ rootSessionID: 'ses_root' });
  const gate = resumeGate({ record: rec, decision: { ok: false, reason: 'no-actionable-work' } });
  assert.deepEqual(gate, { ok: true, prompt: false, reason: 'no-actionable-work' });
});

test('resume message id is deterministic per pause and differs across pauses', () => {
  const a = resumeMessageID({ rootSessionID: 'ses_root', pauseID: 'p1' });
  const b = resumeMessageID({ rootSessionID: 'ses_root', pauseID: 'p1' });
  const c = resumeMessageID({ rootSessionID: 'ses_root', pauseID: 'p2' });
  assert.equal(a, b);
  assert.notEqual(a, c);
  assert.match(a, /^msg_[0-9a-f]{24}$/);
});

test('pause summary never exposes assignment token', () => {
  const rec = makePauseRecord({ rootSessionID: 'ses_root', reason: 'owner stop', now: 1000 });
  const summary = pauseSummary(rec, { extra: 1 });
  assert.equal(summary.paused, true);
  assert.equal(summary.reason, 'owner stop');
  assert.equal(JSON.stringify(summary).includes('tok1'), false);
});
