# Инцидент 2026-11-30 ~20:07 UTC+12 (08:07 UTC) — SELF-DIAG / SOURCE-READER: сохранённые production-evidence

**Задача:** `SELF-DIAG-SOURCE-READER-INCIDENT-01`
**Тип работы:** только сбор и сохранение read-only доказательств. Ничего не исправлялось, не деплоилось, не перезапускалось, сообщения не отправлялись, настройки не менялись.
**Снято:** 2026-11-30 18:07–18:40 UTC (2026-12-01 07:07–07:40 +12), с прод-сервера `192.255.209.205:/var/www/admin_bot` (root, key-only, один короткий вход, без ретраев).
**Сопутствующий файл:** `matched-lines-2026-11-30.json` (компактный сан-тизированный набор совпавших строк, ID и счётчиков).

---

## 1. Сохранность журнала

| Параметр | Значение |
|---|---|
| Самая ранняя доступная строка `admin_bot` | `2026-11-28T06:09:34Z` |
| Последняя строка на момент снятия | `2026-11-30T18:07:58Z` |
| Объём журналов на диске | 484.9 M |
| Строк в окне 07:00–10:00 UTC | 13 648 |
| Строк в окне 06:00–12:00 UTC | 24 163 |

**Ротация инцидент не затронула:** окно вокруг инцидента доступно полностью, широкое окно 06:00–12:00 UTC тоже. Ограничение только историческое — раньше 2026-11-28 06:09 UTC журнал не хранится.

## 2. Фактическая identity на момент инцидента

Восстановлено по `git reflog` прод-чекаута (это же дерево исполнялось процессом) и по journald:

- **Задеплоенный SHA: `30ec9a024`** — ветка `release/2.58.276`, `pull --ff-only` в `2026-11-29T12:07:53Z`.
- Процесс, писавший логи хода: **pid 1747729**, первая строка `2026-11-29T12:07:59Z`; остановлен штатным рестартом при деплое 2.58.279 в `2026-11-30T17:22:43`–`17:22:45Z`.
- Следующие деплои уже после инцидента: `56fcd0a39` (2.58.277) в `14:49:23Z`, `e07b5955a` (2.58.278) в `15:47:41Z`, `0824c9ddd` (2.58.279) в `17:22:43Z`.
- **Сейчас:** `0824c9ddd`, `GET http://127.0.0.1:8000/healthz` → `{"status":"ok","version":"2.58.279"}`, unit активен с `2026-11-30T17:22:45Z`, MainPID 2251481.

То есть инцидент произошёл на **2.58.276**, а не на 277/278/279 (они появились позже в тот же день).

## 3. Correlation ID

| ID | Значение |
|---|---|
| `run_id` = `trace_id` | `49f87c668b304b75abc5022caff6d90b` |
| chat | `-1002661910336` (рабочая конфа) |
| входное сообщение | `message_id=1250661` |
| ответ | `message_id=1250662`, `causation_id=49f87c668b304b75abc5022caff6d90b` |
| повторный идентичный ход (предыдущий день) | `run_id=9e81c24dd2c54b3e813837739ebf019a`, `message_id=1250317` |

## 4. Фактическая цепочка хода (UTC)

