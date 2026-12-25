# Provenance — 2.58.390 FC-TRUST-01 resume integration

- production base deploy-evidence: `58faeb54c26427776b8c2d4135cf98453d986b98`
  (production 2.58.389 product `ab2b593493f696f68d4428effcf4dc09876a016c`)
- reviewed candidate product/test: `b5d1dda523413798a09799954b6c2e23e9d7e0a4`
- reviewed candidate evidence/map: `a8147549ef683afa8c1da989d1f6d4737325f9cb`
- independent round-3 review note: `ca35a5cafbc12ee596a5fee8ecd6f4dce740d4f4`
- release metadata/evidence commit: HEAD of `release/2.58.390` containing this
  file (parent `ca35a5caf`)
- rollback target: production 2.58.389
  `ab2b593493f696f68d4428effcf4dc09876a016c`; previous base 2.58.388
  `47aae425097ec22ed9a3a428ad1f891c8c982e87`

## Changed product/test file blobs vs production 2.58.389 base

- `config/settings.py` `a354dacc053d7948e84690a99c94d279b37c0724` (APP_VERSION line only)
- `services/audit_redaction.py` `df58c12553750b9a487e2de9fa51908891f96226`
- `services/database.py` `acf59fb42d7d8810b8c9ff2f3e1938ee9306162d`
- `services/factcheck_orchestrator.py` `6a2eb6516ffee77ed736cf399cd5f8225217aa0a`
- `services/factcheck_planner.py` `24b714ee3e136ca89874c1d75c918072d5e1ffb6`
- `services/factcheck_service.py` `c7b3b6842ae7f50ad94e19059146056638a9e6f5`
- `services/temporal_factcheck.py` `9811909b3ac379c62cc6f1f68d92c51b172cce0e`
- `web/api/routes.py` `9c36c97baa2bea4653d4800145d1b471c6aedc0d`
- `web/app.js` `35606a763f654ef52c6226222e13d094efc39857`
- `web/index.html` `909331b2037a3421a002763310ebce08b5d200b0`
- `web/static/app.css` `2be56a0c95c5386e4a506809ef6ed0ac7d773508`
- `tests/js/fc_trust_observability_labels_test.js` `04eeae8d7900c2136a923945b9fbd2c5de731a21`
- `tests/test_fc_trust_resume_observability.py` `ed4013c71424c21490b1f774ec4957fdbe689db9`
- `tests/test_fc_trust_s5_writer.py` `7e5422e98ebc74462d9b1861f302889371999c9b`
- `tests/test_fc_trust_s6_aggregate_api.py` `140c9d8b70e7ecaf9d0095e147b353ffbd8c8932`
- `tests/test_webapp_js_unit.py` `851f201def8709e8173f2b7195a98c2d18dfdec3`
- `tests/test_r04_04_qrng_matrix.py` `77c68a60e83e44fd481aad3dd85186a60d551de8` (version fixture only)

Release metadata/evidence commit additionally updates `CHANGELOG.md`,
`README.md`, `plans/docs/param-registry-round1025.meta.md`,
`tests/test_r04_04_qrng_matrix.py`, `config/settings.py` (APP_VERSION only)
and adds `evidence/release-2.58.390-fc-trust/`.

## Protected paths diff count vs base (prompts/personality/Style/Expression/tariffs/PERMsoc/owner config/AGENTS)

0 (config/ only APP_VERSION line; see `checks/integration_summary.txt`).

Historical evidence/map files under `plans/features/fc-trust-01/` are
preserved unchanged from reviewed candidate `ca35a5caf`.
