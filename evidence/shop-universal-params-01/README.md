# SHOP-UNIVERSAL-PARAMS-01 — natural-language temporary parameter changes

- **Candidate:** `6a361b5a7af315ca217dd63d2ce9698789f29a47`
  (tree `ae5bfbdd7efbfa93e8621c905f943b0c082c0e7a`), base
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
   `condition` mapping. Canonical resolvers keep newest holder precedence
   (fractional timestamps prevent same-second ambiguity), restore on expiry/
   removal, and let explicit admin base override/gate writes (including
   same-value re-assertion) supersede active holders. `get_parameters` search
   normalizes `ё→е`.
2. **Truthful restore wording under overlaps (BLOCK-1 fix)** —
   temporary write confirmations no longer derive restore wording from the
   base value alone. `universal_capabilities._temporary_restore_state`
   evaluates the actual effective state at the instant the current change
   ends, excluding its own holder and selecting any remaining active holder
   through canonical priority and resolvers (including gate modules/base
   layers). If a remaining holder is condition-bound or timing-uncertain, or
   the post-end state is unknown/non-boolean, wording is neutral («действие
   этого временного изменения прекратится.») rather than a false promise.
   Known post-end states use accurate copy (`снова включится`/`снова
   выключится` when state changes, `останется включена`/`останется
   выключена` when another holder preserves the current state). Overlap turn
   2 (`summary=true` for 1h while a 2-day `false` holder is active) now says
   «после окончания срока настройка снова выключится», matching actual state
   after the 1h holder expires. `previous_value_label` uses actual effective
   prior state; permanent confirmations carry no restore promise. Cancel
   replies name the setting and actual resulting state; when another holder
   remains they say «сейчас включена/выключена — действует другое временное
   изменение» instead of claiming base restoration.
3. **Chat-local structured calendar ends** —
   `chat_clock` is the single time authority: chat timezone chain, DST-aware
   local labels with weekday, and exact UTC resolution for structured
   `ends_at_local` (`weekday`/`date`/`day_offset` plus local `hour`/`minute`
   or `boundary=start|end_of_day`). `set_parameter`/`set_behavior_module`
   validate the schema via `param_overrides.normalize_local_end_spec`; a
   conflicting raw `expires_at`/`duration_seconds` is rejected. The server,
   not model arithmetic, computes the stored expiry and emits truthful
   chat-local labels. `current_state`/`obligations_admin` render obligation
   times in the chat-local zone.
4. **Condition completion on the existing durable runtime** —
   `services/managed_directives.py` stores an `at` directive with validated
   `trigger.condition` (closed event vocabulary), ignores early events before
   activation, and is completed by the existing `notify_event` event/semantic
   watcher via `complete_directive`; holder cleanup, cancel, pause, scope
   revocation (`param_overrides.reconcile`), restart recovery and idempotence
   reuse existing paths. Model-supplied `ends_when.participant` is resolved
   server-side through canonical participant/alias resolution; unresolved/
   ambiguous/conflicting authors are refused.
5. **Action Router / capability contract and authoritative confirmations** —
   `set_parameter` and `set_behavior_module` expose `ends_when` alongside
   `starts_at`/`expires_at`/`duration_seconds`/`ends_at_local`/`obligation_id`.
   Success results return only `status`, safe booleans and authoritative
   human `confirmation` fields (target title/label, scope, change, new/previous
   value, temporary flag, starts/ends/end/duration/recurrence/condition,
   truthful restore wording and ready `human_message`). Raw keys, IDs, Unix
   timestamps, raw seconds and internal enums are omitted from model-visible
   success results. `capability_catalog.py` describes general scope fidelity
   and schemas; temporary global writes return `temporary_scope_unsupported`.
   `free_tasks._safe_loop_tool_names` pairs writes with discovery tools.
   Ordinary-member allowed changes run through durable free-task scope; direct
   non-task member calls keep strict canonical ACL denial.
