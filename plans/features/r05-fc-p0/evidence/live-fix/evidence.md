# P0-FC-LIVE-FIX — P0 §5 live acceptance fixes

- Branch: `feature/p0-fc-live-fix`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX-266a01a9cd52-df9340f7`
- Base: `33a27b8d6b703823ad7210b8b349a99cca3daad3`
- Candidate: `a56e741347f32f06df6b918241ea2faca2995a26` on this branch (no deploy/finish).
- Commits: `0591eedcc`, `1d980f2d3`, `8ebabaddd`, `551deb5a9`, `f063665bd`, `b31f2d5f9`, `a56e74134`.
- Scope: work only in this worktree/branch; no production/Telegram/gateway
  changes; no personality/Style/user prompt changes.

## Root-cause fixes

1. **Numeric integrity false rejections (B1/B2 class).**
   - `services/factcheck_semantics.py`: kind-aware numeric contract
     (`year|date|quantity|count|rate|change|calculation`). Year/date assertions
     need only value/date; missing optional object/metric/unit/sign/base no
     longer invalidates them. Quantitative assertions keep strict
     value/unit/sign/object/metric/period checks; calculations still require
     operands/operation and server recomputation. Bare legacy 4-digit year or
     formal date shapes are recognized without lexical guessing.
   - `numeric_claim_problem` no longer requires an echoed assessment
     `numeric_contract` for year/date or for source-verified quantities;
     quantitative support/partial still must match the specific source number,
     wrong/changed numbers are rejected, refute may cite a conflicting number.
     Partial multi-assertion claims may match any assertion; support requires
     all. Natural-language dates without formal numeric tokens are left to the
     semantic relation; formal conflicting date tokens still fail.
   - `validate_writer_numeric_attestation`: temporal/date mentions and numbers
     already present in verified claim/evidence sources are verified formally
     without model-echoed bindings; computed assertions still require explicit
     binding so operands/operation are rechecked; invented/altered numbers fail.
     Writer binding comparison is kind-aware.
   - `services/factcheck_semantics.py` scope/assessment/writer-verifier technical
     prompts now specify the `kind` schema and kind-required fields, strict
     subject/unit/sign/period/operand rules, and no fitted entities.

2. **Validator reconciliation / internal note leakage.**
   - `services/temporal_factcheck.py`: `_reconcile_validator_parts` no longer
     rewrites all parts to `insufficient_evidence` or injects the internal
     “validator не подтвердил…” note. Validator may return explicit
     `corrected_parts` (applied only per part ID, preserving text/evidence) and
     a corrected top (`validator_corrected_top` survives coverage merge without
     erasing per-part conclusions). `apply_validator` keeps old contracts.
   - Planner gap notes are human phrases (`конкретное число/сумма не
     подтверждены`, `источники расходятся`, `источники не подтверждают этот
     пункт`, human semantic failure) and never include `numeric_integrity:`,
     `semantic_assessment_failed:`, validator notes or raw model rationale/
     truncation. Renderer fallback notice no longer mentions “Writer”/internal
     verification; `partial_inventory_lines`/`_part_bindings` avoid truncation,
     gluing and duplicate claim lines.

3. **Writer semantic verification / fallback.**
   - Strict JSON semantic stages (scope/assessment/analyst/validator/writer
     verification) no longer run through the tool-loop; only scope analysis
     keeps the active tool-route capability (`_semantic_llm(allow_tools=True)`).
     Data-only stages use plain `generate`, avoiding tool calls/mutated JSON and
     stray external context.
   - `services/system2_handoff.py`: tolerant JSON decoding accepts raw control
     chars/newlines (strict fallback); `services/factcheck_semantics.py`
     `_call_json` retries once on malformed JSON with a technical correction
     turn and never leaks raw responses in `SemanticError`.
   - `services/factcheck_semantics.py`/`services/factcheck_service.py`:
     punctuation-only verifier segments are treated as non-factual; foreign/
     schema/numeric defects trigger the existing repair turn instead of an
     immediate blind rejection; foreign IDs/URLs still cannot be published.
     `ClaimPart` fallback claims now expose `claim_id` to writer verification.
   - `services/factcheck_service.py`: verification rejection notice is
     user-clear (“Часть ответа не прошла проверку по источникам…”); fallback
     preserves verified parts/attribution/links and no raw draft.
   - Verifier payload includes material/publication/independence/origin-chain
     metadata; source links no longer dump all retrieved documents when no
     claim/evidence link exists (envelope route strict egress).

4. **Factual/attribution/date/provenance grounding + search/open contracts.**
   - Service prompts updated (no user/personality/Style prompts):
     * `SCOPE_ANALYSIS_SYSTEM`: task/meta instructions (`проверь`, `посчитай`,
       `докажи`, `фактчек`…) are not claims; request claims not duplicated;
       explicit requested material part is the subject and other fragments are
       exclusions; relative dates bind to material/message date, not historical
       source/event; preserve negation/modality/author and classification vs
       physical membership; add official/primary-source queries for official
       events/status/documents.
     * `FACTCHECK_SUBJECT_SYSTEM_PROMPT`: action/meta/calculation requests are
       not subject/request_part; do not append instructions or duplicate
       material into `request_part`; linked repost subject remains its factual
       assertion.
     * `PASSAGE_ASSESSMENT_SYSTEM`: year/date/place match with contradicted
       actor/event is `refute`, not partial; `partial` only for substantive
       confirmed + independently unconfirmed part; classification/status change
       is not confirmation of physical exclusion/membership; distinguish
       speaker/attribution/negation/modality; evaluate repost/caption date vs
       source/event date; document `origin_chain`/`reprint_of_doc_id` and chat
       context scope; quantitative numeric_contract fields per kind; optional
       for year/date.
     * `TEMPORAL_ANALYST_SYSTEM` / `TEMPORAL_VALIDATOR_SYSTEM`: per-part
       verdicts and `corrected_parts`, chat/context/date/repost/provenance
       rules, no whole-claim demotion, no internal notes.
   - `services/factcheck_planner.py`: `origin_chain` and
     `reprint_of_doc_id` union chain grouping; `support+partial` no longer
     reported as conflict; `ClaimEvidence` carries `origin_chain`;
     evidence delivery passes material/publication/independence/origin fields to
     analyst/Writer/verifier; fetched documents set `opened` provenance even
     when assessment fails.
   - `services/factcheck_service.py`: `merge_claim_coverage` preserves explicit
     analytical `basis*` part conclusions even with server coverage (so
     year/actor correction and provenance conclusions are not overwritten by
     partial coverage); validator per-part/top overrides preserved.
   - Chat context is passed to scope/assessment/analyst/validator;
     `analyze_scope` drops a verbatim duplicate request to avoid fake
     request-claims.
   - `services/factcheck_orchestrator.py` / `services/factcheck_planner.py`
     context plumbing (`context=feed`) and public-link egress fixes.

5. **Prompt diff documentation.**
   Technical service prompt changes are in
   `services/factcheck_semantics.py`, `services/temporal_factcheck.py`,
   `services/factcheck_orchestrator.py` and their registered labels/seals in
   `services/prompt_registry.py` (`factcheck.subject`,
   `temporal.analyst`, `temporal.validator`; factory set pin recomputed
   2902440d653b). `services/factcheck_prompts.py`, `config/settings.py`,
   `prompts/` and `AGENTS.md` are unchanged.

## Deterministic verification

- `pytest_affected_final.txt`: stored affected run over its collected
  factcheck/fc/temporal/search/acceptance/W17/prompt-core set (excluding live):
  **1315 passed, 7 skipped** (only pre-existing opt-in live/process skips).
  Independent reviewer's 56-file suite (without prompt-pin modules tested
  separately) recorded **1313 passed, 7 skipped**; both runs are green, the
  counts differ because file sets differ. Prompt-pin modules separately: **13
  passed** with W17 **15 passed** (28 combined). The follow-up live-fix2
  verification uses a 59-file set and records **1320 passed, 7 skipped** in
  `../live-fix2/evidence.md`.
- `tests/test_p0_fc_live_fix.py`: **19 passed** at this candidate (numeric
  kind/source checks, temporal attestation, validator part preservation, JSON
  newline/tolerance/retry, provenance chains, opened provenance, human gaps,
  renderer dedupe/no truncation, support+partial aggregation, basis
  preservation, verifier repair). Follow-up review fixes and tests are in
  `../live-fix2/evidence.md`.
- `tests/test_evol_w17_small_canon_reqs.py`: **15 passed**; prompt seals and
  factory set pin consistent (`seal_integrity()=={}`).
- `compileall -q -f services tests`: exit 0 (`compileall.txt`).
- Product paths `git diff --check 33a27b8d..HEAD -- services tests`: exit 0.
  Full-range diff-check additionally found trailing whitespace in this
  evidence log `pytest_voice01_baseline.txt`; stripped in the live-fix2
  follow-up branch, and exact full-range checks are recorded in
  `../live-fix2/`. Changed product/test file list is in `diff_check_full.txt`;
  protected paths unchanged per `prompts_settings_unchanged.txt` (0 matches).
- `test_asap_fc_voice01_verbalizer.py`: **6 failed, 34 passed** —
  pre-existing baseline debt unchanged (same 6); no new failure.

## Targeted VPS live smoke (real product path, isolated virtual chat)

Runner:
`evidence/p0-live-preparation/run_p0_factcheck_live.py` + full scenario
`evidence/p0-live-acceptance/scenarios_p0_full.json`; real LLM/search via
`.env`; no production writes/Telegram; outputs preserved under
`smoke-out/`, `smoke2-out/`, `smoke3-out/` and summarized in
`smoke_outcomes.json`.

- **Smoke 1 (6 cases A1,A2,A5,A8,A13,A14, commit `8ebabaddd…`):** all 6
  mechanics `completed/PASS`. Findings:
  * A2 top verdict improved to `refuted`, but part was still `insufficient`
    (later fixed by basis-part preservation + assessment prompt);
  * A1/A8/A13 support+qualifies sources were rendered as partial/conflict
    (later fixed aggregation + prompt);
  * A13 summary identified one CBR origin chain; A5 still confirmed false
    “excluded from Solar System” phrasing at that point (prompt strengthened
    later);
  * A8 still treated caption “сегодня” as 2022 source date (prompt date/repost
    rules strengthened later);
  * A14 semantic assessment did not complete and A13 Writer call hit provider
    **HTTP 402 Insufficient USD balance**; A14 fallback stayed user-safe (no
    internal code, human limitation, opened provenance recorded) but factual
    assessment not established.
- **Smoke 2 (A2 only, commit `f063665…`, after aggregation/basis/repair
  changes):** A2 mechanics `completed/PASS`, top and part `refuted` correctly
  (no partial confirmation of false Gagarin-on-Moon); Writer verification
  still rejected after the repair turn (all 9 LLM calls returned ok, no 402
  in this run); fallback retained the refuted verdict but did not include the
  Apollo/Armstrong explanation from Writer.
- **Smoke 3 (A2,A5,A8 attempted, commit `b31f2d5…` with additional writer
  numeric/repair prompt changes):** external provider returned **HTTP 402
  Insufficient USD balance** in A2 repair, A5 semantic assessment/writer
  verification and A8 run; A2/A5 reports completed with fallback/technical
  gaps; A8 produced no report before timeout (600 s operational guard); no
  outcomes hidden.

## Residual / blockers

- **External blocker:** nano-gpt account balance exhausted (HTTP 402
  `insufficient_balance`, available 0.04–0.05 USD vs required ~0.10; held
  ~1.5–1.9 USD) in smoke 1 (A13/A14) and smoke 3 (A2/A5); further paid live
  calls stopped. The latest code changes (writer number source-verification,
  computed-number binding check, verifier repair, prompt clarifications,
  aggregation) are covered by deterministic tests but were **not** re-run
  live after the final commit.
- P0 §5 full 17-case acceptance not run; A1–A14/H1/H1_reverse not all
  re-validated. A2 live still shows Writer verification rejection/fallback
  without detailed Armstrong explanation; A5/A8/A13/A14 latest live outcomes
  remain unconfirmed due HTTP 402.
- A11 image-content verification remains NOT_VERIFIED (configured Vision
  provider `openrouter.ai`/`nvidia/nemotron-3.5-super-vl:free` returned 503 in
  prior run); text/caption path only, not claimed as OCR verified.
- No production deploy, Telegram delivery, gateway mutation, prompts/
  personality/Style/settings changes, or workflow finish.
