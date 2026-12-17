# LP-COMBINED-354-M01-FIX-01 — reconciled public result for deferred moderation

Focused fix for Reviewer/visual finding **M-01 [High]** on combined 2.58.354
(product `fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`, evidence `272a3bf9b`):
restoring an old failed/cancelled approved moderation order in the
`restored_deferred` branch left its already-sent stale public result message
`Голосование прошло. Действие ожидает применения.` unchanged, and the later
join/reconcile that actually applied the deferred ban also left the same
message stale while sending the one clarification. The `restored_applied`
branch already edited its message in place.

Finding evidence read-only:
`/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-354-VISUAL-ACCEPT-01/evidence/lp-combined-354-visual-accept-01/FINDINGS.md`
and `json/telegram_shop_lifecycle.json` (`captured_views["moderation-restore-deferred"]`).

| | |
|---|---|
| Base | `272a3bf9bb6b95d2b297cd9f1b824ca219b0a267` (`evidence(2.58.354): record review-fix...`) |
| Product candidate | **`39b94cda02825c3648b6e909a3858ddb9750bbde`** |
| Branch | `release/2.58.354-lp` |
| APP_VERSION | `2.58.354` (unchanged) |
| Schema / prompt identity | v65 / shop 56 / factory `1ade908a92cc` / seal `{}` / audit `405/96/94/2/0` (unchanged) |

## Fix (focused on M-01)

- `services/shop_vote_lifecycle.py`:
  - `_finish_moderation_deferred` now uses `_announce_terminal` (the same
    durable public-result seam used by applied/terminal paths) instead of
    `_announce`; when a result message is already `state=sent`, it edits that
    exact message to the truthful deferred/absent-target fact (or existing
    non-sent path still sends once).
  - `_edit_public_result_if_sent` skips repeated edits when the marker already
    records `presented_effect_state` equal to the current effect state; after
    a successful edit it records `presented_effect_state`/ref in
    `result_json.public_result`. Its factual block/status now describe
    `effect_state=deferred` truthfully for Writer/facts too.
- `services/shop_votes.py`: `complete_public_result` records
  `presented_effect_state`/`presented_effect_ref` on the sent marker; new
  `mark_public_result_presented` atomically updates only that marker after an
  in-place edit, preserving concurrent effect facts.
- `services/moderation_deferred.py`: after join-triggered execution or
  periodic reconcile (including already-confirmed guard recovery), reconciles
  the vote's sent public result via the lifecycle edit seam. Uses the existing
  lifecycle runtime wiring (`setup_shop_votes`) when no explicit lifecycle is
  supplied; duplicate calls are no-ops by marker state.
- `services/moderation_restoration.py`: idempotent `already_restored` branch
  repairs a previously interrupted result edit (no-op once marker matches);
  restored_applied first-run text/behavior unchanged.
- No duplicate clarification/message/event: one clarification semantics
  preserved; duplicate join/recovery/reconcile produces no second edit,
  `public_result_edited` event, `deferred_applied` event, or message.
- After restored-deferred edit, marker is `presented_effect_state=deferred`;
  after later join/reconcile applies, marker becomes `applied` and the same
  message reads executed (`Действие выполнено`), not waiting/absent. A crash
  after durable applied transition before edit is repaired on the next
  join/reconcile because the marker still records the old presented state.

## Tests

См. `TESTS.md` и `checks/`:

- focused hotfix file (including both new M-01 regressions): **34 passed**
- M-01 regressions only: **2 passed**
- affected vote/lifecycle/restoration/directive broad: **296 passed**
- version/schema/factory smoke, prompt audit **12 passed**, `compileall`,
  `node --check web/app.js`, `git diff --check`: all exit 0.

## Gaps

См. `GAPS.md`: fresh combined rendered visual acceptance on exact fixed
product is the separate Reviewer/visual step; no production/deploy/workflow
edits; O-01 unchanged; systemic moderation task merged separately.
