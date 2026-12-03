# SHOP-AGENTIC-EXECUTION-01 — независимое ревью R1

**Verdict: NEEDS_FIXES**
**Дата:** 2026-12-03
**Ревьюер:** независимый Reviewer (read-only product; этот файл — единственная запись)
**Кандидат:** `f118e959b024b64e24fc84d33408a2c984da195a` (tree `3dc19ef01ef58c31d044c1f15c11d487068b964b`)
**Продуктовый коммит:** `b178d5c4c7e34e1079d4ed8e61c6b46206e06340` (tree `62bdb46b7ee21b076ed480bb1ad83f02c33c37f3`)
**Предшественник:** `c58b0090b0767b587323a8d9c3df07e09b08c82a`
**База сравнения:** `a03c7de9e89d46a9af16201778f66ed1a1f6d5aa`
**Контракт:** `plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md` §1–§28; design `plans/features/epic-living-personality/design-auction-conflict-calendar.md`.

Проверено фактическое содержимое, не summary. Кандидат не деплоился, не пушился, SSH/Stars/ production не затрагивались. Ветка локальная; рабочее дерево после временных проверок чистое.

---

## 1. Идентичность и состав

```
git rev-parse HEAD                    -> f118e959b024b64e24fc84d33408a2c984da195a
git cat-file -p f118e959b            -> tree 3dc19ef..., parent b178d5c4c
git cat-file -p b178d5c4c            -> tree 62bdb46..., parent c58b0090b
git diff --stat b178d5c4c..f118e959b -> только evidence/shop-agentic-execution-01.md (+247)
git diff --name-status a03c7de9e..f118e959b -> 15 файлов; см. §7
```

Коммит `f118e959b` — docs-only поверх продуктового `b178d5c4c`; продуктовое содержимое кандидата — ровно `b178d5c4c`.

---

## 2. Три заявленных дефекта: RED на `c58b0090b`, GREEN на кандидате

Для RED создавался временный detached checkout `c58b0090b`; тестовые файлы кандидата копировались только в этот временный checkout; после прогонов checkout удалён. Для (a) дополнительно использовался отдельный минимальный repro, вызывающий реальный L2 entrypoint.

### (a) L2 writer: `NameError` при composer ON

**RED (`c58b0090b`).** Временный тест вызывает `DirectChatService._l2_write_answer(...)` с composer ON, как это делает реальный L2-путь `c58b0090b` (без `speaker_user_id`, которого тогда не было). Результат: тест, ожидающий `NameError`, **прошёл** — код действительно падает на неопределённом `user_id`. Причина по исходнику: `c58b0090b` в `_l2_write_answer_impl` вызывает `_compose_speech_system(..., speaker_user_id=(int(user_id) or None), ...)`, но `user_id` в этой функции не определён и в неё не передаётся.

**GREEN (кандидат).** `tests/test_soul1_core_composer_integration.py::test_participant_behavior_core_reaches_real_l2_for_that_speaker` — passed. Тест проверяет именно реальный L2 entrypoint: participant overlay `shop.personality.user:<uid>` выбирается для ответа этому speaker, а другой speaker его не наследует. В кандидате `_l2_write_answer_impl` получил параметр `speaker_user_id`, оба реальных call site (`~7009`, `~7902`) передают `int(user_id) or None`, `prompt_composer.resolve_core_ref` читает participant-ключ и делает fallback на chat-wide.

**Оценка:** дефект (a) подтверждён и исправлен; GREEN-тест не подменяет entrypoint прямым вызовом `resolve_core_ref`.

### (b) Terminated-sweep: невалидный SQL

**RED (`c58b0090b`).** Скопированный регрессионный тест `test_cancelled_behavior_overlay_cleared_by_terminated_sweep` **упал**: `effect.maintain()` вернул пустой список, overlay не очищен. В логе:
`ValueError: unsupported format character '"' (0x22) at index 1` в `services/managed_directives.py:1627`
(`'%"action":"%s"%%' % _clean(...)`). Ошибка ловилась в `maintain` как best-effort, поэтому отмена/expiry/failed/stopped overlay никогда не очищались.

