# Version, schema, migration and rollback — 2.58.350

## Version contract (2.58.349 → 2.58.350)

Updated authoritative sources:

- `config/settings.py`: `APP_VERSION = "2.58.350"` (+ short release note;
  `2.58.349` note retained as `Prior`).
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION: 2.58.350`.
- `README.md`: current version `2.58.350` (15.12.2026), two references.
- `CHANGELOG.md`: new concise `## 2.58.350 — 15.12.2026` entry above 2.58.349.
- `docs/prompt-versioning-contract.md` §5 + `tests/test_evol018_prompt_audit.py`:
  audit file pin 391→392 for the new `services/shop_commercial_display.py`
  (prompt candidates/closed/allowlist remain 95/93/2/0; no prompt constants
  added).

`tests/version_contract.py::assert_version_contract()` → OK. Raw:
`checks/identity-version-schema.txt`.

## Prompt seals

- `services/prompt_registry.py` is byte-identical to deployed 2.58.349
  (`FACTORY_SET_SHA256_12 = "487057e586e7"`,
  `factory_set_fingerprint() == 487057e586e7`).
- Approved media-scope prompt seals `shop-moderation-intent-10` and
  `shop-moderation-edit-intent-06` preserved.
- Prompt-seal suite: 13 passed (`checks/prompt-seals.txt`), including
  `test_referenced_prompt_keys_resolve` and grep audit counts/no unregistered
  constants.

## Schema / migration

- **No new DDL**: `services/database.py` and `services/shop_store.py` are
  unchanged vs `8f7427c38` / deployed 2.58.349.
- Global migration head stays **64** (`directive_event_content_v64`, 64
  steps). `SHOP_SCHEMA_VERSION` stays **55**.
- Neither merged branch adds migration steps or shop schema changes
  (verified by diff and by reading branch commit file lists).
- Deploy from 2.58.349 to 2.58.350 runs no new migration and requires no
  down-migration; existing data/obligations remain compatible.

## Rollback plan

Target: deployed **2.58.349** `f7d736db28d86c7819b1df214b92addfd7b709f7`
(tree `154e945c35fd2454e9987a7980b535cf1f07d484`); base master
`8f7427c38` contains only post-2.58.349 evidence/docs owner-directive commits
(no runtime diff in handlers/services/web/tests/config/scripts/tools vs
`f7d736db`).

1. Quiesce writers (CLEAN STOP), preserve current DB/WAL/SHM and active
   obligations/refunds/orders/votes/backup set.
2. Deploy reviewed rollback ref `f7d736db` (2.58.349) through the standard
   release workflow and restart `admin_bot`.
3. Verify version `2.58.349`, health, SQLite `user_version=64`,
   `quick_check` ok, shop schema 55, PG health.
4. Down-migration not needed (schema 64/55 already supported by 2.58.349).
   Data created after 2.58.350 remains intact; code-only rollback loses the
   group personality continuation and price display fixes until forward
   deploy.
5. Retention fix from 2.58.349 stays in the rollback target; backup pool
   behavior remains valid.

## Post-deploy required checks for 2.58.350 (not performed here)

- Exact deployed ref/HEAD and branch, tracked tree clean, `APP_VERSION`
  2.58.350, `.deploy/release.json` matches exact deployed SHA/tree/previous
  version 2.58.349.
- `systemctl is-active admin_bot` active/running, MainPID changed,
  `NRestarts=0`, `ExecMainStatus=0`, journal free of startup errors.
- `https://.../healthz` → HTTP 200 with `version == "2.58.350"`;
  `/api/health` → 200 ok; Web/Mini App health and shop API reachable.
- SQLite: `PRAGMA user_version` == 64; `PRAGMA quick_check(1)` == ok; shop
  schema 55; PostgreSQL accessible/conserving integrity.
- `python manage.py disk audit` and `python manage.py disk cleanup --apply`
  without fail-closed abort; pre-migration/deploy backup pool keep=2 rule
  preserved; disk headroom adequate.
- Read-only before/after check of active obligations, refunds/attention,
  orders, votes, moderation effects and queue rows; DB/WAL/SHM and backup
  set preserved.
- Pre-deploy fresh backup verified by read-back (see `DEPLOY.md`).
