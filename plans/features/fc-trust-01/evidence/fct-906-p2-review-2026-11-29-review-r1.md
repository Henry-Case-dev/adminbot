# FCT-906 P2 — independent review R1

- Candidate: `e191d7f3183c893419f42f450dd35d4d04e79869`
- Base: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`
- Verdict: `APPROVED_FOR_RELEASE_PREPARATION`
- Scope: effective `/api/config` metadata/runtime parity for factcheck budget fields; no deployment performed.

## Source and caller trace

Inspected the exact candidate diff and its callers:

- `web/api/routes.py::get_config` resolves `await budget_gate.resolve_budgets(chat_id)` and passes the resulting effective boolean to `param_catalog.effective_meta` for every serialized item.
- `services/budget_gate.py::resolve_budgets` is the established single master resolver with chat → global → default semantics, including last-known behavior.
- `services/factcheck_planner.py::_limits_from_values` independently confirms runtime semantics: seven budget fields become `None` when `enabled=False`; `page_size` and `claim_portion` remain populated.
- `services/param_catalog.py::effective_meta` copies metadata before applying the OFF overlay, so the static catalog is not mutated and ON calls remain active.
- `web/app.js` already consumes `item.eff.status`, `reason_inactive`, and `units`; `inactive` maps to the existing `не применяется` badge and reason note. No wire-shape change.

The candidate changes only `services/param_catalog.py`, `web/api/routes.py`, and the focused test file. No DDL, flag, prompt, runtime planner, or unrelated caller changes.

## Independent evidence

Commands run in the Builder worktree at the exact candidate:

```text
py -m pytest tests/test_ur_ui_effective_config.py -q
38 passed, 3 warnings, exit 0

py -m pytest tests/test_factcheck_resources.py tests/test_fc_trust_retrieval.py -q
90 passed, 2 warnings, exit 0
```

Warnings are pre-existing pytest configuration warnings (`timeout`, `timeout_method`) and Starlette/httpx deprecation; no test failure.

Independently inspected assertions cover:

- all seven budget keys OFF → `inactive`, empty consumer, exact clear reason;
- all seven ON → `active` and empty inactive reason;
- `page_size` and `claim_portion` stay active while OFF;
- direct `effective_meta(key, budgets_enabled=False/True)` negative boundary, proving static active metadata cannot bypass the OFF overlay;
- existing planner/runtime resource tests pass unchanged.

The UI consumer was checked directly in `web/app.js`: the existing `eff` fields are sufficient and the new `inactive` state follows an existing branch.

## Per-chat limitation

The focused API fixture cannot authorize an arbitrary chat ID, so the green API test exercises the route with global scope while the resolver seam is controlled. The route source independently passes the actual `chat_id` into the same resolver, and existing budget-gate tests cover chat/global priority. No real production or deployed per-chat request was performed; this is a stated evidence limitation, not a deployment claim.

## Review result

No blocking correctness, scope, security, persistence, wire-compatibility, or runtime-parity defect found. Candidate is approved for release preparation only. Deployment/effective production state remains unverified and was not attempted.
