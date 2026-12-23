# Audit 2.58.385 corrective — integration onto production 2.58.385

**Branch:** `release/2.58.386-audit`
**Base production:** 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
**Merged branches (all from base 4ca7ea6f0):**
- `feature/audit-385-p0-attribution` = `9beb24af0cebb294072623dbcbc25ec648939a9a`
- `feature/audit-385-p0-continuations` = `5a396a11332cdf217fe3dcc92768e5554c8aadee`
- `feature/audit-385-p0-deletion` = `84a92aca3c6661a2b0cd9bfefc2b8001afa7ec91`
  (product `d99712f096e75d336343ddde2c1cc844fe909ad2`, docs `84a92aca3`)
- `feature/audit-385-m3-c1c2` = `7f1184b46222b50b1c250307f6711dca193b81fa`

**Merge sequence (no-ff integration commits):**
- `ff1201873` — P0 attribution
- `568feee1a` — P0 continuations
- `b4a544cb7` — P0 deletion/publication
- `5d901ccd1` — M3 + chart data integrity
- Integration merge tree: `7a4c6cf852e767eb00dfa72fd9ab6f2834ce2d46`

## Conflict resolution

Git reported **no textual conflicts**; all four merges auto-merged. Because the
branches touched overlapping modules, the combined code was inspected
structurally and verified by the combined tests/probe below:

- **`services/managed_directives.py` (attribution + deletion):**
  attribution keeps `trigger.thread_id` in `_validate_event_fields` and compares
  it in `event_matches`; deletion keeps publication-time deletion gate,
  `notify_event` skip (`skipped` / `event_skipped` / `source_message_deleted`,
  counter still advances), runner/step `source_message_deleted` handling and
  `_GatedLoopRouter.assert_live`. Both coexist; D5 probe uses a
  thread-scoped directive (`trigger.thread_id=10`) and confirms foreign
  topics are excluded and the 5th deleted message yields `skipped`, no
  publication while `event_counter=5`.
- **`services/shop_vote_lifecycle.py` (continuations + deletion + M3):**
  `_resume_goal_continuations` binds concrete order id / `proposal_ref` checkout
  and passes explicit `action_result`; `handle_message` uses publication
  `event_time` and atomic deletion intent; M3 `defer_until` branch creates the
  durable deferred obligation instead of a premature media restrict and keeps
  the active mute intact. All three mechanisms remain present in their owning
  methods; continuation real-lifecycle and M3 expiry-order tests pass together.
- **`services/universal_capabilities.py` (continuations + M3):**
  `shop_service_request` keeps durable checkout binding,
  `cancel_for_checkout`, and no orphan registration; `render_chart` keeps typed
  unit/value/points errors, preserved `missing` points, and no search for
  explicit user data. Both test sets pass.
- **`tests/test_audit_combined_round1_fixes_2026_12_23.py` (continuations + M3):**
  continuation target updates and M3 research-provenance/renamed-render-test
  edits both retained; full combined file passes.
- No duplicate router/planner/catalog/payment/executor was added; no owner
  prompts/personality/Style/settings/PERMsoc/prices/rights/schema constants or
  `AGENTS.md` changed (`git diff 4ca7ea6f0 -- AGENTS.md config/settings.py
  services/prompt_registry.py` empty).

## Combined checks (this integrated tree)

- New audit test files (all four): **36 passed**
  - attribution 10, continuations 9, deletion 7, moderation-chart 10.
- Focused integrated old/affected set (combined audit round1 + directives
  addendum + addressee-unmute + R06 closure + shop task plan/panel/events/
  private windows + universal agency/params + managed directives + shop vote
  store/handlers/periodic + moderation durable/production/media-scope + VMQ
  Q-05/Q-06): **575 passed, 1 failed**.
  - The one failure is the known pre-existing base failure documented in
    `evidence/audit-2.58.385-corrective/moderation-chart/README.md`:
    `tests/test_moderation_media_scope_01.py::test_panel_generic_media_preview_stays_whole_media`
    (base resolves empty filter as `замутить`; reproduced on base by the M3
    builder; untouched by integration).
