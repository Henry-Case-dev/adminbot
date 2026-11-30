# Release 2.58.282 — независимое delta-ревью r1 (LP-11-B assembly)

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.**

Ревью точного кандидата как сборки уже одобренного LP-11-B и решения о риске выката.
Одобренный артефакт LP-11-B (`e06436701…`, review `de7a9a3d7`, patch SHA-256 `4a2a1eb8…`)
не пересматривается: проверено, что релиз — это ровно он + version-only + docs.

- Кандидат продукта: `1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c`, tree `00612760890a7792037d7f7506f30c9e63580d71`
- Evidence tip: `e864e3e7b23907dad89e8ea426c85c06a84a72e4` (только `plans/reports/release-2.58.282-assembly.md`)
- База/прод: `b08b84d966817eba00a5a8d7780e7f72c52a67c5` (2.58.281)
- Worktree: `...\c742e4de9e92c489\release-2-58-282-lp11b-5ec1101c65ec-71165bee` (чистый до и после проверки)
- Режим: read-only; deploy/SSH/push/правок продукта не выполнялось.

## 1. Композиция (подтверждено)

`git diff --name-status b08b84d96 1682bcbdc` — ровно 12 путей = 7 LP-11-B + 5 version-файлов:

```
M config/settings.py
M plans/docs/param-registry-round1025.meta.md
A plans/features/epic-living-personality/evidence/lp11b-topic-consolidation-2026-12-01.md
M services/mca_exploration.py
M services/mca_gates.py
M services/memory_maintenance.py
A services/memory_topic_jobs.py
A tests/test_lp11b_memory_topic_consolidation.py
M tests/test_p0_scheduler_loop.py
M tests/test_q07_field_stats.py
M tools/ui_mod_acl_m4b2_status_e2e.py
M tools/ui_mod_acl_m4b3_status_e2e.py
```

- `c07985d5c` (cherry-pick) имеет единственного родителя `b08b84d96`; tree `7f7fb2ed01ce7f0d8daa4734ae56ed8fa55dec03` совпадает с `e06436701^{tree}` — ручных правок продукта нет вообще.
- Все 7 blob'ов в `c07985d5c` побайтно равны `e06436701` (`mca_exploration.py a6f7a8f79`, `mca_gates.py 1a5d8d0d4`, `memory_maintenance.py 496308696`, `memory_topic_jobs.py 270fe7214`, `test_lp11b… 2e6364191`, `test_p0_scheduler_loop.py 64932a0b0`, evidence `cf268e5bf`).
- `git diff b08b84d96..c07985d5c` = 94623 байта, SHA-256 `8a96b75926b89ce978bcffa845b00f88b4f2dad4e8df445baf2aa64e10952bc1`; diff `b08b84d96..e06436701` — те же байты/хэш (сравнение в Python, `x == y` → True). `git hash-object` обоих потоков = `edf98aa7bca51528975f7830e69c2d1af8d6353c` — заявленные в evidence значения воспроизведены.
- Ветка `feat/lp-11-b-topic-consolidation` указывает на `e06436701`; её родитель — база; ветка не pushed (как и заявлено).
- `git diff --name-status 1682bcbdc e864e3e7b` = только `A plans/reports/release-2.58.282-assembly.md`.

## 2. Версия

5 файлов / 9 вхождений (1 / 1 / 3 / 3 / 1) — тот же набор и тот же numstat, что у базового bump `b08b84d96`. Проверено построчно: каждое из 9 изменений — только замена `2.58.281` → `2.58.282`, других изменённых байтов нет; в этих файлах 0 вхождений `2.58.281` и 9 вхождений `2.58.282`. Runtime: `from config.settings import APP_VERSION` → `2.58.282`.

## 3. Тесты и независимые проверки

