# IMAGE-STARS-CREDITS-20261107 — supplement to the parent epic

Parent: `EPIC-ADMINBOT-CORRECTIVE-YM-NOST-20261108`. Source: `plans/current_task.md` line 16299+, SHA256 `B5E35B31811CF1AEBBD65EF0964BCB8282563E40BB6B5E522AA6793BF7E1FFB1`. Owner input: `plans/owner_inputs/2026-11-30-image-stars-credits.md`.

## Supersession

All payment-transport requirements of the 2026-11-08 spec (YooMoney, SBP, Platega, RUB/kopecks, quickpay, wallet/OAuth, third-party webhooks, merchant requisites, external payment blockers) are cancelled. The only payment method is native Telegram Stars (XTR), implemented on the single checkout/receipt/reconciliation/refund contour of EPIC-LIVING-PERSONALITY v0.6 §§3–4. `architecture-pay-arch.md` is historical for transport, retained for product invariants. Do not create a second payment register, checkout, handler or refund mechanism. Historical financial records are retained; no RUB→XTR conversion.

## Existing implementation found on the production line (2.58.276)

- `services/image_generation.py`: daily image limit, `image_reserve_mode`, reserve/consume/release integration.
- `services/worker_budget.py`: `image_reservation` table with reservation states and `limits.image_daily_limit`.
- `services/image_capabilities.py`, `image_context_memory.py`, `image_normalize.py`, `image_prompt_compiler.py`: generation/edit pipeline and capability metadata.
- No `sendInvoice`/`createInvoiceLink`/`answerPreCheckoutQuery`/`successful_payment`/`refundStarPayment` implementation and no image-credit ledger were found. The paid Stars part is new work on the shared contour; the free quota/reservation part must be reused and extended, not reimplemented.

## Required additions

1. Personal free quota per `(chat_id, telegram_user_id)` per local calendar day; 0 = unlimited; uses existing ChatClock/timezone and existing reservation. Current shared `limits.image_daily_limit` must not remain a per-chat cap that conflicts with the personal contract.
2. Personal cumulative paid credit ledger (integer credits, lots, order/charge provenance, reservations, debits only after confirmed delivery, compensating entries, no negative available balance).
3. Shared Stars checkout for the image pack: immutable order snapshot, `pre_checkout_query` validation, `successful_payment` as the only payment proof, idempotent charge, late/duplicate receipt handling, reconciliation via `getStarTransactions` when enough data exists.
4. Zero-price pack and global-admin bypass through the same fulfillment, without a fake charge or invoice; explicit "as a normal user" test mode.
5. Refunds: full `refundStarPayment` per charge; freeze/revoke only that lot's remaining credits; partial-use policy per spec; no fictitious partial XTR refund.
6. Unified guard for every image creation/edit path (direct handler, semantic tool, reply, Action Router delegation, background child, retry). Internal stages, provider retries, references, Vision, upscale and thumbnails are not separate user purchases.
7. UI/settings under the existing “Модули → Генерация изображений”: model/quality, limits, packs, messages, usage; server-authoritative prices/counts; event prompts `image_quota_exhausted` / `image_payment_credited` with owner-editable versions and fallback.
8. Isolation: Summary Base/Styled Cover, initiative memes, avatar and all non-user-image features do not consume personal credits and do not inherit the user quota. Vision/search/memory/factcheck/speech remain unaffected.

## Acceptance

Use the XTR-01…XTR-52 matrix from the owner specification, including real Telegram E2E in the verified test chat «Тестовая» for free/zero-price/admin paths and the appropriate controlled/Telegram test-environment checks for native paid checkout and refund. Do not substitute mocks for real delivery proof; do not claim a real payment/refund without evidence. Existing PAY tests may be reused where technically equivalent, but YooMoney-specific checks are superseded.

## Dependencies and order

- Shared Stars infrastructure is designed/implemented once in EPIC-LIVING-PERSONALITY v0.6 §§3–4; the image pack is a product on top of it. Matching work may be done once and evidenced against both.
- Do not create a reverse dependency that delays `MODEL-ROUTING-UX-01` or the v0.6 order.
- Independent parent parts (nostalgia, Vision, Reply, RBAC, TIME, MEM-AUDIT) keep their queue position and are not closed by image-payment completion.
- Final image-payment delivery requires the shared Stars contour to be ready; until then only independent parent work and prerequisites may proceed.
