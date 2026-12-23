# Release 2.58.379 shop — provenance and checks

## Identity

- Release branch: `release/2.58.379-final`
- Release metadata commit: `dce2664b063dac4c49caffb1bfaec6272771cd92` (tree
  `208620559526047e8ff04e6ee2d4331a907822a1`; metadata/docs/version + copied
  independent review evidence only).
- Release evidence commit / deployed: `d6704b5c13c7ab857fb5b0df0bedce9c60a68162`
  (tree `2ecc304e557774f167bd4239e65561baab220652`); evidence-only child adding
  the predeploy package; product runtime identical to reviewed candidate.
- Post-deploy evidence commit: evidence-only child of `d6704b5c1` adding
  `DEPLOY_FINAL.md` and deploy checks.
- Reviewed integration candidate: `4f4681e10866e96722d4fe2eedc99a6e8f23ce49`
  (tree `4f7a28088a17220b979563b9cfd1558936dfca09`; prior independent PASS
  `independent-review/integration-review/REVIEW.md`).
- Reviewed release-fix candidate: `3be32bd009b2198f513083177e34eeba47c1b709`
  (tree `4b7277fb2095b476bbbff275e8bb0b667f35641f`; targeted independent
  recheck PASS `independent-review/integration-review2/REVIEW.md`).
- Reviewed shop candidate parent: `fa98a45dd86a07bbce0d31e643aa4d51e4a6a998`
  (round-4 PASS `independent-review/shop-round4/REVIEW.md`).
- Production base 2.58.378 R06: product
  `a793ed63f68785b340c278657f6b29dae2489d4b` (tree
  `efd402e9066aebd9b68f79d1f96944f412ef33ff`); release ref
  `607474712601bcf9208727fae4e7fcc2077e234b` (evidence-only child of product).
- Earlier rollback 2.58.377: `60589314862a6b55cf62f9d89d8f7e37e69168e0`
  (release ref `08a7af46d6b45f15c4cd11cda49784a2917b62df`).

## Release delta vs reviewed `3be32bd00`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.378 -> 2.58.379 prefix; Prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js
M tests/js/admin_ui_r2_full_migration_test.js
M tests/js/r04_04_random_ui_test.js
M tests/js/r05_perf_entry_test.js
M tests/test_r04_04_qrng_matrix.py
A evidence/release-2.58.379-shop/**     (reviews, blocker history, checks, deploy evidence)
```

Evidence commit adds only `evidence/release-2.58.379-shop/README.md`,
`REVIEW_PREDEPLOY.md`, `PROVENANCE.md`, `BLOCKER.md`, `checks/**` (plus
post-deploy `DEPLOY_FINAL.md` + deploy checks in the final evidence commit).
No runtime/behavior file changed after the reviewed candidate.

## Product runtime delta vs production 2.58.378

Product delta is reviewed shop integration `4f4681e10` plus notice-key fix
`3be32bd00` (commit `fix(shop): use stable event keys for notice deliveries`)
on top of R06 base release ref `607474712` / product `a793ed63f`. No
additional product edits in the release commits.

Protected boundaries checked vs production 2.58.378 release ref:

- PERMsoc plugin files changed: 0
- Owner prompt files changed: 0 (speech/style/genre/factory texts byte-identical)
- Initiative decision/control files changed: 0
- `AGENTS.md` changed: 0
- Prompt files changed: only `services/prompt_registry.py` (shop-only
  `shop.task_plan`/`shop.moderation.intent` labels/seals by reviewed shop
  candidate)
- Schema/migration: additive v66 `shop_window_deliveries_v66`
  (`shop_panel_deliveries`, `shop_panel_links`), constants `66/56/55`; base
  production pre-deploy `user_version` 65.
- No new secrets/dependencies.

## Key file hashes at metadata commit content

```
9f9542d538193aa7a19d1c792e6bf2270a737593ef3829e4d4277acf015e80aa  config/settings.py
58c187ecdb2108fd3cd2f6ed67a39eec93444f2376bcd668c1906725e68022a5  services/prompt_registry.py
7e0390c1a462570d44f27d250f7d34cee166dda66ed9f8c534cef7db8eda94e2  handlers/shop_panel.py
61a552df98cf007f941325487c1f41490fab03bfef526117c950b4330a7aed04  services/shop_window_delivery.py
4751d35b6ca5df8837d1410d32fb77261e94dd72bd860834d154ff27a24fb925  web/app.js
461411314dde97a1a41367bb2045f63c7044bcbffe0731ac76a6cd7286b549fb  web/index.html
8d7f834390a8cfa9abb5ffab48303dbeae3857b8f4690966aae522a09bffef9f  web/static/app.css
58f11f4022eabd584e73fc91fea6c973ad5c3d479a7cd44582bba12a4af3d619  AGENTS.md
b08fe93b776075e08f6b26243ed53b8a0b9cfb09f1b18505238d80e8552a6784  README.md
51a7c6f72f9cb53c731cb89d94ec4ab73a648c6159b8d196fe28aa6474a1ca3e  CHANGELOG.md
```

## Preserved contracts

- Prompt pins: `FACTORY_SET_SHA256_12 0926fa66c65f`,
  `factory_set_fingerprint 0926fa66c65f`, `seal_integrity {}`; only shop
  `shop.task_plan` (`shop-task-plan-11`, `52b2ce71af3d`) and
  `shop.moderation.intent` (`shop-moderation-intent-11`, `6509c2130b5d`)
  labels/seals changed by reviewed candidate; other labels/seals unchanged.
- Schema before deploy: production SQLite `user_version=65`; after startup
  additive v66 migration; constants `66/56/55`.
- No owner prompt/personality/Style/Law14/settings/PERMsoc edits.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt` — identity, ancestry, schema constants, factory pins,
  protected-boundary diff, metadata-only delta vs `3be32bd00`.
- `pytest_shop_full.txt` — 2437 passed, 2 documented historical failures.
- `pytest_private_cancel.txt` — 86 passed.
- `pytest_combined_93.txt` — 94 passed.
- `pytest_r06.txt` — 26 passed.
- `sim_check_run1/`, `sim_check_run2/` — 73 IDs / 231 runs / 231 PASS both.
- `pytest_p0_r05b_smoke.txt` — 242 passed, 2 skipped.
- `pytest_release_tools.txt` — 76 passed, 1 known pre-existing timing flake.
- `probes/` — combined 20/20, migration 5/5, key/P08 16/16 + 6/6, B1/B3/B4
  probes; `blocker/` preserves honest pre-fix blocker evidence and
  `p08_postfix.txt`.
- `baseline_run/` — 7/7 baseline fixed, 0 candidate failures.
- `invariance_check.json`, `owner-audit-probe.json`, `behavioral_check/`.
- `js_contracts.txt` — 12/12; `param_registry.txt` — CHECK OK (768);
  `compileall.txt`, `node_check.txt`, `diff_check.txt` — OK.
- `render_ui_fixed_check.json` — rendered fixed/tier desktop+mobile PASS.
- `version_meta.txt` — `APP_VERSION=2.58.379`.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files added after
  delivery.
