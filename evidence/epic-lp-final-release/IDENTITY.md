# EPIC-LP-FINAL-RELEASE-01 — base assembly identity

Status: **base combined candidate**, not the final frozen candidate. Owner-free
R5 and the final 2.58.346 bump are not included.

| Field | Value |
|---|---|
| Branch | `release/2.58.346-living-personality` |
| Candidate | `05db154b438ef3db706410a8953eadcb453811f8` |
| Tree | `35ffe30688a0fba8ff6a8eb5d5d598c2e4ba9554` |
| Production base | `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (2.58.345) |
| A input | `cc03a4c77f760ff44042eef7c49e41ce2dcb7ec9` (moderation/panel/commercial; includes `1dd0292ad`) |
| B input | `b4f3396a1f7c9ed8edc24623f33545e55c80b297` (shop enablement r5 `40288d66e`: frontend a68, calendar `0caf`, agentic initial, admin/Mini App) |
| A+B merge commit | `9b1b420f6a61eee8f455bbf511a107d89af4325d` (parents `cc03a4c77` + `b4f3396a1`) |
| Merge base | `c8465e442149cbce4c296f84bbc2d05045f873b5` |
| APP_VERSION | `2.58.345` (final `2.58.346` bump deferred to freeze) |
| Shop schema revision | `55` (additive reservation-contribution table) |
| Global PRAGMA user_version | `63` (no new global migration step) |
| Param registry pin | `plans/docs/param-registry-round1025.meta.md` = `2.58.345` (final bump deferred) |

## Approved slices applied (in order)

| Slice | Input | Applied as |
|---|---|---|
| Personality | `012dcbc0c` + test-only `4bcba948b` (8 commits over `1f5e45b60`) | `39bd40235`, `9e94c6f3f`, `28e093867`, `a5e49ae12`, `a1bc85f7c`, `dd41672b0`, `d79067e8a`, `fec223cb8` |
| Agentic | `755bd326a`, commits after `1fd2908de` (product commits only; evidence commit `191a0da18` skipped) | `4367a6efb`, `9a05039c3`, `478fbbd2c`, `dffa78027`, `00ba6974c` |
| Calendar | `3924b7b6a`, commits after `0caf6d16a` (`61c15e2b0`, `9d5b27d3b`, `505dcf69c`, `3924b7b6a`) | `09357ae1a`, `49a9a8461`, `03dac97b9`, `44e5411f6` |
| Media | `208093cba` + `da0be8e42` | `2d5f6755f`, `5482ec6ab` |
| Reservation | `d377d6ee2` | `578773cbf` |
| Timers | `6cba1876b` | `d328df231` |
| Web/Mini App R5 | `1b1172846` (tree `1e962c269cbff568857ff1c6d842a413ba2a5739`, source parent `5d5756e75`, base `d9cb8af`), product commits `70f839301`, `fa15af6f2`, `331fbdb86`, `5d5756e75`, `1b1172846` | `0a2497257`, `c113dfd1f`, `ab6d46cc9`, `1ac64c1e8`, `614de1e2b` |
| Integration reconciliation | local | `05db154b4` |

## Explicitly not applied

- **Owner-free final R4** `b495ff4f` / code `9e5049123`: received NEEDS_FIXES
  (rules material false stale, policy race, legacy edit, raw payload). Not
  applied. Final owner-free R5 is pending an exact commit.
- Final `2.58.346` version bump, release note and registry pin: deferred to
  freeze after owner-free R5.
- No deploy, push, merge to master, or acceptance claim.

## Evidence files

- `CONFLICT-MAP.md` — every A+B and slice conflict and its resolution.
- `KNOWN-GAPS.md` — pending owner-free/final-freeze work, pre-existing
  failures, unverified surfaces.
- `changed-files-vs-production.txt` — full `--name-status` vs `d9cb8af`.
- `logs/` — raw compileall, JS, focused-slice and broad shop/moderation logs;
  base reproductions of pre-existing failures.
- `VERSION-SCHEMA.txt` — exact version/schema facts.
