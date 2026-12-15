# SHOP-UNIVERSAL-PARAMS-01 — natural-language temporary parameter changes

- **Candidate:** `054a33e5308d0d0b47ade0c1067a3d769c404ab4`
  (tree `ef00a11e807fce1678d237de180f2c1029c7168f`), base
  `696d182f13dce7a87554431ad029bcf3511f70ce`.
- **Branch:** `feat/shop-universal-params-2026-12-15`.
- **Owner source:** `plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md`
  §3–§6, §10–11.
- **Delivery boundary:** no production deploy, version bump, workflow DB,
  AGENTS or externally-authored prompt edits; all real-model runs used an
  isolated temporary copy and isolated SQLite/Telegram/Stars/config boundary
  with no production writes. Evidence commit HEAD is reported in handoff.

## Mechanism (follow-up round)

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
2. **Condition completion on the existing durable runtime** —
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
3. **Action Router / capability contract** —
   `set_parameter` and `set_behavior_module` expose `ends_when` alongside
   `starts_at`/`expires_at`/`duration_seconds`/`obligation_id`.
   `capability_catalog.py` no longer contains the example-tailored PermSOC
   whole-persona widening instruction; it states general scope fidelity and
   adds the shared `ends_when` schema. `supports_temporary_change` requires
   canonical writable per-chat capability and excludes protected, hidden,
   global-only and task-forbidden/secret parameters. Temporary global changes
   still return the explicit `temporary_scope_unsupported` refusal.
   `free_tasks._safe_loop_tool_names` pairs write capabilities with their
   read-only discovery tool (`set_parameter` → `get_parameters`,
   `set_behavior_module` → `get_behavior_modules`) so an ordinary buyer's
   free-task loop can discover canonical keys. Ordinary-member allowed
   changes execute through the existing durable free-task delegated scope;
   a direct non-task member call keeps the strict canonical ACL denial
   (documented and deterministically tested asymmetry).
4. **Scope-faithful PermSOC and human labels** —
   `flags.slavik_catchall_enabled` is a new canonical per-chat phrase toggle
   controlling only the Slava `handlers/slavik.py` default `"пошёл нахуй"`
   fallback; `flags.slavik_enabled` and other Slava reactions are unchanged.
   `obligations_admin` and `current_state` show human targets
   (`настройка «<catalog title>»` instead of `parameter_override`),
   recurrence `по условию`, and condition end labels
   `до выполнения условия` / `до выполнения условия или <timestamp>`.

## Verification counts (candidate 054a33e)

- `tests/test_shop_universal_params_01.py`: **33 passed**
  (`checks/params-suite.txt`), including condition completion
  (structural/semantic/participant `me`), future start, cancel/restart/scope
  revocation/admin conflict, invalid conditions, same-value admin override/
  gate supersession, `supports_temporary_change`, buyer task allowed vs direct
  denied, human labels, Slava phrase handler effect and free-task discovery
  pairing.
- Targeted related suite: **720 passed, 2 base-identical failures**
  (`checks/targeted-pytest.txt`; the two `test_mod_acl_ux_m2_tristate_write`
  failures fail on base too — `checks/base-identical-failures.txt`).
- Broad related sweep: **815 passed** (`checks/broad-related-pytest.txt`).
- Catalog/prompt focused recheck (including prompt audit pin 397 files):
  **55 passed**.
- Compileall / py_compile: OK (`checks/compileall.txt`).

## Real-model semantic simulator (isolated, final candidate)

`scripts/run_universal_agency_semantic.py` now wires the production-like
free-task runtime, multi-turn visibility/cancel journeys and unbiased natural
inputs (no canonical titles/keys or hints for the new cases), plus isolated
synthetic PermSOC participants and alias scope. Real product LLM/config,
Dispatcher, Direct L1/Writer, ToolRouter, free_tasks, managed_directives and
canonical chat_params resolver are exercised; only Telegram/Stars/HTTP media
and the config store are simulated (`real-model/command.txt`).

Final candidate batches (`real-model/final-batch1.json`,
`real-model/final-batch2.json`): **12/12 PASS**.
- Owner examples: 7-day summary; Slava phrase request chooses exact
  `flags.slavik_catchall_enabled` permanently (no overlay/obligation, fallback
  handler verified suppressed, persona flag stays enabled); initiative until
  deadline; image reactions choose a canonical vision/media setting with
  actual auto-analysis gate verified during and restored after expiry;
  permanent summary stays a base override with no obligation.
- Ordinary buyer: temporary summary allowed via durable free task (owner is
  per-chat member, source `free`, base not rewritten, expires/restores);
  critical free image-pack price request refused with no parameter/overlay/
  obligation/order mutation.
- Natural cancel/visibility journey: temporary change created, active
  obligation visible to user via `get_current_state`, natural cancel reaches
  cancelled and restores.
- Overlap/admin: two distinct overlapping temporary changes both live with
  newest winning; later permanent owner write supersedes holders and survives
  old expiry.
- Restart/revocation: fresh runner over durable state keeps obligation/effect/
  holder; later canonical task-scope revocation terminates obligation, removes
  holder and restores effect.
- PermSOC participant/condition: Kostik request chooses
  `flags.kostik_enabled` for 2 days and restores; "until Slava writes" stores
  durable condition bound to canonical Slava `user_id=55001`, does not trigger
  on another member, completes on Slava's real message, removes holder and
  restores summary.

Failed/stochastic attempts are preserved verbatim in `real-model/attempts/`
(see `real-model/summary.json`): earlier candidate attempts exposed missing
paired discovery tool in free-task loops and leaked production global aliases
into the isolated simulation; a later failed batch exposed a clarification on
the unchanged cancel journey (retried unchanged and passed on the final
candidate) and ambiguous Kostik wording (clarified naturally to bot replies to
Kostik messages without canonical keys/titles). Fixes were harness isolation/
free-task behavior and truthful natural wording without prompt/key tuning;
final candidate batches pass all 12. Free-text model date arithmetic variance is noted in `gaps.md`.

## Visual scope

Text-only surfaces changed (obligation/current-state labels and catalog phrase
toggle); no rendered web/Mini App layout, CSS, template or keyboard changed.
See `visual/SCOPE.md` and actual rendered snippets in `visual/RENDERED.md`.
README was updated for the condition-based temporary behavior.
