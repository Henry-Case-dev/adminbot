# Release 2.58.296 — durable managed directives (DIRECTIVE-01)

Assembly record. Product commit and evidence are separate commits by design:
the product tree contains no report/evidence file.

## References

| Role | Ref |
| --- | --- |
| Production base (2.58.295, schema v53) | `47d399e2257c8e152bd80a901960d116de2223a0` |
| Directive candidate (approved) | `5f432ca94` (`52c416933..5f432ca94`, 7 commits over `08da2f337`) |
| Candidate review | `9e9bc05a1` / `plans/reports/directive-01-review-r1.md` |
| Release branch | `release-2-58-296` |
| Product commit | `64ff7fc5a6ed8f774c30b0149b4cd59fdcb4a1a2` |
| Product tree | `4a4cb3007e1a963c75d77806041ebba35f192bab` |
| Worktree (release) | `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-296-8de487e530f5-f40c4993` |
| Worktree (untouched base, comparison) | `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-296-base-8bf5f40da5c1-66394e40` (detached at base) |

The candidate history is not an ancestor of the base, so the assembly is
content-based: `git diff 08da2f337 5f432ca94 -- <file>` applied to the
2.58.295 content with a real 3-way merge (`git apply --3way`, independently
cross-checked with `git merge-file`; both produced the same conflict set).

## File provenance

`equals_cand` = the release blob is byte-identical to the reviewed candidate
blob (valid where `08da2f337:<file> == 47d399e225:<file>`, i.e. the base did not
change that file).

| File | base blob | candidate blob | release blob | equals_cand |
| --- | --- | --- | --- | --- |
| `services/managed_directives.py` (new, 2753) | — | `0080daf7098c` | `0080daf7098c` | yes (verbatim) |
| `tests/test_managed_directives.py` (new, 1598) | — | `08efa4872ab3` | `08efa4872ab3` | yes (verbatim) |
| `handlers/direct_chat.py` (63) | `6a8cf5ddd717` | `dedb70be8326` | `dedb70be8326` | yes |
| `services/action_grants.py` (51/2) | `e4ecc34af396` | `a9b57cdeb991` | `a9b57cdeb991` | yes |
| `tests/test_action_grants.py` (4/1) | `01bbc0ec6a0a` | `7a02a47d38d1` | `7a02a47d38d1` | yes |
| `tests/test_mca01_tx_task_supervisor_round1027.py` (7) | `487893a1f8d2` | `55eb2c6a2fc7` | `55eb2c6a2fc7` | yes |
| `bot.py` (30/0) | `d6a79344a3c0` | `451c0f3dd0e0` | `18670695ac70` | clean 3-way, differs from cand only by newer base content |
| `services/database.py` (50/0) | `0a90f083e5ab` | `3398e60e03fc` | `2c03bee8c042` | clean 3-way, differs from cand only by base v53 shop content |
| `services/capability_registry.py` (15/2) | `81c462b31bec` | `89eb4bac2047` | `89e0c57a4e24` | one resolved conflict (below) |

Added-line proof for the clean merges: the multi-set of added lines in
`git diff base..release` equals the candidate's added-line multi-set exactly
(`bot.py` 30/30, `services/database.py` 50/50) and there are zero removed lines
in both. Nothing else from the candidate was brought (no other file appears in
`git diff --name-only 47d399e225 64ff7fc5a`).

### Genuinely conflicting hunks and their resolution

1. `services/capability_registry.py` — `AUTH_CLASSES`.
   * base (2.58.295) already contained the literal `"paid_directive"` inside
     `AUTH_CLASSES` (shop-era grant classes: moderation, paid_directive,
     identity_change, external_send).
   * candidate added `AUTH_PAID_DIRECTIVE = "paid_directive"` and used the
     constant as a set member.
   * Resolution: keep the base set (all four shop classes) and use the new
     constant in place of the literal:
     `"moderation", AUTH_PAID_DIRECTIVE, "identity_change", "external_send"`.
     Resulting frozenset is identical to base's value set; the candidate
     constant/metadata/`__all__` additions are kept. This is the only reason the
     file is 15/2 instead of the candidate's 14/1.
2. `services/database.py` — migration chain / v54 step method.
   * base added the v53 shop step and `_migrate_shop_v53`; candidate added the
     v54 step and `_migrate_managed_directives_v54` at the same anchors.
   * Resolution: keep v53 first, append v54 after it (the candidate's own
     integration requirement), and keep both migration methods complete with
     their own commit + `PRAGMA user_version`. The rest of the chain is
     untouched: the whole `services/database.py` delta versus base is +50/−0.

## Migration v54

`services/database.py`: `_SCHEMA_VERSION_MANAGED_DIRECTIVES = 54`, step
`managed_directives_v54` registered after `shop_durable_v53`; DDL owned by
`services.managed_directives` (`ACTION_DIRECTIVES_DDL_SQLITE` = 4 statements,
`ACTION_DIRECTIVES_INDEX_DDL` = 7 indexes). Additive only (`CREATE ... IF NOT
EXISTS`), no ALTER/UPDATE/DELETE/backfill, PostgreSQL no-op.

Proof on database copies (throw-away harness, kept outside the repo and not
committed; reproducible from the steps below):

