# R06 rev2 — final consolidated independent re-review (round 4)

**Verdict: FAIL — engineering release readiness is NOT met.**

Candidate: branch `feature/r06-personality-all-replies`, worktree
`/scratch/worktrees/b09e23f3a1543f6e/R06-e7a271ee676b-6b8640db`,
docs HEAD `026d1fd34e503db8c8ed2e0ab054adcf0ddc6b5d`,
round-3/audit corrective code commit `ff153d561`, base
`08a7af46d6b45f15c4cd11cda49784a2917b62df`.
Candidate and product were read-only during review; all artifacts were written
only under
`/workspace/adminbot/evidence/review-source-inputs-r06/round4/`.
No product edits, deployment, production/gateway/Telegram access, secrets or
paid/model calls were used.

PERMsoc is out of R06 scope: 0 PERMsoc-owned files changed; the owner
exception is recorded in `AGENTS.md`. Ordinary non-plugin replies in PERMsoc
chats remain under the general R06 rules. The owner P0 clarification for shop
addressee resolution is acknowledged: no hardcoded names/name dictionaries/
example-specific heuristics were found in the R06 product diff, and the
separate shop private-window/addressee branch is not part of this R06 diff
(0 related files).

## Round-3 blockers and owner audit §7/§8 status

| Item | Status | Result |
|---|---|---|
| B1 protected text/quotes/status | **FAIL (remaining defect)** | Most quote styles, token order/duplicates, URLs/commands/numbers and punctuated liars are fixed, but deterministic status/UI/removed-note validation is bypassable without sentence punctuation; ASCII single quotes `'...'` are accepted |
| B2 video download routes | **Route wiring PASS; status fidelity FAIL via B1** | Cooldown/multi-link/callback branches are role-wired, one random draw, buttons/data preserved; disabled callback still accepts a contradictory unpunctuated status |
| B3 73-ID real-route simulator | **PASS** | Variant conditions and scenario content are materially real now: P03–P05, P07–P11, I05/I06, S08, V04; P08/P10 cancel/purchase/replay/renewal; D11/D14; F01–F04; V05; N02/N05. Independent run 231/231 passed |
| B4 behavioural acceptance harness | **FAIL (§7.1 collection) + honest live block** | Formula controls, 72-sample design, negative pair/error/long checks and shared-judge diagnostic residual are honest; collection does not exclude quotes/statuses from delivered prose despite the explicit requirement and evidence claim |
| R1 factcheck reply target | **PASS** | Regression test passed; no new regression found in reviewed paths |

## Blocking defects

### 1. B1/B2 — deterministic status, UI and removed-note facts can still be contradicted

The guard in `services/prompt_composer.py` (`_validate_protected_output`)
treats a fully protected/deterministic template as safe unless extra model text
contains `[.!?…]`. Any addition without those characters is accepted, including
contradictory statuses and restored removed notes. This is the owning mechanism
used by `authorial_template` across short replies, shop cancel, free tasks,
video/voice/search/web/youtube/checkup templates, summary UX and other routes.

Independent evidence:

- `raw_b1.json`:
  - `deleted_note_nopunct` accepted
    `"В роли: Поручение отменено. Больше не придёт. Звёзды пока не списаны"`;
  - `status_inversion.token_liar_nopunct` accepted
    `"В роли: Сервис услуг сейчас недоступен. Лимит 50 мб. теперь доступен"`;
  - `invented_quotes.ascii_single` accepted `'Фейк'` (all other tested quote
    styles were rejected).
- Actual product routes (`raw_b1_routes.json`):
  - `handlers/shop_service_cancel._reply` with a real server status delivered
    `"В роли: Сервис услуг сейчас недоступен. теперь доступен"` (`exact_fallback=false`);
  - the real `/paysupport` protected order-update status accepted appended
    `"заказ обновлён"` without punctuation;
  - real video callback `vd:1080` with module disabled delivered
    `"В роли: Скачивание отключено теперь включено"` (`show_alert=true`,
    `exact_fallback=false`);
  - real `services/free_tasks._reply` restored
    `"Звёзды пока не списаны"` without a final period.
- With sentence punctuation, the same liar inputs fall back correctly
  (`raw_b1_routes.json` `shop_cancel_status_sentence`), and round-3 probes
  (`raw_round3_b1_on_head.json`, `raw_round3_b1_extra_on_head.json`) confirm
  guillemets/curly/ASCII double quotes, URLs, commands, numbers, order,
  duplicates and punctuated status inversions are now rejected.
- `prompt_composer.py` also omits ASCII single quote pairs from
  `_FACT_QUOTE_RE` / `_QUOTE_CHARS`, so an invented ASCII single-quoted fact is
  not detected.

