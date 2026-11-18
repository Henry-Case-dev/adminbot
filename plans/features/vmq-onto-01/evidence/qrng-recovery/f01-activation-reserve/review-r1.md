# F-01: независимое ревью R1 (activation self-check batch scope)

**Кандидат:** `fix/qrng-activation-reserve`, tip `15ca32f3d60a891a7e2427b644edfb76b268c697`
(evidence), продуктовый коммит `00d9ce3f84b4b83126d3f5544268c627e82df13c`.
**База (deployed 2.58.217):** `f68e7631dede326995b985bf8c3849d62def1bcb`, content `b6c9bb0b`, schema 48.
**Окружение ревью:** собственный чистый worktree (detached) от точного tip; Python 3.12.0,
pytest 9.1.1, Windows; только temp SQLite + инжектированный HTTP, без сети/прода.
**Вердикт: APPROVED FOR INTEGRATION** (блокеров нет; 3 неблокирующих backlog-замечания).

**Дефект (F-01 из delta-review 2.58.217):** self-check активации мог израсходовать более старую
LfDR/NULL-партию, а `mca_random_state.activation_batch_id` называл только что зачисленную ANU-партию.

## 1. Что фактически прочитано

| Файл / место | Что проверено |
|---|---|
| `services/mca_random_source.py:1248-1260` | `RandomStore._batch_clause`: `None -> ""`; пустая/whitespace строка -> `" AND 0"`; иначе `" AND batch_id = ?"` (параметризовано) |
| `services/mca_random_source.py:1347-1406` | `reserve_chunk(..., batch_id=None)`: keyword-only, аддитивный; порядок params = fingerprint, provider, batch; SQL `WHERE reserved_upto < length` + фильтры; watermark-транзакция не изменена |
| `services/mca_random_source.py:2761-2803` | `_confirm_activation`: резерв строго `batch_id=str(batch_id)`; guard сравнения `item.batch_id`; адаптер строится из consumed item; state пишется только после непустого `pick` |
| `services/mca_random_source.py:2831-2897` | `activate()`: путь отказа `validation_failed` / `deposited=false` (:2885-2892) не изменён |
| `services/mca_random_source.py:3231-3243` | `_do_refill` -> `_confirm_activation(batch_id)` (второй прод-вызов) |
| `services/mca_random_source.py:3580-3609` | единственный другой caller `reserve_chunk` (dream chunk) без `batch_id` |
| `services/mca_random_source.py:1838-1918` | `CoreDreamRandomSource.pick` пишет журнал из `self.provider` / `self.batch_id`, т.е. из фактически выданного item |
| `services/database.py:2714-2753` | `write_transaction` single-writer lock (`asyncio.Lock`), атомарность watermark+journal |
| `tests/test_qrng_f01_activation_batch_scope.py` | 4 теста: смешанные партии, негатив, single-batch baseline, store API |
| `plans/.../f01-activation-reserve/{implementation.md,tests.json,red-base.txt,mutations.json,mutation_probe.py}` | точность evidence |

Grep по репозиторию: `RandomStore` один, `def reserve_chunk` один; фейковых/duck-typed store с
`reserve_chunk` в тестах нет, поэтому новый keyword не ломает внешних реализаций. Diff
`00d9ce3f8..15ca32f3d` по `services/` и `tests/` пуст (evidence-коммит ничего продуктового не меняет).

## 2. Собственные прогоны (независимо, из своего worktree)

| Команда | Результат |
|---|---|
| `python -m pytest tests/test_qrng_f01_activation_batch_scope.py -q --tb=short` | **4 passed** (7.74 s) |
| 16 файлов random/P1/P2/P3/blocks A-E/QND/JS (набор 314) | **314 passed** (37.29 s) |
| mandatory 24-файловый набор 2.58.210/2.58.217 | **386 passed** (30.78 s) |
| schema/apps 197 (`mca10b blocks a-d`, `evol014`, `mca14_schema...`, `round1025_f8`, `mca23`) | **197 passed** (34.76 s) |
| RED на чистой базе `f68e7631d` + только новый тест-файл | **3 failed, 1 passed** (7.77 s); node ids и причины совпадают с `red-base.txt` (LfDR израсходован, ANU `(0,0)`; негатив вернул `True`; `TypeError: batch_id`) |
| `sha256` продукта / теста | `0827075a...d58111` / `fb7f6951...acc09a`, совпало с `tests.json` |
| `git diff --check f68e7631d..15ca32f3d` | rc=0 |

