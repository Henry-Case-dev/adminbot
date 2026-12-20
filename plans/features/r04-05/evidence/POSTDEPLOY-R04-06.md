# R04-05 post-deploy checklist for R04-06

**Status of live production verification: NOT_VERIFIED.**
Candidate branch is based on deployed product 2.58.370 (`591674872` /
canonical base `382df0055`) and is integrated into release **2.58.371**
(`release/2.58.371-r04`, product/release metadata `28234557d` plus R04-06
integration fixes); nothing was deployed from this task. Local automatic SSH
recon was denied by the VPS (`Permission denied (publickey,password)`); per
AGENTS §7 no auth retries were made and this did not block isolated
engineering verification. R04-06/DevOps owns deployment and live confirmation.

## Deploy
1. Deploy the integrated 2.58.371 release (`release/2.58.371-r04`, product
   metadata `28234557d` plus subsequent R04-06 integration fix commits) per
   the ordinary project release flow; product version is **2.58.371** on
   deployed base **2.58.370** (`591674872`).
2. Confirm `/healthz` version `2.58.371`, deployed commit/ref, and cache-busted
   `web/app.js` / `web/index.html` asset version (existing runtime manifest).

## Read-only endpoint check (authenticated admin)
Run in the executor's own shell (never paste `INIT_DATA` or tokens into chat,
evidence, Git, or logs):

```bash
ADMINBOT_BASE_URL=https://<production-host> \
ADMINBOT_INIT_DATA='<admin Telegram Mini App initData>' \
ADMINBOT_CHAT_ID='<one real test chat id>' \
venv/bin/python plans/features/r04-05/evidence/scripts/postdeploy_r0405_http_check.py
```

Expected: `pass: true`; both `global` and `chat` return HTTP 200 with states in
`ok/partial/empty`; cold (`fresh=1`) and warm times are **< 8000 ms** (existing
client budget; the request timeout was not increased); cold times reflect the
real large-volume server build, warm confirms the 15 s scope/rights cache.

## Live UI/Telegram check (admin, canonical «Тестовая» or current prod test)
1. Open «Статус» in «Весь бот» and one chat:
   - Summary and navigation render independently; `Ошибки в журнале` /
     `Предупреждения в журнале` populate after `/api/status/summary` without
     waiting for the slow `/api/status` full details; bot «Ошибок с момента
     старта» remains separately labelled.
   - Cognitive map reaches ready state within < 8000 ms network phase on a
     representative real chat; no «сервер не ответил вовремя» toast; no global
     toast over the header.
   - Nodes/edges render; search finds nodes; legacy filters change the view;
     full screen opens/closes; resize/orientation leaves no horizontal
     overflow; text floor/glass/VHS effects from R03/R04 remain.
2. Network panel/Playwright timeline:
   - Exactly one `/api/memory/cognitive-map` request per entry/retry; it starts
     immediately on entering Status (not after sequential loadCognition calls);
   - Leaving Status aborts an in-flight map request and late responses do not
     show an error/toast in the new section;
   - Retry after simulated timeout/500/503/offline (test via devtools offline or
     a temporary proxy, not by breaking production) creates one current request
     and restores the map;
   - 20 open/scroll/switch cycles leave no growing canvas/listener/timer count.
3. Scroll to the map on Android (or Telegram Web mobile viewport 390) at
   widths 320/390/768/1024/1440; verify local error state when the map endpoint
   is unavailable: one red compact line `карта не загрузилась: …` + `Повторить`,
   empty canvas collapsed, summary remains usable.

## Acceptance record
Record deployed commit/version, measured cold/warm timings for global and chat,
request counts, screenshots (success/error/partial at 320/390/768/1024/1440),
and PASS/FAIL per check. If any live check is unavailable, keep R04-05/R04-06
honestly NOT_VERIFIED for that item with the exact prerequisite and continue
remaining work; do not close by healthz alone.
