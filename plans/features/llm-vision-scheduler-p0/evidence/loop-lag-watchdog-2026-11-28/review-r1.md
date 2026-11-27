# F-STALL-01 loop-lag watchdog — независимое ревью r1 (2026-11-28)

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION** (ревью только кандидата; деплоя не было,
финальный VERIFIED и production-проверки — вне этого ревью).

## 1. Фактический кандидат

| Поле | Факт (проверено) |
|---|---|
| База | `886d11073cfdaa4646597c3a2b1ae09fde42c342` (2.58.258) |
| Ветка | `feat/loop-lag-watchdog` |
| Code candidate | `79f251587874d3f9a98cc6e9ad59921a8c73279b`, tree `0dd20b577ab86638231b356ac72fc391dd030094`, parent `886d11073` |
| Evidence tip | `24e10ec559bd731a43e8bad794c8f42c126a66e`, tree `496a9fa2ef9f2175586327ab382b9af8a01b8567` (tree из задания относится к evidence-коммиту, не к code-кандидату) |
| Evidence commit | только `plans/features/.../loop-lag-watchdog-2026-11-28/index.md` (+119), `services/`/`tests/` не тронуты |
| index.md sha256 (рабочий файл) | `3801bd94e18184a6794b8993ff5161af9ced317ae1368c6e1f941a86e5486147` — совпадает с заявленным |
| Worktree | `WorkspaceData/worktrees/c742e4de9e92c489/llm-vision-scheduler-p0-09bee2fc3ea3-d737cadc`, `git status` чистый до и после ревью |

Примечание: `git show HEAD:<index.md>` (blob, LF) даёт `8ff1738e…`; заявленный и
проверяемый `3801bd94…` — это рабочий файл с CRLF-выгрузкой checkout. Расхождение только
в line-endings, содержимое коммита то же.

## 2. Изоляция

`git diff --stat 886d11073..HEAD` = 4 файла: `bot.py` (+17/−1), `services/loop_lag_watchdog.py`
(+345), `tests/test_loop_lag_watchdog.py` (+184), evidence `index.md` (+119, отдельный коммит).
`git diff 886d11073..HEAD -- config/settings.py routes.py services/factcheck_planner.py
services/search_aggregator.py services/mca_retrieval_context.py services/direct_chat_service.py
services/direct_execution.py web` — пусто (exit 0, без вывода). Version-пины не тронуты
(в диффе нет ни одного файла вне трёх code/evidence путей). `git diff --check` — 0.
Новых зависимостей, DDL, флагов настроек нет: конфигурация только через env.

## 3. Механизм — проверен лично, не по описанию

* `services/loop_lag_watchdog.py`: heartbeat = `loop.call_later(tick)` → `_last_beat`;
  отдельный daemon-поток `loop-lag-watchdog` сравнивает `_last_beat` с `time.monotonic()`
  и при `lag >= threshold_s` снимает `faulthandler.dump_traceback(all_threads=True)` в
  RAM-буфер, затем пишет **одну** WARNING-запись `loop_lag | lag_ms=… threshold_ms=…
  snapshot_begin … snapshot_end` с `extra.event=loop_lag`.
* Критичный спорный пункт (получит ли поток GIL и снимет ли кадр **во время** блокировки)
  проверен собственным прогоном, не тестом кандидата:

  `raw/probe-cpu.txt` — чистый Python CPU-цикл без `await` (класс инцидента
  `memory_communities` O(E²) / `summary_memory` cosine-циклы), блокировка 2 s, порог 0.3 s,
  tick 0.05 s:
  `records=1 lag_ms=328 chars=2225`, запись сформирована **за 1.516 s до конца блокировки**,
  снимок содержит точный кадр:
  `File "...probe_cpu_gil.py", line 25 in busy_python` и `line 35 in main`.
  То есть кадр снимается именно во время блокировки, а не после.

* Ограничение (честно, воспроизведено): C-функция, удерживающая GIL, поток-наблюдатель
  не получает GIL до её возврата. `raw/probe-c-gil.txt`:
  `sum(range(200_000_000))` 3.297 s → `records=1 lag_ms=3312`, но в снимке **нет** кадра
  `gil_bound_sum`/`main`, только `<module>` — дамп снят уже после разблокировки;
  `re.sub` на 30 MB (1.218 s) — то же. Это ограничение механизма с отдельным потоком,
  а не дефект реализации: инцидент 2026-11-27 диагностирован как Python-уровневая
  CPU-работа в loop (evidence `stall-2026-11-27` §3–§4), для которой кадр снимается.
  Для C-кода, держащего GIL, нужен signal/out-of-process сэмплер — за пределами контракта.

## 4. Порог, антифлуд, env — свой прогон матрицы

`raw/probe-env.txt` (реальный `LoopLagWatchdog.from_env()`, свой процесс):

