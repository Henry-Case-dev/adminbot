# COMMERCIAL-PATH-LAW13-01 — moderation confirm regression fix

Candidate: `84143df38c6ba4c96a03ee0d7e868f97c6f11b91`
Base: deployed `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (2.58.345)

## Root cause (production data, read-only)

The saved session `2f498b0af8684ec0a46ef00c50c16fea` (initiator 5885953495,
main chat, target @ghostsofm3) stored an explicit indefinite ban: typed
`indefinite=true`, no `duration_seconds`, no `tier_id`, preview fingerprint
`2a8ca32f7c8f`.

`_confirm_claimed` re-evaluated the offer without the `indefinite` flag, so the
same intent fell back to the default finite 1-hour tier
(`te6823e0c498e`, 100 XTR, offer_duration 3600, projected 3600). Its
fingerprint was `941653519696`. Payable price and authorization were unchanged
(`0`, `admin_bypass`), so the price guard passed and the fingerprint guard
refused with `preview_changed`. `refresh_preview` rebuilt the correct
indefinite card with the same old fingerprint, and the next confirm failed
again — the endless «Проверьте обновлённую карточку» loop. The initiator
pressed the button (session/panel ownership; observed text is the refresh
text, not the foreign-order text). Exact reconstruction: `incident.md`,
`repro_pre_fix.txt`, `incident_session_and_draft.json`,
`prod_shop_config.json`.

## Fix

- `shop_moderation_intake`: confirm passes the stored indefinite term to
  `_offer`; fingerprint canonicalizes aliases/None/0, includes stable
  indefinite/tier facts, and drops ticking raw restriction seconds while
  retaining real price/authorization/conflict/tier changes; foreign confirm is
  a distinct ownership answer.
- `shop_service` / `shop_orders`: `start_purchase`/`freeze_quote` accept and
  forward `indefinite`, including quote-resume comparison.
- `shop_moderation_intent`: canonical human action names, natural terms,
  username-preferred card target; poll text remains ping-free.
- `shop_panel` / `shop_votes`: canonical card («Забанить @user бессрочно?»,
  «Бесплатно. Решает голосование.», «500 ⭐. При отклонении голосования —
  возврат.»), «Запустить голосование»/«Оплатить N ⭐», one «Изменить» chooser.

## Verification

- New focused tests: 10 passed.
- Focused batch: 166 passed.
- Broad commercial/moderation: 1940 passed, 1 pre-existing failure (verified
  failing at base; unrelated fake-bot limitation).
- Deterministic virtual stand: 3 passed.
- Real-LLM virtual stand: PASS, 45 checks (run
  `vtsim-20261212T071814Z-virtual-semantic-stand-f81fbc`).

See `tests.md`, `virtual_e2e.md`, `broad_suite.log`, `live-real-llm/`.
