# UR-C — следующий bounded кластер после UR-12 (решение PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 12:40 +12:00 (2026-11-24 00:40Z).
Режим: read-only инспекция карты и кода `b78c28efe` + запись планировочных документов.
Продукт, тесты, конфиг, `progress_scope.json`, `workflow_state.md` не менялись.
Deploy/SSH/LLM/прод не вызывались. QRNG-файлы и `web/**` не трогались.

Вход: UR-12 bound `5659eb495`; карта 262 = 184 V / 78 P; UR-C 66 = 41 V / 25 P,
PARTIAL 1 (`UR-12.1`).

```json
{
  "decision": "ur_13_memory_types_scale",
  "recorded_at": "2026-11-24",
  "slice": "UR-C",
  "cluster": "UR-13",
  "title": "memory types/identity/scale — proof на существующих хранилищах и bounded reads",
  "rows": ["UR-13", "UR-13.1", "UR-13.4", "UR-13.8", "UR-BAN-03"],
  "base_required": "tip после UR-12 (сейчас b78c28efe)",
  "dispatch_timing": "parallel with QRNG P5A/UI-06 in a separate worktree is safe (файлы не пересекаются)",
  "product_change_expected": "none; при доказанном дефекте — минимальный read-path fix без DDL",
  "architect_required": false,
  "counts_unchanged": {"total": 262, "VERIFIED": 184, "PENDING": 78,
                       "ur_c_verified": 41, "ur_c_pending": 25},
  "rows_expected_after_success": {"total": 262, "VERIFIED": 189, "PENDING": 73,
                                   "ur_c_verified": 46, "ur_c_pending": 20},
  "new_gates": 0,
  "whole_ur_c": false
}
```

## 1. Оставшиеся 25 P и почему UR-13

Скан карты: `UR-12.1` (PARTIAL, UI-удаление), `UR-12.4` (UI), `UR-13/13.1/13.4/13.8` (4),
`UR-21.*` (14), `UR-23.6/23.8` (2), `UR-RES-03`/`UR-09.9` (2), `UR-BAN-03` (1) = 25.

- **UR-21 (14) + 12.1/12.4** — UI/UR-F: `web/app.js` занят QRNG UI-06 (и далее UI-07/P5B),
  нужен Playwright/Browser Use и visual gate. Пока web занят — dispatch запрещён.
- **UR-13-кластер (5)** — последний не-UI продуктовый блок; код и хранилища уже существуют,
  нужен candidate-bound proof: типы памяти/факт-гейт, bounded reads, отсутствие смены
  хранилища/провайдера. Файлы не пересекаются с QRNG → можно параллельно в отдельном worktree.
- **UR-23.6/23.8 (2)** — `pending_reason` устарел; нужен re-triage self-repeat/ledger.
- **UR-RES-03/09.9 (2)** — частично покрыты UR-10/UR-11a; малый proof, но закроет 2 строки.

UR-13 даёт максимум закрытия без UI/QRNG-конфликта и без нового контракта.

## 2. Строки и acceptance (наблюдаемый результат)

| Строка | Сценарий | Наблюдаемо |
|---|---|---|
| `UR-13` | Реальная память на существующем стеке | На temp SQLite (штатная схема) работают FTS/граф-факты/lore/vector-граница через `mca_retrieval_context`; никаких новых хранилищ/провайдеров; PostgreSQL не меняется (static/code-level, production — release-гейт) |
| `UR-13.1` | Хранилища/провайдер прежние | Static: нет нового драйвера/БД/провайдера эмбеддингов; `config`/модель не тронуты; перестройки векторов и переноса нет |
| `UR-13.4` | Типы памяти и факт-гейт | KIND-таксономия (`user_statement/chat_event/bot_statement/summary_inference/external_evidence`) в selection; `claim_envelope`: вопрос/гипотеза/шутка/команда → `rejected`, слова бота → `bot_statement` (finding, не факт); user statement может дать факт |
| `UR-13.8` | Большой объём | Seed ≥20k сообщений: `get_recent_messages` пагинирует (500), `get_smart_window`/FTS/`search_long_term` имеют LIMIT; retrieval находит старое релевантное сообщение без чтения корпуса; фактическое число прочитанных строк ограничено и зафиксировано |
| `UR-BAN-03` | Большое окно ≠ массовая загрузка | Instrumented DB: ни один канал не читает сотни тысяч строк; в payload попадают provenance/цепочка/релевантность, а не механический хвост; лимиты не расширяются |

**Честные ограничения:** «миллионы» буквально не симулируются — proof на большом seed
(≥20k) + инвариант «каждый запрос bounded/LIMIT»; PostgreSQL отдельно не прогоняется
(SQLite — реальный, PG — код-уровень/конфиг). Если proof требует offset-пагинации, которой нет,
— это фиксируется как gap и минимальный read-path fix, а не подмена acceptance.

## 3. Write scope

- **Новый тест (основной объём):** `tests/test_ur_13_memory_types_scale.py`
  - `claim_envelope` факт-гейт (joke/roleplay/question/hypothesis/bot_statement);
  - KIND-таксономия в `build_context_selection`/materializer;
  - сравнительный real-SQLite proof identity-prior (наследует UR-13.6, не переоткрывает);
  - большой seed + instrumented `DatabaseService`/retrieval: LIMIT, paging 500, число
    прочитанных строк, retrieval старше окна;
  - static/конфиг-проверки: нет нового хранилища/провайдера/эмбеддинг-модели.
