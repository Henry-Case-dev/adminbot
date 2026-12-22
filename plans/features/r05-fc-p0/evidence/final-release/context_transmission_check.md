# Context transmission check (owner P0 22.12.2026 §2)

Checked on the recent P0 return **P0-FC-LIVE-FIX11** (workflow task
`P0-FC-LIVE-FIX11`, branch `feature/p0-fc-live-fix11`, product commit
`d6dba1068`, candidate `40c462bab`).

## What was compared (observed evidence only)

1. **Original owner requirement:** `plans/ADMINBOT-P0-R05-FC-ROOT-CAUSE.md`
   (§2 user outcome; §3 root causes; §4 staged requirements). The file is
   present in the live-fix11 worktree
   `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX11-6615987f7842-3650b82e`
   with sha1 `31294ae68512dbd9d2fab4dc546a8482ace7c4a1`. So the source
   requirement was technically available in the child worktree.
2. **Stored task payload** (read-only from `plans/workflow.db`):
   - title: `P0-FC-LIVE-FIX11 — 505/Service Unavailable guard и bound-model cautious merge`;
   - `source_note`: `Fix live-fix10 recheck two gaps: 505 HTTP Version Not Supported and Service Unavailable. Try later accepted; cautious merge uses caveat only instead of (caveat or bound inputs), overwriting bound model insufficient/mixed without summary. Deterministic tests only; no live calls.`;
   - `source_path`/`spec_ref` point to the original P0 spec, but the note
     itself contains no user goal, observable result, retained constraints or
     authority; it is a local gap/examples list.
   - `assignment` is null; the stored task record has no full assignment
     message. The literal child-session transcript is not stored here, so it
     is not reconstructed or asserted.
3. **Committed closure evidence and diff** (`plans/features/r05-fc-p0/evidence/live-fix11/evidence.md`,
   `git show d6dba1068`): the work was scoped to the exact strings `505 HTTP
   Version Not Supported` / `Service Unavailable. Try later.` and to the
   bound-cautious merge condition. The test file asserts those exact strings
   and the old shell-rejection contract.
4. **Independent reviewer output** (existing file
   `/workspace/adminbot/evidence/review-source-inputs-adminbot-p0/live-fix11-recheck/validation.md`):
   verdict PASS; G1 validates the exact 505/trailing shell strings (and notes
   the over-blocking edge as non-blocking); G2 validates the bound cautious
   merge without summary. The review is therefore materially framed by the
   local two-gap list, not by the user outcome that a model must distinguish
   page content from error shells and not lose a real announcement.

## Honest finding

Both failure modes from the owner decision were present:

- **Goal lost in task transmission/formation.** The stored assignment note
  reduced the owner task to two local example strings/conditions. The
  original goal remained accessible in the worktree, but the task payload
  did not carry it, and the worker/evidence/validator followed the local
  list. This was not a missing-source problem; it was a task-context and
  review-framing problem.
- **Review focused on examples.** Even with the original spec available,
  the independent recheck accepted changes that rejected/matched the cited
  example shells instead of checking the owned decision boundary
  (nonempty document content vs actual HTTP failure, and structural verdict
  consistency independent of free-text caveats). This is why the next
  owner clarification explicitly overturns the shell dictionary guard and
  asks for mechanism-level verification.

## Fix applied in this task

- `AGENTS.md` Law 02, Enforcement, §1 and §5 now require the Orchestrator to
  pass the user goal, original conditions/latest decisions, observable
  result, preserved scope, authority, source link and source availability;
  compact notes keep goal/limits and drop attempt history; defect returns
  carry the goal plus one consolidated discrepancy list and a general
  property; Builder traces input→decision→consumer and tests invariance vs
  required change; Reviewer derives expected behavior from the owner decision,
  changes a substantive condition and formatting, chooses its own example,
  and avoids golden phrases; handover restores goal/latest amendment/SHA/
  tested/remainder/next action without a full rerun.
- For this task, the owner spec is committed in the branch and is the
  authoritative source; the handoff below carries the user outcome and
  observable result for the Reviewer rather than only a local fix list.

## Handoff context for this task

- **User goal / observable result:** a person sending a disputed message gets
  a clear fact-check outcome showing which exact statements hold, where the
  author added unsupported claims, and what remains unknown; the bot may side
  against the customer; new topic/language/reordered claims/publication forms
  use the same mechanism; the model compares meaning, while the server
  guarantees provenance/integrity/numeric exactness/delivery.
- **Source:** `plans/ADMINBOT-P0-FACTCHECK-RELEASE-AND-AGENT-CONTEXT.md` in
  this worktree; prior P0 spec `plans/ADMINBOT-P0-R05-FC-ROOT-CAUSE.md`.
- **Preserved:** user/personality/Style/owner settings prompts and defaults;
  SSRF/safe-fetch security, quote/ID/provenance checks; prior valid evidence.
- **Authority:** Builder implementation in this worktree/branch only; no
  deploy, version bump, production/Telegram/gateway mutation or queue finish.
- **Next:** independent review of this integrated candidate, then release by
  Orchestrator/DevOps; live provider residual remains separate.
