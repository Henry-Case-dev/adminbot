# EPIC-LP-RELEASE-349-01 — release candidate 2.58.349

Собран в `/scratch/worktrees/b09e23f3a1543f6e/RELEASE-2.58.349-20261215`
на ветке `release/2.58.349-lp-fixes` из integration candidate `574df719d`
(evidence/review `15edcd8ef`/`2fecfc8a9`, branch start `2fecfc8a9`).
Deploy/restart/production и push в master не выполнялись; изменены только
release worktree (version bump + evidence) и коммиты release-ветки.

| | |
|---|---|
| Deployed 2.58.348 (rollback target) | `1fa059a40d4d141e78821edc6cba1ba034c58bac` |
| Integration candidate | `574df719dcb18626f828e258c708552105e5e026` (tree `43074a2a…`) |
| **Code candidate (version bump)** | **`a25d9d65b7eeb7425cb39aaff26e167e297f0245`** (tree `f8ae0567…`) |
| Branch | `release/2.58.349-lp-fixes` |
| APP_VERSION | `2.58.349` |
| Schema | global `PRAGMA user_version` **64** (без изменений), shop schema **55** |
| Rollback | code-only на `1fa059a40` (2.58.348) после CLEAN STOP; новых DDL нет |

Идентичность/refs — `IDENTITY.md`; состав ветки — `MERGES.md`; product diff
— `PRODUCT-DIFF.md`; тесты/команды/логи — `TESTS.md`; версия/схема/откат/
post-deploy — `VERSION-SCHEMA.md`; визуальное evidence — `VISUAL.md` +
`visual-evidence.sha256`; контрольные суммы пакета — `SHA256SUMS`; сырые
логи этой сборки — `logs/`.

## Что входит в 2.58.349

Одобренные срезы уже интегрированы в `574df719d`:

1. **Media-scope** `9b25333a9` + `ae9d681db` (REVIEW APPROVED) — granular
   `media_restrict` subset сохраняется в intent/preview/опрос/результат;
   снимок прав при накоплении объединяется по полям (независимое admin-
   ограничение не снимается); generic `media_allow` возвращает только
   origin-owned поля; prompt seals intent-10/edit-06 и
   `FACTORY_SET_SHA256_12 487057e586e7`.
2. **Numeric-target continuation** `47c75fefd` (REVIEW APPROVED) — обычный
   числовой ID цели продолжает checkout выбранной цели.
3. **Avatar tier first-confirm** `19aa819fb` (REVIEW APPROVED) — resolved
   offer tier/term сохраняются до отрисовки и входят в confirmation
   fingerprint; stale price/tier/term отклоняются.
4. **Ops retention fix** `40553fdcc` (REVIEW APPROVED) — `pre_migration_*.db`
   пишется в канонический `backups/`, входит в общий deploy rollback pool
   keep=2 и ротируется сразу после создания; sidecars удаляются с копией.
5. **Visual evidence 349** `15edcd8ef` / review `2fecfc8a9` (APPROVED) — все
   3 scopes одобрены, B1/B2 закрыты; release tree сохраняет byte-identical
   runtime source относительно `574df719d`.

Поверх интеграции — release bump `a25d9d65b`: `config/settings.py`,
`plans/docs/param-registry-round1025.meta.md`, `README.md`, `CHANGELOG.md`.
Новых DDL/миграций нет. Несвязанного product delta относительно deployed
`1fa059a40` нет (только 12 файлов четырёх срезов; docs/CI/repo-polish —
наследованные не-продуктовые изменения, `AGENTS.md` этой задачей не менялся).

## Проверки (candidate `a25d9d65b`)

| Набор | Результат | Примечание |
|---|---|---|
| `assert_version_contract()` + schema/import/compileall | **OK** | `2.58.349`, schema 64/55, `487057e586e7`, compileall exit 0 |
| Prompt seals (`evol018` + referenced keys) | **13 passed** | `logs/prompt-seals.log` |
| Targeted combined batch (10 файлов 4 срезов) | **293 passed / 1 failed** | падение env: `sqlite3` установлен; base-identical (`logs/base-memory-backup-env.log`) |
| Broad moderation (`test_moderation_*.py` + intent/intake) | **640 passed / 5 failed** | те же 5 node ID на base `1fa059a40` (`logs/base-moderation-5-failures.log`) |
| Broader shop/media acceptance seam | **733 passed / 1 skipped** | `logs/shop-media-suites.log` |
| Disk retention extra | **77 passed** | `logs/disk-retention-extra.log` |
| Version/registry/callers + q07 | **85 passed / 9 failed** | те же 9 registry-падений и `gen --check` на base (`logs/base-*.log`) |
| `test_soul1_registry_completeness.py` | **11 passed / 1 failed** | тот же pointer-drift на base (`logs/base-soul1-*.log`) |

Candidate-only падений нет. Тесты не ослаблены: добавлено 1725 строк
регрессий, изменённые ожидания усилены до фактического subset-scope.

## Migration / rollback / post-deploy

Новых DDL нет (global 64, shop 55). Rollback target — `1fa059a40`
(2.58.348), code-only после quiesce, без down-migration. Retention fix
меняет только lifecycle будущих `pre_migration_*.db` (канонический
`backups/`, общий keep=2, немедленный prune, sidecars). Обязательные
post-deploy проверки (не выполнялись здесь): deployed ref/version
`2.58.349`, `systemd active/NRestarts`, `/healthz`/`/api/health`, web health,
SQLite `user_version 64`/`quick_check` и shop55, PostgreSQL integrity,
`manage.py disk audit` + `manage.py disk cleanup --apply`, сохранность
активных обязательств/возвратов/backup-set; после отката на 2.58.348
учитывать возврат старого поведения migration backup. Детали —
`VERSION-SCHEMA.md`.

## Known gaps / limitations

- Реальный Telegram, Stars, официальный клиент и live LLM в этом релизе не
  проверялись; визуальные доказательства — локальные реконструкции/Playwright/
  Browser Use и виртуальный Telegram-транспорт (честные limites в
  `evidence/moderation-release-integration-349/RESULT.md`).
- Исправление отображения цен/тарифов (`SHOP-PRICE-DISPLAY-349-01`, owner
  amendment 2026-12-14) намеренно не входит в этот релиз и отслеживается
  отдельно.
- Критический фикс конфликта группового оформления личности (owner input
  2026-12-15) намеренно не входит в этот релиз (активная отдельная работа);
  в кандидат не добавлялся.
- Base-identical падения, перечисленные в `TESTS.md` (5 moderation, 9
  registry, 1 soul1 pointer, 1 env sqlite3 + stale `gen --check`), не
  исправлялись как не относящиеся к этому релизу.
- Production deployment, рестарт и независимая приёмка этой сборки не
  выполнялись; наличие версии в ветке не означает развёртывание.
