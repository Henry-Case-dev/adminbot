# EPIC-LP-FINAL-RELEASE-01 — frozen candidate identity

| Field | Value |
|---|---|
| Branch | `release/2.58.346-living-personality` |
| Candidate | `70a34a62db228831c9209329a904a34441e6eb29` |
| Tree | `48880cc89af303e7b97871d70cf917c112d42e60` |
| Production base | `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (2.58.345) |
| A input | `cc03a4c77f760ff44042eef7c49e41ce2dcb7ec9` (moderation/panel/commercial; includes `1dd0292ad`) |
| B input | `b4f3396a1f7c9ed8edc24623f33545e55c80b297` (shop enablement r5 `40288d66e`) |
| A+B merge | `9b1b420f6` (parents `cc03a4c77` + `b4f3396a1`) |
| Base assembly reconciliation | `05db154b4` |
| Owner-free chain | `a71a2e27f`, `721bfe94f`, `0505178fa`, `87e9fb22a`, `0f270d94f`, `e77ad87ce`, `0ac1cfe1b` (from `99711ca7e`…`1ba7fbe4a`, R4–R7) |
| Release/freeze commit | `46d43fe97` |
| Test-only oracle + F6 admin UI fix (this candidate) | `265d49c0b`, `70a34a62d` |
| APP_VERSION | `2.58.346` |
| Param registry pin | `plans/docs/param-registry-round1025.meta.md` = `2.58.346` |
| Shop schema revision | `55` (additive per-order reservation contribution table) |
| Global PRAGMA user_version | `63` (no new global migration step) |
| Rollback | code-only to `d9cb8af` after CLEAN STOP/quiesce of shop writers; additive reservation tables remain safe/unread by old code |

## Included approved slices

- A panel continuation/target provenance/stale-callback/topic scope + B
  frontend/admin/calendar/agentic initial.
- Personality 8 commits (`39bd40235`…`fec223cb8`) on the multi-holder tree.
- Agentic 5 product commits; calendar r7–r11; media `208093cba`+`da0be8e42`;
  reservation `d377d6ee2` (schema 55); timers `6cba1876b`.
- Web/Mini App R5 `1b1172846` product commits (`0a2497257`…`614de1e2b`).
- Owner-free R4–R7 product chain (`99711ca7e`…`1ba7fbe4a`) applied in full;
  R7 is authoritative for `shop_moderation_intake` free/vote material/copy and
  panel free texts. A/B continuation/target provenance, web R5,
  personality/agentic/calendar/media/reservation/timers preserved.

## Evidence

- `CONFLICT-MAP.md`, `KNOWN-GAPS.md`, `VERSION-SCHEMA.txt`,
  `changed-files-vs-production.txt`, `HARNESS-PLAN.md`.
- `source-review/` — full `candidate.diff` vs `d9cb8af` (no evidence), exact
  critical-file copies, IDENTITY.json, version/schema actual reads, version
  contract raw, changed-files, hashes.
- `harness/` — candidate check, rendered smoke, virtual-run wrapper.
- `logs/` — candidate-bound compileall, JS, owner-free 42, focused 468,
  broad 2260, virtual 59/1 skip, and base reproductions of pre-existing
  failures.

No deploy, push, master merge or acceptance claim.
