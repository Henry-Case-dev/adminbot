# ╨Э╨╡╨╖╨░╨▓╨╕╤Б╨╕╨╝╨╛╨╡ ╤А╨╡╨▓╤М╤О: ╨┐╨╡╤А╨▓╤Л╨╣ ╤А╨╡╨░╨╗╤М╨╜╤Л╨╣ ╤Н╤Д╤Д╨╡╨║╤В ╨╝╨░╨│╨░╨╖╨╕╨╜╨░ тАФ ╨│╨╡╨╜╨╡╤А╨░╤Ж╨╕╤П ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╤П

**╨Ъ╨░╨╜╨┤╨╕╨┤╨░╤В:** `b8700505cebaddd7acb6f3ceb25b336af4736485` (tree `2127ea53200c8a1bc5e429e37e1e758578525e51`), ╨▒╨░╨╖╨░ `ee2e80de0`, ╨▓╨╡╤В╨║╨░ `fix/shop-effect-image-2026-12-03`.
**╨б╨┐╨╡╤Ж╨╕╤Д╨╕╨║╨░╤Ж╨╕╤П:** `plans/current_task.md` EPIC-LIVING-PERSONALITY v0.6 (╤Б ~15497), IMAGE-STARS-CREDITS-20261107; `plans/owner_inputs/2026-11-30-epic-living-personality-r06.md`.
**╨Ф╨░╤В╨░:** 02.12.2026. **╨а╨╡╨▓╤М╤О╨╡╤А:** ╨╜╨╡╨╖╨░╨▓╨╕╤Б╨╕╨╝╤Л╨╣ Reviewer (╨▒╨╡╨╖ self-approval).
**╨Т╨╡╤А╨┤╨╕╨║╤В: NEEDS_FIXES.** ╨Ф╨▓╨░ ╨▒╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╤Е ╨┤╨╡╤Д╨╡╨║╤В╨░ ╨┤╨╡╨╜╨╡╨│/╨┤╨╛╤Б╤В╨░╨▓╨║╨╕ (F1, F2). ╨Ю╤Б╤В╨░╨╗╤М╨╜╨╛╨╡ тАФ ╨╜╨╡╨▒╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╨╡ ╨╖╨░╨╝╨╡╤З╨░╨╜╨╕╤П ╨╕ release-assembly.

## 1. ╨з╤В╨╛ ╨┐╤А╨╛╨▓╨╡╤А╨╡╨╜╨╛

╨Ъ╨░╨╜╨┤╨╕╨┤╨░╤В: ╤А╨╡╨╡╤Б╤В╤А ╤Н╤Д╤Д╨╡╨║╤В╨╛╨▓ `register_effect` ╨▓ `bot.py`; `services/shop_image_effect.py`; ╨╕╨╜╤В╨╡╨│╤А╨░╤Ж╨╕╤П `produce_artifact(payment_entitlement=True)` ╨╕ `deliver_artifact`; ╨╜╨╛╨▓╤Л╨╣ checkpoint `effect_produced:<asset_id>`; `effect_started` fail-closed; grant/stop/refund ╤З╨╡╤А╨╡╨╖ worker; `mca_bot_outputs` receipt; `executor_available` ╤В╨╛╨╗╤М╨║╨╛ ╨┤╨╗╤П `image_generation`; free/admin `authorized_unpaid`; read-only `services/database.py`.

╨Ф╨╡╨╜╤М╨│╨╕: ╨┐╨╗╨░╤В╨╜╤Л╨╣ ╨╖╨░╨║╨░╨╖ ╨▒╨╡╨╖ `PaymentRecord` ╨╜╨╡ ╨╕╤Б╨┐╨╛╨╗╨╜╤П╨╡╤В╤Б╤П (worker status + ╨┐╨╛╨▓╤В╨╛╤А╨╜╨░╤П ╨┐╤А╨╛╨▓╨╡╤А╨║╨░ ╨▓ handler); free/admin ╨╜╨╡ ╤Б╨┐╨╕╤Б╤Л╨▓╨░╨╡╤В Stars; provider failure тЖТ `failed` + refund pending (paid) / `cancelled` (free), ╨▒╨╡╨╖ ╨╛╤В╨┐╤А╨░╨▓╨║╨╕; delivery failure тЖТ `failed` + refund pending, ╨▒╨╡╨╖ ╨┐╨╛╨▓╤В╨╛╤А╨╜╨╛╨╣ ╨│╨╡╨╜╨╡╤А╨░╤Ж╨╕╨╕; grant consume ╨╕╨┤╨╡╨╝╨┐╨╛╤В╨╡╨╜╤В╨╡╨╜ (╤А╨╡╨░╨╗╤М╨╜╤Л╨╡ grants, probes).

Idempotency: ╨┐╨╛╨▓╤В╨╛╤А `action_key` ╨▓╨╛╨╖╨▓╤А╨░╤Й╨░╨╡╤В receipt; ╤А╨╡╤Б╤В╨░╤А╤В ╤Б `effect_produced` ╨┤╨╛╤Б╤В╨░╨▓╨╗╤П╨╡╤В ╤В╨╛╤В ╨╢╨╡ `asset_id` ╨▒╨╡╨╖ ╨▓╤В╨╛╤А╨╛╨│╨╛ provider call; ╨╜╨╡╤З╨╕╤В╨░╨╡╨╝╤Л╨╣ checkpoint тЖТ `refund_attention`; `effect_started` ╨▒╨╡╨╖ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╨╡╨╜╨╕╤П тЖТ `failed` + refund.

Gate/stop: `managed_action_gate`, revoked grant, emergency stop ╨▒╨╗╨╛╨║╨╕╤А╤Г╤О╤В ╤Н╤Д╤Д╨╡╨║╤В; handler ╨┤╨╛╤Б╤В╨╕╨╢╨╕╨╝ ╤В╨╛╨╗╤М╨║╨╛ ╤З╨╡╤А╨╡╨╖ `ShopOrderExecuteWorker` (`effects.execute` тАФ ╨╡╨┤╨╕╨╜╤Б╤В╨▓╨╡╨╜╨╜╤Л╨╣ ╨▓╤Л╨╖╨╛╨▓).

╨Э╨░╨▒╨╗╤О╨┤╨░╨╡╨╝╨╛╤Б╤В╤М: `content_ref=artifact:<asset_id>`, ╤А╨╡╨░╨╗╤М╨╜╤Л╨╣ `tg_message_id`, `source_feature=shop`, `order.execution_ref` ╨╜╨░ ╤И╤В╨░╤В╨╜╨╛╨╝ ╨┐╤Г╤В╨╕; ╨▒╨░╨╣╤В╤Л ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╨╛╨│╨╛ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╤П ╤Б╨╛╨▓╨┐╨░╨┤╨░╤О╤В ╤Б ╨░╤А╤В╨╡╤Д╨░╨║╤В╨╛╨╝ (independent probe).

Scope: DDL ╨╜╨╡╤В; `services/database.py` тАФ read-only ╨╖╨░╨┐╤А╨╛╤Б (╨╜╨╛ ╤Б╨╝. F5); ╨╜╨╡╤В UI/web/prompts/╨╜╨░╤Б╤В╤А╨╛╨╡╨║; ╨▓ ╤В╨╡╤Б╤В╨░╤Е ╨┐╤А╨╛╨▓╨░╨╣╨┤╨╡╤А ╨╕ Telegram ╨╖╨░╨╝╨╛╨║╨░╨╜╤Л; ╤Б╨╡╨║╤А╨╡╤В╤Л ╨╜╨╡ ╨┐╨╡╤З╨░╤В╨░╤О╤В╤Б╤П; ╤В╨╡╤Б╤В╨╛╨▓╤Л╨╣ chat id тАФ ╤В╨╛╨╗╤М╨║╨╛ ╨▓ ╤В╨╡╤Б╤В╨░╤Е.
## 2. ╨С╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╨╡ findings

### F1 тАФ ╨Я╨╛╨▓╤В╨╛╤А╨╜╨░╤П ╨╛╤В╨┐╤А╨░╨▓╨║╨░ (duplicate image) ╨┐╤А╨╕ ╨╜╨╡╨╕╨╖╨▓╨╡╤Б╤В╨╜╨╛╨╝ ╨╕╤Б╤Е╨╛╨┤╨╡ send

