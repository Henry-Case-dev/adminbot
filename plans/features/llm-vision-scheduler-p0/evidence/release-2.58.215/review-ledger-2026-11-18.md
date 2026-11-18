# Review-ledger 2.58.215 — независимые verdict'ы Reviewer (PM-транскрипция)

| Поле | Значение |
|---|---|
| Автор файла | PM (lane `p0-map-bind`), **не** Reviewer |
| Дата | 2026-11-18 |
| Назначение | Единая точка, на которую ссылается `requirements-map.json` для полей `type=review`. |
| Что это | Дословная транскрипция verdict'ов Reviewer из записей durable-состояния и lane-реестра. Reviewer отдельного файла-артефакта в этом инкременте не коммитил; сам verdict существует и приводится здесь без изменения смысла. |
| Чего здесь нет | Нет VERIFIED, нет postdeploy-доказательств, нет новых проверок и нет claims, которых не было в записях Reviewer/Orchestrator. |
| Источник записей | `plans/workflow_state.md` (planning-коммиты `a143029d`, `26c48d256`), lane-записи `WorkspaceData/agent_lanes/*.json`, evidence-документы слайсов. |

## 1. Слайс L1 — `bf529e17`

- **Verdict:** `Approved for L1 release preparation` (в карте: `verdict="Approved"`, `verdict_scope` ниже).
- **Кандидат:** `bf529e17803c8f4928b03df6ba342c81e31b461e` (`fix/p0-l1-model-switch`; код `bed0ad30` + `491d6042`, `ff2d11c4b`, `b733e29ea`).
- **Источник:** `plans/workflow_state.md` §«L1 approved for release preparation (2026-11-18, 07:00 +12:00)»; предыдущий цикл — §«L1 corrective ready for focused re-review» (r1 `Needs Fixes` на `ff2d11c4`).
- **Что проверено Reviewer'ом (кратко, по записи):** D1 (сырой `choices` → классифицированный `LLMBadResponseError`, `response_kind="no_choices"`, без `KeyError`/`TypeError`, `tool_loop` деградирует штатно); D2 (`max_completion_tokens` только при объявленной capability, `max_tokens` для `None`/`max_tokens`/unknown/пустого, `max_output_tokens_sent=4608` совпадает с payload, 4xx «Unsupported parameter: max_tokens» → смена поля + `compatibility_repaired`); N1 (`stop` доезжает в диагностику и `L1_PLAN`, `unknown` не затирает известную причину); N2 (пропуск dedicated-ноги = `success` + `l1_skipped_leg`); N7 (affected-артефакт полный: 324 файла, 11 чанков, без таймаутов, `candidate_only=[]`); N8 (payload-контракт вместо тавтологии).
- **Некритичные residual'ы (не блокеры, backlog):** N4 — при `provider_fallback` поля `provider`/`endpoint_host`/`key_slot` в событии относятся к `primary_route`, а не к ноге, давшей план (host-only, без токена; при postdeploy-сверке смотреть `source`/`event_model`); поле output-лимита fallback-модели внутри `generate()`; формулировка «58 identical, 1 order-dependent pass on both revisions» вместо «59 identical».
- **Явно не проверено:** реальный вызов GLM 5.3 Uncensored и effective production-значения — postdeploy (см. §7 runbook).

## 2. Слайс Vision — `e2edd11f`

