# Delta review r1 — release 2.58.216 (VOICE-TRANSCRIPTION-RECOVERY-01)

**Вердикт: Approved for deploy.**
Блокирующих продуктовых дефектов нет. Evidence сборки воспроизведён независимо,
кроме явно перечисленных в разделе 9 пробелов. Артефакт написан Reviewer, не
закоммичен; продукт/тесты/карты не менялись.

| Поле | Значение |
|---|---|
| Кандидат (ветка) | `release/p0-2.58.216`, tip `5046090c7c3a9cdc59a37a0082a5effbdda9f1c7` |
| Content tip | `faa2125c79c811d68ac8635be9f7e8532d477f70` (bump 2.58.216) |
| База / rollback | `f20645f13bbd742aae380596dd9ead52b5888a84` (2.58.215, deployed) |
| Merge commit | `a19e03ff6238d28258f403aa8ce5f18d7e5eb8da` (parents: f20645f13 + 6a3e7ba2f) |
| Approved voice | `6a3e7ba2f453adf4056302e56d0898b09bdee581` |
| Покрытые требования | VOICE-TRANSCRIPTION-RECOVERY-01: A (единый транспорт), B (терминальный lifecycle), C (stale_pending/гонка), D (режим Bot API), replay сохранённых; release assembly 2.58.216 |
| Стадия гейта | review (deploy admission); postdeploy и VERIFIED не заявляются |
| Рабочие деревья | `...\review-p0-216-b9433e6d97d4-a745d0cf` (tip), `...\review-p0-216-base-78b5dfc3ed79-621d825f` (f20645f13) |

## 1. Линия и диффы (проверено командами)

`git log --oneline f20645f13..5046090c7`: 14 коммитов, ровно **1 merge** (`a19e03ff6`).
Состав: 10 коммитов voice-ветки (`2edb31599` .. `6a3e7ba2f`), merge, bump
`faa2125c7`, 2 docs/evidence (`70ff95a93`, `5046090c7`).

- `git diff --stat f20645f13..5046090c7`: 58 файлов, +4109 / -493.
- `git diff --stat f20645f13..faa2125c7`: **51 файл, +3342 / -493** (совпало с
  `assembly.md`/`tests-2.58.216.json`).
- `git diff --stat 6a3e7ba2f..5046090c7`: 39 файлов; продуктовый остаток
  (исключая `plans/` и `tests/`) — **1 строка**: `config/settings.py` APP_VERSION.
  Проверено: `git diff --numstat 6a3e7ba2f 5046090c7 -- . :(exclude)plans :(exclude)tests`
  дал `1 1 config/settings.py`. Бэкенд-дрейфа относительно одобренного кандидата нет.
- Документарные изменения 2.58.215 (`postdeploy-runbook-2.58.215.md`,
  `release-2.58.215/rollback.json`) присутствуют в диффе от кандидата только потому,
  что база новее merge-base `642fa3cde`; merge их не трогал (их нет в списке 21 файла).
- Инварианты на дереве: `services/database.py` не изменён; MigrationStep **47**,
  id 1..47 непрерывны; `services/param_catalog.REGISTRY=645`, `GROUPS=121`,
  `_TAB_BY_GROUP=119`, `TAB_RULES=22`, `_SETTINGS_FIELDS=472`; `web/` и
  `deploy_v2.9.2.py` не изменены; `git diff --check` rc=0.
- Bump: 30 файлов, 32/32 строки; JS-пины escaped `2\.58\.216`; BOM/CRLF
  `config/settings.py` сохранены (BOM да, CR 3638); meta-файл переведён на LF
  коммитом `5046090c7`, он единственный файл этого коммита.

## 2. Безопасность merge и сохранность Vision

- Патч кандидата и результат merge **идентичны побайтово**:
  `git diff --binary 642fa3cde..6a3e7ba2f` и `git diff --binary f20645f13..a19e03ff6`
  имеют одинаковый sha256-prefix `78b04f304d6dd2c8`; для всех 21 изменённого файла
  blob в merge-результате равен blob кандидата (mismatches: []).