**╨Ю╨╢╨╕╨┤╨░╨╡╨╝╨╛:** ╨┐╨╛╤Б╨╗╨╡ ╨┐╤А╨╛╨╕╨╖╨▓╨╛╨┤╤Б╤В╨▓╨░ ╨╕ `effect_produced:<asset_id>` ╤А╨╡╤Б╤В╨░╤А╤В ╨┤╨╛╤Б╤В╨░╨▓╨╗╤П╨╡╤В ╨░╤А╤В╨╡╤Д╨░╨║╤В; ╨╡╤Б╨╗╨╕ send ╤Г╨╢╨╡ ╨▒╤Л╨╗, ╨╜╨╛ receipt ╨╜╨╡ ╨╖╨░╤Д╨╕╨║╤Б╨╕╤А╨╛╨▓╨░╨╜/╨╜╨╡╨╕╨╖╨▓╨╡╤Б╤В╨╡╨╜, ╨┐╨╛╨▓╤В╨╛╤А╤П╤В╤М ╨▓╨╜╨╡╤И╨╜╨╕╨╣ send ╨▓╤Б╨╗╨╡╨┐╤Г╤О ╨╜╨╡╨╗╤М╨╖╤П: ╨╜╤Г╨╢╨╡╨╜ durable `delivering`/`delivery_unknown` (╨╕╨╗╨╕ `refund_attention`) ╨╕ ╤Б╨▓╨╡╤А╨║╨░, ╨░ ╨╜╨╡ ╨╜╨╛╨▓╨░╤П ╨╛╤В╨┐╤А╨░╨▓╨║╨░ (╤Б╨┐╨╡╨║╨░ ┬з5, XTR-24).

**╨д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╕:** handler ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В `effect_produced` ╨┐╨╡╤А╨╡╨┤ `deliver_artifact`, ╨╜╨╛ ╨┐╨╡╤А╨╡╨┤ ╤Б╨░╨╝╨╕╨╝ send ╨╛╤В╨┤╨╡╨╗╤М╨╜╨╛╨│╨╛ checkpoint ╨╜╨╡╤В. ╨Х╤Б╨╗╨╕ Telegram ╨▓╨╡╤А╨╜╤Г╨╗ message id, ╨░ ╨╖╨░╨┐╨╕╤Б╤М `mca_bot_outputs` ╨╜╨╡ ╤Б╨╛╤Е╤А╨░╨╜╨╕╨╗╨░╤Б╤М (╨╛╤И╨╕╨▒╨║╨░ ╨С╨Ф ╨╕╨╗╨╕ ╨┐╨░╨┤╨╡╨╜╨╕╨╡ ╨┐╤А╨╛╤Ж╨╡╤Б╤Б╨░ ╨╝╨╡╨╢╨┤╤Г send ╨╕ receipt), ╨╜╨░ ╤А╨╡╤Б╤В╨░╤А╤В╨╡ `_delivered_ref` ╨╜╨╡ ╨╜╨░╤Е╨╛╨┤╨╕╤В receipt ╨╕ `effect_produced`-╨▓╨╡╤В╨║╨░ ╤Б╨╜╨╛╨▓╨░ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `deliver_artifact` тАФ ╤В╨╛╤В ╨╢╨╡ ╨░╤А╤В╨╡╤Д╨░╨║╤В ╨╛╤В╨┐╤А╨░╨▓╨╗╤П╨╡╤В╤Б╤П ╨▓╤В╨╛╤А╨╛╨╣ ╤А╨░╨╖. ╨з╨╕╤Б╨╗╨╛ provider-call = 1, ╨╜╨╛ ╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╨╡╨╗╤М ╨┐╨╛╨╗╤Г╤З╨░╨╡╤В ╨┤╤Г╨▒╨╗╤М; ╨┐╤А╨╕ ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╤Е ╤А╨╡╤Б╤В╨░╤А╤В╨░╤Е/╨╜╨╡╨┤╨╛╤Б╤В╤Г╨┐╨╜╨╛╨╣ ledger ╨▓╨╛╨╖╨╝╨╛╨╢╨╜╤Л ╨╜╨╛╨▓╤Л╨╡ ╨║╨╛╨┐╨╕╨╕.

**Evidence (independent probe, `tests.test_shop_image_effect.make_stack`):** ╤Б╨╝╨╛╨┤╨╡╨╗╨╕╤А╨╛╨▓╨░╨╜ ╤Г╤Б╨┐╨╡╤И╨╜╤Л╨╣ send + ╨╛╤В╨║╨░╨╖ `record_delivered_output`; ╨┐╨╡╤А╨▓╤Л╨╣ handler-call: 1 send; ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╨╣ call ╤Б `resume_cursor=effect_produced:<id>`: ╨╡╤Й╤С 1 send. ╨Ш╤В╨╛╨│ `{"sends": 2, "generate_calls": 1, "same_asset": true}`. ╨в╨╡╤Б╤В╤Л ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨░ ╤Н╤В╨╛╤В ╤Б╤Ж╨╡╨╜╨░╤А╨╕╨╣ ╨╜╨╡ ╨┐╨╛╨║╤А╤Л╨▓╨░╤О╤В.

**╨Т╨╗╨╕╤П╨╜╨╕╨╡:** ╨┤╤Г╨▒╨╗╤М ╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╨╡╨╗╤М╤Б╨║╨╛╨│╨╛ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╤П (╨║╨░╤В╨╡╨│╨╛╤А╨╕╤П ┬лdouble image┬╗), ╨╗╨╛╨╢╨╜╨╛╨╡ ╨╛╤Й╤Г╤Й╨╡╨╜╨╕╨╡ exactly-once; ╨┤╨╡╨╜╤М╨│╨╕/╨┐╤А╨╛╨▓╨░╨╣╨┤╨╡╤А ╨╜╨╡ ╨┤╤Г╨▒╨╗╨╕╤А╤Г╤О╤В╤Б╤П, ╨╜╨╛ ╨║╨╛╨╜╤В╤А╨░╨║╤В ┬з5/XTR-24 ╨╜╨░╤А╤Г╤И╨╡╨╜. **Fix:** durable `effect_delivering` (╨╕╨╗╨╕ ╨╕╤Б╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╤М ╤Б╤Г╤Й╨╡╤Б╤В╨▓╤Г╤О╤Й╨╕╨╣ `delivery_unknown`) ╨╜╨╡╨┐╨╛╤Б╤А╨╡╨┤╤Б╤В╨▓╨╡╨╜╨╜╨╛ ╨┐╨╡╤А╨╡╨┤ send; ╨┐╤А╨╕ ╤А╨╡╤Б╤В╨░╤А╤В╨╡ ╤Б `effect_delivering` ╨╕ ╨▒╨╡╨╖ receipt тАФ ╨╜╨╡ ╨╛╤В╨┐╤А╨░╨▓╨╗╤П╤В╤М ╨┐╨╛╨▓╤В╨╛╤А╨╜╨╛, ╨░ `refund_attention`/╤Б╨▓╨╡╤А╨║╨░; ╨┐╤А╨╕ ╨╜╨░╨╗╨╕╤З╨╕╨╕ receipt тАФ ╨▓╨╡╤А╨╜╤Г╤В╤М ╨╡╨│╨╛ ref.

### F2 тАФ Refund ╨┐╨╛╤Б╨╗╨╡ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨╣ ╨┤╨╛╤Б╤В╨░╨▓╨║╨╕ (╨┐╨╛╤В╨╡╤А╤П ╨▓╤Л╤А╤Г╤З╨║╨╕)

**╨Ю╨╢╨╕╨┤╨░╨╡╨╝╨╛:** ╨╡╤Б╨╗╨╕ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╡ ╤А╨╡╨░╨╗╤М╨╜╨╛ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╛ (╨╡╤Б╤В╤М receipt/`tg_message_id`), ╨╖╨░╨║╨░╨╖ ╨┤╨╛╨╗╨╢╨╡╨╜ ╤Б╤В╨░╤В╤М `delivered`; ╤Б╨▒╨╛╨╣ ╨╗╨╛╨║╨░╨╗╤М╨╜╨╛╨╣ ╨╖╨░╨┐╨╕╤Б╨╕ ╨┐╨╡╤А╨╡╤Е╨╛╨┤╨░ ╨╜╨╡ ╨┤╨╛╨╗╨╢╨╡╨╜ ╨┐╤А╨╕╨▓╨╛╨┤╨╕╤В╤М ╨║ Stars-refund (╤Б╨┐╨╡╨║╨░ ┬з4тАУ5, PAY-03/PAY-05: recovery, ╨░ ╨╜╨╡ ╨▓╨╛╨╖╨▓╤А╨░╤В ╨╖╨░ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╨╛╨╡).

**╨д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╕:** worker ╨┐╨╛╤Б╨╗╨╡ ╤Н╤Д╤Д╨╡╨║╤В╨░ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `_ensure_delivered`; ╨┐╤А╨╕ ╨╕╤Б╨║╨╗╤О╤З╨╡╨╜╨╕╨╕ `mark_delivered` ╨╛╨╜ ╨┤╨╡╨╗╨░╨╡╤В `_fail_order(order_id, "delivery_record_failed")`. ╨Ф╨╗╤П paid-╨╖╨░╨║╨░╨╖╨░ ╤Н╤В╨╛ `failed` + refund pending, ╤Е╨╛╤В╤П handler ╤Г╨╢╨╡ ╨╛╤В╨┐╤А╨░╨▓╨╕╨╗ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╡ ╨╕ ╨╖╨░╨┐╨╕╤Б╨░╨╗ receipt. ╨Я╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╨╡╨╗╤М ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В ╨║╨░╤А╤В╨╕╨╜╨║╤Г ╨╕ ╨┐╨╛╨╗╤Г╤З╨░╨╡╤В ╨┐╨╛╨╗╨╜╤Л╨╣ ╨▓╨╛╨╖╨▓╤А╨░╤В; ╨▓╨╗╨░╨┤╨╡╨╗╨╡╤Ж ╤В╨╡╤А╤П╨╡╤В ╨▓╤Л╤А╤Г╤З╨║╤Г ╨╕ ╨╛╨┐╨╗╨░╤В╤Г ╨┐╤А╨╛╨▓╨░╨╣╨┤╨╡╤А╨░.

