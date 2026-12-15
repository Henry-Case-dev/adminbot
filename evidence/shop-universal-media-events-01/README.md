# SHOP-UNIVERSAL-MEDIA-EVENTS-01 — durable multimodal media references and event/conditional tasks

## Candidate binding

- Base: `41ba8bf45505bf72ac6a542a345acabc47e50c5d` (product 2.58.350).
- Product candidate: `a0bf98131446f04f14021f5d71ff8764df9a49cc`
  (tree `654e62d0fe66103e99312ab3530800a5bcf39f1f`), branch
  `feat/shop-universal-media-events-2026-12-15`.
- Evidence HEAD: the commit containing this evidence directory on the branch.
- Fixture/render/gap JSON records bind commit/tree/base and candidate file
  SHA-256; no Builder worktree path is stored as evidence identity. Root
  `README.md` is included in `SHA256SUMS`.

## Scope and what changed

Implemented the durable media/event contract on top of the integrated 2.58.350
base plus the independent Reviewer follow-up fixes:

- **Durable media references (`services/media_references.py` + extended
  `services/media_artifacts.py`).** Attachments from Telegram messages,
  replies, saved artifacts, task checkout and event payloads register as
  durable assets (`med_<sha256>`) with stored bytes and/or persisted Telegram
  `file_id` metadata. Opening an asset succeeds after restart; bytes are
  hydrated through the existing streaming `media_download` API. Public
  descriptors/prompt blocks expose `asset_id`, kind, mime, filename, source,
  message id and stored flag, never raw Telegram `file_id`. Ambiguous or
  unavailable references fail honestly, never picking a random asset.
- **Event occurrences keep media (`services/managed_directives.py`,
  `handlers/direct_chat.py`).** `action_directive_events.content_json` stores
  the whitelisted media descriptor (including server-side `file_id`) next to
  the existing text/kind/media_kind fields. `DirectiveStepContext.event`
  projection and loop/tool prompts expose only the durable public media
  projection; the executor reads the full stored row to hydrate actual bytes.
  Deliver steps accept explicit `media`/`media_ref` (asset id, mapping,
  `$ref`); tool steps expose `artifact`/`artifact_id`/`media_asset_id`/
  `artifact_ref` for `$ref: steps.N.artifact`. Tool JSON failures retain
  honest error status.
- **Event/conditional triggers (`managed_directives.py`,
  `shop_task_plan.py`).** Added optional `source`, `weekdays`, `tz` and
  `time_window: {start,end}` (HH:MM, overnight wrap) alongside existing
  `every_n`, media/content filters, `semantic` and `text_contains`. Planner
  overwrites `tz` from the chat timezone and rejects execution of calendar/
  time plans without a chat timezone. Event author supports roster refs via
  `trigger.author`/`trigger.author_ref`; numeric ids must be verified against
  the roster when provided. Bot-authored updates are ignored by the
  self-trigger path (`is_bot`/`from_bot`/`author_is_bot`/`sender_is_bot`,
  optional `bot_user_id`).
- **Planner media validation (`services/shop_task_plan.py`).** Media
  references are public-only and validated against `<MediaReferences>`;
  invented asset ids are repairable plan errors; missing/ambiguous media
  produces `needs` with `parameter="media"` (registered in
  `CLARIFICATION_PARAMETERS`).
- **Chat and task entry points (`services/direct_chat_service.py`,
  `services/direct_l1.py`, `handlers/direct_chat.py`,
  `handlers/shop_panel.py`, `services/shop_panel.py`,
  `services/shop_panel_store.py`, `services/shop_service.py`,
  `handlers/shop.py`).** Direct chat collects current/reply/saved/DB media
  candidates after restart, registers message media in the existing
  `mca_media_assets` registry, and injects a public `<MediaReferences>` data
  block into L1/Writer/adaptive context only when media exists. Task checkout
  captures media refs across initial request and clarifications and persists
  them in the existing panel draft `reply_target_json` reserved key
  `_media_refs` (no DDL change), passing them to the planner/session target.
- **Public README.** Updated the existing capabilities bullet to mention
  durable media references and event/conditional tasks; no changelog or
  technical evidence copied into the narrative.
- **Prompt audit bookkeeping.** New `services/media_references.py` has no
  prompt constants; updated `tests/test_evol018_prompt_audit.py` file-count
  pin and `docs/prompt-versioning-contract.md` (396 files / 95 candidates /
  93 closed / 2 allowlist / 0 outside). No factory prompt bytes changed.

## Reviewer follow-up fixes

### B1 — media clarification answered by a photo
Files: `handlers/shop_panel.py`, `services/shop_panel.py`, `handlers/shop.py`.
- Formal planner clarification (`kind=clarification`, `parameter=media`) is
  persisted for both the panel prompt path and legacy `open_task_clarification`
  (`services.shop_panel.clarification_parameter` reads the formal error state).