| Время | Событие | Что видно |
|---|---|---|
| 08:07:40.905 | `mca07_retrieval` (retrieval_context) | retrieval ок |
| 08:07:49.272 | `DECISION_START`, затем `DECISION_COMPLETE` | `action=silent`, `reason=recent_reply`, `trigger_type=keyword` |
| 08:08:01.815 | `L1_PLAN` | `action=reply`, `response_act=research`, `bucket=high`, `confidence=0.78`, `latency_ms=12510`, `input_chars=30080`, `capabilities=source_code,deep_diagnostics,chat_history`, `tools=read_source_code,inspect_runtime,get_recent_history`, `inherited=True` |
| 08:08:01.817 | `capability_check` ×2 | `component=capability_registry`, **`status=unknown`** для `entity_id=source_code` и `entity_id=deep_diagnostics`, `outcome=failed` |
| 08:08:15.644 | `L1_CAPABILITY_REJECTED` ×2 | `capability=source_code`, **`reason=tool_not_active`**; то же для `deep_diagnostics` |
| 08:08:15.645–646 | `TOOL_CALL_START` | объявлены/запущены только `get_recent_history` и `execute_web_search` |
| 08:08:16.408 / 17.215 | `TOOL_CALL_COMPLETE` | оба `status=ok` (`out_chars` 7207 и 7044) |
| 08:08:20.846 | `TOOL_CALL_START` | `tool=inspect_runtime`, `round=1` |
| 08:08:20.849 | `[diag-audit] diag_call` | `capability=deep_diagnostics`, `effect=allow`, `reason_code=allowed_project_owner` — ACL не мешал |
| 08:08:20.851 | `TOOL_CALL_FAILED` + `mca_event=tool_call` | `status=error`, **`error_code=unknown_tool_argument`**, `duration_ms=4`, `args_fingerprint=7c955ea4c8bf60b3` |
| 08:08:20.854 | `[direct] tool-loop degraded` | `reason=step_skipped`, `rounds_used=2` |
| 08:08:20.853 | `reply_search_evidence` | `search_status=ok` |
| 08:08:29.783 | `DIRECT_FRESH_GENERATION`, затем `direct_turn_delivery` | ответ сгенерирован и доставлен |

## 5. Что это доказывает, а что нет

**Доказано логами:**

1. **SourceReader в этом ходе не исполнялся вообще.** В окне 06:00–12:00 UTC: `source_reader` — 0 совпадений, `SourceReader` — 0, `SOURCE_READ` — 0, `deployed_sha`/`deployed_revision` — 0, `unreadable_file` — 0, `SafeFetcher` — 0, `github` — 0. То есть отказ произошёл **раньше** любых попыток чтения исходников: на стадии разрешения capability, до ToolRouter/SourceReader.
2. **Оба диагностических инструмента были сняты гейтом `tool_not_active`** (`services/direct_capabilities.py`, `REASON_NOT_ACTIVE`), т.е. в переданном наборе `announced` не было ни `read_source_code`, ни `inspect_runtime`. Это же порождает пользовательскую формулировку из `REASON_LABELS`: «чтение исходного кода — инструмент сейчас не работает», «глубокая диагностика — инструмент сейчас не работает» — ровно то, что видел владелец.
3. **Capability Registry не знает эти две capability:** `capability_check` вернул `status=unknown`; в `services/capability_registry.py` (2.58.276) есть `STATUS_UNKNOWN`, но нет билдеров с `capability_id="source_code"`/`"deep_diagnostics"`.
4. **`inspect_runtime` всё же был вызван и упал на аргументах:** `unknown_tool_argument` за 4 мс (`services/tool_router.py:6497`). Значения аргументов в логи не пишутся — только `args_fingerprint`.
5. **Дефект воспроизводился и ранее идентично:** 2026-11-29 21:26:27 UTC (тот же чат): `L1_PLAN` → `capability_check status=unknown` ×2 → `L1_CAPABILITY_REJECTED tool_not_active` ×2 → `inspect_runtime` fail → `tool-loop degraded step_skipped`. Плюс история: `inspect_runtime` — 13 `failed`, 7 `skipped`, **0 успешных** с 2026-11-17; `read_source_code` — 5 `failed`, **0 успешных** (2026-11-13…2026-11-25).
6. **ACL и права не были причиной:** `diagnostic_policy` явно дал `effect=allow`, `reason_code=allowed_project_owner`.

**НЕ доказано (честно):**

- **Почему** `announced`-набор не содержал эти два инструмента — логируют только факт отказа, но не сам набор. Код 2.58.276 объявляет `read_source_code` условно (`SOURCE_READ_ENABLED`, заводское `True`) и `inspect_runtime` безусловно, поэтому одного лишь env-гейта для объяснения недостаточно; нужна проверка фактического пути формирования набора при `inherited=True`-плане.
- Точная причина `unknown_tool_argument` (какой именно аргумент не прошёл валидацию) — в логах нет.
- Ключевое для owner-гипотез: `SELF_DIAG_LOCAL_REPO_ROOT`, GitHub-fallback, `deployed_revision_unknown`, `unreadable_file`, кэш инстанса SourceReader — **в этом инциденте не участвовали**, потому что ни один из этих путей не был достигнут.