### Свои мутации (2, обе убиты)

1. **MUT-A: call site игнорирует точную партию** (`batch_id=str(batch_id)` -> `batch_id=None`, :2773):
   **2 failed / 2 passed**; падают mixed-batch (`assert (1, 0) == (0, 0)`: израсходован LfDR) и
   негативный тест. Важно: guard при этом остаётся, т.е. чужое значение уже израсходовано, но state
   не записан; guard защищает атрибуцию, а не расход.
2. **MUT-B: пустая строка -> unscoped** (`return " AND 0"` -> `return ""`, :1258-1259):
   **1 failed / 3 passed**; падает `test_reserve_chunk_batch_scope_exact_and_empty_safe`
   (`ReservedChunkValue(provider="lfdr") == []`). Пустой batch_id не может молча стать "любой".

Обе мутации откачены, sha256 продукта восстановлен (`0827075a...`), `git status` чист.

### Собственный контрактный челлендж (не покрыт тестами кандидата)

Стаб-store возвращает `ReservedChunkValue(batch_id="foreign-batch")` на запрос `"target-batch"`:
`_confirm_activation` -> `returned False`, `reserve_chunk` вызван ровно с `["target-batch"]`,
`write_state` не вызван ни разу. Guard работает как заявлено (:2777-2780). Проверено скриптом во
временном каталоге, в репозиторий не добавлялся.

## 3. Проверка инвариантов

1. **Аддитивность.** `batch_id=None` по умолчанию; единственный прод-вызов без него: dream chunk
   (:3589). Тест store прямо утверждает, что legacy-вызов возвращает самую старую партию (LfDR),
   т.е. прежний порядок сохранён. Порядок SQL-параметров совпадает с порядком предикатов.
2. **Только что зачисленная партия.** `insert_batch` всегда создаёт новый uuid-ряд (INSERT OR
   IGNORE по уникальному id), `_confirm_activation` фильтрует строго по нему; другой запас
   израсходовать невозможно (AND batch_id). `config_fingerprint` берётся из того же hot-setting, что
   и при вставке; при смене ключа между insert и confirm поведение fail-closed (честный отказ).
3. **Атрибуция.** `activation_batch_id=str(batch_id)` пишется только после непустого `pick`; guard
   гарантирует `batch_id == item.batch_id`, журнал берёт `provider/batch_id` из item, поэтому state и
   журнал не могут разойтись.
4. **Отказ.** Нет значения в целевой партии -> `reserve_chunk` вернул `[]` -> `False` до `pick`,
   без journal и без `write_state`; `activate()` отдаёт неизменённую ветку `validation_failed` /
   `deposited=false`. Чужая партия не расходуется (проверено тестом и мутацией MUT-B).
5. **Конкурентность.** Два параллельных `activate()` вставляют разные партии и резервируют каждая
   свою (single-writer lock в `write_transaction`); перекрёстного расхода нет. Повторный confirm по
   уже исчерпанной партии -> `False` (нет двойного расхода). Deadlock/новых блокировок нет.
6. **Данные/конфиг/безопасность.** DDL 0, schema 48, миграций нет, второго store нет, новых флагов
   и версии нет, ключ по-прежнему не покидает сервис (`sha256[:12]`), секретов в evidence нет.
7. **UI/UX.** Изменение не затрагивает визуальный вывод или интерактив (SQL-предикат + внутренний
   self-check), поэтому Playwright/Browser Use для этого среза не применимы; UI-контракт не менялся.

## 4. Замечания (все неблокирующие, BACKLOG_ONLY)

