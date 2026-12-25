# UNIFIED-REPLY — закрытие 55 PENDING-строк `items` (2026-12-25)

Роль: **Builder**. Рабочая ветка `unified-reply-resume-2026-12-25`,
worktree `unified-reply-resume-2026-12-2-d3cd624890ff-ab134e08`.

- База: production-линия **`58faeb54c26427776b8c2d4135cf98453d986b98`** (2.58.389).
- Кандидат с исправлениями тестов: **`720ad5d449fa6d247abd03529d6b5f8eda0368c4`**.
- Область: только 55 `required`-строк `items` со статусом `PENDING` в
  `plans/features/unified-reply/requirements-map.json`. Массив
  `additional_requirements` не изменялся (там остаются 52 PENDING-строки,
  не входящие в это поручение).
- Deploy, push, SSH-write, production и `plans/workflow.db` не затрагивались.
- Продуктовый код не менялся: подтверждённые контракты уже находятся в базе;
  исправлены устаревшие тестовые ожидания и добавлены минимальные проверки
  непокрытых условий.

## 1. Изменения кандидата `720ad5d44` (только тесты)

Файл | Что исправлено/добавлено
---|---
`tests/test_ur_c_clock.py` | Семантический фактчек-контур получает routed JSON-double; проверка времени идёт по payload стадии `temporal_verdict`; при `chat_id=None` блок `<Chat_Time_Context>` не выдумывается; `TestHistoryIsNotClock` дополнительно проверяет прошлую реплику **бота** с «4 утра/Новосибирск» (блок часов не меняется).
`tests/test_ur_10_no_pre_truncation.py` | Актуальный формат reply-маркера: `(ответ на tg:5)` вместо устаревшего `(ответ на msg:5)`; свойство «P0/reply-id не режутся» сохранено.
`tests/test_ur_12_summary_watermark.py` | Тестовый LLM принимает `role`-kwarg активного вызова; проверка watermark не ослаблена.
`tests/test_ur_d_writer.py` | Тест малого бюджета обновлён под текущую цену секций (750), проверяется частичный отбор и отсутствие прежнего потолка `12`; сохранено свойство отсутствия искусственного среза.
`tests/test_ur_f_inspector_step1.py` | Актуальные `model_window` (8000) для сценариев вытеснения; отказ primary-ноги задаётся на границе провайдера по role/base/model с сохранением legacy-fallback.
`tests/test_ur_b_live_wiring.py` | **Новое:** `test_simple_paths_make_no_extra_llm_overseer_call` — chat-only и простой `open_world`-поиск не делают дополнительного LLM-вызова «поисковика-надзирателя».
`tests/test_ur_acceptance_trace.py` | **Усилено:** композитный UR-30.2 проверяет `len(sent) >= 2` и безпотерьную склейку чанков длинного фактчек-вердикта при одной ledger-строке.
`tests/test_ur_13_memory_types_scale.py` | **Новое:** `test_retrieval_dedup_uses_entity_identity_not_source_message` — dedup различает разные graph-facts одного `tg:` и склеивает один факт из разных каналов по лучшему score.
`tests/js/ur_f_inspector_step3_test.js` | Граница секции инспектора берётся по следующему верхнеуровневому разделу шаблона вместо устаревшего якоря B07; проверка «в инспекторе нет `truncate` на id/датах» сохранена.

## 2. Выполненные проверки

Все команды выполнялись из корня worktree с
`ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python`.

1. **Полный UR-набор** (`tests/test_llm_completion_metadata_ur18.py`,
   `tests/test_unified_reply_ur_b_*.py`, `tests/test_ur*.py`) с установленным
   браузером Playwright:
   **711 passed, 0 skipped, 91.34s**, EXIT 0. Сырой вывод:
   `full-ur-pytest.txt`.
2. **JS-проверки** (`node --check` + запуск):
   `tests/js/ur_f_inspector_step3_test.js` → `UR-F-STEP3-OK`;
   `tests/js/ur_ban08_ui_test.js` → `UR-BAN08-UI-OK`;
   `tests/js/ur_ui_settings_test.js` → `UR-F-UI-OK`;
   `tests/js/unified_ui21_test.js` → `UNIFIED-UI21-OK`; все EXIT 0.
   Сырой вывод: `js-checks.txt`.
