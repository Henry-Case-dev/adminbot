# Deploy 2.58.216 — evidence (2026-11-18)

**Релиз:** VOICE-TRANSCRIPTION-RECOVERY-01, ветка `release/p0-2.58.216`.
**Независимое ревью дельты:** Approved for deploy, `plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/delta-review-r1.md` (master `2b808b467`).
**Статус:** deploy выполнен; ниже — только фактически наблюдённое. VERIFIED не объявляется.

## 1. Identity

| Поле | Факт |
|---|---|
| Pre-deploy | HEAD `f20645f13bbd742aae380596dd9ead52b5888a84`, branch `release/p0-2.58.215`, dirty 0, `2.58.215` |
| Deployed SHA (`git rev-parse HEAD`) | `5046090c7c3a9cdc59a37a0082a5effbdda9f1c7` |
| Branch | `release/p0-2.58.216` (создана из `origin/release/p0-2.58.216`) |
| Product tree | `git diff --quiet faa2125c7 HEAD -- . ':(exclude)plans'` → rc=0 (равно content tip) |
| Версия | `APP_VERSION = "2.58.216"` (единственное вхождение) |
| Checkout dirty | 0 (tracked+untracked) |
| Rollback | `f20645f13…` (2.58.215) |
| Схема | `user_version=47`, 130 таблиц, DDL 0, `slot_claims` присутствует |

`.deploy/release.json` (записан штатным `tools/release_manifest.py` **до** рестарта, deployer `devops-258216`):

```json
{"version": "2.58.216", "deployed_sha": "5046090c7c3a9cdc59a37a0082a5effbdda9f1c7",
 "previous_sha": "f20645f13bbd742aae380596dd9ead52b5888a84", "previous_version": "2.58.215",
 "release_branch": "release/p0-2.58.216", "effect": "deploy", "dirty_tracked": false,
 "deployed_at": "2026-11-18T08:39:15.621537Z", "schema": 1}
```

## 2. Сервис, health, schema, identity

| Проверка | Факт |
|---|---|
| unit | `active`, `NRestarts=0`, MainPID 1972984, ActiveEnter `2026-11-18 08:39:17Z` |
| `/healthz` local | 200 `{"status":"ok","version":"2.58.216"}` |
| `/healthz` public | 200 `{"status":"ok","version":"2.58.216"}` |
| schema | `user_version=47`, 130 таблиц, миграций не выполнялось |
| identity | `verified_deployed`, deployed=checkout=`5046090c7`, dirty=False, runtime/manifest `2.58.216` consistent |

**Журнал с рестарта.** На 08:39:23Z: 196 строк, 0 `ERROR/CRITICAL`, 0 `Traceback`, 1 WARNING (известный
`summary_memory` embedding `superseded` → FTS-only). На 08:46:36Z: 493 строки, 2 строки с `ERROR`,
0 `Traceback`, 2 WARNING. Обе ERROR-строки — `services.anticliche_worker` (08:44:21Z):
`pipeline_step component=anticliche step=fetch status=error reason=sources_unavailable problems=0`
и `step=refresh status=fetch_error reason=wikipedia count=0`, next_run 2026-11-25. Это внешний источник
Wikipedia в компоненте, который 2.58.216 не меняет; traceback нет, рестарт-лупа нет. Второй WARNING —
`[anticliche] no usable source`. Честно: **journal ERROR = 2, не 0**; к релизу не отнесены.

## 3. Backup

| Поле | Значение |
|---|---|
| Файл | `backups/predeploy-258216-20261118T083534Z.db` |
| Размер | 4 122 746 880 B |
| sha256 | `5812c1adafe918f2a7d00a654e10ee2b6a330613d898e772ef208de55edd281d` |
| integrity_check | `ok` |
| quick_check | `ok` |
| user_version / tables | 47 / 130 |
| Метод | `sqlite3.Connection.backup` (CLI `sqlite3` на хосте отсутствует), консистентный снимок при живом приложении |
| Предыдущий | `predeploy-258215-20261118T044953Z.db` не перезаписан |

