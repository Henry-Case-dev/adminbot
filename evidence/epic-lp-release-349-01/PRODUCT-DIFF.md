# Product diff map — `1fa059a40` (deployed 2.58.348) → `a25d9d65b` (2.58.349)

## Approved product slices (12 runtime files)

| Slice | Commits | Product files |
|---|---|---|
| Media-scope semantics + admin snapshot merge | `9b25333a9`, `ae9d681db` | `services/shop_moderation_intent.py`, `services/shop_moderation_intake.py`, `services/direct_l1.py`, `services/managed_directives.py`, `services/prompt_registry.py`, `services/shop_vote_effects.py`, `services/shop_vote_lifecycle.py`, `web/api/shop.py` |
| Numeric target continuation | `47c75fefd` | `handlers/shop_panel.py`, `services/shop_moderation_intake.py` |
| Tiered avatar first-confirm | `19aa819fb` | `handlers/shop_panel.py`, `services/shop_panel.py` |
| Ops retention lifecycle | `40553fdcc` | `services/disk_retention.py`, `services/memory_backup.py` (+ docs `docs/deploy-disk-retention-t4506.md`, `docs/runbook-disk-retention.md`) |

`git diff --name-only 1fa059a40..574df719d -- handlers services web` — ровно
эти 12 файлов; release candidate `a25d9d65b` сохраняет каждый из них
byte-идентичным `574df719d` (blob и sha256 в
`logs/source-equivalence.log`).

## Tests

9 test-файлов изменены/добавлены (`+1725/-24` строк):

- новые: `tests/test_moderation_media_scope_01.py`,
  `tests/test_moderation_numeric_target_plain_2026_12_14.py`,
  `tests/test_shop_avatar_tier_confirm_01.py`,
  `tests/test_moderation_admin_rights_01.py`;
- дополнены: `tests/test_moderation_media_condition_01.py`,
  `tests/test_moderation_media_allow_filter_01.py`,
  `tests/test_moderation_open_checkout_context_01.py`,
  `tests/test_disk_retention_deploy_backups.py`, `tests/test_memory_backup.py`.

Ослабления тестов нет: изменённые ожидания в media-condition/allow/open-
checkout усилены до фактического subset-scope (`match_media=photo,video`,
«запретить только фото и видео»); удалённое из старого allow-теста ожидание
`pre_migration` заменено отдельными тестами членства в deploy-pool keep=2 и
удаления sidecar. Остальные diff-строки — новые регрессии и документация
контрактов.

## Non-product inherited lineage

Между `1fa059a40` и `2fecfc8a9` унаследованы принятые repo-polish/docs
коммиты (`006af3e7d`, `8f225b3fd`, `a64edbec6`, `59f60e789`, `817b4d8bf`):
`AGENTS.md`, `README.md`, `SECURITY.md`, `.github/workflows/ci.yml`,
`.gitleaks.toml`, docs и owner-input. `AGENTS.md` в этой задаче не менялся.
Это не runtime product delta; отдельных изменений продукта сверх четырёх
срезов нет.

## Release bump (this task)

- `config/settings.py` — `APP_VERSION = "2.58.349"` + release note.
- `plans/docs/param-registry-round1025.meta.md` — `APP_VERSION: 2.58.349`.
- `README.md` — текущая версия `2.58.349` (15.12.2026).
- `CHANGELOG.md` — краткая запись 2.58.349.
- `evidence/epic-lp-release-349-01/**` — этот пакет.

## Schema / migration

Новых DDL/migration нет: `services/database.py` и `services/shop_store.py` не
изменялись; `PRAGMA user_version` остаётся **64**, shop schema — **55**.
Версию/схему подтверждает `logs/identity-version-schema.log`.

## Safety checks

- `git diff --check 1fa059a40..a25d9d65b -- . ':!evidence'` → exit 0.
- Новых бинарных runtime-ассетов, секретов, DB/ключей в diff нет.
- Visual evidence package `evidence/moderation-release-integration-349`
  проверен `sha256sum -c SHA256SUMS`: 205/205 OK
  (`logs/visual-evidence-checksums.log`, `visual-evidence.sha256`).
