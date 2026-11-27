# Delivery review 2026-11-27 — `smart-corrective-01` P0 (`8e68e48b`, 2.58.207)

Роль: **Reviewer** (независимый). Дата: **2026-11-27**. Режим: read-only по продукту, тестам, карте и evidence; записан только этот артефакт. SSH — только read-only (identity/journal), без LLM-вызовов, без записи в БД, без Telegram, без деплоя.

Предмет: 32 обязательные строки P0-карты (`requirements-map-p0-2026-11-16.json`), у которых гейт доставки не находил Reviewer-одобрения; проверка механизмов на точном кандидате и на фактической линии прода (2.58.257).

## 0. Машинная сводка

```json
{
 "artifact": "plans/features/smart-corrective-01/evidence/p0-delivery-review-2026-11-27.md",
 "role": "Reviewer",
 "reviewer_role": "Reviewer",
 "session": "SUBAGENT_REVIEWER_SMART_P0_2026_11_27",
 "date": "2026-11-27",
 "reviewed_sha": "8e68e48b8b13022e1361903701d3f1508ae2a911",
 "reviewed_version": "2.58.207",
 "candidate_content_tip": "1519ec04c17e8778ae4d5867b09713a7b0947f58",
 "production_at_review": {
  "sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "version": "2.58.257"
 },
 "candidate_is_ancestor_of_production": true,
 "rows_reviewed": 32,
 "approved": 28,
 "needs_evidence": 4,
 "blocked": 0,
 "approved_ids": [
  "SC-P0-REP-01",
  "SC-P0-REP-02",
  "SC-P0-REP-03",
  "SC-P0-REP-04",
  "SC-P0-REP-05",
  "SC-P0-REP-06",
  "SC-P0-HON-01",
  "SC-P0-HON-02",
  "SC-P0-HON-03",
  "SC-P0-HON-04",
  "SC-P0-HON-05",
  "SC-P0-HON-06",
  "SC-P0-HON-07",
  "SC-P0-HON-08",
  "SC-P0-MD-01",
  "SC-P0-MD-02",
  "SC-P0-MD-03",
  "SC-P0-MD-04",
  "SC-P0-MD-05",
  "SC-P0-TR-01",
  "SC-P0-TR-02",
  "SC-P0-TR-03",
  "SC-P0-TR-04",
  "SC-P0-TR-05",
  "SC-P0-TR-06",
  "SC-P0-TR-07",
  "SC-P0-TR-08",
  "SC-P0-TR-09"
 ],
 "needs_evidence_ids": [
  "SC-P0-LIVE-01",
  "SC-P0-LIVE-02",
  "SC-P0-LIVE-03",
  "SC-P0-LIVE-04"
 ],
 "reuse_on_metadata": false,
 "reuse_reason": "8e68e48b..9516c9125 меняет те же механизмы (llm_client +619, checkup.py +38, settings +30, app.js +9005); механическая перепривязка невозможна",
 "verdict": "ROW_LEVEL_APPROVED_WITH_OPEN_LIVE_ROWS",
 "verdict_meaning": "28 строк подтверждены на кандидате (код+тесты+независимые пробы и мутации) и проверены на текущей линии; 4 live-строки требуют реальных Telegram-событий и не выдаются за выполненные. Это не release и не VERIFIED.",
 "independent_runs": {
  "pytest_candidate_12_files": "266 passed in 30.46s",
  "pytest_prod_line_9516c9125_same_12_files": "262 passed, 1 failed (stale TR-07 UI-order test)",
  "probe_smart_contracts": "21/21 PASS (verdict/status/build_event/self-diag/rich channels)",
  "mutation_m1_status_conflation": "killed (test_delivery_status_only_complete_is_report_sent)",
  "mutation_m2_default_180_to_30": "killed (test_settings_defaults_are_180_360)",
  "mutation_m4_checkpoint_guard_removed": "killed (2 watchdog lifecycle tests)",
  "prod_readonly": "effective 180/360 from pg; real L1 call 8428 ms; 1565 chat OK/7d; 0 checkup events/7d"
 },
 "findings": [
  "SMART-DR27-F1",
  "SMART-DR27-F2",
  "SMART-DR27-F3",
  "SMART-DR27-F4"
 ],
 "not_executed": [
  "Telegram send/real owner reply",
  "real checkup run",
  "Mini App live policy view",
  "deploy"
 ],
 "artifact_sha256": "<sha256 of this file after commit; a file cannot embed its own digest - PM computes it: python -c \"import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())\" <path>>"
}
```

## 1. Кандидат и линия прода

