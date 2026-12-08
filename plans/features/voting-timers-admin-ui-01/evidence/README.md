# VOTING-TIMERS-ADMIN-UI-01 — evidence

Original feature base: deployed `ec2dcffdeae06fab8c015a013b3a6d99c05b88c1`
(2.58.329); this bundle was re-run on the integration with
`62c287db27a079c7e395216ae54d027ecd958022` (2.58.331 no-quorum/rights).
Exact integration candidate/tree are recorded in the Builder handoff.

Scope: web-admin shop/moderation workspace (timers editor, active polls,
decision history).

## Files of record

- `web/api/shop.py` — read/write/preview timers, active votes, history.
  Reuses `services.shop_votes` canonical contract
  (`validate_timers_config`, `timer_settings_view`, `preview_timers_view`,
  `resolve_vote_timer*`), `_write_scope_items`, `_require_shop_edit`, the
  ledger/refund helpers and `chat_params`.
- `services/shop_votes.py` — `resolve_vote_timer_detail` (single resolver
  source for preview), `open_all`, `admin_history_page` (paginated filters).
- `web/app.js`, `web/index.html`, `web/static/app.css` — timers editor,
  active-polls tab, decision-history tab; removed the old quorum/seconds
  voting controls.
- `tests/test_shop_web.py`, `tests/test_shop_vote_timers_contract.py`,
  `tests/js/shop_ui_test.js`, `tests/js/shop_chat_config_web_test.js`,
  `tests/fixtures/shop_routes_contract.json`.

## Commands and actual results

```
# integration rerun (2.58.331 parent, after hiding dead controls):
.venv/Scripts/python.exe -m pytest -q tests/test_shop_web.py
# 61 passed
.venv/Scripts/python.exe -m pytest -q tests/test_shop_vote_timers_contract.py \
  tests/test_voting_engine_contract.py tests/test_shop_vote_store.py
# 54 passed (20 + 27 + 7)
.venv/Scripts/python.exe -m pytest -q tests/test_param_catalog.py
# 43 passed (includes the hidden/legacy-read regression)
.venv/Scripts/python.exe -m pytest -q tests/test_webapp_api.py
# 173 passed (GET/params-meta hide, POST + DELETE reject hidden vote knobs)

# hotfix-touched regression slice:
# moderation_intake 72; vote_effects 10; lifecycle_adaptive 31;
# pin_gate+vote_policy 36; ui_backend 32 => 181 passed

.venv/Scripts/python.exe -m tests.routes_contract --check
# CHECK OK for routes.py and web/api/shop.py

node tests/js/shop_chat_config_web_test.js   # SHOP-CHAT-CONFIG-WEB-OK
node tests/js/shop_ui_test.js                # SHOP-UI-OK

.venv/Scripts/python.exe tools/ui_voting_timers_admin_e2e.py
# UI-E2E PASS | failures=0 (config stub 686→682 items: hidden knobs gone)
```

## Generic-admin decisions

- `shop.votes.quorum`, `shop.votes.adaptive_quorum` and `shop.votes.timers`
  are `hidden=True`: absent from `GET /api/config`, rejected by
  `POST /api/config` and `DELETE /api/config/chat/{key}`; the structured
  timers editor still writes `shop.votes.timers` through its own endpoint.
- `shop.votes.poll_seconds` is hidden too: new votes resolve their timer via
  `resolve_vote_timer`, so this is a legacy-fallback value only; it remains in
  the registry so old frozen rows stay readable.
- `shop.votes.microgroup_owner_confirmation` stays visible: §6 direct owner
  confirmation in microchats is still an active code path.
- `shop.votes.session_ttl_seconds` stays visible: it is the checkout
  confirmation window, not a vote condition.
- Generic config item count drops 686→682 in the Playwright stub, which
  confirms the four hidden rows disappear from the admin surface.
- Votes/history payment fallback now renders `Нет данных` instead of raw
  `unknown`; the duplicated timers API note is not shown on load, and the
  Votes tab keeps a single static explanatory note (the server note is used
  only as an error fallback).

## Playwright matrix (rendered real `web/` with API stubs)

`playwright-ui.json` plus `shots/` for:

- desktop 1440×900, 1280×800, narrow 1024×768;
- mobile portrait 390×844 and 320×700, landscape 844×390.

Each viewport exercised: open admin → timers → add/remove range, edit
bound + unit + voting timer, indefinite rule, local validation (kept input,
error next to row), preview through the server endpoint, save, reload and
re-open, scope switch with dirty draft (stay/discard), active polls tab,
history search/expand/filter, horizontal-overflow and clipped-control
probes. Screenshots: `shots/<viewport>-{timers,editor,oneoff,savebar,preview,votes,history}.png`.

## Honest gaps

- Playwright runs against a local HTTP server and stubbed `/api/*` (the repo
  convention for UI contract probes). The server contract itself is covered
  by the Python tests above; no live Telegram/browser-admin session was used.
- The shop-admin workspace no longer renders `settings.voting` or any
  quorum/threshold control, and its save payload contains only timers. The
  generic catalog keeps the frozen legacy rows read-only for completion but
  hides them from the admin editor; direct legacy completion can still read
  the stored values.
- No deployment, SSH, Telegram or Stars action was performed.