3. **Отрисованный интерфейс** (Playwright, реальный локальный сервер,
   desktop 1440×900 и mobile 390×844):
   ```
   PLAYWRIGHT_BROWSERS_PATH=/tmp/opencode/pw-browsers \
   ADMINBOT_SKIP_DOTENV=1 timeout 240 \
   /scratch/r05-venv312/bin/python tools/ui_urf_visual_e2e.py \
     --out /tmp/opencode/urf-run-final
   ```
   Результат: **`URF-VISUAL-OK`**, EXIT 0; 14/14 проб `ok=true`,
   `console_error_count=0`, горизонтальной прокрутки нет; проверены
   «Модули → Время» (IANA, поиск, локальные часы, offset/DST,
   наследование/сброс/сохранение, legacy-поля скрыты), группы настроек
   «Ответы в чате» (нет мёртвых ключей, честные подписи), карточка режимов,
   четыре карточки инспектора, стадии/потери/self-outputs/ссылки/модель/
   бюджет/завершение/доставка. Артефакты: `urf-visual-report.json` и
   выборочные скриншоты `urf-*.png` в этом каталоге.

Ограничение доказательств: все результаты выше — **детерминированные
тесты/изолированная симуляция и локальный отрисованный UI**. Реальный
LLM/preprod-прогон, реальный Telegram и production-проверка в этой работе не
выполнялись и не заявляются.

## 3. Итог по 55 строкам

**Закрыто VERIFIED: 49. Оставлено PENDING: 6** (`UR-17.2`, `UR-17.4`,
`UR-17.6`, `UR-ACC-B2`, `UR-ACC-D6`, `UR-ACC-E9`).

### 3.1. Закрытые строки (49)