**Evidence (independent probe):** `stack.orders.mark_delivered` ╨╖╨░╨╝╨╡╨╜╤С╨╜ ╨╜╨░ raising; worker tick: `{"result": "failed", "reason": "delivery_record_failed", "status": "failed", "financial": "refund_pending", "refund": "pending", "sends": 1, "generates": 1}`. ╨в╨╡╤Б╤В╤Л ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨░ ╤Н╤В╨╛╤В ╨┐╤Г╤В╤М ╨╜╨╡ ╨┐╨╛╨║╤А╤Л╨▓╨░╤О╤В (╨┐╤А╨╛╨▓╨╡╤А╤П╤О╤В ╤В╨╛╨╗╤М╨║╨╛ provider/delivery failure ╨┤╨╛ ╨╛╤В╨┐╤А╨░╨▓╨║╨╕).

**╨Т╨╗╨╕╤П╨╜╨╕╨╡:** ╤Д╨╕╨╜╨░╨╜╤Б╨╛╨▓╤Л╨╡ ╨┐╨╛╤В╨╡╤А╨╕ (╨║╨░╤В╨╡╨│╨╛╤А╨╕╤П ┬лrefund loss┬╗), ╨╜╨╡╨▓╨╡╤А╨╜╤Л╨╣ ╤Д╨╕╨╜╨░╨╜╤Б╨╛╨▓╤Л╨╣ ╤Б╤В╨░╤В╤Г╤Б ╨┐╤А╨╕ ╤Д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╕ ╨╛╨║╨░╨╖╨░╨╜╨╜╨╛╨╣ ╤Г╤Б╨╗╤Г╨│╨╡. **Fix:** ╨┐╤А╨╕ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨╣ ╨┤╨╛╤Б╤В╨░╨▓╨║╨╡ ╨╜╨╡ ╨┤╨╡╨╗╨░╤В╤М refund; ╨┐╨╛╨▓╤В╨╛╤А╤П╤В╤М/╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╤В╤М `mark_delivered` ╨┐╨╛ receipt/artifact ref; ╨┐╤А╨╕ ╨╜╨╡╨▓╨╛╨╖╨╝╨╛╨╢╨╜╨╛╤Б╤В╨╕ тАФ `refund_attention`/support, ╨╜╨╛ ╨╜╨╡ ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕╨╣ ╨▓╨╛╨╖╨▓╤А╨░╤В.

## 3. ╨Э╨╡╨▒╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╨╡ findings

- **F3 (consistency, item 4):** recovery-╨▓╨╡╤В╨║╨░ `CHECKPOINT_EFFECT_DONE` ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `_ensure_delivered(execution_ref=job_id)`, ╨┐╨╛╤Н╤В╨╛╨╝╤Г ╨┐╨╛╤Б╨╗╨╡ ╨┐╨░╨┤╨╡╨╜╨╕╤П ╨╝╨╡╨╢╨┤╤Г `effect_done` ╨╕ `_ensure_delivered` ╨╖╨░╨║╨░╨╖ ╨┐╨╛╨╗╤Г╤З╨░╨╡╤В `execution_ref=<job_id>`, ╨░ receipt тАФ `artifact:<asset_id>`. Independent probe: `{"order_status":"delivered","execution_ref":"<job_id>"}`. ╨Ю╨▒╤Л╤З╨╜╤Л╨╣ ╨┐╤Г╤В╤М (`artifact:<id>`) ╨║╨╛╤А╤А╨╡╨║╤В╨╡╨╜. Fix: ╤Е╤А╨░╨╜╨╕╤В╤М artifact ref ╨▓ cursor `effect_done:<asset_id>` ╨╕╨╗╨╕ ╤З╨╕╤В╨░╤В╤М receipt.
- **F4 (provider budget):** paid-╨▓╨╡╤В╨║╨░ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `generate(consume_budget=False)` ╨▒╨╡╨╖ `_reserve_or_consume`, ╨┐╨╛╤Н╤В╨╛╨╝╤Г paid-╨│╨╡╨╜╨╡╤А╨░╤Ж╨╕╨╕ ╨╜╨╡ ╤Г╤З╨╕╤В╤Л╨▓╨░╤О╤В╤Б╤П ╨▓ `worker_budget` (`METRIC_IMAGE_CALLS`, global/per-chat) ╨╕ ╨╜╨╡ ╨╛╨│╤А╨░╨╜╨╕╤З╨╕╨▓╨░╤О╤В╤Б╤П `WORKER_DAILY_IMAGE_CALLS_GLOBAL`. ╨г╤В╨▓╨╡╤А╨╢╨┤╨╡╨╜╨╕╨╡ ┬лprovider budget behaviour unchanged┬╗ ╨╜╨╡╤В╨╛╤З╨╜╨╛: ╨▓ ╨╛╨▒╤Л╤З╨╜╨╛╨╝ ╨┐╤Г╤В╨╕ shared-╤Б╤З╤С╤В╤З╨╕╨║ ╨╕╨╜╨║╤А╨╡╨╝╨╡╨╜╤В╨╕╤А╤Г╨╡╤В╤Б╤П ╤А╨╡╨╖╨╡╤А╨▓╨╛╨╝. ╨Э╤Г╨╢╨╡╨╜ ╨╛╤В╨┤╨╡╨╗╤М╨╜╤Л╨╣ shared-consume (╨▒╨╡╨╖ user quota) ╨╗╨╕╨▒╨╛ ╤П╨▓╨╜╨╛╨╡ ╤А╨╡╤И╨╡╨╜╨╕╨╡ ╨▓╨╗╨░╨┤╨╡╨╗╤М╤Ж╨░; ╨╕╤Б╨┐╤А╨░╨▓╨╕╤В╤М ╨┤╨╛ ╨▓╨║╨╗╤О╤З╨╡╨╜╨╕╤П ╨┐╨╗╨░╤В╨╜╤Л╤Е ╨┐╤А╨╛╨┤╨░╨╢. ╨н╤В╨╛ ╨╜╨╡ double-charge, ╨╜╨╛ ╨╜╨░╤А╤Г╤И╨░╨╡╤В ┬з1 ┬л╤А╨╡╨░╨╗╤М╨╜╤Л╨╡ ╨╛╨│╤А╨░╨╜╨╕╤З╨╡╨╜╨╕╤П ╨┐╤А╨╛╨▓╨░╨╣╨┤╨╡╤А╨░ ╤Б╨╛╤Е╤А╨░╨╜╤П╤О╤В╤Б╤П┬╗.
- **F5 (dead code):** `services/database.py` ╨┤╨╛╨▒╨░╨▓╨╗╤П╨╡╤В ╨▓╤В╨╛╤А╨╛╨╣ `get_bot_output_by_correlation` (~5908), ╨╜╨╛ ╨╛╨╜ ╨┐╨╡╤А╨╡╨║╤А╤Л╤В ╤Б╤Г╤Й╨╡╤Б╤В╨▓╤Г╤О╤Й╨╕╨╝ ╨╝╨╡╤В╨╛╨┤╨╛╨╝ (~6274); ╤Д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╕ ╨╕╤Б╨┐╨╛╨╗╤М╨╖╤Г╨╡╤В╤Б╤П ╤Б╤В╨░╤А╤Л╨╣ (╤Д╨╕╨╗╤М╤В╤А `delivery_status='delivered'`, ORDER BY output_id). DDL/╨╖╨░╨┐╨╕╤Б╨╕ ╨╜╨╡╤В, ╤Б╤Е╨╡╨╝╨░ ╨╜╨╡ ╨┤╤А╨╡╨╣╤Д╤Г╨╡╤В; ╤Г╨┤╨░╨╗╨╕╤В╤М ╨┤╤Г╨▒╨╗╤М/╨║╨╛╨╜╤Б╨╛╨╗╨╕╨┤╨╕╤А╨╛╨▓╨░╤В╤М.
- **F6 (XTR-23):** delivery failure ╤Б╨╡╨╣╤З╨░╤Б ╤В╨╡╤А╨╝╨╕╨╜╨░╨╗╨╡╨╜ (`failed` + refund), ╨┐╨╛╨▓╤В╨╛╤А ╨┤╨╛╤Б╤В╨░╨▓╨║╨╕ ╨╕╨╖ ╨│╨╛╤В╨╛╨▓╨╛╨│╨╛ ╨░╤А╤В╨╡╤Д╨░╨║╤В╨░ ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╡╤В╤Б╤П. ╨Ф╨╗╤П ╤Н╤В╨╛╨│╨╛ ╤Б╤А╨╡╨╖╨░ prompt ╨┤╨╛╨┐╤Г╤Б╨║╨░╨╡╤В refund, ╨╜╨╛ XTR-23 (┬л╨┐╨╛╨▓╤В╨╛╤А╨╕╤В╤М ╨┤╨╛╤Б╤В╨░╨▓╨║╤Г, ╨╜╨╡ ╨│╨╡╨╜╨╡╤А╨╕╤А╨╛╨▓╨░╤В╤М ╨╖╨░╨╜╨╛╨▓╨╛┬╗) ╨╛╤Б╤В╨░╤С╤В╤Б╤П ╨╜╨░ ╤Б╨╗╨╡╨┤╤Г╤О╤Й╨╕╨╣ ╤Б╤А╨╡╨╖.
- **F7 (observability, minor):** `bot.py` ╨╜╨╡ ╨┐╨╡╤А╨╡╨┤╨░╤С╤В `bot_user_id`, ╨┐╨╛╤Н╤В╨╛╨╝╤Г `mca_bot_outputs.bot_user_id=NULL`; `_resume_production` ╨╜╨╡ ╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╨╡╤В `source_message_id`, ╨┐╨╛╤Н╤В╨╛╨╝╤Г `parent_message_ref` ╨┐╤А╨╕ resume = NULL. ╨Э╨░ ╨┤╨╡╨╜╤М╨│╨╕/╨╕╨┤╨╡╨╝╨┐╨╛╤В╨╡╨╜╤В╨╜╨╛╤Б╤В╤М ╨╜╨╡ ╨▓╨╗╨╕╤П╨╡╤В.
- **F8 (gate, release assembly):** handler ╨╜╨╡ ╨┐╤А╨╛╨▓╨╡╤А╤П╨╡╤В ╨│╨╗╨╛╨▒╨░╨╗╤М╨╜╤Л╨╣ `flags.image_generation_module_enabled`; ╨┐╤А╨╕ ╨▓╤Л╨║╨╗╤О╤З╨╡╨╜╨╜╨╛╨╝ ╨╝╨╛╨┤╤Г╨╗╨╡ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╣ ╤В╨╛╨▓╨░╤А ╨╝╨╛╨╢╨╡╤В ╨╛╤Б╤В╨░╤В╤М╤Б╤П ╨┤╨╛╤Б╤В╤Г╨┐╨╜╤Л╨╝, ╨╡╤Б╨╗╨╕ ╨╜╨╡ ╨▓╤Л╨║╨╗╤О╤З╨╡╨╜ `shop.products.image_generation.enabled`. ╨Э╤Г╨╢╨╜╨░ ╨╕╨╜╤В╨╡╨│╤А╨░╤Ж╨╕╤П ╤Д╨╗╨░╨│╨░ ╨╝╨╛╨┤╤Г╨╗╤П/╨║╨░╨┐╨░╨▒╨╕╨╗╨╕╤В╨╕ ╨▓ ╨┤╨╛╤Б╤В╤Г╨┐╨╜╨╛╤Б╤В╤М ╤В╨╛╨▓╨░╤А╨░.
- **F9 (release assembly):** ╨▓╨╕╤В╤А╨╕╨╜╨░/╤З╨░╤В ╨┤╨╛╨╗╨╢╨╜╤Л ╨┐╨╡╤А╨╡╨┤╨░╨▓╨░╤В╤М `target={"prompt": ...}`; ╤В╨╡╨║╤Г╤Й╨╕╨╣ `handlers/shop.py::_parse_shop_args` ╨╜╨╡ ╤Г╨╝╨╡╨╡╤В prompt ╤Б ╨┐╤А╨╛╨▒╨╡╨╗╨░╨╝╨╕, ╨░ `ShopCatalog.evaluate` ╨╜╨╡ ╨┐╨╛╨╝╨╡╤З╨░╨╡╤В image-╤В╨╛╨▓╨░╤А `TARGET_UNAVAILABLE` ╨▒╨╡╨╖ prompt (╤Н╤В╨╛ ╨┤╨╡╨╗╨░╨╡╤В ╤В╨╛╨╗╤М╨║╨╛ `build_quote`), ╨┐╨╛╤Н╤В╨╛╨╝╤Г ╨┐╤А╨╕ ╨╜╨░╤Б╤В╤А╨╛╨╡╨╜╨╜╨╛╨╣ ╤Ж╨╡╨╜╨╡ ╨▓╨╕╤В╤А╨╕╨╜╨░ ╨╝╨╛╨╢╨╡╤В ╨┐╨╛╨║╨░╨╖╨░╤В╤М ╤В╨╛╨▓╨░╤А ╨┤╨╛╤Б╤В╤Г╨┐╨╜╤Л╨╝, ╨░ checkout ╤Г╨┐╨░╨┤╤С╤В. ╨Э╤Г╨╢╨╜╤Л `shop.products.image_generation.price_xtr`/`enabled` (factory-╤Ж╨╡╨╜╤Л ╨▓ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╡ ╨╜╨╡╤В), UI/Mini App, image-pack/credit ledger, free-quota ╨╕╨╜╤В╨╡╨│╤А╨░╤Ж╨╕╤П ╨╕ ╨╛╤Б╤В╨░╨╗╤М╨╜╤Л╨╡ ╤В╨╛╨▓╨░╤А╤Л.

