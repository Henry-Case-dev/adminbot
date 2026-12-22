# R06 rev2 · unified temporary personality across all visible replies

Comparison base SHA: `08a7af46d6b45f15c4cd11cda49784a2917b62df`
(2.58.377-final comparison base; the owner audit records deployed 2.58.377
as `605893148`). Candidate: branch `feature/r06-personality-all-replies`:
feature commit `13d7cf60f`, PERMsoc owner-exception documentation commit
`7a7ee4180`, revision-2 fixes commit `739440c26`, docs checkpoint
`6f511003b`, round-2 corrective commit `2a6e4912e` (B1/B2/B3/B4/R1),
round-3 + owner audit §7 corrective commit `ff153d561`, docs checkpoint
`026d1fd34`, round-4 corrective candidate `f6d5d53ed`, round-4-recheck
corrective candidate `62da3c23b`, round-4-recheck2 corrective candidate
`0dd293aff`, round-4-recheck3 corrective candidate `165346f05`, and
round-4-recheck4 fallback corrective candidate `8bd5c8da7` (this docs
checkpoint records that SHA on the same branch).

## Round-4 targeted recheck corrective (this candidate)

The targeted recheck blockers are fixed structurally at the owning mechanism:

- **URL/token boundaries.** URL spans now stop at prose delimiter punctuation
  (comma/period/colon/close-quote/closing bracket/space) unless punctuation is
  explicitly protected; valid mixed `ProtectedText` commentary after a URL or
  command token (`{{URL}}, готово`, compact separators, boundary punctuation)
  is preserved. Token validation scans only outside token segments (tokens are
  never rescanned together with adjacent commentary punctuation); direct
  word/URL/command continuation and changed/invented facts still fall back to
  the exact base.
- **No broad status commentary.** `allow_commentary=True` alone no longer
  unlocks deterministic status templates. Video (cooldown/disabled/busy/
  stale/multi-link/error), shop cancel/`/paysupport`, free-task cancel,
  summary/checkup/factcheck/voice/search/web/youtube/direct status pools keep
  the exact deterministic server template even under a liar/unpunctuated model;
  the role model call may still occur, but its rewrite is rejected. Genuine
  mixed behavior remains through explicit partial `ProtectedText` spans,
  `freeform`, and the explicit `ProtectedText(..., authorial=True)` structured
  contract used for due-time reminder commentary.
- **B4 structural collection.** Removed all raw-text label/length heuristics
  from `behavioral_eval.py`. Delivery provenance/kinds now travel from the
  producer/sender boundary: `services/telegram_send.py` defines structured
  `DeliveryText`/context metadata (`kind`, ordered `segments` with kinds);
  `send_text`, `send_rich_message`, `edit_text_safe` and `send_chunked_reply`
  propagate it; the virtual Telegram session records it per message/rich/edit;
  `factcheck_renderer` tags verdict/authorial/source/notice segments;
  `checkup_service` tags authorial report vs deterministic research notice and
  the handler preserves metadata. Collector treats structured non-authorial
  kinds as authoritative and excludes the whole part even if it contains role
  prose/corruption (`Статус:`, `Status:`, `Подтверждается`, execution/partial
  notices with full/short/semicolon role variants); tagged authorial parts
  stay in order (edits/rich preserved). Untagged raw strings are authorial
  except exact full product deterministic templates/research note templates,
  renderer source blocks (exact heading line + numbered link rows), structural
  quotes/blockquotes/links and machine-envelope fields (underscore/hyphen
  field names with numeric/machine values such as `chat_id: -1005778012842`,
  `user_id: 42`, `request-id: abc_1`, `step_id: 12_ab`, `Status: ok_1`,
  `K1: a_b`). All ordinary authorial prose—multi-sentence `Статус:`/`Status:`/
  `Заметка:`/`Совет:`/`Цитата:`/`Источник:`/`Notice:` sentences, verdict-word
  sentences (`Подтверждается успех.`), near-match producer headings,
  `step-id: 12`, `Status:ok`, prose envelope values—is preserved verbatim.
  Negative controls use structured status-kind delivery records/actual
  producer statuses and fail formula/judge; real F01/F03/K01 judge input is
  authorial-only.
