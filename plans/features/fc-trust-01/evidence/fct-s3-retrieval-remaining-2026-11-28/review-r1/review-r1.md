# Reviewer r1 — FC-TRUST-01 S3/S2 (FCT-301, FCT-303, FCT-013, FCT-314, FCT-192)

Дата: 2026-11-28. Ревью независимое, кандидат проверен чтением кода, тестов и собственными прогонами.

## Кандидат и база
- Ветка `fix/fct-s3-retrieval-2026-11-28`, tip `21d44458a1f55b8114b37cd24ab19733c4ea5277`, продуктовый кандидат `a50bcaf6ab394d66de40513e64525a748b8729a3`.
- База `c0db22aa957da51ea39e75b24de3e0dbdc8c1509` (release/2.58.262), продуктовый `9d592ac6f` — предок базы подтверждён (`merge-base --is-ancestor 9d592ac6f c0db22aa9` = 0).
- `git merge-base --is-ancestor c0db22aa9 HEAD` = exit 0; worktree кандидата чистый (`git status --porcelain` пуст).
- Evidence Builder: `plans/features/fc-trust-01/evidence/fct-s3-retrieval-remaining-2026-11-28/implementation.md` sha256 `1ca964d570c9ba55682a11a0da34b7d1fd8c9b9fd05693fc61659abd74be338d` — совпадает; сохранён в каноническом checkout в `c5b77f96a`.

## 1. Нет откатов прода
- Продуктовый дифф ровно 4 файла: `services/factcheck_context.py` (+44/−10), `services/factcheck_planner.py` (+3/−2, только комментарий), `services/factcheck_service.py` (+129/−10), `services/param_catalog.py` (+63/−0). Итого 239+/22−.
- `services/factcheck_orchestrator.py` идентичен базе: blob `d1a4567f026c57e1fd0a480a97cbb8cf1f9bae62` = base.
- `services/factcheck_planner.py`: единственный хунк — три комментария вместо двух. Функциональной правки нет; выложенный S3-контракт планировщика (`stop_reason`, счётчики `rate_limits`/`provider_timeouts`/`cancelled`, `STOP_*`) сохранён. Блоб изменился только за счёт комментария (`3099bd9c30` → `2ba5df49e4`).
- Все 22 удалённые строки перечислены и относятся к заменам: старая сигнатура/ветка `_render_digest`, комментарии планировщика, порядок `internal_failure_cause`, `parts[:4]`, `scored[:2]`, `if len(part_lines) >= 4: break`, комментарии/докстроки. Потери выложенного функционала не найдено.
- `services/safe_fetch.py`, `handlers/`, `web/`, `config/`, миграции — 0 изменений.

## 2. FCT-301 — различимые классы исхода retrieval
- Добавлены `RETRIEVAL_RESOURCE_LIMIT` (`resource_limited`), `RETRIEVAL_RATE_LIMIT` (`rate_limited`), `RETRIEVAL_CANCELLED` (`cancelled`); для всех — caveat/situation/search-note; `_RETRIEVAL_REASON`: rate_limited → `provider_unavailable`, resource_limited → `deadline_exceeded`; `cancelled` намеренно отсутствует в reason-кодах и не ломает потребителей (перед подстановкой есть `if retrieval_state in _RETRIEVAL_REASON`).
- `_stop_reason_class()` сопоставляет закрытые коды планировщика: `cancelled`→cancelled, `resource_limit`→resource_limited, `global_deadline`→budget_exhausted, `rate_limit`→rate_limited, `provider_timeout`/`providers_unavailable`→search_failed. Неизвестно → None (совместимый разбор счётчиков).
- `classify_retrieval()`: при `used == 0` и известном `stop_reason` класс берётся из него; затем технический отказ (`failures>0`) проверяется ДО пустой/нерелевантной выдачи: 429 без таймаутов → `rate_limited`, иначе `search_failed`. Смешанный 429+empty больше не `no_usable_results`; чистая пустая выдача по-прежнему `no_usable_results`. Частичный успех не затронут: при `used>0` порядок прежний.
- Успешный путь не изменён: evidence-map → `ok` до любого анализа (тест `test_success_path_ignores_stop_reason_and_counters`).
- Счётчики доходят до диагностики: `evidence_diagnostics()` добавляет `provider_timeouts`, `rate_limits`, `cancelled`, `source_unreadable`, `source_extract_failed`; тест `test_mixed_empty_and_rate_limit_keeps_technical_cause` проверяет `diag["empty_results"]==2`, `diag["rate_limits"]==1`. Потребителей с жёсткой схемой новых ключей не найдено.
- `envelope_retrieval_state()`: `budget` → budget_exhausted, `rate_limit` → rate_limited (раньше оба схлопывались в `search_failed`). Значения `internal_failure_cause` агрегатора (`empty_results`, `irrelevant_results`, `rate_limit`, `timeout`, `provider_error`, `budget`) покрыты.

