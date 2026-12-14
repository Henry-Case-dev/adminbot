# Identity — release/2.58.349-lp-fixes

Все commit/tree подтверждены через `git rev-parse`; работа выполнена только в
`/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.349-20261215` на ветке
`release/2.58.349-lp-fixes`.

## Base, integration и release candidate

| Роль | Commit | Tree |
|---|---|---|
| Deployed 2.58.348 (rollback target) | `1fa059a40d4d141e78821edc6cba1ba034c58bac` | `d2c0688fcff0e81d217373e378ddde69105a63bb` |
| Integration candidate 574df719d (все 4 среза) | `574df719dcb18626f828e258c708552105e5e026` | `43074a2a32bef6640a337727af7642261c121f6e` |
| Visual evidence package commit | `15edcd8ef215e8cdfc5a413fdc30f529e74458e6` | — |
| Independent APPROVED review commit | `2fecfc8a96b3e67a25a0bef63022fe62cb7d5270` | `ff826befefe0f93cf7446f59597499c59a68d362` |
| Release branch start (`2fecfc8a9`) | `2fecfc8a96b3e67a25a0bef63022fe62cb7d5270` | `ff826befefe0f93cf7446f59597499c59a68d362` |
| **Code candidate (version bump)** | **`a25d9d65b7eeb7425cb39aaff26e167e297f0245`** | **`f8ae0567bb4d5d49a4033def24957b119f66f7d4`** |
| APP_VERSION | `2.58.349` | — |
| Release candidate (+ this evidence) | branch HEAD после evidence-коммита (SHA — в handoff) | — |

На ветке `release/2.58.349-lp-fixes` новых merge-коммитов не выполнялось:
интеграция четырёх одобренных срезов уже собрана в `574df719d`, поверх неё
добавлены только release bump `a25d9d65b` и этот evidence-каталог.

## Входные срезы и одобренные review

| Срез | Product commit(s) | Branch tip | Review file | REVIEW sha256 |
|---|---|---|---|---|
| Media-scope (ограничение видов медиа + admin snapshot merge) | `9b25333a9`, `ae9d681db` | `c846a2e5b` | `evidence/moderation-media-scope-01/REVIEW.md` | `0826587f4cb75cf44131661f676ef3e3abf4e11e38cdb0ff978862b9537d2ad2` |
| Numeric-target continuation | `47c75fefd` | `e9f3517c1` | `evidence/moderation-numeric-target-01/REVIEW.md` | `646990174efa039987b0ca67a9ac6dab167e8c6be2d9297a1a123f205bfd4838` |
| Avatar tier first-confirm | `19aa819fb` | `303bc920c` | `evidence/shop-avatar-tier-confirm-01/REVIEW.md` | `38ecaabf2bd4896ba5c1d5477ab6256fa0fef13a01d71df698b4218699c01ba1` |
| Ops retention (pre_migration rollback pool) | `40553fdcc` | `fa8b1bfac` | `evidence/ops-prod-disk-20261214/REVIEW.md` | `7e264df0d9fe6800c340a033cb5c36b82160e206fe48616a6451bdf513739941` |
| Combined visual evidence 349 | `574df719d` + evidence `15edcd8ef` | `2fecfc8a9` | `evidence/moderation-release-integration-349/REVIEW.md` | `1bf0b6b8400274fd9fc79bcc1799238688a863f743716dbb54bda9318433fb9c` |

Все пять review — APPROVED. Для visual evidence 349 обязательные scopes:
`Telegram: оформление модерации, цель бана и ограничения медиа`,
`Магазин и Mini App: расписание, недостижимый срок и оформление аватара`,
`Telegram: подтверждение и отмена оформления аватара и поручения`; B1 и B2
закрыты.

## Non-product lineage

Между deployed `1fa059a40` и `574df719d` кроме четырёх одобренных срезов
унаследованы только уже принятые не-продуктовые изменения repo-polish/docs
(`006af3e7d`, `8f225b3fd`, `a64edbec6`, `59f60e789`, `817b4d8bf`):
`AGENTS.md`, `README.md`, `SECURITY.md`, `.github/workflows/ci.yml`,
`.gitleaks.toml`, docs runbook/retention и запись owner-input плана.
`AGENTS.md` в этой задаче не изменялся. Runtime product delta — только 12
файлов четырёх срезов (`PRODUCT-DIFF.md`, `logs/source-equivalence.log`).

## Version / schema read

- `APP_VERSION`: runtime import и литерал `config/settings.py` = `2.58.349`.
- `plans/docs/param-registry-round1025.meta.md`: `2.58.349`.
- `tests/version_contract.py::assert_version_contract()` → OK.
- `services/prompt_registry.py`: `FACTORY_SET_SHA256_12 = "487057e586e7"`,
  `factory_set_fingerprint()` совпадает.
- Global migration head: **64** (`directive_event_content_v64`), число шагов 64.
- `SHOP_SCHEMA_VERSION == 55`.
- Raw output: `logs/identity-version-schema.log`.

## Environment

- Python: `/scratch/venvs/adminbot-sp/bin/python` 3.12.16.
- SQLite CLI: `/usr/bin/sqlite3` 3.40.1.
- Base-identical comparison выполнялся в read-only worktree
  `/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.348-20261214`
  (`1fa059a40`, 2.58.348).
- Production deploy/restart/push to master не выполнялись.