**GREEN (кандидат).** Тот же тест в составе `tests/test_shop_agentic_execution.py` — passed. В кандидате SQL строится конкатенацией `'%"action":"' + _clean(step_action, 32) + '"%'`; добавлен `not_expired_before`, чтобы не перебирать уже истёкшие terms. Проверка `test_terminated_behavior_sweep_skips_expired_terms` и `test_cancelled_behavior_overlay_cleared_by_terminated_sweep` проходит.

**Оценка:** дефект (b) подтверждён и исправлен. Семантика «читатели игнорируют expired overlay» не подменяет очистку отменённых/остановленных, у которых term ещё не истёк.

### (c) Loop: dispatch инструмента, не объявленного планом

**RED (`c58b0090b`).** Скопированный `test_loop_cannot_call_a_tool_the_plan_did_not_declare` **упал**: `FakeRouter.calls` содержал `recognize_image` (то есть LLM-вызов дошёл до реального dispatch), финальный текст был доставлен; состояние директивы не стало `failed` с `loop_tool_forbidden`. В `c58b0090b` declared list ограничивал только prompt, но не `dispatch`.

**GREEN (кандидат).** Тест passed: `router.calls == []`, `sender.sent == []`, директива `STATE_FAILED`, `last_error == loop_tool_forbidden`. В `_GatedLoopRouter.dispatch` первая проверка — `if str(name) not in self._declared_tools: raise _LoopBlocked(REASON_LOOP_TOOL_FORBIDDEN)`; она выполняется до `get_directive`, `is_stopped`, `managed_action_gate`, `check_generation` и до любого внешнего dispatch. То есть отказ происходит до эффекта и до авторизационного side effect для этого вызова.

**Оценка:** дефект (c) подтверждён и исправлен; порядок проверки правильный.

---

## 3. Покрытие контракта §1–§28 (независимая оценка)

Статусы: **implemented** — подтверждено кодом и тестом в этом срезе; **partial** — реализована часть, остальное честно вне среза; **wired-only** — используется существующая механика без нового доказательства; **out** — отдельный срез/не входит.

