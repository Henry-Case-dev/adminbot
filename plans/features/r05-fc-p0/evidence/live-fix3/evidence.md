# P0-FC-LIVE-FIX3 — live run2 failure diagnosis and fixes

- Branch: `feature/p0-fc-live-fix3`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX3-afd27da928bc-47f5ff2f`
- Base: `f0c4563918a4f2c3b39685a754e7211251660edb`
- Code candidate: `9e6d98b406a2b3df035547b622b4d5a4f6e6d9ef`
- Scope: only this worktree/branch; no deploy/finish, no production/Telegram/
  gateway mutation, no user/personality/Style/settings prompt changes, no
  fitted scenario entities/hidden dates in product/tests.

## Safe diagnostics capture and real structured-output diagnosis

Added evidence-only wrapper `run_p0_factcheck_live_diag.py` around the
unchanged hardened runner. It captures sanitized input blocks and structured
JSON/text outputs of `semantic_assess_evidence`, `temporal_verdict`,
`temporal_validator`, `temporal_verbalize(_repair)` and
`semantic_verify_writer` for synthetic public runner scenarios; reasoning tags
are stripped, reasoning-like keys dropped, long fields bounded and secret-like
patterns redacted. No credentials/private data captured.

Diagnostic smoke (max 4 cases, base `f0c456391`, isolated VPS temp
SQLite/virtual Telegram, real provider fallback active; primary nano-gpt
returned HTTP 402 and configured fallback served calls) ran A1,A5,A8,A14:
`diag-smoke/` preserves all reports and per-case diagnostics; runner command
ended at operational timeout 2400s (exit 124) after A1/A5/A8 completed and A14
only completed assessment (no report; recorded honestly).
Outcomes summary in `diag-smoke/diag_smoke_summary.json`:

- **A1:** mechanics completed; Writer `ok=true`, `defects=[]`, all segments
  semantically valid; rejected because parser reported `segments_mismatch`
  after both attempts (**boundary spaces/newlines omitted by the model's
  segment split**), plus numeric false rejections (`9:07` time components,
  historical years bound as `period` present in cited evidence support,
  source-number metadata).
- **A5:** mechanics completed; Writer accepted on repair; delivered `mixed`,
  c1 refuted / c2 supported. First attempt failed same whitespace and numeric
  binding-edge issues; second passed.
- **A8:** mechanics completed; Writer `ok=true`, `defects=[]`; rejected because
  segment boundaries omitted whitespace and numeric parser/attestation edges
  (`16, 2022` parsed as one `16.2022` number; time `1:47`; date components;
  evidence-support dates/years) failed validation.
- **A14:** assessment structured output captured (opinion/forecast roles and
  context relations); run hit operational timeout before Writer report.

## Root-cause fixes

1. **Writer verification false rejections (systemic 16/17 class).**
   - `services/factcheck_semantics.py` `parse_verification_payload`: segment
     reconstruction now compares non-whitespace content (`re.sub(r"\s+","",…)`)
     so model segment boundaries omitting spaces/newlines pass while any
     changed/reordered/omitted character still fails with `segments_mismatch`.
     Scalar/aliased `claim_ids`/`evidence_ids`, string bools and dict-shaped
     `numeric_bindings` are normalized without weakening foreign-ID/URL checks.
   - Numeric attestation/mentions: number token comma must be followed by a
     digit (fixes English date `"Nov. 16, 2022"` splitting `16` and `2022`);
     `HH:MM` time components match hour/minute bindings; date assertion
     bindings accept matching day/month/year components; `kind=period` verifies
     year/date/number values in cited evidence support as well as claim/evidence
     period fields; descriptive non-canonical units on unitless mentions and
     contextual unit aliases are accepted structurally; `source_number` accepts
     one of object/metric metadata while still requiring linked claim/evidence,
     source presence and non-conflicting assertion tuple; foreign/unlinked or
     invented numbers remain rejected.
   - Verifier payload includes `linked_evidence_ids` per verified claim (from
     `claim_evidence_map`); service passes `segments`/linked evidence map into
     attestation; repair loop preserves existing strict semantic/URL/negation/
     invention checks and never publishes invalid IDs/URLs.
   - `services/factcheck_renderer.py`: citations deduplicated by evidence ID/URL
     per part and in binding cite formatting (no repeated URLs/role spam);
     fallback keeps only server-verified content with clear limitation.
   - `services/factcheck_service.py`: fallback trace reason for Writer
     rejection is `writer_verification_rejected` (not misleading
     `temporal_fallback_mode`; temporal fallback retains its existing reason).
   - Context evidence (`background_only`) is now allowed as linked contextual
     evidence for verified Writer blocks (`claim_ev_map`/renderer allowlist)
     while still excluded from proof citations/fallback bound citations, so
     A7/A10/A14 can attach relevant context links without treating context as
     proof or dumping sources.

2. **Assessment/verdict false conclusions and missing distinctions.**
   - Technical service prompts (not user/personality/Style/settings prompts):
     * `SCOPE_ANALYSIS_SYSTEM`: no meta/task recap claims or duplicate
       request_claims; preserve party/prosecution/publication attribution; split
       logical/causal inference claims; official-source query uses known
       official `site:<domain>` without inventing domains.
     * `PASSAGE_ASSESSMENT_SYSTEM`: attribution vs established fact; logical/
       causal inference not confirmed by premises alone; relative/date mismatch
       vs source event date is refute; opinion/forecast handled as context, not
       factual taste/future verification; classification/status vs physical
       membership already strengthened.
     * `TEMPORAL_ANALYST_SYSTEM` / `TEMPORAL_VALIDATOR_SYSTEM`: internal
       consistency (a summary noting inaccuracy/contradiction cannot leave the
       matching part `supported`); party-version/quote vs established fact;
       opinion/forecast not confirmed/refuted as fact; inference_gap for logical
       breaks; misleading_reuse/relative date does not confirm the current date;
       validator checks these per part.
     * `WRITER_VERIFY_SYSTEM`: explicit use of each claim's
       `linked_evidence_ids`.
   - `services/factcheck_service.py` `merge_claim_coverage`: a model-positive
     `supported` part cannot override refuting/conflicting server coverage when
     external evidence exists; same guard prevents basis-marked model
     `supported`/`mixed` top from overwriting contrary server coverage, while
     preserving existing analytical basis behavior where no contrary coverage
     exists (contradictions/open uncertainty stay visible).
   - Prompt registry labels/seals updated only for changed technical service
     prompts `temporal.analyst` (`...-p0-live-fix3`, `46dabfbfaa50`) and
     `temporal.validator` (`...-p0-live-fix3`, `518956ab14f7`); factory pin
     recomputed `f2fcbcef6056`; `seal_integrity()=={}`.

3. **Search/open/coverage/delivery.**
   - `services/factcheck_planner.py`: generic unavailable/challenge/empty-page
     guard (`_looks_like_unusable_page`) marks short JS/browser-check/403/404/
     robot/error placeholders as unopened extract failures instead of opened
     evidence (no domain/claim hardcoding).
   - Context linking/dedup/fallback/links as above; official-source queries via
     generic model instruction; no context dumps; A11 table values remain
     verifiable through source-number attestation (decimal comma/currency path).
   - A11 Vision provider HTTP 503 remains external blocker; no fake OCR/PASS.

## Deterministic verification (code candidate `9e6d98b4`)

- `pytest_affected.txt`: **1320 passed, 7 skipped** over 59 affected
  factcheck/fc/temporal/search/acceptance/W17/prompt modules (excluding
  `*live_fix*` test modules by filename filter; pre-existing opt-in skips only).
- `pytest_focused.txt`: **123 passed** (`test_p0_fc_live_fix.py` 25,
  `test_p0_fc_live_fix3.py` 11, round4 59, prompt-pin/expression/W17 28).
- Diagnostic replay of captured real structured outputs through fixed code:
  A1 both attempts now parse+attest clean; A5 both attempts clean; A8 repair
  attempt clean (A8 first attempt was produced against pre-comma-fix
  number_mentions IDs; new parser/units covered by synthetic tests).
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt unchanged.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity {}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; service prompt seals match.
- `scenario_protected_audit.txt`: protected paths
  (`config/settings.py`, `services/factcheck_prompts.py`, `prompts/`,
  `AGENTS.md`) empty diff vs base; hidden/P0 scenario terms NONE in changed
  product/tests.
- `prompt_diff.patch`: exact diff of changed technical service prompts/registry
  (no user/personality/Style/settings prompt changes).
- Full-range `git diff --check` recorded after evidence commit in
  `diff_check.txt`.

## Residual / blockers

- No post-fix paid live smoke was run (diagnostic budget used up to 4 cases on
  the diagnostic run; A14 only partial due operational timeout). Fixed
  candidate is covered by deterministic/replay tests; full 17-case live matrix
  remains for independent Reviewer/next round.
- A11 image-content Vision remains NOT_VERIFIED (external provider HTTP 503);
  text/caption path improvements not claimed as image verification.
- A5/A8/A3/A12/H1 etc model-based factual distinctions still depend on real
  model/source behavior; strengthened contracts + merge guards reduce false
  confirmation but real live re-run is still required for acceptance.
- Prior external provider primary 402 continues to use configured fallback
  routing; no secrets/private data in evidence; no deploy/finish.
