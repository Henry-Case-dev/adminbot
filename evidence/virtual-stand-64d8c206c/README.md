# VIRTUAL-STAND-RESTORE-01 — восстановленный виртуальный чат и просмотрщик

Задача: `VIRTUAL-STAND-RESTORE-01`, P0. Проверенный кандидат:
`64d8c206c93fe8b0677e6e3b4ca51c49581a712a` (ветка/HEAD worktree
`virtual-stand`), база — `2.58.344` / `f06b503ae`.

## Что восстановлено

- `tools/virtual_sim_viewer/**` — локальный read-only просмотрщик прогонов
  (`serve`, `list`, `url`, `announce`; голый `python -m tools.virtual_sim_viewer`
  теперь тоже открывает просмотрщик).
- `tests/support/virtual_telegram_log.py` — устойчивый журнал прогона
  (`run.json`, `events.jsonl`, `final_state.json`, `summary.json`,
  `timeline.md`).
- `tests/support/virtual_telegram_sim.py` — **адаптер**, который добавляет
  виртуальное состояние/часы/участников поверх действующего
  `tests/support/vote_simulation.py` 2.58.344. Текущий
  `tests/support/vote_simulation.py` и продуктовый код не изменялись
  (`git diff` по нему пуст).
- `tests/test_virtual_telegram_sim_state.py`,
  `tests/test_virtual_telegram_sim_vote.py`,
  `tests/test_virtual_sim_viewer.py`,
  `tests/test_virtual_sim_viewer_real_run.py` — восстановленные suites.
- `tests/test_virtual_telegram_sim_populated.py` — один сценарий на том же
  стенде: 9 участников, два параллельных голосования, реальные checkout,
  ledger/Stars-симуляция и просмотрщик.
- `docs/runbook-virtual-sim-viewer.md`.

Стенд не переписан: настоящими остаются `Dispatcher`, обработчики, vote
lifecycle, модерация, каталог/checkout, заказы/ledger, SQLite и эффекты.
Виртуальна только граница Telegram (сессия/часы/участники/опросы/состояние).

## Проверки

Полный прогон (сырой вывод — `pytest-restored-and-shop.txt`):

```
113 passed, 1 skipped, 1 warning in 30.07s
```

Состав: `test_virtual_sim_viewer.py` (38), `test_virtual_sim_viewer_real_run.py`
(1), `test_virtual_telegram_sim_state.py` (5),
`test_virtual_telegram_sim_vote.py` (12),
`test_virtual_telegram_sim_populated.py` (1),
`test_shop_acceptance_virtual_e2e.py` (56). Отдельно прогнан существующий
journey-набор `test_commercial_path_law13_e2e.py` — 14 passed
(`pytest-commercial-law13.txt`). Один skip — `test_virtual_sim_viewer.py`:
`real semantic run evidence is not available`; это тот же semantic gap, а не
скрытый сбой.

Живой DOM-просмотрщик проверяется Playwright-тестами
`test_virtual_sim_viewer.py` (установлен Chromium 160 headless shell); реальный
локальный запуск и HTTP-проверка — `viewer-check.txt`.

## Условия приёмки

1. **Просмотрщик локально показывает реальные данные.** `serve` печатает
   `VTSIM_VIEWER_READY`, `/healthz` отвечает `scope=local-only`, конкретный
   `/runs/<run_id>/` содержит `СИМУЛЯЦИЯ`, `не реальный Telegram`, реальные
   сообщения участников, голоса, ограничения, магазин, виртуальное/реальное
   время. Ссылка на сохранённый прогон:
   `http://127.0.0.1:8760/runs/vtsim-20261211T191550Z-populated-parallel-votes-stars-8e38f9/`
   (при запуске с `--root evidence/virtual-stand-64d8c206c/runs`).
2. **Населённый чат.** В сохранённом прогоне 9 участников с разными id, ролями
   (owner/member/administrator/bot), именами, алиасами и username (включая
   отсутствующий username), два параллельных опроса на разных целях,
   interleaved-голоса, реальные заказы и ledger (`balance_xtr=100`, по 50 на
   заказ). Восстановленные suites дополнительно проверяют 100 участников,
   смену username/членства, мьют/бан/истечение и перезапуск.
3. **Пользовательский путь.** Голоса приходят как настоящие `PollAnswer` через
   реальный `Dispatcher`; эффект модерации применяется к независимому
   виртуальному состоянию, которое затем читается через `get_chat_member`.
   Checkout/ledger/заказы — реальные сервисы. Путь `/shop` → `Dispatcher` →
   панель → callback проверяется текущим `test_shop_acceptance_virtual_e2e.py`
   (56 PASS). Полный платный путь «типизированный интент → обработчик/intake →
   checkout → голос → эффект kick → независимая проверка» проверяет
   существующий `test_commercial_path_law13_e2e.py` (14 PASS) на том же
   `FakeTelegramSession`; L1/свободная семантика не вызывалась (см. gap).
4. **Semantic gap честно зафиксирован.** Локально нет настроенных реальных
   LLM/провайдера, поэтому сценарии используют детерминированные типизированные
   интенты/`PollAnswer`; это не выдаётся за live L1. Просмотрщик помечает
   прогон как детерминированный («без вызовов моделей»).
5. **Evidence.** Этот каталог: `candidate-binding.txt` (SHA/tree/sha256),
   сырые pytest-логи, сохранённый run (`runs/<run_id>/`), `run-summary.json`,
   `viewer-check.txt`, `viewer-server.txt`. `run.json` привязан к
   `64d8c206c...`, `dirty: false`.
6. **Совместимость с текущим деревом.** `test_shop_acceptance_virtual_e2e.py`
   проходит без изменений продукта; `tests/support/vote_simulation.py` не
   изменён.

## Известные ограничения / адаптации

- 2.58.344 ужесточил `VotePolicy` (нет `adaptive_quorum`/
  `microgroup_owner_confirmation`) и требует shop-origin для платного
  reverse-действия (`unmute`/`unban`). Восстановленные тесты адаптированы:
  используют текущий `VotePolicy`, а для ручного мута/бана проверяют
  типизированный отказ `protected_restriction` и неизменность виртуального
  состояния. Положительный paid-reverse путь требует `replace`-соглашения
  магазина и в этом прогоне не заявляется.
- Реальные Telegram/Stars/LLM не вызывались. Это виртуальный стенд: внешние
  эффекты и время изолированы, продуктовые обработчики/хранилища настоящие.

## Как повторить

```bash
python -m tools.virtual_sim_viewer serve --root evidence/virtual-stand-64d8c206c/runs --port 8760
python -m pytest \
  tests/test_virtual_sim_viewer.py \
  tests/test_virtual_sim_viewer_real_run.py \
  tests/test_virtual_telegram_sim_state.py \
  tests/test_virtual_telegram_sim_vote.py \
  tests/test_virtual_telegram_sim_populated.py \
  tests/test_shop_acceptance_virtual_e2e.py -q
```
