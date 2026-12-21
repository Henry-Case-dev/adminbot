# R04-05 post-deploy checklist for R04-06

**Status of live production verification: NOT_VERIFIED.**
Candidate branch is based on canonical base `382df0055` plus the live-fixes
after deployed 2.58.370 (`591674872`), 2.58.371 (`cc53e3ebc222`), 2.58.372
(`5db1a45e0`) and 2.58.373 (`090e3257d`) failures; nothing was deployed from
this task. The live-373 failure was cold Status→map core 14.2–20.1 s while the
map API itself was 0.33–1.9 s: the lazy unversioned no-store vis-network asset
was delayed 12–19 s behind the ~20 s full `/api/status`; the candidate fixes it
with an early versioned+content-hash preload (`live373_fix/` local before/after
evidence). Authorized read-only production profiling was performed via SSH
alias `vanilla-dream-vps` (no writes/secrets/chat text;
`benchmarks/production_before.json`, `production_after.json`,
`production_full_equivalence.json`). The candidate itself and Telegram
Android/Desktop still require post-deploy confirmation. R04-06 owns deployment
and live confirmation. Full `/api/status` latency is a separate R05-PERF item
and is not claimed fixed here.

## Deploy
1. Deploy the integrated 2.58.374 live-fix release (`release/2.58.374-r04`,
   product/release metadata commit plus evidence delta) per the ordinary
   project release flow; product version is **2.58.374** on deployed base
   **2.58.373** (`090e3257dab72a0fbc6dc79f376340762538ed69`). The preload
   placeholder resolves through the existing `_fingerprint_html` pipeline to
   `?v=2.58.374&h=<hash-of-vis-asset>`.
2. Confirm `/healthz` version `2.58.374`, deployed commit/ref, and cache-busted
   `web/app.js` / `web/index.html` asset version (existing runtime manifest).
   `/web/` HTML must contain the early
   `<link rel="preload" as="script" href="/static/vendor/vis-network/vis-network.min.js?v=<ver>&h=<12hex>">`
   before `/web/app.js`, and that exact asset URL must return
   `Cache-Control: public, max-age=31536000, immutable` (plain/wrong `h`
   must be no-store). `postdeploy_r0405_http_check.py` verifies this.

## Read-only endpoint check (authenticated admin)
Run in the executor's own shell (never paste `INIT_DATA` or tokens into chat,
evidence, Git, or logs):

```bash
ADMINBOT_BASE_URL=https://<production-host> \
ADMINBOT_INIT_DATA='<admin Telegram Mini App initData>' \
ADMINBOT_CHAT_ID='<one real test chat id>' \
venv/bin/python plans/features/r04-05/evidence/scripts/postdeploy_r0405_http_check.py
```

Expected: `pass: true`; `vis_preload` reports `preload_before_app: true`,
versioned+`h` URL, HTTP 200 asset >100 KB and immutable Cache-Control; both
`global` and `chat` return HTTP 200 with states in
`ok/partial/empty`; default full and additive `detail=core` cold (`fresh=1`)
and warm times are **< 8000 ms** (existing client budget; request timeout was
not increased); cold times reflect the real large-volume server build, warm
confirms the 15 s scope/rights/detail cache. `detail=core` must return
`detail.mode="core"` + boolean `full_available`; every core node/edge id must
exist in full (strict subset, load-more adds only), totals must match full, and
core must be no larger than full on the same scope. Default full must have no
`detail` field and unchanged nodes/edges semantics. Production read-only
baseline: global full 496.7 ms / 1 739 568 B / 770 nodes / 2400 edges; global
core 502.2 ms / 766 416 B / 410 / 900; chat full 7.2 ms / 136 833 B / 155 / 6;
chat core 3.2 ms / 58 734 B / 65 / 6. Same-time full payload SHA base/current
equal (`reproduce_full_equivalence.py`): global `42a395c8…`, chat `43f85cc2…`.

## Live UI/Telegram check (admin, canonical «Тестовая» or current prod test)
1. Open «Статус» in «Весь бот» and one chat:
   - Summary and navigation render independently; `Ошибки в журнале` /
     `Предупреждения в журнале` populate after `/api/status/summary` without
     waiting for the slow `/api/status` full details; bot «Ошибок с момента
     старта» remains separately labelled.
   - Cognitive map reaches ready state within < 8000 ms network phase on a
     representative real chat, **including cold Status while full
     `/api/status` is slow/blocking** (map library must be preloaded early,
     not delayed behind full status); no «сервер не ответил вовремя» toast; no
     global toast over the header. Initial map is `detail=core` with honest
     «основная часть карты» note and «Показать больше» action (embedded and
     fullscreen).
   - When vis-network fails, the map stays honest `renderer_failed` with zero
     canvas and the visible «визуализация недоступна — данные и счётчики
     сохранены» message (no fake map).
   - Clicking «Показать больше» loads `detail=full` (full nodes/edges), remains
     honest about truncation/counts, and works after chat/global scope switch;
     small scopes with `full_available=false` show no fake load-more action.
   - Nodes/edges render; search finds nodes; legacy filters change the view;
     full screen opens/closes; resize/orientation leaves no horizontal
     overflow; text floor/glass/VHS effects from R03/R04 remain.
2. Network panel/Playwright timeline:
   - vis-network resource request starts at initial HTML parse with
     `?v=<ver>&h=<hash>` (same URL as the preload link; one request; immutable
     cache), before full `/api/status`; no late unversioned/no-store vis fetch;
   - Exactly one initial `/api/memory/cognitive-map?detail=core` request per
     entry/retry; it starts immediately on entering Status (not after sequential
     loadCognition calls); «Показать больше» adds exactly one `detail=full`
     request; revisit within cache/TTL reuses per-detail data without a
     duplicate request or a hidden stale full payload;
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
