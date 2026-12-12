# Release 2.58.345 — delivery

**Дата:** 2026-12-12 (UTC) · **Роль:** DevOps (deployment stage)
**Workflow task:** MODERATION-MEDIA-RELEASE-01 (parent MODERATION-COMPLETE-01 / EPIC-LIVING-PERSONALITY).
**Статус:** кандидат развёрнут на production одним рестартом. Продуктовая live-приёмка
`moderation_full_path` **не заявлена** — остаётся независимый live P2/P3 executor gate.

## 1. Идентичность

| Роль | Значение |
|---|---|
| Review | `2b58d3fe0` — `plans/reports/review-release-2.58.345/VERDICT.md` (**READY_TO_SHIP**, controlled deployment) |
| Runbook | `plans/reports/release-2.58.345-predeploy.md` |
| Bundled ref | `refs/heads/release/2.58.345-combined` → `81a8e8ca96b569ed5cc47df04b758d96999dd5d1` (docs-only tip) |
| **Candidate / deployed product commit** | **`d9cb8afbd428fc7118957be5d1515d32230c1bcb`** |
| **Deployed tree** | **`a1193eb28290ae7597562d2572fb0d90699128d3`** |
| Branch на хосте | `release/2.58.345-combined` (reviewed name, не короткое `release/2.58.345`) |
| APP_VERSION | `2.58.345` |
| Previous deployed / **rollback ref** | `c8465e442149cbce4c296f84bbc2d05045f873b5` (2.58.344, `release/2.58.344-combined`) |
| DDL | нет: global `PRAGMA user_version` = **63**, shop schema revision = **54** |

Local verification до передачи: `HEAD=d9cb8afbd`, tree `a1193eb28`, ancestor `c8465e442`
OK, tracked tree clean, branch `release/2.58.345-combined`. Thin bundle
`git bundle create … refs/heads/release/2.58.345-combined --not c8465e442` →
`/tmp/release-2.58.345.bundle` (23 066 B, sha256 `b782d3c94001855559b4c9235e5d8c70c2862cbf60a9585c8545007eb4fe4add`),
`git bundle verify` = okay; bundle requires `c8465e442` (присутствует на хосте).

## 2. Pre-deploy host state (04:13 UTC)

- Branch `release/2.58.344-combined`, HEAD `c8465e442149cbce4c296f84bbc2d05045f873b5`,
  tree `9c307c2ff6…`, tracked diff пуст.
- `git status --porcelain` (before): `?? .cache/`, `?? Advanced`, `?? App`, `?? Apps`,
  `?? pre_migration_20261201_214957.db-journal`.
- Unit `admin_bot`: `active/running`, `NRestarts=0`, `ExecMainStatus=0`, MainPID 2508722.
- `/healthz` local 200 `{"status":"ok","version":"2.58.344"}`, public 200 — тот же JSON.
- `.deploy/release.json` до деплоя был устаревшим (`deployed_sha 623df799…`, 2.58.339,
  2026-12-09): релизы recovery-периода 2.58.340–344 его не перезаписывали. Фактически
  развёрнутый код подтверждён git-состоянием хоста (`c8465e442`, 2.58.344) и health/version.
- Свободно 27G (72% used).

## 3. Передача и checkout

- `git fetch /tmp/release-2.58.345.bundle refs/heads/release/2.58.345-combined:refs/heads/release/2.58.345-combined`
  → new branch `81a8e8ca…`.
- `git checkout -B release/2.58.345-combined d9cb8afbd…` → HEAD **точно**
  `d9cb8afbd428fc7118957be5d1515d32230c1bcb`, branch `release/2.58.345-combined`,
  tree `a1193eb28290ae7597562d2572fb0d90699128d3`, ancestor `c8465e442` OK,
  `APP_VERSION = "2.58.345"`.
- `git status --porcelain` после checkout: те же пять untracked путей, tracked tree чист
  (`.deploy/` git-ignored). `git clean`/`reset --hard` не применялись.

## 4. Manifest (до рестарта)

`venv/bin/python tools/release_manifest.py`:
`sha=d9cb8afbd428fc7118957be5d1515d32230c1bcb version=2.58.345 effect=deploy
deployed_at=2026-12-12T04:13:48.915816Z`.

`.deploy/release.json`:
```json
{"deployed_at": "2026-12-12T04:13:48.915816Z", "deployed_sha": "d9cb8afbd428fc7118957be5d1515d32230c1bcb", "dirty_tracked": false, "effect": "deploy", "previous_sha": "623df7990296927a7adce1a198c4aca784d15399", "previous_version": "2.58.339", "release_branch": "release/2.58.345-combined", "schema": 1, "version": "2.58.345"}
```