- A current or replied photo/image-document from the same owner/chat/topic
  continues the same draft via the existing pre-L1/L1 route even with no
  caption; caption is optional and merged only when present. Media is captured
  once into durable refs before one planner recompile and one preview (no
  duplicate effect for the same update).
- Non-media clarifications still require text; foreign user/chat/topic,
  non-media drafts and unrelated photos are not consumed. Existing avatar
  `awaiting_image`, numeric-target, panel lifecycle and Writer separation stay
  intact.
- Clarification card and callback hints truthfully allow a photo attachment
  (or a text explanation of which media) for media clarifications; other
  clarifications keep ordinary-message wording.

### B2 — explicit media mapping aliases
Files: `services/managed_directives.py`, `services/media_references.py`.
- `asset_id`, `media`, `ref_id`, `ref` and `token` are validated/interpreted
  identically by one shared explicit-reference boundary. Unsupported or
  conflicting forms are rejected at validation; execution never falls through
  to auto-selection when an explicit reference is present.
- Tokens are decoded with chat-scope/expiry/revision validation; explicit
  asset ids are chat-scoped and resolve the exact stored artifact (or fail
  honestly). Tests cover single/multiple candidates plus wrong-chat, expired,
  forged and cross-chat negatives.

### B3 — kind-first media delivery routing
Files: `services/media_send.py`, `tests/support/virtual_telegram_sim.py`.
- Explicit `kind` now wins over MIME for photo/document/animation/sticker/
  voice/video_note/audio/video: document images, GIF animations, sticker WebP
  and audio/video documents keep their declared delivery method. MIME is used
  only when kind is absent (GIF -> animation, image -> photo, audio/ogg ->
  voice, other audio -> audio, video -> video, otherwise document fallback).
- Unknown explicit kinds raise an honest `unsupported media kind` error instead
  of substituting another method. Bytes and reply/caption are preserved on
  methods Telegram supports captions on; Telegram's `sendSticker` and
  `sendVideoNote` APIs have no caption field, so those platform methods keep
  bytes/reply without a caption (existing platform contract).
- Virtual Telegram simulator now models `SendSticker` and `SendVideoNote`
  (and normalizes `videonote` -> `video_note`), so strict tests exercise actual
  delivery methods.

### B4 — active panel draft media retention
File: `services/media_artifacts.py`.
- Active durable `shop_panel_drafts` rows (`superseded=0`, stage nonterminal and
  `expires_at > now`) are scanned read-only for media refs/`ar1:` tokens with
  row/chat scope, protecting bytes across `keep=0`, default-keep sweeps and
  restarts.
- Terminal (`done`/`cancelled`), expired and superseded drafts release their
  refs; other-chat rows cannot protect a different chat's artifact; existing
  directive/order/event protections stay unchanged.
- Retention default `_DEFAULT_KEEP=500` / `MEDIA_ARTIFACT_KEEP` is the existing
  operational media-store retention guard, not a user action/task limit.

### Nonblocking fixes
- `services/shop_catalog.py`: `normalize_product_payload` preserves sanitized
  public `media_refs` (drops raw file ids, rejects malformed refs) through
  quote/target normalization for free/direct/admin paths.
- `services/managed_directives.py`: captionless media semantic event
  conditions now delegate to the real model with structured media facts
  (`has_media`, kind/MIME/durable asset facts and optional caption) instead of
  returning false before the model call. Explicit contract: this background
  semantic check is text/structured-data only and does not embed raw pixels;
  visual-detail criteria depend on caption/available facts.
- `services/universal_capabilities.py`: `fetch_media` falls back from
  current/reply/native sources to durable saved/context refs resolved by
  `resolve_tool_media_path` (unique exact candidate or honest ambiguity error).
- Real-model runner `scripts/run_universal_media_events_semantic.py` carries a
  `required_later_acceptance` checklist for `SHOP-UNIVERSAL-ACCEPT-01`
  (natural media task + bare photo/photo-reply clarification, explicit ref
  forms/negatives, event/conditional timing/dedupe, kind-first send, panel
  retention, captionless semantic media, `fetch_media` saved context). No
  model output was fabricated.

## Deterministic verification

- New review-fix suite `tests/test_shop_media_events_review_fixes.py`:
  **25 passed** (B1 photo/clearance/copy, B2 aliases/negatives, B3 routing
  matrix/fallback/unsupported, B4 retention/restart/terminal cleanup,
  payload `media_refs`, captionless semantic model call, `fetch_media`
  saved context).
- Original focused suite `tests/test_shop_universal_media_events_01.py`:
  **23 passed**.
