# FC-TRUST-01 resume — Builder evidence and map reconciliation (2026-12-25)

## Идентичность

* Задача: `FC-TRUST-01-RESUME-2026-12-25` (P0, parent `fc-trust-01`).
* Кандидат (последний product-коммит с кодом/тестами):
  `b5d1dda523413798a09799954b6c2e23e9d7e0a4` (поверх
  `e8f3c253b650075dd8bbc26535d82064afbb0801` и UI/render follow-up
  `4b1e4ac0b089d3290437112400434351f37d75fd`; исправление замечания
  независимого Reviewer по visual-quality).
* База: `58faeb54c26427776b8c2d4135cf98453d986b98` (deploy evidence 2.58.389).
* Production 2.58.389: product commit
  `ab2b593493f696f68d4428effcf4dc09876a016c`, tree
  `a0b167ddd214514a528c01897b37e6ea367e81b1`, branch
  `release/2.58.389-final` (см. `evidence/release-2.58.389-vmq/DEPLOY_FINAL.md`).
* Ветка: `fc-trust-01-resume-2026-12-25`; локальный коммит, без deploy,
  SSH и push.

## Что изменено в кандидате

* **FCT-902 / trace**: durable `claim_trace` в `stage_trace` реального envelope:
  `target → claim_id → query → candidate → fetched passage → semantic relation
  → evidence_id → part verdict → final verdict → Writer payload anchors →
  доставленный текст`. В трассе хранятся digest/размеры/якоря/коды,
  разрешённый текст запросов и URL кандидатов/выдачи; сырые claim (только
  digest/длина), Writer payload, rationale/quote и промпты в трассе не
  сохраняются, секрет-подобное маскируется при записи; `deliver` получает
  digest и длину фактически отправленного текста. Полная трасса доступна в
  приватной диагностике global-admin (`claim_trace` в run JSON, поля
  evidence), компактный список — без текста.
* **FCT-901 / aggregate**: существующая сводка/UI показывает охват
  (извлечено/проверено/не проверено, запросы, нерелевантные/нечитаемые
  источники), провайдеров и причины отказов, открытые/прочитанные страницы,
  принятые/отвергнутые доказательства с причинами и ролями, Writer-блоки,
  latency, реальный расход модели по стадиям (если измерен); отсутствующий
  сигнал остаётся `null` / «не измеряется».
* **FCT-903 / counters**: десять счётчиков/долей (`off_topic`, `snippet_only`,
  `date_unknown`, `source_unreadable`, `budget_exhausted`, `provider_failed`,
  `entity_collision`, `media_partial`, `verdict_mismatch`, `fallback`)
  вычисляются из durable run/evidence/event-данных; добавлен реальный сигнал
  `media_partial` из `unverified_media` в `coverage_summary()`;
  `entity_collision` остаётся честно `null` (реального детектора/сигнала нет).
* **FCT-905 / audit redaction**: новый общий `services/audit_redaction.py`
  переиспользует существующие R17-маскеры; маскирование применяется при
  записи run/evidence/stage `extra`, при отдаче полного run/evidence API и при
  границе внешнего поиска (секрет-подобный запрос не отправляется). Добавлен
  storage-level тест секретов/приватного контекста/rationale и прав доступа.
  Честно о существующем контракте: `record_factcheck_run` намеренно хранит
  проверяемый `claim_text` (и итоговый `verdict_text`, evidence `support`) с
  маскировкой секретов для админ-панели/аудита; сырой `claim_text` отсутствует
  именно в `claim_trace` (там digest/длина); приватный chat context,
  rationale и промпты не сохраняются, а секрет-подобные значения маскируются
  при записи/отдаче и не отправляются во внешний поиск.
* **UI**: существующая модалка/сводка фактчека дополнена компактной цепочкой
  проверки и полями evidence (`evidence_id`, прочитана/сниппет, strength);
  follow-up `4b1e4ac0b`: сводка использует реальный `whitespace-pre-wrap` +
  `.fc-summary-lines`, семантические relation и evidence role получили
  раздельные человекочитаемые мапперы, строки цепочки `.fc-trace-line` и URL
  evidence переносятся (`overflow-wrap:anywhere`), без внутреннего
  горизонтального скролла на 320 px; `node --check web/app.js` проходит.
  Follow-up `b5d1dda52` по замечанию независимого Reviewer (visual-quality):
  все категориальные ключи сводки (`relations`, `roles`, `part_reasons`,
  `provider_stats.failure_reasons`) проходят через явные человекочитаемые
  мапперы с нейтральным fallback «другая причина» для неизвестных значений;
  сырые коды (`insufficient_evidence`, `no_relation`, `rate_limit`, `timeout`
  и т.п.) больше не выводятся в сводке как подписи. Полная trace-диагностика
  в модалке global-admin по-прежнему может показывать технические коды как
  административную диагностику.
