# r8 source dependencies

Complete per-file commit hashes are in `source-manifest.json`.

## Cleanup original-request identity

- Actual producer `BrowserRuntime._cleanup` receives the validated original
  request (`last` or `ids`, `full_wipe`), resolves the owned message ids for
  `last`, then reserves:
  - resolved effect data: `ids`, `last`, `full_wipe`;
  - formal original request provenance: `request_args` (the exact args passed
    to the producer).
- `_valid_reservation` validates the cleanup contract and `request_args`
  (exactly one of `last`/`ids`; optional boolean `full_wipe`).
- `_reservation_signature_matches` uses `request_args` when present. For legacy
  b88 records without it, it tries both legitimate original forms (`ids` and
  `last`, with/without `full_wipe`), each still required to match the stored
  signature. It never selects resolved ids and drops the original `last` form.
- A different `last`/`ids` request remains a signature mismatch; malformed
  provenance is fail-closed and raw bytes are preserved.

## Prior retained contracts

- Reply reservation exact target + signature/reservation agreement.
- Media upload ownership: inputs preserved on pre-effect reservation failure,
  released only after durable completion; unknown/non-durable keeps them.
- Strict v2 ledger, legacy v1/v2 null bindings `legacy_unbound`, per-artifact
  media binding, actual DOM `replyTo`, survivor-first session, current-child
  CDP ownership.

## Request / effect path

`gateway_cli.py` → `gateway_client.py` → `BrowserGatewayService.dispatch_async`
→ shared `_op_lock` → `_dispatch_op` → `BrowserRuntime.execute` → op handler.
Scenario: `_scenario` → `browser_guards.assert_scenario_allowed` →
`runner.run_scenario_spec` under one non-resumable reservation.

## Locking

`gateway.py::ProcessLock` (cross-process), `ScenarioLock` (scenario TTL), and
`browser_gateway.py::shared_service_lock` (in-process per-store/loop).
