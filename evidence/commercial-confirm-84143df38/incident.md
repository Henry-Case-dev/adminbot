# COMMERCIAL-PATH-LAW13-01 — production incident reconstruction (read-only)

Source: owner report 2026-12-12 ~17:56, main chat. Natural request
«бот, забань @ghostsofm3 навсегда» produced a preview, but confirm answered
«Условия предложения изменились…» and the vote never started.

Diagnosis used only read-only production data on VPS `192.255.209.205`
(`/var/www/admin_bot/local_database.db`, PG `chat_profiles`/`bot_settings`,
journal). No write, no DDL, no Telegram call, no main-chat setting change.

## Actual saved objects

`shop_checkout_sessions.session_id = 2f498b0af8684ec0a46ef00c50c16fea`

- initiator `user_id = 5885953495`, chat `-1002661910336`
- product `moderation`; proposal text `бан навсегда`
- typed intent: `capability=ban`, `indefinite=true`, `duration_seconds` absent,
  target `user_id=479167456`, `username=ghostsofm3`, display `🌄🏞🌌`
- `tier_id` was **not** stored (the preview selected the indefinite tier
  implicitly)
- state `cancelled`; revision `3`
- created `2026-12-12T05:55:45Z`, updated `05:57:12Z`, expires `06:11:06Z`
- stored preview fingerprint `2a8ca32f7c8f`
- stored preview: `free=true`, `price_xtr=0`, `effective_price_xtr=5000`,
  `base_price_xtr=5000`, `authorization=["admin_bypass"]`, `free_reason=""`
- old card text: «Предложение на голосование / Действие: запретить вход в чат /
  Участник: … / Стоимость: Бесплатно / Условия: оплата не списывалась…»
- buttons: «Подтвердить бесплатно», «Изменить действие», «Отмена»

`shop_panel_drafts.token = 0f8bf9c7`

- same `intake_session_id`, initiator, chat
- `stage=cancelled`, `revision=9` (created `05:55:42Z`, updated `05:57:12Z`).
  The high panel revision is the visible refresh loop: each stale confirm
  re-rendered the card in place.

## Effective chat tariff (PG, read-only)

`shop.moderation.actions.temp_ban.pricing_mode = "tiers"` for this chat.
Shared grid (`shop.products.moderation.tiers`, chat override):

| tier id | duration | price |
|---|---|---|
| `te6823e0c498e` | 1 h (3600 s) | 100 |
| `t8cf00e1138dc` | 6 h | 250 |
| `tc5a877e2f17f` | 1 d | 500 |
| `t20bc8a3281b3` | 7 d | 1000 |
| `tier-1-mxc11mkn` | indefinite | 5000 |

Product `default_duration_seconds = 3600`.

## Exact pre-fix recomputation

Reproduced against the deployed code `d9cb8afbd` with the same production
catalog and the stored intent (`repro_pre_fix.txt`):

- preview (correct `indefinite=True` offer):
  duration `0`, indefinite tier `tier-1-mxc11mkn`, base/effective `5000`,
  payable `0`, projected `None`, fingerprint **`2a8ca32f7c8f`** — exactly the
  stored fingerprint.
- confirm path in `_confirm_claimed` called `_offer(...)` **without**
  `indefinite`, so the same intent was re-priced as the default finite 1-hour
  tier:
  duration `3600`, tier `te6823e0c498e`, base/effective `100`, payable `0`,
  projected `3600`, fingerprint **`941653519696`**.

The price guard passed (`preview.price_xtr=0` and recomputed `price_xtr=0`);
the authorization guard passed (`["admin_bypass"]` both times). The refusal
therefore came from the fingerprint branch (`reason=preview_changed`), not
from a tariff guess.

`refresh_preview()` rebuilds from the same typed intent with
`indefinite=True`, so it regenerates the identical card and fingerprint
`2a8ca32f7c8f`; the next confirm re-prices finite again and fails again. This
is the endless «Проверьте обновлённую карточку» loop. The owner pressed the
button himself: the panel/intake session belongs to the initiator, and the
observed message is the fingerprint-refresh text, not the foreign-order text.

## Root cause

`services/shop_moderation_intake.py::_confirm_claimed()` lost the canonical
`indefinite` term when re-evaluating the offer. `preview_fingerprint()` also
hashed ticking `active_restriction_seconds` / `projected_restriction_seconds`
and did not canonicalize indefinite aliases, so the hash could not be stable
across preview/refresh/confirm.

## Fix

- confirm passes the stored `indefinite` flag (and `duration=None`) to
  `_offer`, `start_purchase`, and the fingerprint; `start_purchase` /
  `freeze_quote` accept and forward `indefinite`.
- fingerprint canonicalizes `ban`/`temp_ban`/`permanent_ban`, `None`/`0`/
  absent duration, includes stable `offer_indefinite` + `offer_tier_id`, and
  replaces raw ticking seconds with the material restriction state.
- real price/authorization/conflict/tier changes still change the hash;
  unchanged time passage does not.
- foreign confirms return a distinct ownership message; the initiator's card
  is not damaged.
- canonical human card/buttons per owner §5/§6.