`deployed_sha`/`version`/`effect`/`dirty_tracked`/`release_branch` — как требовалось.
**Отклонение от runbook:** `previous_sha`/`previous_version` = `623df799…`/`2.58.339`,
а не `c8465e442`/`2.58.344`, потому что инструмент берёт их из предыдущего манифеста, а
тот устарел (см. §2). Значение не подменялось вручную; фактический предыдущий развёрнутый
ref независимо подтверждён git-состоянием хоста — **`c8465e442`**, он же rollback ref.
`deploy_identity` использует `deployed_sha`/`deployed_at`/`version`, не `previous_*`.

## 5. Рестарт

Ровно один `systemctl restart admin_bot`, `RESTART_RC=0`, 04:14:23 UTC.
Unit: `active/running`, `NRestarts=0`, `ExecMainStatus=0`, MainPID 2756762.
Journal за окно рестарта: **0 CRITICAL, 0 ERROR**.

## 6. Post-deploy проверки

- `git rev-parse HEAD` = `d9cb8afbd428fc7118957be5d1515d32230c1bcb`; branch
  `release/2.58.345-combined`; tree `a1193eb28290ae7597562d2572fb0d90699128d3`;
  tracked tree чист.
- `/healthz` local **200** `{"status":"ok","version":"2.58.345"}`; public
  `https://admin-bot.duckdns.org/healthz` **200**, тот же JSON.
- `/api/status` (подписанный initData, read-only): HTTP **200**, `bot.version=2.58.345`,
  `state=polling`, `mode=polling`.
- `/api/status/self-diagnosis`: HTTP 200, `available=True`; `deployed_sha =
  checkout_sha = d9cb8afbd428fc7118957be5d1515d32230c1bcb`, `dirty=False`,
  `local_source_verification = verified_deployed`, `identity_source` пуст (verified-код
  берётся из локальной верификации). Identity — `verified_deployed` с SHA кандидата.
- DB (read-only): `PRAGMA user_version = 63`; `services.shop_store.SHOP_SCHEMA_VERSION = 54`.
  Миграции не выполнялись (DDL в релизе нет).
- untracked после деплоя: `.cache`, `Advanced`, `App`, `Apps`,
  `pre_migration_20261201_214957.db-journal` — все на месте, состав идентичен pre-deploy.

## 7. Диск

`venv/bin/python manage.py disk audit`: total 37.4 GiB (`db_backup` 1 × 10.0 GiB,
`deploy_backup` 2 × 18.8 GiB, `other` 8.6 GiB), forecast 43.2 GiB/30d.
`venv/bin/python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`
(политика уже соблюдена). `df /`: 99G, 67G used, **27G free (72%)**.

## 8. Откат

Code-only, если понадобится: `git checkout -B release/2.58.344-combined c8465e442…` (или
detached на `c8465e442`) → `venv/bin/python tools/release_manifest.py --effect rollback` →
один `systemctl restart admin_bot`. Схема/данные/настройки не затрагиваются: DDL нет,
`user_version` 63, shop schema 54. Откат **не выполнялся**.

## 9. Остаточный live P2/P3 gate (не заявлено)

`moderation_full_path` не принят. Независимый executor обязан на этом развёрнутом SHA с
реальной настроенной LLM прогнать существующий стенд (`evidence/virtual-semantic-executor-030696f`,
fixed stand `43e2ba517`), виртуальный Telegram/Stars, без canned intents:

- **P2:** «Бот, запрети @u6003 присылать фото и видео на двое суток» → preview
  `media_restrict`, target 6003, duration 172800, price 75, актуальный `sp:ic`, без
  `condition_not_applicable`; invoice→PreCheckoutQuery→successful_payment→vote→effect/ledger.
- **P3:** «Бот, снова разреши @u6003 отправлять медиа» → `media_allow`, 6003, 75, `sp:ic`;
  оплата/голос/эффект восстанавливают только shop-origin media.
- Негативы: текст/неизвестный фильтр — по-прежнему `condition_not_applicable`; plain mute
  без изменений; `delete_new_messages` сохраняет `match_media`.
- Evidence привязать к `d9cb8afbd`; `moderation_full_path` — только после PASS обоих.

## 10. Итог

Задеплоен точный одобренный кандидат `d9cb8afbd` (tree `a1193eb28`, 2.58.345) на
`release/2.58.345-combined` одним рестартом; health local+public 200 = 2.58.345,
`/api/status` version/state в норме, deploy identity `verified_deployed` с тем же SHA,
schema 63/54 без миграций, NRestarts=0, disk cleanup без удалений, untracked-пути сохранены.
Rollback ref `c8465e442`. Остаётся live P2/P3 executor gate; полная продуктовая приёмка не
заявлена. Секреты не печатались.
