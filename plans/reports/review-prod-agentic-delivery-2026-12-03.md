# Independent review — PROD-AGENTIC-DELIVERY-01 (candidate `58ba2700f`)

**Дата:** 2026-12-03
**Reviewer:** independent adversarial review (subagent)
**Кандидат:** `58ba2700fb65671e63f2bc2c0fbcd087e45950cd`
(branch `fix/prod-agentic-delivery-2026-12-03`)
**База:** `a1d2f2bf7` (production 2.58.302, `release-2-58-302`; не master-линия)
**Worktree кандидата:** `...WorkspaceData/worktrees/c742e4de9e92c489/PROD-AGENTIC-DELIVERY-01-474213ac6073-58d294c4`
**Отчёт:** рабочий worktree для ревьюера read-only, поэтому отчёт записан в
основной checkout `plans/reports/`; в master не коммитился (master содержит
посторонние untracked media, а кандидат — отдельная ветка).

## Итоговый вердикт r1 (кандидат `58ba2700f`): NEEDS_FIXES

Механика P1/P2/P3 в целом реализована корректно, RED/GREEN честный, пин/сеал
пересчитаны правильно, регрессий в широком наборе нет. Но в новом multi-message
пути есть реальные дефекты безопасности/точностной семантики (подтверждены
независимыми пробами), а freeze-report содержит неверное утверждение о
per-send gate. Они должны быть исправлены до release-preparation.

---

## 1. P1 — несколько сообщений из одного плана

**Вердикт: ЧАСТИЧНО (ядро работает, но два дефекта).**

Что проверено и работает:
* `deliver.text` принимает список строк/`$ref`, ограничен `MAX_DELIVER_MESSAGES=20`;
  каждая запись уходит отдельным вызовом `sender`, в результат шага пишутся
  реальные `message_ids` (`services/managed_directives.py:2989-3046`).
* `loop.separate` делит финальный текст по пустым строкам, отбрасывает пустые
  части, перед каждой отправкой вызывает `proxy.assert_live()`
  (`_execute_loop`, строки 3287-3330).
* Схлопывания списка в одно сообщение нет: на родителе тот же тест падал,
  отправляя строковое представление списка одним сообщением; на кандидате —
  3 реальных сообщения. Одиночная строка/`loop` без `separate` по-прежнему
  отправляются одним сообщением — это осознанный контракт, не дефект.

### RV-PAD-01 (P1, safety, блокирующий): multi-deliver не перепроверяет live-gate между сообщениями

* **Ожидалось:** перед каждой отправкой multi-deliver повторяется durable
  cancel/stop/emergency-проверка (как в `loop.separate`; freeze-report прямо
  утверждает: «`loop.separate` и multi-deliver повторяют
  `assert_live`/`managed_action_gate` перед каждой отправкой»).
* **Фактически:** в цикле `deliver` (`managed_directives.py:3016-3037`) нет
  повторной проверки; runner проверяет gate один раз до вызова executor.
* **Независимая проба (реальные durable-стеки):** sender после первого
  сообщения вызывает `action_grants.engage_emergency_stop(admin_verified=True)`
  (в логе: `EMERGENCY STOP ... revoked=1 | cancelled=1`). Результат:
  отправлены все три сообщения `['one','two','three']`, а не одно.
* **Влияние:** emergency/cancel, зафиксированный между сообщениями батча, не
  останавливает остаток (до 20 сообщений). Это противоречит заявленному
  инварианту модуля («every side effect is checked through
  managed_action_gate …») и freeze-report.
* **Ожидаемое исправление:** вызывать ту же durable-проверку
  (`managed_action_gate` + `check_generation`/`is_stopped`) перед каждым
  `sender`, а при блокировке возвращать `delivery_unknown` с уже
  отправленными `message_ids`. Добавить тест «stop после первого сообщения».

### RV-PAD-02 (P1, robustness, medium): `loop.separate` не ограничен по количеству

* **Ожидалось:** ограниченное число сообщений (deliver ограничен 20).
* **Фактически:** `re.split` по пустым строкам не ограничивает `parts`.
  Независимая проба: 50 абзацев → **50 отправленных сообщений** при
  `MAX_DELIVER_MESSAGES=20`.
