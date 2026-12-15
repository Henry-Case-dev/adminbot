# SHOP-UNIVERSAL-PARAMS-01 — natural-language temporary parameter changes

- **Candidate:** `39191a6c74811e1e156d8e0a6c5f30e89cafaa62`
  (tree `2ce8ac3620fa88a8703d0cc515b1ad6fd99c55e8`), base
  `696d182f13dce7a87554431ad029bcf3511f70ce`.
- **Branch:** `feat/shop-universal-params-2026-12-15`.
- **Owner source:** `plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md`
  §3–§6, §10–11.
- **Delivery boundary:** no production deploy, version bump, workflow DB,
  AGENTS or externally-authored prompt edits; all real-model runs used an
  isolated temporary copy and isolated SQLite/Telegram/Stars/config boundary
  with no production writes. Evidence commit HEAD is reported in handoff.

## Mechanism

1. **Timed and condition-based temporary overrides** —
   `services/param_overrides.py` retains the existing reserved
   `shop.parameter_overrides` holder document in `chat_params.overrides`.
   A holder is valid with a finite `expires_at` **or** a durable validated
   `condition` mapping (finite expiry is optional when a condition exists).
   Canonical resolvers (`chat_params.get_chat_param*`, override layer, gates)
   keep precedence newest holder first (fractional timestamps prevent
   same-second ambiguity), restore on expiry/removal, and let explicit admin
   base override/gate writes, including same-value re-assertion
   (`explicit_keys`), supersede active holders. `get_parameters` search
   normalizes `ё→е`.
2. **Chat-local structured calendar ends** —
   `chat_clock` is the single time authority: chat timezone chain, DST-aware
   local labels with weekday, and exact UTC resolution for structured
   `ends_at_local` (`weekday`/`date`/`day_offset` plus local `hour`/`minute`
   or `boundary=start|end_of_day`). `set_parameter`/`set_behavior_module`
   validate the schema via `param_overrides.normalize_local_end_spec`; a
   conflicting raw `expires_at`/`duration_seconds` is rejected. The server,
   not model arithmetic, computes the stored expiry and emits truthful
   chat-local `ends_at_label`, `end_label`, `duration_label`, recurrence and
   weekday. `current_state`/`obligations_admin` also render obligation times
   in the chat-local zone.
3. **Condition completion on the existing durable runtime** —
   `services/managed_directives.py` stores an `at` directive with a validated
   `trigger.condition` (closed event vocabulary: event, participant/user_id,
   semantic meaning, text_contains, reply_to_bot, has_media, media_kind).
   A condition-bound temporary parameter directive stays active without a
   polling clock (optional expires_at is a deadline), ignores early events
   before activation, and is completed by the existing `notify_event` event/
   semantic watcher via `complete_directive`; holder cleanup, cancel, pause,
   scope revocation (`param_overrides.reconcile`), restart recovery and
   idempotence reuse the existing paths. `EventNotifyResult.completed`
   reports condition completions. Model-supplied `ends_when.participant` is
   resolved server-side through canonical participant/alias resolution
   (`participant`, `user_id`, `me`, `any`; unresolved/ambiguous/conflicting
   authors are refused); `semantic` is only a meaning/topic criterion.
4. **Action Router / capability contract and authoritative confirmations** —
   `set_parameter` and `set_behavior_module` expose `ends_when` alongside
   `starts_at`/`expires_at`/`duration_seconds`/`ends_at_local`/`obligation_id`.
   Success results return only `status`, safe booleans and an authoritative
   human `confirmation` payload (target title/label, scope, change, new/previous
   value, temporary flag, starts/ends/end/duration/recurrence/condition,
   concrete restore wording and ready `human_message`). Raw keys, directive/
   obligation IDs, Unix timestamps, raw seconds and internal enums are not in
   the model-visible success result. `capability_catalog.py` describes general
   scope fidelity and the shared `ends_when`/`ends_at_local` schemas;
   `supports_temporary_change` requires canonical writable per-chat capability
   and excludes protected/hidden/global-only/task-forbidden/secret parameters.
   Temporary global changes still return `temporary_scope_unsupported`.
   `free_tasks._safe_loop_tool_names` pairs write capabilities with read-only
   discovery (`set_parameter`→`get_parameters`, `set_behavior_module`→
   `get_behavior_modules`). Ordinary-member allowed changes execute through the
   existing durable free-task delegated scope; a direct non-task member call
   keeps strict canonical ACL denial.
5. **Human cancel and scope-faithful PermSOC** —
   `flags.slavik_catchall_enabled` is a canonical per-chat phrase toggle
   controlling only the Slava `handlers/slavik.py` default `"пошёл нахуй"`
   fallback; persona toggle and other Slava reactions stay unchanged.
   Parameter-obligation cancel replies now name the setting and resulting
   restored state (computed from base value after holder clear), instead of
   generic «Поручение отменено. Больше не пришло.». `obligations_admin` exits
   human labels for targets/recurrence/end (no `parameter_override` to users).
   `param_catalog.ParamSpec.permsoc_owner` exposes canonical owner metadata in
   `/api/config`; `web/app.js` renders PERMsoc owner blocks from catalog
   metadata/group with a fallback «Прочие настройки PERMsoc» block and hides
   empty owner shells on active search with an accessible `role="status"`
   empty-search message. The admin `/api/shop/admin/overview` active-actions
   cards receive human target labels, recurrence and condition/timed end labels
   and render a schedule line without raw kind names.
