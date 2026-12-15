# Production recon (read-only, sanitized) — SYS-SQLITE-LOCK-CONTENTION-01

Date: 2026-12-15 (~19:28 UTC). Access: existing owner-provided SSH credential; no secrets printed.
Only read-only commands were run on production (`systemctl show`, `curl /healthz`,
`find`, `git rev-parse`, `journalctl`, SQLite `mode=ro`/`query_only=ON`, `ps`).
No production file, database row, service or branch was modified.

## Deployed identity

- service `admin_bot`: `active`/`running`, `NRestarts=0`, `ExecMainStatus=0`
- working directory: `/var/www/admin_bot`
- deployed branch: `release/2.58.350-lp-fixes`
- deployed ref: `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`
- `/healthz`: `{"status":"ok","version":"2.58.350"}`
- `git status --porcelain -uno`: 0 changed files
- DB path from config: `local_database.db` (relative to working directory)
- SQLite `user_version=64`, `journal_mode=wal`, `page_size=4096`,
  `page_count=3_129_465` (~12.8 GB), `-wal` ≈14.3 MB at read time;
  `wal_autocheckpoint=1000`; `sqlite_stat1` absent.

Key table counts (read-only): `shop_orders` 87, `shop_order_events` 679,
`shop_idempotency` 592, `shop_votes` 47, `shop_vote_ballots` 91,
`shop_vote_events` 290, `shop_checkout_sessions` 127, `shop_panel_drafts` 202,
`meme_initiative_attempt` 263_839, `meme_initiative_reservation` 260,
`slot_claims` 207, `smart_cache` 118, `graph_facts` 67_288,
`smart_messages` 2_162_281, `mca_events` 1_125_255.

## Observed lock-контеншн (journald, last 7 days)

69 lock-related lines total:

- 63 × `services.shop_votes - WARNING - [shop-vote-store] begin immediate
  failed | attempt=3 | busy_timeout_ms=5000 | error=database is locked`
  (clusters: 2026-12-11 23:53–23:55, 2026-12-12 22:15–22:23,
  2026-12-14 20:29–20:30, 2026-12-15 17:43–18:14; also individual ticks on
  2026-12-15 ~18:14).
- 6 × `services.meme_initiative - WARNING - [meme] attempt spooled (journal
  unavailable) | ... op=INSERT OR IGNORE | table=meme_initiative_attempt |
  busy_timeout_ms=5000` (2026-12-14 15:47/19:52, 2026-12-15 11:19).
- No `event=database_lock_exhausted` in the old deployed code (canonical
  counter/log did not yet exist); subsystem counters were separate.
- Concurrent `services.loop_lag_watchdog WARNING loop_lag` and
  `services.mca_vision WARNING claim sweep timeout 30.0s / maintenance stage
  timeout` lines occur in the same windows.

## Long transaction holder / correlation

Logs around lock windows show memory-community publication and build activity:

- 2026-12-12 22:14:32 `[memory07] communities built | ... communities=11
  nodes=25 edges=16`; 22:15:33 `communities=502`; from 22:15:07 to 22:23:01
  shop-vote `begin immediate failed | attempt=3` every ~20s while
  `[vision] maintenance stage timeout` / `claim sweep slow` ran.
- 2026-12-15 17:43:48 and 17:44:08 shop-vote lock failures; 17:44:16–34
  `[memory07] communities built` for several chats; 17:44:02 vision claim
  sweep timeout 30s.
- Latest active `mca_community_builds` row observed: `node_count=47225`,
  `edge_count=105657`, `started_at=1797363848`, `finished_at=1797363863`
  (≈15 s for one build), with adjacent chats building in the same seconds.

Code-level cause matched the observed holder (deployed base `960994a0`):

1. `services/memory_communities.py::_publish_build` inserted every community
   member with an individual `await conn.execute(INSERT ...)` inside ONE
   `db.write_transaction` — tens of thousands of event-loop round-trips while
   holding the main single-writer lock. Simultaneously
   `_build_communities` filtered ALL links per community (O(groups × links))
   and `map_community_ids` computed overlaps with O(new × prev × membership)
   on the event loop, explaining loop-lag/vision claim-sweep timeouts.
2. `services/shop_votes.py` used a separate `sqlite3` connection with its own
   `threading.RLock`/`BEGIN IMMEDIATE` retry; it did not serialize with the
   main `DatabaseService` writer or the other sync stores, so every long main
   transaction raced it into SQLite `busy_timeout=5000`.
3. Sync store calls from async handlers could block the event loop (including
   `ShopVoteStore` record_ballot/record_poll_closed paths and panel/shop order
   calls), preventing the lock holder from making progress.
4. Meme attempt journal file writes (`attempt=INSERT OR IGNORE`) used the
   same file and hit the lock window, falling back to durable spool.

## Limits of this recon

- Production was observed read-only; no live stack dump during a lock was
  captured. Root cause is confirmed by concurrent log correlation + deployed
  row magnitudes + the deployed code path.
- No production deploy or change was performed in this task (out of scope).