* **Влияние:** flood/rate-limit при длинном финальном тексте loop; несогласовано
  с guard'ом deliver.
* **Ожидаемое исправление:** ограничить `texts` тем же `MAX_DELIVER_MESSAGES`
  (или отдельной константой) и логировать усечение.

---

## 2. P2 — принятый at-заказ не должен тихо отменяться

**Вердикт: PASS по корневой причине; residual-пути silent-cancel остаются.**

Проверено:
* **RED на родителе:** `test_accepted_free_at_order_with_duration_delivers_not_cancelled`
  падает: `executor.calls == []`, заказ `CANCELLED` (подтверждён отдельным
  worktree от `a1d2f2bf7`).
* **GREEN на кандидате:** тот же end-to-end (реальные `compile_plan`,
  `TaskEffect`, shop worker, `DirectiveRunner`, SQLite) проходит: deliver
  реально исполняется, заказ `DELIVERED`.
* `AT_TRIGGER_GRACE_SECONDS=300`: и `shop_task_plan.parse_plan`, и
  `shop_task_effect.TaskEffect.handler` поднимают `expires_at` до
  `max(expires_at, at+300)`; для `at`-плана `expires_at` всегда непустой.
* `action_grants.extend_grant_expiry`: SQL `state=active AND expires_at IS NOT NULL
  AND expires_at > now AND expires_at < target` — только продление, только
  активный, не воскрешает revoked/expired (тест на это зелёный).
* Терминальный `expired`/`failed` без доставки в `settle_directive` вызывает
  `_notify_task_failure`; `Order.chat_id` существует, notifier подключён в
  `bot.py:1382/1403` через aiogram `bot.send_message`. Пользовательская
  отмена (`cancelled`/`stopped`) не дублирует панель. Тест с фейковым
  notifier зелёный; живой send не выполнялся (см. residual R2).

### RV-PAD-03 (P1/exactly-once, financial, блокирующий): частичный multi-deliver при `stop_on_failure: false` теряет unknown-сигнал

* **Ожидалось (и заявлено в freeze-report):** частичная отправка →
  `delivery_unknown`, settlement не делает автоматический refund уже
  произведённого эффекта.
* **Фактически (независимая проба):** в плане `deliver` из 3 сообщений второй
  send возвращает `None`; результат — состояние директивы `completed`,
  `last_error=''`, `outcome_unknown=False`. `settle_directive` в этом случае
  считает `attention=False` и вызывает `_fail_order(..., refund_attention=False)`
  → для платного заказа ставится полный refund при уже отправленных сообщениях.
  При дефолтном `stop_on_failure=True` сигнал сохраняется только через
  `last_error='delivery_unknown'` (state `failed`) — это работает, но хрупко.
* **Достижимость:** `_validate_limits` принимает `stop_on_failure: false`, и
  `parse_plan` сохраняет его, если модель его эмитит (в промпте поле не
  описано, поэтому вероятность низкая, но путь реален).
* **Влияние:** платный заказ может быть полностью возвращён после частичной
  доставки; нарушает exactly-once/финансовую семантику.
* **Ожидаемое исправление:** при любом частичном multi-send помечать исход
  шага durable-unknown (STEP_UNKNOWN или `_OUTCOME_UNKNOWN_KEY`) независимо от
  `stop_on_failure`; добавить тест на частичную отправку.

### RV-PAD-R1 (residual, не блокирует P2-сценарий): другие silent-cancel пути

Новый notifier покрывает только терминальные `expired`/`failed` в
`settle_directive`. Пути `_execute_job` (`effect_failed`, `execution_error`,
`execution_timeout`, `executor_unavailable`, grant/claim-отказы) и
`directive_missing` по-прежнему вызывают `_fail_order` без уведомления, т.е.
принятый free-заказ может закрыться молча при сбое применения эффекта. Это
pre-existing класс, не корневая причина live-P2; зафиксировать в backlog, не
расширять текущий фикс без решения владельца.

---