Python: `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (3.12), cwd = worktree кандидата.

| Проверка | Результат (измерено) |
| --- | --- |
| `pytest tests/test_lp11b_memory_topic_consolidation.py -q` | **23 passed** (4.97 s) |
| `pytest tests/test_lp11a_memory_topics.py -q` | **9 passed** (4.45 s) |
| `pytest tests/test_p0_scheduler_loop.py -q` | **12 passed** (13.31 s) |
| `python -m compileall -q services` | exit `0` |
| `git diff --check b08b84d96 HEAD` | exit `0` |
| `APP_VERSION` | `2.58.282` |

Тесты не удалены и не ослаблены: удалённые строки в `tests/` — только версионные (`config_version`/`Прод-база`), в `test_p0_scheduler_loop.py` добавлена 1 строка контракта. Оракул независим от реализации для ключевых контрактов: проверяются строки БД (`mca_topics`/`mca_topic_links`/`task_jobs`), отсутствие повторных LLM-вызовов, spy на `merge_coverage`; сломанная реализация такие assert'ы не пройдёт.

`tests/test_memory_maintenance.py`: **8 passed, 12 failed** — это известные base-pre-existing падения (`MergeLLM.generate() got an unexpected keyword argument 'role'`, `services/memory_maintenance.py:1312`); путь не затронут diff'ом, набор и причина совпадают с зафиксированными в `lp-11-b-review-r1.md` §5 (сравнение с базой переиспользовано, не перезапускалось мной).

Независимые probe (вне тестов Builder, `%TEMP%\opencode`, удалены после прогона):

1. **Сбой провайдера, частичная семантика.** `BATCH_MAX_EPISODES=1`, 3 эпизода, 1-й вызов → `TimeoutError`: пачки 2–3 применены (ссылки `e2,e3`), job `paused`/`topic_consolidation_partial`, counters `errors=1, unresolved=2`; повтор после backoff размечает только `e1` → 3 ссылки, 1 тема, дублей нет.
2. **Идемпотентность.** После успешного прогона 5 последующих тиков → `jobs == []`, 0 дополнительных LLM-вызовов, число ссылок стабильно (3). `ensure_job` дважды → тот же `job_id` (coalescing).
3. **Пустые темы (F1).** Валидный ответ `topics: []` на 3 эпизода: 1 LLM-вызов и 1 новый `task_jobs`-ряд на тик (`t0`, `t+3601`, `t+7201`); `t+900` → `deferred=1`, вызовов не прибавилось. То есть при неразмеченных эпизодах повтор идёт каждый час (F1), но с ограниченной часовой частотой.

## 4. Риск выката

- **Схема/DDL:** не меняются. `_SCHEMA_VERSION_MEMORY_TOPICS = 51` и `migration_steps()` в диапазоне не тронуты (в diff нет DDL/user_version); таблицы `mca_topics`/`mca_topic_links` уже есть в базе (LP-11-A, v51) и в `b08b84d96` доступен весь read-path (`list_topics`, `topic_metrics`).
- **Зависимости/config/prompt/media:** без изменений; новых pip-зависимостей нет, `config/settings.py` изменён только версией. Новый системный промпт живёт внутри нового модуля (не замена существующего).
- **Новый джоб и гейт.** `memory_topic_consolidation_tick` регистрируется всегда (`services/memory_maintenance.py:187,385,546-553`; `max_instances=1`, `coalesce=True`, grace 60 с, интервал 900 с); гейт `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` резолвится на каждом заходе через `_env_flag(..., True)` (`services/mca_gates.py:1258-1265`), атрибута в settings нет → заводское значение **ON** (PET_PROJECT). OFF → 0 SQL/0 LLM.
- **Масштаб.** Документированный прод-объём — 206 `mca_episodes` на 16.11.2026 (`plans/reports/p0-prod-disk-2026-11-16.md:51`). Первый проход ≈ `ceil(N/40)` LLM-вызовов на чат (6 при 206), по одному на пачку, без вызовов на сообщение; при 1–2 чатах это малый объём. Длительность ограничена бэклогом, параллельных проходов нет. После разметки новых эпизодов работа прекращается (`_chat_ids_with_work` возвращает пусто).
- **Худший случай (унаследованный F1).** Если модель возвращает пустые/нечитаемые ответы, неразмеченные эпизоды повторяются каждый час: ≤ `ceil(N/40)` вызовов и 1 `task_jobs`-ряд на чат в час (probe 3). Терминальные строки `task_jobs` этим релизом не компактируются (у `TaskJobStore.prune`, `services/task_supervisor.py:946`, нет прод-вызова; `disk_retention` про `task_jobs` не знает) → до ~24 строк/сутки/чат в худшем случае. Это не блокер при текущем масштабе, но это именно тот «unbounded hourly repeat», который надо увидеть на postdeploy.
- **R17/приватность.** Новый исходящий поток — title/summary эпизодов в уже используемый LLM-провайдер (по плану §11.3); в логи уходят только `chat_id`/счётчики/причины.

## 5. Откат

Код-only откат на `b08b84d96` (2.58.281) достаточен:

- Схема/данные не мигрируются, восстанавливать БД не нужно. Записи релиза аддитивны: `mca_topics`/`mca_topic_links` (таблицы и read-path есть в базе), `mca_archive_coverage` через MAX-upsert (значения не понижаются), `task_jobs` — строки нового kind.
- Строки `task_jobs` с kind `memory.topics.consolidate` в базе инертны: подсистемы выбирают задачи по своему kind, generic-исполнителя чужих kind нет. Возможны подвисшие `queued`/`running`/`paused` строки — они ничего не запускают и не мешают; при повторном выкате `ensure_job` их подхватит.
- Остаются созданные темы/ссылки — валидные строки v51, читаемые базой; удалять их при откате не требуется.
- Практический порядок: `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED=off` + restart (остановить тик) → выкладка `b08b84d96` + restart → проверка identity/health. Флаг можно не выставлять, если выкладка мгновенная.

## 6. Точность evidence

`plans/reports/release-2.58.282-assembly.md` в основном точен: identity, 12 путей, blob'ы, 94623/`8a96b759…`, `hash-object edf98aa7…`, 5 файлов/9 вхождений, `23/9/12 passed`, exit-коды, `APP_VERSION` — всё воспроизведено. Формулировки «per-batch transaction» в release-evidence нет (F2 не повторён). Одно неточное место — см. N-1.

## 7. Находки (все non-blocking)

**N-1 (non-blocking, документация).** `plans/reports/release-2.58.282-assembly.md:12`: «schema/DDL unchanged by this release (no migration, flag default or prompt change in the included range)». Для существующих настроек/промптов это верно, но диапазон **добавляет** новый гейт с заводским **ON** и новый планировщик-джоб, который на выкате начинает реальные вызовы провайдера. Expected: release-запись явно называет новый гейт (factory ON), новый джоб и старт LLM-вызовов. Actual: фраза читается как «поведение не меняется». Влияние: риск неверного ожидания у дежурного; на идентичность кандидата не влияет. Рекомендация: уточнить строку в delivery/assembly-записи, не меняя кандидат.

**N-2 (non-blocking, интеграция LP-11-C).** `apply_batch` (`services/memory_topic_jobs.py:452-481`) не вызывает `memory_topics.reaggregate_topic` (`services/memory_topics.py:1173`), поэтому у созданных тем `mca_topics.first_ts/last_ts` остаются NULL. `list_topics` сортирует по кэшу `last_ts` (`services/memory_topics.py:1233`) → новые темы окажутся в конце каталога, хотя window/счётчики в payload считаются по ссылкам на чтении (`_aggregate_payload`, `:984`) и корректны. Данные честные (NULL = unknown), потребителя в этом релизе нет; учесть в LP-11-C (reaggregate при разметке/чтении или сортировка по вычисленному окну).

**N-3 (non-blocking, унаследованный F1).** Подтверждён и квантифицирован: неразмеченные эпизоды повторяются каждый час (1 job + ≤`ceil(N/40)` вызовов на чат в час), пока не будут размечены; терминальные `task_jobs`-строки не компактируются. При 206 эпизодах/2 чатах — умеренный расход; риск растёт с архивом. Не является основанием не выкатывать (PET_PROJECT: исправлять причину, не выключать флаг), но postdeploy должен это увидеть и не принять за зависание.

**N-4 (non-blocking, наблюдаемость).** У нового джоба нет status-аксессора (в `services/memory_maintenance.py:323` экспортируется только `intent_heartbeat_job_info`), поэтому «job присутствует» на postdeploy доказывается эффектами в БД (`task_jobs`/`mca_topics`/`mca_topic_links`) и отсутствием ошибок, а не полем `/api/status`.

## 8. Что обязан проверить DevOps после выката

1. Выложен точный `1682bcbdc` (не docs-коммит): `git rev-parse HEAD` на хосте, `APP_VERSION == 2.58.282`, service active, `/healthz` 200.
2. Effective-гейт: `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` не выставлен в окружении → ON (или явно `on`); `=off` допустим только как аварийный путь.
3. Read-only pre/post счётчики: `SELECT COUNT(*) FROM mca_episodes` и число эпизодов без `mca_topic_links`; ожидаемые вызовы ≈ `ceil(N/40)` на чат.
4. В течение 15–20 мин: строки `task_jobs` kind `memory.topics.consolidate` (статусы/counters/reason), рост `mca_topics` и `mca_topic_links`, отсутствие traceback/`[lp11b] … failed` в journal. Если всё уже размечено — задач не будет by design; тогда подтверждение регистрации — deployed-код + отсутствие ошибок планировщика, без выдуманных данных.
5. Часовой предел: при `unresolved>0`/`errors>0` повтор ожидаем раз в час, ≤ `ceil(N/40)` вызовов на чат; если частота выше или эпизоды не уменьшаются часами — эскалация (провайдер/ответ), не выключение флага «для вида».
6. `PRAGMA user_version`/PG schema = 51 без миграции; у существующих месяцев `mca_archive_coverage.extractor_version` не подменён; `disk audit` + `disk cleanup --apply` (deploy keep=2) по правилу P0-PROD-DISK-01; свои временные артефакты удалить.
7. При откате — код-only `b08b84d96`, БД не восстанавливать; остаточные `task_jobs`-строки инертны.

## 9. Честные пробелы

- Прод не опрашивался (по условию задания нет SSH): фактическое число `mca_episodes`/неразмеченных на момент выката и готовность провайдера здесь не проверены — это шаг 3–4 DevOps.
- Живой LLM-вызов не выполнялся; качество меток субъективно и не является гейтом (как и в LP-11-B review).
- UI не проверялся: изменений UI нет.
- Сравнение 12 падений `test_memory_maintenance.py` с базой переиспользовано из `lp-11-b-review-r1.md` §5; я подтвердил тот же счёт/причину на сборке и непричастность diff'а (падающая строка `:1312` не менялась), но base-прогон повторно не делал.

## 10. Итог

Сборка побайтно равна одобренному LP-11-B + корректный version-only bump + docs. Тесты и независимые probe воспроизводят идемпотентность, частичную семантику и поведение пустых тем. Схема/зависимости/config не меняются, откат код-only. Блокирующих дефектов в границах релиза нет.

**APPROVED_FOR_RELEASE_PREPARATION.**