# Release 2.58.382 R06 audit closure — provenance and checks

## Identity

- Release branch: `release/2.58.382-r06-audit`
- Release metadata/docs/version/evidence commit:
  `d228f69b5f1913f3ed9edc38c35c14e2978f0343` (tree
  `333281ec3eb9f9d510cea1d0dc97564a7acc370b`; metadata/docs/version +
  copied reviews/owner inputs/checks).
- Deployed predeploy package commit:
  `1602efbe8dab7059e883617ccd6dd8f444c9290f` (tree
  `5e264f90a54a22dea47be3e64463bd1e54eb204f`; evidence-only child of
  `d228f69b5` adding `README.md`, `PROVENANCE.md`, `REVIEW_PREDEPLOY.md` and
  updated identity). Post-deploy facts are recorded in `DEPLOY_FINAL.md` on an
  evidence-only follow-up commit.
- Reviewed candidate: `e263ebcb0f4a343be58e4ab4bcd786e28b4326f0` (tree
  `e5dab958d3b905901f9ee2648e7ee36ed1a5f9b7`; branch
  `feature/audit-r06-closure-2026-12-23` kept at this commit).
- Code commit: `ae192a8ece95f90fe05ffa1f144d8e5dec8d4554` (round3 exact
  recognized provider prefix for judge identity; round4 review PASS).
- Production base 2.58.381: release ref
  `ef156bd5ca0dc79eef1039b8a0af48c26b24fecd`; deployed product
  `f04fb2cd18b54e0c87895fe8302ced9f8c2646c0` (tree
  `3f1dcf9caf02ee2987a19a74019ca1104ec58deb`).
- Rollback targets: 2.58.381 product `f04fb2cd1…` / ref
  `ef156bd5c…`; earlier 2.58.380 product `ea59aa85e…` / ref `535b38f5…`.

## Release delta vs reviewed `e263ebcb0`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.381 -> 2.58.382 prefix; prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.382-r06-audit/**             (reviews, owner inputs, checks, deploy evidence)
```

No runtime/product behavior file changed after the reviewed candidate. No
owner prompt/personality/Style/settings/purchase/initiative/PERMsoc edits; no
prompt registry/shop panel changes; schema constants remain `66/56/55`.
Protected paths unchanged vs reviewed candidate and production base
`ef156bd5`.

## Key file hashes at metadata content

```
eeff814dbba99324fd39a48269f3b4b8260be2fdf39dc69e5b4bb2775eb426ae  config/settings.py
8335b79e3eb6cc6d2f94ba3b5943775a7d3c78b89d1964053bbbd81703c2e1a1  services/prompt_composer.py
411582cdc848ac7834eef4cc386ee30bf64dceabf6bef5b4c0693189fe1c7d84  services/free_tasks.py
d0e64d0baeb55a265da9caf7d4b6ca3b32c942ca46d66debf9b2ce3caf5c286e  services/factcheck_orchestrator.py
a200e3309be91cd93787d013015f61cb7b523f0ab75125f59cf99665645dad14  services/llm_client.py
d57714fa0f1d77594ab41aafa38f114a4c9428292b94c2b0c0ed4e4d72127413  services/direct_chat_service.py
b2afa333e9faebbf8da0a9b04a4fc553fdd637c9215f5b475cdb9d7fe08947a8  services/managed_directives.py
b7715adcc27527d1c7988c710ec4d64419fd58644439fe6f3afaeb4bb88363b5  evidence/r06-personality-all-replies/scripts/behavioral_eval.py
f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7  web/app.js
3440ecd3725f6bfd18de5a489670246d3a4b0e5463942ddb9d789377542b9287  web/index.html
58f11f4022eabd584e73fc91fea6c973ad5c3d479a7cd44582bba12a4af3d619  AGENTS.md
dbc324372a36fb5fbf6d9be72aa0205830b5aac3adc71b38aad4e861a6a3204d  README.md
30d52473c7813125e05dc8f6c7d46cc3e80b85671f2569b2b5619b0cdbcf5b92  CHANGELOG.md
b2875f722d5779e7dba8e2b196e3f21f8f89664aca71e5e0688d85212767654b  plans/owner_inputs/2026-12-23-addressee-unmute-shop-r06-full.md
```

## Preserved contracts

- Product runtime identical to reviewed candidate `e263ebcb0` (which
  contains products commits through `ae192a8ec` on top of production base
  `ef156bd5`).
- Schema constants unchanged: global `66`, shop `56`, votes `55`; no schema
  migration expected on deploy.
- Prompt pins unchanged: `FACTORY_SET_SHA256_12 0926fa66c65f`,
  `seal_integrity {}`; no prompt files changed vs candidate or production
  base.
- Protected boundaries unchanged: `AGENTS.md`, owner prompts/personality/
  Style/Law14/settings, PERMsoc, shop panel/prompt registry, initiative
  decisions, P0/R04/R05B/R06/shop/selfdiag/VMQ behavior preserved.
- No new secrets/dependencies; no real product-model/paid calls or Telegram
  messages.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt` — identity, ancestry, schema constants, version,
  protected-boundary and metadata-only delta vs `e263ebcb0` (and base).
- `version_meta.txt` — `APP_VERSION=2.58.382`.
- `pytest_focused_r06_closure.log` — 614 passed, 0 failed.
- `r06_matrix.log`, `r06-scenarios/scenario-results.*` — 73 IDs / 231 runs,
  231 passed, 0 failed.
- `baseline_compare.log`, `before-after.*` — 7/7 fixed, 0 candidate failures.
- `prompt_initiative_invariance.log`, `prompt-initiative-invariance.*` —
  prompt constants diff `{}`, owner prompt edits 0, initiative decision files
  unchanged; known pre-existing old-08a file-hash/style-plumbing differences
  only (no prompt/initiative file changed vs production base `ef156bd5`).
- `probe_*.log` — E1/E2 real-route probe, B1/B2 source/dates/status handler
  probe, round2 catalog probe, round3/round4 exact-provider-prefix probes on
  release candidate.
- `pytest_p0_r04_r05b_r06_shop_selfdiag_vmq_smoke.log` — 258 passed, 3 known
  pre-existing failures (stale `test_selfdiag_corrective_research.py` test
  doubles missing `preserve` kwarg, untouched file/signature from 2.58.379).
- `pytest_smoke_with_playwright_env.log` — additional Playwright-dependent
  scroll regression run: 2 environment errors (Chromium launch unavailable
  in container), not a product failure.
- `pytest_release_tools.log` — 187 passed, 0 failed (7 clean release/
  manifest/version/param/prompt files).
- `pytest_release_tools_known_historical.log` — 218 passed, 5 failed across
  9-file set; the 5 failures are in untouched historical `test_prompt_field_audit.py`
  and `test_webapp_hotfix7_round1025.py` (stale assertions relative product
  base `ef156bd5`).
- `js_tests.log` — modified version-fixture JS tests + QRNG/R04/R05 JS suites
  and `node --check web/app.js` all OK.
- `param_registry.txt` — CHECK OK: реестр 768 == REGISTRY.
- `behavioral_eval.log`, `behavioral-eval/` — honest `blocked_no_product_llm`.
- `compileall.txt`, `diff_check.txt` — OK.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files added after
  delivery on the same branch as an evidence-only follow-up.
