# Конфликт merge 4 (4933ce45) — `services/shop_service.py`

Единственный конфликт всей интеграции: два участка в `services/shop_service.py`.
Остальные файлы merge 4 (включая `handlers/shop_panel.py`, `services/shop_panel.py`,
`services/shop_moderation_intake.py`, `web/api/shop.py`, тесты) слились
автоматически (ort) без маркеров; их содержимое проверено тестами и grep-швами
(`../checks/seams.txt`).

Конфликтующие стороны:

* «ours» (`e89e94a7e`, линия calendar) — добавляет `_assert_task_schedule_reachable(...)`
  в `create_invoice`/`authorize_free`, чтобы не продавать расписание, которое уже
  не доставит обещанные запуски;
* «theirs» (`4933ce45`, линия avatar) — оборачивает `begin_checkout`/invoice в
  `try` и освобождает неподтверждённую попытку (`_release_unconfirmed_checkout`,
  `abandon_checkout(reason="invoice_failed")`, `_invoice_is_deliverable`,
  `sent=bool(send)`).

Ни одна сторона не взята целиком. Обе сохранены, порядок выбран по смыслу
каждого отказа.

## 1. `create_invoice` (итог: строки 1780–1792, гвард перед try)

```python
order = self._get(order_id)
# Entry-point parity (F2): a quote frozen by the web/Mini App path
# must not become an invoice when its schedule can no longer fit.
# This refusal is not a failed invoice attempt: it runs before the
# checkout try below, so the order and its version stay unchanged and
# the buyer can re-confirm an updated schedule (calendar review F2-M1).
_assert_task_schedule_reachable(order, now=self._now(now))
try:
    ...
```

Решение: календарный гвард стоит **до** `try:`. Недостижимое расписание — это
отказ до начала checkout, а не неудачная попытка счёта: заказ, его статус,
версия, `invoice_sent` и ledger не меняются (требование calendar review F2-M1).
Внутри `try` сохранена вся структура avatar: `begin_checkout` только из
`QUOTED`, проверка `AWAITING_PAYMENT`, `_invoice_is_deliverable`, отправка
`send_invoice`/`create_invoice_link` по `sent=bool(send)`, а на реальном сбое
счёта — `abandon_checkout(..., reason="invoice_failed")`.

Проверка: `tests/test_shop_task_schedule_base_red_r13.py` (4 passed) утверждает
отсутствие счёта, `invoice_sent`, payment/ledger-факта и неизменные
status/version; `tests/test_shop_calendar_schedule_contract_r12.py` — 3
сценария free/admin и гвард `create_invoice` (в составе `calendar-r13.txt`).

## 2. `authorize_free` (итог: строки 2401–2437, гвард внутри try)

```python
try:
    if admin_mode and not await self.grants.is_global_admin(
            user_id, order.chat_id):
        raise AdminRequired()
    # Entry-point parity (F2) for the free/admin web path: ...
    # A free attempt that fails here is still an unconfirmed
    # attempt, so it shares the release boundary below ...
    _assert_task_schedule_reachable(order, now=self._now(now))
    self._require_avatar_payload(order)
    await self._run_checkout_preflight(order, None)
    ...
    return await self._enqueue_after_paid(authorized, "authorized_unpaid")
except Exception:
    await self._release_unconfirmed_checkout(
        order_id, reason="free_authorization_failed", now=now,
        user_id=int(user_id))
    raise
```

Решение: календарный гвард стоит **внутри** общего `try` avatar, после проверки
admin-прав. Бесплатная/admin-попытка, отклонённая из-за расписания, всё равно
является неподтверждённой попыткой, поэтому освобождается тем же швом
(`_release_unconfirmed_checkout`, avatar D1-2): сессия/слот/файлы не остаются
занятыми. Платный заказ до этого шва падает на `NoInvoiceRequired`
(`authorization_source is not ZERO_PRICE`) и не отменяется.

Проверка: `tests/test_shop_calendar_schedule_contract_r12.py` (free/admin F2),
`tests/test_shop_avatar_effect.py::test_authorize_free_keeps_a_durable_authorization`
и `test_confirm_begin_checkout_failure_releases_slot_and_retry_works`; panel-probe
`logs/avatar-panel-free-probe.json` (P1 13/13, P2 11/11, verdict PASS на
слитом дереве).

## 3. Семантические проверки авто-слитых файлов

* `handlers/shop_panel.py`: pre-L1 отказ `reason == reverse_action` (3667),
  callback-отказ `_is_reverse_action(opened, capability)` (3650), release/retry
  avatar `_released_checkout` (1105) + `retry_order_id` (4375–4376) — все три
  линии присутствуют.
* `services/shop_panel.py`: `REVERSE_EDIT_ACTION_TEXT` alias (2624),
  `checkout_error_text` c веткой `TaskScheduleUnreachable` (3330+), task-scale/
  term — присутствуют.
* `services/shop_moderation_intake.py`: MP-1 условие `"duration" in missing_set
  or reason == "duration_required"` (1905) и P3-отказ
  `is_reverse_action(current_cap, new_cap)` до записи (3761) — присутствуют.
* `web/api/shop.py`: после merge добавлен явный `TaskScheduleUnreachable` в
  paid и free ветках (1946, 2038) — см. `../README.md` §5.