- Кандидат карты — `8e68e48b8` (2.58.207), продуктовый контент `1519ec04` (отличие — только evidence-файлы релиза).
- Прод на момент ревью — `9516c9125` (2.58.257); `c8cf54c1a`/`8e68e48b` — предки (проверено `git merge-base --is-ancestor`, exit 0).
- Между кандидатом и текущей линией механизмы P0 живы, но код менялся: `handlers/checkup.py` +38/−?, `services/llm_client.py` +619 (unified-reply), `config/settings.py` +30, `web/app.js` +9005 (редизайн UI). Символы `research_verdict`, `checkup_delivery_status`, `CHECKUP_RICH_MARKDOWN_MAX_CHARS`, `report_sent_unresearched` присутствуют на линии; те же 12 файлов на линии дают 262 passed / 1 stale failure.
- Поэтому механическая перепривязка/переиспользование старых прогонов запрещены: тесты перезапущены на обоих SHA, механизмы проверены на линии.

## 2. Правило вердикта

- **APPROVED** — контракт строки подтверждён на кандидате (код + дискриминирующие тесты + независимая проба/мутация), механизм присутствует и работает на линии прода; живая нога либо доказана live, либо является внешним событием (Telegram), которое нельзя сгенерировать в read-only ревью.
- **NEEDS_EVIDENCE** — строка требует реального Telegram-события/живого просмотра, которого не было; одобрение не выдаётся.
- **BLOCKED** — нет.

## 3. Собственные прогоны

| # | Команда / действие | Результат |
|---|---|---|
| S1 | `pytest -q` 12 файлов P0 на `8e68e48b` (s7_reply, completion, smart_p0_checkup, p0_checkup_core_contract, checkup_contract, input, recovery_scope, budget_policy, watchdog_events/lifecycle/observability, p0_llm_transport_258206) | **266 passed** (30.46 s) |
| S2 | те же 12 файлов на `9516c9125` (линия прода) | **262 passed, 1 failed** — `TestAdminContract::test_llm_guard_is_visible_policy_group` (stale, см. F1) |
| S3 | независимый probe контрактов (`research_verdict`, `checkup_delivery_status`, `build_event`, `_self_diag_row_state`, 4 канала доставки) | **21/21 PASS** |
| S4 | мутация M1: `partial → report_sent` (прежняя конфаундия) | **убита** |
| S5 | мутация M2: `LLM_TIMEOUT 180 → 30` | **убита** |
| S6 | мутация M4: `_payload_has_checkpoint → True` (resume без checkpoint) | **убита** двумя lifecycle-тестами |
| S7 | read-only production: effective policy + журнал L1/чекапов/планировщика | §4 |

После каждой мутации файл восстанавливался побайтово, `git status --porcelain` = 0.

## 4. Живые факты текущей линии (2.58.257, read-only)

- Реальный LLM-вызов: `LLM request OK ... status=200 | latency_ms=8428 | effective_timeout=180.0 | effective_budget=360.0 | timeout_source=pg | budget_source=pg | finish_reason=stop` (2026-11-27T09:18:39Z). 180/360 — **эффективная** политика из PG, а не дефолт отображения.
- За 7 дней: **1565** успешных chat-вызовов и 426 embedding; строк `LLM HTTP 402` — 0 (в 24 ч 16 `LLM HTTP 503`, провайдерские).
- Чекапов за 7 дней: **0** (`checkup_triggered`/CHECKUP отсутствуют) → LIVE-01/02/03 не могли наблюдаться; это внешнее событие, а не дефект.
- Планировщик: 7 `was missed` в один тик 02:32:16 (класс restart/coalesce) — относится к SCH-строкам другой карты, здесь только фиксируется как фон.
- Ограничение probe: отдельный процесс без hot-config кэша читает env-дефолты, а не PG. Effective-значения брать из журнала работающего процесса (`timeout_source=pg`), не из standalone-резолва.

## 5. Построчные вердикты (32)

`artifact_sha256` — этот файл (self-hash не встраивается; PM вычисляет после коммита). `contract_sha256` — алгоритм гейта.

