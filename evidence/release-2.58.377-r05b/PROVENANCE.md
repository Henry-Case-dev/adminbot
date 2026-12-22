# Release 2.58.377 R05B — provenance and checks

## Identity

- Release branch: `release/2.58.377-final` (fast-forwards `release/2.58.377-r05b`)
- Release metadata commit (checked): `96b65a858a8287ff8ce02aff273db59c315de74c`
  (tree `816ee127d653b9ef78a3e72ac783f8571d9eda88`)
- Reviewed candidate HEAD: `5d930041f8291a5667175e1d68a3e0ebc2c5d3e3`
  (tree `6b66c9345a6edd125c3e35859faf3f64dbae4705`)
- Reviewed product code commit: `0af9d362aea538960afd56ced421c3f9808eca16`
- Production base 2.58.376: `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`
  (tree `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`), release ref
  `e0fbb84d57e9724f4c50f54284c9ee0f66b19fad` (evidence-only child of product)

## Release delta vs reviewed candidate `5d930041f`

Metadata/docs/version only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.376 -> 2.58.377)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js   (version literal)
M tests/js/admin_ui_r2_full_migration_test.js        (version literal)
M tests/js/r04_04_random_ui_test.js                  (version literal)
M tests/js/r05_perf_entry_test.js                    (version literal)
M tests/test_r04_04_qrng_matrix.py                   (config_version literal)
```

No runtime/behavior file changed after the reviewed candidate.

## Bundle provenance

- `web/static/neural/vendor/canvas-ui.js`:
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`
- `src/ParticleScrollVanilla.ts`:
  `5d0fcf10a53cbe7a9c95180788f9e4438845b3f85df9081887670b91388129f1`
- `src/ParticleSelectVanilla.ts`:
  `fff2da7d41f3b8b679bbf6cc9f7dc5b0cf274dc9fe5db1b3a8d01171dfe4cc7a`
- `plans/features/r05b-release/evidence/provenance/SHA256SUMS.txt`: 16/16 OK
  (`checks/provenance_checks.txt`).
- Rebuild with documented esbuild 0.28.2 command ran twice from merged `src/`
  and both outputs are byte-identical to repo bundle
  (`BUNDLE_BYTE_IDENTICAL`).

## Key file hashes at metadata commit `96b65a858`

```
510f171e70a52a15ec8c726578aa8fcc0c8e85d02ed2eac41ad3c6a48171480a  web/index.html
a43085d6ed9e9018eae3d8eaadd6b4a95b8a16dee28701313c415fe6a7fa8a31  web/app.js
0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545  web/static/neural/vendor/canvas-ui.js
893fa4922e6503d8ad9290ef4b022ef866351b92142f72efbbe593067fa9e50e  web/static/neural/neural-scene.js
09abb59dba67662cda44fd521f823c6a4f327f3d1d5bfab32108b812911e582a  web/static/neural/neural-vendor.js
ca15439cc48c7d95f18fa3df5a3ec0de83530b06d709d263e3576b4232bfb407  web/static/neural/neural-console.js
3041213770b67a332813aca2b82605bd77eb6f97eeb52d9b3692320a5e3d9fb2  web/static/neural/neural.css
5c79f5add9799365760a3893e92ff4de95fb8736e0cd40fe73862aebda817421  services/mca_random_source.py
4e77062bc7343fea0f7f065d893809a897c0a0d08e8279d2a7461d2312ce3931  services/qnd_diagnostics.py
e5b7f3a0d9d3294bdaf06e54c5ae304f3e0553a1cd3a834b73ddbbde687d730e  services/status_service.py
1e57c8d12543b1e3940ef5f8e9ea51f9bf026f1e5f40abfa1391d06edcf19334  services/param_catalog.py
fd1781a983e554573a14a7cdce95bafd5b143d153f7f82953176c4d45ab81abf  config/settings.py
30f5673971e999b01cbf10eab1abb78199baadfcbfee0e01b2c130dd48de2a67  AGENTS.md
```

## Preserved contracts

- Schema: SQLite `user_version 65`, `schema_migrations 54`, 170 tables;
  `SHOP_SCHEMA_VERSION 56`, `SHOP_VOTES_SCHEMA_VERSION 55`; no schema file
  changes vs production base.
- Prompts: `FACTORY_SET_SHA256_12 f2fcbcef6056`,
  `factory_set_fingerprint f2fcbcef6056`, `seal_integrity {}`;
  `factcheck.subject` label `factcheck-subject-s13-p0-live-fix`,
  `temporal.analyst` `temporal-analyst-fct113-192-u1-p0-live-fix3`,
  `temporal.validator` `temporal-validator-fc04-corrective-p0-live-fix3`.
- Protected paths unchanged vs production base: `AGENTS.md`,
  `services/prompt_registry.py`, schema modules, `plans/owner_inputs/`.
- No R06 paths in diff.