* Тесты: новый `tests/test_fc_trust_resume_observability.py`; добавлен
  `TestRunDetailApi` в `tests/test_fc_trust_s6_aggregate_api.py`; в
  `tests/test_fc_trust_s5_writer.py` исправлены устаревшие сигнатуры
  monkeypatch-хелперов (`run_id=None`) без изменения утверждений.

## Проверки

| Проверка | Результат | Лог/артефакт |
|---|---|---|
| Baseline до правок (focused suite) | 416 passed, 7 skipped, 2 warnings (96.17s) | `raw/pytest-focused-baseline.txt` |
| Final focused suite на кандидате `b5d1dda52`: `test_fc_trust_resume_observability.py`, `test_fc_trust_s6_aggregates.py`, `test_fc_trust_s6_aggregate_api.py`, `test_fc_trust_s6_run_link.py`, `test_fc_trust_s5_writer.py`, `test_fc_trust_acceptance.py` | **55 passed, 7 skipped, 2 warnings (10.04s)** | `raw/pytest-focused-final.txt` |
| `node --check web/app.js`; `node tests/js/fc_trust_observability_labels_test.js`; `node tests/js/round1044_temporal_factcheck_ui_test.js`; targeted pytest `test_js_unit_fc_trust_observability_labels` | rc 0 / OK / OK / **1 passed** | `raw/node-check-app.txt`, `raw/js-fc-trust-labels.txt` |
| Rendered UI check (real candidate `web/index.html` + static; stubbed `/api` aggregate/run detail с `part_reasons` и `failure_reasons`) на 1440x900, 390x844, 320x568 | aggregate `white-space: pre-wrap` (13 строк), человеческие метки relation/role/part/failure без сырых enum, trace `scrollWidth == clientWidth` (на 320: 276/276), модалка в viewport, 0 console/page errors | `ui-render/render-results.json`, `ui-render/*.png`, `raw/ui-render.txt` |
| Available-agent-model simulation (новые R1–R4 + replay A1/A2/A14/H1_reverse) | все 8 `completed`, `errors=[]`, полная `claim_trace` и `deliver` digest | `available-model/README.md`, `raw/available-model-summary.json` |

Команда final focused suite:

```bash
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_fc_trust_resume_observability.py \
  tests/test_fc_trust_s6_aggregates.py \
  tests/test_fc_trust_s6_aggregate_api.py \
  tests/test_fc_trust_s6_run_link.py \
  tests/test_fc_trust_s5_writer.py \
  tests/test_fc_trust_acceptance.py
```

## Сценарные доказательства (Law 15: simulation / agent-model replay)

Подробно — `available-model/README.md`; материалы —
`available-model/materials/` (синтетические controlled-фикстуры с sha256,
не live web); ответы агентской модели —
`available-model/responses/*.responses.jsonl`; результаты —
`available-model/results/` и `available-model/replay-results/`.

* `R1_mironov_forward_calendar`: факт предложения Миронова установлен
  (10.11.2026), предложение отделено от решения, дата публикации — от периода
  мая 2027, USD/RUB и `mironov_chat`/`Аня` отсутствуют в evidence/трассе/run,
  ограничение распознавания изображения названо честно.
* `R2_mironov_text_only`: тот же пост без изображения проверен не хуже;
  ложного медиа-ограничения нет.
* `R3_future_rule_document`: публикация 21.12.2026 подтверждена, введение
  сбора с 01.01.2028 не выдано за состоявшееся/решение. Нерелевантный
  USD/RUB-документ `ev-2` имеет `relation=null` в evidence row; его отклонение
  (`no_relation`) и digest rationale записаны в
  `claim_trace.semantic_relations` (не в evidence row) и не попали в
  вердикт/публичный ответ.
* `R4_mironov_paraphrase`: независимая перефразировка нашла альтернативный
  материал и установила предложение (без хардкода новости/фразы).
* Replay P0: A1 — правильный тезис не разнесён; A2 — ложный тезис опровергнут
  по NASA; A14 — мнение/прогноз отделены; H1_reverse — дата опровергнута с
  честным ограничением поиска.

Это функциональная проверка реального продукта с управляемой внешней средой
по Law 15, но **не** live-провайдер и не реальный Telegram.

## FCT-226: промпты/настройки владельца не изменены

Диф изменённых путей кандидата относительно базы:

