# Release 2.58.376 P0 factcheck — predeploy independent Reviewer confirmation

Candidate HEAD: `ea31c7d453f0fcb15524418794315728327a2c30` (branch `feature/p0-r05-fc-root-cause`).
Product candidate commit: `a0d4a05e1ea052026dc3276ef2e57524bac37070`.
Independent review: `/workspace/adminbot/evidence/review-source-inputs-adminbot-p0/final-release-review3/validation.md`.

**Verdict: PASS — engineering approval to deploy for this candidate** (production/live external checks pending separately).

Confirmed by independent Reviewer:
- Review2 blocker A fixed: only structured closed-kind `uncertainty["basis"] = {"kind": ..., "claim_ids": [...]}` is decision-relevant; free-text basis/placeholders (`""`, `-`, `—`, `none`, `N/A`, `unknown`, `null`, `0`, `x`, arbitrary labels) never change verdict; structured basis applies only to listed claims with no external evidence; top override requires all run claims in scope with no external evidence; validator correction invariant preserved.
- Review2 blocker B fixed: alphabet whitelist removed from `strip_service_tokens`; Georgian/Chinese/Arabic/Greek Writer content and standalone English prose preserved; only actual service markers/pure formatting separators removed; full Georgian Writer path delivers accepted answer, not fallback.
- Prior §3.1–§3.5 mechanisms, renderer single verdict, prompt/settings preservation, ancestry and candidate integrity unchanged since review2.
- Independent probes 26 passed / 0 failed; targeted 234 passed / 7 skipped; extended 355 passed; `seal_integrity() == {}`; fingerprint `f2fcbcef6056 == FACTORY_SET_SHA256_12`; protected paths unchanged; compile 1724 files 0 errors; `git diff --check` clean.
- Remaining live residuals: no paid real-model/Vision calls/full 17-case matrix; active analyst prompt still describes free-text basis note while decision contract requires structured object; `SafeFetcher.stream_to_file` non-2xx downstream validation; diagnostic-only `proof_basis`.

Release executor delta `ea31c7d45..a07c4c2db` verified metadata/docs/version only (`APP_VERSION 2.58.376`, README/CHANGELOG/meta, five version fixture literals); no runtime changes. Release branch `release/2.58.376-p0` includes production 2.58.375 base `4e6dc4b04` and release ref `5d97fe208` as ancestors; no R05B/asset changes.