- **Evidence honesty.** `owner-audit-probe.json`, `behavioral-eval-report.
  {json,md}`, scenario matrix and invariance evidence are regenerated; the
  behavioral harness remains honestly `blocked_no_product_llm`.

## Round-4 review corrective (previous check)

The remaining round-4 blockers are fixed without weakening earlier fixes:

- **B1/B2 deterministic exactness.** `_validate_protected_output` now accepts
  no model prose at all around a fully protected deterministic template
  (whitespace only; prepended, appended, changed, unpunctuated, case/period
  variants all fall back to the exact server record). Structured mixed
  contracts remain valid: explicit partial `ProtectedText` spans, `freeform`,
  and the explicit `ProtectedText(..., authorial=True)` structured contract
  preserve genuine free authorial segments around exact protected facts (broad
  `allow_commentary` on deterministic status pools is not used). ASCII single
  quotes `'...'` are matched/signatured too
  (apostrophes inside words are not quotes); invented/changed/reordered/
  duplicated protected tokens/URLs/commands/numbers and restored removed
  notes are rejected regardless punctuation/case/final period.
- **Affected routes.** Shop stop/cancel `_reply` (including partial
  `ProtectedText` with `/paysupport`), summary/free-task cancel records,
  video disabled callback and similar machine statuses always preserve the
  exact server record or fall back to the exact deterministic template on
  invalid/extra output. Actual-route regressions cover these blockers plus
  valid mixed authorial text.
- **B4 / §7.1 collection.** `behavioral_eval.py` now separates structured
  delivery envelopes from judge input: quotes/blockquotes, deterministic
  status/verdict/notice blocks, renderer source/link blocks, HTML anchors,
  URLs, buttons and callback answers are excluded; ordered authorial parts
  including edits/rich representation are retained. Long-answer
  start/middle/end and omitted-first-sentence scoring use that authorial
  text only. Owner probe includes quote/status mix collection, real F01/F03
  route checks (raw delivery has sources/links, judge input only authorial
  prose) and a negative control where the role marker exists only in a
  status/quote block and cannot reach the judge or pass.
- **Evidence.** `owner-audit-probe.json`, `behavioral-eval-report.{json,md}`,
  `scenario-results.json` and invariance evidence were regenerated; the
  behavioral harness remains honestly `blocked_no_product_llm`.

## Round-3 review + owner audit §7 corrective (previous candidate)

The round-3 independent blockers (B1/B2/B3) and the owner audit §7 R06 items
are addressed in this candidate while preserving the round-2 fixes:

- **B1/B2 deterministic text.** `authorial_template` protects all quote-pair
  typographies (guillemets, curly, ASCII), rejects invented/changed quotes,
  protects whole unprotected templates as exact tokens, and enforces exact
  server status/commands/time/limits even on a liar, failing or bad model.
  Video callback stale/disabled/busy branches retain exact status facts.
- **§7.2 composer/runtime.** Main and failure-fallback composition apply an
  already-purchased temporary role even when the base Core switch
  `flags.character_core_enabled=False`; pinned `temporary_personality_active`
  returns the pinned truth for both outcomes; settings read timeout covers the
  whole read (including first checked access) and distinguishes absent vs
  unavailable; finite-expiry validation applies to every compound holder while
  preserving valid parallel purchases; `reuse_composed_speech_system` derives
  core/identity presence from the actual request manifest (complete request
  unchanged, genuinely missing layers restored once, intentional skips kept);
  short replies keep exact server status/support command and cannot restore a
  removed note.
- **§7.1 acceptance honesty.** `behavioral_eval.py` collects all delivered
  parts per reply in order (including edits/rich representation), includes the
  long-answer omitted-first-sentence 5-of-6 threshold in overall `passed`,
  rejects missing/error/empty-long/duplicate-pair contributions, and keeps a
  shared product-model judge diagnostic-only (never independent PASS). P03
  groups provider calls by send-time `chat_id`, turn id and stage with
  negative permutation/double-insertion controls that must fail first.
