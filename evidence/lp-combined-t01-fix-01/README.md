# LP-COMBINED-T01-FIX-01 — Telegram active-vote deadline root-cause fix

Builder evidence for finding **T-01 (Medium)** from
`evidence/lp-combined-telegram-visual-accept-01/FINDINGS.md`, on branch
`release/2.58.352-lp`.

- Base worktree HEAD: `07235661b729fe23d00f59b62b5f6c1907ed57d8`
- Base product candidate: `d04d56a435767df12dfc498ef97bf93f7f748251`
  (version `2.58.352`, schema v65 / shop 56, factory set `1ade908a92cc`)
- Product fix commit: `38c24c2a34261a70b55ff36ecbf2cd6e594fa805`
  (tree `86e4b843c1049aea39a68f60932c246d73b6ad32`)
- Evidence base HEAD: `38c24c2a34261a70b55ff36ecbf2cd6e594fa805`.
  This evidence commit adds only `evidence/lp-combined-t01-fix-01/**`; the
  pushed evidence HEAD is reported in the Builder final response.
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-RELEASE-01`
- APP_VERSION/schema/prompt fingerprint unchanged; prompt bytes, AGENTS,
  workflow and media untouched. No production/deploy was performed.

**Surface notice:** Verification is a local isolated Telegram-simulation test
using the real panel handlers, `active_view`/`live_state`, real order service
and SQLite vote store; only the Telegram transport boundary, clock and chat
timezone are controlled. This is not official Telegram UI or production
acceptance.

## Product changes (commit `38c24c2a3`)

- `services/shop_panel.py`: canonical `vote_status_text(record)` and
  `vote_deadline(record)` helpers (durable `shop_votes.closes_at` only for
  live vote phases; `None` for closed/unknown/zero close); `active_view(...,
  votes=...)` uses the latest vote row for non-delivered orders: status from
  canonical vote state and deadline/countdown from `closes_at` (same
  `_format_moment`/`_remaining_label` and chat timezone as `/shop` home).
  Missing/unreadable vote row for a voting order no longer falls back to the
  quote TTL and never shows a false done state. Delivered rows keep the bought
  role term; non-vote directives/timed/indefinite rows are unchanged.
- `services/shop_votes.py`: `ShopVoteStore.latest_for_orders(order_ids)` batch
  read of the latest durable vote row per order (ordered by revision).
- `handlers/shop_panel.py`: `_votes_for_orders(active)` loads votes by the
  user's own order ids across chats; both `sp:active` (`_handle_active`) and
  in-place refresh (`_refresh_active_surface`) pass them to `active_view`.
- `web/api/shop.py`: `_vote_closes_at` reuses the canonical `vote_deadline`
  helper (keeps existing `list_for_order` fallback compatibility).
- `tests/test_shop_vote_active_deadline_t01_fix_01.py`: 4 focused regressions.

Root cause, fix rationale and related-surface audit: `FIX.md`.

## Verification summary

| Check | Result | Evidence |
|---|---|---|
| New focused pytest regressions (4 tests) | 4 passed | `checks/tests.txt` §1 |
| media_restrict scope/handoff + new regression | 60 passed | `checks/tests.txt` §2 |
| Broad affected shop/vote/panel/Telegram-surfaces suite | 610 passed | `checks/tests.txt` §3 |
| Additional voting-engine/panel targeted batch | 303 passed, 4 failed — all 4 base-identical | `checks/tests.txt` §4 |
| Python 3.12 `py_compile` changed files + new test | passed | `checks/tests.txt` §5 |
| `git diff --check` | clean | `checks/commands.txt` |

Base-identical failures were reproduced on a clean `git archive 07235661b` base
copy (`/tmp/opencode/lp-t01-base`, disposable and removed after check); they
are unrelated to this fix.

## Gaps / limits

- No new official Telegram client/rendered visual acceptance or production
  deployment was run for this focused deterministic display fix. The private
  active surface text/buttons and the in-place refresh edit were exercised
  through the real panel callback handler with the simulated transport;
  independent rendered Telegram visual acceptance remains a separate stage.
- The related surfaces audit found no other quote-TTL vote deadline:
  `/shop` home `live_state` already used `closes_at`; purchases/status cards
  showed truthful «Идёт голосование» without a deadline; Web already used
  `closes_at` (now via the canonical helper); vote lifecycle/callback messages
  do not render an order quote TTL as the poll deadline.
- Workflow task/status was not modified by this Builder.

## Retained evidence paths

Under `evidence/lp-combined-t01-fix-01/`:

- `README.md` — this summary.
- `FIX.md` — T-01 root cause, fix, edge semantics, test matrix.
- `identity.json` — base/fix/evidence identity and untouched contracts.
- `checks/commands.txt` — exact reproduction commands.
- `checks/tests.txt` — compact test log and base-identical failure list.
- `SHA256SUMS` — checksums of retained evidence files.
