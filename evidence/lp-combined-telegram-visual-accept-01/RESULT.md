# Result — LP-COMBINED-TELEGRAM-VISUAL-ACCEPT-01

- **Exact product candidate:** `d04d56a435767df12dfc498ef97bf93f7f748251`
  (tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, APP_VERSION `2.58.352`,
  schema global `user_version 65` / shop `56`, factory set `1ade908a92cc`).
- **Branch:** `evidence/lp-combined-telegram-visual-accept-01` (base
  `07235661b729fe23d00f59b62b5f6c1907ed57d8`).
- **Surface:** local isolated real-candidate Telegram populated simulator +
  existing read-only `virtual_sim_viewer`; external Telegram/Stars/model
  boundaries simulated; **not official Telegram, not production**.

| Suite | Checks | PASS | FAIL | Runs | PNG |
|---|---:|---:|---:|---:|---:|
| Combined populated-group scenarios | 230 | 230 | 0 | 8 | 32 |
| Shop lifecycle + image pack + vote active + late result | 269 | 268 | 1 | 8 | 16 |
| Checkup / prompt inheritance Telegram message | 36 | 36 | 0 | 1 | — |
| Neutral fallback + delivery dedup | 44 | 44 | 0 | 2 | — |
| Playwright viewer rendered (19 runs × 2 widths) | 562 | 562 | 0 | 19 rendered HTML | 38 |
| Independent Browser Use viewer (19 runs × 2 widths) | 600 | 600 | 0 | 19 rendered HTML | 27 |
| **Total** | **1741** | **1740** | **1** | **19** | **113** |

**Finding T-01 (Medium, reported, not fixed):** in Telegram private «Мои
активные услуги» (`sp:active`) an open media_restrict vote row shows the
order quote/role TTL `до 22.12 14:00 · осталось 7 дн` instead of the real
`shop_votes.closes_at` `до 15.12 15:00 · осталось 1 ч` (Yekaterinburg local);
the main shop home and Web use `closes_at`. Exact repro/evidence in
`FINDINGS.md` and `json/telegram_shop_lifecycle.json`. No material other
defects; no product code changes. `page_errors=0`, `console_errors=0` in
both rendered drivers; no overflow/clipping; keyboard labels/titles/readable
sizes verified.

**Scope coverage:** scope 2 items mapped and evidenced in `README.md` /
`FINDINGS.md`; O-01 web workspace-tabs residual is outside Telegram scope
and intentionally untouched. No final approval; workflow task not marked.
