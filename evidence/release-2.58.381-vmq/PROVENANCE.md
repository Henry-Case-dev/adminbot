# Release 2.58.381 VMQ Q-02/Q-03 — provenance and checks

## Identity

- Release branch: `release/2.58.381-vmq`
- Release metadata/docs/version/evidence commit:
  `ce1ae958352f4c78d3b5ef7becc9dd83bdd1bf6c` (tree
  `907db14747a3131fc5bd311d37d0f2f42e495ab0`; metadata/docs/version +
  copied reviews/owner inputs/checks).
- Release evidence (predeploy) commit / deployed: evidence-only child of
  `ce1ae9583` adding `README.md`, `PROVENANCE.md`, `REVIEW_PREDEPLOY.md` and
  updated identity; exact deployed SHA/tree recorded in `DEPLOY_FINAL.md`.
- Reviewed candidate: `cd4116b3801921c663e0541dadd54dcff3c58463` (tree
  `40150444c89938e1cdb8db2503f0365e2a2cc933`; branch
  `feature/vmq-onto-01-continuation` kept at this commit).
- Code commits: `cd57fbc1b58a48c7f8f35182ba247a4b2fcaea5e` (initial feature)
  and `1b4f1590d2f321b32e7155da41237b011ca05814` (review round-1 fixes
  B1–B3; round2 PASS).
- Production base 2.58.380: release ref
  `535b38f598bdd9c6568ef2a080b13dc7f9c5cc0c`; deployed product
  `ea59aa85e9e51ded46bd0b910ebcdbdd2e1637cc` (tree
  `3c5925d89b2ed89f620cc96317ae3ba8b3771b24`).
- Rollback targets: 2.58.380 product `ea59aa85e…` / ref `535b38f5…`;
  earlier 2.58.379 product `d6704b5c13c7ab857fb5b0df0bedce9c60a68162` / ref
  `0c62a5d3b8d39b68768364281715a0a4fcea0f0e`.

## Release delta vs reviewed `cd4116b38`

Metadata/docs/version/evidence only:

```
M CHANGELOG.md
M README.md
M config/settings.py                     (APP_VERSION line only, 2.58.380 -> 2.58.381 prefix; prior history preserved)
M plans/docs/param-registry-round1025.meta.md
M tests/js/admin_ui_r2_corrective_04_cogmap_test.js  (version fixture literal only)
M tests/js/admin_ui_r2_full_migration_test.js        (version fixture literal only)
M tests/js/r04_04_random_ui_test.js                  (version fixture literal only)
M tests/js/r05_perf_entry_test.js                    (version fixture literal only)
M tests/test_r04_04_qrng_matrix.py                   (version fixture literal only)
A evidence/release-2.58.381-vmq/**       (reviews, owner inputs, checks, deploy evidence)
```

No runtime/product behavior file changed after the reviewed candidate. No
owner prompt/personality/Style/settings/purchase/initiative/PERMsoc edits; no
prompt registry/shop panel changes; schema constants remain `66/56/55`.

## Key file hashes at metadata content

```
90b752a120329e7b1433a8dd5c645324666a1985cf0789fe06190e27d5e1a76e  config/settings.py
f74a1df7b4770ae6fea08ab7233c001152c8b253ef800962fb6c8b381a497d32  services/mca_random_source.py
8f52d6048de1673b201a04c3f22bfaee49f0c840da90020a797dfa6e4f68750c  services/mca_process_registry.py
f0baf35e3b2ded2fc580c4bfe05366e20fba9823b5b94cc197226c8debfb13c7  web/app.js
3440ecd3725f6bfd18de5a489670246d3a4b0e5463942ddb9d789377542b9287  web/index.html
58f11f4022eabd584e73fc91fea6c973ad5c3d479a7cd44582bba12a4af3d619  AGENTS.md
4345620782a60fcc30e9d37e653648e304d9da1e0a85617712686f0d2c37aa1a  README.md
c82f49ab054aa027f886aa6ad676e58291854a08f02b790678b2c34eaf007490  CHANGELOG.md
498b8f7467cdb876a05e005dd144fc69593c17680addd446d6ec0ee9cce0bfa8  plans/features/vmq-onto-01/requirements-map.json
```

## Preserved contracts

- Product runtime identical to reviewed candidate `cd4116b38` (which
  contains product commits `cd57fbc1b` + `1b4f1590d` on top of production
  base `535b38f5`).
- Schema constants unchanged: global `66`, shop `56`, votes `55`; no schema
  migration expected on deploy.
- Prompt pins unchanged: `FACTORY_SET_SHA256_12 0926fa66c65f`,
  `seal_integrity {}`; no prompt files changed vs candidate or production
  base.
- Protected boundaries unchanged: `AGENTS.md`, owner prompts/personality/
  Style/Law14/settings, PERMsoc, shop panel/prompt registry, initiative
  decisions, QRNG chain/provider/UI/reserves, and P0/R04/R05B/R06/shop/
  selfdiag behavior preserved.
- No new secrets/dependencies; no real IBM/QPU/external paid calls or
  Telegram messages.

## Checks

Raw outputs in `checks/`:

- `release_identity.txt` — identity, ancestry, schema constants, version,
  protected-boundary and metadata-only delta vs `cd4116b38` (and base).
- `version_meta.txt` — `APP_VERSION=2.58.381`.
- `pytest_focused_14.log` — 263 passed, 1 failed (pre-existing block_e
  reason-code dictionary pin; base reproduction in review round2).
- `pytest_r04_r05b_r06_shop_selfdiag_smoke.log` — 284 passed, 3 failed
  (pre-existing stale selfdiag_corrective_research test doubles missing
  `preserve` kwarg added in 2.58.379; untouched files).
- `pytest_release_tools.log` — 180 passed, 0 failed.
- `pytest_cfg03_known_pre_existing_failures.log` — 13 passed, 4 failed
  (pre-existing stale CFG03 lists unrelated to this slice).
- `js_tests.log` — 7 JS suites + `node --check web/app.js` all OK.
- `param_registry.txt` — CHECK OK: реестр 768 == REGISTRY.
- `compileall.txt`, `diff_check.txt` — OK.
- Post-deploy facts in `DEPLOY_FINAL.md` and deploy check files added after
  delivery on the same branch as an evidence-only follow-up.