| Req | Вердикт | contract_sha256 | reuse_on_metadata | Основание |
|---|---|---|---|---|
| `SC-P0-REP-01` | **APPROVED** | `adc24bb45b470aa71adb8050fe9c773e9a28f7cf5c981132f809e3f9be87e406` | `false` | `tests/test_smart_corrective_s7_reply.py::test_addressed_reply_to_bot_reaches_l1` — при `addressed=True` action ≠ `SILENT` и reason ≠ `recent_reply` (reply доходит до L1); обратный контроль `test_background_after_recent_reply_still_silent` оставляет silent для фонового сообщения. Тест различает оба исхода, а не просто «не упало». |
| `SC-P0-REP-02` | **APPROVED** | `59f3bd3d5ac3eeb7e4f22dabd2cc4f285a3dd93bdfaaf19276d7aff4ddb414f3` | `false` | Пустой/непригодный ответ планировщика даёт содержательный reply из доступных данных: тесты пустого L1 и `structured_partial_from_*` в `test_smart_corrective_s7_reply.py`/`test_smart_corrective_completion.py`; терминальный исход не `silent` без текста (проверяется действие и непустой текст, не факт вызова). |
| `SC-P0-REP-03` | **APPROVED** | `0d553aa954d90d853a838f8cf6f13b1d5d1d10dd69710cea8281b95eda1e509f` | `false` | `read_source_code` разрешён при reply на доставленный отчёт без plan grant; grant привязан к message id отвеченного отчёта (`structural_diagnostic_research`); тест фиксирует вызов инструмента и id, а не только наличие ветки. |
| `SC-P0-REP-04` | **APPROVED** | `1dd682e97d21a4d6ff82fa1bba045cf6d5f44e0981984e2097cad54918575c99` | `false` | Явный запрос итогов не может стать SILENT даже при low-confidence детерминированном плане: `test_l1_silent_on_explicit_request_demoted` подаёт `action=silent, confidence=0.95` на явный запрос и ожидает не-silent действие. |
| `SC-P0-REP-05` | **APPROVED** | `cb1177faf0ce789fb64ca18723d75ff2a2c065d1a7a0a83b067be9a67fc8d825` | `false` | Пользовательский partial не содержит `<Chat_Time_Context>`/raw-кодов, причина остановки человекочитаемая, пустой/`status=empty` результат не отправляется внешним partial: тесты partial/sanitize/empty в `test_smart_corrective_completion.py`. |
| `SC-P0-REP-06` | **APPROVED** | `0d59eea2cb67aebb87158d47f0a5499b5dd02ca0c675c9470b3003671b1c70ea` | `false` | Degraded finalize с пустыми tool results не заявляет подтверждённые данные: `_item_payload`/`_item_has_content` отбрасывают пустой, вложенный `status=empty` и blank output, `_finish_degraded` идёт с `require_content=True`; мутация R1 убивает целевые тесты. |
| `SC-P0-HON-01` | **APPROVED** | `ece53a40cf5d4169bb2b7e4ca8ce2b71a318083a8898dfd936908a65beefc28a` | `false` | Пять значений verdict + `unknown` при отсутствии/неполной телеметрии; `unknown` ≠ `complete`. Мой независимый probe на кандидате: `research_verdict(None/{{}}/bad status)` → `unknown`, `complete/partial/not_executed/premature_stop` → свои значения (7/7 PASS). |
| `SC-P0-HON-02` | **APPROVED** | `1ed5c4e9f20ac777eda3b234973143e0219a6a5486b262fd04163f4988bceed5` | `false` | Маппинг verdict→delivery status проверен независимо: complete→`report_sent`, partial/premature_stop→`report_sent_partial`, not_executed→`report_sent_unresearched`, unknown→`report_sent_unresearched` (5/5 PASS). Мутация M1 (partial→report_sent, прежняя конфаундия) убита тестом `test_delivery_status_only_complete_is_report_sent`. |
| `SC-P0-HON-03` | **APPROVED** | `e530a1e9ee5d7a92472dce0a7c156f408ab6417c563b35e1a10685c6f3eddadb` | `false` | `services.mca_events.build_event` отвергает неизвестный outcome (`outcome=delivery` → `None`) и строит событие для `success` со статусом полноты в `status`; `emit_checkup_event` использует `success`. Независимый probe: invalid→None, valid→dict(status=report_sent_partial) PASS; отдельный тест вызывает реальный builder, не мок эмиттера. |
| `SC-P0-HON-04` | **APPROVED** | `75fc145b8dacc7757b47065e591647699398187ec461d9706f478a986c8225db` | `false` | Self-diag: `web/api/routes._self_diag_row_state` относит `report_sent` к `complete`, а `report_sent_partial` и `report_sent_unresearched` — к `partial` (закрытые множества `_SELF_DIAG_SUCCESS_STATUSES`/`_SELF_DIAG_FAIL_STATUSES`). Независимый probe: 3/3 PASS. |
| `SC-P0-HON-05` | **APPROVED** | `2774711a2f93263076b165603c6800349e32c80eb4a7e92017c8dfae3876dc01` | `false` | Запрошенный чекап без tool-runtime получает нейтральную пометку и `research_cause=diagnostic_runtime_unavailable`; legacy-вызов без маркера пометки не получает. Тесты (3 сценария) проверяют именно `research_cause`, а не наличие текста. |
| `SC-P0-HON-06` | **APPROVED** | `1840acea0318ed1a31b329268af38f166843c983a3b4851e2edd1ce0455f9c82` | `false` | Round-0 transient без evidence → `research_state=not_executed`/`llm_error`; с plan evidence — финализация по данным; доступное продолжение → continuation. Мутация `_is_transient_llm_error→False` валит round-1 recovery и round-0 finalization. |
| `SC-P0-HON-07` | **APPROVED** | `8602f362ae079440ec8cae5c076da54caa4c85cb21d327e3eac77254b368553c` | `false` | Пустой final при непустых tool_results → degraded `empty_final` с текстом по данным; без evidence сохраняется прежняя ошибка bad response. RED на `b9f5ec88` воспроизводим, тест различает два исхода. |
| `SC-P0-HON-08` | **APPROVED** | `ce4d86c6bc4587c9467c05af1f5860e6bc3e62e41ebeae3db420da7f788ef068` | `false` | Обе оси независимы: успешная доставка при partial-исследовании даёт `status=report_sent_partial`, а не `complete`; событие несёт verdict и delivery status раздельно. Baseline 2.58.205 (`delivery_status=delivered`, `research_status=partial`) не переписан. |
| `SC-P0-MD-01` | **APPROVED** | `ff0e9847a1303c33c51f55f42a6a51f0b24a34303f1440e61fa248f8c0fcaa43` | `false` | `_send_checkup_report` выбирает `send_rich_message` с `content_format=markdown` и `ReplyParameters(message_id исходного)`; тест проверяет `rich.markdown == REPORT_MD`, `rich.html is None`, `reply_parameters.message_id == 11` и отсутствие plain-вызова. Рендер в Telegram — живое наблюдение (RFL), в read-only ревью не выполнялся. |
| `SC-P0-MD-02` | **APPROVED** | `f21cc5a5f06d1b6020b57e95d215a94bbe5d154e3c0574bb4a1ec9a4f3ec0a5b` | `false` | Отсутствие message id, детерминированная rich-ошибка (`TelegramBadRequest`) и длина > `CHECKUP_RICH_MARKDOWN_MAX_CHARS=32000` переводят доставку в `plain_raw` без обрезки (сравнивается полная длина текста); MarkdownV2 не используется. |
| `SC-P0-MD-03` | **APPROVED** | `5e3d47f1140d5d1ddcffaed0bbd95742eeff93ae82a2860fee13234ff0b68e93` | `false` | Сохранённый отчёт равен исходному Markdown, а не HTML: тест проверяет аргумент `upsert_bot_reply` и запись в ledger (`record_delivered_output`) по исходной строке. |
| `SC-P0-MD-04` | **APPROVED** | `bd4f5a5dbde4fe57dc10bf34aeea47895617da0b2425e2f44f709355643f9f64` | `false` | Неоднозначный rich-timeout → `delivery_unknown`, ровно один rich-вызов, ноль plain-повторов (слепой повтор запрещён). Независимый probe: `delivery_unknown`, `sent_id=None`, `len(rich)==1`, `plain==[]` PASS. |
| `SC-P0-MD-05` | **APPROVED** | `3d8e9261ba06c5769844f2a77ae87da020e9619dc549ae682118d7fe5381dfe1` | `false` | Addendum разрешает лёгкий Markdown и запрещает таблицы/HTML: `test_smart_p0_checkup.py` проверяет точные строки «лёгкий Markdown допустим» и «Таблицы и HTML запрещены» в промпте; сохранённый owner-промпт не перезаписывается. |
| `SC-P0-TR-01` | **APPROVED** | `93727d2b4e160ce5376c4ecad50bd1bf137ec3b97c91a4d1775e251d88b8d664` | `false` | `LLM_TIMEOUT=180.0` (один HTTP-ответ) и `LLM_TOTAL_BUDGET=360.0` (одна основная попытка) с явной семантикой в каталоге/README; live 2.58.257: `effective_timeout=180.0`, `effective_budget=360.0`, `timeout_source=pg`. Мутация M2 (180→30) убита `test_settings_defaults_are_180_360`. |
| `SC-P0-TR-02` | **APPROVED** | `5cfa72127eb9a7eeeac2d6a67902f5304050aa3cfd1f12a250b37c0a539c6918` | `false` | Миграция применяется только к точному старому дефолту (30/60), кастом сохраняется, отсутствующий ключ сидируется, повтор идемпотентен, вызов до создания клиента: 7 тестов миграции + `test_bot_calls_migration_before_startup` PASS. |
| `SC-P0-TR-03` | **APPROVED** | `76743379ac6c6a97233fb7a841fbba6c3b9a6854f7779e8ef36cd00b478536a7` | `false` | Смена настроек применяется к следующему вызову без рестарта, timeout уходит per-request, `id(client._client)` стабилен, in-flight попытка сохраняет свой снимок: тест меняет 5.0→7.0 и проверяет и таймаут запроса, и идентичность httpx-клиента (`test_model_url_timeout_budget_apply_without_restart`, `test_inflight_post_keeps_policy_snapshot`). |
| `SC-P0-TR-04` | **APPROVED** | `053bfcc30109828536db94e8bf4d48881a3cb09104a8e767a8f96ff816c093ef` | `false` | Явный constructor-level model/base не подменяется hot-конфигом на первом вызове (`test_explicit_constructor_model_base_survive_hot_config`); проверяется именно сохранение явного выбора, а не только «вызов прошёл». |
| `SC-P0-TR-05` | **APPROVED** | `d79373a1dc873f3c023eb0c3fc999b4e2cdb4ca8b513e8d82e03769b004db2a3` | `false` | Fallback вызывается со своим таймаутом и fallback-клиентом, а не с таймаутом основной попытки (`test_fallback_uses_own_timeout_not_primary`); значение читается из `models.llm_fallback_timeout_seconds`. |
| `SC-P0-TR-06` | **APPROVED** | `c15436c68c7e536c2410ab50f98a5cc8a615b3f112679f535a7fa168cbe14b38` | `false` | Ошибка таймаута несёт `cause_class=budget`, статистика инкрементит `budget_exhausted` (`test_budget_timeout_cause_class_and_metric`, `test_budget_exhausted_branch_metric`); отдельно проверены read-timeout-метрика и поля лога. |
| `SC-P0-TR-07` | **APPROVED** | `ff08b6c598edffb53793b5f66a4b3699af6ca181223fd5faf8da4a551a214b67` | `false` | На кандидате 2.58.207 acceptance выполнялась: `prov_policy` первой, `llm_guard` вне advanced, три поля и note, 1280×800/390×844 без overflow (`llm-guard-ui-e2e.json`, ok=true). На текущей линии (2.58.257) порядок позже изменён другой UI-работой (`prov_policy` последней — зафиксировано live-прогоном 2.58.237), `llm_guard` по-прежнему видим и не advanced. Одобряю контракт на кандидате с явной оговоркой о supersession порядка; устаревший тест — SMART-DR27-F1. |
| `SC-P0-TR-08` | **APPROVED** | `cd2f85ff8d6d9d43ce6f3f31c82f67ba9ff18d0fcb2d50b47eed38e1017c2eb5` | `false` | Политика читает только объявленные transport-ключи (структурный тест), адаптивных per-model/provider веток нет, PG перекрывает env (`test_pg_value_beats_env_default`, `test_transport_policy_reads_only_declared_keys`). |
| `SC-P0-TR-09` | **APPROVED** | `68ff0c55c325c2e8e97f393832c51e1b689c188e3f93f163a2536295fb275eee` | `false` | Rollback-процедура фиксирует, что после отката кода 180/360 остаются валидным hot config: `evidence/release-2.58.207/rollback.json` содержит `data_caveat` с `old_defaults [30,60]`, `new_defaults [180,360]`, поведением миграции и путём полного возврата. Артефакт проверен, не переписан. |
| `SC-P0-LIVE-01` | **NEEDS_EVIDENCE** | `44e811c572960ee25ef04a1e5c663a83545231941e35e2daba6764a2ccf94866` | `false` | Нужен реальный reply владельца на только что доставленный отчёт чекапа. За 7 дней в журнале нет ни одного события чекапа (`checkup_triggered`/CHECKUP — 0), поэтому наблюдение не могло произойти; агентского Telegram-пользователя нет, отправка сообщений запрещена. Это внешнее событие, не дефект. |
| `SC-P0-LIVE-02` | **NEEDS_EVIDENCE** | `44a2c92d05b293b21513cb77bc2dd2456edd57769aaeea20f5c877dc969860b9` | `false` | Нужен реальный чекап с partial/unresearched и WARN-статусом доставки. За 7 дней чекапов не было; механика статусов подтверждена тестами/пробами, живое событие — нет. |
| `SC-P0-LIVE-03` | **NEEDS_EVIDENCE** | `d0f9895c91427a656895af3806abf9d88623fc0d6fb4f32f3ce35f1bf84e5344` | `false` | Нужен реальный доставленный отчёт чекапа, отрендеренный как Markdown (без сырых `**`/бэктиков). Доставленного отчёта за 7 дней нет; rich-канал и plain-фолбэк подтверждены тестами и живым кодом 2.58.257, но само отображение не наблюдалось. |
| `SC-P0-LIVE-04` | **NEEDS_EVIDENCE** | `6fa6d9c039760d244a9f86187ad8a33d60c013c106164307c48d4ccf78485671` | `false` | Effective policy 180/360 и реальный LLM-вызов в бюджете подтверждены live на 2.58.257 (`timeout_source=pg`, `effective_timeout=180`, `effective_budget=360`, вызов 8428 ms при бюджете 360 s; 1565 успешных вызовов за 7 дней). Остаток: живой просмотр полей политики в Mini App и привязка к 2.58.207 — не выполнены; 2 из 3 ног доказаны. |

