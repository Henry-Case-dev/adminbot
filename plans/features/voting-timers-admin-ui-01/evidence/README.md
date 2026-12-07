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
# integration rerun (2.58.331 parent):
.venv/Scripts/python.exe -m pytest -q tests/test_shop_web.py
# 61 passed
.venv/Scripts/python.exe -m pytest -q tests/test_shop_vote_timers_contract.py
# 20 passed
.venv/Scripts/python.exe -m pytest -q tests/test_voting_engine_contract.py
# 27 passed
.venv/Scripts/python.exe -m pytest -q tests/test_shop_vote_store.py
# 7 passed
.venv/Scripts/python.exe -m pytest -q tests/test_param_catalog.py
# 41 passed (split into 5 quick class groups; same 41 tests)
# core target total: 156 passed

# hotfix-touched regression slice:
# moderation_intake 72; vote_effects 10; lifecycle_adaptive 31;
# pin_gate+vote_policy 36; ui_backend 32 => 181 passed

.venv/Scripts/python.exe -m tests.routes_contract --check
# CHECK OK for routes.py and web/api/shop.py

node tests/js/shop_chat_config_web_test.js   # SHOP-CHAT-CONFIG-WEB-OK
node tests/js/shop_ui_test.js                # SHOP-UI-OK

.venv/Scripts/python.exe tools/ui_voting_timers_admin_e2e.py
# UI-E2E PASS | failures=0
```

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
  generic `limits` catalog still lists the frozen legacy
  `shop.votes.quorum`/`adaptive_quorum` entries; removing those catalog rows
  (without touching legacy stored vote values) is residual engine work, not
  part of this UI integration.
- No deployment, SSH, Telegram or Stars action was performed.
