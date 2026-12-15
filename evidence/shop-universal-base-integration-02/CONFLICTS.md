# Conflicts and integration fixes

1. Merge `bb7a8c8a7` (scope) onto `41ba8bf45`: merged cleanly via `c58b86184`; no conflict markers.
2. Merge `49df96330` (media/events) onto `c58b86184`: merged via `df8676755`; shared `services/managed_directives.py` media-delivery path required preserving both scope re-check and media reference resolution.
3. Post-merge integration fix `cf98afce9`:
   - deferred media delivery rechecks fresh task scope before resolving/sending (`test_deferred_media_delivery_rechecks_revoked_send_scope`);
   - combined prompt audit count updated to 397 files in `docs/prompt-versioning-contract.md` and `tests/test_evol018_prompt_audit.py` (95/93/2/0 unchanged);
   - added `tests/test_shop_base_integration_02.py` with 2 combined regression checks.
4. No version change, no DDL change, no UI copy change.
