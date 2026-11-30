# LP-11-B TOPIC-CONSOLIDATION — независимое ревью r1

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION** — кандидат годится для сборки релиза
как есть; ниже шесть неблокирующих находок (F1–F6), из них F1 рекомендуется
закрыть отдельной задачей до роста архива/включения на большем объёме.

- Кандидат: `e06436701cdfe3e4464e53e3e5e9ea8f64165122` (`feat/lp-11-b-topic-consolidation`)
- База: `b08b84d966817eba00a5a8d7780e7f72c52a67c5` (production 2.58.281, включает LP-11-A)
- Worktree: `.../c742e4de9e92c489/lp-11-b-topic-consolidation-139c98367762-9b2a08fe`
  (на момент ревью чистый, один коммит над базой)
- Ревью read-only: без deploy/push/SSH, без правок продукта, тестов и планов.
  Код читался из worktree кандидата: рабочее дерево канонического репозитория
  находится на другой, более старой линии (`pre-asap2-2.58.33`), поэтому
  сверка исходников велась по кандидату/базе, а канонический репозиторий
  использовался только как общий Git-каталог ветвей.

## 1. Идентичность и поверхность изменений

`git diff --name-status b08b84d96 e06436701` — ровно 7 заявленных путей:

```
A plans/features/epic-living-personality/evidence/lp11b-topic-consolidation-2026-12-01.md
M services/mca_exploration.py
M services/mca_gates.py
M services/memory_maintenance.py
A services/memory_topic_jobs.py
A tests/test_lp11b_memory_topic_consolidation.py
M tests/test_p0_scheduler_loop.py
```

- `git diff --stat`: 1882 добавления, 5 удалений; единственный содержательный
  вычет — заменённая строка `extractor_version = excluded...` в `merge_coverage`
  (обёрнута в `CASE WHEN ?`, поведение по умолчанию сохранено).
- `git diff --check` → exit 0. `python -m compileall -q services tests` → exit 0.
- Не тронуты: `web/app.js`, `services/tool_router.py`, `services/tool_schemas.py`,
  model routing (`services/model_slots.py`), prompt builders, `media/`,
  `config/settings.py` и значения настроек, `plans/progress_scope.json`,
  `plans/workflow_state.md`. Удалённых тестов/файлов нет.
- Локально `origin/feat/lp-11-b-topic-consolidation` отсутствует; живое
  состояние GitHub без сети не проверялось.

## 2. Контракт (по фактическому коду)

- **Нормализация/ключ темы.** `services/memory_topic_jobs.py:103-133`: NFKC,
  схлопывание пробелов, обрезка обрамляющей пунктуации, `casefold`, `ё→е`,
  display ≤ `LABEL_MAX_CHARS=120` (< лимита LP-11-A 200), `topic_key =
  t1- + sha1("topic-label-v1:"+key)[:20]`. Одинаковая метка в одном чате даёт
  один ключ; `UNIQUE(chat_id, topic_key)` в LP-11-A
  (`services/memory_topics.py:88-105`) не даёт второй строки.
- **Дубль метки → существующая тема.** `TopicIndex` (`:185-239`) строит
  нормализованное имя → каноническую (не merged) строку; при историческом
  дубле имён детерминированно побеждает старейшая строка, имя существующей
  темы не переименовывается. `resolve_assignments` (`:361-391`) не создаёт
  новую тему для известной метки.
- **merged-into роутинг.** `_canonical` (`:209-225`) разворачивает цепочку
  merged ≤10; ссылка пишется через `memory_topics.link_episode`, который сам
  разрешает merged → канонический `topic_id` (`services/memory_topics.py:409-411`).
  Тест `test_label_matching_merged_topic_links_to_canonical_id` и probe
  подтверждают: активная строка одна, ссылка на канонический id.
- **multi_topic.** `:452-481` — по ссылке на каждую тему эпизода; повторы
  метки в одном ответе схлопываются (`:374-381`); строки-дубли невозможны
  из-за `UNIQUE(topic_id, link_key)` (`services/memory_topics.py:107-123`).