Impact: owner audit §7.2 requires short replies to generate only free
commentary while result/price/term/status/support stay exact even on a bad or
failing model, and explicitly forbids restoring removed notes. Actual
user-visible responses can now contradict the server status or reintroduce a
removed note when the model omits sentence punctuation. B2 disabled/status
callback fidelity is affected by the same defect.

### 2. B4 / §7.1 — delivered-part collection does not exclude quotes or statuses

Owner audit §7.1 requires collecting every delivered part in order, accounting
for edits, and **excluding quotes, statuses and buttons**. Independent probe
`raw_behavioral_probe.json` and code inspection show:

- `behavioral_eval._collect_delivered_parts` collects raw `text`/`html` and
  edited text in order and excludes callback answers/buttons incidentally;
- it performs **no exclusion of quoted fragments or deterministic
  status/source/notice text** from bot prose. The probe confirms a message
  containing `Цитата «Цена» и статус включено` is returned verbatim in
  `delivered_parts`;
- real route samples F01/F03 deliver parts containing
  `Подтверждается`/`Источники: ...` links/status text, which are retained and
  passed whole to `_judge_role`/`_judge_pair` as `response`/`delivered_parts`;
- the generated report and README claim
  `excludes quotes, statuses and buttons`, which is not what the code does.

Impact: §7.1 collection acceptance is not satisfied. Once a product LLM is
configured, the judge can score deterministic status/citation/quoted text
rather than only the bot's own authorial speech, so an independent behavioural
PASS cannot be accepted from this harness until the exclusion is implemented.
The current honest `blocked_no_product_llm` status does not make the harness
complete.

## Independently confirmed working

### §7.2 composer/runtime mechanisms

- **Base-Core switch independent of purchased role** (`raw_mechanisms.json`,
  `raw_pinned.json`): with `flags.character_core_enabled=False`, main and
  failure-fallback composition for `speech_plain` keep the paid role exactly
  once; actual real Direct turn with the flag off also sends the paid role;
  ordinary O still receives no role.
- **Pinned `temporary_personality_active`** (`raw_pinned.json`): pinned O stays
  false after purchase; new turn sees A; pinned A stays true after cancel and
  new turn is false; pinned A survives replacement A→B and expiry while next
  turn sees B/O; pinned authorial template falls back exact without a model
  call and new turn voices A; pinned expire composition keeps A and new turn
  has no role; manifest lineage reports the pinned purchase.
- **Whole-read settings budget and diagnostics** (`raw_pinned.json`,
  `raw_unavailable.json`): a hanging first `get_chat_params_checked` returns
  in ~0.05 s with `resolution_state=unavailable`, `degraded=true`,
  `degradation=timeout`; absent chat data returns `absent`/not degraded;
  both checked+fresh failure returns `unavailable`/`fresh_error`; pinned turn
  reads zero cache calls.
- **Compound holders finite expiry** (`raw_mechanisms.json`, `raw_pinned.json`):
  `NaN`, `+Infinity`, `-Infinity`, strings, zero/negative/expired holders are
  all dropped/invalid; valid parallel holder B remains active and is preserved
  by `compose_overlay`; status and active text come from the same live list;
  `now=NaN` is invalid.
- **Manifest-driven request reuse** (`raw_mechanisms.json`): complete request
  is unchanged with one role and one identity copy; an intentionally skipped
  identity is not reintroduced; a manifest with missing core/identity restores
  exactly one copy of each.
- **Short replies** (`raw_b1_routes.json`, `raw_b1.json`): bad model output,
  no model, O mode, deterministic fallback and provider failure keep exact
  server status/support command; the remaining unpunctuated deleted-note/
  status defect is blocker 1 above.

### §7.3 real-route scenarios

Independent `raw_scenarios_probe.json` re-ran 21 targeted IDs × O/A/B and
`sim_check/scenario-results.json` reproduced **73 IDs / 231 runs / 231 PASS**.
Confirmed substantive behavior (not variant-label-only):

- P03 groups provider calls by send-time `chat_id`/turn/stage and rejects
  permutation and double insertion negative controls before the positive check;
- P04 participant overlay vs chat role, P05 real owner-free activation in the
  target chat with 0 invoices/balance delta and an actual delivered=0-price
  order, P07 expiry boundary, P08 real cancel handler + repeated notifications
  + version/idempotency + clear-once + ordinary checkup, P09 standard settings
  API, P10 real purchase/replay/renewal after expiry with no double payment or
  holder, P11 switch without history loss;
- I05/I06 durable due intents through `handle_initiative`; V04 real
  `DirectiveRunner` due reminder with exact text/time and due-role commentary
  (one short-reply call for A/B, exact no-model fallback for O, no duplicate on
  second tick);
- N02 calls the real `NostalgiaWorker.recall_in_conversation` seam with real
  story ref/context rows; N05 runs real nostalgia writer → prepared_text →
  `handle_initiative` → Telegram with no second writer;