## 3. FCT-303 — owner-параметры в существующем каталоге
Проверено исполнением на кандидате:
- `REGISTRY` = 668 (было 659), `GROUPS` = 121 — без роста (in-place), `limits.factcheck_*` — ровно 9 ParamSpec, все `group="limits_factcheck"`, все `per_chat=True` (свойство категории limits, secret=False), значения через `code_source` на код-канон `services.factcheck_planner.FACTCHECK_*` (числа не дублируются).
- `python tools/gen_param_registry_round1025.py --check` → `CHECK OK: реестр 668 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`, EXIT=0.
- DDL 0 (pg_db.py не в диффе), новых групп/гейтов/маршрутов нет; сид идёт через существующий `code_source`/`pg_db` путь (тест `test_factcheck_owner_params_are_seeded_with_defaults`).
- Обновления пинов (52 файла, `REGISTRY 659→668`, `delta 258→267`, `categorized 633→642`) — механические, проверены выборочно; `test_group_counts_match_design` меняет только `limits 269→278` и итог 668.

## 4. FCT-013 — сняты только смысловые потолки
- `_server_parts()`: удалены `[:4]`, `scored[:2]`; `deterministic_temporal_report()` больше не обрывает список частей после 4 строк.
- Физические защиты: `services/safe_fetch.py` — 0 diff; `factcheck_renderer.split_entity_safe`/`_CHUNK_LIMIT` не менялись и остаются точкой деления при публикации; дедлайны/бюджеты/антиспам — без изменений.
- Различающий негативный контроль выполнен дважды на кандидате с последующим восстановлением файла (`git hash-object` = blob кандидата `3e0564601`):
  - возврат `parts[:4]` → `test_all_claim_parts_reach_server_verdict_basis` FAILED (1 failed, 2 passed);
  - возврат `scored[:2]` → `test_all_matching_passages_attach_to_a_part` FAILED (1 failed, 2 passed).
  Тесты действительно различают снятые потолки, а не просто «зеленеют».

## 5. FCT-314 — усечение названо
- `_render_digest()` возвращает число вытесненных строк; фид печатает «ещё N сообщений хронологии не показаны…». Якорь по-прежнему выбирается первым.
- `cap_dropped` считается корректно (`len(messages) − len(keep_idx)`, keep-end + якорь) и печатается вместе с пределом `_WIDE_WINDOW_MAX`; якорь и reply-цепочка остаются в фиде (цепочка — отдельным блоком).
- Reply-цепочка: маркер появляется только при упоре в предел глубины и известном родителе; negative control `test_short_reply_chain_has_no_truncation_marker` подтверждает отсутствие ложного маркера на короткой цепочке (на базе тоже проходит — это полярностный контроль, не дискриминатор; дискриминируют три положительных теста: на базе 3 FAILED).

## 6. FCT-192
Код строки в этом лейне не менялся, кроме усиления basis (все совпавшие выдержки). Требование включает семантическую оценку claim↔passage по существу — это модельная (S4) часть; детерминированные тесты S3 её не заменяют. Согласен: строка остаётся REVIEW до S4, доказательствами этого лейна не закрывается. Evidence Builder фиксирует это честно.

