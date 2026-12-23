# Audit R06 closure · 2026-12-23

Branch: `feature/audit-r06-closure-2026-12-23` (worktree `AUDIT-R06-CLOSURE-2026-12-23`).
Base production HEAD: `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`
(2.58.381, deployed `f04fb2cd`). Candidate code/tests/evidence commits:
`eb4a587ef`, round-1 independent-review corrective `97a325c63`,
round-2 B3 catalog corrective `a492b1720`, and round-3 exact-prefix
corrective `ae192a8ec` (plus this docs checkpoint). No deploy, version bump
or production write is performed by this candidate.

## Round-1 independent review corrective (2026-12-23)

Independent review `/workspace/adminbot/evidence/review-source-inputs-audit-2026-12-23/r06/round1/REVIEW.md`
reported three blockers; all fixed at the owning mechanisms:

- **B1 explicit source contract.** `authorial_template` now returns the exact
  base with **zero model calls** for any plain string or non-authorial
  `ProtectedText` (including partial `protected` spans). Authorial generation
  is unlocked only by explicit source metadata (`ProtectedText(authorial=True)`
  or `freeform=True`). Legacy mixed tests were migrated to explicit
  `authorial=True`; non-authorial partial statuses are exact. Independent
  probe `independent_probe.txt` → `protected_partial_non_authorial`:
  `calls=0`, exact original, no contradiction.
- **B2 dates/separators and status/negation seal.**
  - Structural lexical spans now include ISO/slash/dotted **dates**, optional
    attached date-time, standalone **times**, and **grouped amounts**
    (`1 500`, NBSP/narrow-space) as single exact tokens with separators;
    `_fact_signature` uses the same patterns and longest-span selection, so
    invented/changed/spaced/reordered dates are rejected.
  - Explicit protected **prose** spans (status/negation/action records) in a
    partial mixed template are sealed: exact template is returned with no
    model call / no free commentary. The Direct degraded-request clarification
    now keeps the whole exact status template; the generic probe
    `mixed_contradictory_action_claim` returns the exact unchanged template,
    `accepted=false`, zero `размутил` claim. Valid mixed authorial commentary
    around formal lexical facts (dates/times/amounts/commands/quotes/URLs)
    remains accepted and preserves every fact.
- **B3 judge independence.** `behavioral_eval.py` recognizes only a known
  public model-family catalog and known provider prefixes/date/latest aliases.
  Unknown model names, unknown provider-prefixed aliases (`customproxy/gpt-4o`)
  and unknown fallback routes normalize to unknown identity → diagnostic only,
  never `independent=True`. Same-model, matching fallback (known or unknown),
  and recognized alias overlap remain non-independent; only verified distinct
  known model pairs are independent. Pairs/missing/repeat/long-answer checks,
  no-secret output and honest `blocked_no_product_llm` are preserved.

### Round-1 re-verification

- Independent raw probes copied under `evidence/independent-probes/`:
  - `independent_probe.txt`: B1 exact/no calls; mixed facts dates preserved;
    contradiction exact/no calls; E3 unknown names/custom provider false
    diagnostic, known distinct pair independent.
  - `independent_probe_date_handlers.txt`: date `2026-12-23` and grouped
    `1 500` exact fallback; all handler status routes exact with 0 calls.
  - `independent_e1e2.txt`: clean E1/E2 real-route probe still PASS (non-buyer
    summary, protected status 0 calls, cancel/repeat, long Direct, neighbour
    isolation, checkup role once).
- New regression test
  `test_audit_r06_review_round1_b1_b2_source_dates_and_status_seal` covers
  B1/B2 including spaced/reordered/changed dates, changed time hour, grouped
  amount split, contradictory unmute prepend, valid mixed authorial speech;
  E3 test covers arbitrary unknown names, custom provider prefix, unknown
  fallback, matching fallback and known distinct pair.
- Focused affected suite: **614 passed** (`pytest-focused.txt`).
- Full R06 simulator matrix: **73 IDs / 231 runs, 231 passed, 0 failed**
  (`r06-scenarios/`).
- Baseline probes: **7/7 fixed, 0 candidate failures** (`before-after.*`).
- Invariance: prompt constants `{}` unchanged, owner speech/style/genre edits
  **0**; note unchanged pre-existing old-08a `prompt_registry.py` file hash
  difference and pre-existing R06 style-plumbing lines in `handle_initiative`
  (not modified by this corrective; relative production base `ef156bd5` no
  prompt/initiative file is changed). Outputs in
  `prompt-initiative-invariance.*`.
- Behavioral evaluator run: honest `blocked_no_product_llm`
  (`behavioral-eval/`); no fake independent pass.
- `py_compile` modified files and `git diff --check`: OK; no JS/UI changes.

Residual remains: no real product LLM / independent judge / paid API / real
Telegram / production write was executed; real behavioural PASS still requires
a configured independent known model pair. B1–B3 are verified by deterministic
real-route probes/tests and honest blocked harness.

## Round-2 targeted recheck corrective (B3 residual)

Round-2 review `/workspace/adminbot/evidence/review-source-inputs-audit-2026-12-23/r06/round2/REVIEW.md`
verified B1/B2 PASS and found only B3 catalog false negatives for real known
model families/providers. B3 is fixed generally without test-example fitting
(owner addendum `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` read and respected:
no new scope/R06 fitting, universality/no-fit preserved):

