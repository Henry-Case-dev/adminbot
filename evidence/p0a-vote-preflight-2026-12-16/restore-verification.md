RESTORE VERIFICATION LOG — P0A-VOTE-PREFLIGHT-BACKUP-01
Scope: isolated temporary copy of the verified production backup; production DB was not restored/overwritten.
Backup: /var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db
Backup SHA-256: e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980
Backup size: 12863688704 bytes
Backup full PRAGMA integrity_check: [('ok',)] (527.5s)

--- Restore test output (sanitized) ---
FREE_BEFORE 21308530688
RESTORE_COPY path=/tmp/p0a-restore-verify-55r6pn9t/local_database.db size=12863688704 elapsed_s=25.7 free_now=8444821504
RESTORE_COPY_SHA256 e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980 matches_backup True
RESTORE_USER_VERSION 64
RESTORE_TABLES 170
RESTORE_SCHEMA_MIGRATIONS (53, 64)
RESTORE_VOTE ('235506abaff844579b648dc51417decb', 'ad403a76eb6b7b47a2e2425df4504098', 'open', 1797401237, 1283731, 1283731)
RESTORE_BALLOTS [('[0]', 12), ('[1]', 10), ('[]', 1)]
RESTORE_ORDER ('ad403a76eb6b7b47a2e2425df4504098', 'executing', 'admin_bypass', 6)
RESTORE_INTEGRITY_SKIP full integrity_check already passed on backup; byte-identical copy opened and queried OK
REMOVED_BACKUP_SIDECAR -wal
REMOVED_BACKUP_SIDECAR -shm
FREE_AFTER 21308547072
RESTORE_TEST_OK True

--- Notes ---
- Copy was created from the single backup file only; no source -wal/-shm were copied.
- Temporary directory /tmp/p0a-restore-verify-55r6pn9t was removed after validation (cleanup executed in finally).
- Read-only verification of the backup created 0-byte -wal and 32KiB -shm sidecars next to the backup; both were removed as owned verification artifacts.
- Production DB was never overwritten; no production restore was performed.
- The active vote may receive natural new votes after the backup/snapshot time; this is expected and no votes were altered.