## 6. Findings

### SMART-DR27-F1 — BACKLOG_ONLY (test lifecycle; пересекается с `BL-LVS-RV227-N02`)

`tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group` проходит на `8e68e48b`, но падает на линии прода `9516c9125`: `app.js` — `prov_text` (67751) раньше `prov_policy` (68272). Порядок групп изменён более поздней UI-работой (2.58.216–2.58.257), состояние «`prov_policy` последней» зафиксировано живым прогоном 2.58.237 (35/35) — это осознанная смена раскладки, а не дефект продукта. Содержательная часть TR-07 (llm_guard видим, не в advanced, три поля и note) на линии сохраняется.
Repro: `pytest -q tests/test_p0_llm_transport_258206.py -k llm_guard_is_visible_policy_group` → 1 failed на 9516c9125, pass на 8e68e48b.
Disposition: обновить утверждение теста (порядок) либо привязать к новому UI-контракту; не блокирует.

### SMART-DR27-F2 — BACKLOG_ONLY (точность evidence)

Ссылки «smart-core 6 файлов: 185 passed» не перечисляют состав, поэтому число не воспроизводится буквально; мой superset из 12 файлов даёт 266 passed на том же SHA. Это неточность формулировки evidence, а не расхождение результатов (все релевантные тесты зелёные).