Свободно до копии: 65 GB (99 GB том, 29 GB занято). WAL DB на момент копии ≈ 13 MB.

## 4. Сохранность настроек и per-chat слоя (read-only PG/SQLite)

| Объект | Значение после deploy | Последняя запись |
|---|---|---|
| `bot_settings` | 548 строк, md5 `0177e53cfa40cec51483ea54c5247c08` | `max(updated_at)=2026-11-18 07:40:08Z` |
| `chat_profiles` | 3 строки, md5 `836d3d241ca93dc9e7b39337302979a5` | `2026-11-17 12:01:23Z` |
| `prompt_revisions` | 192, retired 0, md5 `7439cb3349c313e177401d7f99bc3e5b` | `max(created_at)=2026-11-17 10:20:58Z` |
| `prompt_activations` | 190, max id 2946, md5 `764ac909ee19e1b2768034fe095d3c45` | `2026-11-17 10:20:58Z` |
| Per-chat override `voice/download` | ни в одном из 3 профилей ключей нет → наследуется GLOBAL | — |
| `models.llm_timeout` / `models.llm_total_budget` | `180.0` / `360.0` | 2026-11-16 |
| `flags.enable_voice_transcription` / `flags.download_enabled` | `true` / `true` | 2026-08-29 |

Все `max(updated_at|created_at)` **старше старта деплоя** (08:35:33Z): записей в эти таблицы в окне
деплоя не было. Счётчики совпадают с последней верифицированной точкой (2.58.205: `bot_settings` 548,
`chat_profiles` 3). **Честная граница:** pre-deploy PG-дайджест снять не удалось (ошибка пути импорта в
моём скрипте, не в продукте), поэтому pre==post доказано косвенно: отсутствие записей в окне +
совпадение счётчиков + DDL 0/без seed/без записи настроек релизом. SQLite-часть (`user_version`,
130 таблиц, `slot_claims`) проверена до и после — без изменений.

## 5. Effective Bot API / транспорт

- Journal: `[bot-api] mode=local source=session`; `mode mismatch` — 0 строк.
- `TELEGRAM_LOCAL=1` в `.env`; функциональный `flags.download_enabled=true` отдельно.
- Host-каталог файлов локального Bot API существует; фактическая запись от uid 101 в каталоге
  token-подкаталога (`mktemp` + `rm`) — **ok** (не `test -w`).
- Replay-снимок effective: `bot_api_mode={mode: local, session: true, infra: true, mismatch: false}`,
  `files_dir_readable=true`, `cloud_fallback=true`, config source `pg:548`.

## 6. Replay трёх сохранённых объектов (production DB, без отправок)

Запуск — документированным способом: `git archive HEAD` в `/tmp/voice-replay.*`, `replay_runner.py`
рядом с `.env`, `REPLAY_DB_PATH=/var/www/admin_bot/local_database.db`, `TELEGRAM_API_FILES_DIR`
абсолютный, `REPLAY_PASSES=2`, 900 s timeout. rc=0, `ok=true`, `errors=[]`.

| Объект | Journal candidates / identity | Размер | Путь | ASR | Статус / revision |
|---|---|---|---|---|---|
| voice personal 235 | 6 / score 12, unique `AgAD-a0A` | 128 770 B (совпал) | local `attempt=1` | 321 симв., sha8 `3dabcfb2` | `ready`, rev 1 |
| voice channel 1222542 | 3 / score 8, unique `AgADn64A` | 149 763 B (на 2 123 B меньше облачного — известное расхождение, идентичность по `file_unique_id`) | local `attempt=1` | 355 симв., sha8 `8dc011f1` | `ready`, rev 1 |
| video_note channel 1221599 | 1 / score 4, unique `AgADbqsA` | 3 283 115 B (совпал) | local `attempt=1` | 10 симв., sha8 `44cf15cd` | `ready`, rev 1 |

