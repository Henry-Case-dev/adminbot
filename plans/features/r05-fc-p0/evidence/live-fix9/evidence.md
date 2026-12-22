# P0-FC-LIVE-FIX9 — independent run4 product findings closure

- Branch: `feature/p0-fc-live-fix9`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX9-c3435ed4b6ff-f3e98149`
- Base: `3485270092b94ae7bd9acde07428072638632e8a`
- Code candidate: `fbc07eff8375fd9a2d61de49562f180ba872b89c`
- Scope: only this worktree/branch; no live paid calls, no deploy/finish,
  no production/Telegram/gateway mutation, no prompt/personality/Style/
  settings changes, no fitted scenario entities/domains/dates.

## Product defects fixed (root cause)

1. **A1 — HTTP 403 / challenge / empty shells opened as evidence + residual bullet**
   - `SafeFetcher.fetch_text` now returns `SafeFetchText` (str subclass) carrying
     `status_code` and `final_url`; existing callers/equality semantics remain.
   - `fetch_primary_evidence` rejects HTTP status >= 400 with `failure_code`
     `http_<status>` / `http_status` metadata and never promotes the body to
     opened evidence or a primary citation. Cloud extraction is skipped for
     HTTP errors (as for policy blocks).
   - Shared formal page-availability guard `safe_fetch.looks_like_unusable_page`
     (empty, HTTP error shells e.g. `403 Forbidden nginx`, browser/JS challenge,
     page-not-found/redirect/login-shell placeholders) is used by planner
     primary opening and cloud/document extraction (`web_content_extractor`).
     It classifies page availability only, not subject meaning.
   - Renderer suppresses a residual `no_relevant_sources` bullet only for
     request-attribution claims (`provenance source=user_request`) when verified
     Writer blocks already exist; substantive uncovered parts remain disclosed.
   - Deterministic replay on run4 opened rows: A1 11/18 rejected (all 10
     `403 Forbidden nginx` + `Document`), A2_recheck 10/21, A3 3/21
     (SberID redirect / page-not-found shells), A12 6/12, H1_reverse 1/15
     (`run4_replay_probe.txt`).
2. **A5 — caveated wording escalated to `Подтверждается`**
   - `merge_claim_coverage` preserves the model's cautious/contrary part verdict
     (refuted/mixed/insufficient) when the model supplied an uncertainty caveat
     or bound evidence inputs and coverage would escalate it to a definite
     conclusion; preserved explanation is carried into `gap_note`.
   - Runtime basis conclusions with contrary server coverage keep existing
     authority (regression preserved).
3. **A7 / A13 — verdict/uncertainty and top/parts contradictions**
   - A positive validator part correction now requires an already-positive
     coverage outcome and a bound evidence link; a positive part without bound
     evidence becomes honest `insufficient_evidence`.
   - `validator_corrected_top` may lower/agree, but cannot publish a top
     stronger than merged parts. Renderer egress applies the same consistency
     guard for `supported`/`refuted` headlines; valid `mixed` partial headlines
     remain `Подтверждается частично`.
4. **A7 / A11 — missed exact-date official primary tables**
   - Generic formal-date URL variant expansion: model-provided official hosts
     (`site:` queries / `ScopeQuery.official_domain`) plus formal dates present
     in checked material/request produce target-date replacements of discovered
     URL date tokens, preserving the date format and trying the variant directly
     after the source URL. No hardcoded domains, paths, words, or claim values.
   - Deterministic replay: adjacent-date run4 templates produce the exact
     `01.01.2024` (A7) and `18.12.2026` (A11) candidate URLs
     (`run4_replay_probe.txt`); synthetic end-to-end planner test opens the
     exact-date table and uses its grounded values.
5. **A11 — media/text grounding and OCR caveat**
   - Unverified-media parts keep their exact missing-OCR caveat once, do not
     fabricate confirmation, and remain `данных недостаточно`; text-path values
     come only from opened evidence (tested).
6. **A13 — false independence confirmation**
   - Reprint-chain caveat preserving insufficient part verdict plus the
     no-bound-evidence positive-part guard prevents the fourth unsupported
     “three independent confirmations” bullet; top cannot remain `supported`.
7. **General residual/fallback consistency**
   - Covered request meta residual suppressed; genuine uncovered factual parts
     still rendered with gap. Partial mixed headline and existing validator
     downgrade contracts preserved.

## Regression tests

- Added `tests/test_p0_fc_live_fix9.py` (14 tests): HTTP 403 status/failure
  metadata + cloud skip; challenge/empty shell rejection; cloud provider retry
  after shell; caveated refuted/mixed/insufficient parts not escalated; official
  date-variant synthetic planner opening; unverified media grounded text +
  exact OCR caveat; media caption insufficient path; validator positive
  part/top clamp; reprint-chain independence caveat; request-meta residual skip
  and substantive-part disclosure.
- Synthetic neutral entities/dates/values only.

## Verification on code candidate `fbc07eff8`

- `pytest_focused.txt`: **280 passed** over focused regression/contract files
  (`test_p0_fc_live_fix9`, `live_fix4`, `live_fix7`, `factcheck_p0_fc`,
  `fc_trust_verdict/render/target`, `web_content_extractor`, `soul13_ssrf_guard_order`,
  `mca02_safe_fetch_round1027`).
- `pytest_affected.txt`: **1616 passed, 7 skipped** over 73 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17/SSRF modules (7 pre-existing
  opt-in skips).
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; reviewed prompt revisions
  unchanged.
- `prompt_diff_check.txt`: **0** prompt-file changes vs base; three prompt
  constants hashes unchanged.
- `scenario_audit.txt`: added-line hidden/run4 scenario term scan **0 hits**;
  protected prompt files diff **0**.
- `run4_replay_probe.txt`: deterministic replay counts and date-variant
  templates (read-only run4 evidence, no live calls).
- `diff_check.txt`: code/tests diff-check exit 0; full-range check updated after
  evidence commit.

## External / residual (unchanged, not product fixes)

- Run4 external provider failures remain external: primary `nano-gpt.com`
  HTTP 402 insufficient_balance, fallback `apinet.cloud` timeouts/quota; A11
  Vision `openrouter.ai` model probe HTTP 503 (image content NOT_VERIFIED).
- Full 17-case live acceptance was not run (no live paid calls authorized here);
  candidate requires independent Reviewer/live acceptance with working provider
  and Vision availability.
- No deploy, merge, workflow finish, or production/Telegram/gateway mutation.