- `behavioral_eval.py` now normalizes dots/underscores/hyphens as equivalent
  separators **before** family matching, strips known provider/org prefixes
  (including `meta-llama/`, `google/`, `anthropic/`, `amazon/`, etc.) and
  matches a general known-family catalogue with separator/version-aware
  suffixes: `llama-3.1-70b-instruct`/`meta-llama/...`, `qwen-max`,
  `qwen2.5-72b`, `qwq-32b`, `amazon.nova-pro-v1`/`amazon/nova-pro`, plus
  existing GPT/Claude/Gemini/DeepSeek/Mistral/Command/Grok/Nova/O-series and
  other real public families. Unknown/future names and unrecognized/custom
  provider prefixes still normalize to empty / diagnostic only.
- Same known model with provider prefix stays matching; matching fallback
  stays matching; unknown primary/fallback stays `unknown_model_identity`;
  verified distinct known model pairs (including Llama/Qwen/QwQ/Nova) are
  independent. Pairs/missing/repeat/long-answer checks, no secrets and
  `blocked_no_product_llm` remain unchanged.

### Round-2 re-verification

- `evidence/independent-probes/catalog_probe_r2.txt`: all reported real
  families normalize non-empty; `gpt-4o` vs `meta-llama/llama-3.1-70b-instruct`,
  `amazon.nova-pro-v1`, `qwen-max`, and Llama vs Claude => `independent=true`.
- `evidence/independent-probes/independent_probe_r2.txt`: B1/B2 contract and
  handler probes still PASS; E3 unknown/custom/unknown-fallback diagnostic,
  known aliases/fallback/same matching false, distinct known families true;
  `canonical` includes recognized Llama/Qwen/QwQ/Nova forms.
- `evidence/independent-probes/round1_probe_date_rerun.txt` and
  `round1_probe_e1e2_rerun.txt`: B1/B2 and E1/E2 real-route probes still PASS.
- New E3 regression assertions cover real notation beyond examples: org-prefix
  Llama, versatile Llama, Qwen max/plus/2.5, QwQ-32b, Amazon Nova dotted/
  provider-slashed forms, o-series, matching provider aliases, unknown names/
  custom proxy/future model/unknown fallback; distinct known pairs including
  Llama/Qwen/QwQ/Nova are independent.
- Focused affected suite: **614 passed** (`pytest-focused.txt`).
- Full R06 simulator matrix: **73 IDs / 231 runs, 231 passed, 0 failed**.
- Baseline compare: **7/7 fixed, 0 candidate failures**; invariance unchanged
  (0 prompt constants/owner edits; only pre-existing old-08a file hash and
  pre-existing R06 style-plumbing lines noted as before).
- Behavioral evaluator: honest `blocked_no_product_llm` (`behavioral-eval/`).
- `py_compile` modified files + `git diff --check`: OK; no JS/UI changes.

Residual: real product LLM / independent judge / real Telegram / production
write not executed; final real behavioural PASS remains blocked on a
configured independent known model pair. No deploy/finish performed.

## Round-3 targeted recheck corrective (exact provider prefix)

Round-3 review `/workspace/adminbot/evidence/review-source-inputs-audit-2026-12-23/r06/round3/REVIEW.md`
verified B1/B2 and broad known-family normalization, and reported only the
remaining `prefix.startswith("vertex")` shortcut. Fixed at the owning
normalizer:

- Removed broad `startswith("vertex")` provider-prefix acceptance. Only exact
  recognized provider/org aliases from `_KNOWN_PROVIDER_PREFIXES` (including
  exact `vertex`, `vertex-ai`, `vertex_ai`) are stripped; arbitrary prefixes
  such as `vertexevil`, `vertex-malicious`, `vertex_proxy`, `vertex2`,
  `myvertex`, `vertex-ai-custom` and all custom/unknown prefixes return
  unknown identity → diagnostic only.
- Exact Vertex aliases still match their same model (`matching`), matching/
  unknown fallback behavior and distinct known pairs are unchanged.
- New E3 assertions cover exact Vertex aliases plus arbitrary vertex/custom
  prefix variants and distinct/same regression pairs; no test-fitting or new
  scope opened (owner addendum respected; B1/B2/prompts/PERMsoc/settings
  untouched).

### Round-3 re-verification

- `evidence/independent-probes/independent_probe_r3.txt`: all broad known
  families still pass (`known_failures: {}`); `vertexevil/*`,
  `vertex-malicious/*`, customproxy etc normalize `""`; independence matrix
  unknown-prefix entries are `unknown_model_identity` false; exact Vertex
  aliases matching; distinct known pairs independent; `no_secret_identity:
  true`.
- `evidence/independent-probes/independent_probe_r2.txt` re-run: B1/B2
  contract and handler probes still PASS; E3 known/unknown/fallback behavior
  preserved.
- Focused affected suite: **614 passed** (`pytest-focused.txt`).
- Full R06 simulator matrix: **73 IDs / 231 runs, 231 passed, 0 failed**.
- Baseline compare: **7/7 fixed, 0 candidate failures**.
- Behavioral evaluator: honest `blocked_no_product_llm` (`behavioral-eval/`).
- `py_compile` modified files + `git diff --check`: OK; no JS/UI changes.

Residual remains: real product LLM / independent judge / real Telegram /
production write not executed; final behavioural PASS awaits a configured
independent known model pair. No deploy/finish performed.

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
  => **613 passed** (`pytest-focused.txt`). Re-run including the new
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