- **§7.3 scenarios.** Variant O/A/B conditions are genuinely distinct for
  P03–P05, P07–P11, I05/I06, S08, V04. P08 uses the real cancel handler with
  repeated cancellation notices, idempotency and clear-once + ordinary
  checkup; P10 uses a real purchase, repeated confirmation event replay,
  renewal after expiry and no double payment/effect; D11 uses a real provider
  failure → fallback model with the same role; D14 cancels after the first
  delivered multipart piece and checks the current series and next turn;
  I05/I06 drive real durable due intents; V04 delivers through the real
  free-task scheduler with due-time B-role commentary and unchanged exact
  reminder/time; N02 uses `recall_in_conversation`; N05 uses the real
  nostalgia writer → `prepared_text` → `handle_initiative` → Telegram path.
- **Evidence accuracy.** `collect_invariance.py` unwraps `ProtectedText(...)`
  AST nodes; `owner-audit-probe.json` carries independent negative/contract
  probes for quote/status, core-flag, pinned active, timeout, compound
  holders, short replies, P03 negative controls and behavioral formula
  controls. No PERMsoc file is changed; shop personal-window/privacy/copy work
  remains on its separate branch.

## Owner scope correction (PERMsoc)

Per the permanent owner decision recorded in `AGENTS.md` (Law 01), PERMsoc is
an intentionally isolated specialized plugin. Its owner-approved hardcode,
personal reactions, template replies, triggers, probabilities and individual
logic (including `kostik`, `alan`, `slavik`, `war_alert`, `mimic`,
`goodmorning`, `common`/`vasya`, `olya`, Slava/dead-page plugin reactions) are
excluded from general Law 01 and from R06 temporary-personality unification.
All previously modified PERMsoc plugin files were reverted to base
(`08a7af46d`): `handlers/kostik.py`, `handlers/alan.py`,
`handlers/slavik.py`, `handlers/war_alert.py`, `handlers/slava_presence.py`,
`handlers/dead_page_delete.py`, `services/mimic_relay.py`,
`services/goodmorning_relay.py`. No temporary personality is applied to
PERMsoc plugin reactions, their templates are not replaced with model
generation, and their triggers/probabilities/behavior are unchanged. Ordinary
non-plugin bot replies in PERMsoc chats remain under the general R06 rules.

## Outcome

A chat-wide paid temporary personality is one authoritative snapshot for every
visible message spoken by the bot: Direct replies/continuations/tool answers,
initiative (including vote result prose), nostalgia and authorial genres,
summaries (including L2 direct prose, correction and reviewed revisions),
factcheck outputs, checkup, shop outcome reactions and safe authorial
templates.  Buyer/author/addressee/topic/trigger/genre/delivery do not select
or modify the personality.  Other chats, participant settings and permanent
settings never leak into an active paid window.  At expiry/cancel/restore the
existing permanent mechanism returns; no expiry extension or false success is
recorded.

## Deliverables

- `plans/features/r06-personality/evidence/m1-route-table.md` — full M1 route
  table (transport → generator → sender; role source, assembly, failure path,
  test ID; fixed/deterministic fragments and reasons).
- `plans/features/r06-personality/evidence/scenario-results.{json,md}` — 73
  scenario IDs, variants O/A/B + C/D extras for D03/I01/N01/F01/S01/K01 =
  231 runs, all 231 PASS. Runs execute through `RealR06World` with real
  aiogram Dispatcher routes and virtual Telegram sender: Direct handler,
  shop panel/callbacks/payment/worker/votes/PersonalityEffect, summary
  `/summary` handler + real `SummaryGenerator` delivery, factcheck
  Dispatcher handler/service/renderer (incl. deferred OCR resume), checkup
  Dispatcher handler/report sender, Search/YouTube/Web handlers, nostalgia
  scheduled tick, initiative `handle_initiative` + sender, lore public tool/
  Direct delivery, free-task `DirectiveRunner`, image provider boundary and
  real SQLite stores; only external Telegram/model boundaries and clock are
  simulated. Scenario-specific checks cover facts/titles/numbers/links/
  quotes, real callbacks/buttons/prices/term/rights, delivery and
  idempotency (incl. K02 chat/global/factory, K04 tool error+style, V02
  success/provider error, P05 owner-free, P08 real cancel+checkup, P09
  settings API, S01–S10 topics/anchors/corrections/review/legacy,
  F01–F06 fixed facts/missing time/numeric critique/OCR delay/long render,
  N01–N08 archive/forwarding/scheduled/prepared/lore, V04 scheduled
  reminder A→B, V05 shop confirm/cancel/denial + moderation vote, V06
  search clarification/YouTube limit/Web refusal). No tautologies, no K02
  monkeypatch, variant-aware P01/P12/D14.