## 6. Эффективная конфигурация (read-only, без секретов)

| Параметр | Факт |
|---|---|
| `.env` | `/var/www/admin_bot/.env`, 217 строк |
| `SOURCE_READ_ENABLED` | **в `.env` отсутствует**; в env процесса (MainPID 2251481) тоже отсутствует → действует заводское значение кода `True` |
| `SELF_DIAG_LOCAL_REPO_ROOT` | **отсутствует** в `.env` и в env процесса → действует `""` |
| GitHub-аутентификация | отсутствует: `GITHUB_TOKEN` / `GITHUB_PAT` / `GH_TOKEN` не заданы (значения не читались и не печатались) |
| unit | `EnvironmentFile=/var/www/admin_bot/.env`; `ExecStart=/var/www/admin_bot/venv/bin/python bot.py` |
| Состояние сейчас | `healthz` → `{"status":"ok","version":"2.58.279"}` |

Иными словами: чтение исходников **не было выключено настройкой** — оно отвалилось на разрешении capability.

## 7. Durable-состояние в БД (`local_database.db`, открыт `mode=ro`)

- В `mca_events` для `trace_id=49f87c668b304b75abc5022caff6d90b` — **17 строк** (retrieval, capability_check ×2, tool_call, tool_phase, reply_search_evidence, direct_turn_writer/delivery/selection/context, speech_extent, freshness).
- У обеих строк `capability_check` **`usage_json` и `error_json` пусты**: `entity_id=source_code|deep_diagnostics` существует **только в journal-строке**, в БД не персистится.
- `tool_call` для `inspect_runtime`: 2 записи за сутки (`2026-11-29 21:26:31`, `2026-11-30 08:08:20`), обе `failed`; `args_fingerprint` различаются.
- Отдельных таблиц истории tool/agentic-событий нет: `L1_PLAN`, `L1_CAPABILITY_REJECTED`, `TOOL_CALL_*` живут **только в журнале** (в `mca_events` их нет).
- Персистентного состояния Capability Registry / circuit breaker / cooldown-кэша отказа в БД нет — проверять нечего, состояние живёт в процессе.

## 8. Замечание по identity кода (для фазы исправления, не вывод)

На 2.58.276 (`30ec9a024`) и на текущем задеплоенном `0824c9ddd` файл `services/source_reader.py` присутствует (blob `fee6889bd5f98ba059b037489f76b13f23ed138d`). В каноническом checkout `C:\Code\Python\adminbot` на `HEAD=c1c687561` этого файла нет, причём `0824c9ddd` не является его предком (`git merge-base --is-ancestor` → 1): линии разошлись. Это фиксируется как факт для исполнения `SELF-DIAG-SOURCE-READER-INCIDENT-01`; выводов о причине не делаю.

## 9. Ограничения сохранённого набора

1. Нет логов SourceReader/SafeFetcher/GitHub — эти компоненты не запускались.
2. Нет значений аргументов инструментов — только `args_fingerprint`.
3. Нет персистентной истории L1/agentic-событий в БД — только journald (с 2026-11-28 06:09 UTC).
4. Версия на момент инцидента восстановлена по `git reflog` прод-чекаута + текущему `healthz`, отдельного deploy-маркера в логах нет.
5. Приватное содержимое сообщений и секреты в evidence не включались; ID чата и сообщений сохранены как технические идентификаторы.

## 10. Что делать дальше (вне этой задачи)

Исправление выполняется в утверждённом владельцем порядке; здесь только evidence. Для фазы исправления критичны два конкретных факта: (а) гейт `tool_not_active` снимает диагностические capability при `response_act=research` и `inherited=True`; (б) `inspect_runtime` стабильно падает на `unknown_tool_argument` (13 отказов, 0 успехов), т.е. контракт аргументов инструмента и его объявление рассогласованы.
