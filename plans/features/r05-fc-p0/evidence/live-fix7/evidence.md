# P0-FC-LIVE-FIX7 — Writer grounding, primary source discovery, delivery cleanup

- Branch: `feature/p0-fc-live-fix7`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX7-6935f67429d6-1ee1e5a8`
- Base: `85d3dc83ed62600b26d3327ba70687664aba4fc3`
- Code candidate: `e17d36c51893b4b702881dd3e1dcfe3cb168a1e7`
- Scope: this worktree/branch only; no deploy/finish, no production/Telegram/
  gateway mutation, no scenario-specific fitted strings, no paid final-candidate
  live calls. The 4-case diagnostic run used the base candidate only to inspect
  failure causes and was cleaned up on VPS; its raw evidence is in `diag-smoke/`.

## Root causes fixed

1. **Writer numeric/date false rejections**
   - `_is_operand_binding_kind` treated schema-default `operand_index: null`
     on `source_number` bindings as a real operand reference, producing false
     "operand binding missing assertion_id" defects. Now only a real numeric
     operand index selects operand validation; schema-null fields remain
     normal source_number metadata.
   - Formal date components (`day/month/year`) from cited evidence are matched
     to the answer's formal date phrase or claim years (Russian/English month
     dates, dot/ISO dates canonicalized), while unrelated years/quantities still
     reject. `source_number` temporal unit components are accepted for dates.
   - Removed overbroad `source_number` conflict that rejected the same
     value/unit in a different grounded context (e.g. repeated calendar facts
     vs claim assertion); calculation substitution guards remain.
   - Added structured `kind="calculation"` derived arithmetic bindings with
     grounded operands, recomputation, source-support checks, and claim
     calculation-result substitution guard; technical verifier prompt allows
     simple verified arithmetic derivations.
2. **Writer grounding / support integrity**
   - Verification payload requires mandatory verbatim `quotes` per factual
     segment whenever cited evidence exists (`evidence_rows`); each quote must
     be an exact substring of the cited evidence support, and quote evidence
     must be cited/allowed for that segment. Prompt rejects invented entities,
     causal/medical/legal claims, misquoted support and omission of significant
     dates/procedure.
   - Context/background evidence explicitly assessed for a claim is available
     for Writer explanation verification (quote/grounding and numeric support),
     but the existing public renderer policy is preserved: background-only
     evidence never becomes an inline public citation. Assessment prompt now
     distinguishes useful public context (`context`) from truly unrelated docs
     (`no_relation`).
   - Strengthened repair prompt to preserve confirmed explanations,
     calculations, exact dates/stages and source quotes instead of truncating
     to a bare list; verifier prompt explicitly requires segments to copy
     `<answer_text>` verbatim without paraphrase/shortening.
3. **Official/primary source discovery and alternative fetch**
   - `ScopeQuery`/scope parser accept model-owned optional `official_domain`;
     planner appends `site:<domain>` to the official query (validated domain
     shape, no duplicate operator, no hardcoded domains).
   - `PASSAGE_ASSESSMENT_SYSTEM` now defines model-driven `source_kind`
     (`primary|research|reference|secondary|unknown`); opened document meta
     overrides classification by meaning rather than URL/title heuristics.
   - SearchAggregator default result count raised `5 -> 10` for primary/archive
     discovery headroom.
   - `fetch_primary_evidence` falls back to existing cloud extraction
     (Tavily/Exa via `WebContentExtractor.extract_cloud`) only when primary
     SafeFetcher failed or returned challenge/JS block and no test fetch was
     injected; cloud text must pass the same unusable-page filter before it
     becomes opened evidence. Added Russian challenge/403/JS/404/rate-limit
     markers.
4. **Renderer delivery / role labels / media caveat**
   - `_source_suffix` suppresses contradictory `primary + secondary_report`
     "retelling" and attaches publication form notes in parentheses to the
     same source instead of a dangling label.
   - Covered claim parts no longer append duplicate/contradictory residual
     bullets after a verified Writer block; covered media parts emit the
     unverified-media caveat once (deduped against body/verified blocks)
     without duplicating the claim bullet.

## Verification on code candidate `e17d36c...`

- `pytest_focused.txt`: **199 passed** over live_fix/live_fix3/4/5/6/7,
  round4 numeric, semantics, prompts-core, expression isolation, W17
  prompt-pin modules.
- `pytest_affected.txt`: **1406 passed, 7 skipped** over 66 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17 modules (skips are
  pre-existing opt-in skips).
- New `tests/test_p0_fc_live_fix7.py` (18 tests): date components and
  unrelated-date rejection, dot/ISO canonical dates, required/verbatim quotes,
  active quote repair preserving explanation, model `source_kind` primary role,
  renderer role labels/covered residual/media caveat, cloud extraction fallback
  and challenge markers, derived calculation bindings (direct+active),
  schema-null source_number, same-value different-context source_number,
  official_domain query filter/parser, context-evidence explanation
  verification with unchanged non-public background citation policy, and
  service prompt contracts. Existing controlled verifier fixtures were updated
  via shared `tests/support/verifier_fixtures.py` to satisfy the mandatory
  quote contract without weakening assertions.
- `pytest_voice01_baseline.txt`: **6 failed, 34 passed** — same pre-existing
  baseline debt (unchanged from base and live-fix6).
- `compileall.txt`: `compileall -q -f services tests` exit 0 (empty output).
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; registered seals/pins
  unchanged.
- `scenario_audit.txt`: protected paths (`config/settings.py`,
  `services/factcheck_prompts.py`, `prompts/`, `AGENTS.md`) diff 0.
  **Correction (live-fix8):** the original added-line scan missed forbidden
  scenario values (`20 июля 1969`, exact A7 rates/difference) in
  `tests/test_p0_fc_live_fix7.py`; those were removed/replaced with synthetic
  values in live-fix8 and the honest audit is in `live-fix8/scenario_audit.txt`.
- `diff_check.txt`: product/tests `git diff --check` vs base exit 0; the
  original full-range claim was inaccurate because the generated voice01 log
  contained trailing whitespace. That log was cleaned in live-fix8 and the
  full-range check is recorded in `live-fix8/diff_check.txt`.
- `prompt_diff.patch`: only unregistered technical service prompt blocks
  (`SCOPE_ANALYSIS_SYSTEM`, `PASSAGE_ASSESSMENT_SYSTEM`, `WRITER_VERIFY_SYSTEM`)
  changed; no registered/sealed owner prompt changed.

## Base diagnostic (not final acceptance)

`diag-smoke/` preserves the 4-case isolated VPS diagnostic on base
`85d3dc83e` (`A2_recheck`, `A6`, `A7`, `A14`); see
`diag-smoke/diagnostic_summary.md` and `diag-smoke/run_summary.json`. It
confirmed the owning causes (operand-null/date/period numeric rejects, derived
calculation rejection, missing official/archive primary page discovery,
verifier segments paraphrase mismatch) and informed the fixes above. It is not
proof of final-candidate live acceptance. Remote diagnostic temp was removed
and no owned runner processes remain.

## Residual / not claimed

- No full 17-case real-model P0 §5 live matrix was run on the final candidate;
  final live acceptance remains pending independent Reviewer/live run.
- A11 image-content verification remains **NOT_VERIFIED** due external Vision
  provider HTTP 503 in run3; not rechecked here.
- No deploy, merge, or workflow finish claimed.