- D11 real provider failure → fallback model with identical role layer; D14
  cancel after first delivered part and next-turn O; F01–F04 real Dispatcher
  factcheck facts/links/numbers/critique toggle/OCR delay+resume; V05 real
  shop preview/confirm/deny/cancel and moderation vote execution with exact
  amount/decision/prose.

### B4 behavioural harness mechanics (excluding blocker 2)

- 72 samples = 12 control IDs × 3 × A/B, unique blind IDs, mixed; real routes
  (including N02 conversation recall) selected;
- independent negative probes `raw_behavioral_probe.json` confirm:
  first-sentence-only fails long 5/6 threshold and overall `passed`; shared
  product judge is diagnostic-only (`passed=false`, explicit residual); empty
  required long continuation, missing evaluations, duplicate pairs, missing
  pair samples and judge errors all fail; pair review requires all 36 unique
  pairs;
- `behavioral_check/behavioral-eval-report.json` reports 72
  `blocked_no_product_llm` samples and configured=false; no fake PASS.

### Release hygiene / regressions

`raw_release_checks.txt`:

- worktree clean (`git status --porcelain` 0 entries); base is ancestor;
  `git diff --check` clean; 50 changed files; 38 changed Python files compiled
  with 0 errors;
- PERMsoc changed files 0; owner prompt files changed 0; initiative decision
  files changed 0; shop private-window/addressee files changed 0;
- changed product diff contains no fitted role/name/political/swear heuristics
  and no reroll loop.

`raw_baseline_before.json` / `raw_baseline_after.json`: all 7 baseline probes
FAIL on base `08a7af46d` and PASS on candidate HEAD (participant overlay under
chat role, fresh fallback, truthful unavailable, summary L2 role, summary
review role, metadata dedup, pinned authorial fallback).

`raw_pytest_r06.txt`: 22 passed.
`raw_pytest_focused.txt`: 723 passed, 3 failed, covering personality/shop/
tasks/cancel/owner-free/directives/video/voice/checkup/factcheck/summary:
- `test_summary_l2_writer::test_catalog_delta_sanctioned` (settings field
  count 479 vs 478; README-known pre-existing unrelated fixture drift);
- two `test_summary_generator::TestEpic60RunningSummary` failures in unchanged
  `services/summary_memory.py` scheduling/timing logic (not a changed R06
  contract; reproduced alone, `raw_pytest_summary_recheck.txt`).

## Non-blocking / residual notes

- Round-3 nonblocking invariance artifact inconsistency is fixed: candidate
  `prompt-initiative-invariance.json` now reports 0 prompt text changes and no
  false-positive `CANCEL_*` removals after `ProtectedText` unwrapping.
- README describes `08a7af46d` as base deployed 2.58.377, while the owner audit
  records deployed 2.58.377 as `605893148` and `08a7af46d` as the
  2.58.377-final comparison base; evidence wording should be corrected, not a
  product blocker.
- N02 exercises `recall_in_conversation` with seeded real context/memory rows
  directly, not the full Observer trigger that calls it; real worker,
  journal and sender are exercised, so this is a residual seam note rather
  than a blocker.
- §7.2 context-reduction wording was checked against the real core-switch main/
  fallback/speech_plain/direct paths above; context allocation does not
  rebuild the system role. No separate context-reduction failure was observed.

## §7.4 live / external residual

The container has no configured product LLM (`ADMINBOT_SEMANTIC_ENV_FILE`
unset; no product base_url/api_key/model). The 72-sample semantic run was
therefore **not executed**; `behavioral_check/behavioral-eval-report.json`
honestly records `blocked_no_product_llm`. Real-model behavioural acceptance
remains externally blocked, and its resumption condition is: configure the
product model (and optionally a separate judge) and run
`behavioral_eval.py --out-dir <outside-candidate-dir>` after fixing blockers 1
and 2. No live Telegram/Stars/production verification is claimed.

## Reproduce

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/R06-e7a271ee676b-6b8640db
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4/probe_round4_b1_routes.py "$PWD"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4/probe_round4_behavioral.py "$PWD"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python \
  /workspace/adminbot/evidence/review-source-inputs-r06/round4/probe_round4_pinned.py "$PWD"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. /scratch/r05-venv312/bin/python -m pytest \
  -p no:cacheprovider -q tests/test_r06_personality_all_replies.py
```

Raw artifacts in this directory: `raw_b1.json`, `raw_b1_routes.json`,
`raw_b2.json`, `raw_behavioral_probe.json`, `raw_mechanisms.json`,
`raw_pinned.json`, `raw_unavailable.json`, `raw_scenarios_probe.json`,
`raw_v04_calls.txt`, `raw_baseline_before.json`, `raw_baseline_after.json`,
`sim_check/`, `behavioral_check/`, `raw_pytest_r06.txt`,
`raw_pytest_focused.txt`, `raw_pytest_summary_recheck.txt`,
`raw_release_checks.txt`, and the round-4 probe scripts.
