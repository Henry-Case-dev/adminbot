# Source dependencies for the corrected candidate

Complete file hashes are in `source-manifest.json`. The boundary below is the
full call graph used by the corrected idempotency/effect contract; partial
review of only `browser_gateway.py` is not sufficient.

## Request / effect path

- `tools/telegram_e2e/gateway_cli.py::main` → `GatewayClient.request` with an
  optional stable `--request-id`.
- `tools/telegram_e2e/gateway_client.py::GatewayClient.request` → framed
  `Request` (`protocol.py`).
- `tools/telegram_e2e/browser_gateway.py::BrowserGatewayService.dispatch_async`
  → shared `_op_lock` → `_dispatch_op` → `BrowserRuntime.execute`.
- `BrowserRuntime.execute` → `_send` / `_click` / `_vote` / `_retract` /
  `_scenario` / `_cleanup`.
- `BrowserRuntime._send` → `BrowserRunner.send_text` / `reply_to` /
  `send_photo` / `send_album` (`browser.py`).
- `BrowserRuntime._scenario` → `browser_guards.assert_scenario_allowed` →
  `runner.run_scenario_spec` (`runner.py`), which drives the same
  `BrowserRunner` primitives. The scenario owns one durable reservation, so
  nested sends/clicks/votes cannot be rerun after an unknown outcome.

## Durable ledger

- `browser_gateway.py::BrowserReplayStore` — versioned `requests` records with
  `state`, `signature`, `fingerprint`, per-media `parts`, `reservation`,
  `response`.
- `browser_gateway.py::replay_store_for` — one store per resolved path per
  process; a corrupt/unreadable/partial/unknown-schema file sets
  `available=False`, preserves the file and blocks every mutating effect.
- `browser_gateway.py::shared_service_lock` — one op lock per (loop, store)
  so two in-process services sharing a ledger cannot execute once each.
- `browser_gateway.py::request_binding` / `verify_media_parts` — verified
  per-artifact content identity; missing staged parts are allowed on replay,
  changed available parts are rejected.

## Locking / ownership

- `tools/telegram_e2e/gateway.py::ProcessLock` — cross-process single runner
  owner; `serve`/`check` acquire it.
- `tools/telegram_e2e/gateway.py::ScenarioLock` — TTL scenario ownership used
  by `BrowserGatewayService`; it is not a second idempotency ledger.
- `tools/telegram_e2e/browser_gateway.py::shared_service_lock` — in-process
  service serialization for a shared ledger.
- `tools/telegram_e2e/live_viewer.py` — viewer owns only the Chromium it
  launched; live profile owner (`SingletonLock`) is refused before runtime
  files are removed; fixed-port ownership requires the current child's
  listening socket, never a stale marker.

## Actual DOM reply target

- `tools/telegram_e2e/telegram_web.py::MESSAGE_EXTRACTION_JS` extracts
  `replyTo`; `parse_dom_messages` normalizes it.
- `tools/telegram_e2e/browser.py::BrowserRunner._record` preserves the
  normalized `replyTo` in `MessageRecord.raw`.
- `browser_gateway.py::reconcile_text_send` requires the reply target for a
  pending reply, excludes claimed messages, and rejects competing pending
  same-text sends.

## Session lifecycle

- `BrowserSession.refresh_telegram_tabs` / `reconcile_telegram_tabs`
  (`browser.py`) rebind `_page` and the adapter to a live survivor without
  closing owner tabs.
- `BrowserRuntime.ensure_session` refreshes/rebinds **before** closing a
  persistent context, so a closed working page cannot destroy a live survivor.

## Scenario / nested effects

- `BrowserRuntime._scenario` reserves one non-resumable scenario effect before
  `run_scenario_spec`; any post-boundary exception marks the effect unknown.
- A retry sees the reservation and returns `unknown_effect` without invoking
  `run_scenario_spec` again. This covers nested sends/clicks/votes.