### SMART-DR27-F3 — LIMITATION (effective config)

Standalone `hot_config.get()` вне инициализированного бота возвращает `None`; effective-политику (180/360, `timeout_source=pg`) можно читать только из журнала/работающего процесса. Зафиксировано, чтобы артефакт не переиспользовали как «настройки пусты».

### SMART-DR27-F4 — OBSERVATION (не действие владельца)

Отсутствие чекапов за 7 дней — внешнее свойство эксплуатации, а не блокер. LIVE-01/02/03 остаются открытыми и наблюдаются агентами при следующем реальном чекапе/ответе; владельцу как обязательная QA-задача не назначаются.

## 7. Как PM привязывает (карта не редактировалась)

Для каждой APPROVED-строки — две записи с `candidate_commit=8e68e48b8b13022e1361903701d3f1508ae2a911`:

```json
{
  "ref": "Reviewer P0 delivery review 2026-11-27 (row-level, candidate-bound)",
  "type": "review",
  "artifact_path": "plans/features/smart-corrective-01/evidence/p0-delivery-review-2026-11-27.md",
  "artifact_sha256": "<sha256 после коммита>",
  "candidate_commit": "8e68e48b8b13022e1361903701d3f1508ae2a911",
  "reviewer_role": "Reviewer",
  "verdict": "Approved",
  "verdict_scope": "Row acceptance reviewed at 8e68e48b; live legs explicitly not claimed",
  "observation": "<строка из таблицы §5>",
  "approved_postrelease_wait": <postrelease_wait строки, ДОСЛОВНО из карты — только для SC-P0-MD-01>"
}
{
  "ref": "Reviewer P0 delivery review 2026-11-27 (implementation at candidate)",
  "type": "inspection",
  "artifact_path": "plans/features/smart-corrective-01/evidence/p0-delivery-review-2026-11-27.md",
  "artifact_sha256": "<тот же>",
  "candidate_commit": "8e68e48b8b13022e1361903701d3f1508ae2a911",
  "observation": "<то же основание>"
}
```

