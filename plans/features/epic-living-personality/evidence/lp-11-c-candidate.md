# LP-11-C — TOPIC-CONSUMERS: chat-путь `query_chat_memory.topics` + «Темы и память»

**Статус: реализация кандидата (не ревью, не деплой).** Ветка
`feat/lp-11-c-topic-consumers`, база `b08b84d96681` (production 2.58.281,
LP-11-A/`memory_topics` уже в базе). Один коммит, без push/deploy.

## Что сделано

| Зона | Файл | Изменение |
|---|---|---|
| Tool schema | `services/tool_schemas.py` | аддитивный объект `topics` на СУЩЕСТВУЮЩЕМ `query_chat_memory`; `required=["query"]` и `additionalProperties=false` прежние; canon не менялся — **18** инструментов (план писал «14», фактический канон базы 2.58.281 = 18) |
| Tool path | `services/tool_router.py` | `topics`-ветка: `list_topics`/`aggregate_topic` LP-11-A напрямую; `MetricResult` → `ctx.metric_results`; честные `unsupported` (`value=null`) |
| Один сериализатор | `services/memory_topics.py`, `web/api/memory_topics.py` | `jsonable()` перенесён в сервис; read API и tool отдают один JSON-снимок (измерение не дублируется) |
| UI | `web/app.js`, `web/index.html`, `web/static/app.css` | карточка «Темы и память» — sibling существующего блока «Истории (эпизоды)» в «Памяти» (`memory_rag`): каталог, период, серия (CSS-столбики), покрытие/gap, карточка темы с back-links на существующие карточки эпизода/истории |

## Контракт, который проверен

- **Одна реализация.** `tool payload == HTTP-ответ /api/memory/topics` на одной
  фикстуре (после нормализации `generated_at`; для каталога передаётся
  одинаковый `limit`) — `test_http_api_payload_equals_tool_payload`.
- **NumericClaim.** `MetricResult` единиц `topics|episodes|messages`
  регистрируются в `ctx.metric_results`; существующий numeric-гард принимает
  «9 сообщений» и ловит «12 сообщений» (`numeric_claim_mismatch`).
- **Честные unknown.** Период без корпуса → `period_status=unknown`,
  `totals.*=null`, `metrics.*.status=unsupported,value=null`,
  `topics=[]`; claim не создаётся.
- **Идентичность.** `topic_not_found` для чужого чата/неизвестной темы,
  `invalid_period`, `invalid_mode`, `ambiguous_arguments` (topics+stats),
  `invalid_arguments` (topics не объект) — всё `value=null`.
- **Read-only.** Повторные вызовы не меняют `mca_topics`/`mca_topic_links`.
- **Без субъективных шкал.** В контракте нет rating/rank/score полей; тест
  проверяет свойства объекта, а не текст описания.
- **Прежние режимы.** `stats`-режим и обычный поиск без `topics` — те же.

## UI-состояния (детерминированные стабы, реальные index.html/app.js/app.css)

Harness: `tools/ui_lp11c_topics_e2e.py` (свой ephemeral-порт — общий 8791 на
машине занят чужим застарелым harness-сервером, см. «Ограничения»).
Скриншоты (desktop 1280×800, mobile 390×844, reduced-motion):

- `tools/_ui_lp11c_multi_desktop.png` — 4 темы, серии, burst/пауза/возврат, карточка с back-links;
- `tools/_ui_lp11c_multi_mobile.png` — то же на мобильном (без h-overflow);
- `tools/_ui_lp11c_partial_desktop.png` / `..._partial_mobile.png` — «покрытие: частичное», пропуски периода;
- `tools/_ui_lp11c_empty_desktop.png` — «в каталоге: 0», «покрытие: неизвестно», без выдуманных итогов;
- `tools/_ui_lp11c_unknown_period_desktop.png` — период 2019-01: «неизвестно, это не ноль тем»;
- `tools/_ui_lp11c_topics_e2e.json` — probe-результаты (10 probes).

Проверено в DOM: карточка на месте, раскрытие темы НЕ меняет маршрут,
back-link открывает существующую карточку эпизода (`data-episode-card`),
технические детали (metric_id/refs), отсутствие горизонтального overflow.

## Команды и результаты (worktree кандидата, venv `C:\Code\Python\adminbot\.venv`)

```
pytest tests/test_lp11c_topic_consumers.py -q                                  # 13 passed
pytest tests/test_lp11c_topic_consumers.py tests/test_lp11a_memory_topics.py \
       tests/test_tool_schemas.py tests/test_tool_router.py \
       tests/test_mca15_chat_statistics_round1028.py tests/test_webapp_api.py -q  # 343 passed
python tools/ui_lp11c_topics_e2e.py                                           # LP11C-TOPICS-E2E-OK (probes=10, screenshots=6)
python -m compileall -q <7 py-файлов>                                         # 0
node --check web/app.js                                                       # 0
git diff --check                                                              # 0
python -m tests.routes_contract --check                                       # CHECK OK (routes.py не менялся)
```

Проверка на базе `b08b84d96` (отдельный временный worktree):
`tests/test_webapp_evol_w10_sections.py tests/test_webapp_hubs_matrix_ui.py`
→ **8 failed / 59 passed**, тот же набор имён, что и у кандидата (проверено
повторно после освобождения порта) — предсуществующие падения, не регрессия
LP-11-C. Временный base-worktree удалён штатным `git worktree remove`.

## Ограничения и что не проверено

1. **Независимый Browser Use** визуальный прогон — отдельная задача Reviewer;
   здесь только собственный Playwright. Визуальная оценка не заявляется.
2. **Реальные данные/прод** не использованы: только синтетические фикстуры.
3. **Numeric-гард**: claims единиц `episodes|topics` регистрируются, но
   существующий словарь единиц гарда (`сообщений|упоминаний|вхождений`) не
   распознаёт «эпизодов/тем», поэтому автоматически проверяются числовые
   утверждения в «сообщениях»; расширение словаря гарда не делалось, чтобы не
   менять поведение существующих ответов (stories/statistics).
4. `participants` — семантика LP-11-A (участники эпизодов, пересекающих
   период; F2 ревью LP-11-A); UI честно помечает это в строке темы.
5. Страница «Память» — `web/app.js` single-writer: правки ограничены блоком
   тем; конфликтов с MOD-ACL-UX-01 в этом worktree нет.
6. **Чужой застарелый процесс** `PID 34968` (python-харнесс с 30.11,
   `threading.Event().wait()`) слушал `127.0.0.1:8791` и отдавал снапшот
   старого worktree, из-за чего harness'ы на `ui_round1025_matrix.PORT`
   получали чужие байты. Это orphan агентского запуска (ppid=1); процесс
   остановлен, порт 8791 свободен. Мой harness использует ephemeral-порт и
   от общего порта не зависит.