- Smoke до записи: 128 770 B, 321 симв., `transport.outcome=local_read`, `attempt=1`, 665 ms.
- Оба прохода: `status=ready`, `revision=1`, тексты те же; в журнале `repeat — memorize skipped
  (row already has transcript)`; `memory={calls:0, done:0, failed:0}`; `memory_events=[]`.
- Счётчики: `transcript_ready` 85 → 85, `pending` 9 → 9, `failed` 0, `unavailable` 0.
  `smart_messages` 2 093 008 → 2 093 009, `message_revisions` 111 527 → 111 528,
  `mca_media_analyses` 8 498 → 8 499 — это **живой входящий photo** (см. §9), не replay:
  pass2 не добавил ничего (after_pass1 == after_pass2), три целевые строки не изменились.
- Writer: блоки `<voice_transcripts>` содержат текст для всех трёх (717 / 730 / 377 симв.);
  `texts_in_block=true`.
- Guards: `telegram_send_attempts=0`, `temp_files_left=0`. `/tmp/voice-replay.*` после прогона = 0.

## 7. Stale pending (терминальность вместо вечного «идёт»)

9 строк `smart_messages.transcript_status='pending'`, возраст 16 203–45 819 s (lease
`limits.voice_transcript_stale_seconds`, default 3600; ключа в PG нет). Через продуктовую
`derive_transcript_state` все 9 → `unavailable` / `stale_pending`; «ещё pending в пределах lease» = 0.
Durable `failed`=0, `unavailable`=0 (derivation — чтение, не перезапись). Вечного transcribing нет.

## 8. Vision — 9 сохранённых asset'ов

До ре-драйва: 3 job `completed`, 6 `failed` (4 `deadline_exceeded`/`error_code=null`,
2 `vision_missing_source`/`invalid_file_id`), analyses ready **5/9**.

Ре-арм только retryable (существующий `TaskJobStore.set_next_retry`, без SQL-правок): 4 job
`deadline_exceeded` → `changed=true`; два `invalid_file_id` **не** ре-армились.

Через ~120 s: 7 job `completed` (из них 1 — `already_ready`, attempt 5/4), 2 `failed`.
Analyses ready **7/9**. Классы: `None/None`, `already_ready/None`, `vision_missing_source/invalid_file_id`;
`deadline_exceeded` больше не наблюдается. 4 ре-армленных job имели абсолютный `deadline_at`
2026-11-17 09:39–09:48 (давно истёк), но завершились за ~14 s (finished 08:51:42–08:51:46, attempt 5/4) —
абсолютный lifetime-deadline их повторно не снял. Механизм deadline (`limits.vision_job_lifetime_seconds`,
default 1800) релизом не менялся, поэтому «исправлено» не заявляется.

Остались терминальными (не ретраились, анализ не выдумывался): стикеры `08898876…`, `37bef817…` —
`vision_missing_source`/`invalid_file_id`, attempt 4/4.

## 9. Живой входящий трафик (наблюдение, не fabricated)

За окно наблюдения пришли реальные photo-сообщения группы (1222736 08:36:44Z, 1222739 08:46:16Z,
1222740 08:48:27Z, 1222741 08:51:56Z, 1222742 08:53:48Z); `mca_media_analyses` вырос на 5, ingest/analyze
живой. **Живой входящий voice/video_note Update в окне не наблюдался** — это остаётся фоновым
наблюдением после 2.58.216; replay — не Update, он этого не заменяет.

## 10. Планировщик (read-only `sch_reconcile.sql`, Q1/Q2/Q3)

| Метрика | Факт |
|---|---|
| Q1 | 50 fired-слотов |
| Q2 | `fired_slots=50`, `gaps_no_run=22`, `ok_one_run=28`, `dups_multi_run=0` |
| Q3 | 0 строк (auto-run без покрывающего слота нет) |
| Гэпы | все 22 — local dates 2026-11-06…2026-11-11 (UTC 2026-11-06 01:00…2026-11-11 07:00), т.е. исторические, ≥7 дней до деплоя |
| С 2026-11-11 12:00 local | каждый слот ровно 1 прогон; `multi_run_windows=0` |
| Слоты после рестарта | ещё не было: 00/06/12 local сегодня отработали до 08:39Z по одному прогону; следующий 18:00 local (13:00Z) |
| Journal misfire/lag WARN с рестарта | 0 |

