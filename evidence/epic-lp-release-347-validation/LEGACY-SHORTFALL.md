# LEGACY-SHORTFALL — production read-only check before 2.58.347

Evidence-only. No production write, restart, deploy or Telegram action was
performed. The SSH session only ran `git rev-parse`/`ls` and a Python
`sqlite3` connection opened with `mode=ro`.

## Method

- Production: `root@192.255.209.205`, `/var/www/admin_bot`.
- Production HEAD verified read-only: `70a34a62db228831c9209329a904a34441e6eb29`
  (tree `48880cc89af303e7b97871d70cf917c112d42e60`), i.e. the 2.58.346 line
  before `95f95842`.
- DB: `/var/www/admin_bot/local_database.db`, opened as
  `file:/var/www/admin_bot/local_database.db?mode=ro`.
- Schema: `PRAGMA user_version = 63`.
- Directives: `action_directives` (63 rows), `action_directive_steps`,
  `action_directive_audit`.
- Raw output: `logs/prod-legacy-check.out`.
- No owner IDs, chat IDs, `source_text` or secrets were printed.

## Result

| Check | Count |
|---|---|
| Directives total | 63 |
| `active` / `paused` / `stopped` (live) | **0** |
| Steps in `running` / `executing` | **0** |
| Terminal states | completed 38, expired 13, cancelled 10, failed 2 |
| Confirmed legacy inflated `_runs_completed` rows | **2** (both terminal `failed`) |

**Answer to the required question: 0 active/executing directives have an
inflated `_runs_completed`; there are no live directives at all at the time of
the check.**

## The two terminal legacy rows

Both predate the fix, have a `failed` step with reason `grant_expired`, no
`_runs_attempted` key, and `_runs_completed == run_count` (the old code counted
the failed occurrence as completed):

| Directive | State | `run_count` | `_runs_completed` | Failed occurrence | Order | Order status / financial |
|---|---|---|---|---|---|---|
| `md1_fe7e6f99b5c74e828399f2338faf0cfa` | failed | 2 | 2 | 2 | `1dd26ef194644f7abd70e0ce66e9839f` | `delivered` / `zero_price` |
| `md1_07167d0ee8e44bc1a6275ecb95bf34ec` | failed | 1 | 1 | 1 | `0dc9c84fa5b24da9a32c15bda4a51ccc` | `delivered` / `zero_price` |

Both orders are **free** (`zero_price`; no Stars were charged), created
2026-12-03. Their `shop_order_events` end in `delivered`; the legacy
`completed` counter is inflated by exactly the one failed occurrence. There is
no payment or refund exposure in these two rows.

## Recommendation

- **No pre-deploy normalization is required for the shortfall/refund risk:**
  there are no active/executing directives, so the post-restart path that would
  read an inflated `_runs_completed` for a live paid task does not exist.
- The two terminal free rows are historical truthfulness debt, not a payment
  risk. If the owner wants historical counters corrected, do it as a separate
  explicit product/data task with a reviewed one-shot migration or admin
  action; do **not** run ad-hoc SQL against production as part of this release.
- After deployment, the new `_runs_attempted` counter is written for new runs;
  old rows keep the legacy fallback (`_runs_attempted` absent → attempts =
  `_runs_completed`), which is the intended backward-compatible behavior.
