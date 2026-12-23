# Audit R06 closure · 2026-12-23

Branch: `feature/audit-r06-closure-2026-12-23` (worktree `AUDIT-R06-CLOSURE-2026-12-23`).
Base production HEAD: `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`
(2.58.381, deployed `f04fb2cd`). Candidate code/tests/evidence commit:
`eb4a587ef` (plus this docs checkpoint). No deploy, version bump or
production write is performed by this candidate.

Owner specification copied into this branch:
`plans/owner_inputs/2026-12-23-addressee-unmute-shop-r06-full.md`
(§7, §8 E1–E3, §9 implemented here; §2–§6 belong to the parallel P0 work).

## Fixes

- **§7.1 short/mixed authorial speech contract.**
  `services/prompt_composer.py` now treats the source metadata as the
  contract: `ProtectedText(..., authorial=True)` declares free authorial
  text outside protected spans (or the whole text), while a plain string or
  a non-authorial `ProtectedText` is a deterministic status/UI record and is
  returned exactly **before any model call**. Formal facts (URLs, commands,
  numbers/units, dates, quotes) remain protected structurally. Invalid/bad
  output or model failure falls back to the exact truthful template.
  - `handlers/summary.py`: `_safe_send` no longer recognizes the ack pool by
    text membership; the caller marks the ack phrase `authorial=True` and
    `_UX_NOT_READY` as a protected status. `handlers/summary_generator.py`
    and `services/summary_throttling.py` use the same explicit contract
    (`_UX_BUSY` and the throttling phrase are authorial; other summary UX
    statuses are exact protected records).
  - Short status/error routes in `handlers/youtube.py`,
    `handlers/voice_transcription.py`, `handlers/video_download.py`,
    `handlers/search.py`, `handlers/web.py`, `handlers/checkup.py`,
    `handlers/factcheck.py`, `services/factcheck_orchestrator.py` and
    `services/direct_chat_service.py` explicitly declare protected status
    templates and perform no wasted generation. Direct clarification
    questions are authorial; service/admin refusals, disallowed actions and
    capability status remain exact truthful records.
  - Mixed speech is separated at the producer: numeric/time facts in
    summary throttling and reminder commentary stay exact tokens while the
    authorial part is voiced; moderation/shop/free-task results,
    negations and support commands stay exact protected records. This
    prevents a role from claiming an unmute/action that did not happen.
  - No second stylization of already generated summaries/replies; only short
    authorial templates pass through the authorial path.
- **§7.1 `services/free_tasks.py`.** Removed the `startswith("Готово:
  настройка «")` / regex service-status recognition. `_cancel_done_text`
  already returns `ProtectedText(..., protected=(whole,))`; the sender
  consumes that metadata, and old plain strings without metadata are
  returned exactly as deterministic statuses (safe legacy handling).
  `handlers/shop_service_cancel.py` no longer matches `/paysupport` text;
  producer metadata is authoritative there too.
- **§7.1 short speech task routing.**
  `authorial_template`/`authorial_short_reply` accept `task_id` and forward
  it through `persona_short_reply` to the existing model-slot registry
  (`summary.l2`, `direct.writer`, `youtube.summary`, `web.summary`,
  `search.digest`, `checkup.research`, `factcheck.verbalize`; factcheck
  keeps its existing `factcheck.verbalize` route/facts/evidence). A single
  effective run/generation id pins the role snapshot for the short reply;
  the provider request carries the actual `task_id` (`RecordingLLM` kwargs
  and the provider-call trace entry), with no new admin toggle and no
  secret values in identity/trace data.
- **§7.2 behavioral evaluation judge independence.**
  `evidence/r06-personality-all-replies/scripts/behavioral_eval.py` now
  compares the actual generator and judge model identities, including the
  primary + fallback routes and known provider-prefix/date/latest aliases.
  Different keys or client objects alone never prove independence; same or
  unknown identity is diagnostic only. Existing threshold, pairs, missing,
  repeats, first-sentence-omitted and long-answer checks are preserved;
  no secrets are logged; an unavailable judge cannot fake PASS and
  `blocked_no_product_llm` remains honest when no product model exists.

## Acceptance E1–E3 (real simulator/handlers/routes)

