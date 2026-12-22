# R06 rev2 · unified temporary personality across all visible replies

Base deployed release SHA: `08a7af46d6b45f15c4cd11cda49784a2917b62df`
(2.58.377). Candidate: branch `feature/r06-personality-all-replies`, commit
`13d7cf60f` (pre-evidence README update; evidence files included).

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
  231 deterministic mechanism runs, all 231 PASS (external model boundary and
  storage/clock simulated; real product resolvers/composer/style/authorial/
  summary L2/checkup/factcheck code executed).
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
  blinded 72-sample harness (12 control IDs x 3 x A/B), ready/runnable.  In
  this container product LLM is not configured: status
  `blocked_no_product_llm`; no semantic PASS is claimed.
- `evidence/r06-personality-all-replies/scripts/` — rerun commands:
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/run_r06_sim.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/baseline_compare.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/collect_invariance.py`
  - `PYTHONPATH=. python evidence/r06-personality-all-replies/scripts/behavioral_eval.py`
  (use the shared venv, e.g. `/scratch/r05-venv312/bin/python`).

## Code changes (routes)

- `services/shop_personality_session.py`: controlled time seam; truthful
  overlay state helper (`active`/`expired`/`cleared`/`disabled`/`invalid`/
  `absent`), half-open `[start, expires_at)` unchanged.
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
- Tests: `tests/test_r06_personality_all_replies.py`,
  `tests/support/r06_personality_sim.py`,
  `tests/support/r06_personality_scenarios.py`; updated two old participant
  scope assertions to rev2 P04 contract in
  `tests/test_lp_personality_override_behavior_01.py` and
  `tests/test_shop_agentic_execution.py`.

## Verification

- `tests/test_r06_personality_all_replies.py`: 6 passed (includes all 231
  matrix runs + real shop purchase/payment/worker/cancel/idempotency test +
  cache timeout degradation + metadata dedup + authorial fallback + template
  parity).
- Focused affected regressions: 265 passed in one run
  (`test_lp_personality_override_behavior_01`, `test_shop_agentic_execution`,
  `test_soul1_w4_authorial_genre`, `test_soul1_core_version_propagation`,
  `test_summary_wave_d_asap4`, `test_summary_l2_review_multi_paragraph`,
  `test_asap44_l2_review_closure`, `test_summary_reviewer_source_asap41`,
  `test_factcheck_orchestrator_cfg06`, `test_factcheck_service`,
  `test_checkup_prompts`, `test_checkup_handlers`, R06 suite); plus 49 passed
  factcheck gate/w7/summary writer-source. `py_compile` all changed modules.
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
  the harness; no wording-fitted PASS was produced.

## Residual / notes

- No TTS output module exists in repository; V03 checks transcript/data
  preservation + Direct role; voice-output route is documented absent in M1.
- Generated images carry no model caption (bytes only); accompanying text is
  Direct Writer prose or structured error data handled by the active role.
- Existing approved fixed phrase pools (`CHAT_ERROR_PHRASES`, etc.) remain
  exact under O/no-model and are not rewritten by postprocessors.
- Prompt/style/genre/author prompts and decision logic remain owner-owned and
  unchanged; no deploy/version bump performed by Builder.
