# r5 source dependencies

Complete per-file commit hashes are in `source-manifest.json`.

## Request / effect path

- `gateway_cli.py::main` → `GatewayClient.request` (`--request-id`).
- `browser_gateway.py::BrowserGatewayService.dispatch_async` → shared
  `_op_lock` → `_dispatch_op` → `BrowserRuntime.execute`.
- `BrowserRuntime.execute` → `_send` / `_click` / `_vote` / `_retract` /
  `_scenario` / `_cleanup`.
- `_send` → `BrowserRunner.send_text` / `reply_to` / `send_photo` /
  `send_album` (`browser.py`).
- `_scenario` → `browser_guards.assert_scenario_allowed` →
  `runner.run_scenario_spec` (`runner.py`), driving the same `BrowserRunner`
  primitives under one non-resumable scenario reservation.

## Ledger validation / compatibility

- `BrowserReplayStore._load` validates the entire file before availability:
  - missing file = fresh store;
  - v2 requires `version == 2` and a `requests` mapping;
  - every key non-empty, every value a record;
  - `_normalize_v2_record` requires a valid `state` (`reserved`/`completed`),
    non-empty `signature`, non-empty `fingerprint`, `op`, valid `parts` when
    present, and state-specific `response`/`reservation`;
  - one invalid used id sets `available=False` and preserves the file; no
    effect is allowed and the ledger is never overwritten;
  - the exact 31df v2 text/reply shape (no `parts` field, reservation kind
    `text`) is normalized to an empty per-part binding. Explicit null/invalid
    `parts` is corruption. Media without parts stays unbound (never invented).
  - the permitted legacy top-level `completed`/`pending` shape is validated and
    retained; its records have no payload binding and are not replayed.
- `request_binding` / `verify_media_parts` bind per-artifact SHA-256/size and
  check every available part; disposed files are allowed on replay.
- `shared_service_lock` serializes in-process services per (loop, store);
  `ProcessLock` remains the cross-process owner; `ScenarioLock` is scenario
  TTL ownership, not a second idempotency ledger.

## Actual adapter reply target

`telegram_web.MESSAGE_EXTRACTION_JS` → `parse_dom_messages` normalizes
`replyTo`; `BrowserRunner._record` preserves it in `MessageRecord.raw`;
`reconcile_text_send` requires it for a pending reply and rejects
wrong/non-reply/ambiguous candidates.

## Session / viewer

- `BrowserSession.refresh_telegram_tabs` / `reconcile_telegram_tabs` rebind
  `_page` and adapter to a live survivor without closing owner tabs.
- `BrowserRuntime.ensure_session` rebinds before closing a persistent context.
- `live_viewer._owned_browser_identity` requires the launched child's
  listening socket plus `Browser.getBrowserCommandLine` naming the exact
  profile/port; stale markers or foreign listeners are refused before
  `/json/list`/`/json/new`.
