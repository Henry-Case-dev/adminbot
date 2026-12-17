# P0E-EXPERIENCE-VISION-01 — evidence

- **Роль:** Builder (реализация, тесты, evidence; без деплоя/рестарта/версии/AGENTS/очереди).
- **База:** `4e3eee74f12f699126854d752602b107262f3a1d` (production master 2.58.350 line).
- **Код-кандидат:** `de7edbb1c738cab58c5ec3a54f24217de78cbf60` (ветка `fix/p0e-experience-vision-2026-12-16`).
- **Production read-only recon:** deployed SHA `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (ancestor базы), version `2.58.350`, deployed_at `2026-12-15T00:43:36.769835Z`.
- **Ограничения:** production только read-only (`sqlite mode=ro`), без секретов/приватного содержимого; никаких production writes, restart, deploy, DDL, version bump, правок AGENTS или workflow task.

## 1. Experience / MCA16 — измеренные факты и причины

Production SQLite (read-only, sanitized, без chat_id):

| Метрика | Значение |
|---|---|
| `smart_messages`: rows / min id / max id | 2 162 359 / 1 / 2 484 587 |
| Глобальные id-пропуски | 322 228 |
| Худший чат: rows / id range | 2 140 669 / 1..2 484 587 |
| `cursor_rowid` (main) / `max_id` | 533 975 / 2 484 582 |
| `lag_rows` в логе / в последнем снимке | 1 557 077 / 1 557 079 |
| Арифметика `max_id - cursor_rowid` | 1 950 604 / 1 950 607 |
| Разница (COUNT vs id-distance) | ≈393 528 разреженных/удалённых/чужих id |
| `pending_rows` в логе | 70 (worst per-chat discovery pending) |
| Fresh lane | boundary 2 426 279, cursor 2 484 446; после cursor — 85 строк (136 id) |
| Historical tail (до boundary) | ≈1 556 994 строк, oldest timestamp 2022-12-07 |
| Последний running job counters | 27 batches/pass, fresh 1 batch/120 rows, rows_read 3242, throughput 3122, catch-up активен |

**Root cause (подтверждено, не гипотеза):** `lag_rows` — это `COUNT(*)` фактических строк чата после курсоров, а не `max_id - cursor_rowid`; глобальная последовательность id разрежена (удалённые строки и другие чаты), поэтому арифметическая разница больше COUNT. `pending_rows=70` — отдельный счётчик `semantic_pending` (обнаружено, но не извлечено), он не равен измеренному backlog. Fresh lane не был пропущен: его cursor почти догнал max (85 строк), «skipped» в событии — канонический класс WARN-события `experience.fresh_stream_lag`, а не отказ fresh stream. Реальный дефект: (1) событие/счётчик называли fresh lag величину worst чата, в которой доминировал 4-летний исторический хвост; (2) historical tail дренировался catch-up бюджетом до 36 LLM-батчей/проход (27 в наблюдаемом job) и потреблял баланс/батчи, а fresh-полоса получала максимум 1 батч/проход — при всплеске/рестарте могла голодать.

**Изменения (`services/mca_experience_jobs.py`, `services/experience_diagnostics.py`, `web/api/memory_overview.py`):**
- `_measure_semantic_lag` дополнительно измеряет `fresh_rows`/`history_rows` (по fresh lane и tail до boundary), worst fresh/history, `fresh_rows_by_chat`/`history_rows_by_chat`; `rows` остаётся фактическим COUNT; старые снимки без новых полей совместимы.
- `semantic_progress_snapshot` и API/диагностика отдают `fresh_lag_rows`, `history_lag_rows` (None для старых снимков; ноль не подставляется); `pending_rows` остаётся отдельной семантикой.
- `experience.fresh_stream_lag` предупреждает только по fresh lag; usage_json содержит `lag_rows/fresh_lag_rows`, `history_lag_rows`, `total_lag_rows`, `pending_rows`, cursor/max/threshold; исторический backlog не выдаётся за fresh и не спамит WARN.
- Fresh-полоса выполняется циклом до исчерпания готовых fresh-строк/бюджета/батчей ПЕРЕД историей; новый inflow обрабатывается первым; fresh-сбой LLM получает durable backoff (без повторного долбления окна в том же проходе).
- Historical tail (строки до fresh-boundary) ограничен отдельным бюджетом `semantic_history_rows_per_run()` — переиспользован существующий `memory.experience_archive_per_run_max` (default 200 строк/проход; hot-настраиваемый), не новый скрытый лимит и без удаления/сдвига курсора. `semantic_catch_up_active` расширяет бюджет только для свежего/неразделённого потока, а не для многолетнего исторического хвоста. Добавлены счётчики `semantic_history_rows/batches/rows_capped`, `fresh_stream_history_lag_rows`.
- Курсор по-прежнему двигается только после подтверждённой обработки/явного skip; durable checkpoint после каждого батча; история не удалена и продолжится следующими проходами; DDL/схема/второй pipeline не добавлены.

## 2. Vision — измеренные факты и причины

Production read-only за 24ч (sanitized):

| Метрика | Значение |
|---|---|
| `vision_capability_probe` failed `vision_rate_limited` / success | 90 / 3 |
| `vision_media` skipped `vision_rate_limited` | 336 |
| `vision_adapt` failed `vision_rate_limited` | 168 |
| `vision.media` jobs: failed / completed | 222 / 135 |
| `mca_media_analyses`: unavailable `vision_rate_limited` / ready | 172 / 110 |

**Root cause (подтверждено):**
- HTTP 429 классифицировался как `rate_limited` (не `no_vision`), но transient кеш жил 90 с → следующий job после TTL снова запускал probe (90 probe-неудач/сутки — probe spam).
- В `process_asset_job` capability-гейт при `not state.effective_enabled` завершал job терминально `failed` (`vision_rate_limited`), несмотря на временность лимита; существующий bounded-retry/окно 429 применялись только к `_finish_analysis_or_job` после `analyze_adaptive`, а гейт probe сводил актив в терминальный failed (222 failed job/сутки).
- При временной недоступности tool-путь `recognize_target` отдавал `disabled` вместо честного `unavailable` с человеческой причиной.

**Изменения (`services/mca_vision.py`):**
- `CapabilityVerdict` хранит `retry_after`/`rate_limit_streak`; `_capability_ttl_for` учитывает cooldown; 429 получает экспоненциальный cooldown 300с→600→… до 3600с (уважает `Retry-After` как нижнюю границу, до 24ч) и `rate_limit_streak`; успешный probe снимает transient; 429 не становится `no_vision`/incapable.
- Отдельный `_default_probe_transport` возвращает `Retry-After` без изменения 2-элементного контракта основного транспорта; `_parse_retry_after_seconds` поддерживает секунды/HTTP-date; событие probe содержит `retry_after_seconds`.
- `process_asset_job`: временный capability-отказ (`rate_limited`, `unavailable` timeout/transport/5xx/empty) идёт в существующий durable bounded retry/backoff (`_finish_analysis_or_job`) с сохранением job/актива, вместо терминального failed; постоянные причины (конфигурация/нет модели/модальность/auth/image rejection) остаются терминальными.
- Album siblings используют тот же cooldown (single probe на конфигурацию, без второго probe), сохраняют отдельные durable jobs и после восстановления оба получают ready без смешивания.
- `recognize_target` отдаёт `disabled` только для выключенного модуля, `unsupported` — для no_vision, `unavailable`+`visible_reason` — для временной недоступности (включая rate limit).
- Модель владельца/маршрут не менялись; при 429 dedicated-маршрута НЕ отправляем медиа в основную text-only модель и не подменяем описание — postgen/MediaReadiness отдают `rate_limited`/честный отказ без вымышленного анализа.

## 3. Проверки и результаты

Компиляция: `python -m py_compile services/mca_experience_jobs.py services/mca_vision.py services/experience_diagnostics.py web/api/memory_overview.py tests/test_p0e_experience_vision_01.py` — OK.

Experience/API-набор:
```
python -m pytest tests/test_p0e_experience_vision_01.py tests/test_sxr_i2_fresh_stream_drain.py \
 tests/test_exp_e_trunc_lag_amendment.py tests/test_exp_e_lag_scheduling.py tests/test_smart_i4_reason_codes.py \
 tests/test_webapp_memory_overview_api.py tests/test_mca16_experience_block_a_round1039.py \
 tests/test_mca16_experience_block_b_round1039.py tests/test_mca16_experience_block_c_round1039.py \
 tests/test_mca16_experience_block_e_round1039.py tests/test_mca16_experience_block_f_round1039.py \
 tests/test_mca16_experience_stale_recheck_hotfix.py tests/test_evol020_experience_pipeline.py \
 tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py -q -p no:cacheprovider
