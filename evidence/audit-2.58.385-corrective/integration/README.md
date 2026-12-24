# Audit 2.58.385 corrective — integration onto production 2.58.386 hotfix

**Branch:** `release/2.58.386-audit`
**Base 2.58.385:** `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
**Production hotfix merged:** `9568103ae45a0e15623045dc577271fd38e99e15`
(`release(2.58.386): P0 group delivery and free pricing hotfix metadata on
2.58.385 base`, product runtime `1735c69c0`; `release/2.58.386-final` adds
only deployment docs `c66c0e3f2`, not needed for product code).
**Previous audit integration candidate:** `0c54bdd37ef0c2edd778777dd3522d77f43427ea`
(superseded by this record; prior probe/evidence files kept below).

## Merged branches / commits

- `feature/audit-385-p0-attribution` = `c710b66c87d352415c27dc191e16cd6ef1809462`
  (adds conflict/role-edition fixes on top of already-integrated `9beb24af0`).
- `feature/audit-385-p0-continuations` = `beb0e2494a990ff717d5d44bf5fbe7f880012243`
  (checkout confirmation verification, cross-chat link context, deferred M3
  terminal-fact resume; on top of already-integrated `5a396a113`). Independent
  review is still running; merged for joint verification and will be updated
  if review returns findings.
- `feature/audit-385-p0-deletion` = `84a92aca3c6661a2b0cd9bfefc2b8001afa7ec91`
  (already an ancestor of this branch; product `d99712f09`).
- `feature/audit-385-m3-c1c2` = `09a6ab0b604bd8b66cdcb3360681f1bab0e95ce9`
  (applied-effect proof before releasing deferred obligations; on top of
  already-integrated `7f1184b46`). Natural-LLM remainder stays UNVERIFIED.
- Production hotfix `9568103ae45a0e15623045dc577271fd38e99e15` (group delivery /
  ephemeral personal menus + unified free pricing).

**Merge sequence (no-ff):**
- `3a858007d` — attribution `c710b66`
- `0feb2d242` — continuations `beb0e24`
- `ee93b111f` — M3 `09a6ab0`
- `c9df3586d` — production hotfix `9568103` (deletion `84a92ac` already merged)
- Integration merge tree: `3ca35e027f5a3f8e5718005d1a6c9fd523293dca`

Evidence/probe/README update is committed on top of `c9df3586d`.

## Conflict resolution (all merges auto-merged, no textual conflicts)

Because hotfix and audit branches touch overlapping modules, the combined
result was inspected structurally and verified by the tests/probes below:

- **`handlers/shop_panel.py`:** hotfix group/topic ephemeral delivery and free
  pricing remain; attribution adds task-author clarification choice/reset;
  continuations add `checkout_confirmation` (`revision`/canonical action) to
  the real `_handle_confirm` / intake purchase path. `_canonical_checkout_action`
  and `claim_revision` remain defined in the hotfix panel code.
- **`services/shop_catalog.py`:** hotfix unified price resolution/free
  normalization/INVALID damaged values remain the single canonical calculator;
  continuations only add `OfferContext.checkout_confirmation` and its
  non-material `quote.terms["checkout_confirmation"]` snapshot.
- **`services/shop_moderation_intake.py`:** hotfix price/availability/disclosure
  rules remain; M3 adds media-over-mute defer and truthful texts; continuations
  stamp confirmed action/revision into the order for later resume verification.
- **`services/shop_vote_lifecycle.py`:** continuations/deferred resume,
  deletion publication-time bounds/durable intent, and M3 defer branch coexist;
  hotfix did not modify this module. Deferred terminal facts (`applied` /
  `cancelled` / `expired` / `failed`) now resume a bound composite continuation
  exactly once, including `deferred_after_mute` after restart, while
  independent steps are preserved.
- **`services/action_continuations.py`:** checkout confirmation verification is
  fail-closed; cross-chat link context (`link_id`, `authorized_target_chat_id`,
  `link_topic_id`, `link_data_class`) is restored on resume, target topic comes
  from the link's target chat, and revoked/expired links cancel without
  dispatch instead of silently redirecting to the source chat.
- **`handlers/shop_votes.py` / `services/event_ingress.py` / `web/api/shop.py` /
  `services/obligations_admin.py`:** deletion event-time/publication guard plus
  continuation resume hooks on existing trigger/reconcile/admin-change/cancel
  boundaries; no new scheduler/queue/router.
- **`services/universal_capabilities.py` / `services/shop_task_plan.py` /
  `services/moderation_deferred.py`:** attribution/continuation/M3 mechanisms
  remain in their owning functions; no duplicate planner/payment/moderation
  engine.
- No duplicate router/planner/catalog/payment/executor was added; no owner
  prompts/personality/Style/settings/PERMsoc/prices/rights/schema constants or
  `AGENTS.md` changed by this integration.

## Combined checks on this exact integrated candidate

Python/venv: `/home/node/.venvs/adminbot/bin/python` (Python 3.12, aiogram 3.34
test env). Telegram/Stars/LLM/external boundaries are controlled fakes; real
handlers, catalog/pricing, intake, orders, vote lifecycle, continuation store,
directives, moderation lifecycle and delivery code run.

- **Required focused subset** (all listed audit/hotfix files + shop panel/intake/
  task-plan): **324 passed**.
- **Expanded focused set** (83 files: hotfix + audit attribution/continuations/
  deletion/M3 + combined round1/directives/addressee-unmute/R06 closure + shop
  task plan/panel/events/private windows/windows + all shop_vote/lifecycle/
  handlers/store/periodic + universal agency/params/media/scope + commercial
  paths + moderation durable/production/authority/admin/media-scope/interaction
  + managed directives + VMQ Q-05/Q-06 + unified pricing/group delivery +
  integration probes): **1616 passed, 27 failed**.
  Full log: `/workspace/adminbot/evidence/review-source-inputs-audit-385/integrate/focused_258386.log`
  (also copied below in branch evidence via repo history).
- **Baseline attribution:** the exact same 27 failures reproduce identically on
  extracted production hotfix `9568103` with **27 failed, 32 passed**
  (`baseline_hotfix_9568103.log`), confirming zero integration-induced failures:
  - `test_shop_universal_agency_01.py`: 2 (alias/identity completion baseline)
  - `test_shop_live_corrective_01.py`: 1 (tier grid baseline)
  - `test_commercial_path_law13_e2e.py`: 10 and
    `test_commercial_path_parity_01.py`: 3 (pre-existing participant directory
    `target_source_unavailable` baseline documented in hotfix evidence)
  - `test_moderation_media_scope_01.py`: 1
  - `test_moderation_authority_priority_01.py`: 1
  - `test_moderation_admin_rights_01.py`: 1
  - `test_moderation_interaction_live_01.py`: 8
- **Combined compatibility properties rechecked on merged code:** unified price
  matrix including damaged `INVALID` values; group/topic ephemeral menu with no
  automatic DM; legacy private window ids not edited/deleted in group; public
  vote/result/initiator/target/action/execution remain public; free path 0 Stars
  with no invoice/reserve/charge; attribution author/thread binding; deletion
  publication bounds; M3 mute/media defer/applied-effect proof; continuation
  checkout/link/deferred resume. All corresponding suites passed above.
- **Cross-area probe** `probe_integration.py` (updated to seed the durable
  confirmed-order evidence required by the new fail-closed checkout contract)
  rerun on integrated tree — output identical to prior `after_probe.json`:
  attribution recovers 101 / rejects conflict 102 / thread 10; continuations
  dispatch only `A-after` for order A, JSON error fails; deletion no pre-activation
  delete, crash recovery one delete, D5 `skipped` no publish; M3
  `fully_covered_by_mute`/deferred after mute and chart unit conflict/missing
  gap preserved.
- **Delivery probe** `probe_before_after.py`: capability fields present;
  current candidate uses ephemeral in group/topic with `private_sends=0` and
  no edits of old private ids; technical impossibility yields one neutral
  public hint (`private=0`).
- `compileall` changed services/handlers/audit tests: OK; `node --check
  web/app.js`: OK; `git diff --check`: clean.

## Reviewer finding correction (commit `24a93c30fb05aa6c6f4485b8112e17efb24a3bb4`)

- **Durable applied proof over directive state.** `_deferred_moderation_fact`
  now checks durable applied proof before mapping the directive to active wait
  or terminal `cancelled`/`expired`/`failed`: the deferred directive's applied
  capability journal / step `result.applied`, and renewal-chain directives
  sharing the same obligation/order/vote/capability/target (done renewal step
  or applied journal). When proven it returns `applied` and idempotently
  restores the vote result via `mark_window_applied` if the earlier vote write
  was lost.
- **Replay branch fixes the vote fact.** `execute_deferred_step` idempotent
  replay branch (`effect_already_applied` / `effect_authority_replayed`) now
  calls `_mark_vote_deferred_applied` with the proven ref/window term instead
  of leaving `effect_state=deferred`.
- **Regression tests added** in `tests/test_audit_385_continuations_2026_12_23.py`:
  applied proof + terminal directive resumes finite continuation exactly once
  across repeated trigger/restart; executor replay branch after restart fixes
  the vote result and continuation without a second native effect; indefinite
  applied proof resumes the continuation instead of waiting forever.
- **Checks on corrected candidate `24a93c30f`:**
  - Required focused subset (`test_audit_385_continuations`, `test_audit_385_m3_c1c2`,
    `test_audit_combined_round1_fixes`, `test_audit_directives_addendum`,
    `test_audit_385_deletion_p0`, `test_audit_385_p0_attribution`,
    `test_moderation_production_fix`): **131 passed**.
  - Adjacent moderation/directives/continuations/periodic/lifecycle subset
    (`test_moderation_*.py`, `test_p0_moderation_*`, `test_p0ab_*`,
    `test_managed_directives*`, `test_shop_moderation_*`, `test_shop_vote_lifecycle*`,
    `test_shop_vote_periodic_obligation`, `test_systemic_moderation_membership_01`,
    audit suites): **966 passed, 57 failed**. The same 12 failing files run on
    pristine `4acc8ce88` produce the identical **57 failed, 223 passed** set
    (pre-existing baseline outside the integration selection, including the
    known moderation interaction/media/admin-rights/authority failures).
  - Remaining known integration baseline files (`test_shop_universal_agency_01`,
    `test_shop_live_corrective_01`, `test_commercial_path_law13_e2e`,
    `test_commercial_path_parity_01`): **44 passed, 16 failed**, matching the
    documented baseline; all 27 known baseline failures are unchanged.
  - `py_compile` changed files: OK; `git diff --check`: clean;
    `probe_integration.py`: output unchanged.

## What is accepted vs isolation-only / residual

- **Deterministic real paths verified:** SQLite directive/vote/continuation/
  window/order stores, real compiler/validator/panel/intake/catalog/pricing,
  event ingress → handle_message/notify_event → role/action runtime/runner with
  stateful transport fake, moderation lifecycle with controlled clock, real
  chart renderer/tool contract, research graph with controlled search/fetch
  edges, group ephemeral menu + public vote/execution journey.
- **Isolation-only / not performed:** no real Telegram/Stars/TMA, no live
  product LLM or real web research, no production deployment or production
  changes, no full unrelated suite rerun.
- **M3/C1-C2 natural-LLM remainder remains UNVERIFIED** (do not claim proven);
  deterministic unit/integration/provenance-boundary evidence is covered here.
- **Continuations branch independent review is still running**; validation
  follows in joint review; integration will absorb any returned findings.
- **Known baseline failures** listed above remain unchanged/preexisting;
  not caused by this integration. Full R06 72-sample evaluation remains blocked
  as in prior release.
- M3 deferred-after-mute activation still depends on the existing reconciliation/
  guard runner boundary (technical scheduling/bot-down window remains).
- Owner input `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md`
  remains untracked in the worktree and was not committed.