| req_id | Доказательство (тесты/артефакты) |
|---|---|
| UR-RES-01 | `tests/test_ur_acceptance_trace.py`: `TestUrRes01SameStagesOnBothTraces`, `TestUrRes01DeliveryStage`; ревью `ur-gb-rows-review-r2.md` (PROVEN) |
| UR-RES-02 | `tests/test_ur_b_live_wiring.py`: `TestLiveDirectToolPhase`, `TestLiveInitiativeToolPhase` — реальный provider call на обоих маршрутах |
| UR-RES-03 | `tests/test_ur_c_final_a.py`: `test_live_l1_has_no_800_or_12x200`, `test_writer_does_not_fall_back_to_semantic_700`, `test_telegram_and_writer_limits_are_traced`, `test_large_context_reads_are_bounded_not_full_scan`; `tests/test_ur_10_no_pre_truncation.py` |
| UR-RES-07 | `tests/test_ur_f_inspector_step1.py`, `tests/test_ur_f_inspector_step3_ui.py`, `tests/js/ur_ui_settings_test.js`, `urf-visual-report.json` |
| UR-RES-08 | `tests/test_ur_c_clock.py::TestUrRes08Matrix::test_same_zone_and_asof_across_contours`; ревью `ur-c-clock/review-2026-11-25.md` r2 (PASS) |
| UR-03 | `tests/test_ur_b_live_wiring.py` (`test_both_live_call_sites_use_the_single_tool_phase`, `test_exactly_one_tool_phase_per_turn`), `tests/test_ur_b_tool_evidence.py` |
| UR-07.3 | `tests/test_ur_search_first.py::TestUr073L2EvidenceContract`; `tests/test_unified_reply_ur_b_search_first.py` (adaptive no-growth, source/date/limits); ревью r2 (PROVEN) |
| UR-07.5 | `tests/test_ur_b_live_wiring.py::TestLiveDirectToolPhase::test_simple_paths_make_no_extra_llm_overseer_call` + chat-only/silent без поиска |
| UR-09.6 | `tests/test_ur_context_selection.py` (tiers/dedup), `tests/test_ur_c_3_live_proof.py` (дубль источника, вытеснение tier4→tier3), `tests/test_ur_13_memory_types_scale.py` (entity dedup) |
| UR-09.7 | `tests/test_ur_context_selection.py::TestURC2aProducers`; `tests/test_ur_c_3_live_proof.py::test_ur_ban_04_live_authority_matrix`; `tests/test_ur_11_single_owner.py::test_window_projection_drops_background_before_compressing_p1` |
| UR-10 | `tests/test_ur_10_no_pre_truncation.py`; `tests/test_ur_context_selection.py::TestL1SelectedWindow` |
| UR-10.2 | `tests/test_ur_10_no_pre_truncation.py`; `tests/test_ur_context_selection.py::TestL1SelectedWindow`; `tests/test_ur_11_single_owner.py::test_live_l1_uses_selection_not_legacy_allocators` |
| UR-11 | `tests/test_ur_c_2_live_wiring.py` (один build/allocate, zero block allocator, fail-open, fallback); `tests/test_ur_11_single_owner.py` (stage budget) |
| UR-11.4 | `tests/test_ur_c_2_live_wiring.py` (fallback recompose, честная capacity error); `tests/test_ur_11_writer_fallback.py` |
| UR-11.6 | `tests/test_ur_c_3_live_proof.py` (tight budget сохраняет correction/current, physical overflow); `tests/test_ur_context_selection.py::TestCorrectionsAndConflicts` |
| UR-11.7 | `tests/test_ur_11_single_owner.py` (legacy caps не влияют, effective_meta); `tests/test_ur_11_writer_fallback.py` (legacy только fallback) |
| UR-13 | `tests/test_ur_13_memory_types_scale.py` (SQLite/FTS/PG companion, реальные каналы, 20k paging); `tests/test_ur_c_3_real_fts.py` |
| UR-13.4 | `tests/test_ur_13_memory_types_scale.py` (KIND taxonomy, claim envelope, literal facts, joke/roleplay) |
| UR-13.6 | `tests/test_ur_13_memory_types_scale.py` (speaker/source dedup, entity dedup); `tests/test_ur_c_3_real_fts.py` (identity-prior) |
| UR-17 | `tests/test_ur_17_historical_dialog.py` (провенанс, хронология, реальные reply-рёбра; тексты де-идентифицированы, порядок/рёбра сохранены) |
| UR-17.3 | `tests/test_ur_17_historical_dialog.py` (reply-author/target, no self-reply, bot thread addressing); `tests/test_ur_d_writer.py::TestDeliveryBoundary` |
| UR-17.5 | `tests/test_ur_c_clock.py::TestHistoryIsNotClock::test_past_four_am_phrase_does_not_become_current_time` (включая прошлую реплику бота); ревью r2 (PASS) |
| UR-17.7 | `tests/test_ur_search_first.py::TestUr177ToolsHonestAndRealSearch`; ревью r2 (PROVEN deterministic) |
| UR-17.8 | `tests/test_ur_search_first.py::TestUr178ScientificClaimChecked`; ревью r2 (PROVEN deterministic) |
| UR-20 | `tests/js/ur_ban08_ui_test.js` (три уровня/порядок/подписи/группы/legacy); `tests/test_ur_f_inspector_step3_ui.py`; `urf-visual-report.json` |
| UR-20.4 | `tests/test_ur_f_inspector_step3_ui.py::TestAcceptanceGaps`, `TestAcceptancePlacement`; `tests/js/ur_f_inspector_step3_test.js`; `urf-visual-report.json` |
| UR-20.5 | `tests/test_ur_f_inspector_step3_ui.py`; `tests/test_ur_f_inspector_step2.py` (доступ/чат-скоуп исходного текста); `urf-visual-report.json` |
| UR-20.6 | `tests/test_ur_f_inspector_step3_ui.py`; `tests/js/ur_f_inspector_step3_test.js`; `urf-visual-report.json` |
| UR-20.7 | `tests/test_ur_f_inspector_step3_ui.py`; `tests/js/ur_f_inspector_step3_test.js`; `urf-visual-report.json` |
| UR-20.8 | `tests/test_ur_f_inspector_step3_ui.py`; `tests/js/ur_f_inspector_step3_test.js`; `urf-visual-report.json` |
| UR-21 | `tests/test_ur_ui_effective_config.py` (`TestCatalogHonesty`, `TestDirectGroupApplicability`, `TestEffectiveConfigAPI`); `tests/js/ur_ui_settings_test.js`; `urf-visual-report.json` |
| UR-22 | `tests/test_ur_ui_effective_config.py` (backend effective-config — источник правды); `tests/js/ur_ui_settings_test.js` (env-ось vs KV) |
| UR-23.6 | `tests/test_ur_23_self_repeat.py` (повтор на новом ходе, обрезка старого loop, цитата по просьбе, удаление imitation directive) |
| UR-24 | `tests/test_ur_c_clock.py::TestCanonicalChain`; `tests/test_ur_per_chat_schedule.py::test_no_second_summary_timezone_setting`; `tests/js/ur_ui_settings_test.js`; `urf-visual-report.json`; ревью r2 (PASS) |
| UR-25 | `tests/test_ur_c_clock.py::TestRelativeLocalTime::test_local_epoch_parity_with_tool_router`, `test_one_resolver_with_per_chat_legacy`, `TestWorkerBudgetSingleResolver`; ревью r2 (UNBLOCKED; остаток `slot_claims.slot_instant_for` — BACKLOG_ONLY) |
| UR-25.4 | `tests/test_ur_c_clock.py::TestRelativeLocalTime` (Auckland/Berlin/Kathmandu/прошлая неделя) и `TestHistoryIsNotClock`; ревью r2 (PASS) |
| UR-26 | `tests/test_ur_c_clock.py::TestUrRes08Matrix`; `tests/test_ur26_other_routes_payloads.py` (payload каждого call-site, технические маршруты без блока); ревью r2 (PASS) |
| UR-26.6 | `tests/test_ur26_other_routes_payloads.py` (search digest/page/YouTube subtitles/local file/multimodal; технические rerank/checkup/tool-path); `tests/test_ur26_init_fc_payloads.py`; `tests/test_ur26_summary_payloads.py`; ревью r2 (PASS). Отдельного LLM-маршрута «предсказуемый автоответ» в текущем коде нет (старый Olya — plain relay, не LLM); покрыты все существующие пользовательские LLM call-site. |
| UR-28.4 | `tests/test_ur_per_chat_schedule.py` (manual summary по зоне чата, следующий запуск в локальном времени, отсутствие второй timezone-настройки); `tests/js/ur_ui_settings_test.js`; `urf-visual-report.json` |
| UR-29 | `tests/test_ur_ui_effective_config.py::TestTimeSurface`, `TestTimeSingleSurface`; `tests/js/ur_ui_settings_test.js` (IANA-поиск, часы, offset/DST, наследование, save/reset); `urf-visual-report.json` |
| UR-30.2 | `tests/test_ur_acceptance_trace.py::TestUr302SelfOutputChain` (несколько чанков, безпотерьная склейка, одна ledger-строка, TTL/вчера/участники/чаты/правка/retry); `tests/test_ur_d_writer.py` (chunk lossless, unfinished no partial publish); ревью r2 (PROVEN) |
| UR-30.5 | `tests/test_ur_c_sched.py` (две зоны, локальные слоты, DST spring once, timezone change future only, atomic claim, restart); `tests/test_ur_per_chat_schedule.py` |
| UR-ACC-E5 | `tests/test_ur_c_sched.py`; `tests/test_ur_per_chat_schedule.py::test_manual_summary_prompt_uses_chat_zone_not_global` |
| UR-ACC-E6 | `tests/test_ur_c_sched.py::TestGoodmorningPerChat`; `tests/test_ur_per_chat_schedule.py::test_no_second_summary_timezone_setting` |
| UR-BAN-01 | `tests/test_ur_b_observer_no_search.py` (Observer tick: 0 поисков; SILENT/REACT: 0 provider call); `tests/test_ur_b_live_wiring.py`; `tests/test_unified_reply_ur_b_search_first.py::TestNoTopicVeto` |
| UR-BAN-02 | `tests/test_unified_reply_ur_b_search_first.py` (`TestAdaptiveNoGrowth`: пустой/error/duplicate без прироста останавливает; `TestAdaptiveProgressNotCount`: cycle/no-growth, полезный прогресс без произвольного потолка, явная политика оператора; giant prompt без материала ограничен); `tests/test_ur_d_writer.py` (recompose ровно один раз при известном лимите, без плана — без retry, unfinished не публикуется); `tests/test_ur_c_final_a.py` (физические bounds/trace) |
| UR-BAN-03 | `tests/test_ur_c_final_a.py` (`test_large_context_reads_are_bounded_not_full_scan`, `test_relevance_and_provenance_beat_chronological_bulk`); `tests/test_ur_13_memory_types_scale.py` (20k paging); `tests/test_ur_c_3_real_fts.py` (bounded reads) |
| UR-BAN-04 | `tests/test_ur_c_3_live_proof.py::test_ur_ban_04_live_authority_matrix`; `tests/test_ur_13_memory_types_scale.py` (claim envelope/KIND); `tests/test_ur_23_self_repeat.py::TestLedgerUmbrella` |
| UR-BAN-08 | `tests/js/ur_ban08_ui_test.js`; `tests/js/ur_f_inspector_step3_test.js`; `urf-visual-report.json` (desktop/mobile, отсутствие h-scroll, честные пустые состояния) |