## 3. P3 — серверное время и часовой пояс

**Вердикт: PASS (движок), residual — prompt-зависимость.**

Проверено:
* `clock.local`/`clock.utc` считаются только из `ctx.now` (серверное мгновение
  claimed run) и `chat_clock.resolve_chat_timezone_sync(chat_id)`
  (`_resolve_ref_source`, строки 2765-2800); значение не берётся из модели/поиска.
  `ctx.now` выставляется runner'ом (`_run_claim_inner`, `now=int(ts)`).
* Fallback при недоступном поясе — честный UTC; `zoneinfo` ошибка → UTC.
* `parse_plan` для простого `interval` удаляет модельный `tz`; для
  `calendar`/weekday-interval пояс принудительно равен поясу чата (pre-existing).
* RED на родителе: `test_clock_local_ref...` (`directive_ref_invalid`) и
  `test_interval_plan_never_keeps_a_model_chosen_timezone`
  (`tz == Asia/Yekaterinburg`) падают; на кандидате зелёные.
* **RV-PAD-R4:** модель всё ещё может искать время веб-поиском или написать
  свой пояс в свободном тексте deliver — это prompt-зависимость, freeze-report
  её честно признаёт. Детерминированные движковые пути утечки не имеют.

---

## 4. Регрессия, RED/GREEN, пин

**Новый файл `tests/test_prod_agentic_delivery_258302.py`:**
* Кандидат: **9 passed**.
* Родитель `a1d2f2bf7` (копия через `git archive`, тот же набор): **9 failed**.
  RED честный; фактически 9/9, а не «6/6» как в freeze-report (не влияет).

**Целевой набор** (14 файлов из freeze-report):
* **331 collected: 330 passed, 1 failed** — ровно pre-existing
  `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  (`lore_worker.py:709` устарел). На родителе тот же тест падает. Это
  соответствует «330 passed, 1 deselected», если указатель деселектнут.

**Широкий прогон `-k "shop or directive or schedule_calendar or action_grant"`:**
* Кандидат: **785 passed, 4 failed, 24448 deselected**.
* Родитель: **785 passed, 4 failed, 24448 deselected** (идентично).
* 4 pre-existing: `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
  + 3 теста `test_shop_union_grants.py` (`grant_unavailable`). Подтверждено
  отдельным прогоном на родителе (5 failed, 1 passed в фокусном наборе).
* Новых регрессий нет.

**Пин/сеал (не laundering):**
* `factory_set_fingerprint() == e55b2833e4bf == FACTORY_SET_SHA256_12`.
* `sha12(SHOP_TASK_PLAN_SYSTEM_PROMPT) == fdb020f0d8d8 == FACTORY_REVISION_SEALS["shop.task_plan"][1]`,
  label `shop-task-plan-04`. `test_evol018_prompt_audit::test_factory_seals_match_labels_and_text`
  зелёный. Оба сторожа (`test_p0_prompts_core`, `test_expression_isolation_followup`)
  пересчитаны осознанно и сверяют литерал с фактической печатью набора.

**Статика:** `compileall` изменённых файлов — exit 0; `git diff --check` — exit 0.

---

## 5. Scope, схема, Stars

* Изменены только относящиеся к корректировке файлы: `bot.py`,
  `services/{managed_directives,shop_task_plan,shop_task_effect,action_grants,shop_execution,prompt_registry}.py`,
  два pin-теста, новый тест, freeze-report.
* DDL/схема не менялись; `extend_grant_expiry` использует существующие колонки.
* Stars-пути не затронуты; notifier не вызывает refund API, только сообщает.
* Существующие пользовательские prompt-override не перезаписываются кодом
  (пин — стандартный factory-seal механизм).

## 6. Deployment safety / rollback

* Изменение **code-only** на v59; миграция/конфиг не нужны.
* После approval — штатный deploy (`git pull --ff-only` + `systemctl restart admin_bot`),
  затем обязательная **агентская** live-переприёмка P1/P2/P3 (не владелец).