| § | Статус | Фактическое основание |
|---|---|---|
| 1–2 (универсальность, отсутствие хардкода) | implemented | generic step list, нет серверного count/lexical handler; `test_ten_step_sequence_is_generic_sender_receipts` проходит через реальный order/store/directive chain. |
| 3 (композиция) | partial | one-shot, sequence, repetition, at/interval/event, `$ref`; **parallel и explicit branch не добавлены** (tool_loop последовательный); semantic replanning не добавлялся. |
| 4 (capability truth) | partial | loop-поверхность фильтруется по `action_policy` metadata и live tool schemas; полная инвентаризация реестра не перепроверялась. |
| 5 (обычное общение vs платное) | wired-only | продуктовое правило существующее; новый лексический триггер не вводился; семантический классификатор не менялся. |
| 6 (условия завершения) | partial | at/interval/event + limits/expires; behavior.set требует end; calendar/duration — вне среза. |
| 7 (длительные/интенсивные, оценка) | out | отдельный `SHOP-SCHEDULE-CALENDAR-01`; в этом кандидате нет. |
| 8 (календарь/время) | out | event-поверхность расширена, calendar trigger не добавлялся. |
| 9 (пропуски) | wired-only | используются существующие durable step/event/occurrence semantics; новая misfire-политика не добавлялась. |
| 10 (события) | implemented | message/photo/video/... + user_id/chat_id/message_id/reply_to_bot/has_media/media_kind/text_contains/every_n; integer projection, транзакционный dedup; тесты есть. |
| 11 (адресная доставка) | partial | current chat + reply target + participant overlay; DM-канал отсутствует (честно вне среза). |
| 12 (периодические свежие данные) | wired-only | interval повторно исполняет steps; loop может объявить fetch tools; live fresh-data proof нет. |
| 13 (изменение поведения) | implemented для composer ON; partial | overlay `chat_params.overrides`, participant key, expiry, conflict, cancel/emergency cleanup; composer OFF не рендерит overlay — честно зафиксировано в evidence. |
| 14 (композиция инструментов) | implemented для declared surface | `$ref` несёт реальные ids/текст; tool receipt `message_id`; loop возвращает text/message_id; тесты. |
| 15 (состояние/подтверждение) | implemented, с дефектом F1 | durable step rows, prior results, delivery receipt; но финальная доставка loop не перепроверяет отмену/stop (F1). |
| 16 (отмена/конфликт/аварийная остановка) | **partial, дефект F1** | behavior conflict, gate перед inner dispatch; **финальная отправка loop после cancel/emergency stop не гейтится**. |
| 17 (live matrix) | not run | вне среза; evidence честно говорит «not run». |
| 18 (robustness) | partial (in-process) | restart между steps, duplicate consume, cancel/stop mid-run, event dedup; live/restart production не проверялись. |
| 19 (лимиты платформы) | not changed | новых message/step/tool caps не вводилось; delivery failure честный. |
| 20 (безопасность агента) | partial, дефект F1 | declared-tool gate, participant allow-list, chat-mismatch refusal, grant/stop gate; финальный send loop обходит stop/cancel. |
| 21 (независимые неизвестные сценарии) | reviewer check | независимый probe cancel/stop во время финальной генерации нашёл F1; см. §4. |
| 22 (live acceptance) | not run | вне среза; Live Telegram не трогали. |
| 23 (длительные без ожидания) | out | calendar slice. |
| 24 (evidence per check) | this file | — |
| 25 (defect repair loop) | implemented для трёх дефектов | (a)(b)(c) имеют RED/GREEN; см. §2. |
| 26 (no artificial limits) | held | новых token/money/step/instruction quota не найдено; `every_n`, declared tools, `max_runs` — условия плана/пользователя. |
| 27 (Definition of DONE эпика) | partial | срез закрывает execution grammar; calendar/auction/DM/live остаются. |
| 28 (порядок) | held | новых epic/executor/scheduler/migration нет. |

---

## 4. Найденные риски и независимые counterexamples

### F1 — BLOCKING: финальная доставка `loop` не перепроверяет cancel/emergency stop

**Ожидаемо (контракт §16, §20):** после отмены директивы или аварийной остановки новые внешние эффекты не выполняются; перед существенным внешним действием проверяется актуальность полномочия.

**Фактически:** `services/managed_directives.py::_execute_loop` после `chat_with_tools(...)` сразу вызывает `sender(...)`. `_GatedLoopRouter` проверяет state/generation/revision/stop/grant только на `dispatch`, но не на финальный текст. Если отмена или `engage_emergency_stop` происходят во время последней LLM-генерации (после последнего tool dispatch), финальное сообщение всё равно отправляется.

**Воспроизведение (независимый временный probe, не в продуктовом тесте):**
- создать loop-директиву с declared tool `execute_web_search`;
- fake LLM в `generate_chat` сначала вызывает `md.cancel_directive(...)`, затем возвращает финальный текст;
- `DirectiveRunner.run_once` → `sender.sent == [(-100..., 'СООБЩЕНИЕ ПОСЛЕ ОТМЕНЫ', None)]` — сообщение отправлено после отмены.
- тот же probe с `grants.engage_emergency_stop(..., admin_verified=True)` → `sender.sent == [(-100..., 'СООБЩЕНИЕ ПОСЛЕ STOP', None)]` — сообщение отправлено после emergency stop.

**Impact:** пользователь отменяет поручение или администратор нажимает аварийную остановку, а бот всё равно публикует финальный результат loop; это прямое нарушение §16/§20 и credible production hazard. Severity: blocking.

