# SHOP-UNIVERSAL-MEDIA-EVENTS-01 — durable multimodal media references and event/conditional tasks

## Scope and what changed

Implemented the durable media/event contract on top of the integrated 2.58.350
base:

- **Durable media references (`services/media_references.py` + extended
  `services/media_artifacts.py`).** Attachments from Telegram messages,
  replies, saved artifacts, task checkout and event payloads register as
  durable assets (`med_<sha256>`) with stored bytes and/or persisted Telegram
  `file_id` metadata. Opening an asset succeeds after restart; bytes are
  hydrated through the existing streaming `media_download` API. Public
  descriptors/prompt blocks expose `asset_id`, kind, mime, filename, source,
  message id and stored flag, never raw Telegram `file_id`. Pruning preserves
  pending `action_directive_events` references and durable metadata; ambiguous
  or unavailable references fail honestly, never picking a random asset.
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
  `services/shop_panel_store.py`, `services/shop_service.py`).** Direct chat
  collects current/reply/saved/DB media candidates after restart, registers
  message media in the existing `mca_media_assets` registry, and injects a
  public `<MediaReferences>` data block into L1/Writer/adaptive context only
  when media exists. Task checkout captures media refs across initial request
  and clarifications and persists them in the existing panel draft
  `reply_target_json` reserved key `_media_refs` (no DDL change), passing
  them to the planner/session target.
- **Tool-side media resolution (`services/native_media.py`,
  `services/media_send.py`, `services/universal_capabilities.py`).**
  `resolve_message_media` supports photo/animation/sticker in addition to the
  existing strict reply-video path; send routing handles video_note/audio/
  sticker better. Universal media tools resolve explicit/auto media refs with
  honest `ambiguous_media_reference` failures (no random substitution).
  Cross-boundary changes in `services/universal_capabilities.py` are minimal
  resolver/adapter calls (owned catalog files untouched).
- **Public README.** Updated the existing capabilities bullet to mention
  durable media references and event/conditional tasks; no changelog or
  technical evidence copied into the narrative.
- **Prompt audit bookkeeping.** New `services/media_references.py` has no
  prompt constants; updated `tests/test_evol018_prompt_audit.py` file-count
  pin and `docs/prompt-versioning-contract.md` (396 files / 95 candidates /
  93 closed / 2 allowlist / 0 outside). No factory prompt bytes changed.

## Deterministic verification

New focused suite `tests/test_shop_universal_media_events_01.py`: **23
passed**. It covers durable asset ids/byte persistence and reload, file_id
hydrate/store path, meta-only pruning protection of pending events, event
media descriptor persistence/projection/prompt non-leakage, deliver media
execution and honest unavailable failure, tool/loop `$ref` steps, event time
conditions and timezone requirement, duplicate event concurrency/dedupe,
self-trigger suppression, planner media validation/clarification, roster
event-author validation, panel media capture/persistence roundtrip and
session target, direct chat context recovery, and `$ref` event media.

Targeted affected product suites (28 files, including original event/directive,
direct chat, panel, native media, universal agency, schema/task contract,
prompt audit and calendar suites): **1061 passed, 0 failed**
(`results/pytest-targeted.log`, run on the final product tree before the
evidence/script-only edits). Existing moderation/task/personality/event
contracts were not weakened; the one changed exact assertion in
`tests/test_shop_task_event_context_01.py` now asserts the strengthened
persisted media reference (`asset_id`, `file_id`, kind) instead of the old
content-only shape, while the no-media marker test keeps expecting no media
descriptor.

### RED / GREEN evidence

- `results/red-base-pytest.log`: copying the new test module onto a clean
  `git archive` base snapshot fails collection because the new durable media
  module does not exist (`ImportError: services.media_references`).
- `results/red-base-probe.json` vs `results/green-probe.json`: small behavioral
  probe on base snapshot vs candidate. On base: event time grammar
  (`weekdays`), deliver media step grammar, durable media module, persisted
  event media reference and planner event-time/timezone output all fail/absent.
  On candidate: all five pass. (Base probe is run against the base snapshot
  extracted by `git archive 41ba8bf...`, not the working tree.)
- `results/base-identical-expression-isolation.log`: pre-existing failure
  `tests/test_expression_isolation_followup.py::test_fingerprint_constant_matches_recomputed_registry`
  is identical on base (`487057e586e7` vs stale `cc3004e9b28f` constant);
  `FACTORY_SET_SHA256_12` and `factory_set_fingerprint()` are unchanged by
  this candidate.

## Real-model semantic check — platform gap, not product failure

`scripts/run_universal_media_events_semantic.py` is a runnable isolated
populated-virtual-Telegram scenario: natural Russian owner request with a
persisted photo reference -> real product task planner with configured
product model -> durable directive -> participant message through real
Direct Chat/`notify_event` -> product restart and duplicate event replay
dedupe -> real `DirectiveRunner` sends the actual photo bytes in reply ->
foreign participant does not trigger. Only the external Telegram transport
is simulated; product planner/store/runner/media/authorization are real.

In this container no product model configuration is available (PostgreSQL DSN
empty / no `base_url`/`api_key`/model; `has_product_llm()` false), so the run
exits 2 with `status: "UNVERIFIED_PLATFORM_GAP"` in
`results/real-model-gap.json`. No model output was fabricated. Run on the
authorized environment with `--env-file <product env>` (and optional
`--commit/--base-commit/--tree` binding); work root is auto-cleaned on exit.

## Visual / UI evidence

See `VISUAL.md`. Local Chromium reconstruction at 360 and 1024 widths;
`results/rendered-checks.json` all checks true. It is explicitly labelled
non-official Telegram and deterministic (not real model). No visual copy
regressions or new static UI chrome found under `unslop-ui`/`visual-quality`.

## Cross-boundary merge notes (SCOPE-owned files untouched)

Minimal calls were added in files shared with other lanes:
`services/universal_capabilities.py` (media resolver and tool adapter
`media_refs`), `services/direct_execution.py` (event payload media/media
context), `services/shop_service.py`, `services/shop_panel.py`,
`services/shop_panel_store.py`, `handlers/shop_panel.py` (task media
capture/persistence/planner passing). No edits to capability registry, parameter
catalog, scope admin UI/API, `action_policy` or `tool_router` scope hooks.
When integrating other lanes, preserve both the new `media_refs` plumbing and
the existing scope/capability changes in these files.

## Known gaps

- Real configured-product-model semantic run not executed here (no model
  config); script ready for the authorized environment.
- Official Telegram client rendering not available; visual evidence is a
  clearly labelled local reconstruction.
- No production deployment, version bump, workflow status update, or
  independent review in this Builder handoff.