## 4. ╨в╨╡╤Б╤В╤Л ╨╕ ╨╜╨╡╨╖╨░╨▓╨╕╤Б╨╕╨╝╤Л╨╡ ╨┐╤А╨╛╨▓╨╡╤А╨║╨╕

╨Ч╨░╨┐╤Г╤Б╨║╨╕ ╨╜╨░ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╡ (`b8700505c`), Python 3.12, pytest 9.1.1, ╨╕╨╖ ╨╛╤В╨┤╨╡╨╗╤М╨╜╨╛╨│╨╛ review-worktree:

| ╨Э╨░╨▒╨╛╤А | ╨а╨╡╨╖╤Г╨╗╤М╤В╨░╤В |
|---|---|
| `test_shop_core` + `test_shop_durable` + `test_shop_ui_backend` + `test_shop_image_effect` (+ `test_shop_union_grants`) | **149 passed, 3 skipped** (union skipped ╨▓ shop-only ╨▓╨╡╤В╨║╨╡) |
| `test_shop_image_effect` (╨╜╨╛╨▓╤Л╨╡) | **19 passed** |
| `test_action_runtime_*` (6 ╤Д╨░╨╣╨╗╨╛╨▓) + `test_tool_router` | **223 passed** (╨▓╤Л╨▒╨╛╤А╨║╨░ ╤А╨╡╨▓╤М╤О╨╡╤А╨░; 239 ╨╕╨╖ ╨╛╤В╤З╤С╤В╨░ Builder ╨╜╨╡ ╨▓╨╛╤Б╨┐╤А╨╛╨╕╨╖╨▓╨╡╨┤╤С╨╜, ╨┐╨░╨┤╨╡╨╜╨╕╨╣ ╨╜╨╡╤В) |
| image-╨╜╨░╨▒╨╛╤А (14 ╤Д╨░╨╣╨╗╨╛╨▓, ╨▓╨║╨╗╤О╤З╨░╤П AR-C3 ╨╕ image quota) | **439 passed, 3 failed** тАФ ╤В╨╛╨╗╤М╨║╨╛ pre-existing ╨┐╨╕╨╜╤Л `676 vs 692`; ╨╜╨░ ╨▒╨░╨╖╨╡ `ee2e80de0` ╤В╨╡ ╨╢╨╡ 3 ╨┐╨░╨┤╨░╤О╤В ╨╕╨┤╨╡╨╜╤В╨╕╤З╨╜╨╛ |
| media-╨╜╨░╨▒╨╛╤А (17 ╤Д╨░╨╣╨╗╨╛╨▓) | **326 passed, 4 failed** тАФ ╤В╨╛╨╗╤М╨║╨╛ pre-existing `test_youtube_video_media`; ╨╜╨░ ╨▒╨░╨╖╨╡ ╤В╨╡ ╨╢╨╡ 4 ╨┐╨░╨┤╨░╤О╤В ╨╕╨┤╨╡╨╜╤В╨╕╤З╨╜╨╛ |
| union `test_shop_union_grants` ╤Б `services/action_grants` ╨╕╨╖ `08da2f337` | **4 passed** |

╨Э╨╡╨╖╨░╨▓╨╕╤Б╨╕╨╝╤Л╨╡ probes (╨▓╤А╨╡╨╝╨╡╨╜╨╜╤Л╨╡, ╨▓╨╜╨╡ ╤А╨╡╨┐╨╛╨╖╨╕╤В╨╛╤А╨╕╤П; product/tests ╨╜╨╡ ╨╝╨╡╨╜╤П╨╗╨╕╤Б╤М):