### 3.2. Оставлены PENDING (6) — точные причины

- **UR-17.2** — нужен live/preprod-прогон модели по сценарию «ты раньше был
  Рофлославом?». Фраза/сценарий отсутствует в персистентной истории 04.11.2026
  (`tests/fixtures/unified_reply/historical_dialog_2026_11_04.json::observability.scenario_phrases`);
  детерминированный replay проверяет только провенанс/адресацию и не доказывает
  различение игры/утверждения/подтверждённой памяти.
- **UR-17.4** — нужен live/preprod-прогон по сценарию коррекции «диагноз
  придумывал другой человек»; сценарий отсутствует в персистентной истории,
  атрибуция после коррекции детерминированным тестом не проверяется.
- **UR-17.6** — enforcing-ветка снята коррективом `REMOVE-LEGACY-REPHRASING`
  R-04/R-05.1; осталось наблюдение поведения модели. В доступном окне 04.11.2026
  07:45–08:15 один ход бота (`refrain_observable=false`), сценарные шутки в
  истории отсутствуют; live-наблюдение повтора шутки не выполнялось.
- **UR-ACC-B2** — требуется preprod-метрика `>=95%` на размеченном наборе
  внешних вопросов (модели/цены/новости/API без слова «поиск») с реальным
  Web Search и трассой `search_called/search_status/source_count`; такой
  размеченный прогон не выполнялся. Детерминированные тесты не заменяют метрику.