```
services/audit_redaction.py
services/database.py
services/factcheck_orchestrator.py
services/factcheck_planner.py
services/factcheck_service.py
services/temporal_factcheck.py
tests/js/fc_trust_observability_labels_test.js
tests/test_fc_trust_resume_observability.py
tests/test_fc_trust_s5_writer.py
tests/test_fc_trust_s6_aggregate_api.py
tests/test_webapp_js_unit.py
web/api/routes.py
web/app.js
web/index.html
web/static/app.css
```

Нет изменений в owner prompts/Personality Core/Style/Expression, `config/`
настройках/тарифах, PERMsoc и пользовательских промптах; контроль версий в Git
сохранён.

## Reconciliation статусов карты (Builder → независимое ревью)

| Строка | Статус в карте | Что добавлено / причина |
|---|---|---|
| FCT-901 | REVIEW | код/UI/API + тесты; follow-up 4b1e4ac0b: pre-wrap и метки проверены в отрисованном UI 1440/390/320; нужен независимый review |
| FCT-902 | REVIEW | durable `claim_trace` + delivery digest + тесты/сценарии; follow-up 4b1e4ac0b: обёртка строк/URL и метки проверены рендером; нужен независимый review |
| FCT-903 | REVIEW | 10 счётчиков из durable-сигналов; `media_partial` добавлен; `entity_collision` — честный `null` |
| FCT-905 | REVIEW (было PENDING) | маскировка/redaction + storage-level тест; доступ только global-admin для полного run; честно: run row хранит `claim_text`/`verdict_text`/`support` с маской секретов, `claim_trace` — digest/длины |
| FCT-150 | REVIEW (было PENDING) | R1 controlled simulation; ждёт независимого review |
| FCT-151 | REVIEW | R2 подтверждает отсутствие ухудшения |
| FCT-169 | REVIEW (было PENDING) | R3 подтверждает разделение будущего правила и публикации |
| FCT-174 | REVIEW (было PENDING) | replay A1/A2 + R1–R4; промпты не менялись |
| FCT-503 | REVIEW (было PENDING) | R1/R2/R3: дата/статус/период разделены; документ о будущем не выдан за событие |
| FCT-220 | REVIEW (было PENDING) | R1 и R4 (оригинал + перефразировка) на новом кандидате |
| FCT-226 | REVIEW (было PENDING) | диф защищённых путей пуст, Git-контроль сохранён |
| FCT-175 | PENDING | реальные поисковые API/ключи в среде недоступны; controlled fake не выдаётся за live E2E |
| FCT-223 | PENDING | реальный live E2E с действующими провайдерами/ключами не выполнялся |
| FCT-224 | PENDING | полный регрессионный прогон всех смежных подсистем в этой сессии не выполнялся; focused-проверки зелёные |
| FCT-904/221/225/227 | VERIFIED | исторические доказательства сохранены; новых изменений в этих контрактах нет |
| FCT-222 | REVIEW | без изменений; прежние доказательства сохранены |

## Остаточные пробелы (честно)

* Live-провайдеры/ключи и живой авторизованный Telegram недоступны:
  FCT-175/FCT-223 не закрываются симуляцией.
* `entity_collision` не имеет реального durable-сигнала в продукте и остаётся
  «не измеряется» (`null`), а не подменяется фиктивным нулём.
* В prompt-запросе декомпозиции R1 `<material_author>` отображается как имя
  запросившего («Аня»), а не автора пересланного поста; в evidence/трассу и
  публичный ответ это не попала. Это существующее поведение вне проверяемого
  acceptance, отмечено для последующей оценки.
* FCT-224: в этой сессии не запускался полный набор всех смежных подсистем;
  подтверждены только затронутые focused-контракты и сохранённость прежних
  P0-доказательств.
* Полный `tests/test_webapp_js_unit.py` содержит 12 прежних несвязанных
  падений (устаревшие проверки версии 2.58.34/старого grid/CSP/analytics);
  на базе `58faeb54c` подтверждено `12 failed, 44 passed`, на кандидате
  `4b1e4ac0b` — `12 failed, 45 passed` (те же 12 + новый зелёный
  `test_js_unit_fc_trust_observability_labels`); `round1044` проходит.
* Available-agent-model результаты R1–R4/replay получены на product-коммите
  `e8f3c253b`; follow-up `4b1e4ac0b` (UI/CSS/docstring) и `b5d1dda52`
  (человекочитаемые метки причин в сводке) логику фактчека/агрегатов не
  меняют.
* Независимый Reviewer ранее вернул NEEDS_FIXES по visual-quality (сырые
  `part_reasons`/`failure_reasons` в сводке); исправлено в `b5d1dda52`,
  повторный рендер и focused-проверки зелёные; статусы map остаются
  `REVIEW`/`PENDING` до независимого re-review, без повышения до `VERIFIED`.