1. **Resume ╤Б ╤А╨╡╨░╨╗╤М╨╜╤Л╨╝╨╕ grants:** paid order тЖТ `produce_artifact` + `effect_produced` тЖТ worker tick. ╨Ш╤В╨╛╨│: `generate_calls=1, sends=1, bytes=52 (╤Б╨╛╨▓╨┐╨░╨╗╨╕), status=delivered, execution_ref=artifact:<id>, grant usage rows=1`. ╨Т╤В╨╛╤А╨╛╨│╨╛ provider call ╨╕ ╨▓╤В╨╛╤А╨╛╨│╨╛ grant-spend ╨╜╨╡╤В.
2. **Zero-price ╤Б ╤А╨╡╨░╨╗╤М╨╜╤Л╨╝╨╕ grants:** `authorized_unpaid`, `source=zero_price`, invoice ╨╜╨╡ ╤Б╨╛╨╖╨┤╨░╤С╤В╤Б╤П, `consume=true`, ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╨╣ consume `already_consumed=true`, `managed_action_gate=true`.
3. **Delivery failure:** send raising тЖТ `failed`, `refund_pending`, refund `pending`, `generates=1`, receipt ╨╛╤В╤Б╤Г╤В╤Б╤В╨▓╤Г╨╡╤В; ╨┐╨╛╨▓╤В╨╛╤А╨╜╨╛╨╣ ╨│╨╡╨╜╨╡╤А╨░╤Ж╨╕╨╕ ╨╜╨╡╤В.
4. **Duplicate send (F1):** ╤Г╤Б╨┐╨╡╤И╨╜╤Л╨╣ send + ╨╛╤В╨║╨░╨╖ receipt-write тЖТ ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╨╣ handler ╤Б `effect_produced` тЖТ `sends=2, generates=1, same_asset=true`.
5. **Effect-done recovery (F3):** delivered, `execution_ref=<job_id>`, receipt тАФ artifact.
6. **Mark-delivered failure (F2):** `failed`, `refund_pending`, `sends=1`, `generates=1` тАФ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╨╛╨╡ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╡ + ╨▓╨╛╨╖╨▓╤А╨░╤В.

## 5. Release-assembly / ╨╛╤Б╤В╨░╤В╨╛╨║

- F1/F2 ╨╕╤Б╨┐╤А╨░╨▓╨╕╤В╤М ╨▓ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╡ ╨╕ ╨┐╨╡╤А╨╡╨┐╤А╨╛╨▓╨╡╤А╨╕╤В╤М exact correction; F4 тАФ ╨┤╨╛ ╨▓╨║╨╗╤О╤З╨╡╨╜╨╕╤П ╨┐╨╗╨░╤В╨╜╤Л╤Е ╨┐╤А╨╛╨┤╨░╨╢.
- ╨Т╨╕╤В╤А╨╕╨╜╨░/╤З╨░╤В: ╨┐╨╡╤А╨╡╨┤╨░╨▓╨░╤В╤М `target={"prompt": ...}`, ╨┐╨╛╨┤╨┤╨╡╤А╨╢╨░╤В╤М ╨╝╨╜╨╛╨│╨╛╤Б╨╗╨╛╨▓╨╜╤Л╨╣ prompt; ╨╜╨░╤Б╤В╤А╨╛╨╕╤В╤М `shop.products.image_generation.price_xtr` ╨╕ `enabled` (factory-╤Ж╨╡╨╜╨░ ╨▓ ╤Н╤В╨╛╨╝ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╡ ╨╜╨╡ ╨╖╨░╨┤╨░╨╜╨░); ╤Г╤З╨╡╤Б╤В╤М `flags.image_generation_module_enabled`.
- ╨Ю╤Б╤В╨░╨╗╤М╨╜╤Л╨╡ ╤В╨╛╨▓╨░╤А╤Л (`personality`, `task`, `moderation`, `personality_vote`, `avatar`) ╨┐╨╛-╨┐╤А╨╡╨╢╨╜╨╡╨╝╤Г ╨▒╨╡╨╖ ╨╕╤Б╨┐╨╛╨╗╨╜╨╕╤В╨╡╨╗╨╡╨╣ ╨╕ ╨┤╨╛╨╗╨╢╨╜╤Л ╨╛╤Б╤В╨░╨▓╨░╤В╤М╤Б╤П ╨╜╨╡╨┤╨╛╤Б╤В╤Г╨┐╨╜╤Л╨╝╨╕ ╤Б ╨┐╤А╨╕╤З╨╕╨╜╨╛╨╣; ╨╕╤Е fulfillment, image-pack/credit ledger, free-quota ╨╕ UI тАФ ╨╛╤В╨┤╨╡╨╗╤М╨╜╨░╤П ╤А╨░╨▒╨╛╤В╨░.
- ╨Я╤Г╤И/╨┤╨╡╨┐╨╗╨╛╨╣/╨╕╨╖╨╝╨╡╨╜╨╡╨╜╨╕╨╡ ╨╜╨░╤Б╤В╤А╨╛╨╡╨║ ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╨╕╤Б╤М. ╨Т ╤Н╤В╨╛╨╝ ╨║╨╛╨╝╨╝╨╕╤В╨╡ тАФ ╤В╨╛╨╗╤М╨║╨╛ ╤Н╤В╨╛╤В ╨╛╤В╤З╤С╤В.

## 6. ╨Ш╤В╨╛╨│

╨Ъ╨░╨╜╨┤╨╕╨┤╨░╤В ╨┐╤А╨░╨▓╨╕╨╗╤М╨╜╨╛ ╨┐╤А╨╛╨▓╨╛╨┤╨╕╤В ╨┤╨╡╨╜╤М╨│╨╕ ╨╕ entitlement: ╨┐╨╗╨░╤В╨╜╤Л╨╣ ╨╖╨░╨║╨░╨╖ ╨▒╨╡╨╖ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨╣ ╨╛╨┐╨╗╨░╤В╤Л ╨╜╨╡ ╨╕╤Б╨┐╨╛╨╗╨╜╤П╨╡╤В╤Б╤П, free/admin ╨╜╨╡ ╤Б╨┐╨╕╤Б╤Л╨▓╨░╨╡╤В Stars, provider failure ╨┤╨░╤С╤В refund, receipt/artifact/order.ref ╨╜╨░ ╤И╤В╨░╤В╨╜╨╛╨╝ ╨┐╤Г╤В╨╕ ╤Б╨╛╨│╨╗╨░╤Б╨╛╨▓╨░╨╜╤Л, ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╨╣ job ╨╜╨╡ ╨┤╨╡╨╗╨░╨╡╤В ╨▓╤В╨╛╤А╨╛╨╣ provider call. ╨Э╨╛ ╨┤╨▓╨░ ╨┤╨╡╨╜╨╡╨╢╨╜╤Л╤Е/╨┤╨╛╤Б╤В╨░╨▓╨╛╤З╨╜╤Л╤Е ╨║╨╛╨╜╤В╤А╨░╨║╤В╨░ ╨╜╨░╤А╤Г╤И╨╡╨╜╤Л: ╨▓╨╛╨╖╨╝╨╛╨╢╨╡╨╜ duplicate send ╨┐╤А╨╕ ╨╜╨╡╨╕╨╖╨▓╨╡╤Б╤В╨╜╨╛╨╝ ╨╕╤Б╤Е╨╛╨┤╨╡ (F1) ╨╕ refund ╨┐╨╛╤Б╨╗╨╡ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨╣ ╨┤╨╛╤Б╤В╨░╨▓╨║╨╕ (F2). ╨Я╨╛╤Н╤В╨╛╨╝╤Г **NEEDS_FIXES**, ╨░ ╨╜╨╡ APPROVED_FOR_RELEASE_PREPARATION.


---

# R2 тАФ ╨┐╨╛╨▓╤В╨╛╤А╨╜╨╛╨╡ ╤А╨╡╨▓╤М╤О ╨║╨╛╤А╤А╨╡╨║╤В╨╕╨▓╨░ image-generation effect

**╨Ъ╨░╨╜╨┤╨╕╨┤╨░╤В:** `f74d57085d01f0a69a7065a940851b293cd7f58c` (tree `c4659046c8558e614bf9e034a8b2b8e7a5f1f0ae`), ╨▒╨░╨╖╨░ `b8700505c`, ╨▓╨╡╤В╨║╨░ `fix/shop-effect-image-r2-2026-12-03`.
**╨Ф╨░╤В╨░:** 02.12.2026. **╨Т╨╡╤А╨┤╨╕╨║╤В: NEEDS_FIXES.**
╨а╨╡╨▓╤М╤О ╨▓╤Л╨┐╨╛╨╗╨╜╨╡╨╜╨╛ ╨╜╨░ ╤В╨╛╤З╨╜╨╛╨╝ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╡ ╨▓ ╨╛╤В╨┤╨╡╨╗╤М╨╜╨╛╨╝ worktree; product/tests/shared plans ╨╜╨╡ ╤А╨╡╨┤╨░╨║╤В╨╕╤А╨╛╨▓╨░╨╗╨╕╤Б╤М.

## R2.1. ╨з╤В╨╛ ╨┐╤А╨╛╨▓╨╡╤А╨╡╨╜╨╛