- **Verdict:** `Approved for Vision release preparation`.
- **Кандидат:** `e2edd11fcdbe02b5cba709ac0d1388f7f3261d8c` (код `a4bf7b4b`; R2-правки F1/F2/F5).
- **Источник:** `plans/workflow_state.md` §«Vision approved at e2edd11f (2026-11-18, 03:20 +12:00)»; предыдущий цикл — §«Vision fixes landed at e2edd11f … Focused re-review of e2edd11f is running».
- **Что проверено Reviewer'ом (кратко, по записи):** F5 доказан независимым запуском мутантов — при `follow_redirects=True` на любом из двух облачных запросов тест падает (`DID NOT RAISE` либо отсутствует `redirect_refused` + запрос на чужой хост); на кандидате оба пути дают `provider_error`/`redirect_refused/http_302`, `retryable=False`, ровно один запрос на `api.telegram.org`, без токена и чужого хоста в ошибке, TLS-verify не ослаблен; 404 → `invalid_file_id`, 5xx остаётся retryable, поток getFile→файл не изменён. F1 подтверждён на detached-извлечении базы (28/28 финальный файл, 27/27 ревьюированный вариант, 28 passed на кандидате). F2 содержательно верен.
- **Некритичное:** формулировка docstring «only» точнее «only in project code» (aiogram сам строит token-URL в cloud-режиме); повторный цикл ревью не требуется.
- **Явно не проверено:** реальный сетевой вызов `api.telegram.org` из прод-сети, фактическая материализация файлов локальным Bot API, backfill-re-arm live — postdeploy (§E), см. `evidence/vis/README.md` §6.

## 3. Слайс Scheduler — `4174cd478`

- **Verdict:** `Approved for scheduler release preparation`.
- **Кандидат:** `4174cd478377257ca47c0fa1ce04629403f09837` (`fix/p0-scheduler-loop`; r2 после `491066378`).
- **Источник:** `plans/workflow_state.md` §«All P0 slices approved; assembling 2.58.215 (2026-11-18, 16:10 +12:00)»; lane `sch-review` (`ses_e1691ac35ffevpgwPGOqjrIkRF`, закрыт, note «Approved 4174cd478»).
- **Что проверено Reviewer'ом (кратко, по записи):** F1 воспроизведён независимо — `SqliteClaimStore.release` больше не вызывает `Event.set()`; `_signal_release` использует owner-loop через `call_soon_threadsafe`; закрытый loop возвращает без исключения; реальный manual-waiter просыпается за **13 мс** под `loop.set_debug(True)`; мутант M6 (прямой `set()`) падает с `RuntimeError` и потерей wakeup; M7 (снят clamp uptime) падает с `grace=30 > interval=10.0`. F3 clamp'ы проверены на effective-значениях (uptime/nostalgia/lore/dream/merge/review/WAL), дефолты не изменены. F4 соответствует факту (`03b4358f`, `VISION_TICK_SECONDS=5`). F2 — три read-only SELECT без деструктивных операций, `manual=0`, окно `[slot, next slot)` с документированным `+86400`; независимый in-memory прогон воспроизвёл `fired_slots=7, gaps=2, ok=4, dups=1, orphan=1`. Регрессии: 12 focused, 298 targeted, 56/4 initiative с теми же четырьмя pre-existing; scope — девять файлов, `mca_vision.py` не тронут, версия не поднималась.
- **Некритичные заметки:** `loop is None` в `_signal_release` — test/manual seam, в production недостижим; мутант M6 подвешивает процесс (для CI желателен pytest timeout); claim-first crash-window остаётся прикрытым только postdeploy-SQL; `vision_media_tick` сохраняет pre-existing grace 30 s над интервалом 5 s; `available()` остаётся sync-чтением `sqlite_master`; postdeploy должен применить документированное `local_date`-окно и подтвердить, что `SUMMARY_RUN_DURABLE_ENABLED` включён.
- **Явно не проверено:** production lag, отсутствие WARN, сверка `slot_claims`↔`summary_runs` на реальных данных — postdeploy (§F).

## 4. Delta review релиза 2.58.215 — `642fa3cd` (content `2b00ad03`)

