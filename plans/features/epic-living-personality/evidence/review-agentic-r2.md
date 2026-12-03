# SHOP-AGENTIC-EXECUTION-01 — независимое bounded re-review R2

**Verdict: APPROVED_FOR_RELEASE_PREPARATION**
**Дата:** 2026-12-03
**Ревьюер:** независимый Reviewer (read-only product; этот файл — единственная запись)
**Кандидат:** `abec8ed404e2a9bcc05d0f2836f9934fabcafe75` (tree `09c69aca427ee3fc77dfe9b46bc0d0d4058e5da5`)
**Продуктовый коммит:** `09e89cfeb89d0db787775c3755c2f23a31ecef26` (tree `32f5c7da2fa9dd911655e312f5296cfed4d2138b`)
**Предшественник R1:** `f118e959b024b64e24fc84d33408a2c984da195a`
**R1 review:** `f56426ba09bdb0e914026d866c4ac5d444c2162c` (verdict NEEDS_FIXES, F1 blocking)
**База:** `a03c7de9e89d46a9af16201778f66ed1a1f6d5aa`

---

## 1. Идентичность и точный delta

```
git rev-parse HEAD -> abec8ed404e2a9bcc05d0f2836f9934fabcafe75
git cat-file -p abec8ed404 -> tree 09c69aca..., parent 09e89cfeb
git cat-file -p 09e89cfeb -> tree 32f5c7da2..., parent f56426ba0
git diff --numstat f56426ba0..09e89cfeb:
  36  7  services/managed_directives.py
  91  0  tests/test_shop_agentic_execution.py
git diff --numstat 09e89cfeb..abec8ed404:
  115 8  plans/features/epic-living-personality/evidence/shop-agentic-execution-01.md
```

`abec8ed404` — docs-only поверх продуктового `09e89cfeb`. Дельта продукта относительно R1 review-коммита `f56426ba0` ровно **+36/−7** в `services/managed_directives.py` и **+91** в `tests/test_shop_agentic_execution.py`. При сравнении напрямую с `f118e959b` в diff также виден мой R1 evidence-файл (`review-agentic-r1.md`, 197 строк), который был закоммичен между этими SHA; это документация, не продуктовое изменение. Иных продуктовых файлов нет.

---

## 2. R1-F1: RED на `f118e959b`, GREEN на кандидате

Для RED создан временный detached checkout `f118e959b`; в него скопирован только candidates тест-файл; checkout удалён после прогона. Использовались реальные `DatabaseService`/SQLite, fake только LLM/TG transport.

### RED (`f118e959b`)

```
pytest tests/test_shop_agentic_execution.py::test_loop_cancel_during_final_generation_sends_nothing
pytest ...::test_loop_emergency_stop_during_final_generation_sends_nothing
pytest ...::test_loop_clean_final_delivery_after_gate_sends_once
-> 2 failed, 1 passed
```

Оба race-теста падают на `assert sender.sent == []`; фактически `sender.sent == [(-1001234567890, 'ФИНАЛ', None)]`. То есть на `f118e959b` cancel/emergency stop, закоммиченные внутри `generate_chat`, не останавливали финальную отправку. Clean-control проходит, то есть RED не вызван поломкой самого loop.

### GREEN (`09e89cfeb`/candidate)

```
tests/test_shop_agentic_execution.py -> 30 passed  (27 + 3)
те же три теста отдельно -> 3 passed
```

В кандидате `_execute_loop` вызывает `await proxy.assert_live()` непосредственно перед `sender`; на `_LoopBlocked` возвращает `{"ok": False, "reason": "loop_delivery_blocked"}` без отправки. Оба race-теста и clean-control проходят.

---

## 3. Качество guard: тот же набор проверок, без второго authority

`_GatedLoopRouter._check_live()` — извлечённый существующий код. Он проверяет:

- `self._expires_at` (ctx/directive expiry) по `self._now()`;
- наличие `db` (иначе `loop_gate_unavailable`);
- `get_directive(...)`: `state == ACTIVE`, `generation == expected`, `revision == expected`;
- `current.expires_at` повторно;
- `grants.is_stopped(self._scope_key)`;
- `grants.managed_action_gate(self._action_ref, scope_key=...)`;
- `grants.check_generation(grant_id, grant_generation, now=...)`.

`assert_live()` — публичная обёртка ровно над `_check_live()`; это не второй набор правил и не более слабая копия. `dispatch()` сохраняет прежний порядок: **сначала** отказ по `declared_tools` (до любых DB/authority вызовов), **затем** `_check_live()`. Новых authority-компонентов, grant-путей, лимитов, таймаутов или token/message quotas не добавлено. `REASON_LOOP_DELIVERY_BLOCKED` — только машинный код результата; подробная причина пишется в лог.

Остаётся обычное окно check-then-act между `assert_live()` и вызовом `sender` (в коде нет await между проверкой и вызовом; сама сеть отправки может пересечься с cancel). Это не делает guard слабее требования R1: проверка стоит непосредственно перед внешним эффектом; полностью закрыть окно можно только outbox/двухфазной доставкой, что вне этого среза. Non-blocking residual.

---

## 4. Terminal honesty и отсутствие повторной доставки

Независимый временный probe (реальные stores, не builder-тест) подтвердил:

- **cancel во время финальной генерации:** `sender.sent == []`; итоговая директива `STATE_CANCELLED`, `reason == "probe_cancel"`; повторный `run_due` не отправляет; stop table не активен (ожидаемо для cancel).
- **emergency stop во время финальной генерации:** `sender.sent == []`; директива `STATE_FAILED`, `last_error == loop_delivery_blocked`; `grants.is_stopped(scope)` остаётся `True`; повторный `run_due` не отправляет.
- **clean run:** ровно одно сообщение `[(CHAT, "один раз", None)]`, директива `STATE_COMPLETED`; повторный `run_due` не отправляет второго.