- F1: durable `effect_delivering:<asset_id>` ╨┐╨╡╤А╨╡╨┤ send; restart ╤Б marker ╤Б╨▓╨╡╤А╤П╨╡╤В receipt ╨┐╨╛ `action_key` ╨╕ ╨┐╨╛ `artifact:<asset_id>`; ╨┐╤А╨╕ ╨╛╤В╤Б╤Г╤В╤Б╤В╨▓╨╕╨╕ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╨╡╨╜╨╕╤П тАФ `delivery_unknown` ╨▒╨╡╨╖ ╨▓╤В╨╛╤А╨╛╨│╨╛ send; `effect_produced` ╤Б╨╛╤Е╤А╨░╨╜╤С╨╜ ╨┤╨╗╤П pre-send restart.
- F2: `_confirm_delivery` ╤Б bounded retry 3; unrecoverable тЖТ `refund_attention`/support; ╨▒╨╡╨╖╨╛╨┐╨░╤Б╨╜╨░╤П ╨╖╨░╨┐╨╕╤Б╤М attention.
- F3: `effect_done:<asset_id>` ╨╕ recovery ╤Б `execution_ref=artifact:<asset_id>`.
- F4: paid path ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `worker_budget.consume(scope="global", metric=image_calls)` ╨▒╨╡╨╖ per-chat user quota.
- F5: ╤Г╨┤╨░╨╗╤С╨╜ shadowed duplicate `get_bot_output_by_correlation`; ╨┤╨╛╨▒╨░╨▓╨╗╨╡╨╜ read-only `get_bot_output_by_content_ref`; DDL ╨╜╨╡╤В.
- F7: `bot_user_id` ╨╕╨╖ `bot.py`; resume ╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╨╡╤В `source_message_id`/`parent_message_ref`.
- F8: ╨┤╨╛╤Б╤В╤Г╨┐╨╜╨╛╤Б╤В╤М ╤В╨╛╨▓╨░╤А╨░ ╤Г╤З╨╕╤В╤Л╨▓╨░╨╡╤В `flags.image_generation_module_enabled`; ╨┐╤А╨╕╤З╨╕╨╜╨░ `MODULE_DISABLED`.
- F9: `evaluate` ╨┤╨░╤С╤В `TARGET_UNAVAILABLE` ╨▒╨╡╨╖ prompt; `context_for_order` ╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╨╡╤В prompt; `_parse_shop_args` ╨┐╤А╨╕╨╜╨╕╨╝╨░╨╡╤В ╨╝╨╜╨╛╨│╨╛╤Б╨╗╨╛╨▓╨╜╤Л╨╣ `prompt=`.

## R2.2. ╨С╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╨╡ findings

### F2 (╨╕╨╖ r1) ╨╜╨╡ ╨╕╤Б╨┐╤А╨░╨▓╨╗╨╡╨╜: attention ╨┐╨╛-╨┐╤А╨╡╨╢╨╜╨╡╨╝╤Г ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕ ╨▓╨╛╨╖╨▓╤А╨░╤Й╨░╨╡╤В Stars

**╨Ю╨╢╨╕╨┤╨░╨╡╨╝╨╛:** ╨┐╨╛╤Б╨╗╨╡ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨╣ ╨┤╨╛╤Б╤В╨░╨▓╨║╨╕ (`artifact:<asset_id>`, receipt/`tg_message_id`) ╤Б╨▒╨╛╨╣ ╨╗╨╛╨║╨░╨╗╤М╨╜╨╛╨│╨╛ `mark_delivered` ╨╜╨╡ ╨┤╨╛╨╗╨╢╨╡╨╜ ╨┐╤А╨╕╨▓╨╛╨┤╨╕╤В╤М ╨║ ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╛╨╝╤Г refund. ╨Ф╨╛╨┐╤Г╤Б╤В╨╕╨╝╤Л╨╣ ╨╕╤Б╤Е╨╛╨┤ тАФ `delivered` ╨┐╨╛╤Б╨╗╨╡ retry ╨╗╨╕╨▒╨╛ ╤А╤Г╤З╨╜╨╛╨╣ `refund_attention`/support ╨▒╨╡╨╖ ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╛╨│╨╛ ╨▓╤Л╨╖╨╛╨▓╨░ `refundStarPayment`.

**╨д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╕:** `_fail_order_attention_safe` ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `_fail_order(..., refund_attention=True)`. `_fail_order` ╤Б╨╜╨░╤З╨░╨╗╨░ ╨┤╨╡╨╗╨░╨╡╤В `_record_refund_pending`: ╨┤╨╛╨▒╨░╨▓╨╗╤П╨╡╤В ╨▓ `shop_ledger` ╤Б╤В╤А╨╛╨║╤Г `kind=adjustment`, `requires_refund=1`, `refund_state='pending'`, ╨╖╨░╤В╨╡╨╝ `mark_refund_attention` ╨╝╨╡╨╜╤П╨╡╤В ╤В╨╛╨╗╤М╨║╨╛ `RefundRecord`/`financial_state` ╨╖╨░╨║╨░╨╖╨░. Ledger-╤Б╤В╤А╨╛╨║╨░ ╨╛╤Б╤В╨░╤С╤В╤Б╤П pending. ╨и╤В╨░╤В╨╜╤Л╨╣ `_shop_worker_loop` ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `reconcile_refunds_async`, ╨║╨╛╤В╨╛╤А╨░╤П ╨▓╤Л╨▒╨╕╤А╨░╨╡╤В pending-╤Б╤В╤А╨╛╨║╨╕ ╨╕ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `refund_api.refund(...)`; ╨▓ ╤А╨╡╨╖╤Г╨╗╤М╤В╨░╤В╨╡ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╤Л╨╣ ╨╖╨░╨║╨░╨╖ ╤Б╤В╨░╨╜╨╛╨▓╨╕╤В╤Б╤П `refunded`.

**Evidence (independent probe ╨╜╨░ `f74d5708`):** broken `mark_delivered` тЖТ worker tick: ╨╖╨░╨║╨░╨╖ `failed`/`refund_attention`, `RefundRecord.status='attention'`, ╨╜╨╛ `outbox_entries()` ╤Б╨╛╨┤╨╡╤А╨╢╨╕╤В `{"kind":"adjustment","requires_refund":true,"state":"pending","amount":30}`. ╨Т╤Л╨╖╨╛╨▓ `reconcile_refunds_async(store, orders, FakeRefund())` тЖТ `refund_calls=[["charge-image-1", 30]]`, outcome `confirmed`, ╨╖╨░╨║╨░╨╖ ╨┐╨╛╤Б╨╗╨╡ ╤Ж╨╕╨║╨╗╨░ `refunded`. ╨в╨╛ ╨╡╤Б╤В╤М ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╡ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╛, ╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╨╡╨╗╤М ╨┐╨╛╨╗╤Г╤З╨░╨╡╤В ╨┐╨╛╨╗╨╜╤Л╨╣ ╨▓╨╛╨╖╨▓╤А╨░╤В; F2 ╨╕╨╖ r1 ╤Б╨╛╤Е╤А╨░╨╜╤С╨╜.

╨Ф╨╛╨┐╨╛╨╗╨╜╨╕╤В╨╡╨╗╤М╨╜╨╛: ╨╡╤Б╨╗╨╕ ╤Б╨░╨╝╨░ `mark_refund_attention` ╨┐╨░╨┤╨░╨╡╤В, `_fail_order_attention_safe` ╨╗╨╛╨▓╨╕╤В ╨╕╤Б╨║╨╗╤О╤З╨╡╨╜╨╕╨╡, ╨╜╨╛ ╨╖╨░╨║╨░╨╖ ╨╛╤Б╤В╨░╤С╤В╤Б╤П `failed` + `refund_pending` (╨╜╨╡ attention), ledger тАФ pending; probe: `{"order_status":"failed","financial":"refund_pending","refund_record":"pending","outbox":[...pending...]}`. ┬л╨С╨╡╨╖╨╛╨┐╨░╤Б╨╜╨░╤П┬╗ ╨╖╨░╨┐╨╕╤Б╤М attention ╨╜╨╡ ╨┐╤А╨╡╨┤╨╛╤В╨▓╤А╨░╤Й╨░╨╡╤В ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕╨╣ refund.