- **Verdict:** `Approved for deploy` (в карте: `verdict="Approved"`).
- **Кандидат:** `642fa3cde785b797ea3dafcec1766f8e239610b6`, content tip `2b00ad035f4c19cb32f718383c429611172c0709`, база/rollback `ea9f760f398a5859c5e8b981c1710b1c8bf9e787` (2.58.214).
- **Reviewer-сессия:** `ses_e132a1940ffeJIH2OQMzHpvQaD` (lane `p0-delta-review`, закрыт, note «Approved for deploy 642fa3cd; F-01..F-05 docs-only»).
- **Источник:** `plans/workflow_state.md` §«2.58.215 delta review: Approved for deploy (2026-11-18, 17:00 +12:00)».
- **Что подтверждено независимо (по записи):** lineage и состав (`ea9f760f` — предок, ровно три merge-коммита, 43 файла слайсов byte-identical утверждённым веткам, защищённые `web/*`, `web/api/*`, `handlers/*`, `services/database.py`, composer и `deploy_v2.9.2.py` не тронуты, QRNG-коммитов нет); bump 30 файлов / 31 строка с целыми BOM/CRLF и без hardcoded web-версии; инварианты 645/121/119/22, Settings 472, MigrationStep 47, target 47, DDL 0, без дрейфа от базы; manifest dry-run и rollback; заполненный runbook; тестовая матрица (386/49/28/12/298/374/189+1/3, JS 117/4 с теми же четырьмя падениями базы, плюс 279 дополнительных transport-consumer тестов). Независимые контрпримеры: manifest на грязном дереве во временном репозитории возвращает rc=2 и ничего не пишет; F3 SQL исполняется на свежеинициализированной schema 47; no-network smoke воспроизводит nanogpt / nano-gpt.com / main с 180/360, `max_tokens` 4608, Vision `local_read_failed` → cloud fallback, scheduler claim 562 мс против loop gap 16 мс.
- **Пять docs-only findings (не блокеры):** F-01 runbook ждёт `timeout_source=transport`, код отдаёт `transport_policy`; F-02 шаблон evidence пишет `provider:nano-gpt.com`, реально `provider=nanogpt`, `endpoint=nano-gpt.com`; F-03 runbook называет `provider`/`endpoint_host`/`key_slot` durable `PLAN_META_FIELDS`, фактически они в событии `L1_PLAN` и turn-диагностике; F-04 runbook пиннит `HEAD` на content tip, а штатный `git pull --ff-only` даёт `642fa3cd` — деплой обязан записать фактический checkout SHA; F-05 `rollback.json` называет `MEDIA_DOWNLOAD_CLOUD_FALLBACK` существующим рубильником, хотя он введён Vision-слайсом (старый код его игнорирует, rollback не затронут). Плюс косметическая заметка о формулировке числа pin-замен.

## 5. Состояние release-ветки после delta review

- `release/p0-2.58.215` после ревью продвинулась docs-only коммитом **`f20645f13`** («delta-review F-01..F-05 corrections»): `postdeploy-runbook-2.58.215.md` (12 строк) и `release-2.58.215/rollback.json` (1 строка), режимы `100644`, обе пути под `plans/features/llm-vision-scheduler-p0/evidence/` → изменение **metadata-only** в смысле `requirements_gate.py::metadata_only_descendant(642fa3cd, f20645f13)`.
- Карта связана с ревьюированным кандидатом **`642fa3cd`** (как в поручении). Деплой обязан записать фактический checkout SHA (F-04). Если Orchestrator решит связать карту с `f20645f13`, evidence-записи `type=review` несут `reuse_on_metadata=true`, `contract_sha256` и `artifact_sha256`, поэтому кандидат-независимый reuse разрешён без повторного ревью.

## 6. Что этот ledger **не** даёт

- Не даёт права на `VERIFIED`: ни одна строка карты не может стать VERIFIED до деплоя и postdeploy-проверок.
- Не заменяет postdeploy-evidence: §7 runbook перечисляет честно непроверенное (реальный L1-ход, смена модели без рестарта, Vision-контекст в реальном ответе, первопричина внутри локального Bot API, claim-crash window, содержимое nostalgia/goodmorning, пропущенная минута uptime).
- Не переоценивает live-строки: строки, чья приёмка требует deployed-кандидата, стоят в `READY_FOR_LIVE` с `postrelease_wait` на §B/§C/§D/§E/§F; строки без реализованного кандидата остаются `PENDING` (список и причины — в `binding_2026_11_18` карты и в `gates-2026-11-18.txt`).
