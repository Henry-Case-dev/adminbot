# P0-FC-LIVE-FIX8 — independent review findings closure

- Branch: `feature/p0-fc-live-fix8`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX8-80920de24021-8703dc81`
- Base: `d0f3fb5e269dd866fc64cce2ed518ed2b3e09ca2`
- Code candidate: `9ad9d724d6c4cd0ffb9051c1f444d2656d1fa8cf`
- Scope: only this worktree/branch; no live paid calls, no deploy/finish, no
  production/Telegram/gateway mutation, no prompt/personality/Style/settings
  changes in live-fix8, no fitted entities/domains/dates.

## Blocking findings resolved

1. **B1 hidden/fitted scenario test data (Law01)**
   - Removed `20 июля 1969` and exact A7 rates/difference
     (`89,6883/83,4458/6,2425` and numeric forms) from
     `tests/test_p0_fc_live_fix7.py`; replaced with neutral synthetic dates and
     values (`2088-03-14`, `2010-06-02`, `120,50/90,25/30,25 руб.`, etc.).
   - Also replaced previously inherited scenario-like test data (`2100/366/2000`
     and `108 минут`) with neutral synthetic values.
   - Honest audit in `scenario_audit.txt`: added-line scan vs base d0f3fb5e2
     0 hits; full-file scan of the previously offending test file 0 hits
     (including forbidden H1 dates/terms, A7 values, A2/A6 values); protected
     paths diff 0.
   - Corrected the inaccurate live-fix7 evidence claims and cleaned trailing
     whitespace in `live-fix7/pytest_voice01_baseline.txt`.
2. **B3 mandatory quote grounding bypass via `non_factual:true`**
   - `parse_verification_payload`: a segment with `claim_ids` and/or
     `evidence_ids` is factual regardless of `non_factual`; `non_factual:true`
     with claim/evidence IDs is rejected, and quotes are mandatory. `non_factual`
     is accepted only for pure voice/punctuation with empty claim/evidence IDs.
   - `FactCheckService`: defense-in-depth rejects `non_factual` with
     claim/evidence IDs, never auto-attaches all allowed evidence to an
     unquoted factual segment, and inherits only evidence IDs explicitly
     quoted verbatim by that segment.
   - Direct and active tests added (non-factual claim rejected with no
     published block/auto-attached citation; pure voice segment still accepted;
     factual quoted segment still accepted).
3. **B2 cloud extraction SSRF/credential policy bypass**
   - Added public `POLICY_BLOCK_CODES` and `validate_cloud_target_url` in
     `web_content_extractor` using existing SafeFetcher normalization +
     literal destination policy (scheme, credentials, loopback/private/
     metadata).
   - `fetch_primary_evidence` never initiates cloud fallback when SafeFetcher
     failed with a policy-block code, and re-validates the URL before any
     extractor construction/call. `extract_cloud` also performs policy
     normalization plus async `aguarded_target` preflight before any provider
     call; rejected destinations never reach Tavily/Exa.
   - Cloud publication dates are preserved: Tavily/Exa extraction forwards
     provider date fields into `ExtractedDocument`, and
     `fetch_primary_evidence` stores parsed cloud `published_at` and
     `published_at_source` in `EvidenceRef`/meta (`provider` or source tag).
   - Tests: planner and direct extractor block localhost/private and
     credentials before cloud; normal public cloud extraction still works and
     preserves publication date metadata; challenge fallback remains working.
4. **B4 contradictory primary-source publication label**
   - `_source_suffix` no longer appends “не прямое доказательство” to official
     `primary` sources with `press_release`/`interpretation`; it keeps the
     accurate form label (`первоисточник (пресс-релиз)`,
     `первоисточник (авторская интерпретация)`), keeps
     `primary+secondary_report -> первоисточник`, and preserves the non-direct
     note for secondary press releases/interpretations. Tests added.
5. **B5 arbitrary hardcoded `max_results=10` cap removed**
   - `SearchAggregator(max_results=None)` by default no longer sends
     `max_results` to Tavily, `numResults` to Exa, or `max_results` to DDGS;
     provider defaults govern per-request volume. An explicit caller value is
     forwarded verbatim; every result returned by the provider is formatted
     with no local slice/truncation. No config/settings changes introduced.
   - New tests prove 15 mocked results are preserved for Tavily, Exa and DDGS
     without a local limit, and provider payloads omit artificial limit fields
     by default.
6. **B6 stale verifier fixture / affected suite failure**
   - Updated `tests/test_evol_fc_evidence_style.py` `StyleLLM` fixture to emit
     exact support quotes and use `linked_evidence_ids` + evidence links;
     `test_sc10_partial_verdict_live_style_within_structure` passes with its
     assertions unchanged.
   - Focused and affected suites are fully green (below).

## Nonblocking fixes

- Same-year wrong-month date components: formal date phrase spans are matched
  to the mention; `07.04.2088` cited vs Writer `7 марта 2088` rejects, exact
  matching formal date still accepts (`probe_recheck.txt`, tests).
- Derived calculation with missing mandatory `claim_id` now rejects.
- Challenge markers narrowed: generic Russian phrases no longer match
  mid-sentence; anchored error/challenge forms remain detected; legitimate
  short content quoting them is preserved; Russian challenge test remains.
- Live-fix7 evidence log trailing whitespace cleaned; full-range diff-check
  now clean from 85d3dc83e; prior evidence claims corrected honestly.

## Verification on code candidate `9ad9d724d`

- `pytest_focused.txt`: **370 passed** over 16 focused modules (live_fix/3/4/5/
  6/7, round4 numeric, semantics, prompts-core, expression isolation, W17
  prompt pins, evol fc evidence style, search aggregator/source dates,
  soul13 ssrf guard order, mca02 safe-fetch).
- `pytest_affected.txt`: **1577 passed, 7 skipped** over 71 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17/SSRF modules. (7 skips
  are pre-existing opt-in skips.)
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — unchanged
  pre-existing baseline debt.
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; registered seals unchanged.
- `prompt_diff_check.txt`: 0 prompt changes vs base d0f3fb5e2 in
  `SCOPE_ANALYSIS_SYSTEM`, `PASSAGE_ASSESSMENT_SYSTEM`,
  `WRITER_VERIFY_SYSTEM`; no prompt changes in live-fix8 at all.
- `probe_recheck.txt`: direct recheck — same-year wrong-month False,
  calculation missing claim_id False, non-factual claim bypass False, primary
  publication labels non-contradictory.
- `scenario_audit.txt`: added-line and full previously-offending-file hidden
  term scans **0 hits**; protected paths diff 0.
- `diff_check.txt`: code/tests diff-check exit 0; full-range check
  `85d3dc83e..HEAD` re-verified exit 0 after evidence commit.

## Out-of-scope baseline observation

- A broad optional glob that accidentally matched
  `tests/test_selfdiag_corrective_research.py` showed 3 pre-existing failures
  (stub `_l1_reply_block` missing `preserve` keyword in untouched
  `DirectChatService`/test path). Neither file is changed vs base; this module
  is outside the focused/affected factcheck/search/SSRF sets above and is not
  claimed fixed.

## Residual

- No live paid calls, deploy, merge, or workflow finish performed; full 17-case
  P0 §5 live matrix remains NOT RUN/pending independent Reviewer live run.
- A11 Vision external HTTP 503 remains NOT_VERIFIED and was not rechecked.