- **UR-ACC-D6** — исходный `диалог.txt` (04.11.2026) в репозитории отсутствует;
  доступная де-идентифицированная реконструкция покрывает только окно
  07:45–08:15 (23 сообщения + 1 ответ бота) и не содержит сценарных фраз
  «Рофлослав/диагноз/4 утра/придумывал другой человек»; полный живой разбор
  с проверкой фактов/рефрена не выполнялся.
- **UR-ACC-E9** (`live_required=true`, `live_when=postdeploy`) — требует реального
  E2E на развёрнутом production, независимого негативного Reviewer и
  postdeploy-проверки; в поручении Builder запрещены deploy/SSH-write/production,
  поэтому строка не может быть закрыта из этого worktree.

## 4. Самоограничения и остаточный риск

- В двух PENDING-строках (`UR-ACC-B2`, `UR-ACC-D6`) у существующей ссылки на
  изменённый тест синхронизированы `artifact_sha256`/`candidate_commit`; статус
  и наблюдение не менялись. Остальные строки `additional_requirements` не
  редактировались.
- `UR-25`: ревью r2 сняло блокер `URC-CLOCK-R1` и оставило
  `URC-CLOCK-N1` (`slot_claims.slot_instant_for`) как `BACKLOG_ONLY`; это не
  скрывается и не заявляется исправленным в данной работе.
- `UR-17`/`UR-17.3`/`UR-17.5`: доказана структурная часть на де-идентифицированной
  фикстуре/детерминированных тестах; исходные имена участников и синтетические
  тексты в репозиторий не переносились.
- `UR-RES-07`/`UR-20.х`/`UR-21`/`UR-22`/`UR-29`/`UR-BAN-08`: свежий
  Playwright-прогон выполнен на кандидате `720ad5d44`; это локальный отрисованный
  UI (desktop/mobile), не production и не Telegram-клиент.
- Живые/семантические сценарии, отмеченные выше как PENDING, не подменялись
  фиктивными mock-ответами и не объявляются VERIFIED.