- Targeted affected product suites (29 files, includes both focused suites,
  original event/directive, direct chat, panel, native media, universal
  agency, schema/task contract, prompt audit, calendar): **1086 passed, 0
  failed** (`results/pytest-targeted.log`).
- Broad affected product suites (all `tests/test_shop*.py` plus media/direct/
  action-runtime suites): **2685 passed, 0 failed**
  (`results/pytest-broad.log`; only warnings, no candidate-only failures).
- Baseline-identical failure:
  `tests/test_expression_isolation_followup.py::test_fingerprint_constant_matches_recomputed_registry`
  still fails on base identically (`487057e586e7` vs stale `cc3004e9b28f`
  constant; `FACTORY_SET_SHA256_12`/`factory_set_fingerprint()` unchanged);
  logged in `results/base-identical-expression-isolation.log`.
- One earlier targeted attempt (while other evidence/test workloads shared the
  environment) failed the timing-sensitive `TestChatLock.test_lock_wait_timeout_sends_busy_phrase`
  (0 busy replies in the fixed 0.2 s sleep). The failed output is preserved in
  `results/pytest-targeted-load-contention-failure.log`; a clean rerun on the
  same candidate passed all 1086 tests (`results/pytest-targeted.log`).

### RED / GREEN evidence

- `results/red-base-pytest.log` and
  `results/red-base-review-fixes-pytest.log`: copying the original and
  review-fix test modules onto a clean base snapshot fails collection
  (`services.media_references` missing).
- `results/red-base-probe.json` vs `results/green-probe.json`: behavioral
  probe on base snapshot vs candidate. On base: event time grammar
  (`weekdays`), deliver media step grammar, durable media module, persisted
  event media reference and planner event-time/timezone output fail/absent.
  On candidate: all five pass.
- `results/pytest-targeted.log` / `results/pytest-broad.log`: candidate-bound
  runs on product commit `a0bf9813`.

## Real-model semantic check — platform gap, not product failure

`scripts/run_universal_media_events_semantic.py` is a runnable isolated
populated-virtual-Telegram scenario: natural Russian owner request with a
persisted photo reference -> real product planner with configured product
model -> durable directive -> participant message through real Direct
Chat/`notify_event` -> product restart and duplicate event replay dedupe ->
real `DirectiveRunner` sends the actual photo bytes in reply -> foreign
participant does not trigger. Only the external Telegram transport is
simulated; product planner/store/runner/media/authorization are real.

In this container no product model configuration is available (PostgreSQL DSN
empty / no `base_url`/`api_key`/model; `has_product_llm()` false), so the run
exits 2 with `status: "UNVERIFIED_PLATFORM_GAP"` in
`results/real-model-gap.json`, bound to product commit `a0bf9813`/tree
`654e62d0` and carrying the `required_later_acceptance` checklist for
`SHOP-UNIVERSAL-ACCEPT-01`. No model output was fabricated. Run on the
authorized environment with `--env-file <product env>` and candidate binding
args; work root is auto-cleaned on exit.

## Visual / UI evidence

See `VISUAL.md`. Local Chromium reconstruction at 360 and 1024 widths for:
media clarification card (`media-clarification-{360,1024}.png`), confirmation
card after bare-photo answer (`media-confirmation-{360,1024}.png`), and
event photo result (`telegram-event-media-{360,1024}.png`). All rendered
checks true; clearly labelled non-official Telegram and deterministic (not
real model). No new static UI chrome or visual copy regressions found under
`unslop-ui`/`visual-quality`.

## Cross-boundary merge notes (SCOPE-owned files untouched)

Minimal calls were added in files shared with other lanes:
`services/universal_capabilities.py` (media resolver/tool adapter and
`fetch_media` context), `services/direct_execution.py` (event payload media/
media context), `services/shop_service.py`, `services/shop_panel.py`,
`services/shop_panel_store.py`, `services/shop_catalog.py` (payload media_refs),
`handlers/shop_panel.py`, `handlers/shop.py` (clarification parameter). No
edits to capability registry, parameter catalog, scope admin UI/API,
`action_policy` or `tool_router` scope hooks. When integrating other lanes,
preserve both the new `media_refs` plumbing and existing scope/capability
changes in these files.

## Retained evidence and gaps

- Retained: `evidence/shop-universal-media-events-01/` (scripts, `results/`
  JSON/logs/PNG/HTML, `README.md`, `IDENTITY.md`, `VISUAL.md`, `commands.txt`,
  `SHA256SUMS`). Temporary fixture/runner directories and `/tmp` scratch files
  were removed.
- Real configured-product-model semantic run not executed here (no model
  config); script/checklist ready for the authorized environment
  (`SHOP-UNIVERSAL-ACCEPT-01`).
- Official Telegram client rendering not available; visual evidence is a
  clearly labelled local reconstruction.
- No production deployment, version bump, workflow status update, or
  independent review in this Builder handoff.
