# Release 2.58.288 — delivery (production, AR-C3 media produce/deliver)

Дата: 2026-12-01, окно 06:58–07:06 UTC. Хост `192.255.209.205`, каталог `/var/www/admin_bot`,
unit `admin_bot` (`User=adminbot`, `ExecStart=/var/www/admin_bot/venv/bin/python /var/www/admin_bot/bot.py`),
публичный вход `https://admin-bot.duckdns.org`. Роль: DevOps.

**Статус: `DEPLOYED_PREFLIGHT_OK / E2E_PENDING`.** Код 2.58.288 развёрнут и здоров; обязательный
реальный Telegram generate+edit E2E в «Тестовой» **не выполнялся** (по указанию координатора —
отдельный прогон) и до его прохождения релиз **не считается завершённым**.

Telegram-сообщения не отправлялись, платных LLM/Image-вызовов не было; все продуктовые пробы read-only.

## 1. Идентичность

| Поле | Значение |
| --- | --- |
| Candidate / deployed HEAD | `e10582249745b68bb218c40dbb0fe3cd067a977d` |
| Candidate tree | `f5d41fb8f39550e96758e8260c8f3e74f2088ecb` |
| Product tip | `36c3cc82b2e8f08a4709b38c4574272ebf3d9c29`, tree `459d5a2d5f917656313a8f19d0bdd464c2a9eebb` (совпал на проде) |
| Base / предшествующий production | `3eb6a86d00307c8480b5414d2be1fff2db2ca1fe` (2.58.287, tree `0ae036ffe06c934ceefac4e74ab798ea87ca1d03`) |
| Review | `plans/reports/release-2.58.288-delta-review-r1.md`, commit `28b7af6052b125eb64e9a0cc405f3666ca4fd97b`, SHA-256 **`19dfc5a2638f73a6283e288c559db74d20436807b785ee955c749a98c1b945d0`** (26 486 B, пересчитан на месте — совпадает с reference) — **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.288` = `e10582249…`; push **без** `--force` (новая ветка); `git ls-remote origin` вернул ровно этот SHA |
| Deploy | `git fetch origin refs/heads/release/2.58.288` → `FETCH_HEAD == candidate` → `merge-base --is-ancestor` OK → `git merge --ff-only` → **13 files changed, +1852/−250** → `systemctl restart admin_bot` (07:01:04Z) |
| Prod после выкладки | `HEAD=e10582249…`, `tree=f5d41fb8f…`, `git status` — только `?? .cache/` |

`git diff --check 3eb6a86d0 HEAD` — **EXIT 0**. Состав ровно 13 путей (7 AR-C3 + 5 version-only +
отчёт сборки), совпадает с review.

Guard-пути в diff: `prompts/` **0**, `media/` **0**, `migrations/` **0**, `requirements*`/`pyproject` **0**,
`web/` **0**, `.env` **0**. `config/settings.py` — **1/1** строка; обратная замена `2.58.288 → 2.58.287`
даёт blob, побайтово равный base (`REVERSE_EQ_YES`) ⇒ правка строго version-only.
`.env` sha256 (16) `a490fc0c814143a7` — без изменений до/после; `.cache/` остаётся единственным untracked.

## 2. Preflight F4 — каталог артефактов (обязательное условие, выполнено)

До деплоя: `var/` — `drwx------ adminbot:adminbot`, writable; **`var/image_artifacts` отсутствовал**
(`art_missing_or_not_writable`), `IMAGE_ARTIFACT_DIR`/`IMAGE_ARTIFACT_KEEP` в `.env` не заданы.

Выполнено (без изменений продуктового кода):

```
install -d -o adminbot -g adminbot -m 0750 /var/www/admin_bot/var/image_artifacts
```

Факт после: `drwxr-x--- adminbot:adminbot`, реальная запись от `adminbot` — `write_ok` + `removed_ok`
(тестовый файл создан и удалён в том же сеансе), файлов в каталоге **0**.

Runtime-значения (venv python под `adminbot`, развёрнутое дерево):

| Проверка | Значение |
| --- | --- |
| `artifact_dir()` | `/var/www/admin_bot/var/image_artifacts` (существует, writable) |
| `_artifact_keep()` | **500** (default, override отсутствует) |
| свободное место | **40G** на `/` — 500 артефактов укладываются с большим запасом |
| `IMAGE_ARTIFACT_DIR` effective | не задан ⇒ repo-локальный `var/image_artifacts` (не общий каталог) |

## 3. Health, версия, unit, журнал

```
/healthz local   = {"status":"ok","version":"2.58.288"}  code=200   (07:01:1xZ)
/healthz public  = {"status":"ok","version":"2.58.288"}  code=200   (07:01:1xZ)
/healthz local   = 200 / 2.58.288                                   (07:05:08Z)
/healthz public  = 200 / 2.58.288                                   (07:05:08Z)
/healthz local   = 200 / 2.58.288                                   (07:05:51Z)
/healthz public  = 200 / 2.58.288                                   (07:05:51Z)
/api/health local = 200
runtime APP_VERSION = 2.58.288 (venv python, файл и рантайм совпадают)
unit: active, MainPID=2492685, NRestarts=0, ExecMainStartTimestamp=2026-12-01 07:01:04 UTC
```

Журнал `journalctl -u admin_bot --since 07:01:04Z`: **514 строк**, `traceback`/**0**, ` ERROR `/ **0**,
` 500 `/ **0**, `ImportError`/**0**, `AttributeError`/**0**, ошибок `image_generation`/`artifact`/**0**.
Стартовый блок — только инициализация: betterstack attach, local-bot-api (`mode=local source=session`),
`pg_db` pool + DDL ok + seed roles/admins/settings, `config_cache` (settings=563), `LISTEN chat_params_updated`,
`prompt_release` (release=evol-016-cutover, **changed=0/retired=0**), config/budget/llm-guard миграции — **no-op**.
LLM/сетевых/Image-вызовов при старте нет (6 keyword-совпадений — pre-existing строки инициализации и
`[random_source] startup` status, присутствующая и на предыдущей загрузке).

База сравнения (3 ч до деплоя): 13 525 строк, 5 `Traceback`, 6 `ERROR`, 0 × ` 500 ` — всё **pre-existing**,
ни одна из этих записей не попала в окно после рестарта и релизу не приписана.

## 4. Схема и данные (миграций нет)

| Метрика | До | После |
| --- | --- | --- |
| `PRAGMA user_version` | 51 | **51** |
| таблиц | 134 | **134** |
| `mca_topics` | 351 | **351** |
| `mca_topic_links` | 590 | **590** |
| `mca_media_assets` | 18 270 | 18 276 (живой трафик за окно) |
| `mca_bot_outputs` | 2 138 | **2 138** (новых строк нет, latest `output_id=2138`) |

`mca_bot_outputs` присутствует и содержит ожидаемые колонки (`content_ref`, `output_kind`,
`delivery_status`, `source_feature`, `tg_message_id`). Строк по тестовому чату `-1005778012842`: **0**
(E2E ещё не выполнялся). Полных копий БД деплой не создавал.

## 5. Media preflight (read-only, без платной генерации)

| Проверка | Результат |
| --- | --- |
| `MCA_BOT_OUTPUT_LEDGER_ENABLED` effective | **True** (`bot_output_ledger.ledger_enabled()`) |
| канон инструментов | **19**, порядок не изменился |
| `edit_image` позиция | **15** |
| `edit_image` required | `["prompt"]` (только prompt) |
| `edit_image` properties | `prompt,references,target` — **`references` опционален** (array, MessageRefs для альбомов/доп. изображений) |
| артефакт-каталог | существует, `0750 adminbot:adminbot`, реально writable, 0 файлов, keep=500 |
| ledger-таблица | `mca_bot_outputs` присутствует, 2 138 строк |
| PostgreSQL `image_reservation` (фактическое имя — единственное число) | 14 строк: `committed/delivery_failed=false` **11**, `committed/delivery_failed=true` **3**, `reserved` **0** — baseline для будущего E2E (review §6.2(e) называет таблицу `image_reservations` — это опечатка, таблица `image_reservation`) |
| startup LLM/network | нет (см. §3) |
| генерация/отправка | **не выполнялись** (платных вызовов 0, Telegram-сообщений 0) |

## 6. Диск и гигиена production

- `/` 99G: занято **54G (58%)**, свободно **40G** — до и после.
- `manage.py disk audit` (read-only): `total_bytes=19.5 GiB`; `db_backup` 1 (6.9 GiB —
  `local_database_20261201.db`), `deploy_backup` **2** (12.7 GiB, `predeploy-258257/258258`) — пул уже
  на `keep=2`; forecast 1.39 GB/день (30d ≈ 38.7 GiB).
- `manage.py disk cleanup` (dry-run): `candidates=0`; `--apply`: `deleted=0, skipped=0, errors=0`.
- Временные файлы DevOps (`/tmp/a288_*.py|sh|txt`) удалены в тех же сеансах; `ls /tmp | grep a288` → пусто.

## 7. Откат (готов, не выполнялся)

Изменений схемы, данных, промптов и `media/` нет — откат **code-only**:

```
cd /var/www/admin_bot
git reset --hard 3eb6a86d00307c8480b5414d2be1fff2db2ca1fe   # 2.58.287
systemctl restart admin_bot
```

После отката проверить `/healthz` (`2.58.287`), `systemctl is-active admin_bot`, `PRAGMA user_version`
(остаётся 51), `mca_topics`/`mca_topic_links` (351/590). Бэкап БД для отката не требуется.
Созданный пустой `var/image_artifacts` старому коду не мешает; возможные артефакты и ledger-строки
после E2E безвредны (старый код читает их только как ledger-строки).

## 8. Честные ограничения

- **Обязательный E2E не выполнен**: реальный Telegram generate + reply-to-photo edit в «Тестовой»
  (`chat.id = -1005778012842`) — отдельный прогон. Релиз **не завершён** до его прохождения
  (pass criteria review §6.2 a–f, включая `artifact:<asset_id>` в ledger и совпадение `sha256` файла
  с `mca_media_assets.content_hash`).
- Платных вызовов провайдера не было намеренно: preflight доказывает готовность конфигурации/каталога,
  но не продуктовый путь доставки.
- F3 (vision-backfill подхватывает artifact-строки) — postdeploy-наблюдение, на проде не запускалось.
- `.deploy/release.json` не переписывался (pre-existing манифест); identity доказана напрямую:
  HEAD+tree, runtime `APP_VERSION`, `/healthz` локально и публично ×3, неизменная схема.
- Полный `pytest tests` на проде не прогонялся (как и в предыдущих механических сборках); наборы
  review пройдены в worktree до деплоя.

## 9. Итог

Release **2.58.288** (`e10582249…`, tree `f5d41fb8f…`) развёрнут на production из опубликованного ref
`release/2.58.288` fast-forward'ом; прод работает на этом SHA, `/healthz` = `2.58.288` локально и
публично (пробы 07:01Z / 07:05:08Z / 07:05:51Z), unit active/`NRestarts=0`, схема 51/134 и счётчики
данных не изменились, журнал без новых ошибок/500/traceback, обязательный preflight F4 выполнен
(каталог артефактов создан, реально writable, keep=500, 40G свободно), канон 19 с опциональным
`references`, ledger-таблица и её baseline зафиксированы, диск в норме, откат — code-only.

**`DEPLOYED_PREFLIGHT_OK / E2E_PENDING`** — завершение релиза требует реального generate+edit E2E.