- `compileall` changed services/handlers/all four new audit tests: OK.
- `git diff --check`: OK. `node --check web/app.js`: OK.
- Cross-area probe `probe_integration.py` run against extracted base
  `4ca7ea6f0` (`before_probe.json`) and integrated branch (`after_probe.json`):

| Area | Before (base 4ca7) | After (integrated) |
|---|---|---|
| attribution: omitted author / conflict 102 / thread | `user_id=None`, conflict 102 accepted, thread dropped, foreign thread 77 matched | recovers `101`; conflict 102 → `event_author` clarification; `thread_id=10`, foreign thread 77 false; `every_n=5`, `indefinite=true` |
| continuations: two unbound rows for order A | dispatched `A-after` + `B-after`, both done | only `A-after`; B not matched; orphan not adopted |
| continuations: JSON error result | `done`, step `ok=true` | `failed`, step `ok=false` |
| deletion: delayed `event_time=T-120` before activation | deleted 701, `seen=1/matched=1` | no delete, `seen=0/matched=0` |
| deletion: crash after matched + SQLite reopen + retry | no deletion intent, `retried=0`, no calls | intent at match, `retried=1`, one delete for 721 |
| D5 + attribution thread scope (5th message) | delete 5 called; directive event `pending`; published reply to 5; trigger thread lost | delete 5 called; event `skipped`; no publication; directive active `event_counter=5`; trigger `thread_id=10` |
| M3 mute 1h + media 30m / media 2h | both rejected (`target_other_restriction`); no remainder | shorter rejected with `fully_covered_by_mute`; longer accepted `defer_until=+1h`, `effective_until=+2h`, `deferred_after_mute` |
| M3 media 2h then mute 1h | accepted (`effective_until=+1h`) | accepted (`effective_until=+1h`), mute keeps text blocked until expiry in lifecycle test |
| chart mixed RUB/kg | normalized and rendered on one scale | refused `chart_unit_conflict` before render |
| chart null gap 2021/2022/2023 | 2022 dropped (`2021`,`2023`) | all 3 points preserved, middle `missing=true`; line renderer breaks segment in tests |

Research provenance: `tests/test_audit_combined_round1_fixes_2026_12_23.py::test_real_user_path_search_fetch_chart_delivery_provenance`
passed on the integrated tree with controlled search/fetch transport boundaries
(changed source URL/value propagates to chart/delivery; explicit data-only chart
does not invoke search/fetch). No live web/model was used.

## What is accepted vs isolation-only

- **Deterministic real paths verified:** SQLite directive/vote/continuation
  stores, real compiler/validator, panel handler/session/panel store path,
  `event_ingress → handle_message/notify_event → DirectiveRunner → transport
  fake`, moderation lifecycle with stateful Telegram fake and controlled clock,
  real chart renderer/tool contract, research graph with controlled
  search/fetch edges.
- **Isolation-only / not performed:** no real Telegram/Stars/TMA, no live
  product LLM or real web research, no production deployment; no full unrelated
  suite rerun. R06 closure focused 5 tests passed; VMQ Q-05/Q-06 focused test
  passed; full R06 72-sample evaluation remains blocked as in prior release.

## Residual

- Known base failure `test_panel_generic_media_preview_stays_whole_media`
  remains unchanged as documented by M3 evidence.
- Continuation legacy unbound/orphan rows are intentionally not auto-assigned;
  only moderation completion has the production resume call site; deferred
  M3 media obligation completion does not invoke continuation resume (same
  limitation class as prior deferred obligations; continuation rows stay bound
  and cannot cross-dispatch).
- M3 deferred-after-mute activation uses the existing reconciliation/guard
  runner; a technical scheduling/bot-down window remains at the mute boundary.
- Chart incompatible units are refused honestly rather than multi-axis rendering;
  all-isolated/live external acceptance remains out of scope for this
  container.
- Owner input file `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md`
  was present untracked in the worktree and left uncommitted.