| `LOOP_LAG_WARN_S` | threshold | enabled |
|---|---|---|
| нет / `''` / `'   '` / `abc` / `nan` / `NaN` / `inf` / `-inf` / `1e309` / `-3` | `5.0` | True |
| `0` / `-0` | `0.0` / `-0.0` | False |
| `2.5` / `' 7 '` | 2.5 / 7.0 | True |

`LOOP_LAG_MIN_INTERVAL_S`: `nan/inf/''/abc/-5` → 60.0; `0` → 0.0; `3` → 3.0.
Мусор/NaN/inf/отрицательное не роняют старт; env-ноль — штатный off; `start()` вне loop
возвращает `False` (fail-open). Соответствует контракту.

## 5. Одна запись, RAM-снимок, отсутствие утечки

* Снимок — локальная строка в RAM; обрезка `snapshot[:262144] + "\n<truncated>\n"` (только
  хвост). Файловых артефактов логика не создаёт: Linux `memfd_create` (RAM-fd), Windows-dev
  `TemporaryFile` delete-on-close; при недоступности faulthandler-пути — `traceback`-fallback.
  Linux-путь на этой машине не исполнялся (Windows, Docker daemon недоступен) — см. §9.
* `raw/probe-multi.txt`: 4 блокировки при `min_interval=0.5`, порог 0.3:
  `records=4 triggers=4 suppressed=12`, `chars=[2212, 2212, 2212, 2212]` — размер снимка
  не растёт, подавления учтены, накопительного буфера нет.
* Стоимость одного дампа на 21 потоке: 9.5 KB, 0.00/3.10/16.00 ms (min/avg/max) —
  добавка к GIL-паузе незначима.

## 6. bot.py — старт/стоп и порядок

* Старт: `on_startup()` (`bot.py:325`), lazy import + `start_from_env()` внутри `try/except`
  fail-open. Единственный вызов `on_startup()` — `bot.py:1510` в `main()`; web-lifespan
  его не дублирует (`web/app.py` lifespan не вызывает `on_startup`).
* Стоп: первым среди resource-closer'ов в `on_shutdown()` (`bot.py:1112`), после
  `_drain_summary_runs()`, до `nostalgia_worker`/…/`sqlite_db`; комментарий обосновывает
  порядок (не давать ложных срабатываний на синхронном shutdown). `shutdown()` — async
  обёртка `stop()`, идёт через `_safe`, `BaseException` перехватывается.
* Гонок при shutdown нет: `stop()` вызывается в loop-потоке, `_tick` в том же потоке
  исполниться одновременно не может; `stop()` идемпотентен, `handle.cancel()`, monitor
  join ≤ max(1, 2·tick), после `raw/probe-multi.txt`: потоков `loop-lag-watchdog` = 0.
* Двойной старт: на уровне экземпляра защищён (`if self._running`), но `on_startup` каждый
  раз создаёт новый экземпляр. `start_from_env()` дважды → 2 потока, оба живы
  (`raw/probe-multi.txt`: `threads=2`). В текущем проде путь один (`bot.py:1510`),
  reload-пути нет → BACKLOG_ONLY N01.

## 7. Тесты и дискриминирующая способность (свои мутации)

Прогон кандидата (`raw/target-pytest.txt`): `7 passed in 13.28s`; повторные прогоны
13.06 s и 13.15 s — 3/3 зелёные, флака не видно. Тесты используют реальный
`call_later`, реальный поток, реальный logging (`caplog`), без подмены сторожа.

Мутации — в изолированной копии вне worktree (`raw/mutations.txt`), baseline там же
`7 passed`:

| Мутация | Ожидание | Факт |
|---|---|---|
| M1: заменить поток на callback в loop | (a) падает, кадр теряется | `exit=1`, (a): `ожидалось одно срабатывание… получено 0 (ticks=9)` |
| M2: убрать антифлуд | (c) падает | `exit=1`, (c) FAILED (вторая блокировка добавила запись) |
| M3: читать env без парсинга/валидации | (d) падает | `exit=1`, `ValueError: could not convert string to float: 'not-a-number'` |
| M4: дамп после разблокировки | (a) падает на кадре | `exit=1`, (a): `assert 'test_loop_lag_watchdog.py' in snapshot` → «в снимке нет кадра теста — дамп снят после разблокировки loop» (`raw/m4-detail.txt`, `lag_ms=328`, кадра `busy`/теста нет) |

Все 4 мутации убиты именно целевыми тестами — тесты дискриминируют поведение, а не факт
наличия модуля. Пробелы покрытия: NaN/inf env тестами не покрыты (я проверил вручную, §4);
интеграционного теста «on_shutdown остановил сторож» нет (проверено статически, §6).

## 8. Прогоны

