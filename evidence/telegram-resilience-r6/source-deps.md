# r6 source dependencies

Complete per-file commit hashes are in `source-manifest.json`.

## Ledger load / state transitions

- `BrowserReplayStore._load` validates the whole file before availability.
- `_normalize_v2_record`:
  - strict v2: valid state, non-empty signature/fingerprint/op, valid parts,
    state-specific response/reservation;
  - op-specific `_valid_reservation` for send/reply text/photo/album and
    click/vote/retract/cleanup/scenario; text requires text/reply/target and a
    non-negative baseline;
  - legacy v1 records and the already-persisted v2 null-binding shape become
    explicit `binding:"legacy_unbound"` (available, unknown/no repeat);
  - 31df text/reply without `parts` becomes a no-attachment binding only when
    no attachment-shaped `path`/`paths` field exists; otherwise unbound.
- One corrupt v2 record makes the ledger unavailable; the file is preserved and
  no effect runs. Valid new records remain usable when only legacy-unbound
  records are present.

## Request / effect path

- `gateway_cli.py::main` → `GatewayClient.request` (`--request-id`).
- `browser_gateway.py::BrowserGatewayService.dispatch_async` → shared
  `_op_lock` → `_dispatch_op` → `BrowserRuntime.execute`.
- `execute` → `_send` / `_click` / `_vote` / `_retract` / `_scenario` /
  `_cleanup`.
- `_send` → `BrowserRunner.send_text` / `reply_to` / `send_photo` /
  `send_album` (`browser.py`).
- `_scenario` → `browser_guards.assert_scenario_allowed` →
  `runner.run_scenario_spec` (`runner.py`) under one non-resumable scenario
  reservation.

## Locking

- `gateway.py::ProcessLock` — cross-process single runner owner.
- `gateway.py::ScenarioLock` — scenario TTL ownership.
- `browser_gateway.py::shared_service_lock` — in-process service serialization
  per (loop, store).

## Media / reply / session / viewer

- `request_binding` / `verify_media_parts` — per-artifact SHA-256/size; every
  available part is checked.
- `telegram_web` `replyTo` → `browser.BrowserRunner._record` →
  `reconcile_text_send`.
- `BrowserSession.refresh_telegram_tabs` / `BrowserRuntime.ensure_session` —
  survivor-first rebind without closing owner tabs.
- `live_viewer._owned_browser_identity` — current child socket plus real
  `Browser.getBrowserCommandLine` profile/port identity.