Tests added in `tests/test_audit_r06_closure_2026_12_23.py`:

- **E1** active role purchased through the real shop, summary requested by a
  different (non-buyer) participant: first free ack is voiced in the role
  with the real text (not `{{F1}}`), full L2 send carries the same single
  role; missing-generator protected status is exact with zero short-reply
  generation; role cancel/repeat returns to ordinary exact ack and no active
  role.
- **E2** selected real routes through `RealR06World` with A/B variants:
  P03 neighbor group isolation + D03/D10 long Direct, I02/I03 initiative
  (recipient/reason), N01 nostalgia, F01/F06 factcheck quote, K01 checkup
  own style; 18/18 scenario runs pass. Delivered long authorial text is
  checked at start/middle/end with the behavioral extractor.
- **E3** judge identity controls: same model with different client/settings
  => diagnostic; provider alias (`openai/gpt-4o` vs dated `gpt-4o`) =>
  diagnostic; matching fallback => diagnostic; unknown model => diagnostic;
  distinct known pair => independent; non-independent scoring remains
  diagnostic only.

## Checks run

- `pytest -q tests/test_r06_personality_all_replies.py tests/test_audit_r06_closure_2026_12_23.py tests/test_summary_handlers.py tests/test_summary_throttling.py tests/test_summary_concurrency.py tests/test_voice_transcription.py tests/test_checkup_handlers.py tests/test_web_handlers.py tests/test_smartsearch_handlers.py tests/test_youtube_handlers.py tests/test_video_download.py tests/test_free_task_execution.py tests/test_shop_cancel_intent.py tests/test_llm_client.py tests/test_mod_acl_ux_01_s4_172_egress.py --disable-warnings`
  => **613 passed** (`pytest-focused.log`). Re-run including the new
  provider-trace contract check: new test file passes 4/4.
- `evidence/r06-personality-all-replies/scripts/run_r06_sim.py --out-dir .../evidence/r06-scenarios`
  => **73 IDs / 231 variant runs, 231 passed, 0 failed**
  (`r06-scenarios/scenario-results.{json,md}`).
- `evidence/r06-personality-all-replies/scripts/baseline_compare.py`
  => **7/7 baseline probes fixed, 0 candidate failures** (`before-after.*`).
- `evidence/r06-personality-all-replies/scripts/collect_invariance.py`
  => prompt constant changes `{}`; owner speech/style/genre/factory prompt
  edits **0**; initiative decision files unchanged. Note: against the old
  08a base, `services/prompt_registry.py` has a delivered pre-existing file
  hash difference (no prompt constants changed), and `handle_initiative`
  shows the previously delivered R06 style-plumbing lines; this task does
  not change either (relative to `ef156bd5` no prompt/initiative file is
  modified). Outputs copied to `prompt-initiative-invariance.*`.
- `evidence/r06-personality-all-replies/scripts/behavioral_eval.py --out-dir .../evidence/behavioral-eval`
  => honest **`blocked_no_product_llm`** (no configured product LLM in this
  container; no fake PASS).
- `python -m py_compile` on all modified Python files + `git diff --check`
  => OK. No JS/UI files changed; no UI test required.

## Remaining uncertainty / residuals

- No real product LLM, paid API call, real Telegram or production write was
  executed here. E3 model-identity controls are deterministic unit controls;
  real independent-model behavioural PASS remains blocked until a separate
  real judge/model pair is configured and run.
- Unrelated baseline-environment failures observed and reproduced on the
  untouched base archive (not caused by this diff): BOM read failure in
  `test_model_routing_registry_coverage.py` (`services/image_stars_credits.py`
  starts with U+FEFF), stale ASAPP factcheck verbalizer fixtures in
  `test_asap_fc_voice01_verbalizer.py` / `test_factcheck_role_routing.py`,
  and two time/window-sensitive `test_summary_generator.py` running-summary
  tests.
- Deterministic short status routes now intentionally skip the model call
  (protected exact records); this changes old R06 tests that previously
  asserted a useless role call while rejecting its output (V06/F04/video
  status assertions updated accordingly). Mixed/authorial short paths remain
  role-voiced with protected facts.