- `plans/features/r06-personality/evidence/before-after.{json,md}` — seven
  baseline bypasses fail on base and pass on candidate (participant overlay
  under chat role, cache failure fresh fallback, truthful unavailable
  degradation, summary L2 role, summary review revision role, metadata role
  dedup, authorial fallback pinned role).
- `plans/features/r06-personality/evidence/prompt-initiative-invariance.{json,md}`
  — owner speech/style/genre/factory prompt files unchanged (0 text changes);
  initiative decision files (`initiative_observer.py`, `mca_intents.py`,
  `direct_l1.py`, `publication_coordination.py`) byte-identical; direct
  `plan_initiative_decision` source identical; `handle_initiative` only two
  speech-plumbing lines (passing `run_id` to the existing style pass), no
  decision/recipient/schedule/SendRecheck changes.
- `plans/features/r06-personality/evidence/behavioral-eval-report.{json,md}` —
  §8.1.5 harness: 12 control IDs x 3 generations x A/B = 72 samples,
  generated through real product Dispatcher/delivery routes and prompts
  (Direct, initiative handle_initiative+sender, scheduled nostalgia tick,
  factcheck Dispatcher handler/renderer, summary Dispatcher
  handler+generator delivery, checkup Dispatcher handler+report sender),
  blinded/mixed, 5-of-6 threshold per ID, first-sentence-omitted analysis for
  long answers, and 3 randomized blinded A/B pair reviews per ID. In this
  container product LLM is not configured: status `blocked_no_product_llm`;
  no semantic PASS is claimed. A separate configured judge is used when
  provided; otherwise the report records the explicit
  `judge_reuses_product_model` residual and does not label shared-judge
  output as a full independent-judge PASS.
