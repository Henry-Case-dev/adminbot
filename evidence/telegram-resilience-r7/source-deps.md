# r7 source dependencies

Complete per-file commit hashes are in `source-manifest.json`.

## Reply reservation binding

- Actual producer: `BrowserRuntime._send(..., reply=True)` stores a reservation
  with `op:"send"`, `reply:true`, exact `message_id` target and baseline.
- `_valid_reservation` requires a reply target when `reply` is true and for
  `REPLY`.
- `_reservation_signature_matches` reconstructs the producer request from the
  reservation (op/kind/text/media/target/options/defaults) and requires the
  stored signature to agree. A missing or changed well-typed target therefore
  makes the ledger unavailable before effect.
- `_resolve_pending_text_send` requires a boolean reply flag and exact target
  for a reply; it never defaults target to None or reconciles an ordinary
  same-text message.
- `BrowserRunner._record` preserves the actual DOM `replyTo`; recovery checks
  own canonical message and claimed/competing ids.

## Media upload lifecycle

- `_send` photo/album resolves staged paths, reserves before effect, and records
  the paths in `_uploads_by_request[request_id]` only after the reservation
  succeeds.
- A pre-effect `BrowserReservationError` therefore preserves every input.
- `settle_request(request_id)` is called by the service only when
  `BrowserReplayStore.complete` durably succeeds; it releases the staged files.
- Unknown/post-effect or non-durable completion keeps the inputs; managed
  `prune_artifacts` remains the eventual cleanup. Direct no-id sends keep the
  existing immediate cleanup.

## General request / effect path

- `gateway_cli.py` → `gateway_client.py` → `BrowserGatewayService.dispatch_async`
  → shared `_op_lock` → `_dispatch_op` → `BrowserRuntime.execute`.
- `execute` → `_send` / `_click` / `_vote` / `_retract` / `_scenario` /
  `_cleanup`.
- `_scenario` → `browser_guards.assert_scenario_allowed` →
  `runner.run_scenario_spec` under one non-resumable scenario reservation.

## Locking

- `gateway.py::ProcessLock` — cross-process runner owner.
- `gateway.py::ScenarioLock` — scenario TTL ownership.
- `browser_gateway.py::shared_service_lock` — in-process per-store/loop lock.

## Prior invariants retained

- Strict v2 ledger validation; legacy v1/v2 null bindings are
  `legacy_unbound`, never replayed.
- Per-artifact SHA-256/size media binding; disposed files allowed, changed
  available parts rejected.
- Actual adapter `replyTo`; survivor-first `ensure_session`; current-child
  CDP ownership; per-part album checks.