**Fix:** attention-╨╕╤Б╤Е╨╛╨┤ ╨┤╨╛╨╗╨╢╨╡╨╜ ╨╛╤Б╤В╨░╨▓╨╗╤П╤В╤М ledger-╤Б╤В╤А╨╛╨║╤Г, ╨║╨╛╤В╨╛╤А╤Г╤О refund-outbox **╨╜╨╡** ╨╛╨▒╤А╨░╨▒╨░╤В╤Л╨▓╨░╨╡╤В ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕: ╨╛╤В╨┤╨╡╨╗╤М╨╜╨░╤П `REFUND_ATTENTION`-╤Б╤В╤А╨╛╨║╨░ (`requires_refund=0`, `refund_state='attention'`) ╨╗╨╕╨▒╨╛ ╨░╤В╨╛╨╝╨░╤А╨╜╤Л╨╣ ╨┐╨╡╤А╨╡╨▓╨╛╨┤ ╤Б╤Г╤Й╨╡╤Б╤В╨▓╤Г╤О╤Й╨╡╨╣ ╤Б╤В╤А╨╛╨║╨╕ ╨▓ `refund_state='attention'` ╤Б `requires_refund=0`; ╨┐╤А╨╕ ╤Б╨▒╨╛╨╡ attention-╨╖╨░╨┐╨╕╤Б╨╕ ╨╜╨╡╨╗╤М╨╖╤П ╨╛╤Б╤В╨░╨▓╨╗╤П╤В╤М pending-╤Б╤В╤А╨╛╨║╤Г тАФ ╨╜╤Г╨╢╨╡╨╜ ╨┐╨╛╨▓╤В╨╛╤А/╤А╤Г╤З╨╜╨░╤П ╨╛╤З╨╡╤А╨╡╨┤╤М ╨▒╨╡╨╖ `refundStarPayment`. ╨Я╤А╨╛╨▓╨╡╤А╨╕╤В╤М ╨╕╨╝╨╡╨╜╨╜╨╛ `reconcile_refunds_async`/outbox, ╨░ ╨╜╨╡ ╤В╨╛╨╗╤М╨║╨╛ `financial_state` ╨╖╨░╨║╨░╨╖╨░.

### F1: duplicate send ╤Г╤Б╤В╤А╨░╨╜╤С╨╜, ╨╜╨╛ unknown-╨╕╤Б╤Е╨╛╨┤ ╨▓╤Б╤С ╨╡╤Й╤С ╨▓╨╡╨┤╤С╤В ╨║ ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╛╨╝╤Г refund

**╨е╨╛╤А╨╛╤И╨╛:** probe ╨▓╨╛╤Б╨┐╤А╨╛╨╕╨╖╨▓╨╛╨┤╨╕╤В r1 F1: ╤Г╤Б╨┐╨╡╤И╨╜╤Л╨╣ send + ╨╛╤В╨║╨░╨╖ receipt-write; cursor `effect_delivering:art_...`; ╨┐╨╛╨▓╤В╨╛╤А╨╜╤Л╨╣ handler ╤Б ╤Н╤В╨╕╨╝ cursor тЖТ `ShopEffectFailed("delivery_unknown")`, `sends=1`, `generate_calls=1`. ╨Т╤В╨╛╤А╨╛╨╣ send ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╡╤В╤Б╤П. Benign-╨▓╨╡╤В╨║╨╕: restart ╨┤╨╛ send (`effect_produced`) тАФ ╨╛╨┤╨╕╨╜ send ╤В╨╛╨│╨╛ ╨╢╨╡ asset; restart ╤Б receipt тАФ 0 send ╨╕ ╨▓╨╛╨╖╨▓╤А╨░╤Й╤С╨╜ recorded ref (╤В╨╡╤Б╤В╤Л `test_restart_before_send...`, `test_restart_with_receipt...`).

**╨Ю╤Б╤В╨░╤В╨╛╨║:** `delivery_unknown` ╨▓ worker ╨╕╨┤╤С╤В ╨▓ `_fail_order_attention_safe` тЖТ ╤В╨╛╤В ╨╢╨╡ pending-ledger тЖТ ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕╨╣ refund (╤Б╨╝. F2). ╨Ф╨╗╤П unknown send ╤Н╤В╨╛ ╤Д╨╕╨╜╨░╨╜╤Б╨╛╨▓╤Л╨╣ ╤А╨╕╤Б╨║ ╨▓╨╗╨░╨┤╨╡╨╗╤М╤Ж╨░; ╨╜╤Г╨╢╨╡╨╜ ╤В╨╛╤В ╨╢╨╡ attention-╨╝╨╡╤Е╨░╨╜╨╕╨╖╨╝ ╨▒╨╡╨╖ auto-refund.

## R2.3. ╨Ю╤Б╤В╨░╨╗╤М╨╜╤Л╨╡ findings

- **F3 тАФ fixed:** terminal cursor `effect_done:<asset_id>`; recovery `_confirm_delivery(execution_ref=artifact:<asset_id>)`. Test `test_effect_done_recovery_uses_artifact_execution_ref` + probe path; `order.execution_ref` ╤Б╨╛╨▓╨┐╨░╨┤╨░╨╡╤В ╤Б receipt ╨╜╨░ recovery. ╨Я╤А╨╕ ╤Б╨▒╨╛╨╡ `_confirm_delivery` ╨╜╨░ recovery ╤Б╨╜╨╛╨▓╨░ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В╤Б╤П `_fail_order_attention_safe` тАФ ╤В╨╛╤В ╨╢╨╡ auto-refund ╨╕╨╖ F2.
- **F4 тАФ fixed (╤Б ╨╛╨│╨╛╨▓╨╛╤А╨║╨╛╨╣):** paid path ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В `worker_budget.consume(scope='global', metric=image_calls)` ╤А╨╛╨▓╨╜╨╛ ╨╛╨┤╨╕╨╜ ╤А╨░╨╖ ╨╕ ╨╜╨╡ ╨▓╤Л╨╖╤Л╨▓╨░╨╡╤В per-chat/user quota; test `test_paid_generation_counts_shared_provider_budget_only`. ╨Ю╨│╨╛╨▓╨╛╤А╨║╨░: ╨┐╤А╨╕ provider failure shared-╨╕╨╜╨║╤А╨╡╨╝╨╡╨╜╤В ╨╜╨╡ ╨╛╤Б╨▓╨╛╨▒╨╛╨╢╨┤╨░╨╡╤В╤Б╤П (╨▓ ╨╛╨▒╤Л╤З╨╜╨╛╨╝ reserve-╨┐╤Г╤В╨╕ release ╨╡╤Б╤В╤М); ╤Н╤В╨╛ ╨╜╨╡ double-charge, ╨╜╨╛ failed paid attempt ╤А╨░╤Б╤Е╨╛╨┤╤Г╨╡╤В shared cap. ╨Э╨╡ ╨▒╨╗╨╛╨║╨╡╤А, ╨╢╨╡╨╗╨░╤В╨╡╨╗╤М╨╜╨╛ ╨▓╤Л╤А╨╛╨▓╨╜╤П╤В╤М lifecycle.
- **F5 тАФ fixed:** ╨▓ `services/database.py` ╨╛╨┤╨╕╨╜ `get_bot_output_by_correlation` (╤Б╤В╤А╨╛╨║╨░ 6252); ╨┤╨╛╨▒╨░╨▓╨╗╨╡╨╜ read-only `get_bot_output_by_content_ref` (6252+), DDL/╨╖╨░╨┐╨╕╤Б╨╕ ╨╜╨╡╤В; ╤Б╤В╨░╤А╤Л╨╣ ╨▓╤Л╨╖╤Л╨▓╨░╤О╤Й╨╕╨╣ ╨┐╤Г╤В╤М ╨╜╨╡ ╨╕╨╖╨╝╨╡╨╜╨╕╨╗╤Б╤П.
- **F7 тАФ fixed:** `bot.py` ╨┐╨╡╤А╨╡╨┤╨░╤С╤В `bot_user_id=getattr(bot, "id", None)`; test `receipt["bot_user_id"]==4242`; resume ╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╨╡╤В `source_message_id`, receipt `parent_message_ref="tg:55"` (test `test_restart_before_send...`).
- **F8 тАФ fixed:** `ShopContextProvider` ╤Г╤З╨╕╤В╤Л╨▓╨░╨╡╤В `resolve_module_enabled` ╨┤╨╗╤П image-╤В╨╛╨▓╨░╤А╨░; `MODULE_DISABLED` ╨▓ `evaluate` (test `test_image_availability_respects_module_flag`); ╤В╨╛╨▓╨░╤А╨╜╤Л╨╣ `enabled` ╨╛╤Б╤В╨░╤С╤В╤Б╤П ╨░╨▓╤В╨╛╤А╨╕╤В╨╡╤В╨╜╤Л╨╝.
- **F9 тАФ fixed:** `evaluate` ╨┤╨░╤С╤В `TARGET_UNAVAILABLE` ╨▒╨╡╨╖ prompt; `context_for_order` ╨▓╨╛╤Б╤Б╤В╨░╨╜╨░╨▓╨╗╨╕╨▓╨░╨╡╤В prompt/reply; `_parse_shop_args` ╨┐╤А╨╕╨╜╨╕╨╝╨░╨╡╤В `prompt=` ╤Б ╨┐╤А╨╛╨▒╨╡╨╗╨░╨╝╨╕ (tests `test_evaluate_reports_target_unavailable_without_prompt`, `test_context_for_order_restores_image_prompt`, `test_parse_shop_args_accepts_multi_word_prompt`).

## R2.4. ╨Ф╨╡╨╜╤М╨│╨╕/entitlement ╨╕ scope