6. **Scope-faithful PermSOC / web admin / loop copy** —
   `flags.slavik_catchall_enabled` is a canonical per-chat phrase toggle
   controlling only Slava's fallback `"пошёл нахуй"`. `ParamSpec.permsoc_owner`
   drives PERMsoc owner blocks from catalog metadata with a fallback «Прочие
   настройки PERMsoc» block and accessible empty-search status; admin active
   actions render human target/recurrence/condition/timed end labels and a
   schedule line. The directive loop appends `<Chat_Time_Context>` and general
   instructions to use server confirmation wording, never print internal
   identifiers/timestamps/raw seconds, and not recompute dates. No regex
   postprocessing over free speech and no phrase-specific rules were added.

## Verification counts (candidate 6a361b5)

- `tests/test_shop_universal_params_01.py`: **46 passed**
  (`checks/params-suite.txt`). New overlap tests cover shorter/longer
  holders, same-value holders, three holders/extension, gate modules,
  condition + remaining holder, admin change during holder, cancel overlap,
  and assert wording against actual effective state after expiry.
- Targeted related suite: **762 passed, 5 base-identical failures**
  (`checks/targeted-pytest.txt`; 2 `test_mod_acl_ux_m2_tristate_write` + 3
  stale `test_webapp_f7_round1025`).
- Broad related sweep: **815 passed** (`checks/broad-related-pytest.txt`).
- Prompt/catalog focused recheck: **55 passed** (`checks/focused-pytest.txt`).
- Compileall: OK (`checks/compileall.txt`).
- JS checks (`checks/js-tests.txt`): PERMsoc local guard, chat config web,
  shop UI, duplicate-key guard all OK (web tree unchanged since rendered
  candidate `39191a6c`).
- Base-identical check over `test_direct_l1_l1d_contract`,
  `test_mod_acl_ux_m2_tristate_write`, stale `test_webapp_f7_round1025`:
  base and candidate both **7 failed, 33 passed** with the same test names
  (`checks/base-identical-failures.txt`).
- Builder rendered web check from unchanged web tree
  (`visual/rendered-web-check.json`, 38/38 on isolated real-app stand) remains
  applicable; web diff `39191a6c..6a361b5` is empty.

## Real-model semantic simulator (isolated, final candidate)

`scripts/run_universal_agency_semantic.py` exercises real product LLM/config,
Dispatcher, Direct L1/Writer, ToolRouter, free_tasks, managed_directives,
chat_params, current_state and capability handlers; only Telegram/Stars/HTTP
media/config store boundaries and the model intent/tool boundary are isolated
(`real-model/command.txt`).

Final candidate results:
- Main 12 cases: **12/12 PASS** on exact candidate `6a361b5`/tree `ae5bfbdd`
  across exact-candidate batches (`final-batch1.json`, `final-batch2.json`).
  `final-batch2.json` transparently composes cancel/overlap/restart/kostik from
  exact run `6a3-b2r` and condition from exact run `6a3-b2c` (same candidate/
  tree/file hashes); `composition_note` is embedded. All failed stochastic
  attempts are preserved verbatim in `real-model/attempts/` (including wrong
  Kostik key, skipped condition write tool, cancel misroute and turn3
  no-tool). No failure was hidden.
- Overlap truthfulness specifically checked: A (2-day off) confirmation says
  `снова включится`; B (1h on while A live) confirmation/human message/reply
  say `снова выключится`, not `снова включится`; actual canonical state after
  B expiry is disabled and after A expiry enabled. Turn3 permanent admin write
  has no restore promise and supersedes both holders.
- Every successful write confirmation is checked for no canonical keys/
  internal IDs/Unix timestamps/raw seconds/`parameter_override`; timed replies
  match stored chat-local expiry date/weekday/time; restore wording for
  temporary/cancel/revocation/condition is checked against actual canonical
  after-expiry state.
- NB-1 refreshed semantic checks: `parameters_write` and
  `behavior_modules_write` **2/2 PASS** (`final-tools-batch.json`), using call
  arguments + confirmation + durable/live state instead of removed result
  fields.

## Visual scope

Registered scopes:
- **Админка и веб/Mini App:** каталог параметров и активные поручения —
  человекочитаемые названия, условие завершения и статусы.
- **Telegram:** подтверждения временных изменений параметров, видимость
  активных поручений и отмена.

See `visual/SCOPE.md`, `visual/RENDERED.md` and
`visual/rendered-web-check.json`. Prior independent visual evidence branch
HEAD `a2582b13` belongs to the prior candidate; independent non-author visual
recheck on the new candidate remains a separate step.