- **Выборка/возобновление.** `_fetch_batch` (`:396-416`) — keyset
  `(event_start_ts, episode_id)` без OFFSET, `NOT EXISTS` по
  `mca_topic_links(chat_id, episode_id)`; `trim_batch` (`:419-430`) режет по
  `BATCH_MAX_EPISODES=40`/`BATCH_MAX_CHARS=24000`, минимум один эпизод;
  курсор = последний обработанный (`:433-436`), пишется в `task_jobs.payload`
  только после применения пачки (`:783-785`). `batch_input_hash` (`:144-147`)
  + `already_applied` (`:439-447`) — защитный маркер того же входа на той же
  позиции. Probe: прерывание после применённой пачки продолжает с `e2`, а не
  с нуля; граничный эпизод не пропускается.
- **Сбой провайдера.** `:721-744`: ответ провайдера получается ДО записи,
  поэтому провайдерский сбой не может «половинить» пачку; `errors++`,
  `last_reason=model_unavailable`, курсор двигается, остальные пачки идут;
  финал `paused` + `reason_code=topic_consolidation_partial` + счётчики в
  `result_ref` (`:624-640`, `:702-710`). Не ложный `completed`.
- **По одной LLM-пачке.** `_call_llm` (`:650-661`) — один вызов на пачку,
  `temperature=0.0`, `task_call_kwargs("mca.exploration")` (service-роль,
  model routing не менялся); промпт получает только `episode_id/title/summary`
  пачки и словарь существующих имён. Вызовов на сообщение и эмбеддингов нет
  (статический тест `:704-721`, probe).
- **Event loop.** Весь путь async, тяжёлых CPU-блоков нет; тест
  `test_job_keeps_event_loop_responsive_while_llm_waits` и конкурентный probe
  подтвердили отзывчивость цикла.
- **Пакет сна.** Джоб зарегистрирован только в обслуживании
  (`services/memory_maintenance.py:541-553`), в dream/deep-sleep не добавлен;
  `tests/test_mca17_sleep_memory_workers_round1050.py` проходит.

## 3. Безопасность данных

- Запись только существующими путями: `upsert_topic`/`link_episode`
  (LP-11-A), `mca_exploration.merge_coverage`, `task_jobs.payload` (checkpoint
  `:610-622`). Прямых INSERT/UPDATE в реестр/ссылки/эпизоды нет
  (`Select-String INSERT|UPDATE|DELETE|CREATE` по модулю — только checkpoint).
- Нового DDL/миграции/схемной версии нет; тест `:716-721` запрещает
  `CREATE TABLE` в модуле. `merge_coverage` — additive kw-only параметр
  `preserve_extractor_version=False` (`services/mca_exploration.py:766-800`),
  единственный production-вызывающий (`:1143-1148`) передаёт прежние
  аргументы и получает прежнее поведение; `tests/test_mca10b...block_b` и
  DB-набор проходят.
- Coverage: `refresh_coverage` (`:524-573`) берёт `msgs_total =
  max(фактические сообщения месяца, записанный total)` — записанное значение
  не понижается; `verified_unique = min(уникальные ключи, total)`;
  `preserve_extractor_version=True` не подменяет непустую версию архивного
  экстрактора. Probe: строка `(msgs_total=10, verified=8, episodes=4,
  extractor_version="mca05-v1")` после прогона не изменилась.
- Двойного учёта нет: модуль только создаёт ссылки; агрегаты считает LP-11-A
  по различным ID. Probe multi-topic: 1 эпизод → 2 ссылки, дублей нет.
- R17: в логи уходят только `chat_id`/счётчики/причины; сырого текста
  эпизодов и summary в логах нет; `result_ref` — только counters/reason.

## 4. Пределы и гейт

- `BATCH_MAX_EPISODES=40`, `BATCH_MAX_CHARS=24000` — технический backpressure
  по контексту провайдера, не продуктовая квота. Один эпизод длиннее лимита
  уходит целиком: probe с summary 30 000 символов → отправлено 30 084 символа,
  текст присутствует полностью (обрезки контента нет). `PROMPT_EXISTING_NAMES_MAX_CHARS=4000`
  ограничивает словарь имён (данные, не инструкции); write-путь всё равно
  сводит метки по нормализованному ключу.