* **Rollback:** revert коммита; схема не меняется. Но директивы, созданные под
  новым синтаксисом (список `deliver.text`, `clock.*`, `loop.separate`), под
  старым кодом исполняться не смогут (старый executor ожидает строку/не знает
  `clock`), а продлённые `expires_at` грантов останутся в БД. Rollback-план
  должен учитывать эти in-flight строки; для pet-проекта риск ограничен.

## 7. Residual risks

* **R2:** live Telegram E2E на кандидате не выполнялся (кандидат не развёрнут;
  «Тестовая» не использовалась). Это post-deploy proof, не блокер release
  preparation; выполнять агенту через `tools/telegram_e2e`, не владельцу.
* **R3:** rollback-оговорка выше.
* **R4:** P3 prompt-зависимость (модель может искать время/писать свой пояс).
* **R5:** `loop.separate` делит только по пустым строкам; ответ с одиночными
  переводами строк не разделится (prompt-зависимость).
* Уведомление для paid+attention формулирует «возврат звёзд оформляется», хотя
  attention означает ручной разбор — косметика, не финансовая операция.

## 8. Что проверено независимо (артефакты)

* Собственные throwaway-пробы (временная копия кандидата вне repo):
  emergency stop между сообщениями multi-deliver; 50-абзачный `loop.separate`;
  частичный send при `stop_on_failure=True/False`.
* RED на родителе и GREEN на кандидате для всех 9 новых тестов; baseline
  сравнение широкого набора; сверка пина/сеала; `compileall`; `git diff --check`.
* Временные копии/пробы удалены после проверки; worktree кандидата не изменён
  (кэш pytest удалён).

**Итог: NEEDS_FIXES** — исправить RV-PAD-01 (per-send gate), RV-PAD-02 (bound
`loop.separate`) и RV-PAD-03 (durable unknown при частичном send), затем
повторно проверить затронутые инварианты и добавить соответствующие тесты.

---

# r2 re-review — candidate `79a05c0f0` (parent `58ba2700f`, base `a1d2f2bf7`)

**Дата:** 2026-12-03
**Кандидат r2:** `79a05c0f0eced3695ddcf5a7505cb7bea16492d3`
(branch `fix/prod-agentic-delivery-2026-12-03`)
**Вердикт r2:** **APPROVED_FOR_RELEASE_PREPARATION**

Все три блокирующие находки r1 (RV-PAD-01/02/03) исправлены. Независимые
пробы и тесты GREEN, RED на r1/base подтверждён, регрессий нет. Остаются только
неблокирующие residual-наблюдения (см. ниже).

## RV-PAD-01 — per-send gate: ИСПРАВЛЕНО (PASS)

* **Fix:** `_step_live_gate(ctx, ...)` переиспользует
  `_GatedLoopRouter.assert_live` (directive state/generation/revision, expiry,
  `is_stopped`, `managed_action_gate`, `check_generation`) и вызывается перед
  КАЖДЫМ `sender` в `deliver` (`managed_directives.py:3063-3096`). Блокировка
  после ≥1 отправки → `delivery_unknown` + `outcome_unknown: True` с уже
  отправленными `message_ids`; до первой отправки → чистый отказ.
* **Мой исходный probe (повторён на r2):** emergency stop после сообщения 1 →
  `sent == ['one']`; step `state == 'unknown'`, `reason == 'delivery_unknown'`,
  `result == {'delivered_count': 1, 'message_ids': [9001]}`; директива
  `last_error == 'delivery_unknown'`, `outcome_unknown == True`.
* **Детерминизм claimed-run instant:** отдельная проба с
  `expires_at = AGENT_NOW + 100` и запуском `now=AGENT_NOW` отправила оба
  сообщения. Если бы gate использовал реальное время (`time.time()` >> expiry),
  он заблокировал бы уже первую отправку; используется `ctx.now`
  (claimed run instant), затем `now_fn`.
* **RED на r1 `58ba2700f`:** `test_multi_deliver_rechecks_gate_before_each_message`
  падает (`['one','two','three'] != ['one']`).
