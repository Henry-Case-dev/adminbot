# Identity — release/2.58.350-lp-fixes

All commits/trees confirmed with `git rev-parse`. Work was done only in
`/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.350-20261215` on branch
`release/2.58.350-lp-fixes`. No production deploy/restart, no push to
`master`, no workflow DB/AGENTS edits.

## Base, inputs and release commits

| Role | Commit | Tree |
|---|---|---|
| Base deployed master (2.58.349 lineage) | `8f7427c3800de72deb5bdffb41bd34d82ac287a3` | `cd993a030b8ed1324f1d9ef1b55ded5ffe08f487` |
| Deployed 2.58.349 / rollback target | `f7d736db28d86c7819b1df214b92addfd7b709f7` | `154e945c35fd2454e9987a7980b535cf1f07d484` |
| Personality input branch tip `fix/shop-group-pending-continuation-2026-12-15` | `628fadec8399ebe12860bc21e546239e7f37b0c4` | `af9955b31143af201381e33f4b83a83f4d856a01` |
| Personality approved product | `b1fc8d6971a0d41e58214611109a1facfe32abd3` | `4f2353529b257e11aa623c5713ce1f27cdbcbed1` |
| Price input branch tip `evidence/shop-price-display-349-visual-fix` | `e9bc66633c87ac43e4da19af4d226be9b25c3842` | `b50a2da582a1b311ccb58ce6a8af01eb27a8e71b` |
| Price approved product | `a48715b03cea9eceaf89a5d4393fcff6b9f81076` | `899580663f390de8330dc1304f39c4986e284a99` |
| Merge 1 (personality branch) | `9f3727178217ad0e1d6cc3b34d17b91021ab98c2` | `e87c29b2cf81e9f807fd94aa79e332b2d5b91dbd` |
| Merge 2 (price branch) | `ac196d0ffae16d8b9cd4b7ad083c1b191b15aa89` | `5648cee0f3b1efe0d53377eb7b0acc3ca71dc12b` |
| Runtime/product code candidate + version bump | `dd6005197946b50ac4459ca6868b05b22f11558c` | `c321b5eb0b620788257fc7fb5fb8e5a42de127e7` |
| **Code candidate (includes prompt-audit pin fix)** | **`8046e01ad2fad570649790e4c6afbca259930318`** | **`4fb3ff7243f0623f17539c45dd32cf70ed1d3d28`** |
| Release candidate (+ this evidence package) | branch HEAD after evidence commit (SHA in handoff and `git ls-remote` ref) | — |

Merge bases: personality branch `574df719dcb18626f828e258c708552105e5e026`;
price branch `6c8a4bd01d944669ba9bde8f729184904909be52`. No rebase, no history
rewrite, no force push.

## Approved review references

| Slice | Review file in merged tree | SHA-256 |
|---|---|---|
| Personality group checkout continuation | `evidence/shop-natural-purchase-01/REVIEW.md` | `3a9bb83ff5842f6fca8faa070588037f2a4f931767e2dac9880838a62bed89e5` |
| Price/tariff contract + visual package | `evidence/shop-price-display-349-visual/REVIEW.md` | `27890aa201f4c5f214346238ac8367818ccf1b480c20d4a05bfeeadcb209590c` |
| Price follow-up visual package (historical artifacts) | `evidence/shop-price-display-349-01/README.md` | `127d3c35a04378b1a508b1eb3babee0c6c0bf55bd83139bd521cbc3ebd5fe4` |
| 2.58.349 approved visual baseline (preserved) | `evidence/moderation-release-integration-349/REVIEW.md` | `1bf0b6b8400274fd9fc79bcc1799238688a863f743716dbb54bda9318433fb9c` |

## Version / schema read

- `config.settings.APP_VERSION == "2.58.350"`; declared literal matches.
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION: 2.58.350`.
- `tests/version_contract.py::assert_version_contract()` → OK.
- `services.prompt_registry.FACTORY_SET_SHA256_12 == "487057e586e7"` equals
  `factory_set_fingerprint()` (unchanged from 2.58.349; prompt seals
  `shop-moderation-intent-10`, `shop-moderation-edit-intent-06` retained).
- Global migration head: **64** (`directive_event_content_v64`, 64 steps).
- `SHOP_SCHEMA_VERSION == 55`.
- Raw evidence: `checks/identity-version-schema.txt`.

## Environment

- Python: `/scratch/venvs/adminbot-sp/bin/python` 3.12.16.
- Node: v22.24.0.
- Base-identical comparison ran read-only in
  `/scratch/worktrees/b09e23f3a1543f6e/MASTER-DOCS-INTEGRATION-20261214`
  (`8f7427c38`, deployed 2.58.349 lineage).
- Production deploy/restart/push to master and workflow DB were not touched.