Гэпы не приписаны релизу: 2.58.216 не меняет планировщик, новых гэпов после деплоя нет.

## 11. Диск и retention

- До cleanup: audit total 14.6 GiB; deploy-копий 3 (258216, 258215, 258214).
- `python manage.py disk cleanup --apply`: `deleted=1 bytes_freed=3834990592 (3.6 GiB) skipped=0 errors=0`
  — удалён `pre_deploy_258214…` (deploy pool keep=2).
- Остались: `predeploy-258216-20261118T083534Z.db` + `predeploy-258215-20261118T044953Z.db`
  (rollback-пара), daily `local_database_20261118.db` и `facts_20261118.txt` не тронуты.
- Живая БД: `local_database.db` 4 122 779 648 B, WAL 873 472 B, SHM 32 768 B, `quick_check(1)=ok`.
- Свободно после: 65 GB (31% занято), как до деплоя.

## 12. Откат

```bash
cd /var/www/admin_bot
git checkout f20645f13bbd742aae380596dd9ead52b5888a84
systemctl restart admin_bot
curl -s localhost:8000/healthz     # version=2.58.215
sqlite3 local_database.db 'PRAGMA user_version;'   # 47
```

DDL 0 → данные не откатываются; транскрипты/revision/журналы остаются; backup `predeploy-258216…`
сохранён для восстановления при необходимости.

## 13. Честные границы

- **Journal ERROR = 2**, обе — `anticliche_worker` (внешний Wikipedia-источник, компонент не менялся),
  traceback 0, рестарт-лупа нет; к релизу не отнесены.
- **PG pre-digest не снят до рестарта** (мой скрипт, не продукт). Сохранность доказана отсутствием
  записей в окне деплоя, совпадением счётчиков с последней верифицированной точкой и DDL 0/без seed;
  буквального pre==post по дайджесту нет.
- **Живой voice/video_note Update** не наблюдался (фоновое наблюдение); replay — не Update.
- **Vision 2/9** остаются `invalid_file_id` (терминальный класс, не ретраились); 7/9 ready.
- **Scheduler:** 22 гэпа исторические (06–11.11), после 11.11 12:00 — 28/28 по одному прогону; новых
  после рестарта нет (слотов ещё не было).
- **L1-вызов не выполнялся:** 2.58.216 не меняет L1/транспорт, в объём приёмки этого релиза не входит.
- Настройки/флаги/промпты/ключи/per-chat override/публикации не менялись; единственные записи —
  ре-арм 4 существующих Vision job через штатный `set_next_retry` и идемпотентный replay (no-op).

## 14. Release gate (read-only, не мой write)

`requirements_gate.py check --stage release --candidate 5046090c7 --deployed-commit 5046090c7` → **FAIL**
(`errors=24`): карта ещё привязана к voice-кандидату `6a3e7ba2f`, `deployed_commit` пуст, строки
`REVIEW`/`READY_FOR_LIVE`, не `VERIFIED`. Это ожидаемая binding-shape картина до шага PM/Orchestrator
(привязка 5046090c7 как deployed и закрытие строк по postdeploy evidence), а не провал деплоя.
Гейт не редактировался.

## 15. Исполнение

4 SSH-логина: 1 короткий recon, 1 основной (backup → checkout/manifest → restart → replay попытка →
чистка), 1 корректирующий (PG-доказательство, replay, Vision re-drive, scheduler) и 1 короткий
read-only для двух фактов журнала/Vision. Replay-попытка в основном прогоне не выполнила записей
(ошибка импорта в моём wrapper'е; исправлено invocation'ом из документации). Все временные каталоги
удалены: `/tmp` leftovers = 0 (проверено дважды), локальные скрипты — во временном каталоге агента.