**Требуемое исправление:** перед `sender` в `_execute_loop` повторно прочитать директиву и проверить `state == ACTIVE`, `generation/revision` не изменились, `is_stopped(scope)`, `managed_action_gate`, `check_generation`; при отказе вернуть `{"ok": False, "reason": "directive_changed"/"emergency_stop"}` без вызова sender. Добавить тесты «cancel во время финальной генерации» и «emergency stop во время финальной генерации» с `sender.sent == []`.

### F2 — non-blocking: loop + последующий deliver может дать два сообщения

`loop` сам доставляет финальный текст; если план содержит после него `deliver` (или `$ref steps.<loop>.text`), пользователь получит два сообщения. Evidence это признаёт non-blocking и объясняет planner prompt. Это не блокирует release, но требует prompt-контракта/проверки, чтобы планер не ставил deliver после self-delivering loop без явного намерения двух сообщений.

### F3 — non-blocking: terminated sweep может starvation-ить при backlog > limit

`list_directives(... step_action="behavior", not_expired_before=..., limit=budget)` сортирует по `created_at ASC`; уже очищенные cancelled-директивы с `expires_at IS NULL` (term только на step) остаются в выборке и каждый цикл занимают budget. При >budget таких строк более новый cancelled participant overlay может не очищаться до своего expiry. Это не бесконечная утечка (reader игнорирует expired), но отложенная очистка; нужен processed/updated marker или сортировка по updated_at. Non-blocking при текущем масштабе.

### F4 — release-preparation requirement: rebase на 2.58.299

Кандидат стоит на линии 2.58.298 (`a03c7de9e`), production — 2.58.299 (`8a95291e0`) с v59 claims. Merge-base — `a03c7de9e`. В 2.58.299 уже есть `services/shop_claims.py`, v59 migration, `shop_auction.py`, frozen plan `terms["plan"]`, order fencing и settlement facts (`delivery_confirmed`/`outcome_unknown`/`list_by_order`), а также изменены те же файлы: `bot.py`, `managed_directives.py`, `shop_task_effect.py`, `shop_personality_effect.py`, `direct_chat_service.py`, `prompt_registry.py` и prompt-pin тесты.

Rebase обязан:
1. Сохранить 2.58.299 order fencing/frozen plan/settlement (`_fresh_order`, post-create fence, `terms["plan"]`, `delivery_confirmed`, `outcome_unknown`, `list_by_order`) и не возвращать удалённый `has_completed_step`.
2. Смержить candidate `overrides`/cancel overlay в `shop_task_effect` с `order_reader` и frozen plan; компилятор должен питать preflight frozen plan, а не компилировать второй план после оплаты.
3. Смержить participant behavior/terminated sweep в `shop_personality_effect` с 2.58.299 supersede/claims.
4. Смержить `_directive_overrides`, sender message id и `build_tool_executor(db/llm/overrides)` в `bot.py` с claims/auction wiring.
5. Пересчитать `FACTORY_SET_SHA256_12` на merged tree: на 2.58.299 база `dd1012fccc71`, кандидатский pin `a0b02b167086` валиден только для `a03c7de9e`; тесты `test_expression_isolation_followup`/`test_p0_prompts_core` нельзя переносить как есть.
6. Заново прогнать 27/36/9/124/542/4 и base-identity на merged SHA; текущее доказательство не переносится на другой SHA.

Никакое поведение этого кандидата не зависит от утверждения, что rebase «сломается»; логика $ref/behavior/loop аддитивна и мержится. Но blind rebase может молча потерять 2.58.299 fencing/settlement — это главный release-risk, а не аргумент против rebase.

---

## 5. Тесты: фактические прогоны

Окружение: Windows, Python 3.12.0, проектный `.venv`; реальные stores/temp SQLite; Telegram/LLM edges — fakes в focused tests.