6. **Loop answer instructions** — the existing directive loop appends a
   `<Chat_Time_Context>` snapshot and general instructions to use the server
   confirmation wording and never print internal keys/IDs/timestamps/raw
   seconds/recompute dates. No regex postprocessing over free speech and no
   phrase-specific rules were introduced.

## Verification counts (candidate 39191a6c)

- `tests/test_shop_universal_params_01.py`: **38 passed**
  (`checks/params-suite.txt`).
- Targeted related suite: **754 passed, 5 base-identical failures**
  (`checks/targeted-pytest.txt`; 2 `test_mod_acl_ux_m2_tristate_write` + 3
  stale `test_webapp_f7_round1025` failures, all identical on base).
- Broad related sweep: **815 passed** (`checks/broad-related-pytest.txt`).
- Prompt/catalog focused recheck (prompt audit pin 397 files): **55 passed**
  (`checks/focused-pytest.txt`).
- Compileall / py_compile: OK (`checks/compileall.txt`).
- JS checks (`checks/js-tests.txt`): PERMsoc local guard, chat config web,
  shop UI, duplicate-key guard all OK.
- Base-identical check over `test_direct_l1_l1d_contract`,
  `test_mod_acl_ux_m2_tristate_write`, stale `test_webapp_f7_round1025`:
  base and candidate both **7 failed, 33 passed** with the same test names
  (`checks/base-identical-failures.txt`).
- Builder rendered web check (Playwright Chromium on isolated local real-app
  stand, 1280×900/390×844/320×640): **38/38 passed**
  (`visual/rendered-web-check.json`): PERMsoc dynamic catchall card and empty
  search status; active-actions human target/recurrence/condition/timed end +
  schedule line; no overflow; cancel dialog and empty state after cancel.

## Real-model semantic simulator (isolated, final candidate)

`scripts/run_universal_agency_semantic.py` wires the production-like
free-task runtime, multi-turn visibility/cancel journeys and unbiased natural
inputs (no canonical titles/keys or hints for the new cases), plus isolated
synthetic PermSOC participants and alias scope. Real product LLM/config,
Dispatcher, Direct L1/Writer, ToolRouter, free_tasks, managed_directives,
chat_params resolver and current_state are exercised; only Telegram/Stars/HTTP
media/config store boundaries and the model intent/tool boundary are isolated
(`real-model/command.txt`).

Final candidate batches (`real-model/final-batch1.json`,
`real-model/final-batch2.json`): **12/12 PASS**.
- Owner examples: 7-day summary; Slava phrase request chooses exact
  `flags.slavik_catchall_enabled` permanently; initiative until Monday resolves
  via structured calendar end to Monday local boundary; image reactions choose
  a canonical image setting with actual gate verified during/after expiry;
  permanent summary stays a base override with no obligation.
- Ordinary buyer: temporary summary allowed via durable free task (base not
  rewritten, expires/restores); critical free image-pack price request refused
  with no parameter/overlay/obligation/order mutation.
- Natural cancel/visibility: temporary change created, active obligation
  visible to user in truthful chat-local date/time, natural cancel reaches
  cancelled, restores and names the setting + restored state.
- Overlap/admin/restart/revocation/condition: overlapping changes newest-first,
  admin permanent write supersedes, restart keeps obligation/effect/holder,
  scope revocation terminates and restores, condition bound to canonical
  Slava `user_id=55001` ignores other members and completes/restores on Slava's
  message.
- Every successful write confirmation is checked for absence of canonical
  keys/internal IDs/Unix timestamps/raw seconds/`parameter_override`; timed
  replies are checked against stored chat-local expiry date/weekday/time;
  condition/cancel copy checks are checked independently.

All earlier failed/stochastic attempts are preserved verbatim in
`real-model/attempts/` (see `real-model/summary.json`), including previous
candidate rounds and the intermediate `41aca226` Slava phrase stochastic miss
with an unchanged passing retry. Final candidate batches pass all 12.

## Visual scope

Follow-up changes touch user-facing web and Telegram text surfaces:
catalog-driven PERMsoc settings page (card placement + accessible empty-search
status), Shop admin «Активные действия» cards (human target/recurrence/end/
schedule labels and cancel/empty states), and Telegram confirmations,
visibility and cancel/restore messages. No new layout/CSS system or decorative
chrome was introduced; existing components/classes/tokens are reused.
See `visual/SCOPE.md`, `visual/RENDERED.md` and
`visual/rendered-web-check.json`. Independent non-author visual recheck remains
a separate step.