```
→ **222 passed** (2 warnings, только deprecation/urllib3).

Vision-набор:
```
python -m pytest tests/test_p0e_experience_vision_01.py tests/test_p0_vision_fix_core.py \
 tests/test_vision_adapt.py tests/test_mca19_block_b_round1043.py tests/test_mca19_block_c_round1043.py \
 tests/test_mca19_block_d_round1043.py tests/test_mca19_block_g_round1043.py \
 tests/test_mca19_rework_r1_round1044.py tests/test_addtr_postgen.py tests/test_evol011_vision_telemetry.py \
 tests/test_evol019_vision_recognition.py tests/test_media_readiness_completed_analysis.py \
 tests/test_p0_vision_download_transport.py -q -p no:cacheprovider
```
→ **269 passed, 38 skipped** (warnings только deprecation/urllib3).

Новые/усиленные проверки в `tests/test_p0e_experience_vision_01.py`:
- E01 sparse IDs + multi-chat: `COUNT` vs `max_id-cursor`, раздельные fresh/history/worst_*, `pending=70` отдельно, исторический backlog >500 не эмитит fresh WARN, fresh event честно несёт свежие/историю/total.
- E01 discovery 70 pending: `semantic_pending` vs измеренный lag.
- E01 fresh-priority + history budget: свежие 20 строк обрабатываются ПЕРЕД историей, история ограничена 50/проход, следующий inflow снова первый, LLM outage оставляет durable курсоры/retry, восстановление без дублей, no loss.
- E01 multi-chat history budget + restart: общий лимит истории, durable курсоры после закрытия/повторного открытия БД, уникальность обработанных строк.
- E02 probe 429: transient `rate_limited`, cooldown/streak, повторные `ensure_capability` не спамят probe, cooldown истекает → автоматическая повторная проба → recovery без рестарта/ручного сброса; `Retry-After` 7200с уважается.
- E02 job/album: 429 на probe → job `queued` с `vision_rate_limited`/next_retry, альбомный sibling без второго probe тоже queued, нет ready/вымышленного описания; после cooldown оба sibling'а завершаются ready; используется только dedicated endpoint/model (не main text-only).
- E02 tool/media read-only: cached rate limit → `recognize_target` honest `unavailable` с причиной, 0 provider-вызовов; postgen/MediaReadiness честный статус без visual_description/OCR.

Примечание: два известных pre-existing падения вне изменённых путей (`test_mca16_experience_block_d_round1039::test_deep_sleep_not_mixed_with_lessons` — docstring `graph_facts`, подтверждено ранее в `exp-e/sched-fix-2026-11-25.md`; `test_lesson_strategy_contract::test_schema_v46...` — устаревший пин schema 48 vs фактическая 64) не связаны с изменениями и не чинились (DDL не менялся). Часть `test_asap5_integration_w3::TestNostalgiaProvenance` падает идентично на базе (проверено `git stash` на одном тесте) — вне scope.

## 4. Что НЕ проверено / gaps

- Production deploy/restart не выполнялся (запрещено задачей); поэтому live post-fix метрики (fresh/history lag, probe count, failed-job count) не измерены — это следующий шаг release/DevOps/Reviewer.
- Настоящие платные LLM/Vision-вызовы не совершались; проверки изолированные/детерминированные (мок внешней границы провайдера), кроме read-only SQLite-обзора production.
- Живой Telegram/альбом/«Тестовая» не запускались (новая авторизация не требуется/не запрашивалась).
- Альтернативные разрешённые vision-модели в конфигурации владельца отсутствуют; fallback на main text-only модель намеренно не добавлялся (не менять выбор владельца/платный fallback без политики).
- Реальный production backlog не дренировался и курсор не двигался вручную; история сохранена durable для фонового ограниченного дренажа.
