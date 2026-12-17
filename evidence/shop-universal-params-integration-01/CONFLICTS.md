# Conflicts and integration resolutions

Base: `c55c98c1ca641069728c4493bda25caa94de27a6` (universal base 2: agency + 2.58.350 + scope + media/events).
Merged slice: `f1e0786009f696b762131eae393329d16ffc7642` (approved PARAMS evidence head; product `6a361b5a7af315ca217dd63d2ce9698789f29a47`; includes feat/shop-universal-params ancestry and approved visual evidence).
Product candidate merge commit: `0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f` (parents: base + PARAMS evidence head).

Shared files modified on both sides since the scope ancestor were:
`README.md`, `docs/prompt-versioning-contract.md`, `services/managed_directives.py`,
`services/universal_capabilities.py`, `tests/test_evol018_prompt_audit.py`.

## Textual conflicts (4 files, 7 hunks)

1. `README.md`
   - Conflict in the "Агентное исполнение поручений" bullet.
   - Resolution: kept base media/events/scope wording plus the approved PARAMS
     temporary-parameter sentence; no feature dropped.

2. `docs/prompt-versioning-contract.md` + `tests/test_evol018_prompt_audit.py`
   - Both sides added one prompt-free service file (`media_references.py` on
     base, `param_overrides.py` on PARAMS) and each pinned `397 files`.
   - Resolution: combined documented history and pin to the actual combined
     tree: **398 files / 95 candidates / 93 closed code_source / 2 allowlist /
     0 outside**. Verified by `pytest -q tests/test_evol018_prompt_audit.py`
     (12 passed; factory fingerprint `487057e586e7` and version `2.58.350`
     unchanged).

3. `services/managed_directives.py`
   - `_STEP_ALLOWED_KEYS`: union adds base `media`/`media_ref` and PARAMS
     `key`/`value`/`domain`/`module_id`/`parameter_scope`.
   - Event validation block (`_validate_event_fields` / `_validate_trigger`):
     PARAMS extracted shared event-field validation for conditions; base added
     `source`, `weekdays`, `time_window`, `tz` and `_validate_time_window` /
     `_event_time_matches`. Resolution keeps base helpers and extends
     `_validate_event_fields` with the base source/time fields so both event
     triggers and `at+condition` parameter directives validate identically.
   - `notify_event`: kept PARAMS condition matching (`condition`/`match_spec`
     and completion path) and passed base's durable `now=ts` into
     `event_matches(match_spec, event, now=ts)`, preserving base time-window
     determinism and self-trigger protection.
   - All other PARAMS additions (parameter step validation/execution/holder
     cleanup, condition completion, `_trigger_condition`, `_parameter_*`)
     auto-merged alongside base's durable media refs, event content/provenance,
     triggers and scope rechecks. No scope/media/parameter hook was dropped.

4. `tests/test_evol018_prompt_audit.py`
   - Combined pin 398 as above; no other test weakened or removed.

## Auto-merged shared file check

`services/universal_capabilities.py` auto-merged cleanly: base's durable media
resolution (`resolve_tool_media_path`, `ensure_artifact_for_reference`,
`available_media_refs` preservation) and PARAMS's natural-language temporary
parameter/condition/confirmation/scope-faithful catalog code are both present.
A byte/behavior check was performed against both parents; no duplicate
top-level symbols were introduced (AST duplicate-symbol check: 0 across
changed product files).

## Post-merge seam test

Added `tests/test_shop_universal_params_integration_01.py` (2 tests, both pass):
- condition-bound temporary parameter directive and regular media-event
  directive receive the same real `notify_event` stream, match independently
  (author/media/source filters), restore the parameter only on real match,
  and dedupe replay without cross-contamination;
- combined `_validate_trigger` accepts condition media fields
  (`user_id`, `has_media`, `media_kind`) with the integrated validator.

## Seam checks beyond merge (verified with existing + new tests)

- Scope authorization on parameter changes/media/events/behavior modules and
  deferred directives: scope new 16 passed (includes deferred parameter send
  scope recheck); PARAMS suite 46 passed (includes scope revocation active +
  scheduled + condition); media review-fix 25 + original 23 passed; combined
  integration-02 6 passed (deferred media/tool/behavior scope + crash resume
  after revocation).
- Condition event watcher and media/event triggers coexist: new seam test 2
  passed; base media event fields and time-window tests remain green.
- Temporary parameter holders/supersede/restart/restore truthfulness
  unaffected by media/events: PARAMS 46 passed (overlap/restart/admin
  change/truthful confirmations) and agency/params broad regression passed.
- Scope group write truthfulness, agency/avatar/personality_vote/price
  contract: targeted 32-file suite passed except base-identical stale failures
  (see `checks/base-identical-proof.txt`); direct/mod/policy/web suite same.
- Prompt audit pin updated honestly; no duplicate routes/handlers or
  duplicate symbols; `node --check web/app.js` OK; JS shop tests + duplicate
  key guard OK.
