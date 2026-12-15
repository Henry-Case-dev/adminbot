# SHOP-UNIVERSAL-BASE-INTEGRATION-02

Integration of approved universal scope slice and approved universal media/events slice onto the integrated universal base (agency + 2.58.350), plus the current follow-up fix for media delivery recovery under revoked task scope.

- Base: `41ba8bf45505bf72ac6a542a345acabc47e50c5d`
- Scope branch: `bb7a8c8a7908781d4abce5a5695920e190a0359c` (product `91b0a412...`)
- Media/events branch: `49df963302e258c4dfdbc73cbd9092a0e1648c86` (product `a0bf9813...`)
- Merge commits:
  - `c58b861841a043ba1c30472c71765fe8d62ee012` — merge scope slice onto base
  - `df8676755acfc9a36cfed94bf4eb2b2053d956ca` — merge media/events slice
- Integration fix commit (`cf98afce94b1db0c493f26a0f7a4b476925f2a67`):
  - preserves fresh task-scope re-check on deferred media delivery (`services/managed_directives.py` media path);
  - adds combined integration regression `tests/test_shop_base_integration_02.py`;
  - updates combined prompt audit pin to 397 files (95 candidates / 93 closed / 2 allowlist / 0 outside).
- Review follow-up fix commit (`4f0679add62a978cbe3b58c8c5dfcfad9260214e`):
  - evaluates durable media-delivery progress/early-return BEFORE the fresh task-scope gate and media resolution;
  - confirmed delivery (`cursor>=1`, no `in_flight`, matching signature) returns stored DONE/`media_result` without resolving/sending again even when task scope was revoked before recovery;
  - ambiguous/progress-unknown attempts (`in_flight` or signature mismatch) remain `delivery_unknown` with `outcome_unknown`;
  - fresh scope revocation still blocks only a new pending media delivery;
  - adds crash-resume/revoked-scope regressions in `tests/test_shop_base_integration_02.py` (6 passed total: 2 previous + 4 new).

## Validation (tracked checks/*.txt)

- Combined integration regression: 6 passed (`integration-regression.txt`; 4 new review-fix regressions)
- Media review-fix tests: 25 passed (`media-review-fix-25.txt`) — base-identical to prior candidate
- Media original tests: 23 passed (`media-original-23.txt`) — base-identical to prior candidate
- Scope new tests: 16 passed (`scope-new.txt`) — base-identical to prior candidate
- Scope targeted: 181 passed (`scope-targeted.txt`) — base-identical to prior candidate
- Directive full-sequence: 18 passed (`directive-full-sequence-18.txt`)
- Agency new/followup: 75 passed (`agency-new-followup.txt`) — base-identical to prior candidate
- 2.58.350 new + seals: 37 passed (`350-new-and-seals.txt`) — retained prior-candidate log; not re-run for this media-only follow-up

Product source changes are limited to the two approved slices, the integration fix/test, the follow-up media-progress/scope fix, and combined prompt-audit pin/docs. No version bump, deployment, or production action was performed. Independent review remains required before using this branch as a release/acceptance basis.

## Limits

- No live Telegram/Stars/official client/live model run in this integration; approved slice-level model/visual evidence remains binding to its own product commits, and final universal acceptance is still `SHOP-UNIVERSAL-ACCEPT-01`.
- Visual surfaces unchanged relative to the two approved slices.
