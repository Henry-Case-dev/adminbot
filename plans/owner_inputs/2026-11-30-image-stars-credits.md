# Owner instruction: IMAGE-STARS-CREDITS-20261107 (paid image generation via Telegram Stars)

Source: `plans/current_task.md`, appended section beginning at line 16299, SHA256 of the section from its header to EOF: `B5E35B31811CF1AEBBD65EF0964BCB8282563E40BB6B5E522AA6793BF7E1FFB1`. Received 2026-11-30.

Parent: existing `EPIC-ADMINBOT-CORRECTIVE-YM-NOST-20261108`. Do not rename or duplicate the parent; `IMAGE-STARS-CREDITS-20261107` is a corrective direction inside it.

## Binding points

- All YooMoney, SBP, Platega, RUB/kopeck, quickpay, wallet/OAuth, third-party webhook, requisites and external payment-blocker requirements from the 2026-11-08 spec are cancelled. The only payment method is native Telegram Stars (XTR).
- Preserve all independent parent requirements: nostalgia, Vision, Reply, RBAC, TIME, MEM-AUDIT, delivery and the rest.
- Reuse the single Stars checkout/receipt/reconciliation/refund infrastructure of EPIC-LIVING-PERSONALITY v0.6 §§3–4. Do not create parallel checkout, payment handlers, financial registers or refund mechanisms.
- Existing partial implementation must be reused: free daily image quota and atomic reservation already exist in `services/image_generation.py` and `services/worker_budget.py` (`image_reservation`, `limits.image_daily_limit`). Stars checkout, image credit ledger, paid pack fulfillment and refunds do not exist and must be added on the shared contour. The old `architecture-pay-arch.md` YooMoney design is superseded for payment transport.
- Required product behavior: 1 free image generation per local calendar day per `(chat_id, telegram_user_id)`, where free quota 0 means unlimited; personal cumulative paid packs (default 3 generations, suggested factory 25 XTR, configurable); 0 XTR is a valid free pack via the same fulfillment without a fake charge; explicit global-admin bypass using the same fulfillment; atomic reservation; debit only after confirmed image delivery; durable recovery after failures; full Stars refunds per the common contract; every image generation and editing path protected from bypass.
- The agreed user image quota must not limit memory, speech, search, factcheck, Vision, covers or initiative memes. No new artificial limits, budgets or degradation.
- Order remains MODEL-ROUTING-UX-01 → EPIC-LIVING-PERSONALITY v0.6 → existing durable queue. The image paid contour is implemented on the shared Stars infrastructure; matching work may be done once and evidenced against both. Do not create a reverse dependency that delays MODEL-ROUTING.
- Final engineering acceptance uses the project test chat «Тестовая» with a previously verified Bot API `chat.id` (rule recorded in project AGENTS.md).
- Reporter must show paid image generation/Stars in the existing task #25 description without marking it DONE.
