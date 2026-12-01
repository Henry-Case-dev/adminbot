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