- `services/media_download.py` содержит оба контракта. Побайтово (извлечение функций
  и diff) **не изменены** относительно f20645f13: `_default_cloud_fetch` (TLS-verify,
  отказ от 3xx/redirect, токен в пути), `_size_guard`, `_aiogram_transport_bytes`.
- В `download_api_file_bytes` (Vision) ровно два отличия от базы, оба из одобренного
  кандидата: локальный 400 из `get_file` переклассифицируется в `local_read_failed`
  с одной попыткой и правом облачного fallback (`services/media_download.py:542-550`),
  и `oversized` исключён из облачного fallback (`:639-640`). Контракт Vision не ослаблен:
  размерный guard и сетевая защита не менялись, терминальные классы остаются
  терминальными (облако даёт авторитетный `invalid_file_id`).
- `services/mca_vision.py`, `services/scheduler.py`, `services/task_supervisor.py`,
  `services/dream_worker.py`, L1-файлы — без изменений в диффе релиза.

## 3. Голосовой контракт на точном дереве

- Единый транспорт: `fetch_media_to_tmp` -> `download_api_file_to_path`
  (`services/media_download.py:679-900,1036-1058`). Локальный режим: один `get_file`,
  при 400 — `break` (retryable=False), затем облако при разрешённом
  `MEDIA_DOWNLOAD_CLOUD_FALLBACK` (`:729-736,867-868`). Постоянные классы не
  повторяются; transient — bounded (attempts=3 по умолчанию).
- `pending` пишется только после успешного скачивания и прямо перед STT
  (`handlers/voice_transcription.py:333-363`); отказ скачивания даёт терминальный
  `failed` с причиной `download_<stage>_<class>` (санитизация `[a-z0-9_]`, <=120,
  `:279-295`), без ответа в чат и с сохранением прежнего текста (проверено тестами
  на реальной SQLite).
- Протухший pending: `services/voice_transcripts.py:300-371`; lease из существующего
  ключа `limits.voice_transcript_stale_seconds` (default 3600), возраст считается по
  `transcript_updated_at`, который пишется на каждый статус в
  `services/database.py::set_smart_message_transcript`. Свежий pending остаётся
  pending, поздний `ready` выигрывает через `refresh_voice_bundle`.
  Ключ не входит в каталог параметров 645 (эффективно действует default 3600; в replay-run3 он null), при этом максимальная длительность ГС/кружка 600 c (VOICE_MAX_DURATION_SECONDS), то есть штатный STT не может быть ложно признан протухшим.
- Командный путь: тристейт `no_target|handled|sent_ok`, при download-отказе
  нейтральный ответ даёт вызывающий (`handlers/youtube.py:504-528`); ASR-деградация
  второго ответа не шлёт.
- Режим Bot API: единственный источник — `services/local_bot_api.bot_api_mode`
  (`:126-196`), его используют `bot.py:252-274` (endpoint по `TELEGRAM_LOCAL`, не по
  `flags.download_enabled`), `services/media_download.local_api_enabled` (`:260-270`),
  `handlers/youtube.py:168-185`, `services/status_service.py:1188-1198`
  (`local_api` отдельно, `download_enabled` отдельно). Горячий флаг не может молча
  сменить endpoint: сессия создаётся один раз по инфраструктурному env.
- Replay `replay_saved_media` (`handlers/voice_transcription.py:510-690`) не подключён
  ни к Telegram, ни к HTTP: только evidence-раннер; в чат не пишет.

## 4. Тесты на точном tip (мои прогоны, не переиспользование)

Интерпретатор: Python 3.12, pytest; cwd и импорты — рабочие деревья выше
(проверено `handlers.voice_transcription.__file__` и `APP_VERSION=2.58.216`).

