# Version, schema, migration and rollback — 2.58.348

## Version contract

- `config/settings.py::APP_VERSION = "2.58.348"` (runtime import and literal).
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION: 2.58.348`.
- `README.md`: current version `2.58.348` (14.12.2026), explicitly not a
  deployment claim.
- `CHANGELOG.md`: concise 2.58.348 entry (human-readable).
- `tests/version_contract.py::assert_version_contract()` → **OK**.
- `tests/test_release_manifest.py` + `tests/test_round1025_f8_registry.py`:
  40 passed, 9 failed; the same 9 node IDs fail on base `3bafd1bc6`
  (`logs/base-registry.log`), pre-existing registry fixture drift unrelated to
  this release. No new version pin failures.
- `tests/test_webapp_hotfix6_round1025.py` + claims/durable callers → 99 passed.

Raw: `logs/identity-version-schema.log`, `logs/version-registry-pins.log`,
`logs/version-contract-callers.log`, `logs/base-registry.log`.

## Schema / migration

- Global migration head: **64** (`DB` `PRAGMA user_version = 64`).
- New step: `MigrationStep(64, "directive_event_content_v64",
  _migrate_directive_event_content_v64)`.
- Change: additive column `action_directive_events.content_json TEXT NOT NULL
  DEFAULT '{}'` (`managed_directives.ACTION_DIRECTIVE_EVENT_ADDITIVE_COLUMNS`).
- Guarded by `PRAGMA table_info(action_directive_events)` in
  `managed_directives.ensure_event_content_schema`; reused by both migration
  v64 and `init_schema`.
- Existing rows are not rewritten; they read as `"{}"` and projection falls
  back to integer ids/event_key only.
- Fresh DBs and v63 DBs converge to v64; repeated apply is idempotent.
  Covered by `test_event_content_migration_is_additive_and_idempotent`
  (12 focused event-context tests passed, `logs/event-context-12-only.log`).
- Shop schema revision stays **55** (`SHOP_SCHEMA_VERSION = 55`); no new shop
  tables or DDL in this release beyond the approved v64 column.
- Before applying v64 on an existing DB the migration runner's existing
  backup-guard runs (`VACUUM INTO` + read-back) because `current > 0` and
  `64 > current` (see `services/database.py::_run_migrations`). Recommended
  deploy step remains a fresh database backup before restart.

## Rollback plan (honest compatibility)

Target: code-only rollback to deployed 2.58.347
`aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a` after CLEAN STOP / quiescing all
writers, using the existing release workflow. **No down-migration is needed.**

Empirical probe on the merged candidate (`logs/rollback-old-347-on-v64.log`):

1. Current 2.58.348 code initializes a DB → `user_version = 64`, seeds an event
   row with `content_json = {"text": "rollback probe", "kind": "message"}`.
2. Old 2.58.347 code (`aa245e0ca`) runs `DatabaseService.initialize()` on that
   DB:
   - exits cleanly, `user_version` stays `64` (old migration runner applies
     only steps `version > current`, none are pending; no schema-ahead abort);
   - old `managed_directives` reads the event row via its explicit columns
     (`event_key, chat_id, user_id, message_id`) without touching the extra
     column;
   - old `init_schema()` leaves the additive column in place;
   - a new event row written by old code gets default `content_json = '{}'`.
3. Current 2.58.348 code re-opens the DB → `user_version = 64`; both old rows
   (`{}` → ids only) and the pre-rollback row (preserved content) are intact.

Caveats stated honestly: while rolled back, old code writes new event rows
with empty content (ids only after re-upgrade), and content persisted during
2.58.348 remains in the unused column but is not consumed by 2.58.347; it is
not data loss, and old code never reads it. If a full DB restore from a
pre-upgrade backup is chosen instead, any rows/events written after v64 would
be lost as usual for a snapshot restore. No rollback/deploy was performed in
this task.