- `evidence/r06-personality-all-replies/scripts/` — rerun commands:
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/run_r06_sim.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/baseline_compare.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/collect_invariance.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/behavioral_eval.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/owner_audit_probe.py "$PWD" --out plans/features/r06-personality/evidence/owner-audit-probe.json`
  (use the shared venv, e.g. `/scratch/r05-venv312/bin/python`).

## Code changes (routes)

- `services/shop_personality_session.py`: controlled time seam; truthful
  overlay state helper (`active`/`expired`/`cleared`/`disabled`/`invalid`/
  `absent`), half-open `[start, expires_at)` unchanged.
- `services/prompt_composer.py` M2 diagnostics: `resolve_core_ref` derives
  `personality_state(raw_chat/raw_user)` into `resolution_state`
  (`active`/`absent`/`expired`/`cleared`/`disabled`/`invalid`/`unavailable`)
  and logs non-active/unavailable states for truthful diagnostics.
- M3 metadata dedup wired in production: `reuse_composed_speech_system`
  re-composes an already-composed system with
  `pre_rendered_layers={core, identity}` metadata; Direct L2 continuation and
  summary L2 correction reuse it, and the composer skips already-rendered
  layers by metadata (never text search), so the active role appears once.
- M2/M6 snapshot propagation: nostalgia candidate stores `_speech_run_id` and
  passes it through authorial generation, fallback, `handle_initiative` and
  the final style pass; `handle_initiative` establishes a stable
  `initiative:<uuid>` when no correlation id was supplied, and
  `generate_initiative_reply` reuses a supplied correlation id for recheck
  regeneration.
- `services/prompt_composer.py`: chat-wide paid role authoritative over
  participant overlay (no replace/append while active; participant semantics
  preserved outside); cache read distinguishes absence/unavailable with one
  bounded fresh-source fallback and explicit degraded diagnostics (no foreign
  role/false success); pinned snapshot keys via run id or generated response id;
  metadata-based pre-rendered layer dedup; metadata flags/lineage in manifest;
  `authorial_template`/`authorial_short_reply` role voicing only while temp
  active, exact legacy template O/no-model; fallback keeps pinned snapshot.
- `services/direct_chat_service.py`: Direct L2/continuation/tool phase role via
  existing composer (composer ON/OFF parity); short/template replies (clarify,
  capability/service refusal, deferred resume) voiced in role under temp with
  exact O/no-model fallback; initiative snapshot key independent of addressee,
  same revision style pass, no decision changes.
- `services/mca_authorial_speech.py`, `services/nostalgia_worker.py`,
  `services/lore_compiler_service.py`: authorial snapshot captured before
  generation, fallback keeps role + genre/functional canon; `GENRE_*` prompts
  untouched.
- `services/summary_l2_writer.py`, `services/summary_l2_review.py`,
  `services/summary_generator.py`: L2 writer/correction and reviewed revisions
  attach active role once via composer (`run_id` snapshot); legacy summary
  runs use pinned `speech_owner_block`; JSON/anchors/sources/links/numbers/
  cover/layout untouched.
- `services/factcheck_service.py`, `services/factcheck_orchestrator.py`,
  `handlers/factcheck.py`: run-id snapshot through existing genre speech seam;
  short/gate/error templates voiced in role only under temp+model, exact
  legacy pools otherwise; fact extraction/verdict/source bindings role-free.
- `handlers/checkup.py`, `handlers/search.py`, `handlers/web.py`,
  `handlers/youtube.py`: status/error/clarification templates role-voiced only
  under temp+model; checkup base resolution, style/limits/fallback notice and
  rich→plain delivery untouched.
- `services/managed_directives.py` loop execution composes its system in the
  active chat role at execution time; summary ack/throttle/UX, YouTube STT
  media/error pools, factcheck handler legacy/gate pools, direct shop
  stop/cancel and free-task replies, video download and voice transcription
  status pools use `authorial_template` under temp+model with exact approved
  pools outside temp/no-model.
- Round-2 corrections: B1 `ProtectedText`/structured protected tokens +
  validation/fallback in `services/prompt_composer.py` and protected callers
  (`free_tasks`, shop cancel, summary/throttle/UX, factcheck, checkup,
  youtube, video/voice); B2 video cooldown/multi-link/callback role paths and
  single random pool draw; B3 real-route `RealR06World` plus scenario-specific
  P/S/F/K/N/V checks; B4 behavioral harness real routes/delivery and
  explicit shared-judge residual; R1 factcheck v2 error replies restored to
  `req.target_tg_message_id` (all three branches tested).
- Round-3 + owner audit §7 corrections: `services/prompt_composer.py`
  quote-style/protected-template validation, whole-read timeout, pinned
  active truth, main/fallback purchased-role independence from base Core
  switch, manifest-driven reused-request layers; `services/shop_personality_session.py`
  finite-expiry holders and truthful composite status; `services/free_tasks.py`
  / `handlers/shop_service_cancel.py` exact protected status/commands;
  `services/managed_directives.py` due-time authorial commentary for free-task
  reminder delivery; `tests/support/r06_real_world.py` real clock alignment,
  due-intent/invitation/archive/nostalgia recall helpers, provider fallback
  model simulation and stable scenario isolation; scenario content rewrites
  and negative controls; behavioral harness honesty/collection/long-threshold
  changes. `plans/features/r06-personality/evidence/{scenario-results,
  behavioral-eval-report,prompt-initiative-invariance,owner-audit-probe}.{json,md}`
  regenerated.
- Round-4 corrections: `services/prompt_composer.py` strict exact validation
  for fully protected deterministic templates plus structured mixed opt-in and
  ASCII single-quote parsing; `handlers/shop_service_cancel.py`,
  `handlers/video_download.py` and conversational phrase-pool helpers
  (`handlers/{search,web,youtube,checkup,factcheck,summary}.py`,
  `handlers/voice_transcription.py`, `services/factcheck_orchestrator.py`,
  `services/direct_chat_service.py`) use the appropriate exact or explicit
  mixed contract; `services/factcheck_renderer.py` / `services/tool_loop.py`
  expose structural source/notice constants; `evidence/.../behavioral_eval.py`
  separates authorial judge input structurally and `owner_audit_probe.py`
  carries round-4 real-route/negative checks.
- Round-4 targeted recheck corrections: `services/prompt_composer.py`
  structural URL span trimming/token boundary validation/outside-segment fact
  checks and explicit `ProtectedText(authorial=True)` contract (no broad
  status commentary); removed broad allow_commentary opt-ins from status-route
  helpers; `evidence/.../behavioral_eval.py` structural product-identity
  status/notice filtering, multiline quote/blockquote removal, envelope-field
  parsing and authorial preservation; `owner_audit_probe.py` recheck probes;
  tests/scenarios updated for exact deterministic status pools; README/M1
  claims aligned with actual code behavior.
- Round-4-recheck3 delivery-provenance corrections: `services/telegram_send.py`
  adds `DeliveryText`/context delivery metadata (`kind`, ordered `segments`)
  propagated through plain/rich/edit/chunk senders; virtual Telegram session
  records it per delivered message/edit; `services/factcheck_renderer.py`
  tags verdict/authorial/source/notice blocks and re-projects `DeliveryText`
  segments onto the exact `visible_text` fallback payload when an HTML chunk
  degrades to plain (single/chunked/multi-source degraded source rows keep
  structured kinds and stay excluded); `services/checkup_service.py`
  and `handlers/checkup.py` tag/preserve authorial report vs research notice;
  `evidence/.../behavioral_eval.py` trusts structured kinds, treats ambiguous
  untagged raw prose as authorial (only exact full product templates, source
  blocks, quotes and machine envelopes match), removes heuristic label/length
  inference, and extends machine-envelope grammar; `owner_audit_probe.py` and
  R06 tests cover all natural/envelope/structured-negative cases, real
  F01/F03/K01 authorial-only judge input.
- Tests: `tests/test_r06_personality_all_replies.py`,
  `tests/support/r06_real_world.py` (real-route virtual world),
  `tests/support/r06_personality_sim.py`,
  `tests/support/r06_personality_scenarios.py`; updated two old participant
  scope assertions to rev2 P04 contract in
  `tests/test_lp_personality_override_behavior_01.py` and
  `tests/test_shop_agentic_execution.py`. New tests cover all overlay states
  and diagnostics, production metadata reuse on continuation/correction,
  nostalgia style snapshot across expiry, stable initiative correlation key
  and recheck snapshot.

## Verification

- `tests/test_r06_personality_all_replies.py`: **26 passed** (all 231
  real-route matrix runs + real shop purchase/payment/worker/cancel/idempotency
  + cache timeout/whole-read diagnostics + manifest-driven metadata reuse and
  missing-layer restore + authorial fallback + protected quote/status facts +
  video missed/disabled/callback status preservation + quote-style/status
  inversion tests + round-4 exact deterministic/mixed-valid/ASCII-single-quote
  route regressions + recheck URL-boundary/status-route exactness + structural
  behavioral authorial-collection/negative controls + factcheck HTML→plain
  single/chunked/multi-source fallback provenance regression +
  pinned active both truths + compound finite expiry + short-reply
  failure/removed-note tests + P03 negative validator controls + behavioral
  formula negative controls + R1 factcheck reply target).
- `evidence/r06-personality-all-replies/scripts/run_r06_sim.py`: **73 IDs /
  231 runs / 231 PASS**; `collect_invariance.py`: all owner prompt files and
  initiative decision files unchanged, modified prompt-constant paths empty
  (ProtectedText unwrapping); `baseline_compare.py`: 7/7 baseline failures
  fixed, 0 candidate failures; `behavioral_eval.py`: honest
  `blocked_no_product_llm` with 72 blinded samples; `owner_audit_probe.py`:
  all negative/contract probe booleans true, including round-4/recheck ASCII
  single quote rejection, unpunctuated status rejection, mixed URL boundary
  acceptance, allow-commentary status liar rejection, structured delivery
  kind/segments collection exclusion with natural authorial preservation
  (multi-sentence status/notice/verdict-word prose and near-match headings),
  machine-envelope exclusion (underscore/hyphen fields, numeric/machine
  values), multiline quotes, actual-role structured status negative controls,
  real F01/F03/K01 judge-input authorial-only checks and negative
  role-in-status/quote control (see
  `plans/features/r06-personality/evidence/owner-audit-probe.json`).
- Focused affected regressions recheck: **534 passed** across video download,
  mod ACL/video adapters, free-task cancellation, factcheck orchestrator/
  renderer, search/SmartModule phrases, shop cancel, summary throttling,
  checkup handlers/service and direct speech suites; 3
  `test_checkup_contract` fake-LLM `role`-kwarg failures are the same known
  pre-existing unrelated fixture drift noted below (as are
  `test_summary_l2_writer` settings field count and
  `test_p0_checkup_core_contract` migration fixture). Round-4-recheck independent probes reproduced: B1 URL boundary
  punctuation commentary accepted, mixed invalid all fallback, allow-commentary
  status liar rejected and video cooldown exact; B4 exact product templates
  and source/quote/envelope structures excluded, all multi-sentence natural
  authorial prose and near-match headings preserved, machine envelopes with
  underscore/hyphen fields excluded, structured status+actual-role negative
  controls fail, multiline quotes removed, real F01/F03/K01 authorial-only
  judge input; round4-recheck4 fallback probes: HTML→plain fallback chunk
  carries structured segments, degraded plain source rows excluded and
  leaked_source false, chunked 16/16 metadata projected.
  `py_compile` changed modules; `git diff --check` clean; PERMsoc files diff
  to base empty.
- Known pre-existing unrelated failures observed on base-style fixtures and not
  touched by R06: `test_add_exp_expression` web JS `'allowed'` assertion;
  `test_summary_l2_writer` settings field count; checkup contract fake LLM
  `role` kwarg; ur_c_clock factcheck fake answer shape; two direct-chat name
  map tests. None are in modified R06 contracts; no R06 test regressed.

## Real-model status / blocker

Product LLM (`base_url/api_key/model`) is not configured in this container
(`ADMINBOT_SEMANTIC_ENV_FILE` unset, no settings/hot values).  Therefore:
- semantic behavioral acceptance (12 IDs x 3 A/B) was **not executed**;
- harness and blinded 72-sample manifest are ready:
  `evidence/r06-personality-all-replies/scripts/behavioral_eval.py`;
- full semantic verification requires a configured product model and must run
  the §8.1.5 harness; no wording-fitted PASS was produced.

## Residual / notes

- No TTS output module exists in repository; V03 checks transcript/data
  preservation + Direct role; voice-output route is documented absent in M1.
- Generated images carry no model caption (bytes only); accompanying text is
  Direct Writer prose or structured error data handled by the active role.
- V04 scheduled reminder uses the real free-task `DirectiveRunner`: scheduling
  acknowledgment is in the source role, the due role is checked at execution,
  and due delivery makes one short-reply authorial call in the active due role
  with the exact reminder/time protected (variant O/A/B exercise distinct
  role/time conditions; O/no-model keeps exact reminder without a model call);
  repeated scheduler ticks produce no duplicate.
- Dream/story authorial genre helpers have no public Telegram send handler in
  this tree; N08 verifies their role composition and non-delivery while the
  implemented public lore story path is delivered through real Direct/tool
  route. Internal dream/sleep processing is not a user-visible message.
- Existing approved fixed phrase pools (`CHAT_ERROR_PHRASES`, etc.) remain
  exact under O/no-model and are not rewritten by postprocessors.
- Prompt/style/genre/author prompts and decision logic remain owner-owned and
  unchanged; no deploy/version bump performed by Builder.