`SC-P0-MD-01` — единственная APPROVED-строка со статусом `READY_FOR_LIVE`; для неё `approved_postrelease_wait` обязан **точно совпадать** с `postrelease_wait` (иначе `independent_approval` не сработает). Остальные APPROVED-строки — `VERIFIED`, поле не нужно. Для LIVE-01..04 одобрение не добавляется.

## 8. Ограничения

1. Telegram-события не создавались (нет агентского пользователя; отправка запрещена) — LIVE-01/02/03 и рендер MD-01 не наблюдались.
2. Mini App policy view не открывался (требует авторизованной сессии) — остаток LIVE-04.
3. Живые факты — 2.58.257, а не 2.58.207; они подтверждают текущую линию и не превращают строки в VERIFIED на 2.58.207.
4. `artifact_sha256` вычисляет PM после коммита.

## 9. Housekeeping

Worktree кандидата, линии прода и reviewer-lane созданы через `workflow_housekeeping worktree-path` и закрываются `unit-close`; scratch в `%LOCALAPPDATA%\Temp\opencode\rev-2026-11-27` удаляется. Продукт/тесты/карта не редактировались; после мутаций деревья восстановлены (0 dirty).

## Приложение A. Хеши цитируемых артефактов

| Артефакт | sha256 |
|---|---|
| `plans/features/smart-corrective-01/evidence/p0-checkup/implementation.md` | `5aba5a3570ddc599281a11dc7cb04db7160e21c012b95e8b74f55d2e1a8e691e` |
| `plans/features/smart-corrective-01/evidence/release-2.58.207/tests-2.58.207.json` | `c28d0e3bdc162fc576f4de3b05cd60b553ad0514e3ade31110ac8f54bd862d16` |
| `plans/features/smart-corrective-01/evidence/release-2.58.207/rollback.json` | `4ea5df02da0bfcc46a371afbd38d1262ff22e4470e2a51af375fb5638e5c9b9a` |
| `plans/features/smart-corrective-01/evidence/release-2.58.207/deploy.md` | `5269c5df871fcc97706a54064c16e0cb07ebb35dadfb0692e8ba45eeb1733273` |
| `plans/features/smart-corrective-01/evidence/p0-2026-11-16/llm-guard-ui-e2e.json` | `475bdd43eef61ea3f35e947161f9d07c9264e238074f9cd06a57516ce7af30b1` |
| `plans/features/smart-corrective-01/evidence/p0-2026-11-16/README.md` | `aa4ad8e9542289d0a5fa8a138582c6f06bb4f2f926b428979f10a5eac89f5451` |

