# R05B-QRNG — исправления по независимому ревью (FAIL → повторная проверка)

- **Branch:** `feature/r05b-qrng`
- **До исправлений:** `4bedc14a4ee5b361f927abee18a51967c714909a`
- **Источник замечаний:** `/workspace/adminbot/evidence/review-source-inputs-r05b/qrng/validation.md` + raw logs.

## B1 — stale/success IBM diagnosis UI

- `web/app.js::randomIbmDiagnosisView` больше не берёт классификацию из
  отдельных событий (`refill.classification`/`access.classification`).
  Текущая причина/действие определяются только серверным top-level
  `ibm_diagnosis.classification`; при `null` заголовок нейтральный
  («Доступ подтверждён, текущих проблем нет» / «Активной проблемы доступа
  нет»), `action` пустой, `hasCurrentFailure=false`.
- `web/index.html` показывает префикс «Причина:» и корректирующее действие
  только при `hasCurrentFailure`; история событий остаётся отдельными
  строками (успешная проверка/устаревшая конфигурация не выдаются за
  текущую ошибку). У снятого доступа отображается отметка «снято проверкой
  доступа».
- Тесты: JS probe-кейсы ревью в `tests/js/r04_04_random_ui_test.js`;
  Python
  `test_qrng_p5_ibm_adapter.py::TestR05BIbmAccessDiagnosis::test_success_clears_current_blocker_and_foreign_refill_stays_stale`.
  Повторный запуск `probe_ui_diagnosis.js` на исправленном дереве:
  `classification=null`, пустой `action`, нейтральные заголовки во всех трёх
  кейсах.

## B2 — watermark/full regression in `refill_if_needed`

- Восстановлен исходный контракт: `refill_if_needed` при достаточном запасе
  первого fetchable-источника возвращает `skipped` (`watermark_ok`/
  `buffer_full`) и не спускается к нижнему резерву; failover на следующий
  источник остаётся только после реальной неудачной попытки.
- `_maybe_schedule_refill` и его фоновый проверяющий шаг смотрят на порог
  первого доступного источника цепочки (а не на сумму чужих резервов), поэтому
  низкий основной источник с большим исключённым/резервным запасом всё равно
  получает фоновое пополнение, а здоровый основной не порождает лишних
  нижних пополнений.
- Тесты: существующий
  `tests/test_mca10a_random_source_block_b_round1037.py::test_refill_watermark_buffer_and_gates`
  (PASS), новые `test_r04_04_qrng_matrix.py::test_r05b_healthy_primary_above_watermark_does_not_refill_reserve`
  и Q9 starvation-тест.

## B3 — preview/confirm цепочки до смены основного источника

- Селектор `random.primary_provider` больше не пишет сразу:
  `@change="randomPrimaryBeginChange(...)"` создаёт локальный черновик;
  запись — только `randomPrimaryApplyDraft()` (кнопка «Сохранить»),
  «Отмена» очищает черновик без POST. Ключи и посторонние параметры не
  затрагиваются.
- В блоке черновика показывается итоговая цепочка `Будет: …` и пояснение:
  авто-порядок от нового основного, исключение основного из ручного резерва
  (включая очистку единственного элемента → автоматический порядок),
  защитная нормализация повреждённого порядка, явный OFF (только основной),
  локальный режим.
- Тесты: JS-блок `(b3)` в `tests/js/r04_04_random_ui_test.js` (preview
  IBM→ANU/LfDR, очистка ручного порядка, Cancel без POST, Apply только с
  ожидаемыми ключами, отказ сохранения сохраняет черновик, OFF, права,
  шаблон); серверный контракт `build_effective_order`/`resolve_selection`
  покрыт Q1–Q4/Q7 и API Q10.

## Nonblocking N1–N3

- **N1:** при недействительном primary и `fallback_enabled=false`
  `fallback_order_mode` теперь `primary_only` (фактическая цепочка), а не
  `automatic`; тест
  `test_r04_04_qrng_matrix.py::test_r05b_invalid_primary_with_fallback_off_reports_primary_only`.
- **N2:** `ibm_diagnosis.config_matches` выводится из health/актуальной
  проверки/события (пустой health fingerprint больше не даёт `true` для
  события чужой конфигурации); проверено в
  `test_success_clears_current_blocker_and_foreign_refill_stays_stale`.
- **N3:** QND `scan_requested_at`/due-now различается как состояние
  `due_now` («проверка ожидает выполнения сейчас»), а не «просрочена 0 с»;
  тесты в `tests/test_r05b_qrng_consumers.py` и JS Q11 view.

## Финальные проверки

- `/scratch/r05-venv312/bin/python -m pytest -q` (focused 12 файлов, включая
  существующий block_b watermark test): **301 passed**.
- Все 11 focused JS tests: PASS; `node --check web/app.js` OK.
- `gen_param_registry_round1025.py --check`: CHECK OK (768 == REGISTRY).
- `py_compile` и `git diff --check`: OK.
- Внешний IBM live-check не выполнялся (без доступа к production/стенду и
  без платных QPU-заданий); внешний статус остаётся unverified как указано в
  основном README.
