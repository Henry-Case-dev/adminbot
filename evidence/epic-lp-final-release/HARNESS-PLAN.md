# Candidate-bound harness plan for final visual / virtual acceptance

Candidate: `265d49c0bafb78a5fa3065f93a3d5523807225b5`
Tree: `82a8abd84f35b6842db463fac5a801eac6bc70c8`
This plan is for the **independent executor**. It is not acceptance and was
not fully executed by the Builder.

`harness/check_candidate.py` must pass (exact SHA/TREE, clean checkout) before
any run. Every artifact must record candidate SHA/tree, time, base URL or run
root, and the exact request → response → order/DB state.

## 1. Real-backend web / Mini App render

Do **not** use `evidence/shop-visual-admin-tma/harness/render_shop.py` as the
only proof: it stubs `/api/*`. It may only be used to compare layout, never for
copy/price/ACL/order behavior.

Preferred: start the real application with an isolated PG + SQLite:

1. Isolated database + Telegram/Stars test boundary (no production writes,
   no real Stars, synthetic users/chats). Real `web.app.create_app` with a real
   `services.config_cache.ConfigCache`; real `ShopPaymentService`,
   `ShopModerationIntake`, `OrderService`, `ShopCatalog`, SQLite shop/vote
   stores, real `web.api.shop` / `web.api.shop_votes` routers.
2. Serve the real `web/index.html`, `/app.js`, `/static` (the app does this).
3. `harness/smoke_render.py --base-url ... --init-data ... --chat-id ...
   --out ...` sets the Mini App storage keys, opens desktop 1280×900 and
   mobile 390×844, captures screenshots, console/page errors and failed
   requests, and refuses a non-candidate checkout.
4. Extend the smoke script (or the executor's Playwright suite) to the full
   matrix below; capture network bodies, actual order rows and DB state.

Fallback when PG is unavailable: mount the **real** shop routers and real shop
services in a minimal FastAPI app (the test stack's `_stack` builds the real
`ShopPaymentService`/intake/catalog/orders; only Telegram Stars, grants, queue,
access and clock are simulated external boundaries). A minimal `/api/config` /
`/api/access/*` shell shim is permitted **only** for page boot and must be
labeled in the report; it must not supply prices, availability, ACL, orders or
payment status. Do not reuse the `_Cache` stub for shop responses.

### Required matrix

- Owner-free fixed/tiered (personality, task, avatar, generation): exactly one
  «Бесплатно», no public price/«Для вас»/«привилегия владельца»; action CTA;
  one price/one note; reopen/reload.
- Owner-free moderation/personality vote: no Stars/оплата/возврат/«Бесплатный
  запуск»; CTA «Начать голосование»; real confirm; notice starts the vote.
- Member paid fixed/tier: public price, CTA with exact amount, invoice path
  without real spend, paid no-debit copy on failure.
- Free intake transport/unavailable before preview: neutral free copy; paid
  keeps «Звёзды не списаны».
- Stale fingerprint/edit: real preview → material change → old confirm creates
  no order/invoice; fresh preview names the change; legacy no-fingerprint path.
- Panel continuation/target provenance: plain text without reply continues the
  open draft through L1; target edit; stale callback after target reject.
- Personality: paid Core lineage, finite expiry, cancel/clear truthfulness.
- Agentic/calendar/media/timers: task event/plan cards, accepted-charge replay
  guard, media-kind filter copy, stale vote-timer preview discard.
- Admin/Mini App: buyer/initiator labels, honest emergency-stop state,
  responsive 1280/390, no horizontal scroll.

## 2. Virtual populated-chat run

`harness/run_virtual_acceptance.sh [out]` binds the candidate, sets
`ADMINBOT_VIRTUAL_SIM_ROOT=<out>/runs`, runs the virtual populated/state/vote,
semantic-stand and viewer tests, and keeps the run log. Only Telegram is
virtual; product handlers/stores/votes/effects/shop services stay real.
Extend with owner-free/personality/agentic/media/timers scenarios as needed;
keep expected vs observed state explicit and include failures, not only retries.

## 3. Evidence to return

- Candidate SHA/tree + clean check output.
- Screenshots + `run.json` for each size/scenario, network bodies, page errors.
- Order/DB rows and ledger/vote/effect state for each accepted effect.
- Virtual run root + `events.jsonl`/summary + viewer render.
- PASS/FAIL per scenario; exact gaps and any shell-shim disclosure.

## Known limitations

- The Builder did not run the rendered/virtual acceptance; only unit/JS/broad
  suites and the harness scripts are prepared.
- Owner-free R7 code is included; the final visual matrix still needs the
  independent executor.