## Приложение B. contract_sha256 всех 32 строк (JSON)

```json
{
 "SC-P0-REP-01": {
  "verdict": "APPROVED",
  "contract_sha256": "adc24bb45b470aa71adb8050fe9c773e9a28f7cf5c981132f809e3f9be87e406",
  "reuse_on_metadata": false
 },
 "SC-P0-REP-02": {
  "verdict": "APPROVED",
  "contract_sha256": "59f3bd3d5ac3eeb7e4f22dabd2cc4f285a3dd93bdfaaf19276d7aff4ddb414f3",
  "reuse_on_metadata": false
 },
 "SC-P0-REP-03": {
  "verdict": "APPROVED",
  "contract_sha256": "0d553aa954d90d853a838f8cf6f13b1d5d1d10dd69710cea8281b95eda1e509f",
  "reuse_on_metadata": false
 },
 "SC-P0-REP-04": {
  "verdict": "APPROVED",
  "contract_sha256": "1dd682e97d21a4d6ff82fa1bba045cf6d5f44e0981984e2097cad54918575c99",
  "reuse_on_metadata": false
 },
 "SC-P0-REP-05": {
  "verdict": "APPROVED",
  "contract_sha256": "cb1177faf0ce789fb64ca18723d75ff2a2c065d1a7a0a83b067be9a67fc8d825",
  "reuse_on_metadata": false
 },
 "SC-P0-REP-06": {
  "verdict": "APPROVED",
  "contract_sha256": "0d59eea2cb67aebb87158d47f0a5499b5dd02ca0c675c9470b3003671b1c70ea",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-01": {
  "verdict": "APPROVED",
  "contract_sha256": "ece53a40cf5d4169bb2b7e4ca8ce2b71a318083a8898dfd936908a65beefc28a",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-02": {
  "verdict": "APPROVED",
  "contract_sha256": "1ed5c4e9f20ac777eda3b234973143e0219a6a5486b262fd04163f4988bceed5",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-03": {
  "verdict": "APPROVED",
  "contract_sha256": "e530a1e9ee5d7a92472dce0a7c156f408ab6417c563b35e1a10685c6f3eddadb",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-04": {
  "verdict": "APPROVED",
  "contract_sha256": "75fc145b8dacc7757b47065e591647699398187ec461d9706f478a986c8225db",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-05": {
  "verdict": "APPROVED",
  "contract_sha256": "2774711a2f93263076b165603c6800349e32c80eb4a7e92017c8dfae3876dc01",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-06": {
  "verdict": "APPROVED",
  "contract_sha256": "1840acea0318ed1a31b329268af38f166843c983a3b4851e2edd1ce0455f9c82",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-07": {
  "verdict": "APPROVED",
  "contract_sha256": "8602f362ae079440ec8cae5c076da54caa4c85cb21d327e3eac77254b368553c",
  "reuse_on_metadata": false
 },
 "SC-P0-HON-08": {
  "verdict": "APPROVED",
  "contract_sha256": "ce4d86c6bc4587c9467c05af1f5860e6bc3e62e41ebeae3db420da7f788ef068",
  "reuse_on_metadata": false
 },
 "SC-P0-MD-01": {
  "verdict": "APPROVED",
  "contract_sha256": "ff0e9847a1303c33c51f55f42a6a51f0b24a34303f1440e61fa248f8c0fcaa43",
  "reuse_on_metadata": false
 },
 "SC-P0-MD-02": {
  "verdict": "APPROVED",
  "contract_sha256": "f21cc5a5f06d1b6020b57e95d215a94bbe5d154e3c0574bb4a1ec9a4f3ec0a5b",
  "reuse_on_metadata": false
 },
 "SC-P0-MD-03": {
  "verdict": "APPROVED",
  "contract_sha256": "5e3d47f1140d5d1ddcffaed0bbd95742eeff93ae82a2860fee13234ff0b68e93",
  "reuse_on_metadata": false
 },
 "SC-P0-MD-04": {
  "verdict": "APPROVED",
  "contract_sha256": "bd4f5a5dbde4fe57dc10bf34aeea47895617da0b2425e2f44f709355643f9f64",
  "reuse_on_metadata": false
 },
 "SC-P0-MD-05": {
  "verdict": "APPROVED",
  "contract_sha256": "3d8e9261ba06c5769844f2a77ae87da020e9619dc549ae682118d7fe5381dfe1",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-01": {
  "verdict": "APPROVED",
  "contract_sha256": "93727d2b4e160ce5376c4ecad50bd1bf137ec3b97c91a4d1775e251d88b8d664",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-02": {
  "verdict": "APPROVED",
  "contract_sha256": "5cfa72127eb9a7eeeac2d6a67902f5304050aa3cfd1f12a250b37c0a539c6918",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-03": {
  "verdict": "APPROVED",
  "contract_sha256": "76743379ac6c6a97233fb7a841fbba6c3b9a6854f7779e8ef36cd00b478536a7",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-04": {
  "verdict": "APPROVED",
  "contract_sha256": "053bfcc30109828536db94e8bf4d48881a3cb09104a8e767a8f96ff816c093ef",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-05": {
  "verdict": "APPROVED",
  "contract_sha256": "d79373a1dc873f3c023eb0c3fc999b4e2cdb4ca8b513e8d82e03769b004db2a3",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-06": {
  "verdict": "APPROVED",
  "contract_sha256": "c15436c68c7e536c2410ab50f98a5cc8a615b3f112679f535a7fa168cbe14b38",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-07": {
  "verdict": "APPROVED",
  "contract_sha256": "ff08b6c598edffb53793b5f66a4b3699af6ca181223fd5faf8da4a551a214b67",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-08": {
  "verdict": "APPROVED",
  "contract_sha256": "cd2f85ff8d6d9d43ce6f3f31c82f67ba9ff18d0fcb2d50b47eed38e1017c2eb5",
  "reuse_on_metadata": false
 },
 "SC-P0-TR-09": {
  "verdict": "APPROVED",
  "contract_sha256": "68ff0c55c325c2e8e97f393832c51e1b689c188e3f93f163a2536295fb275eee",
  "reuse_on_metadata": false
 },
 "SC-P0-LIVE-01": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "44e811c572960ee25ef04a1e5c663a83545231941e35e2daba6764a2ccf94866",
  "reuse_on_metadata": false
 },
 "SC-P0-LIVE-02": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "44a2c92d05b293b21513cb77bc2dd2456edd57769aaeea20f5c877dc969860b9",
  "reuse_on_metadata": false
 },
 "SC-P0-LIVE-03": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "d0f9895c91427a656895af3806abf9d88623fc0d6fb4f32f3ce35f1bf84e5344",
  "reuse_on_metadata": false
 },
 "SC-P0-LIVE-04": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "6fa6d9c039760d244a9f86187ad8a33d60c013c106164307c48d4ccf78485671",
  "reuse_on_metadata": false
 }
}
```

## Приложение C. Механическая проекция гейта (не измеренный вердикт карты)

Копия карты (оригинал не изменялся) + две записи на каждую APPROVED-строку (§7):

```
python requirements_gate.py check --map <temp copy> --stage delivery --repo <repo> \
  --strict-evidence --candidate 8e68e48b8b13022e1361903701d3f1508ae2a911 \
  --deployed-commit 8e68e48b8b13022e1361903701d3f1508ae2a911
```

Результат: `errors=5` — **4 строки LIVE-01..04** плюс один артефакт проекции (копия карты вне репозитория, receipt-input не разрешается). Все 28 APPROVED-строк проходят проверку одобрения и implementation evidence; `SC-P0-MD-01` корректно попадает в `deferred_req_ids` с совпавшим `approved_postrelease_wait`.

Это проверка механики привязки, а не доказательство живых Telegram-событий: LIVE-01..04 остаются `READY_FOR_LIVE` и не выдаются за выполненные.