| Прогон | Результат |
|---|---|
| `tests/test_shop_agentic_execution.py` | **27 passed** |
| `tests/test_shop_personality_task_effects.py` | **36 passed** |
| `tests/test_soul1_core_composer_integration.py` | **9 passed** |
| focused: agentic + personality_task + task_delivery_state + managed_directives + soul1_composer | **124 passed** |
| `tests/test_shop_*.py` (20 files) + `tests/test_managed_directives.py` на кандидате | **542 passed, 4 failed** |
| тот же набор на detached `a03c7de9e` | **514 passed, 4 failed** |
| prompt-набор (12 файлов, независимо) | **188 passed, 5 failed** (IDs совпадают с builder) |
| `python -m compileall -q services bot.py tests/...` | rc 0 |
| `git diff --check` | rc 0 |

4 падения кандидата и базы — одни и те же ID:
`test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
`test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`,
`test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`.
Все четыре падают одинаково на base (`grant_unavailable`, `paid.enqueued is False`); новых падений/флаки/hang в целевых прогонах нет. Prompt 5 падений также base-identical по IDs.

QA note: focused-прогоны печатают `WARNING: closed 33 leaked aiosqlite connection(s)`; это не fail и не новый функциональный дефект, но стоит держать в поле зрения при расширении тестов.

---

## 6. Base-identity proof

- Временный detached checkout: `git worktree add --detach <temp> a03c7de9e`; `git rev-parse HEAD` = `a03c7de9e89d46a9af16201778f66ed1a1f6d5aa`; `git status --porcelain` пуст.
- На нём тот же shop-set: **514 passed / 4 failed**, IDs ровно те же, что на кандидате.
- Временный checkout удалён (`git worktree remove`), `git worktree list` не содержит `review-shop`.
- Для RED дефектов использовался отдельный detached `c58b0090b`; тестовые копии и checkout удалены. Продуктовое дерево кандидата после временных probe-файлов снова чисто (`git status --porcelain` пуст).

---

## 7. Исключённые файлы, миграции, production

`git diff --name-only a03c7de9e..f118e959b` содержит только:
`bot.py`, `services/direct_chat_service.py`, `services/managed_directives.py`, `services/prompt_composer.py`, `services/prompt_registry.py`, `services/shop_personality_effect.py`, `services/shop_personality_session.py`, `services/shop_task_effect.py`, `services/shop_task_plan.py`, плюс evidence и три test-файла.

Не изменены: `services/shop_panel.py`, `handlers/shop_panel.py`, `services/shop_store.py`, `services/shop_orders.py`, `services/shop_claims.py`, `services/database.py`; **миграция не добавлена**. Нет production/SSH/Stars-действий, нет push/deploy.

---

## 8. Честность evidence

Evidence `shop-agentic-execution-01.md` в основном честно отделяет implemented/partial/wired-only/not-run; «not covered» список корректен для live, production flags, calendar, DM, parallel/branch, auction/claims, Real Stars. Но:

1. §16 заявлен как implemented («loop gate re-checks before every inner dispatch»), тогда как финальная доставка loop не гейтится; это **overclaim**, подтверждённый F1.
2. Non-blocking список не содержит cancel/emergency-stop race; это не «известное ограничение», а дефект, требующий исправления.
3. §4 формулировка «compiler filters its surface» скрывает, что фильтр `is_safe_loop_tool` применяется и к обычным `tool` steps, не только к loop; тест `test_compiler_rejects_privileged_tool...` это закрепляет. Это может быть намеренной security-политикой, но должно быть явно указано как сокращение поверхности purchased task, а не только loop.

---

## 9. Verdict

**NEEDS_FIXES.** Блокирующее: **F1** — финальная доставка `loop` после cancel/emergency stop. После исправления F1 и повторного независимого review исправленного участка кандидат может быть approved for release preparation; отдельным обязательным условием остаётся rebase на 2.58.299 с сохранением v59/claims, frozen-plan и settlement fencing и пересчётом prompt fingerprint. Три заявленных дефекта (a)(b)(c) действительно исправлены; 27/36/9/124/542/4 и base 514/4 воспроизведены; новых падений нет.