| Команда | Результат |
|---|---|
| `pytest tests/test_loop_lag_watchdog.py -v` | **7 passed** 13.28 s (raw), 3/3 прогонов зелёные |
| `pytest test_t5150_startup_migrations_round1046 test_monitoring_smoke test_smoke_round1016_fixes test_smoke_round1016_tool_loop` | **31 passed** 17.24 s |
| `pytest tests/test_round106_ia_smoke.py` | 3 failed, 42 passed — те же pre-existing: `TestRuntimeGates::test_youtube_gate_only_summary`, `TestModulesAndAi::test_modules_exactly_11`, `TestA6A7A9::test_access_windows`; файл импортирует только `config.settings` и `services.param_catalog`, которые диффом не тронуты → red-ы от кандидата не зависят |
| `py_compile bot.py services/loop_lag_watchdog.py tests/test_loop_lag_watchdog.py` | exit 0 |
| `import bot` (тестовый API_TOKEN) | `bot_import_ok`, exit 0 |
| `git diff --check` / `git status` | 0 / пусто |

## 9. Ограничения ревью (не выдавать за проверенное)

1. Linux-путь `memfd_create` не исполнялся: хост Windows, Docker daemon недоступен;
   RAM-fd и отсутствие файла на диске подтверждены статически. Windows-dev использует
   `TemporaryFile` (удаляется при close) — это не production-путь.
2. Реальный прод-лаг не воспроизводился, деплоя не было; effective prod state не проверялся.
3. C-код, удерживающий GIL, во время блокировки не сэмплируется (см. §3) — записано как
   ограничение механизма; диагностированный класс инцидента (Python CPU-циклы) покрыт.
4. journald `LineMax` может разбить сообщение до 262 144 символов на несколько записей —
   в проде не проверено; для поиска использовать `loop_lag | lag_ms=` / `event=loop_lag`.
5. Историческая evidence инцидента (§5.1) называла событие `loop_stall`; реализация и
   контракт текущей задачи — `loop_lag`. Потребителей `loop_stall` в коде не найдено.
6. При очень глубоких/многочисленных стеках обрезка хвоста 262 144 символов теоретически
   может отрезать часть потоков; на 21 потоке снимок 9.5 KB. Не наблюдалось.
7. Если один синхронный участок `on_startup` после старта сторожа превысит 5 s, возможна
   одна startup-WARNING (не дефект, информационный шум). Не наблюдалось.

## 10. Findings

| ID | Класс | Суть | Ожидаемо / факт | Действие |
|---|---|---|---|---|
| F-STALL-01-R1-N01 | BACKLOG_ONLY | Нет идемпотентности `on_startup`/`start_from_env`: повторный вызов создаёт второй сторож и перезаписывает `_loop_lag_watchdog`, старый не останавливается | Ожидаемо 1 поток; фактически 2 живых потока (`raw/probe-multi.txt`). В проде один call-site `bot.py:1510`, reload-пути нет | Не блокирует; guard `if _loop_lag_watchdog: return`/stop перед заменой — в бэклог |
| F-STALL-01-R1-N02 | BACKLOG_ONLY | Evidence §1/§5 утверждает diff «только эти три файла»; фактически 4 (плюс сам index.md). Код-изоляция верна | Ожидаемо точное число; фактически 3 code + evidence | Уточнить формулировку evidence при следующем касании |
| F-STALL-01-R1-N03 | BACKLOG_ONLY | Нет тестов на NaN/inf env; порог 0.3 s в тестах (a)/(b)/(c) чувствителен к паузам загруженного CI | NaN/inf вручную → 5.0/60.0 (корректно); 3/3 локальных прогонов зелёные, флака не воспроизведена | Добавить NaN/inf-кейс и, при необходимости, поднять порог — бэклог |

IN_SCOPE / CRITICAL_OUT_OF_SCOPE findings: **нет**. Ранее открытых findings нет (первое ревью).

## 11. Итог

Контракт F-STALL-01 выполнен: кадр блокирующего кода снимается потоком **во время**
блокировки (подтверждено собственным CPU-прогоном, кадр за 1.5 s до разблокировки),
порог/антифлуд/env соответствуют, одна структурированная запись, RAM-снимок без роста,
fail-open, старт/стоп в `on_startup`/`on_shutdown` с корректным порядком, изоляция соблюдена.
Ограничение по C-коду с удержанием GIL зафиксировано и не относится к диагностированному
классу инцидента. Блокирующих находок нет.

**APPROVED_FOR_RELEASE_PREPARATION.**

## 12. Артефакты

`review-r1.md` (этот файл) + `raw/`:
`target-pytest.txt`, `adjacent-pytest.txt`, `round106-pytest.txt`, `mutations.txt`,
`m4-detail.txt`, `probe-cpu.txt`, `probe-c-gil.txt`, `probe-multi.txt`, `probe-env.txt`,
`probe-dumpcost.txt`.
Все прогоны выполнены на `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0,
pytest 9.1.1, pytest-asyncio 1.4.0), cwd = указанный worktree; worktree после ревью чистый.
