# VOTING-TIMERS-ADMIN-UI-01 — evidence

Base: deployed `ec2dcffdeae06fab8c015a013b3a6d99c05b88c1` (2.58.329).
Exact candidate/tree are recorded in the Builder handoff; this folder is the
candidate's retained evidence bundle.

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
.venv/Scripts/python.exe -m pytest -q \
  tests/test_shop_web.py tests/test_shop_vote_timers_contract.py \
  tests/test_voting_engine_contract.py tests/test_shop_vote_store.py \
  tests/test_param_catalog.py
# 156 passed

# wider voting/shop regression slice run on this candidate:
# adaptive/lifecycle/policy 117 passed
# handlers/effects/composition/identity/periodic/pin 60 passed
# delivery/contention/store/timers 47 passed
# web/panel/ui-backend/chat-config-core/intake/participation 269 passed

.venv/Scripts/python.exe -m tests.routes_contract --check
# CHECK OK for routes.py and web/api/shop.py

node tests/js/shop_chat_config_web_test.js   # SHOP-CHAT-CONFIG-WEB-OK
node tests/js/shop_ui_test.js                # SHOP-UI-OK
node tests/js/app_methods_dup_keys_guard_test.js
# METHODS-DUP-KEYS-OK (existing dead duplicate warning only)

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
- `settings.voting` (poll_seconds/quorum/session_ttl) is not rendered by this
  workspace any more. The legacy server endpoint still exists in this base;
  the engine hotfix owns removing its obsolete fields from the catalog.
- No deployment, SSH, Telegram or Stars action was performed.