- **Условный продуктовый фикс** только при доказанном дефекте:
  `services/claim_envelope.py` (гейт типов), `services/mca_retrieval_context.py` (bounded
  reads/identity), `services/database.py` — **только read-query LIMIT/пагинация, без DDL**,
  `services/summary_memory.py` (read-лимиты).
- **Нельзя трогать:** схему/DDL/миграции, модель/провайдер эмбеддингов, переиндексацию,
  `web/**`, `services/param_catalog.py` (QRNG/UR-21), `services/mca_random_source.py`,
  `requirements.txt` (QRNG P5A), промпты/пороги/квоты, второй allocator;
  `progress_scope.json`, `workflow_state.md`, `plans/current_task.md`.

## 4. Зависимости и serialization

- **Семантических блокеров нет:** UR-C-3 доказал real-FTS/identity (09.1/13.6), UR-11a/11b
  закрыли allocator/capacity, UR-12 — summary/watermark. UR-13 использует тот же стек.
- **QRNG:** P5A/UI-06 трогают `mca_random_source.py`, `web/app.js`, `param_catalog.py`,
  `requirements.txt`; UR-13 — `claim_envelope`/`mca_retrieval_context`/`database` read-path.
  Пересечения нет → **допустим параллельный запуск в отдельном worktree**; planning-файлы
  (карта/backlog) сериализуются Orchestrator/PM.
- **UI/Playwright:** не нужны; visual gate не применяется. `UR-12.1`/`UR-12.4` остаются
  в UI-кластере UR-21.
- **Architect:** не нужен — acceptance не меняет хранилища/контракты; при требовании смены
  схемы/провайдера — stop.

## 5. Риски и честные ограничения

| Риск | Мера |
|---|---|
| «Millions» невозможно прогнать в unit | Большой seed + инвариант bounded/LIMIT + фиксация реального числа строк; не заявлять literal scale |
| PG не прогоняется | Static/code-level + SQLite real; production — release-гейт; scope-note в evidence |
| Факт-гейт смешан с extraction LLM | Проверять `claim_envelope` outcome и finding kind детерминированно, без реального LLM |
| Пагинация отсутствует в каком-то канале | Зафиксировать как gap; минимальный read-path fix; при необходимости DDL — stop |
| Дублирование UR-13.6/09.1 | Их доказательства переиспользуются; новые тесты не переоткрывают identity-FTS |
| Тест «доказывает» через fake | Реальный `DatabaseService`/SQLite; fake только внешние LLM/embedding-границы |

## 6. Блокеры vs RFL

- **Блокеров нет.** Параллель с QRNG допустима при отдельном worktree; planning — один writer.
- **RFL/backlog:** `UR12-R1-NB-01/02/03`, `UR11*`, `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`,
  `URC3-*` — без изменений. `UR-12.1`/`UR-12.4`/`UR-21.*` — UI-трек (UR-F).
- **Release-гейт** остаётся красным: 20 PENDING UR-C после успеха + dependency UR-A.

## 7. Альтернативы

| Кластер | Строк | Почему не сейчас |
|---|---|---|
| `UR-21.*` + 12.1/12.4 (UI) | 16 | `web/app.js` занят QRNG UI-06/07; нужен Playwright/UR-F и visual gate |
| `UR-23.6/23.8` | 2 | `pending_reason` устарел; нужен re-triage self-repeat/ledger, возможно поведение |
| `UR-RES-03`/`UR-09.9` | 2 | частично покрыты UR-10/UR-11a; малый proof, меньше выгоды |

## 8. Готовый Builder prompt (черновик)

> Роль: Builder. Инкремент **UR-13 memory types/scale proof** от актуального tip (сейчас
> `b78c28efe`), отдельный worktree, один writer. Строки: `UR-13`, `UR-13.1`, `UR-13.4`,
> `UR-13.8`, `UR-BAN-03`.
> Новый `tests/test_ur_13_memory_types_scale.py`: факт-гейт `claim_envelope`
> (joke/roleplay/question/hypothesis/bot_statement), KIND-таксономия в selection/materializer,
> реальный SQLite с большим seed (≥20k), instrumented bounded reads/LIMIT/paging 500,
> retrieval старше окна, static-проверка «хранилища/провайдер прежние».
> Продуктовый фикс — только при доказанном дефекте, только read-path
> (`claim_envelope.py`/`mca_retrieval_context.py`/`database.py` без DDL/`summary_memory.py`).
> Запрещено: схема/DDL/миграции, эмбеддинги/провайдер, `web/**`, `param_catalog.py`,
> `mca_random_source.py`, `requirements.txt`, промпты/пороги, второй allocator, owner QA.
> DoD: новые тесты + 327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12/UR-11b 15/UR-10 7/UR-12 8
> зелёные; `py_compile`/`diff --check` 0; evidence `evidence/ur-13/builder-2026-11-24.md`.
> Если нужен DDL/провайдер/UI — **stop** и отчёт.