| Набор | Команда (сокращённо) | Результат |
|---|---|---|
| Recovery-файл | pytest tests/test_p0_voice_transcription_recovery.py | **16 passed** |
| Voice-ячейка 10 | pytest tests/test_p0_voice_transcription_recovery.py tests/test_voice_transcription.py tests/test_media_download.py tests/test_video_download.py tests/test_media_transcribe_tool_round1024.py tests/test_native_media_tools_round1024.py tests/test_p0_vision_download_transport.py tests/test_vmq_v_voice_writer.py tests/test_status_service.py tests/test_diagnostic_probes.py | **436 passed**, 0 failed |
| Voice-профиль 43 | те же 10 + importers/consumers (список из tests-2.58.216.json) | **1340 passed**, 0 failed |
| Mandatory | 24 файла из tests-2.58.216.json | **386 passed**, 0 failed |
| JS-пины релиза | node tests/js/round1025_hotfix{7,8,9,10}_*.js | все 4 OK (rc=0) |
| Static | `node --check web/app.js`; `git diff --check`; `gen_param_registry_round1025.py --check` | rc=0; CHECK OK, реестр 645 == REGISTRY |
| Stale-baseline | 4 файла (budget_guardrails, help_ui, tool_download_quality, youtube_multimodal) | candidate **8 failed / 57 passed / 18 errors**; base f20645f13 — **8 failed / 57 passed / 18 errors** (идентично, воспроизведено мной на отдельном worktree) |
| JS pre-existing | asap6_wave2_ux_tabs, evol_cog_scene, round1025_ia_routing, ur_ui_settings | падают на candidate и на base одинаково (rc=1) |

Смоук `smoke-2.58.216.py <root>`: rc=0; вывод совпал с tests-2.58.216.json:
local_path 1536 байт/outcome=local_read; empty_cloud provider_error/cloud_download/
retryable=true, diag stage=get_file/class=local_read_failed/attempt=1 (F2);
lifecycle fresh_pending/expired_pending(stale_pending)/failed/ready/legacy pending
с текстом; bot_api_mode mismatch и aligned.

## 5. Независимый контрпример (мутации)

Мутации выполнялись на копии файлов в моём worktree, оригинал восстанавливался
байтовой копией, `git status --porcelain` после каждого восстановления пуст.

1. **M1 (local_read_failed становится терминальным).** В обеих ветках
   `last_class not in (ERROR_INVALID_FILE_ID, ERROR_OVERSIZED)` добавлен
   `ERROR_LOCAL_READ_FAILED`. Ожидание: восстановление после локального 400
   перестаёт работать. Факт: `test_handler_local_400_cloud_200_recovers`
   **FAILED**; после восстановления — PASSED. Контракт local 400 -> cloud
   действительно проверяется тестом, а не тавтологией.
2. **M2 (pending до скачивания).** В `transcribe_media_message` сразу после
   `mkstemp` добавлен `_mark_transcript_status(..., "pending")` (то есть возвращено
   прежнее поведение). Ожидание: отказ скачивания оставляет pending. Факт:
   `test_handler_download_failure_terminal_no_pending_no_reply` **FAILED**
   (список статусов становится pending+failed); восстановлено, PASSED.
3. **M3 (lease pending отключён).** Сравнение `age >= _pending_lease_seconds()`
   заменено на `age >= 10**12`. Факт: `test_stale_pending_becomes_unavailable_with_reason`
   и `test_late_ready_wins_stale_snapshot` **FAILED**; восстановлено.

Тесты дискриминируют именно заявленный контракт: при удалении фикса падают, на
точном дереве проходят.

## 6. Точность evidence

- `assembly.md`, `tests-2.58.216.json`: числа 436/1340/386 и 51 файл/+3342/-493
  воспроизведены полностью; 8/18 stale и 4 JS — воспроизведены на базе.
- Blob-идентичность из `replay-2026-11-18.md` проверена `git rev-parse`:
  `local_bot_api 880116ff7`, `voice_transcripts d5a2e97bf`,
  `voice_transcription 493ccc46f` совпадают точно; `media_download` в релизе
  `d0ace7ebd` против replay `1f8b2c208` — расхождение только коммит empty-cloud
  retry, как и задокументировано.
- `manifest-dry-run.json`: version 2.58.216, deployed_sha content tip
  `faa2125c7`, previous `f20645f13`/2.58.215, dirty_tracked=false; вход
  `.deploy/release.json` не закоммичен (`git ls-files .deploy` пуст).