- Интервал 900 с, `max_instances=1`, `coalesce=True`,
  `misfire_grace_time=60` (`memory_maintenance.py:187,541-553`); контрактный
  тест `tests/test_p0_scheduler_loop.py:551` перечисляет реально
  зарегистрированные джобы (добавление строки не маскирует пропуски).
- Гейт `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` (`services/mca_gates.py:1252-1265`)
  читается `_env_flag(..., True)` на каждом заходе; атрибута в
  `config/settings.py` нет, поэтому заводское значение — **ON** (PET_PROJECT).
  OFF — реальный аварийный путь: `tick` и тик обслуживания выходят до любого
  SQL/LLM (`memory_topic_jobs.py:866-868`, `memory_maintenance.py:771-775`);
  probe с `=off` → 0 вызовов `db.db.execute`, 0 LLM.
- Пользовательские/чатовые настройки не сбрасываются: изменений настроек в
  diff нет, гейт не пишет конфигурацию.

## 5. Тесты (измерено)

Python: `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0),
cwd = worktree кандидата. Базовые прогоны — в отдельном временном worktree
на `b08b84d96` (создан и удалён после проверки).

| Прогон | Кандидат | База `b08b84d96` |
|---|---|---|
| `tests/test_lp11b_memory_topic_consolidation.py` | **23 passed** | (файла нет) |
| 6 файлов (LP-11-B + dream/MCA17 + LP-11-A + communities + mca10b + scheduler) | **113 passed** | — |
| DB/миграции (6 файлов) | **188 passed, 7 failed** | **188 passed, 7 failed** (те же имена) |
| `tests/test_memory_maintenance.py` | **8 passed, 12 failed** | **8 passed, 12 failed** (те же) |
| task_supervisor/dossier/episodes/sleep/heartbeat (10 файлов) | **307 passed, 10 failed** | **307 passed, 10 failed** (те же) |
| registry/invariants/param-audit/deep_sleep (10 файлов) | **203 passed, 10 failed** | **203 passed, 10 failed** (те же) |
| LP-11-A + scheduler на базе | — | **21 passed** |

Все падения идентичны на базе и не связаны с diff: пины `max(migration_steps)==48`
(после LP-11-A база 51), `len(pc.REGISTRY)==668` (факт 674), фикстуры fake-LLM
без `role=` в `summary_memory`/`memory_maintenance`, статический AST-скан
`.commit()` (падает на базе). Ни один тест не удалён и не ослаблен; в
`test_p0_scheduler_loop.py` только +1 строка контракта.

## 6. Независимые проверки (вне тестов Builder, без коммита проб)

Написанные probe-скрипты жили в `%TEMP%\opencode` и удалены после прогона.

1. **Конкурентные тики одного чата.** Два `tick` через `asyncio.gather` →
   1 LLM-вызов, 2 ссылки, 1 job; второй тик вернул `running`, дублей нет.
2. **Сбой посреди apply.** Искусственная ошибка на 2-й ссылке: применена 1 из
   3, job `paused`/`topic_consolidation_partial`; повторный прогон дослал
   `e2,e3` → 3 ссылки, 0 дублей строк (самовосстановление).
3. **Неразмеченные эпизоды.** Валидный ответ с пустыми `topics`: естественная
   последовательность тиков `0/900/1800/2700/3601/4500/7202 с` → вызовы
   `1,1,1,1,2,2,3`, ссылок 0. Backoff 1 ч работает, но повторы продолжаются
   бесконечно (F1).
4. **Граница resume.** `BATCH_MAX_EPISODES=1`, курсор после 1-й пачки,
   requeue → `completed`, пачки `[e1],[e2],[e3]`, 3 различных эпизода, 0 дублей.
5. **Stale running.** Задача `running` со старым heartbeat → `ensure_job`
   вернул тот же job, resume с курсора → `completed`, 3 ссылки, без перезапуска.
6. **Гейт OFF.** `db.db.execute` обёрнут счётчиком → 0 SQL, 0 LLM.

## 7. Находки

**F1 (non-blocking, рекомендуется до роста архива).** Эпизоды, на которые
модель вернула пустой список тем, не получают durable-маркера «обработано»:
новый job каждого тика начинается с курсора 0 и снова отправляет их в LLM.
Expected: обработанный эпизод не переразмечается повторно. Actual (probe 3):
один и тот же эпизод уходит в провайдера каждый час, ссылок 0. Влияние
ограничено числом неразмеченных эпизодов (в проде на 16.11.2026 было 206
`mca_episodes` — `plans/reports/p0-prod-disk-2026-11-16.md:51`), поэтому при
текущем масштабе это умеренный расход, а не инцидент. Рекомендация: durable
маркер попытки/водяной знак (например, переиспользовать paused-job с его
курсором или хранить набор attempted-id/hash в payload) либо явно ограниченный
reason-based retry. Утверждение evidence «курсор сдвигается (не бесконечный
повтор)» верно только внутри одного прогона.

**F2 (non-blocking).** Пачка не является одной транзакцией: `apply_batch`
(`:452-481`) вызывает `upsert_topic`/`link_episode`, каждый — отдельный
`write_transaction`. Сбой provider'а не половинит пачку (LLM вызывается до
записи), но сбой БД посреди apply оставляет часть ссылок (probe 2: 1 из 3).
Курсор при этом двигается, а следующий job добирает остаток по `NOT EXISTS`;
дублей нет. Формулировку evidence «per-batch transaction» следует понимать как
«provider failure не применяет пачку», а не атомарность БД.

**F3 (non-blocking).** Исключение в `_checkpoint` (`:785`) не переводит job в
терминальный статус: задача остаётся `running`, тик логирует ошибку; следующий
тик через stale-requeue её подхватывает. Если незалинкованных эпизодов не
осталось, «зомби» `running` висит до появления новой работы/внешнего recovery.
Данных не теряет; влияет на диагностику.

**F4 (non-blocking).** Интервал 900 с продублирован: `memory_maintenance.py:187`
и `memory_topic_jobs.py:87` (второй не используется планировщиком) — риск
рассинхронизации при будущем изменении.

**F5 (non-blocking).** in-memory backoff `_retry_after` (`:96-98`) сбрасывается
рестартом: после перезапуска возможен один немедленный повтор (честно
указано в evidence).

**F6 (non-blocking).** `mca_archive_coverage` получает `episodes`/`verified_unique`
как нижнюю оценку по текущей пачке (MAX-upsert не понижает). На выбор
archive_sample это не влияет (`compute_chat_coverage` считает по
`smart_messages`/эпизодам, а не по этой таблице); `_extractor_version_changed`
читает только версию, непустая сохраняется. Семантика соответствует плану
(«coverage только через merge_coverage»).

## 8. Интеграция

- Регистрация в `MemoryMaintenanceService`: `max_instances=1`, `coalesce=True`,
  grace 60 с, всегда; гейт читается на каждом заходе, тик асинхронный.
- `merge_coverage`: один production-вызывающий, поведение по умолчанию
  байт-в-байт; контрактные тесты mca10b проходят.
- Одновременность: запись идёт через single-writer транзакции; per-chat
  coalesce key `memory.topics.consolidate:<chat_id>` + уникальный частичный
  индекс `task_jobs` не допускают двух активных job одного чата; ключи тем
  детерминированы, поэтому два прогона не создают вторую строку темы.
  LP-11-C (`feat/lp-11-c-topic-consumers`) не имеет коммитов над базой и по
  плану read-only; общих курсоров с другими memory-джобами нет.
- Деплой/пуш не выполнялись; production-идентичность не проверялась.

## 9. Честные пробелы

- Живой вызов провайдера не выполнялся: поведение LLM проверено фиксированным
  fake-LLM; качество формулировок тем — субъективно и не является гейтом.
- Эффективное production-значение `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED`
  (env/.env/systemd) до деплоя недоступно; при выкате нужно проверить
  effective-state и первые тики.
- Реальное число `mca_episodes` взято из отчёта 16.11.2026 (206), не из
  production-БД в этом ревью.
- UI/query-path — вне LP-11-B (LP-11-C).