| # | Severity | Место | Суть / воспроизведение / ожидание-факт | Disposition |
|---|---|---|---|---|
| B1 | low (test-only) | `services/mca_random_source.py:2777-2780` | Guard не имеет прямого теста: при корректном scope он недостижим, а "удаление guard" без удаления scope не ловится. Ожидание: стаб-store с чужой партией -> `False`, `write_state` не вызван. Факт: тесты кандидата такой кейс не содержат (мой стаб-прогон прошёл). | backlog (добавить unit на guard) |
| B2 | low (test-only) | `services/mca_random_source.py:2884-2892` | Новая ветка `_confirm_activation=False` в публичном `activate()` не проверяется отдельным тестом (`validation_failed`, `deposited=false`, нет `activated_at`). Ветка не изменена кандидатом, смежный тест `test_mca10a...block_b:332-348` покрывает другой путь отказа. | backlog |
| B3 | nit | `:1257` vs `:1277` | Асимметрия нормализации: `_batch_clause` делает `strip()`, guard сравнивает не strip-значение. Направление fail-safe (отказ), id внутренний uuid hex, практического эффекта нет. | backlog/nit |

Иных IN_SCOPE/CRITICAL_OUT_OF_SCOPE дефектов не найдено. Наблюдение вне скоупа (не дефект
кандидата, задачей не заводится): `_do_refill` (:3236) игнорирует результат `_confirm_activation` и
возвращает `ok=True`; поведение pre-existing и данным фиксом не ухудшено.

## 5. Ответы на вопросы

**(a) Минимальный корректный механизм?** Да. Точный `batch_id` это минимальный предикат, который
закрывает именно F-01; `provider_ids` недостаточно (старая ANU-партия того же провайдера всё ещё
прошла бы), а отдельный метод/store дублировал бы существующий путь. Keyword-only default `None`
сохраняет всех текущих вызывающих; альтернативы не дают меньшей поверхности.

**(b) Является ли contract guard частью инварианта?** Инвариант "state/journal называют реально
израсходованную партию" обеспечивает SQL-scope; guard это дешёвая защита от нарушения контракта
store, и он не предотвращает расход чужого значения (оно резервируется до проверки, что подтверждено
MUT-A). Поэтому guard корректен как defense-in-depth, но описывать его как защиту от consumption
нельзя; в документации кандидата формулировка именно про подтверждение активации, это точно.

**(c) Приемлем ли прямой негативный тест?** Да. Он вызывает ту же прод-функцию, что и оба реальных
вызывающих, а публичный путь не может оставить свежевставленную партию исчерпанной без сбоя между
insert и self-check; это честно зафиксировано в `implementation.md`/`tests.json`. Ограничение
описано в B2 (публичная ветка отказа не проверена напрямую).

**(d) Закрывает ли F-01 и что осталось недоказанным?** Backlog-пункт F-01 (ошибочная атрибуция
self-check) закрывается: на базе дефект воспроизведён, на кандидате исчезает, покрыт тестами и
мутациями. Недоказанным остаётся то, что и раньше: живая активация с реальным ANU-ключом по сети и
effective-state на production после деплоя (нужен реальный прогон/деплой, не этот
static/runtime-кандидат); pre-existing окно потери значения между `reserve_chunk` и flush журнала;
pre-existing семантика `_do_refill`. Версия/схема не менялись, поэтому интеграция это решение
Orchestrator/DevOps, не часть этого вердикта. Деплой я не выполнял.

## 6. Ограничения этого ревью

- Runtime-проверки: temp SQLite и инжектированный HTTP; реальная сеть/ANU/production не
  использовались (совпадает с заявленными ограничениями evidence).
- Полный webapp/JS-набор не перезапускался: изменение не касается webapp/UI, а обязательные
  random/schema-наборы (314/386/197) прогнаны.
- Evidence проверено выборочно-полно: sha256, numstat, RED-прогон, мутации, отсутствие секретов,
  удаление base-worktree (`...fix-qrng-activation-reserve-ba-ee1ed27f...` отсутствует на диске).