* **GREEN r2:** тест проходит; мой probe проходит.
* **Directive-state cancel (доп. probe):** `cancel_directive` между сообщениями
  тоже останавливает остаток (`sent == ['one']`). Но `cancel_directive` меняет
  state/generation и durable помечает шаг `skipped/cancelled` (`state='skipped'`,
  `reason='cancelled'`); executor возвращает `delivery_unknown` с уже
  отправленным id, однако runner не может записать его (CAS/generation change).
  Заказ идёт по существующему user-cancel/refund пути. Это не регрессия (r1
  отправил бы все 3 и тоже сделал refund); если для explicit cancel нужен
  partial-attention, это отдельное продуктовое решение. Основной кейс
  RV-PAD-01 — emergency-stop/revoke, когда directive остаётся `active` —
  durable-пишет `delivery_unknown` + `message_ids` (подтверждено).

## RV-PAD-02 — bound `loop.separate`: ИСПРАВЛЕНО (PASS)

* **Fix:** единый `_split_separate_messages(text, limit=MAX_DELIVER_MESSAGES)`;
  пустые части отбрасываются, усечение до `MAX_DELIVER_MESSAGES=20` с
  WARNING-логом. `_execute_loop` использует только его; второго unbounded
  split-пути в delivery-фиче нет (прочие `re.split` в `direct_execution`,
  `factcheck`, `youtube` — не этот путь).
* **Мой probe:** 0→0, 1→1, 20→20, 21→20, 50→20; `loop.separate` с 50 абзацами
  отправляет ровно 20 сообщений.
* **RED на r1:** helper отсутствовал (5 parametrized + 50→50 падают).
* **GREEN r2:** `test_separate_messages_are_bounded[0/1/20/21/50]` и
  `test_loop_separate_fifty_paragraphs_is_bounded` проходят.
* **Residual (не блокирует):** сигнал усечения — только WARNING-лог, в
  step-result/пользовательское сообщение флаг `truncated` не попадает. Если
  нужен user-visible signal, добавить поле в result.

## RV-PAD-03 — durable unknown при частичной доставке: ИСПРАВЛЕНО (PASS)

* **Fix:** `deliver`/`loop` возвращают `outcome_unknown: True` при частичной
  отправке; `_run_claim_inner` маппит `outcome_unknown`/`delivery_unknown` в
  `STEP_UNKNOWN`; `complete_step` durable-пишет `_OUTCOME_UNKNOWN_KEY`
  НЕЗАВИСИМО от `stop_on_failure`.
* **Мой probe (paid task, `stop_on_failure: false`, 2-й send → None):**
  step UNKNOWN, `outcome_unknown == True`, заказ `FAILED`,
  `financial_state == REFUND_ATTENTION`, refund `attention` (авто-refund нет).
* **Полностью доставленный батч (3/3):** `sent == ['a','b','c']`, заказ
  `DELIVERED`, `financial_state == STARS_PAID`, `delivery_confirmed == True`,
  `outcome_unknown == False` — штатный settlement.
* **Чистый pre-delivery failure (1-й send → None):** `sent` пуст по
  `sent_ids`, заказ `FAILED`, `financial_state == REFUND_PENDING` — обычный
  refund, не attention.
* **RED на r1:** `test_partial_multi_deliver_is_durable_unknown_no_auto_refund`
  падает (`outcome_unknown False`).
* **GREEN r2:** тест проходит; мои probes проходят.

## RV-PAD-R1 — `directive_missing` notice и `_execute_job` gap

* **Fix:** в `settle_task_orders` путь `directive_missing` после терминального
  перехода отправляет тот же buyer-visible notifier
  (`shop_execution.py:1381-1391`), только если `fresh.status in (FAILED,
  CANCELLED)`.
* **Мой probe (free task):** `CANCELLED`, notice `directive_missing`.
* **Мой probe (paid task):** `FAILED`, `REFUND_PENDING`, notice с
  `attention=True`, `payment=True`; формулировка «возврат звёзд оформляется»
  корректна для REFUND_PENDING.
* **Мой probe (non-task EXECUTING order, `was_directive=False`):** notice НЕ
  отправляется. `_task_directive` возвращает `True` только для task-директив
  (`product_key is TASK` или `execution_ref` = `md1_...`), поэтому task-worded
  уведомление не уходит в непроверенные типы продуктов.
