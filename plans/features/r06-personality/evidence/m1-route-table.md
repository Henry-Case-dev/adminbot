# R06 rev2 · M1 route table (base `08a7af46d6b45f15c4cd11cda49784a2917b62df` → candidate)

Each row was traced from the visible transport back to the generator and again
to the final sender.  "Role source" is the single active chat snapshot
(`prompt_composer.resolve_core_ref` / pinned `turn_snapshot`, chat-wide
`shop.personality` overlay with term/cancel/provenance). Identity/author/
addressee/trigger never selects the role.  Test IDs refer to the 73-ID
deterministic mechanism table (`r06_personality_scenarios.py`) plus the
existing R04/R05/R05B/P0 regressions.

## A. Routes that carry authorial speech

| # | Route path → function | Visible fragment | Role source | Assembly | Failure/fallback | Final sender | Test ID |
|---|---|---|---|---|---|---|---|
| 1 | `handlers/direct_chat.py` → `DirectChatService.handle` → `_plan_direct_l1` (decision profile only) → `_l2_write_answer_impl` (`writer=l2_writer`) | first reply, continuation, correction, long answer | chat snapshot (`turn_snapshot`, run_id=correlation_id), chat-wide paid overlay wins over participant | `prompt_composer.compose_speech_system` (`core` layer once; identity/self-model/expression/humor/style suppressed under temp) or legacy `compose_verbalizer_system(character_block)` when composer OFF | composer exception → base+temp core (`compose_speech_system`); L2 `/` provider fallback reuses the same system; truncation via `l2_continuation` keeps same system; `_fallback_manifest` keeps temp core | `_send_direct_answer` → `send_chunked_reply` / `telegram_send.send_text` | D01–D14, P01–P12, V01/V07/V09 |
| 2 | `direct_chat_service._l2_write_answer_impl` → `l2_continuation.complete_truncated_answer` → `prompt_composer.reuse_composed_speech_system` | continued tail after provider `length` | same pinned turn snapshot | continuation messages reuse original system and assistant prefix; layer presence is derived from the actual request manifest (complete core/identity reused byte-identically; a genuinely missing layer restored once; intentionally skipped identity not reintroduced) | incomplete continuation → honest `None` (no truncated success) | same as #1 | D10, R06 metadata/missing-layer tests |
| 3 | `direct_chat_service` tool-phase system (`writer=tool_phase`) + `_l1_tool_phase`/`chat_with_tools` | intermediate/tool answer, evidence-based reply | same pinned turn snapshot | `compose_speech_system` (composer ON) / legacy system prompt + persona block (OFF); fallback adapter keeps system, rebuilds only user content | provider fallback adapter rebuilds user part only; tool degradation visible to Writer | `_l2_write_answer_impl` → #1 | V01, D14 |
| 4 | `direct_chat_service.generate_initiative_reply` (`writer=initiative_writer`) | initiative reply (SAY decision already made), vote outcome prose | chat snapshot pinned with response key `correlation_id` (or generated `initiative:<uuid>` in speech layer), independent of `target_user_id` | `_initiative_persona_block`/`_l2_write_answer_impl` → `compose_speech_system`; no new role input into decision | writer empty → `writer_failed`; no second writer; recheck regeneration uses same `correlation_id` snapshot | `handle_initiative` → `telegram_send.send_text` | I01–I08, V04 |
| 5 | `direct_chat_service._style_initiative_text` → `style_policy.apply_style_policy` | form pass over prepared initiative/nostalgia text | chat snapshot keyed by the same stable `correlation_id` as authorial generation (nostalgia candidate `_speech_run_id` passed by `_delegate_initiative`; `handle_initiative` generates a stable `initiative:<uuid>` when caller supplied none) | single pass, no LLM rewrite of style; role snapshot pinned at text creation survives expiry/change | fail-open to source text | `handle_initiative` sender | I04, N05, I07, R06 snapshot test |
| 6 | `direct_chat_service.handle_initiative` (`prepared_text` from nostalgia) | nostalgia publication (prepared text once) | role resolved at nostalgia text creation (pinned in authorial call via candidate `_speech_run_id`); stable correlation key also used for any recheck regeneration | `authorial_system` → prepared text → style pass → single send; `handle_initiative` control decisions untouched | publish guard/recheck unchanged; no second generation | `telegram_send.send_text` | N05, I07, I08 |
| 7 | `services/mca_authorial_speech.authorial_system` → `nostalgia_worker` `_generate_text` → `nostalgia_writer` | nostalgia reply, UNCHANGED refusal protocol | pinned authorial snapshot (`turn_snapshot` with generated response id) | `compose_prompt` with core snapshot; genre canon `GENRE_NOSTALGIA_RULES`/`NOSTALGIA_CORE_CANON` kept | builder exception → `authorial_legacy_fallback` keeps same `core` snapshot + genre/functional canon; config off → legacy canon byte-for-byte when O | `handle_initiative` (#6) | N01–N07 |
| 8 | `lore_compiler_service.compile` → `authorial_system(genre=lore)` → `tool_router.compile_lore_story` → Direct `lore_story_override` | lore story delivered as Direct answer | same authorial composer snapshot | `authorial_system` genre `lore`; canonical HTML/lore facts untouched; direct override delivers prepared text | build failure → `authorial_legacy_fallback` (role kept if temp); tool error string is data/status | Direct `_send_direct_answer` or tool result→L2 | N08 |
| 9 | `authorial_system` for `dream`/`story` registered paths | genre texts if invoked | composer snapshot | `compose_prompt` genre rules; dream distillation worker is internal (not a message) | fallback canonical | consumer path | N08 |
| 10 | `summary_generator.generate_and_send` → `_run_hybrid_l2` → `summary_l2_writer.run_l2` | summary title/paragraphs/finale (manual, scheduled, paged, direct L2) | pinned snapshot `run_id=correlation_id`; no user_id required | base L2 genre/JSON/anchor canon + `compose_speech_system(writer=summary_l2_writer)`; JSON/anchors/links/cover/numbers untouched | correction (`_correction_messages`) reuses same messages through `reuse_composed_speech_system`, deriving rendered/skipped layers from the actual request manifest (summary identity intentionally skipped; core reused once); invalid → legacy path; empty/no package → no generation | `_deliver_l2_plain` / `_publish_plain_document` / `_deliver_l2_rich` / `_publish_rich_document` | S01–S05, S08–S10, R06 metadata/missing-layer tests |
| 11 | `summary_l2_review.run_l2_with_review` revision branches (targeted batch/single, full-doc/patch) | revised prose paragraphs/title | same writer snapshot `run_id` | revision system via `compose_speech_system(writer=summary_l2_reviser)`; reviewer JSON stage stays data-only (no speech role) | reviewer outage → degraded/legacy per existing contract; no role rewrites verdict | summary delivery (#10) | S06 |
| 12 | `summary_generator._run_legacy_pipeline` / `_generate_two_call` narrator & editor | legacy summary / Stage-2 narrator | `speech_owner_block(chat_id, run_id=correlation_id)` | genre base + `speech_owner_block` once (or `compose_verbalizer_system(character_block=owner_block)`) | LLM failure → evidence fallback phrase/status; no second author | summary `_send_*` wrappers | S07, S09 |
| 13 | `youtube_summarizer_service.summarize/summarize_transcript/summarize_media_url`, `web_summarizer_service.summarize`, `search_service.research` | video/page/search summaries | `speech_owner_block(chat_id)` pinned role | genre prompt + owner block once; transcript/page/results as user data; timestamps preserved | service error → handler phrases (role-voiced under temp via `authorial_template`, exact pool O/no-model) | handler `send_chunked_reply`/`_reply` | S10, F05, V03 |
| 14 | `factcheck_service.check_claim` single / `_check_claim_two_call` verbalizer / temporal verbalizer | factcheck verdict text, partial/correction/critique prose | `_compose_genre_speech(..., run_id=correlation_id)` snapshot | genre canon + critique block + `compose_speech_system(include_speech_base=True)`; analyst/validator JSON stages have no speech role | single/two-call fallback recomposes same role; deterministic fallback report is factual-only; renderer preserves links/numbers | `factcheck_renderer.render_factcheck`/plain → `send_chunked_reply` | F01–F06 |
| 15 | `factcheck_orchestrator.persona_short_reply` | short clarification / persona reply | `compose_speech_system` snapshot | base instruction + owner layers once | LLM fail → supplied pool exact | orchestrator `send_chunked_reply`/`_reply` | F04, V06 |
| 16 | `checkup_service.CheckupService.checkup` | checkup report free prose | `speech_owner_block(chat_id)` once (chat snapshot) | `_resolve_checkup_base_prompt` (chat→global→factory unchanged) + `{max_symbols}` + owner block once + optional tool addendum + `CHECKUP_FALLBACK_NOTICE` last | outbound style fail-open; empty answer → moji; missing runtime → notice; max symbols/limits preserved; overlay state diagnostics distinguish active/absent/expired/cleared/disabled/invalid/unavailable | `handlers/checkup.py._send_checkup_report` rich→plain fallback | K01–K05 |
| 17 | `shop_vote_lifecycle._compose_public_result` → `generate_initiative_reply` | moderation/personality vote result / terminal edit | chat snapshot via initiative path | same L2 composer; facts/numbers/decision in user data | `_render_factual_fallback` deterministic facts when writer fails | `_send_result_message` / `edit_message_text` | V05, I01–I04 |
| 18 | `shop_outcome_reaction.compose_outcome` | optional shop outcome reaction | `compose_speech_system(writer=shop_outcome)` chat snapshot | `SYSTEM_PROMPT` base + owner layers; deterministic panel/report text never replaced | composer/LLM fail → no optional text (`llm_unavailable`), facts unchanged | `react_to_outcome` bot send | V05 |
| 19 | `meme_initiative._joke_system_prompt` / `_default_joke` | meme internal prompt (image only; no caption) | `compose_speech_system(run_id=job_id)` snapshot | base instruction + owner layers; no caption delivered | compose fail → base; image failure not text | image sender (bytes only) | N08/route-map |
| 20 | `handlers/search.py`, `handlers/web.py`, `handlers/youtube.py`, `handlers/checkup.py`, `handlers/factcheck.py`, `handlers/summary.py` (`_safe_send`), `services/summary_throttling.py`, `services/summary_generator.py` (`_send_ux`), `handlers/shop_service_cancel.py`, `services/free_tasks.py`, `handlers/video_download.py`, `handlers/voice_transcription.py`, `direct_chat_service._authorial_or_template`, `services/factcheck_orchestrator.py` | conversational error/status/clarification/pending/cancel/throttle/ack/UX phrases and same-route status replies | `authorial_template` only when temp active + model available (default product LLM accessor when handler has no service instance); else exact approved pool/template (O parity) | existing `persona_short_reply`/compose_speech_system in role; exact template kept as fallback; technical transcripts/JSON/labels untouched | no model/LLM error → exact template; model down does not fake character | existing `_reply`/`_safe_send`/`send_chunked_reply` | V06, V08, F04/F05, K03, route probe |
| 21 | `direct_chat_service` legacy clarify / `_l2_write_answer_impl` clarify fallback / service refusals / capability unavailable template | short clarification, inability/refusal explanation | `_authorial_or_template` (same rule as #20) | shared short-reply path under temp; exact string O/no-model | fallback exact template; policy/decision never authored by model | `_reply`/`send_chunked_reply` | V06, V01 |
| 22 | `direct_chat_service.resume_deferred_evidence` (deferred image/OCR resume) | deferred answer | `persona_short_reply` with composer snapshot | existing short-reply system; media evidence data | fallback canned phrase only when model unavailable | `telegram_send.send_text` | F04, V03 |
| 23 | `mca_authorial_speech` + `direct_chat_service._style_initiative_text` + summary/factcheck/checkup style passes | final form pass over generated prose | chat snapshot; temp role suppresses permanent owner style rules; extent check kept | deterministic `style_policy.apply_style_policy`, no LLM rewriter | fail-open to source | same route sender | D03, I04, K01, S07 |

## B. Fixed/deterministic fragments (no free authorial voice)

| # | Route path → function | Visible fragment | Role source | Assembly | Failure/fallback | Final sender | Test ID |
|---|---|---|---|---|---|---|---|
| 24 | `smartmodule_phrases.py` approved pools (`CHAT_ERROR_PHRASES`, `CHAT_LLM_DOWN_PHRASES`, `CHAT_LOCK_BUSY_PHRASES`, cooldown, smartmodule busy/dead, fallback notices) | technical/emergency phrase | none (approved literal) | exact pool; Law14 preserved; no new phrase pool generated | provider down/limit/no-model | `_reply`/`send_chunked_reply` | V08, existing Law14 tests |
| 25 | `handlers/direct_chat.py` commands `/clear`, `/persona`, `/tone`, `/forget`, memory command responses | command/service status | none (fixed command protocol/UI) | exact templates; no LLM call | error pool | `_reply` | route-map (fixed) |
| 26 | `handlers/menu.py`, `handlers/info.py`, `handlers/admin_commands.py`, `handlers/debug_config.py` | menu, help/admin canon, diagnostics | none (owner/admin UI canon) | deterministic text | deterministic | `message.answer`/`send_message` | route-map (fixed) |
| 27 | `handlers/shop*.py` panels/buttons/prices/checkout/cancel/access denial; `shop_panel` views | UI labels, buttons, amounts, terms, denial/confirmation facts | none (frontend renders canonical server facts) | deterministic HTML/Markdown/buttons; prices/rights from catalog; no model rewrite | explicit error status | shop panel send/edit/callback answer | V05, V10 |
| 28 | `services/shop_vote_lifecycle._render_result_payload` / `telegram_markup` | Telegram HTML/plain rendering, buttons, anchors | none (transport markup) | local renderer only; model never rewrites final Telegram markup | plain fallback on bad parse | `_send_result_message`/`edit_message_text` | S04/K05/V05 |
| 29 | `services/factcheck_renderer` | verdict headline labels, source labels, links, citations | none (factual renderer) | deterministic HTML/plain from CheckedVerdict; preserves URLs/numbers/quotes | plain fallback same content | `send_chunked_reply` | F06 |
| 30 | `handlers/voice_transcription.py`, `services/voice_transcripts.py` | transcript itself (`🗣:`, verbatim ASR/HTML escape) | none (verbatim user/media material) | exact transcript; quote/excerpt preserved | unavailable notice pool | `_send_once`/`_reply` | V03 |
| 31 | `services/image_generation.deliver_artifact` / `_image_error_block` | image bytes (no authorial caption) + tool error data block | none for bytes/status; explanation later by Writer/route #1/#20 | bytes sent via `send_photo_with_id`; error block is data to Writer | send failure reason preserved | `telegram_send.send_photo_with_id`; explanation #1 | V02 |
| 32 | `services/capability_registry` status/failure templates exposed to Writer or legacy gate | machine status/failure facts | none (owner-editable registry status; role-voiced only via #21 when temp + model) | exact registry template O/no-model; role generation only under temp | exact template | #21 or Writer | V06, K04 |
| 33 | `services/telegram_send.send_text` / `smartmodule_utils.send_chunked_reply` | transport chunks/sanitization, split by whitespace | none (transport) | egress sanitize only; no rewrite | retry/bad-request plain fallback; prepared text reused | Telegram Bot | D12, V09, K05 |
| 34 | `services/progress_reporter.py`, `handlers/video_download.py` | progress bar / download UX text | none (technical UX status) | deterministic progress format | best-effort disabled | bot send/edit | route-map (fixed) |
| 35 | `handlers/shop_panel.py` preview/callback toast, `services/shop_context` offer errors | factual preview/denial toast | none (server facts) | deterministic text/buttons | reason code | callback answer/send | V05 |
| 36 | `services/dream_worker.py` distillation/sleep pipeline | internal beliefs (not a sent message) | none (internal processing) | no public send | internal error telemetry | none | N08 |
| 37 | TTS / voice output | no TTS module exists in repository | n/a | n/a | n/a | n/a | V03 note |
| 38 | `handlers/factcheck.py` / `factcheck_orchestrator` gate pools (no-claim/pending/media/busy) | short conversational status | exact pool O/no-model; `authorial_template` under temp+model | role voicing via existing short-reply path | exact pool | `send_chunked_reply`/`_reply` | F04, F05, V06 |
| 39 | `services/managed_directives.py._execute_loop` (durable task/directive loop final text) | final loop answer delivered by `_finish_loop_delivery` | chat snapshot built at execution/text-creation time (not scheduling time) | `compose_speech_system(writer=directive_loop)` adds role system message ahead of durable goal/data/confirmation rules; goal/clock/confirmation facts stay user data | compose failure → durable base instruction only; empty loop stays refusal; no post-rewrite | `_deliver_parts`/directive sender | R06 route table; existing managed-directive loop delivery tests (I05 is initiative, not loop) |
| 40 | `handlers/summary.py` manual ack/not-ready, `services/summary_throttling.py` throttle phrase, `services/summary_generator.py` fixed UX phrases | short conversational status phrases | `authorial_template` under temp+model; exact approved phrase O/no-model | existing short-reply path with whole deterministic template as protected token; remaining time/cause preserved | exact template fallback; no role on model outage | `_safe_send` / middleware `event.reply` / `_send_ux` | probe summary routes |
| 41 | `handlers/shop_service_cancel.py` direct stop/cancel responses; `services/free_tasks.py` cancel replies; `handlers/video_download.py` download status/error pools; `handlers/voice_transcription.py` STT error/silence pools | short conversational status/cancel/error phrases (never transcript bytes or command UI) | `authorial_template` under temp+model; exact pool O/no-model | existing short-reply path; whole deterministic template is a protected token (quote/ASCII/curly aware), factual state/labels/time/commands preserved; bad/invented output falls back exact | exact template fallback | `_reply`/`_answer`/existing senders | probe additional routes, V03, round3 probes |
| 42 | `services/prompt_composer.py` reused-request path (`reuse_composed_speech_system` manifest-driven) | reused continuation/correction system | same pinned chat snapshot as original request | presence of core/identity is read from the actual request manifest, not unconditional flags: complete request unchanged/no duplicate; missing layer restored exactly once from existing resolution seam; intentionally skipped identity stays skipped | exception → original composed system retained | Direct continuation / summary correction senders | D10, S05, R06 metadata/missing-layer tests |
| 43 | `handlers/checkup.py` diagnostic policy denial messages (`diagnostic_policy.denial_message` via direct `_reply`) | fixed machine/legal denial status (diagnostic gate, publication block) | none (deterministic server policy text) | exact denial message; no role rewrite, no invented capability; admin diagnostic surface only | deterministic policy/status text | `_reply` | route-map (fixed); M1 completeness note |

## D. Revision-2 corrective notes (round-2 review)

- **B1 deterministic spans.** `services/prompt_composer.py:authorial_template`
  accepts `ProtectedText`/explicit protected fragments, discovers formal URLs,
  commands, quoted titles and number/unit spans, sends them to the model as
  structured `{{Fn}}` tokens, validates every token once in order plus absence
  of new numeric/URL/command/quoted facts, renders tokens back to exact
  original values, and falls back byte-identically to the legacy template on
  missing/invalid model output or deterministic-only mode. Callers in
  `services/free_tasks.py`, `handlers/shop_service_cancel.py`,
  `handlers/summary.py`, `services/summary_generator.py`, handlers for
  youtube/factcheck/checkup/search/web/video/voice keep protected status,
  titles, commands, links and numbers.
- **B2 video download visible branches.** `handlers/video_download.py`
  cooldown (probe-fallback), multi-link edited/sent menu and stale/disabled/
  busy callback answers now use the same role path (`_speak_text` /
  `_callback_text`) with one random pool phrase per event; O/no-model keeps
  exact approved pool phrases. `handlers/voice_transcription.py` duplicate
  random choice fixed to one phrase per event.
- **B3 real-route simulation.** `RealR06World` now wires the real Dispatcher
  routers (`summary`, `factcheck`, `checkup`, `search`, `youtube`, `web`,
  `direct`, `voice_transcription`, `video_download`, `shop_panel`,
  `shop_votes`, `shop`) and real `SummaryGenerator`, checkup/factcheck/
  search/youtube/web services, shop panel/payment/worker/votes, nostalgia
  scheduled tick, initiative sender, free-task `DirectiveRunner`, image
  provider simulator and SQLite stores. Scenario IDs P05/P08/P09, S01–S10,
  F01–F06 (incl. real deferred OCR resume F04), K01–K05 (incl. chat/global/
  factory K02 and tool-error/style K04), N01–N08 (lore public delivery,
  scheduled nostalgia, forwarded archive), V02/V04/V05/V06 exercise those
  real routes and assert scenario-specific facts/anchors/quoted values,
  delivery, callback answers, buttons/prices/term/rights and idempotency.
- **B4 behavioral harness.** `evidence/r06-personality-all-replies/scripts/
  behavioral_eval.py` executes the same 72-sample blinded/mixed 12×3×A/B
  design (5-of-6 threshold, first-sentence-omitted long-answer analysis,
  3 blinded randomized A/B pairs per ID) through real Direct Dispatcher,
  initiative handle_initiative+sender, scheduled nostalgia tick, factcheck
  Dispatcher handler/renderer, summary Dispatcher handler+generator delivery
  and checkup Dispatcher handler+report sender; only the product-LLM absence
  remains `blocked_no_product_llm` in this container. If a configured model
  is present without a separate judge, the report sets the explicit
  `judge_reuses_product_model` residual and never claims a full independent-
  judge PASS.
- **R1 factcheck reply target.** `services/factcheck_orchestrator.py` search
  error, `LLMError` and unexpected-error branches all reply to
  `req.target_tg_message_id` (regression test covers all three).

## E. Round-3 + owner audit §7 R06 corrective notes

- **B1 quotes/status.** Quote validation matches guillemets, low/high curly
  quotes, curly single quotes and ASCII double quotes; signatures normalize
  quote typography while rejecting invented/changed quoted text or stray
  quote marks. Unprotected templates are protected as a deterministic token
  by default; explicit `freeform`/`ProtectedText` callers keep partial
  protection. Model output cannot add/replace deterministic status/UI clauses;
  invalid output falls back to exact server text.
- **B2 video callback status.** `vdv:`/`vd:`/`tdq:` disabled, busy and stale
  callback answers preserve exact status (`Скачивание отключено`, busy/stale
  pool phrase); a liar model cannot invert the disabled fact.
- **§7.2 composer.** Purchased temporary role renders even when
  `flags.character_core_enabled=False` in main compose and failure fallback;
  `temporary_personality_active` returns the pinned core truth (buy/cancel/
  expiry/replacement between parts affect only the next turn); whole settings
  read is bounded including the first checked access and diagnostics
  distinguish absent vs unavailable; compound holders apply finite-expiry
  validation to every holder while preserving a valid parallel purchase;
  reuse derives layer presence from the actual manifest; short replies keep
  exact server status/commands and do not regain removed notes.
- **§7.1 behavioral acceptance.** The harness collects all delivered parts per
  reply in order including edits/rich representation, excludes quotes/buttons/
  callback answers, requires the long-answer 5-of-6 omitted-first-sentence
  threshold in overall `passed`, rejects missing/error/empty-long/duplicate
  pair evaluations, and keeps a shared product-model judge diagnostic-only
  (never independent PASS). P03 groups calls by recorded `chat_id`, turn id
  and stage with negative permutation/double-insertion validator controls.
- **§7.3 scenarios.** Variants O/A/B exercise distinct conditions for
  P03–P05, P07–P11, I05/I06, S08, V04; P08 uses the real cancel handler with
  repeated notices/idempotency/clear-once + checkup; P10 uses a real purchase,
  repeated confirmation event replay, renewal after expiry and no double
  payment/effect; D11 exercises provider failure → fallback model with same
  role; D14 cancels after the first delivered multipart piece and checks the
  current series vs next turn; I05/I06 drive real durable due intents;
  V04 delivers the reminder through the real directive runner with due-time
  authorial commentary and exact content/time; N02 uses
  `recall_in_conversation`; N05 uses real nostalgia writer → `prepared_text`
  → `handle_initiative` → Telegram.
- **Evidence.** `owner-audit-probe.json` records the independent negative and
  contract probes; `behavioral-eval-report.json/md` remains honest
  `blocked_no_product_llm` in this container. Shop personal-window/privacy/copy
  implementation is separate and not duplicated in R06.

## F. Round-4 review corrective notes

- **Exact deterministic records.** `prompt_composer._validate_protected_output`
  accepts no prose around fully protected deterministic templates (only
  whitespace; any prepended/appended/changed/case/punctuation variant) and
  returns the exact server template; mixed behavior requires the explicit
  structured contract (`ProtectedText` partial protected spans or
  `allow_commentary=True`). ASCII single quotes are part of quote parsing and
  signatures (apostrophes inside words are not quotes); invented/changed/
  reordered/duplicated protected tokens/URLs/commands/numbers and restored
  removed notes are rejected independent of punctuation/case/final period.
- **Routes.** Shop stop/cancel replies (including `/paysupport`), summary/free
  task cancellation records, video disabled callback and other machine
  statuses keep the exact record; shop cancel also overrides partial caller
  protection to protect the whole record. Broad `allow_commentary` is not used
  on status-bearing phrase pools (video cooldown/disabled/busy/stale, voice,
  search/web/youtube/checkup/factcheck/direct/summary); genuine mixed
  commentary uses explicit partial `ProtectedText` spans, `freeform`, or
  `ProtectedText(authorial=True)` (due-time reminder commentary).
- **Behavioral collection.** Delivered judge input is separated structurally:
  quote/blockquote, deterministic verdict/status/notice blocks, renderer
  source/link blocks, links/URLs, buttons and callback answers are excluded;
  ordered authorial parts (including edits/rich) are kept. Long-answer
  start/middle/end/omitted-first-sentence use authorial text only. Probe
  covers quote/status mix, real F01/F03 and a negative role-only-in-status/
  quote control.

## G. Round-4 targeted recheck notes

- **URL/token boundaries.** URL spans trim terminal prose delimiter
  punctuation structurally (unless explicitly protected); validation checks
  facts/quotes only in outside token segments and validates rendered token
  boundaries (comma/period/colon/close-quote/space allowed; direct word/URL/
  command continuation and changed/invented facts rejected). Mixed boundary
  commentary after URL/command tokens is valid and preserves exact tokens.
- **Status exactness.** `allow_commentary=True` alone cannot unlock a
  deterministic template. Status pools keep exact server templates even with
  role model call; liar/unpunctuated/extra state claims fall back. Genuine
  mixed/authorial contracts remain explicit.
- **Behavioral collection.** Delivery provenance/kinds are structured at the
  producer/sender boundary (`DeliveryText`/context metadata in
  `services/telegram_send.py`, propagated through plain/rich/edit/chunked
  sends, recorded by the virtual session; factcheck/checkup producers tag
  verdict/authorial/source/notice segments). Collector trusts structured
  kinds: non-authorial parts excluded whole even with role prose; authorial
  parts kept in order with edits/rich. Untagged raw strings are authorial
  except exact full product deterministic/research templates, renderer source
  blocks, structural quotes/blockquotes/links and machine-envelope fields
  (underscore/hyphen names, numeric/machine values). No `" и "` splitting or
  word/length/label heuristics; all multi-sentence status/notice/verdict-word
  prose and near-match headings preserved; structured actual-role negatives
  fail; real F01/F03/K01 authorial-only judge input verified.

## C. Owner-excluded PERMsoc plugin (out of R06 scope)

Per the permanent owner exception in `AGENTS.md` (Law 01), PERMsoc is an intentionally isolated specialized plugin. Its owner-approved hardcode, personal reactions, template replies, triggers, probabilities and individual logic are excluded from general Law 01 requirements and from temporary-personality unification R06. R06 does **not** apply temporary personality to PERMsoc's own reactions, does **not** replace its templates with model generation, and does **not** change its triggers/probabilities/behavior. Ordinary bot replies in PERMsoc chats that are not plugin-owned remain under general rules.

Out-of-scope plugin-owned mechanisms/files (reverted to base behavior):
`handlers/kostik.py`, `handlers/alan.py`, `handlers/alan_greeting.py`, `handlers/slavik.py`, `handlers/war_alert.py`, `handlers/slava_presence.py`, `handlers/dead_page_delete.py`, `services/mimic_relay.py`, `services/goodmorning_relay.py`, and other PERMsoc gate/trigger code (`services/permsoc.py`, `handlers/olya.py`/olya relay, `handlers/common.py`, `handlers/vasya.py`). PERMsoc routes are not M1 blockers and are not part of the simulator/behavioral role-unification acceptance; ordinary Direct chat tests in those chats remain applicable.