| Scenario | Result |
| --- | --- |
| Fresh DB | `user_version = 54`, 4 directive tables + 7 indexes, `schema_migrations` row for 54 = 1 |
| DB built by 2.58.295 code (113 tables, v53, with a real `action_grants` row, a `action_grant_usages` row and a real emergency-stop row) then opened by 2.58.296 | applies v54 exactly once, `user_version = 54`, `schema_migrations` row for 54 = 1 |
| Second restart of the same DB | nothing applied (`pending=[]`), v54 row still 1, `user_version` stays 54 |
| Data preservation | all 113 pre-existing tables byte-identical (row dumps + SHA-256 per table) except `schema_migrations`, which gains exactly the one v54 row; the 4 v54 tables start empty |

## Version bump 2.58.296

Same 5 files / 9 occurrences as the 2.58.295 bump:
`config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1, the
APP_VERSION mirror checked by `tests/test_round1025_f8_registry.py`),
`tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3),
`tools/ui_mod_acl_m4b3_status_e2e.py` (1). Reverse substitution
`2.58.296 -> 2.58.295` restores each pre-bump blob byte-for-byte (compared with
`git cat-file blob HEAD:<file>` before the bump).

## Parameter registry

`python tools/gen_param_registry_round1025.py --check` →
`CHECK OK: реестр 695 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны.`
The directive engine reads no settings/param, so no catalog entry was invented;
the registry stays at 695.

## Test matrix (release 64ff7fc5a vs untouched base 47d399e225)

Commands are identical on both trees (pytest from the worktree root).

| Suite | Release | Base | Verdict |
| --- | --- | --- | --- |
| `test_managed_directives.py` (new) | 39 passed | n/a (file does not exist at base) | new coverage green |
| `test_managed_directives` + `test_action_grants` + `test_mca01_tx_task_supervisor_round1027` | 98 passed, 1 failed | 58 passed, 2 failed (`test_action_grants::test_migration_adds_grants_schema_at_next_free_version`, `test_mca01…::test_write_points_go_through_single_writer`) | no new failure; one base-red fixed by the reviewed delta (`>=` instead of `==52`) |
| action-runtime + tool-router (7 files) | 223 passed | not needed (green) | no new failure |
| database/migration (12 files) | 367 passed, 7 failed | 367 passed, 7 failed — same names | parity |
| shop/evidence/params smoke (10 files) | 264 passed, 2 failed | 264 passed, 2 failed — same names | parity |
| direct-chat/bot/adapters (10 files) | 366 passed, 1 failed | 1 failed (`test_addtr_tools_minifix::test_l1_seam_announce_then_execute_once`) | parity |
| capability/registry/schema invariants (10 files) | 145 passed, 1 failed | 145 passed, 1 failed | parity |
| `test_shop_durable.py` | 50 passed | green (head was 53) | still green |

Pre-existing base-red (identical on both trees, not caused by this release):

* `tests/test_mca01_tx_task_supervisor_round1027.py::test_write_points_go_through_single_writer`
  — the per-file commit census (`allow`) is stale since earlier releases
  (`database.py` 245 vs pinned 207, `summary_memory.py`, `memory_maintenance.py`,
  `shop_store.py` already unpinned at base). The release's new write points
  (`managed_directives.py`: `init_schema`, `_write`) are declared in the same
  test's `sanctioned_b3` set by the reviewed delta.
* `tests/test_memory_communities_migration.py` (4 tests) and
  `tests/test_memory_identity_migration.py` (3 tests) — head pinned to 48.
* `tests/test_cfg03_param_audit.py` (2 tests), `tests/test_soul1_registry_completeness.py`
  (1), `tests/test_addtr_tools_minifix.py` (1).

No new failure versus base. Static checks: `python -m compileall services
handlers tests bot.py` → exit 0; route/import check imports `handlers.direct_chat`,
`services.managed_directives`, `services.action_grants`,
`services.capability_registry`, `services.database`, `services.action_runtime`,
`services.tool_router`, `web.api.routes` and `bot` (with a syntactically valid
token) → OK, `web.api.routes.api_router` present.

Assembly-only test maintenance beyond the reviewed delta:
`tests/test_shop_durable.py` asserted the head version as the literal `53` in
three places; it now uses `max(step.version for step in
DatabaseService.migration_steps())`, the convention every other head-pinned test
in this repo uses. Intent preserved (fresh DB reaches head; v53 step recorded
once; guard-inactive shop-only DB starts; 51 → head). Before the change the
release showed 3 new failures there; after it, 50/50 pass.

## Rollback

* Before `v54` is applied in production the rollback ref is
  `47d399e2257c8e152bd80a901960d116de2223a0` — plain code-only revert, schema
  untouched.
* Once `v54` has been applied, code-only rollback is **not** a rollback to the
  previous schema: it leaves `user_version = 54` with 2.58.295 code. Verified
  empirically that such a database still boots (the runner only applies
  `version > current`, so `pending=[]`, tables untouched, no data loss, no
  re-apply on the next forward deploy), but it is a schema-ahead state the
  released code does not manage: directive rows would be invisible and a
  "clean" return to v53 would require dropping the four tables (data loss) or
  restoring the pre-deploy DB backup. Correct stance after v54: **forward-fix**
  (corrective release); if a rollback is unavoidable, restore the pre-deploy
  database backup together with the code revert. Never hand-edit
  `PRAGMA user_version`.

## Not done here (out of scope for the assembly)

Deploy, production verification and the post-deploy `disk audit`/`cleanup`
checks belong to DevOps. Push of `release-2-58-296` was not performed.