* **Список gap-локаций `_execute_job` точен** (проверено по файлу):
  `execution_timeout` 633, `execution_error` 643, mismatch 725,
  checkpoint-unreadable 757, delivery-record-failed 774/777, unknown 784,
  checkpoint-unwritable 801/839, gate/claim 809/818/824/831,
  executor_unavailable 867, effect-failed 872/880, delivery-record-failed
  954/957, execution_orphaned 1115. Это pre-existing класс, намеренно не
  расширялся; универсальное уведомление там действительно рисковало бы
  неверной (task) формулировкой для других продуктов.

## Регрессия и evidence r2

* **Новый файл r2:** 18 тестов, все GREEN.
* **Новый файл на r1 `58ba2700f`:** **9 failed, 9 passed** (RED). Freeze-report
  §6 говорит «8 падений»; фактически 9 — дополнительно падает
  `test_directive_missing_notifies_buyer` (на r1 notice не отправляется).
  Это неточность счётчика в отчёте, не дефект кода.
* **Targeted (14 файлов):** **339 passed, 1 failed** — тот же pre-existing
  `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  (`lore_worker.py:709`). На base `a1d2f2bf7` тот же тест падает.
* **Broad `-k "shop or directive or schedule_calendar or action_grant"`:**
  * r2: **786 passed, 4 failed** (1 durable-union + 3 `test_shop_union_grants`).
  * base `a1d2f2bf7`: **785 passed, 4 failed** — те же 4 pre-existing.
  * +1 passed в r2 — новый `test_directive_missing_notifies_buyer` (матчит
    `directive`); регрессий нет.
* **`compileall`** изменённых файлов — exit 0; **`git diff --check`** — exit 0.
* **Пин/сеал:** r2 не трогает `prompt_registry`; значения r1 сохранены
  (`e55b2833e4bf`, `shop-task-plan-04`/`fdb020f0d8d8`).
* **Схема/DDL:** не менялись. **Stars:** не затронуты. **v59/exactly-once:**
  per-send gate — только read-only (`managed_action_gate`, `check_generation`,
  `is_stopped`), `consume_for_action` по-прежнему один раз на шаг.

## Deployment safety / rollback

* Изменение code-only на v59; миграция/конфиг не нужны.
* Rollback-оговорки (точно, из r1 §6): revert коммита; in-flight директивы,
  созданные с новым синтаксисом (`deliver`-список, `clock.*`, `loop.separate`),
  под старым кодом исполняться не смогут; продлённые `expires_at` грантов
  останутся в БД. Freeze-report §6 эти caveat'ы не повторяет — рекомендую
  сослаться на r1 §6 (не блокирует).
* Live Telegram E2E на кандидате не выполнялся (кандидат не развёрнут) —
  post-deploy proof, выполняется агентом, не владельцем.

## Residual risks r2 (не блокируют)

1. Directive cancel mid-batch: остаток сообщений останавливается, но durable шаг
   помечается `skipped/cancelled` (explicit user cancel), а не
   `delivery_unknown`; executor-return всё равно содержит уже отправленные id.
   Не регрессия r1; partial-attention для cancel — отдельное решение.
2. Сигнал усечения `loop.separate` — только WARNING-лог, не user-visible.
3. Нет отдельных тестов на «полностью доставленный батч» и «pre-delivery
   refund»; мои probes подтверждают поведение, но регрессионные тесты стоит
   добавить.
4. Freeze-report r2: RED-счётчик «8» вместо фактических 9; broad «785» вместо
   786 (разница — новый `directive_missing` тест). Косметика отчёта.
5. `_shop_task_failure_notifier` для attention-кейсов говорит «возврат звёзд
   оформляется», хотя attention = ручной разбор (косметика, pre-existing).
6. P3 остаётся prompt-зависимым для свободного текста/веб-поиска (движковые
   пути детерминированы).
7. Live E2E — post-deploy.

**Итог r2: APPROVED_FOR_RELEASE_PREPARATION.**


