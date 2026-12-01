# AR-C4 (RECONCILIATION-CANCEL) — независимое ревью r1

**Кандидат:** `43040fbf69a26d7ea0f9669fa53a1522b5719c8e` (tree `981521ac537e3f7a8138a42b49a51dd88fbde1e8`)
**База:** `e10582249745b68bb218c40dbb0fe3cd067a977d` (2.58.288)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c4-reconciliation-d0009575741b-987aa756`, ветка `feat/ar-c4-reconciliation`; дерево кандидата чистое (временный probe удалён, `git status` пуст).
**Входы:** `plans/features/epic-living-personality/action-runtime-composition-plan.md` §2.5/§3 AR-C4/§5 COMP-12/14/15/16/17/21/22; `plans/owner_inputs/2026-11-30-action-runtime-composition.md`.
**Роль:** read-only Reviewer. Деплой/push/SSH/product-правки не выполнялись.

> **r2 (`e55d3b959`):** F1 закрыт; действующий вердикт — **APPROVED_FOR_RELEASE_PREPARATION**, подробности в разделе «Ревизия r2» в конце.

## Вердикт

**NEEDS_FIXES** — один блокирующий дефект F1: при аварии/таймауте уже захваченной попытки доставки исход «неизвестен» терминализируется не как `delivery_unknown`, а как `failed/attempts_exhausted`, и открытый резерв денег не закрывается. Остальные требования AR-C4 и расписание сверки выполнены; дублирующей отправки не найдено. Деплой-риск (миграции/зависимости) отсутствует, поэтому после точечной правки F1 кандидат пригоден к release preparation.

## 1. Состав и ownership

`git diff --name-status e10582249..43040fbf6` — ровно 6 путей; двухкоммитная разбивка сходится с handoff:

- `6558e21f4` (5 путей): `services/direct_chat_service.py` (+99/−9), `services/mca_intents.py` (+15), `services/task_supervisor.py` (+620), `services/worker_budget.py` (+131), `tests/test_action_runtime_reconciliation.py` (749 строк, 17 тестов).
- `43040fbf6` (2 пути): `services/mca_vision.py` (+30/−1), тот же тест-файл (+86, 2 теста) — итого 19 тестов.

Проверено:

- Новых таблиц/DDL/колонок/очередей/флагов нет. Используются существующие `task_jobs` (kind `media.delivery`, coalesce `media:deliver:<asset_id>`, partial-unique `idx_task_jobs_coalesce_active` — `services/database.py:229-235`), `mca_media_assets` (`size_variant='artifact'`, `asset_kind ∈ {generated, edited}` — `database.py:1589-1607`), `mca_bot_outputs` (`content_ref=artifact:<asset_id>` — `services/bot_output_ledger.py:200-221`), `image_reservation`.
- `services/worker_budget.py`: добавлены только SELECT-константы и read-функции (`RESERVATION_OPEN_SQL/STATE/WINDOW` — `:209,215,223`; `reserved_without_commit/:931`, `reservation_state/:965`, `reservation_rows/:988`). `commit_image`/`release_image`/`reserve_image` не изменялись, семантика reserve/commit/release прежняя. Записей из новых путей нет.
- `services/direct_chat_service.py`: 4 хунка в рамках AR-C4 — call-site `_claim_resume_intent` с `user_id` (`:5924`), медиа-ветка завершения хода с `ensure_media_receipts` (`:8052-8066` и `:8143-8153`), реализация `_claim_resume_intent`/`_resume_intent_run_facts`/`_complete_resume_intent` (`:15633-15742`). Последний блок — тот же pending-run регион (`_resume_intent`), а не посторонняя правка; других изменений в файле нет.
- Зависимостей нет (stdlib + существующие сервисы), `python -m py_compile` по 5 изменённым файлам — exit 0, `git diff --check` — чисто.

## 2. Семантика C4 (независимая проверка)

| Требование | Итог | Evidence |
|---|---|---|
| Рестарт между produce и deliver → тот же артефакт один раз, 0 провайдера, 1 списание | OK | `_undelivered_artifacts` → `_pair_reservation` → fencing-claim → `_deliver_once` (`task_supervisor.py:1206-1236, 1277-1300, 1473-1570, 1660-1770`); байты из `load_artifact_bytes`, провайдер не вызывается; тест `test_restart_between_produce_and_deliver_redelivers_same_artifact`. |
| Рестарт после отправки до ledger-записи → одно сообщение/одно списание | OK для состояния «commit уже был, ledger потерян» | `_settle_settled_money` (`:1573-1600`): деньги `committed` → `receipt_missing`, повторной отправки нет; тест `test_restart_after_send_before_ledger_write_no_second_send`. Остаточное окно send→commit — N2. |
| Replay того же update → без второй отправки/списания | OK | `reserve_image` возвращает `already`; квитанция убирает артефакт из кандидатов; тест `test_replay_of_same_update_no_second_send_no_second_debit`; независимый probe: две конкурентные сверки → ровно 1 send, 1 commit, 1 receipt. |
| Неизвестный исход Telegram → `delivery_unknown`, не «неудача» | **FAIL (F1)** | см. §3. |
| Cancel/revoke до отправки → ничего не доставлено, run `cancelled`, артефакт `not_delivered` | OK по механике | `_mark_not_delivered` + `TaskJobStore.cancel` (`:1344-1361, 1364-1378`); реконсилер перепроверяет fencing-строку непосредственно перед send (`:1717-1730`); прод-путь отмены — `web/api/oversight_router.py:558`; тесты cancel-after-claim и pre-cancelled. |
| Clarification ownership `(chat, actor, run)`; чужой ответ не трогает | OK | `_claim_resume_intent(..., user_id)` сверяет `payload.user_id` из `task_jobs` (`direct_chat_service.py:15657-15684, 15686-15719`); `_complete_resume_intent` не потребляет cancelled/revoked (`:15720-15742`); тесты `resume_intent_owned_by_actor_and_run`, `cancelled_run_is_not_resumed_or_closed`. |
| Длинный durable-run не блокирует второй ход | OK | Durable-строка — не блокировка чата; независимый probe + тест `long_durable_run_does_not_block_second_turn` (второй reconciler не вмешивается, `ChatConcurrencyPool` берёт слот). |
| Честность time-based money↔artifact pairing (skip при неоднозначности) | OK | `_pair_reservation` (`:1277-1300`): ничья <1 c → `None`; вне `link_window` → `None`; нет PG → `reservation_rows=[]` → skip. Независимые probes: свежий артефакт (grace) не трогается; резерв вне 30-мин окна → skip без send; `pg=None` → skip без send. |

## 3. F1 (блокирующий): unknown-исход после takeover становится `failed`, деньги не закрываются

**Ожидаемо (план §3 AR-C4, acceptance):** «duplicate/unknown Telegram outcome → `delivery_unknown`, never auto-treated as failure»; открытый резерв закрывается ровно один раз.

**Фактически.** Попытка доставки создаётся с `max_attempts=1` (`services/task_supervisor.py:1322`) и непустым payload, а `_payload_has_checkpoint` считает непустой dict checkpoint’ом (`:364-366`). Поэтому production-reaper — глобальный `mca_watchdog` (`bot.py:875`; `services/mca_watchdog.py:127-131` — без фильтра kind; `:527-531` → `takeover_stale(include_overdue=True)`) — для «зависшей» строки `media.delivery` идёт в ветку `attempt >= max_attempts` и ставит `status=failed`, `reason_code=error_code=attempts_exhausted` (`services/task_supervisor.py:915-925`), а не `interrupted`.

Тогда `_settle_attempted` попадает в ветку `if status == JOB_FAILED` и **сразу возвращает** (`services/task_supervisor.py:1625-1628`): не пишет `delivery_unknown`, не вызывает `_close_reservation`, а событие реконсиляции рапортует `artifact_missing`, хотя файл артефакта на диске. Ветка «неизвестный исход» с `delivery_unknown` + `commit(delivery_failed=True)` (`:1648-1655`) для этого сценария недостижима: `JOB_INTERRUPTED` для kind `media.delivery` в проде не создаёт никто — vision-watchdog ограничен своими kind’ами (`services/media_readiness.py:1852-1854`, `mca_vision.py:4748`), а `mca_watchdog` даёт `failed`.

**Воспроизведение (независимый probe, временный, удалён):** артефакт + открытый резерв → `plan_media_delivery` (claimed) → heartbeat состарен на 900 c → `VisionMediaWorker._maintenance_sweep()` (строку не снимает, send нет) → `mca_watchdog.sweep(db, job_store)` → строка `failed/attempts_exhausted`; два следующих `_maintenance_sweep()`: send = 0, `reason_code=attempts_exhausted`, `image_reservation.status='reserved'`, `delivery_failed=False`.

**Влияние.** Дублирующей отправки/второго списания нет (это хорошо), но: (а) durable-маркер `delivery_unknown` — защитный контракт F-S5A-01/F-S5B-01 — не выставляется, и `requeue`-guard по нему не сработал бы; (б) резерв денег навсегда остаётся открытым (не commit/release), нарушая «ровно один терминальный исход на логическое действие»; (в) каждые 30 c в телеметрию уходит ложное `reason_code=artifact_missing`. Триггер реалистичен: 30-секундный `VISION_SWEEP_STAGE_TIMEOUT_SECONDS` (`mca_vision.py:3296, 4667-4672`) может отменить `reconcile_media_deliveries` прямо во время `await send` (`task_supervisor.py:1731-1740`), после чего строка остаётся `running` и через stale-порог уходит в `failed`. Дополнительно: при выключенном `MCA_HEARTBEAT_WATCHDOG_ENABLED` (или master-OFF observability) захваченная строка не снимается вообще, и сверка вечно возвращает `skipped/attempt_in_progress` (`:1629-1634`) при открытом резерве.

**Почему тесты не поймали.** `test_restart_with_claimed_attempt_is_delivery_unknown_once` (`tests/test_action_runtime_reconciliation.py:280-313`) снимает lease через `TaskJobStore.recover_stale(stale_after_seconds=60)` **без kind-фильтра и без `takeover_stale`** (`:296`) — это не production-reaper. Оракул проверяет удобную ветку `interrupted`, а прод идёт в `failed`.

**Минимальная правка.** В `_settle_attempted` ветку `JOB_FAILED` не завершать ранним `return`, если резерв ещё `reserved`: закрыть его `_close_reservation(..., delivery_failed=True)` и записать `finish(status=JOB_INTERRUPTED, reason_code=DELIVERY_UNKNOWN_REASON, recovery=True)`, эмитить `delivery_unknown`. Ветку `failed` оставить только для случая, когда деньги уже терминальны (например, `artifact_missing` из `_deliver_once`, где резерв уже закрыт). Обязательный тест: тот же сценарий через `mca_watchdog.sweep`/`takeover_stale` (production reaper) — `delivery_unknown`, один commit с `delivery_failed=True`, ноль send, ноль повторного списания. Рекомендация (не обязательна для закрытия F1): снимать lease своего kind’а самой сверкой (`TaskJobStore.recover_stale(kinds=(MEDIA_DELIVERY_KIND,))`; он даёт `interrupted`, а не `failed`) вместо зависимости от глобального watchdog.

## 4. Расписание (scheduled trigger)

- Тик `vision_media_tick` 5 c (`mca_vision.py:4488-4493`), `_tick` мгновенно спавнит уборку; `_request_maintenance` single-flight по `_maint_task` + каденс `VISION_MAINTENANCE_SECONDS=30` (`:3295, 4559-4569`). Перекрытия sweeps нет; реконсиляция не чаще ~30 c.
- Стадия добавлена последней в существующий `_maintenance_sweep` (`:4662-4678`) и обёрнута в `asyncio.wait_for(..., 30)`: таймаут отменяет только стадию, следующие стадии выполняются. Независимый probe: при `timeout=0.05` и медленной `_expire_intents` стадия `media_reconcile` всё равно доставила артефакт (1 send, commit). `media_reconcile` — последняя, поэтому не задерживает `resume_intents/expire_intents`; claim-путь vision-анализа идёт отдельной задачей и не блокируется.
- `_media_reconcile` (`:4680-4706`): inert без `_bot`/`_db` (тест `watchdog_media_reconciliation_without_bot_is_inert`), единственная продуктовая точка вызова `reconcile_media_deliveries`. Гейт `MCA_VISION_ENABLED` (default ON) действует через `VisionMediaWorker.start()` (`mca_vision.py:4474-4496`) — OFF не запускает планировщик.
- `ensure_media_receipts` в ветке завершения хода только дописывает недостающую строку ledger (`task_supervisor.py:1421-1470`) и не отправляет ничего; двойной отправки с завершением хода нет (тест `media_completion_branch_backfills_missing_receipt_once`).
- Grace-окно 90 c (`:1198`) и окно скана 6 ч (`:1202`) подтверждены независимым probe: свежий артефакт не кандидат, старый — кандидат.
- Остаточный (не блокирующий) риск: в пределах окна send→commit AR-C3 (`image_generation.py:2530-2567`) падение процесса оставляет `reserved` без квитанции, и сверка отправит изображение ещё раз — одно сообщение превращается в два (0 повторных списаний, 0 генераций). Окно — миллисекунды, но оно реально.

## 5. Тесты

Команды (venv `C:\Code\Python\adminbot\.venv`, worktree кандидата):

- `pytest tests/test_action_runtime_reconciliation.py -q` → **19 passed** (6.57 s). Skip/xfail в новом файле: 0.
- `tests/test_action_runtime_{contract,media,plan,reconciliation}.py` → **123 passed** (8.34 s).
- `tests/test_mca19_block_{a..g}_round1043 + rework + test_evol_vision_sync_{core,wave2}` → **178 passed, 2 failed** (180 total). Оба падения пре-существующие: `test_vision_routes_in_fixture_baseline` (сравнивает неизменённые `web/api/routes.py` и `tests/fixtures/round1025/f8_baseline.json`) и `test_js_mirrors_mod_vision` (в `web/app.js` базы нет строки `flags.vision_enabled`: `git show e10582249:web/app.js | Select-String` → 0). Ни один из этих путей кандидат не менял.
- `test_mca11_tool_result_round1028 + test_unified_image_request_round1026 + test_asap5_image_admin + test_image_daily_limit_round1026 + test_image_generation_round1023 + test_p0_meme_image_only + test_mca01_tx_task_supervisor_round1027 + test_mca17a_observability_core_round1027 + test_smart_corrective_{recovery_scope,watchdog_lifecycle}` → **336 passed, 1 failed** (337). Падение — `test_write_points_go_through_single_writer` (census `found != allow` по `database.py:239!=207`, `summary_memory.py`, `memory_maintenance.py`): эти файлы и тест не менялись, `+.*\.commit\(` в diff = 0 — пре-существующий allowlist-drift.
- `python -m py_compile` (5 файлов) → exit 0; `git diff --check` → exit 0.
- Независимые adversarial probes (временный файл, удалён; `git status` пуст): свежий артефакт не трогается; две конкурентные сверки → 1 send/1 commit/1 receipt; резерв вне link-window → skip; `pg=None` → skip без send; таймаут стадии не мешает сверке; **F1** (reaper → `failed`, деньги открыты, `delivery_unknown` отсутствует) — 6/6 прошли.

## 6. Неблокирующие находки

**N1 — пред-отправочный `SendRecheck` фактически ничего не проверяет.** `recheck_before_delivery` (`services/mca_intents.py:671-683`) — честная делегация, но вызывается с `RecheckContext(enabled=True)` (`task_supervisor.py:1693-1694`), у которого все остальные поля дефолтные; `SendRecheck.check` при таком контексте возвращает `proceed=True` всегда (кроме K4-OFF, который тоже даёт `True`). Реальные гейты — `resolve_module_enabled` и fencing-строка. Формально это «вызов без изменения логики» по плану, но как защита перед отправкой он вакуумный — стоит либо передавать реальный контекст, либо честно назвать это structural call.

**N2 — окно send→commit у AR-C3.** См. §4: падение процесса в миллисекундном интервале после подтверждённой отправки и до `commit_image` даёт повторную доставку того же изображения (одно списание, без повторной генерации). Классическое at-least-once; без pre-send маркера в AR-C3 не устранимо в рамках C4, но должно быть в postdeploy-наблюдении.

**N3 — edit-артефакты не восстанавливаются.** `_edit_image` создаёт артефакт без `image_reservation` (`services/tool_router.py:8509-8689`), поэтому `_pair_reservation` всегда пропускает такой артефакт (`ambiguous_money_link`) — «рестарт между produce и deliver» для edit не лечится. Согласуется с политикой «нет денежной пары → не гадать», но ограничение стоит зафиксировать.

**N4 — `reserved_without_commit` не подключён.** Read-only helper (`services/worker_budget.py:931`) есть только в тестах: потерянные `reserved`-строки без артефакта (падение во время провайдера) сверкой не закрываются.

**N5 — квитанция backfill на несколько артефактов.** `ensure_media_receipts` пишет один `tg_message_id` всем артефактам из `ctx.action_runtime_outputs` (`task_supervisor.py:1440-1465`); при нескольких доставках в одном ходе id разъедется. Сейчас реально не больше одного медиа-сообщения на ход, влияния нет.

**N6 — гигиена тестов.** Новый файл создаёт `DatabaseService` без закрытия: прогон печатает `WARNING: closed 18 leaked aiosqlite connection(s)`. На результат не влияет; стоит закрывать в фикстуре.

**N7 — `_resume_intent_run_facts` считает «revoked» только два reason_code** (`artifact_not_delivered`, `cancelled_before_delivery`) при `interrupted` (`direct_chat_service.py:15713-15717`); takeover интент-джобы по `worker_lost` «revoke» не считается — это осознанно, но словарь стоит держать в одном месте с `task_supervisor`.

## 7. Деплой-риск, postdeploy, откат

- Миграций и зависимостей нет: используются существующие таблицы/колонки/индексы; схема не меняется. После выката сервис стартует на той же БД.
- Первый проход сверки на проде увидит артефакты за последние 6 ч без квитанции. Опасны только `reserved`-артефакты (рестарт/сбой); `committed` дают `receipt_missing` без отправки. Проверить после деплоя: логи `[vision] media delivery reconciled` и `[ar-c4] artifact redelivered`, число `task_jobs` kind `media.delivery`, отсутствие парных медиа-сообщений, `mca_bot_outputs.content_ref='artifact:*'`, `image_reservation` без зависших `reserved`, диск (правило P0-PROD-DISK-01).
- Откат: вернуть предыдущий release-ref, `git pull --ff-only` + `systemctl restart admin_bot`; схему откатывать не нужно, строки `media.delivery` и оставшиеся артефакты старый код не читает.
- Блокер F1 не мешает откату и не создаёт дублей; но до деплоя F1 стоит закрыть, иначе unknown-исходы будут оседать как `failed` с открытым резервом.

## 8. Честные пробелы

Не выполнялись (read-only, без деплоя/SSH): production-прогон сверки на реальных данных, live Telegram E2E в «Тестовой», проверка реального `image_reservation`/`task_jobs` на сервере. PG-путь reserve/commit проверен fixture-PG тестами, не production-PG. UI-изменений нет — Playwright/Browser Use не требовались. Вывод о production-reaper сделан по коду (`bot.py:875`, `mca_watchdog.sweep/takeover_stale`) и подтверждён локальным probe через тот же `mca_watchdog.sweep`.

## Итог

`43040fbf6` реализует заявленную композицию (6 путей, без DDL/флагов/зависимостей), корректно проводит сверку через существующую уборку vision-воркера, не дублирует отправку в replay/committed/grace-ветках и не вызывает платного провайдера. Блокирует **F1**: unknown-исход уже захваченной попытки терминализируется как `failed/attempts_exhausted` вместо `delivery_unknown`, резерв не закрывается, тест-оракул использовал `recover_stale` вместо production `takeover_stale`. **NEEDS_FIXES**; после правки F1 и повторного ревью затронутой ветки — release preparation.

## Ревизия r2 — F1 corrective (`e55d3b959`)

**Новый HEAD:** `e55d3b959be56e54f361076d32f64a2015c6167d` (tree `c4733a0ab31373a3234a2e6e7a57ba1f623db8d9`); родитель/предыдущий кандидат `43040fbf6`; база `e10582249745b68bb218c40dbb0fe3cd067a977d` (2.58.288).
**Вердикт r2:** **APPROVED_FOR_RELEASE_PREPARATION** — F1 закрыт, регрессий не найдено; N1–N7 остаются неблокирующими.

### Scope ревизии

- `git diff --name-status 43040fbf6..e55d3b959` — 2 пути: `services/task_supervisor.py` (+49/−18), `tests/test_action_runtime_reconciliation.py` (+104/−9). Полный diff к базе по-прежнему 6 путей (5 product + тест), новых файлов нет.
- Новых DDL/таблиц/флагов/зависимостей нет; добавленных `.commit(`, `CREATE/ALTER`, импортов в diff — 0. `_settle_unknown_outcome` использует существующие `_close_reservation` и `store.finish`.
- Изменённые строки: `_settle_attempted` FAILED-ветка `task_supervisor.py:1625-1649`, новый `_settle_unknown_outcome` `:1661-1688`, fallback для прочих статусов `:1656-1658`.

### Закрытие F1

- FAILED с `artifact_missing` в `reason_code`/`error_code` остаётся прежним терминалом: emit `failed/artifact_missing`, деньги не трогаются (их уже закрыл `_deliver_once`). Все прочие FAILED (production-reaper `attempts_exhausted`) уходят в `_settle_unknown_outcome`.
- `_settle_unknown_outcome`: ровно один `commit(delivery_failed=True)` из `reserved` (guard `reservation_state=='reserved'` внутри `_close_reservation`); `committed` без `delivery_failed` → `receipt_missing` без изменения денег; иначе `interrupted` + `delivery_unknown` в `reason_code` **и** `error_code`. Отправки и платного вызова нет ни на одном пути.
- Независимые probes (r2, 4/4, временный файл удалён): (1) reaper+reserved → `delivery_unknown`, один commit(True), 0 send, 0 провайдера, два повторных прохода без второго commit/send, `requeue` → False; (2) reaper+committed(False) → `receipt_missing`, 0 commit, 0 send, `error_code=None`; (3) reaper+committed(True) → `delivery_unknown`, 0 commit; (4) настоящий `artifact_missing` остаётся `failed/artifact_missing`, один commit(True), повторные проходы его не конвертируют.
- RED/GREEN: временный worktree на `43040fbf6` с новым тестом → `test_reaper_terminal_unknown_outcome_is_delivery_unknown` FAILED на `assert [c["delivery_failed"] for c in commits] == [True]` (старый код: `[]`); усиленный `test_reconciliation_never_calls_provider` PASSED и на старом коде (путь true-missing не менялся). На `e55d3b959` — 20/20. Временный worktree удалён (`git worktree remove`, без `--force`; путь отсутствует), probe-файлы удалены, `git status` пуст.

### Идемпотентность и guard

- Повторные sweeps: 0 send, один commit, состояние `interrupted/delivery_unknown` не переигрывается и не «вооружается» заново; `store.requeue` → `False`; `takeover_stale` строку не трогает (не `running`).
- `delivery_unknown` в обоих полях → `has_delivery_unknown(row) is True`; существующий guard F-S5A-01/F-S5B-01 блокирует resume/retry/re-arm.

### Тесты (независимо выбранные наборы, venv `C:\Code\Python\adminbot\.venv`)

- `tests/test_action_runtime_reconciliation.py` → **20 passed** (7.00 s), skip/xfail 0.
- 4 action-runtime файла (contract/media/plan/reconciliation) → **124 passed** (7.14 s).
- mca19 A–G + rework + 2 evol_vision → **178 passed / 2 failed** — те же пре-существующие (`test_vision_routes_in_fixture_baseline`, `test_js_mirrors_mod_vision`; `web/app.js`, `web/api/routes.py`, fixture не менялись).
- 10 расширенных файлов (mca11/image/unified/asap5/p0_meme/mca01/mca17a/smart_corrective) → **336 passed / 1 failed** — `test_write_points_go_through_single_writer` (census `database.py:239!=207`); `database.py`/`summary_memory.py`/`memory_maintenance.py` и тест не менялись, добавленных `.commit(` — 0, т.е. пре-существующий allowlist-drift.
- `py_compile services/task_supervisor.py` → exit 0; `git diff --check 43040fbf6..e55d3b959` → чисто.

### N1–N7 и новое наблюдение

N1–N7 не изменились. N6 (утечка aiosqlite в тестах) теперь 19 соединений вместо 18 — только тест-гигиена, не блокер.
**N8 (новое, неблокирующее):** микро-окно между `store.finish(JOB_FAILED/artifact_missing)` и `_close_reservation` в `_deliver_once` (`task_supervisor.py:1738-1743`): авария ровно между ними оставит `reserved` при строке `failed/artifact_missing`, и ветка artifact_missing деньги не закрывает. Повторной отправки нет, окно — миллисекунды, поведение ревизией не изменено.

### Деплой

- Миграций/зависимостей нет; postdeploy и rollback — как в §7 r1. Дополнительно: первый проход после выката один раз конвертирует исторические `failed/attempts_exhausted` строки в 6-часовом окне в `interrupted/delivery_unknown` с одним `commit(delivery_failed=True)` и без повторной отправки (это и есть цель F1); проверить лог `[ar-c4] reaper terminal on media delivery` и отсутствие парных медиа.
- Честные пробелы те же, что в r1: production-прогон на реальных данных и live Telegram E2E не выполнялись (read-only, без деплоя/SSH).