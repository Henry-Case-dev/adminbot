# Release 2.58.368 Admin UI R2 Effects/ASCII — final candidate metadata confirmation

Task: `ADMIN-UI-R2-CORRECTIVE-02`.
Final candidate HEAD: `c908592066de96800288947552d0ad5fdc09914e`.
Product/release-metadata commit: `6496f2d395cdb02e11ceac831585c8710b71c6bb`
(tree `43fe1639cd4ac595463d932bb84dda156610b0a4`).
Version: `2.58.368`.
Previously approved code candidate: `b6bfd1501b5ac2bed2311d647c80d9621c1bd742`
(product `b848dc4fd3cc7519a7e95f8f04ffa570332eebc5`).
Base production / rollback target: `aa7d4382b5bab85f592ffa55b184b79b2037c8b6` (2.58.367).
Specs: `plans/ADMINBOT-UI-R2-EFFECT-FIDELITY-CORRECTIVE-SPEC.md`,
`plans/ADMINBOT-UI-R2-ASCII-WIDGETS-ADDENDUM.md`.

Independent Reviewer final metadata confirmation: **READY_TO_SHIP**.
Diff `b6bfd1501..c90859206` is metadata/evidence-only (17 files: CHANGELOG, README,
config/settings APP_VERSION/comment, param registry meta, release README, feature
evidence README/provenance/stale refresh raw+script/fixture version, 6 refreshed
stale screenshots, 3 test fixture version values). No web/services/handlers/schema/
prompt/payment/moderation/Browser Use changes; UI identical to approved b6bfd1501.

Confirmed:
- Version 2.58.368 consistent across settings/README/CHANGELOG/meta/fixture/tests;
  no active stale 2.58.367 pins; version contract + param registry check pass;
  20 JS/361 Python tests valid on release-metadata tree.
- Release README identity/prerequisites/rollback to aa7d4382b/postdeploy plan/honest
  gaps accurate; provenance 24/24 hashes/11 patches/builds valid (product assets
  unchanged from independently verified b6bfd1501); diff-check clean.
- Stale pre-round2 screenshots (`vhs_idle_1440_0..3.jpg`, `idle_30s_1440.jpg`,
  `home_reduced_motion_1440.jpg`) refreshed from 2.58.368 showing current brain/VHS/
  reduced behavior; README cache wording corrected.
- `visual_review` remains PASSED for all four task scopes (UI unchanged from b6bfd1501).
- Verified IDs: A-Q01,A-Q02,A-V01,A-S01,A-S02,A-D01,A-D02,A-P01,A-B01,A-B02,A-B03,
  A-T01,A-U01,A-U02,A-E01,A-E02/R01,A-SRC,visual-quality,ASCII-01..ASCII-12.
- Pending deployment/postdeploy: A-PROD, ASCII-13; pending queue continuation: A-NEXT.
- Deployment prerequisites: exact SHA, health/APP_VERSION 2.58.368, no DB migrations
  (schema 65/56/55), no new secrets/deps; Browser Use Chromium already installed;
  code-only rollback to aa7d4382b/2.58.367 safe.
- Honest limits remain (owner mp4/webp absent locally, headless/SwiftShader/platform/
  production/soak limits, documented nonblocking residuals).

Ready for authorized DevOps production deployment of exact candidate `c90859206`.
