# MR-COMPLETE-03 backend — reusable text connections

- Base: `41b7fba375d4974029d234d5df6d80d6633d4118` (MR-COMPLETE-01/02 candidate)
- Candidate: `1b0274c63` on `feat/mr-complete-03-backend`
  (implementation `00e139331`, evidence `4637df085`, test extension `1b0274c63`)
- Scope: `services/model_slots.py`, `web/api/routes.py`,
  `tests/test_model_connections.py`, generated `tests/fixtures/routes_contract.json`.

## Contract delivered

- `GET /api/model-routing` additionally returns
  `connections: [{id,name,provider,model,base_url,has_key,key_last4,in_use_by}]`.
- `POST /api/model-routing/connections` → `201` credential-free view.
- `PUT /api/model-routing/connections/{id}` → `200`; empty/absent `api_key`
  keeps the stored key.
- `DELETE /api/model-routing/connections/{id}` → `200`; referencing
  assignments are cleared to inherit; `affected_tasks` (and additive
  `affected_roles`) are sorted.
- `PUT /api/model-routing/tasks/{task_id}` and
  `PUT /api/model-routing/roles/{role_id}` (mode `own`) accept
  `connection:<id>` primary/reserve. Roles `answers`/`service` are stored in
  the same `models.text_task_routes` registry and prepended to the shared
  chain; `mode=inherit` unwinds them. Unknown/invalid ids → `422`.
- All endpoints use `requires_global_admin()`.

## Storage and masking

- Non-secret registry: `models.text_connections` (JSON list of
  `{id,name,base_url,model}`); one writer (routing endpoints).
- Secrets: existing protected `keys.*` setting category under
  `keys.text_connection_<id>_api_key`; no new secret store.
- No key is ever serialised by routing views; only `has_key`/`key_last4`.
- Generic `/api/config` explicitly excludes `models.text_connections` and
  `keys.text_connection_*`; generic config POST rejects both as unknown keys
  (single-writer path). Debug/config masks the `keys.*` rows by category.
- `resolve_task_text_profiles` resolves connection references to real
  `TextModelProfile` objects (own base_url/model/key, provider detection,
  identity-based dedup); failover order remains
  task primary → task reserve → inherited → shared chain.
- Delete is deterministic: metadata row and secret row are cleared, and
  every assignment with primary/reserve equal to the reference is removed.

## Tests

New file `tests/test_model_connections.py` (10 tests): CRUD, validation,
no-key connections, task primary/reserve resolution, role assignment/reset,
delete-clears-references/roles, idempotent update, API ACL, generic config
non-leak, unknown assignment 422, 404 delete.

Executed in the worktree with Python 3.12:

- `tests/test_model_connections.py` — 10 passed.
- `tests/test_model_task_routing.py`, `test_model_role_routing.py`,
  `test_model_routing_registry_coverage.py`,
  `test_model_routing_call_sites.py`, `test_webapp_api.py`,
  `test_routes_contract_barriers.py` — 263 passed.
- `tests/test_model_routing_render.py`, `test_model_routing_ui.py` — 9 passed.
- `python -m compileall services/model_slots.py web/api/routes.py
  tests/test_model_connections.py` — OK.
- `git diff --check` — OK.
- `python -m tests.routes_contract --check` — OK.

## Baseline issues (not caused by this change)

`tests/test_cfg03_param_audit.py` already fails at base HEAD
(`41b7fba375`), confirmed by stashing the candidate:

- `TestPins::test_counts_and_artifacts`: registry is 674, pin says 668
  (MR-COMPLETE-01/02 added catalog entries; baseline probe: 674 at HEAD).
- `TestConsumerCoverage::test_dynamic_consumer_paths_intact`: expects
  `f"models.{slug}_base_url"` in `services/llm_client.py`; absent at HEAD.
- `test_visible_dead_knobs_are_exactly_documented`.

Also baseline-stale: `tests/fixtures/routes_contract.json` was missing the
3 MR-COMPLETE-01/02 routes (`GET /model-routing`,
`PUT /model-routing/tasks/{task_id}`, `PUT /model-routing/roles/{role_id}`).
It was regenerated for the 3 new connection routes; the diff therefore also
records those 3 pre-existing routes (84 total vs 78).

## Residual / integration notes

- Roles endpoint remains `/roles/{role_id}` with `answers|service`; connection
  assignment for roles is stored in `models.text_task_routes` under the role
  id (additive response keys `affected_roles`).
- Catalog-based log/diagnostic secret enumeration does not know dynamic
  `keys.text_connection_*` names; the code never logs them and generic
  config/debug mask them, but a future explicit log of a key would not be
  redacted by the catalog literal list. A follow-up can extend
  `output_projection.known_secret_values` if desired.
- No push, deploy or SSH performed.
