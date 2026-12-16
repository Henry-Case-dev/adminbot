# Result — LP-COMBINED-T01-VISUAL-RECHECK-01

- **Exact product candidate:** `38c24c2a34261a70b55ff36ecbf2cd6e594fa805`
  (tree `86e4b843c1049aea39a68f60932c246d73b6ad32`, APP_VERSION `2.58.352`,
  schema global `user_version 65` / shop `56`, factory set `1ade908a92cc`).
- **Branch:** `evidence/lp-combined-t01-visual-recheck` (base
  `d773e5872103d26ea50a8e57653237a86ee66b8b`, base tree
  `91cda826bd27b080aca36c8ff7bf9c8f6d440a09`).
- **Surface:** local isolated real-candidate Telegram populated simulator +
  existing read-only `virtual_sim_viewer`; external Telegram/Stars/model
  boundaries simulated; **not official Telegram, not production**.
- **Scope:** targeted non-author rendered visual recheck of T-01
  (`sp:active` open-vote deadline uses `shop_votes.closes_at`) plus
  representative registered `visual_scope` #2 combined regression.

| Suite | Checks | PASS | FAIL | Runs | PNG |
|---|---:|---:|---:|---:|---:|
| Combined populated-group scenarios | 230 | 230 | 0 | 8 | 32 |
| Shop lifecycle + T-01 refresh/edge + vote active + late result | 322 | 322 | 0 | 10 | 20 |
| Checkup / prompt inheritance Telegram message | 36 | 36 | 0 | 1 | — |
| Neutral fallback + delivery dedup | 44 | 44 | 0 | 2 | — |
| Playwright viewer rendered (21 runs × 2 widths) | 650 | 650 | 0 | 21 rendered HTML | 42 |
| Independent Browser Use viewer (21 runs × 2 widths) | 692 | 692 | 0 | 21 rendered HTML | 31 |
| **Total** | **1974** | **1974** | **0** | **21** | **125** |

**T-01 verified fixed on candidate:** Telegram private «Мои активные услуги»
(`sp:active`) for an open `media_restrict` vote shows
`Идёт голосование · до 15.12 15:00 · осталось 1 ч` (Yekaterinburg local from
`closes_at=10:00 UTC`), matching `/shop` home and the Web contract; no quote
TTL `22.12 14:00 · осталось 7 дн`. Verified on initial `sp:active`, in-place
refresh after timezone-inheritance change + stopping a delivered personality,
after cancelling an executing task, and after stopping an indefinite
directive, preserving delivered/timed/indefinite rows and `sp:oc:<order_id>`
controls. Missing/unknown/zero-`closes_at`/rejected/cancelled vote rows are
honest (no false done/expired countdown); owner-confirmation open row uses
`closes_at`. Evidence: `json/telegram_shop_lifecycle.json`
`captured_views["telegram-vote-active"]`,
`["telegram-t01-active-refresh"]`, `["telegram-t01-edge-votes"]`;
`checks/telegram-shop-lifecycle.txt`; raw run dirs and rendered HTML under
`raw/`.

**Representative scope2 combined regression:** shop home/lifecycle/confirm/
cancel/expired-stale/active/purchases/history/status/timezone, image pack
without prompt, prompt inheritance/checkup Telegram message, neutral fallback
+ delivery dedup, dream diagnostics statuses — all PASS. `page_errors=0`,
`console_errors=0` in both rendered drivers; no overflow/clipping; keyboard
labels/titles/readable sizes verified.

**Findings:** no open material defects or new regressions in rechecked
surfaces (`FINDINGS.md`). External gaps remain: local simulation/viewer only,
not official Telegram client/real Telegram/Stars/live-LLM/production;
deterministic model/fallback boundaries; checkup rich markdown not captured by
local transport (documented plain fallback). No final approval; workflow task
not marked; product/test/version/workflow/production/AGENTS untouched.
