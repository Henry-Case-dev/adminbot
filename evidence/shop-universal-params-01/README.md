# SHOP-UNIVERSAL-PARAMS-01 — universal temporary parameter changes

- **Candidate:** `b2a76ef102358f59ca34b5a5ebd520dadbb80132`
  (tree `6cf95deed73a62a60f11cf0545b271ecb245cfd2`), base
  `696d182f13dce7a87554431ad029bcf3511f70ce` (integrated universal base).
- **Branch:** `feat/shop-universal-params-2026-12-15`.
- **Scope:** owner directive
  `plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §6, §10–11.
  No deploy, version bump, workflow DB, AGENTS or prompt edits.
- **Candidate-bound evidence:** this directory (identity, logs, real-model
  simulator outputs, visual scope, gaps). Evidence commit HEAD is reported in
  the Builder handoff.

## Mechanism

1. **Canonical temporary override layer** — `services/param_overrides.py`
   stores dated holders inside the existing `chat_params.overrides` document
   under reserved key `shop.parameter_overrides`. Canonical resolvers in
   `services/chat_params.py` (`get_chat_param*`, `_override_layer`,
   `_chat_flag` for gates, `read_override_sync`) resolve:
   active temporary holder → permanent chat override → global/factory.
   Expiry/restore is a read-time fact; holders carry directive provenance,
   start/expiry/revision and value. Precedence is newest holder wins; update/
   extension keeps the original holder's priority. Explicit admin base
   override/gate changes supersede only affected holders, so later expiry
   never reverts the admin change. Global config changes while a chat override
   is active are inherited after expiry.
2. **Durable obligation lifecycle** — existing `managed_directives` engine
   gains a `parameter` step (validated/canonical, scoped to chat), keeps a
   temporary parameter directive live until `expires_at`, expires it through
   the existing scheduler, and cleans holder on cancel/pause/resume/expiry/
   failure/stop. Existing scheduler tick also reconciles revoked fresh task
   scope (`param_overrides.reconcile`), sweeps stale terminal holders and
   enforces scope revocation before continuing effects. Same-setting overlap,
   extension via `obligation_id` (md1/ob1), cancel one/restore other, pause/
   resume, crash mid-apply (idempotent holder apply + resumable step) and
   crash mid-restore (idempotent cleanup + reconcile) are covered.
3. **Action Router / capability contract** —
   `services/universal_capabilities.py` exposes temporary change fields on
   existing `set_parameter` and `set_behavior_module` (`starts_at`,
   `expires_at`, `duration_seconds`, `obligation_id`) and a canonical
   `get_parameters` catalog metadata `query` filter. The model determines the
   parameter/rule, value, target chat/participant, permanent vs temporary and
   start/end; the server validates catalog/type/rule/permission/identity/
   scope/ownership/task-scope through the shared
   `_prepare_parameter_write`/task-scope contracts. Permanent writes keep the
   existing direct path (no overlay/expiry row). No per-phrase setters, no
   SQL/arbitrary key writes, no hardcoded parameter whitelist.
4. **Gates/PermSOC/initiative real effects** — `set_behavior_module` support
   covers both partition override domain (`flags.*`) and feature-gate domain
   (`gates.*`), and initiative chat gate now honors the canonical master
   override key `flags.initiative_enabled` while preserving
   `initiative.enabled` precedence. `get_parameters` returns canonical
   catalog metadata including `supports_temporary_change` and permits
   category/group/query discovery; `direct_capabilities` announces paired
   read-only discovery tools (`get_parameters`/`get_behavior_modules`) when
   their write capability is selected, without new phrase routing.

## Verification counts (candidate b2a76ef)

- `tests/test_shop_universal_params_01.py`: **23 passed**
  (`checks/params-suite.txt`).
- Targeted related suite: **615 passed, 2 base-identical failures**
  (`checks/targeted-pytest.txt`; the 2 `test_mod_acl_ux_m2_tristate_write`
  failures fail on the base too — `checks/base-identical-failures.txt`).
- Broad related sweep: **815 passed** (`checks/broad-related-pytest.txt`).
- Prompt audit pin/contract updated honestly for the added
  `services/param_overrides.py` (+ `services/task_scope.py` already present in
  integrated base): **12 passed** in `test_evol018_prompt_audit.py`.
- Compileall / script compile: OK (`checks/compileall.txt`).

## Real-model semantic simulator (isolated)

- `scripts/run_universal_agency_semantic.py` extended with six natural-language
  parameter cases and isolated synthetic PermSOC participants/aliases.
- Real product LLM/config and real product Dispatcher, Direct L1/Writer,
  ToolRouter, capability registry, durable managed_directives SQLite runtime
  and canonical chat_params resolver; only Telegram/Stars/HTTP media are
  simulated; temp SQLite/runtime and read-only config snapshot; no secrets or
  production writes (`real-model/command.txt`).
- Combined batch on candidate: 4/6 PASS; the two stochastic failures
  (`params_temp_slavik`, `params_permanent_summary`) were retried unchanged
  separately and passed on the same candidate. Failed batch is retained
  (`real-model/combined-batch.json`), retries retained
  (`real-model/retry-slavik.json`, `real-model/retry-permanent-summary.json`).
  Observed choices include exact 7-day summary (604800 s), Slava PermSOC flag
  (259200 s), initiative behavior module until Monday (~553289 s), image
  reaction decision toggle (259200 s), permanent summary via behavior module,
  Kostik PermSOC flag (172800 s); actual runtime effects inspected at start
  and restored/expired.
- Raw output contains model messages/tool calls and candidate file hashes;
  no secrets.

## Visual scope

No rendered UI/Telegram copy changed; see `visual/SCOPE.md`. README was
updated for the new public capability description.
