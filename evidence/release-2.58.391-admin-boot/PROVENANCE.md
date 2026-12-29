# Provenance — 2.58.391 P0-2 stable admin boot integration

- approved candidate product/test: `c77da96fcb1504278c37b0b88e5086b40494bd10`
- candidate base: `69676d2b273f499c3a795a53ac79a9998b2e0b68`
- production base / rollback target: `bad649365e67471ae4e5c03080ac1e919cf7257b` (2.58.390)
- independent review: `evidence/review-source-inputs-p0-admin-boot-2026-12-25/REVIEW_VERDICT.md`
  (READY_TO_SHIP; visual_review passed for `admin-ui`)
- release metadata/evidence commit: HEAD of `release/2.58.391-admin-boot` containing this file

## Changed product/test file blobs vs production 2.58.390 base

- `services/chat_links.py` `c3bf7635d24b92d775108f7a32f1c25cdc31ae6c`
- `web/api/access.py` `6765fdbfc865f9122d9d874ff9404b1f9c4d7b9f`
- `web/api/avatars.py` `ca9b7006d566e4f7e0d8eeb61868c50c77bd63fe`
- `web/api/chat_links.py` `ed348bd74259f692118e787f68ae987732dc7f66`
- `web/app.js` `d0fb1056e20efdfcb049dd4aee173db288751da6`
- `web/static/boot-watchdog.js` `a5eaacadba7de82950d283ea77c0be93dd37b8ce`
- `tests/js/evol_glass_seam_test.js` `f5c95ea716390bfe816bae2dd18d64b5210b98ed`
- `tests/js/p0_admin_boot_resilience_test.js` `01479716f29b022c5f0eaa894a08557879499a24`
- `tests/test_asap7_chat_lifecycle.py` `0b82ee793940fa55b44455b4ed2a06f5ac4f965a`
- `tests/test_p0_admin_boot_resilience.py` `b3a91b594b14980f8985444d098f5d51f2711688`
- `tests/test_p0_admin_boot_ui.py` `98886c4254e964a216b535e8f8333859c7fcc253`

Release metadata/evidence commit additionally updates:

- `config/settings.py` `192538637664c2364498d086d6bcc4f37ffbc282` (APP_VERSION line only)
- `tests/test_r04_04_qrng_matrix.py` `b6a7eac80e83c85388fcfe8448d8d99e55486f66` (version fixture only)
- `CHANGELOG.md` `2f0d1441e203bc4e2b9b519de9cb158443d40cc1`
- `README.md` `53cd280344cd71ecaa742491beceaa24749770cc`
- `plans/docs/param-registry-round1025.meta.md` `6a0b78e24e87e7b74c1c036b6ff95f7aaace1844`

No protected paths (owner prompts/personality/Style/Expression/tariffs/PERMsoc/
auth/RBAC) are changed.
