# Release 2.58.367 Admin UI R2 Corrective — final release candidate confirmation

Task: `ADMIN-UI-R2-CORRECTIVE-01`.
Final candidate HEAD: `aa7d4382b5bab85f592ffa55b184b79b2037c8b6`.
Product/release-metadata commit: `2995795fe6a76ac010ea2d7e984b792b87b58d04`
(tree `903b6adf4983ebd689662ea33aa15da5c06a1c93`).
Version: `2.58.367`.
Previously approved code candidate: `473a718adeafb937032fc2a5e6cb421a7ca2c269`
(product `4114477a967cde330a547f82981a58509c384094`, evidence `bbb7c88e1`).
Base production / rollback target: `07bc3e0a7c497359689a6aa4cae622b8c6a2b6a2` (2.58.366).
Owner spec: `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC.md` (`6166f6959`).

Independent Reviewer final metadata confirmation: **READY_TO_SHIP**.
Diff `473a718a..aa7d4382b` is metadata/evidence-only (8 files:
`config/settings.py` APP_VERSION/comment, `README.md`, `CHANGELOG.md`,
`plans/docs/param-registry-round1025.meta.md`, evidence README/provenance,
JS fixture version pins, release README). Runtime/UI/API/backend/prompts/
personality/payment/moderation/schema logic unchanged vs approved `473a718a`.

Confirmed:
- Version `2.58.367` consistent across settings/README/CHANGELOG/meta/provenance/tests;
  no active stale 2.58.366 pins; 360 Python / 17 JS contracts, `VERSION_CONTRACT_OK 2.58.367`,
  param-registry CHECK OK.
- Evidence wording fixed (17 external scripts = 16 defer + 1 sync Telegram SDK);
  release README identity/tree/base/prior approval/rollback/prereqs/limits accurate;
  provenance points to new product/tree and 24/24 file hashes match.
- `visual_review` remains **PASSED** for all four scopes because `web/` UI is unchanged
  from independently approved `473a718a`; all corrective acceptance IDs remain verified
  (`r2_corrective_boot_raw_template_dom`, `r2_corrective_fast_status_heavy_diagnostics`,
  `r2_corrective_performance_lifecycle`, `r2_corrective_vhs_readability_permanent`,
  `r2_corrective_thread_light_scheduler_art`, `r2_corrective_prisma_silhouette_noise_cycle`,
  `r2_corrective_transitions_select_scroll`, `r2_corrective_ui_frames_ascii_responsive`,
  `r2_corrective_section7_evidence`, `visual-quality`).
- Rollback: code-only to `07bc3e0a7` / 2.58.366; schema 65/56/55 unchanged, no DB
  migrations, no new secrets/dependencies; Browser Use preserved/installed.
- Residual honest limits (platform real Telegram/WebView/GPU/production proxy/soak,
  local SwiftShader measurements, nonblocking dense-table/wrap/timing notes) remain
  documented in `REVIEW.md` and release README; none blocking.

Ready for authorized production deployment of exact candidate `aa7d4382b`.
