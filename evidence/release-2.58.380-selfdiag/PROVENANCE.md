# Release 2.58.380 self-diag continuation — provenance and checks

## Identity

- Release branch: `release/2.58.380-selfdiag`
- Release metadata/docs/version/evidence commit:
  `9e30ab3c1b9b2c57cdd35a96ffc463b3ba1b30d4` (tree
  `91fa41d9eb713e72793d0b1a98b4d99205664ea0`; metadata/docs/version + copied
  reviews/owner inputs/checks + continuation docs-only sync).
- Release evidence (predeploy) commit / deployed: evidence-only child of
  `9e30ab3c1` adding `README.md`, `PROVENANCE.md`, `REVIEW_PREDEPLOY.md` and
  raw check artifacts; exact SHA/tree recorded in `DEPLOY_FINAL.md`.
- Reviewed candidate: `429e8bdc47a270e83d37600522cf3e8c806b9ce` (tree
  `febd836f93f40575bc0523552f8223878ba5fb78`; branch
  `feature/self-diag-01-continuation` kept at this commit).
- Code commits (PASS):
  `2dd98332b10bef7e50909c2c1ca3b5eab0f164ac` (round1 PASS, D4-09/D6-07) and
  `0799a74e22d88f4ebcb8cc1c3215f5088280a6b7` (round2 PASS, D6-12).
- Production base 2.58.379: product
  `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` (tree
  `2ecc304e557774f167bd4239e65561baab220652`); release ref
  `0c62a5d3b8d39b68768364281715a0a4fcea0f0e`.
- Rollback targets: 2.58.379
  `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / ref
  `0c62a5d3b8d39b68768364281715a0a4fcea0f0e`; earlier 2.58.378
  `a793ed63f68785b340c278657f6b29dae2489d4b` / ref
  `607474712601bcf9208727fae4e7fcc2077e234b`.

## Release delta vs reviewed `429e8bdc4`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.379 -> 2.58.380 prefix; Prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M plans/features/self-diag-01/evidence/continuation-2.58.379/README.md     (docs-only corrections)
M plans/features/self-diag-01/evidence/continuation-2.58.379/checks.json   (docs-only corrections)
M plans/features/self-diag-01/requirements-map.json                        (hash sync + 612->617 observations)
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.380-selfdiag/**   (reviews, owner inputs, checks, deploy evidence)
```

No runtime/product behavior file changed after the reviewed candidate. No
owner prompt/personality/Style/settings/purchase/initiative/PERMsoc edits; no
prompt registry/shop panel changes.

## Key file hashes at metadata commit content

```
9b3b7480f256fb2e2aa589d871f306be285f04064688296020bcc5e2dd02810b  config/settings.py
f0a238ae2e4ed54083efda217b114baec18d18c8bf232839e9a4cac746a84995  services/system_logs_fetcher.py
bd294dd7a36119a3ab20e48cae43eae725fd9f517dbdd86a9e67ecfcaa42b551  web/api/routes.py
f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7  web/app.js
3440ecd3725f6bfd18de5a489670246d3a4b0e5463942ddb9d789377542b9287  web/index.html
eac0087073605ea4534f00891931c271858bc41c19e2f565a95eb2a1a26069d8  services/runtime_probes.py
38e51e33f7fbcfc0de76a8f3c48d15286875b9c1a001f2b2bcc2a3474c5fe910  services/diagnostic_collector.py
58f11f4022eabd584e73fc91fea6c973ad5c3d479a7cd44582bba12a4af3d619  AGENTS.md
f6e3677b29aef4843ead21218ebd69b46f0280ff1a9de52886ad591641e2e2ed  README.md
ec760db29b375079d49546ac71e9c596de4226d8cb0c9002f73381bdc725ee62  CHANGELOG.md
bf9d90c926661f2263a58aef6e099bfcb320f15d414006bfcca205687db86932  plans/features/self-diag-01/requirements-map.json
163d716d50cc3890a5649ad06b325a409a3e29a642c41549369f720928d5ec1e  plans/features/self-diag-01/evidence/continuation-2.58.379/README.md
bea9b409894b82e4e337def66ee047f18345f418397e562d2b40beac6ae9304f  plans/features/self-diag-01/evidence/continuation-2.58.379/checks.json
```

## Preserved contracts

- Product runtime identical to reviewed candidate `429e8bdc4` (which contains
  `2dd98332b` + `0799a74e2` on top of production 2.58.379 `0c62a5d3b` /
  `d6704b5c1`).
- Schema constants unchanged: global `66`, shop `56`, votes `55`; no schema
  migration expected on deploy.
- Prompt pins unchanged: `FACTORY_SET_SHA256_12 0926fa66c65f`,
  `seal_integrity {}`; no prompt files changed vs candidate or production
  base.
- Protected boundaries unchanged: `AGENTS.md`, owner prompts/personality/
  Style/Law14/settings, PERMsoc, shop panel/prompt registry, initiative
  decisions and P0/R05/R06/shop behavior preserved.
- No new secrets/dependencies.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt` — identity, ancestry, schema constants, version,
  protected-boundary and metadata-only delta vs `429e8bdc4`.
- `pytest_focused_20.log` — 617 passed, 0 failed.
- `pytest_p0_r05_r06_shop_smoke.log` — 150 passed, 0 failed.
- `golden_dry_run.log` — cases=37 passed=37 failed=0 skipped=0 error=0
  false_diagnosis=0 code=9e30ab3c1 dirty=False (clean metadata commit; no DB
  write).
- `js_tests.log` — `SELF-DIAG-LOG-BACKEND-UI-OK`,
  `SELF-DIAG-HARD-RULES-TEXT-OK`, `METHODS-DUP-KEYS-OK...`,
  `APP_JS_SYNTAX_OK`.
- `pytest_release_tools.log` — 77 passed, 0 failed.
- `param_registry.txt` — CHECK OK: реестр 768 == REGISTRY.
- `compileall.txt`, `diff_check.txt` — OK.
- `version_meta.txt` — `APP_VERSION=2.58.380`.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files added after
  delivery on the same branch as an evidence-only follow-up.