- Paid order ╨▒╨╡╨╖ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╤С╨╜╨╜╨╛╨│╨╛ `PaymentRecord` ╨┐╨╛-╨┐╤А╨╡╨╢╨╜╨╡╨╝╤Г ╨╜╨╡ ╨╕╤Б╨┐╨╛╨╗╨╜╤П╨╡╤В╤Б╤П: worker status + `_assert_authorized` ╨┐╨╛╤Б╨╗╨╡ receipt-short-circuit; unpaid receipt ╨┐╨╛╤П╨▓╨╕╤В╤М╤Б╤П ╨╜╨╡ ╨╝╨╛╨╢╨╡╤В. Free/admin `authorized_unpaid` ╨╜╨╡ ╤В╤А╨╛╨│╨░╨╡╤В Stars.
- Failure paths ╨┐╨╛-╨┐╤А╨╡╨╢╨╜╨╡╨╝╤Г ╤Б╨╛╨╖╨┤╨░╤О╤В durable ledger/outbox ╨╕╨╗╨╕ attention; ╨┐╤А╨╛╨▒╨╗╨╡╨╝╨░ ╨▓ ╤В╨╛╨╝, ╤З╤В╨╛ attention ╤Б╨╡╨╣╤З╨░╤Б **╨╜╨╡** ╨╛╤В╨┤╨╡╨╗╤С╨╜ ╨╛╤В ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╛╨│╨╛ refund (F2).
- DDL/╤Б╤Е╨╡╨╝╤Л ╨╜╨╡ ╨╝╨╡╨╜╤П╨╗╨╕╤Б╤М (v53); ╨╜╨╡╤В UI/web/prompts/settings values; ╨▓ ╤В╨╡╤Б╤В╨░╤Е provider/Telegram ╨╖╨░╨╝╨╛╨║╨░╨╜╤Л; ╤Б╨╡╨║╤А╨╡╤В╤Л ╨╜╨╡ ╨┐╨╡╤З╨░╤В╨░╤О╤В╤Б╤П; hardcoded id ╤В╨╛╨╗╤М╨║╨╛ ╤В╨╡╤Б╤В╨╛╨▓╤Л╨╣ chat id. ╨г╨┤╨░╨╗╨╡╨╜╨╕╨╡ duplicate ╨╜╨╡ ╨╕╨╖╨╝╨╡╨╜╨╕╨╗╨╛ ╨▓╤Л╨╖╤Л╨▓╨░╤О╤Й╨╕╨╣ ╨┐╤Г╤В╤М.

## R2.5. ╨в╨╡╤Б╤В╤Л

| ╨Э╨░╨▒╨╛╤А | ╨а╨╡╨╖╤Г╨╗╤М╤В╨░╤В |
|---|---|
| shop core/durable/ui_backend/image_effect | **162 passed, 2 skipped** |
| `test_shop_image_effect` (32) | **32 passed** |
| action-runtime (6 ╤Д╨░╨╣╨╗╨╛╨▓) + tool_router | **223 passed** (╨▒╨╡╨╖ ╨╜╨╛╨▓╤Л╤Е ╨┐╨░╨┤╨╡╨╜╨╕╨╣; 19 leaked aiosqlite warning тАФ pre-existing) |
| image-╨╜╨░╨▒╨╛╤А (14 ╤Д╨░╨╣╨╗╨╛╨▓, `-k not no_plaintext...`) | **452 passed, 3 failed** тАФ ╤В╨╛╨╗╤М╨║╨╛ 676/692 pins; ╨╜╨░ ╨▒╨░╨╖╨╡ `b8700505c` ╤В╨╡ ╨╢╨╡ 3 ╨┐╨░╨┤╨░╤О╤В |
| media-╨╜╨░╨▒╨╛╤А (17 ╤Д╨░╨╣╨╗╨╛╨▓) | **326 passed, 4 failed** тАФ ╤В╨╛╨╗╤М╨║╨╛ youtube; ╨╜╨░ ╨▒╨░╨╖╨╡ `b8700505c` ╤В╨╡ ╨╢╨╡ 4 ╨┐╨░╨┤╨░╤О╤В |
| union `test_shop_union_grants` + `services/action_grants` ╨╕╨╖ `08da2f337` | **4 passed** |

╨б╤З╤С╤В image-╨╜╨░╨▒╨╛╤А╨░ ╤А╨╡╨▓╤М╤О╨╡╤А╨░ тАФ 452 passed + 3 pins (455 total); ╨▓ ╨╛╤В╤З╤С╤В╨╡ Builder ╤Г╨║╨░╨╖╨░╨╜╨╛ 453 тАФ ╤А╨░╨╖╨╜╨╕╤Ж╨░ ╨▓ ╨▓╤Л╨▒╨╛╤А╨╡ ╤Д╨░╨╣╨╗╨╛╨▓, ╨╜╨╛╨▓╤Л╤Е ╨┐╨░╨┤╨╡╨╜╨╕╨╣ ╨╜╨╡╤В. `test_no_plaintext_image_key_in_repo` ╨╕╤Б╨║╨╗╤О╤З╤С╨╜ ╨║╨░╨║ pre-existing ╨╝╨╡╨┤╨╗╨╡╨╜╨╜╤Л╨╣ repo-scan (r1: ╨╖╨░╨▓╨╕╤Б╨░╨╗ ╨╜╨░ ╤З╤В╨╡╨╜╨╕╨╕ ╨▓╤Б╨╡╤Е tracked-╤Д╨░╨╣╨╗╨╛╨▓), ╨╜╨╡ ╨╛╤В╨╜╨╛╤Б╤П╤Й╨╕╨╣╤Б╤П ╨║ ╨╕╨╖╨╝╨╡╨╜╨╡╨╜╨╕╤О.

## R2.6. Release assembly / ╨╛╤Б╤В╨░╤В╨╛╨║

- ╨Ш╤Б╨┐╤А╨░╨▓╨╕╤В╤М F2 (attention ╨▒╨╡╨╖ auto-refund) ╨╕ ╨┐╨╡╤А╨╡╨┐╤А╨╛╨▓╨╡╤А╨╕╤В╤М outbox, ╨░ ╨╜╨╡ ╤В╨╛╨╗╤М╨║╨╛ `financial_state`; F1 unknown-╨┐╤Г╤В╤М ╨┤╨╛╨╗╨╢╨╡╨╜ ╨╕╤Б╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╤М ╤В╨╛╤В ╨╢╨╡ attention.
- ╨Т╤Л╤А╨╛╨▓╨╜╤П╤В╤М shared-budget release ╨┤╨╗╤П failed paid provider call (F4-╨╛╨│╨╛╨▓╨╛╤А╨║╨░).
- ╨Т╨║╨╗╤О╤З╨╡╨╜╨╕╨╡: `shop.products.image_generation.price_xtr`/`enabled`, storefront/Mini App prompt target, image-pack/credit ledger, free-quota ╨╕╨╜╤В╨╡╨│╤А╨░╤Ж╨╕╤П, ╨╛╤Б╤В╨░╨╗╤М╨╜╤Л╨╡ ╤В╨╛╨▓╨░╤А╤Л (`personality`, `task`, `moderation`, `personality_vote`, `avatar`) ╨╕ UI тАФ ╨╛╤В╨┤╨╡╨╗╤М╨╜╨░╤П enablement-╤А╨░╨▒╨╛╤В╨░, ╨╜╨╡ ╨┤╨╡╤Д╨╡╨║╤В ╤Н╤В╨╛╨│╨╛ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨░.
- ╨Я╤Г╤И/╨┤╨╡╨┐╨╗╨╛╨╣/╨╜╨░╤Б╤В╤А╨╛╨╣╨║╨╕ ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╨╕╤Б╤М; ╨▓ ╨║╨╛╨╝╨╝╨╕╤В╨╡ ╤В╨╛╨╗╤М╨║╨╛ ╤Н╤В╨╛╤В ╨╛╤В╤З╤С╤В.

## R2.7. ╨Ш╤В╨╛╨│

F1 (duplicate send), F3, F4, F5, F7, F8, F9 ╨╕╤Б╨┐╤А╨░╨▓╨╗╨╡╨╜╤Л ╨╕ ╨┐╨╛╨┤╤В╨▓╨╡╤А╨╢╨┤╨╡╨╜╤Л. F2 **╨╜╨╡ ╨╕╤Б╨┐╤А╨░╨▓╨╗╨╡╨╜**: `refund_attention` ╨╛╤Б╤В╨░╨▓╨╗╤П╨╡╤В `requires_refund=1`/`pending` ╨▓ `shop_ledger`, ╨╕ ╤И╤В╨░╤В╨╜╤Л╨╣ refund-outbox ╨░╨▓╤В╨╛╨╝╨░╤В╨╕╤З╨╡╤Б╨║╨╕ ╨▓╨╛╨╖╨▓╤А╨░╤Й╨░╨╡╤В Stars ╨╖╨░ ╤Г╨╢╨╡ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╨╛╨╡ ╨╕╨╖╨╛╨▒╤А╨░╨╢╨╡╨╜╨╕╨╡; ╨┐╤А╨╕ ╤Б╨▒╨╛╨╡ attention-╨╖╨░╨┐╨╕╤Б╨╕ ╨╖╨░╨║╨░╨╖ ╨╛╤Б╤В╨░╤С╤В╤Б╤П `failed` + `refund_pending`. ╨Я╨╛╤Н╤В╨╛╨╝╤Г **NEEDS_FIXES**.