Шаговый CAS/consume не позволяет повторно выполнить уже потреблённый loop step; блокирующий отказ оставляет терминальное состояние (cancelled/failed), поэтому последующая автоматическая повторная отправка этого финального текста невозможна. Clean-path отдельно покрыт `test_loop_clean_final_delivery_after_gate_sends_once` и существующим `test_loop_final_text_delivered_once_and_not_after_restart`.

---

## 5. Тесты и base-identity

| Прогон | Кандидат | Base `a03c7de9e` |
|---|---|---|
| `test_shop_agentic_execution.py` | **30 passed** | — |
| `test_shop_personality_task_effects.py` | **36 passed** | — |
| `test_soul1_core_composer_integration.py` | **9 passed** | — |
| focused (agentic + personality_task + task_delivery_state + managed_directives + soul1_composer) | **127 passed** | — |
| shop set: 20 `test_shop_*.py` + `test_managed_directives.py` | **545 passed, 4 failed** | **514 passed, 4 failed** |
| prompt set (12 файлов) | **188 passed, 5 failed** | **187 passed, 5 failed** |
| `compileall` / `git diff --check` | rc 0 / rc 0 | — |

4 shop-падения и 5 prompt-падений имеют ровно те же ID на кандидате и базе; новых падений/флаки/hang нет. Базовые ID:

- shop: `test_shop_moderation_grant_union_with_real_action_grants`, `test_union_real_grants_issue_consume_and_execute`, `test_union_emergency_stop_blocks_effect_and_refunds`, `test_union_revoked_grant_blocks_effect_and_refunds`;
- prompt: `test_p1_l2_writer_detailed_matches_recorded_dump`, `test_off_path_is_default_and_does_not_consult_composer`, `test_every_editable_prompt_has_reachable_surface`, `test_registry_snapshot_counts_are_stable`, `test_registry_consumer_pointers_point_at_real_lines`.

Base-identity: временный detached `a03c7de9e`, HEAD точно `a03c7de9e89d46a9af16201778f66ed1a1f6d5aa`, `git status --porcelain` пуст; после прогонов удалён. Временный `f118e959b` и все probe-файлы также удалены; рабочее дерево кандидата чисто.

---

## 6. Исключённые файлы, миграции, production

В дельте `f56426ba0..09e89cfeb` только `services/managed_directives.py` и `tests/test_shop_agentic_execution.py`; в кандидате `abec8ed404` — только evidence. Не изменены `services/shop_panel.py`, `handlers/shop_panel.py`, `services/shop_store.py`, `services/shop_orders.py`, `services/shop_claims.py`, `services/database.py`; **миграция не добавлена**. Нет production/SSH/Stars/push/deploy.

---

## 7. Обязательный rebase на 2.58.299 (pending)

Кандидат остаётся на линии 2.58.298 (`a03c7de9e`); production — 2.58.299 (`8a95291e0`) с v59. Rebase обязателен и должен быть отдельно проверенным изменением:

1. Сохранить v59 `shop_service_claims`/`shop_replacements` и использовать существующие claim-примитивы; не переimplement-ить claim.
2. Сохранить frozen `terms["plan"]` из checkout preflight; не компилировать второй план после оплаты.
3. Сохранить 2.58.299 order fencing (`_fresh_order`, post-create fence) и settlement facts `delivery_confirmed`/`outcome_unknown`/`list_by_order`; не возвращать удалённый `has_completed_step`.
4. Смержить `_directive_overrides`/cancel overlay в `shop_task_effect` с order reader/frozen plan; participant behavior/terminated sweep — с supersede/claims.
5. Смержить sender message-id и `build_tool_executor(db/llm/overrides)` wiring в `bot.py` с claims/auction wiring.
6. Пересчитать `FACTORY_SET_SHA256_12` на merged tree: база 2.58.299 — `dd1012fccc71`; кандидатский pin `a0b02b167086` валиден только для `a03c7de9e`; pins в `test_expression_isolation_followup`/`test_p0_prompts_core` пересчитать, не копировать.
7. Заново прогнать 30/36/9/127/545/4 и base-identity на merged SHA; это evidence не переносится на другой SHA.

Evidence кандидата теперь прямо говорит, что rebase **не сделан** и является следующим release-preparation шагом; overclaim про §16/§20 исправлен на «before every inner dispatch and immediately before the final send».

---

## 8. Blocking / non-blocking

**Blocking: нет.**

**Non-blocking:**
- Остаточное check-then-act окно между `assert_live()` и `sender` (см. §3); не хуже требования R1, устраняется только outbox в отдельном срезе.
- Унаследованные от R1 non-blocking замечания (loop+deliver duplication, terminated-sweep budget starvation) не менялись этим delta и остаются вне блокировки.
- Rebase на 2.58.299 остаётся обязательным release-preparation gate, а не дефектом этого delta.

---

## 9. Verdict

**APPROVED_FOR_RELEASE_PREPARATION.** R1-F1 исправлен в общем guard-механизме: RED-тесты падают на `f118e959b` с реальной отправкой после cancel/stop, GREEN-тесты на кандидате проходят с пустым `sender.sent`; guard использует тот же `_check_live`, порядок declared-tool → live-check сохранён, второго authority/лимита нет. Терминальные состояния честные, повторной доставки нет. 30/36/9/127/545/4/188/5 воспроизведены; 4 shop и 5 prompt падений base-identical. Обязательное условие перед release: rebase на 2.58.299 по §7, с claims/frozen terms/order fencing/delivery facts и пересчётом `FACTORY_SET_SHA256_12`.