- `rollback.json`: f20645f13, schema 47, ddl 0, data_changes 0; новые значения
  reason/status не меняют схему, откат не требует данных.
- `postdeploy-runbook-2.58.216.md`: явно требует `NEW_SHA=$(git rev-parse HEAD)`,
  сверку product tree с content tip и манифест на фактическом checkout; не
  подменяет реальный SHA на content tip. F1-F5 записаны дословно в `limitations.md`.
- Секреты: regex-скан всех evidence-файлов фичи (bot-token, AAH, /bot<token>/,
  AgAD/AwAC-подобные id) — **0 совпадений**; `replay-run3.json` содержит только
  префиксы (`file_id_prefix`, `media_ref_prefix`), полных id нет.

## 7. Риск-регрессия по смежным путям

- **youtube download mode**: `video_bot_api_mode`/`telegram_local_mode_enabled` теперь
  делегируют единственному источнику; лимиты getFile и подписи не менялись
  (`handlers/youtube.py:168-203`). Тесты `test_hotfix_round1025_media`,
  `test_youtube_handlers`, `test_evol_video_intent` — зелёные.
- **status local_api**: семантика поля изменена осознанно; значение отделено от
  `download_enabled` (`services/status_service.py:1188-1198`), тест
  `test_local_api_follows_infra_not_download_flag` проходит.
- **runtime_probes**: `stale_pending` учитывается только при доказанной
  протухшести через `derive_transcript_state` (`services/runtime_probes.py:1500-1585`);
  свежий pending деградацией не считается (тесты `test_stale_pending_is_degraded_not_running`,
  `test_download_failure_reason_stage_is_observable`).
- **Внешние потребители `fetch_media_to_tmp`** (`handlers/video_download.py:839`,
  `handlers/youtube.py:1395`, `services/native_media.py:177`): все ловят Exception
  (широкий except/проброс к вызывающему), поэтому смена типа исключения на
  `MediaDownloadError` не создаёт необработанных путей; соответствующие тесты
  (`test_video_download`, `test_native_media_tools_round1024`) зелёные.
- **L1/Vision/scheduler 2.58.215**: ни один файл этих контуров релиз не меняет;
  профильные тесты (`test_p0_vision_download_transport`, `test_vision_dl_fix`,
  `test_asap7_direct_l1`) в прогонах проходят. Риск поломки чужого P0-пути не выявлен.
- Риск-замечание (не дефект): при выключенном `MEDIA_DOWNLOAD_CLOUD_FALLBACK`
  локальный 400 для Vision теперь даёт transient `local_read_failed`
  (vision_unavailable, bounded retry) вместо постоянного `invalid_file_id`. При
  включённом fallback (заводской default) класс определяет облако.

## 8. Находки

Блокирующих: **нет**.

| ID | Severity | Суть и воспроизведение | Ожидание / факт | Disposition |
|---|---|---|---|---|
| F-R1-01 | low (docs) | Runbook §5 экспортирует `DB_PATH`, а `replay_runner.py:32` читает `REPLAY_DB_PATH` (default `/var/www/admin_bot/local_database.db`) | Ожидается, что переменная управляет целью; фактически игнорируется, но default совпадает с нужным путём — неверный шаг, без неверной цели | BACKLOG_ONLY: поправить текст runbook (или использовать REPLAY_DB_PATH) следующим docs-касанием |
| F-R1-02 | low (наблюдаемость/R17-консистентность) | `download_api_file_bytes` (Vision bytes) логирует полный file_id: `services/media_download.py:555-557,666-667`; новый тест `test_token_and_full_file_id_never_logged` проверяет только `fetch_media_to_tmp` | Новый код использует префиксы, старое место — полный id; pre-existing (в базе те же строки), секрет (токен) не логируется | BACKLOG_ONLY: привести Vision-логи к `_id_prefix`, уточнить область теста |
| F-R1-03 | process | F1-F5 записаны дословно в `limitations.md`, но в каноническом `plans/backlog.md` записей нет (0 упоминаний voice/stale_pending) | Ожидалось «зафиксированы как backlog»; фактически — только release-artifact | Оркестратору: добавить дедуплицированную backlog-запись при сохранении вердикта |
| F-R1-04 | low (edge, pre-existing) | Командный форс-повтор при отсутствующей строке source-ref: `_download_failure_row` возвращает False (`handlers/voice_transcription.py:429-452`), транскрипция не отправляла ответ, итог — HANDLED, нейтрального ответа нет. Воспроизведено пробой с in-memory БД: строки source-ref нет, force repeat даёт RESULT=handled, SENT=0, ROW=None | Ожидание «пользователь получает один ответ» не выполняется в узком случае отсутствия строки; поведение эквивалентно базовому | BACKLOG_ONLY |
| F-R1-05 | low (meta) | `plans/docs/param-registry-round1025.meta.md` фиксирует HEAD `faa2125c7`, фактический tip ветки — `5046090c7` (docs-only разница) | Метаданные провенанса расходятся с tip на docs-коммит; продукт тот же | BACKLOG_ONLY / учесть в следующем bump |
| F-R1-06 | low (поведение, осознанное) | В облачном режиме `fetch_media_to_tmp` теперь делает `get_file` перед скачиванием (старый контракт: сразу `bot.download`); тест `test_cloud_mode_getfile_then_transport_no_disk` фиксирует новый порядок | Один дополнительный вызов Telegram API на скачивание; функционально эквивалентно | BACKLOG_ONLY (информационно) |

