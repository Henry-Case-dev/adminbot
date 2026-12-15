# Root causes and fixes — SYS-CHECKUP-TOOLS-CONTINUATION-01

## 1. Access-scope alignment errors

- `services/runtime_probes.py` had `READ_SCOPES` including `repo`, while the
  tool argument set `REQUEST_SCOPES` and `services/tool_schemas.py` schema enum
  contained only `current_chat|host|instance`. Catalog entries for
  `deploy.identity`/`deploy.traceback` advertise `read_scope: repo`, so a model
  copying the catalog value got `invalid_scope` from `_inspect_runtime`.
- `DiagnosticCollector._validate_scope` also rejected `host` for
  `instance`-scoped public probes (`scope_mismatch`) even though both are
  public technical boundaries.
- Fix: one authoritative `allowed_request_scopes(spec)` in `runtime_probes`;
  `REQUEST_SCOPES` includes `repo`; schema enum, catalog `scope_values` and
  `request_scopes` per probe, `_inspect_runtime`, and collector validation all
  derive from it. Chat-scoped probes still accept only `current_chat`; unknown
  scopes still produce `permission_denied/invalid_scope`; policy denial remains
  before execution.

## 2. Argument schema mismatch

- The executor accepted flattened per-probe arguments at top level (legacy
  L1/adaptive contract) and flat `since|until|last_seconds`, while the model
  schema declared only control fields + nested `arguments` under
  `additionalProperties: false`. Strict providers/validators and the catalog
  therefore disagreed about the same call shape.
- Fix: `TOOL_INSPECT_RUNTIME` derives flattened argument properties from the
  registered probe schemas (same registry as the catalog/executor), plus flat
  time aliases; denied keys (`path`, `sql`, `chat_id`, ...) remain absent and
  are rejected by the typed probe validator. `read_source_code` schema fields
  (`target`, `query`, `search_terms`, `repo`, `path`, `ref`, `url`, `cursor`,
  line range, follow, language) and `operation` requirement are preserved.
  Capability maps (`direct_capabilities`, `diagnostic_policy`) and checkup tool
  schema selection remain aligned.

## 3. Diagnostic catalog mismatch

- `probe_catalog()` returned probes with `read_scope` but no per-probe
  `request_scopes`/top-level `scope_values` contract, and `_inspect_runtime`
  overflow handling popped probes from the tail and could return an empty
  `probes: []` with `output_budget_exceeded`, losing access to the catalog.
- Fix: catalog publishes `scope_values` and per-probe `request_scopes` from the
  same helper; `_inspect_runtime` pages the catalog using the existing signed
  cursor codec from `diagnostic_collector` (`encode_cursor`/`decode_cursor`,
  TTL, HMAC), returning partial probes + `page` metadata + `next_cursor` and
  preserving every registered probe across pages. Errors/stale cursors remain
  typed (`unknown_cursor`/`stale_cursor`) without executing probes.

## 4. Empty result when output budget is exceeded

Multiple causes in the existing pipeline produced an empty envelope:

1. `ToolRouter._inspect_runtime` carried a final guard that replaced **any**
   serialized page longer than `limits.max_output_chars` with a skeleton
   (`sources: []`, `not_checked: ["output_budget_exceeded"]`), discarding the
   collector's `page`, `next_cursor` and `probe_next_cursor`.
2. `DiagnosticCollector._page` rendered at exactly `max_output_chars` and
   added `next_cursor`/`probe_next_cursor` afterwards, pushing near-limit pages
   over the limit.
3. `evidence_bundle.render_page` fallback could keep huge
   `omitted_source_ids`/`coverage.parts` bookkeeping and replace all sources
   with an empty envelope instead of retaining a usable compact source and
   continuation offset.
- Fix: renderer drops verbose omitted-id bookkeeping before trimming sources,
  keeps a compact/useful source when it fits, emits `page.next_offset` and
  guarantees bounded output; collector iterates the render window with the
  actual cursor bytes included so the complete envelope fits the budget;
  `_inspect_runtime` compacts optional bulk (`facts`, claims, repeated coverage
  parts, nonessential metadata) while preserving source metadata + page +
  cursors, never replacing a usable partial page with an empty result.
  `inspect_runtime` also marks truncated/cursor-bearing pages as partial in the
  tool-result signal.

## 5. Investigation continuation

- `tool_loop._research_gaps` truncated opaque continuation tokens with
  `_safe_code` (64 chars), breaking signed `d3.*` page cursors (~150 chars);
  `_payload_continuation` only read nested `continuation` and ignored
  `inspect_runtime` top-level `next_cursor`/`probe_next_cursor`;
  `_research_signature` excluded the token, so a new page with the same gap
  shape was not offered continuation.
- Fix: `_safe_token` preserves full opaque cursors; top-level cursor fields map
  to the same continuation contract; partial gaps use continuation reason/token;
  signature includes token so successive pages continue while exact repeats do
  not spin. Deterministic test drives real `chat_with_tools` + `ToolRouter` +
  `DiagnosticCollector` across all pages to `research_state=complete`.


## Follow-up after Reviewer NEEDS_FIXES

- Catalog final page: `_inspect_catalog_page._build` previously set
  `truncated = bool(selected and offset > 0)`, so the last page of a multi-page
  catalog (no `next_cursor`, `next_offset == total_probes`) was falsely
  truncated/partial. Fixed to `truncated: false` when no next page exists;
  earlier pages keep `next_cursor`/`truncated: true`. Router signal is
  `partial: true` only while `next_cursor` exists; final page yields
  `partial: false`, no `_research_gaps` incomplete entry, and CheckupService
  completes with no partial note.
- Edge budget `SELF_DIAG_PROBE_MAX_OUTPUT_CHARS=800`: added
  `_fit_catalog_page` fallback (drops optional `hint`/`areas`, compacts probe
  entries, preserves probe identity/page/next_cursor) applied after catalog
  page build and in the router branch; catalog pages remain bounded and never
  return an empty skeleton while all probes are still delivered across cursor
  pages.
