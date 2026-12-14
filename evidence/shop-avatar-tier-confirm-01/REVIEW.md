# Independent review — SHOP-AVATAR-TIER-CONFIRM-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89d56af6ffejT0rY3aEMfZ0Q0` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-avatar-tier` at evidence HEAD
> `86c03169d5574d81e721367b9f3edc80fc12fc3e`.

## Verdict: APPROVED / READY_TO_SHIP

**candidate_commit for `visual_review` / `READY_TO_SHIP`:**
`19aa819fbb8a5c4c1ce1c1407b312105b28f368a` (product tree
`18945c974b83b28d890554a65fe2ab736158d6dc`, base `817b4d8bf0932ca35bd087b48c96e3e7f83b4564`,
deployed product `1fa059a40` / 2.58.348). Reviewed worktree HEAD
`86c03169d5574d81e721367b9f3edc80fc12fc3e` is the evidence HEAD wrapping the
product candidate and must not be recorded as product candidate.
Product diff scope matches allowed files only:
`services/shop_panel.py`, `handlers/shop_panel.py`, new
`tests/test_shop_avatar_tier_confirm_01.py`, plus
`evidence/shop-avatar-tier-confirm-01/`. No existing tests modified/weakened.

## Root cause and fix verified

- `services/shop_panel.py:2006-2016` `apply_offer_selection()` persists
  offer-resolved `duration_seconds`/`offer.tier.tier_id` onto draft.
- `services/shop_panel.py:2019-2059` `confirmation_fingerprint()` hashes
  `offer.tier.tier_id` (quoted tariff) instead of pre-resolution
  `session.tier_id`; retains product/target/offer_duration/indefinite/price/
  scope/pricing_revision/conflict material fields.
- `services/shop_panel.py:2882-2888` `preview_for_session()` syncs draft with
  resolved offer before rendering; early `not offer.can_purchase` return
  unchanged (no side effect on unavailable offers).
- `handlers/shop_panel.py:6748-6749`
  `_render_session_preview_outcome()` calls
  `panel.apply_offer_selection(session, offer)` before saving/rendering; same
  resolved tier drives card callback, saved draft and later confirm.
- Callback format/parsing preserved:
  `sp:c:<token>:<price>:<fingerprint>` 3–5-part grammar at
  `services/shop_panel.py:3595-3614`; optional legacy fingerprint semantics
  unchanged.
- First confirm of unchanged tier-priced avatar matches fingerprint on same
  resolved offer; stale detection still rejects real changes (price/tier/
  duration/description/removed tier/selected other tier) with zero
  orders/invoices. Member path one invoice/awaiting_payment; owner path zero
  invoices/authorized_unpaid admin_bypass + queued execution. No copy/auth/
  consent/owner-free changes, no hardcoded tiers/prices/limits.

## Tests and evidence

- New tests substantive and reproduce base defect: base `5 failed, 5 passed`
  (`raw/pytest-base-new-tests-red.txt` shows real false «Условия изменились…»
  alerts/identical-tier fingerprint collision); candidate `542 passed`
  targeted (532 existing + 10 new) and `2049 passed` all shop
  (`raw/pytest-targeted.txt`, `raw/pytest-all-shop.txt`); base targeted `532
  passed`. Logs internally consistent.
- Root-cause fix shared in `confirmation_fingerprint`/`preview_for_session`,
  so personality first confirm fixed by same mechanism, not avatar-only
  special case.

## Visual review

**visual_review: passed** on exact product candidate
`19aa819fbb8a5c4c1ce1c1407b312105b28f368a`.
**Required scope:** `Telegram: подтверждение и отмена оформления аватара и поручения`.
**Recommended review_ref:** `evidence/shop-avatar-tier-confirm-01/REVIEW.md`.
Inspected all 5 committed PNGs and `panel/render-summary.json` + per-card JSON
checks at 360×1024: member preview (15 ⭐, confirm/back/edit/cancel), member
result («Ожидаю оплату…» + Обновить/Мои покупки/Закрыть), owner preview
(«Бесплатно» / «Получить бесплатно»), owner result («Запущено»), stale-price
refreshed card (16 ⭐ + changed callback). All pass `candidate_match`, no
document/body/bubble overflow, no clipped buttons, buttons real/clickable,
contrast ≥4.5, font ≥14, no internal tokens/service hex IDs/JSON/enum, local
reconstruction clearly labelled «не официальный клиент Telegram».
Non-blocking gaps: Builder-produced Playwright local HTML reconstruction, not
official Telegram client, no independent Browser Use/desktop-width capture
(only 360×1024 portrait); emoji tofu/★ local font fallback labelled; no
visible copy/layout diff so proportionate to backend confirm fix.

## Findings

**Blocking findings:** none.

**Non-blocking:**
1. Evidence manifest/path inconsistency: `SHA256SUMS` lines 26 and 31,
   `identity.json` lines 29–35, `README.md` line 60 and `checks.json:450`
   reference `raw/build-evidence.log`/`raw/render-cards.log`; `raw/` contains
   only four pytest logs. Restore logs or update references before closing
   package; material conclusions independently verifiable from existing PNG/
   JSON/summary/pytest logs.
2. Visual evidence coverage limit: only 360×1024 local reconstruction, no
   independent Browser Use/desktop-width capture; emoji substitution local
   only/labelled. Not blocking because no visible copy/layout change.
3. Expected post-deploy: previously issued tier-priced preview cards with
   pre-fix fingerprints may show one honest «Условия изменились…» refresh; no
   order/invoice and refreshed card confirms normally. Safe.

## Russian outcome

Причина исправлена правильно и без обходов: отпечаток подтверждения и
сохранённая сессия используют один и тот же разрешённый тариф, первый клик
по неизменённой карточке аватара с ценой проходит к счёту (участник) или
бесплатному запуску (владелец), реальные изменения условий по-прежнему
отклоняются без заказа и счёта. Тесты содержательные (база 5 падений/5
прохождений, кандидат 542 и 2049), существующие тесты не ослаблены.
Визуально 5 карточек 360×1024 проверены; единственное неблокирующее
замечание — отсутствующие в пакете два сырых лога, указанные в
SHA256SUMS/identity.json. Кандидат для записи — `19aa819fbb8a5c4c1ce1c1407b312105b28f368a`;
`86c03169…` — только evidence HEAD.
