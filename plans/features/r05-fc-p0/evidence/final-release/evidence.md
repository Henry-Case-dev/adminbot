# P0-FACTCHECK-RELEASE — final mechanism fix, context check, targeted verification

- Branch: `feature/p0-factcheck-release`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FACTCHECK-RELEASE-8a71d5fbaeb6-e25dcd02`
- Base: `40c462bab0e4989e4dfb1824bde1ec899540e042` (release 2.58.375 + live-fix11)
- Code candidate: `f484925fd18d79b68115255b67a922a6eb829dbf`
- Scope: owner decision `plans/ADMINBOT-P0-FACTCHECK-RELEASE-AND-AGENT-CONTEXT.md`
  (§2–§4 engineering part); only this worktree/branch; no deploy, version
  bump, production/Telegram/gateway mutation, queue finish, or user/personality/
  Style/owner-settings prompt changes; no full 17-case matrix; no new test
  platform.

## 1. Mechanism fixes (§3)

### 3.1 Source availability
- Removed `safe_fetch.looks_like_unusable_page`, its regex dictionaries
  (`_PAGE_UNAVAILABLE_RE`, `_HTTP_ERROR_SHELL_RE`, `_GENERIC_ERROR_SHELL_RE`,
  `_SHELL_LINE_RE`) and duplicate short/word/no-dot rejection.
- `web_content_extractor` accepts any non-empty extracted text as a document;
  empty extraction/errors still fall back through trafilatura → Tavily → Exa,
  and HTTP >=400 remains a level error. `_MIN_CONTENT_CHARS` is informational
  metadata only (`short_content`), not a rejection/fallback decision.
- `factcheck_planner.fetch_primary_evidence` keeps HTTP-status, transport,
  SSRF/permission and format checks; non-empty extracted text (including short
  announcements and articles discussing an HTTP error) reaches semantic
  assessment. Real HTTP 403/404/5xx never opens and never goes to cloud
  extraction. Empty extraction uses the existing cloud alternative.
- `parse_assessment_payload` requires both a substantive rationale and a
  verbatim quote for concrete support/refute/partial conclusions on opened
  documents; snippet-only remains context; provenance/ID/URL/version checks
  retained.
- General SafeFetcher audit: `source_reader`, `universal_capabilities` and
  `image_generation` already checked HTTP status; added status guards in
  `temporal_factcheck.enrich_evidence_dates` and `mca_vision.fetch_external_image`
  so an error response cannot become a date/image source. Details in
  `safe_fetch_audit.txt`.

### 3.2 Single consistent verdict
- `merge_claim_coverage` no longer uses `uncertainty.summary`, `counterpoint`,
  `inference_gap`, part `note` or free-text caveats to decide a verdict.
  Resolution is per claim ID from structural coverage + relevant evidence +
  per-ID validator correction; cautious model conclusions are not
  auto-upgraded; confirmed coverage is not replaced by refutation because a
  field is filled (unresolved confirmation/refutation conflict limits the
  claim to `insufficient_evidence`); global notes do not affect other claims.
- Formal `basis*` marker requires a non-empty value with alphanumeric content
  (presence of an empty/dash placeholder no longer changes status). Formal
  basis behavior remains for legitimate analytical/calculation conclusions.
- `factcheck_renderer._content` no longer re-aggregates semantic verdicts;
  HTML/plain use the single accepted verdict, while link/quote/markup checks
  remain. Writer generation/verification failure still yields deterministic
  verified-only fallback, never raw draft.

### 3.3 Values and units
- Removed all `Decimal("0.0001")` tolerances from `factcheck_semantics`
  (validation, unit conversion, assertion/binding comparison, calculation
  binding).
- Exact equality in compatible units with sign/metric/period/base checks;
  percent `%` and percentage point `pp` remain distinct; known conversions
  (`1 km == 1000 m`) and `0.00001 kg != 0.00010 kg` are exact.
- Server recomputes operations from operands. Rounding is accepted only when
  an explicit precision/step rule is supplied (`precision`/`decimal_places` or
  `rounding`/`round_to`/`rounded_to`/`rounding_step` with optional mode);
  unknown precision fails comparison instead of widening tolerance.

### 3.4 Any language
- Removed alphabet-based `non_factual`/punctuation auto-classification from
  `parse_verification_payload` and the service verification loop.
- Model owns segment role; server enforces ID/link/quote/segment coverage and
  rejects conflicting `non_factual` with IDs, evidence or quotes. Pure
  whitespace/punctuation separators (Unicode category) are formatting;
  unknown-script text without a model role is not auto-excused. Irony/voice in
  any language remains possible via model `non_factual=true` with no extra
  facts/evidence.

### 3.5 Dates and source independence
- Removed mass date-token URL rewriting (`_URL_DATE_TOKEN_RE`,
  `_date_variant_url`, `_expand_date_variant_candidates`,
  `_official_hosts_for_plan`, `run_semantic_retrieval` expansion call).
  Discovered links are opened as-is; date/period comes from the opened
  material; generated addresses no longer serve as proof.
- Independence uses model-declared origin groups only; different URLs or
  missing origin markup do not establish confirmed independence. Group credit
  is accounted separately inside each claim loop (no cross-claim
  `first_by_chain` stealing). Independence count threshold is removed when the
  model does not state a concrete number; technical `SCOPE_ANALYSIS_SYSTEM`
  schema/rule now says null rather than 2.

## 2. AGENTS permanent rules (§2)

Updated existing locations only (no new law/section/gate/queue):
- **Law 02:** Orchestrator assignment/return/resume carries goal, original
  conditions/latest decisions, observable result, preserved scope, authority
  and source link, checks participant source availability; local remark
  follows goal; compact keeps meaning/limits and drops attempt history;
  consolidation of defects with input/first wrong decision/consequence/general
  property; Builder traces input→decision→consumer and tests invariance vs
  required change; Reviewer derives expected behavior from decision, changes
  substantive condition/formatting, chooses own example, no golden phrase;
  handover restores goal/amendment/SHA/tested/remainder/next action without
  full rerun.
- **Enforcement:** Builder/Reviewer/Orchestrator bullets aligned to the above.
- **§1:** assignment/resume/defect-return/source-availability/handover rules
  added to source/continuity section.
- **§5:** Reviewer expected-behavior/general-property/own-example rule added
  to acceptance section.
- No global harness/other project edits; no new mandatory report gate.

## 3. Context transmission check

Details and evidence in `context_transmission_check.md`. Honest finding on
recent return `P0-FC-LIVE-FIX11`: the original goal spec existed in the child
worktree (`plans/ADMINBOT-P0-R05-FC-ROOT-CAUSE.md`, sha1 `31294ae6...`), but
the stored task `source_note` was only the local two-gap/examples list
(505/Service Unavailable + bound cautious merge), with no user goal or
observable result; the independent validation file confirmed the review was
framed by those exact examples and accepted the over-broad shell guard. Both
transmission loss and example-focused review occurred; source availability
was not the defect. Child-session transcript is not stored and was not
reconstructed. Fix: permanent AGENTS rules above, owner spec committed in this
branch, and this handoff carries the goal/observable result for review.

## 4. Targeted verification (§4)

- `pytest_targeted.txt`: **481 passed, 7 skipped** (focused set: new
  `tests/test_p0_fc_release_contract.py` + prior P0 regression/contract,
  factcheck service/merge/verifier/renderer, safe-fetch, extractor, vision and
  temporal suites; 7 pre-existing opt-in skips).
- `pytest_factcheck_related.txt`: **1250 passed, 9 skipped** (all
  `*factcheck*`, `test_fc_*`, `test_p0_fc*`, `test_r05_fc*`,
  `test_rlr_factcheck*` and `factcheck_acceptance` modules; 9 pre-existing
  skips).
- New contract tests cover: short announcement with/without period; article
  about 404 vs real 403 vs empty stub; identical structure with blank/dash
  note, reordered parts and global note isolation; evidence fact reversal;
  renderer single verdict/HTML-plain parity; 0.00001 vs 0.00010 kg and grams,
  equal conversion, justified/unknown-precision rounding, % vs pp; Russian and
  Georgian identical binding requirements, unknown script, conflict
  `non_factual`, pure separator; two period boundaries in URL preserved and
  opened-material date; two reprints shared-origin one chain per claim,
  reordered claims, missing-origin non-independence, no imposed count;
  mixed publication full orchestrator path (search → open → assessment →
  Writer → link → delivery), Writer rejection raw-draft block, and provider
  unavailable boundary refusal.
- `compileall.txt`: `python -m compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; fingerprint
  `f2fcbcef6056` == `FACTORY_SET_SHA256_12`.
- `prompt_diff_check.txt`: protected settings/personality/Style/prompt files
  unchanged; only technical `SCOPE_ANALYSIS_SYSTEM` schema/rule lines in
  `factcheck_semantics.py` adjusted (independence number not invented); no
  registered prompt seal/fingerprint change.
- `scenario_audit.txt`: added-line hidden/run4 scenario term scan 0 hits;
  protected path diff 0.
- `diff_check.txt`: code/tests `git diff --check` exit 0.

## 5. Residual / external limits

- No live paid/provider calls or deploy were performed in this Builder task.
  Full 17-case live §5 matrix remains not run by this task per owner decision;
  external LLM provider balance/quota and Vision 503 residuals recorded in
  prior evidence remain open as separate live items.
- New user-path test uses controlled external boundaries (search/fetch/LLM/
  Telegram) while planner/service/merge/verifier/renderer/delivery are real;
  provider refusal is replayed at its boundary.
- No version bump, merge, deploy, or queue finish; Orchestrator/Reviewer own
  independent review and release.
