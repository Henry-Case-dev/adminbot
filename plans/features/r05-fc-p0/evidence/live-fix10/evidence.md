# P0-FC-LIVE-FIX10 — independent live-fix9 code review closure

- Branch: `feature/p0-fc-live-fix10`
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-FC-LIVE-FIX10-5aa0c99dc1d1-ae822bfe`
- Base: `bd938a9f65de70a4388128c921ac0bd8711d1490`
- Code candidate: `29dbd3df89220e4c4d5e87fad89496c20b37686d`
- Scope: only this worktree/branch; no live paid calls, no deploy/finish,
  no production/Telegram/gateway mutation, no personality/Style/settings
  changes, no fitted scenario terms.

## Blocking findings fixed

1. **B1 — 5xx/generic error shell guard and English marker narrowing**
   - `safe_fetch.looks_like_unusable_page` now rejects HTTP 500/501/502/503/
     504/505/507/508/511 shells including `500 Internal Server Error`, generic
     `Internal Server Error`, `Bad Gateway`, `Service Unavailable`,
     `Gateway Timeout`, `Access Denied` shell, challenge/empty shells.
   - The unanchored English `access denied` marker was removed from the
     general body regex and moved to anchored error-shell detection, so short
     legitimate English prose mentioning the phrase is preserved.
   - Verified cloud extraction (`WebContentExtractor.extract_cloud`) rejects
     Tavily `500 Internal Server Error` and falls back to the next provider;
     planner primary+cloud path rejects the same shell (`probe_recheck.txt`).
2. **B2 — uncovered user_request residual no longer suppressed**
   - Removed the extra renderer suppression that hid any uncovered
     `user_request` insufficient/no-relevant-sources part whenever verified
     blocks existed. Residual suppression now only applies to claims actually
     covered by a verified block (`idx in covered`); uncovered substantive
     request claims are rendered with their honest gap.
   - Tests: uncovered request claim preserved; covered request claim produces
     no duplicate residual.
3. **B3 — cautious model verdict preservation over conflicting/partial coverage**
   - `merge_claim_coverage` now also preserves a caveated model
     `insufficient_evidence` part over `CONFLICTING` (mixed) coverage and a
     caveated model `mixed` part over `PARTIAL` coverage (partial+mixed stays
     mixed, not bare insufficient). Conflicting coverage over positive model
     parts remains mixed; existing supported/refuted and FC-04.7 downgrade
     contracts remain green.
4. **B4 — validator top lowering applied for mixed/refuted**
   - `validator_corrected_top` is now applied when it equals the aggregate,
     is `insufficient_evidence`, or is a weaker/cautious/contrary `mixed`/
     `refuted` correction over a non-insufficient aggregate. A validator
     `supported` correction cannot upgrade insufficient parts.
   - Tests cover validator top -> mixed/refuted/insufficient and blocked
     supported upgrade.
5. **B5 — structural independence requirement (no model caveat reliance)**
   - Technical service contract extended minimally: model scope marks claim
     fields `requires_independent_sources` and `required_independent_sources`
     (aliases `independence_claim`/`independence_required_count` supported in
     parser/ClaimUnit), carried through `SemanticClaim` -> `ClaimUnit`.
     `SCOPE_ANALYSIS_SYSTEM` schema/rule documents the technical fields; no
     personality/user prompt changed and prompt registry seals/fingerprint
     remain unchanged (`prompt_pins_probe.txt`, `prompt_diff_check.txt`).
   - Server merge counts distinct independent supporting chains/groups
     (same `independence_group` = one chain; `independent=False` excluded;
     ungrouped URL/ID fallback). A supported part for an independence-
     requiring claim with fewer distinct chains than required is downgraded to
     `insufficient_evidence` with `недостаточно независимых подтверждений:
     N из M`; enough distinct independent groups remain supported.
   - Tests: parser propagation; same-chain no-model-caveat claim → insufficient;
     three distinct independent groups → supported.
6. **B6 — date-variant expansion restricted to model-derived official hosts**
   - `_expand_date_variant_candidates` now returns candidates unchanged when
     no model-derived official host exists (`site:` query / ScopeQuery
     `official_domain`); non-official discovered hosts are never date-expanded.
     Exact-date URL format-preserving expansion still works for matching
     official hosts.
   - Tests: no-official-host arbitrary host not invented/fetched; official host
     expands only its own host.

## Verification on code candidate `29dbd3df8`

- `pytest_focused.txt`: **298 passed** over focused regression/contract files
  (`live_fix10`, `live_fix9`, `factcheck_p0_fc`, `fc_backend_corrective`,
  `fc_trust_fct221_corrective`, `fc_trust_s1_contract`, `fc_trust_verdict`,
  `live_fix4`, `live_fix7`, `r05_fc_factcheck`, SSRF/safe-fetch).
- `pytest_affected.txt`: **1630 passed, 7 skipped** over 74 affected
  factcheck/fc/temporal/search/acceptance/prompt/W17/SSRF modules (7
  pre-existing opt-in skips).
- `compileall.txt`: `compileall -q -f services tests` exit 0.
- `prompt_pins_probe.txt`: `seal_integrity()=={}`; factory fingerprint
  `f2fcbcef6056` matches `FACTORY_SET_SHA256_12`; registered prompt revisions
  unchanged.
- `prompt_diff_check.txt`: only technical `SCOPE_ANALYSIS_SYSTEM` schema/rule
  in `services/factcheck_semantics.py` changed (requires_independent_sources /
  required_independent_sources); `PASSAGE_ASSESSMENT_SYSTEM` and
  `WRITER_VERIFY_SYSTEM` hashes unchanged; registry/factory/personality
  protected paths diff 0.
- `scenario_audit.txt`: added-line hidden/run4 scenario term scan **0 hits**;
  prompt-registry/personality protected paths **0**.
- `probe_recheck.txt`: direct replay of all six findings — 500 shell rejected,
  cloud fallback works, prose preserved, uncovered request claim preserved,
  conflicting/partial merge, validator lowering, same-chain vs multi-group
  independence, no-official date variants.
- `diff_check.txt`: code/tests diff-check exit 0; full-range check recorded
  after evidence commit.

## External / residual (unchanged, not product fixes)

- Run4 external provider failures remain external: primary `nano-gpt.com`
  HTTP 402 insufficient_balance, fallback `apinet.cloud` timeouts/quota; A11
  Vision `openrouter.ai` model probe HTTP 503 (image-content NOT_VERIFIED).
- Full 17-case live acceptance was not run (no live paid calls authorized here);
  candidate requires independent Reviewer/live acceptance with working provider
  and Vision availability.
- No deploy, merge, workflow finish, or production/Telegram/gateway mutation.