## 7. Собственные прогоны
GREEN (кандидат, venv 3.12):
- `tests/test_fc_trust_retrieval.py`, `test_factcheck_p0_fc.py`, `test_factcheck_context_cfg06.py`, `test_factcheck_post_release_w1.py`, `test_param_catalog.py` → **201 passed** (17.17 s), 1 warning (сторонний duckduckgo_search).
- Смежные: `test_fc_trust_target.py`, `test_factcheck_orchestrator_cfg06.py` → **62 passed** (6.10 s; в stderr предупреждение о leaked aiosqlite — тестовая инфраструктура, не падение).

RED (тестовые файлы кандидата на чистом worktree базы `c0db22aa9`, release/2.58.262; после прогона восстановлен, `git status` пуст, HEAD базы не менялся):
- **21 failed / 180 passed** (17.75 s). Распределение: FCT-301 — 7 (rate_limited, mixed empty+429, timeout+empty, resource vs deadline, cancelled, envelope causes, run-level e2e), FCT-303 — 6 в `test_fc_trust_retrieval` + счётчик каталога, FCT-013 — 3, FCT-314 — 3, W1 — 2 (смешанный исход, публичный текст 429). Совпадает с заявленной Builder картиной; ни одного «зелёного на базе» теста, который должен быть красным, не обнаружено.

Pre-existing red (выборка, не весь набор): `test_ia_inventory_round1025.py::TestIaMapCoverage::test_no_orphan_tabs` и `test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision` падают одинаково на базе и на кандидате. Заявленные 42=42/NEW=∅ на полном наборе я не перепроверял — это ограничение доказательства, не расхождение.

## 8. Гигиена
- `requirements-map.json`, `progress_scope.json`, `workflow_state.md` в кандидате не менялись (проверено по именам файлов диффа).
- Новых allowlist/гейтов/DDL/миграций нет. Новых LLM-вызовов и квот инструкций нет.
- В кандидате закоммичены два одноразовых reissue-скрипта `tools/_fct303_reissue_f8.py`, `tools/_fct303_reissue_pins2.py` (использованы для переиздания F8-пинов) — не продуктовый код, см. backlog.

## Findings
Блокирующих (IN_SCOPE / CRITICAL_OUT_OF_SCOPE) нет.

BACKLOG_ONLY:
- **BL-FCT-S3-R1-01** (не блокирует): публичная оговорка `search_failed` («поисковые сервисы не ответили») в смешанном прогоне «часть провайдеров ответила пусто + одна попытка упала» может звучать жёстче реальности. Класс теперь следует выложенному run-level `stop_reason` планировщика, счётчики пустых попыток сохранены в `evidence_diagnostics`. Рассмотреть формулировку на будущих лейнах текста.
- **BL-FCT-S3-R1-02** (не блокирует): `provider_timeout` на публичном уровне по-прежнему сливается с `search_failed` (в acceptance FCT-301 он перечислен как отдельный код); различимость есть только в диагностике (`provider_timeouts`). Вне заявленного объёма этого лейна.
- **BL-FCT-S3-R1-03** (не блокирует, pre-existing): если `digest_budget` меньше даже строки якоря, `_render_digest` возвращает `("", 0)` — хронология исчезает без маркера. Поведение было таким же на базе; в норме якорь помещается. Не регрессия кандидата.
- **BL-FCT-S3-R1-04** (не блокирует): `tools/_fct303_reissue_*.py` — одноразовые скрипты в дереве; при следующей уборке инструментов решить, оставить как воспроизводимость или удалить.

## Verdict
**APPROVED_FOR_RELEASE_PREPARATION**

Строки: FCT-301 — verified (детерминированная часть), FCT-303 — verified, FCT-013 — verified, FCT-314 — verified, FCT-192 — REVIEW до S4 (согласен), FCT-191 — код не менялся, ранее одобрен.