## 9. Честные пробелы

- Живой входящий Telegram Update я не отправлял (нет доступа к Telegram из этой
  сессии; production не трогал). Это postdeploy-пункт runbook §6, не выдан за
  выполненный.
- Production не контактировал (правила SSH/fail2ban проекта). Replay-evidence
  переиспользован: blob-идентичность 3 файлов проверена точно, `media_download.py`
  отличается только задокументированным empty-cloud коммитом; новый production-write
  не выполнялся.
- Полный JS-набор 121 файл я не перезапускал: воспроизведены 4 изменённых пина и
  4 известных падающих файла на candidate и base. Число 117/4 из evidence не
  перепроверено в полном объёме.
- `requirements_gate.py` (stage review/deploy) не запускал — это persistence-шаг
  Оркестратора; вердикт передан как решение гейта.
- UI-визуальная проверка (Playwright/Browser Use) не применима: `web/` не в диффе,
  поле `local_api` не потребляется ни одним `web/*.js`; проверка фактического
  значения — runbook §4 после деплоя.
- 4 stale-теста воспроизведены как идентичные на базе, но их причины я глубже не
  разбирал (вне среза).
- Проверка записи в каталог Bot API под uid 101 (`touch`+`rm`) — postdeploy, не
  выполнялась.

## 10. Условия допуска

1. Деплой строго tip `5046090c7` (или коммита, включающего этот tip и мой артефакт);
   манифест снять на фактическом checkout SHA и сверить product tree с content tip
   `faa2125c7`.
2. Postdeploy — по `postdeploy-runbook-2.58.216.md`: health/version/schema 47,
   identity, effective Bot API mode, replay трёх объектов, живой voice/video_note.
3. VERIFIED не выставлять до фактических postdeploy-доказательств.
4. F1-F5 и F-R1-01..06 — в backlog, не блокируют деплой.

## Приложение: основные команды

```
git log --oneline f20645f13..5046090c7
git diff --stat f20645f13..5046090c7
git diff --stat f20645f13..faa2125c7
git diff --stat 6a3e7ba2f..5046090c7
git diff --numstat 6a3e7ba2f 5046090c7 -- . :(exclude)plans :(exclude)tests
git diff --binary <mb>..6a3e7ba2f vs git diff --binary f20645f13..a19e03ff6
git rev-parse --short=9 5046090c7:services/<file>
python -m pytest <10-file voice batch> -q
python -m pytest <43-file voice profile> -q
python -m pytest <mandatory 24 files> -q
python -m pytest <4 stale files> -q   (candidate и base f20645f13)
node --check web/app.js
python tools/gen_param_registry_round1025.py --check
python plans/features/voice-transcription-recovery-01/evidence/release-2.58.216/smoke-2.58.216.py <worktree>
```
