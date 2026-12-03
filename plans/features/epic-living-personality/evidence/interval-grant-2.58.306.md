# Interval-grant fix — live post-deploy check on 2.58.306

**Date:** 2026-12-03 (UTC), live window 18:33–18:46 UTC.
**Candidate / deployed identity:** product freeze `599fe77eb9c143becf054a7c2f96d616fc8a3ae7`
(`version=2.58.306`; `/var/www/admin_bot` `git rev-parse HEAD` = `599fe77eb`;
`.deploy/release.json` `effect=deploy`, `previous_sha=f892c0358` / 2.58.305;
public `https://admin-bot.duckdns.org/healthz` → 200 `{"status":"ok","version":"2.58.306"}`).
**Scope:** the approved interval-grant floor (r6 `18608d547`, release
`plans/reports/release-2.58.306-delivery.md`). No product code, settings,
flags, accounts, Stars or owner chats were changed.
**Chat:** only `config/test_environment.py::TEST_CHAT_ID` `-1005778012842`
«Тестовая». **Runner:** `python -m tools.telegram_e2e.browser_gateway serve`,
attach mode, `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`; durable Chrome
authenticated, runner pid `47612`, `state=authenticated/composer_visible`,
`page_peer_id=-5778012842`, identity `9191771888` (`LightBaller`) verified.
**DB:** production SQLite read-only (`file:/var/www/admin_bot/local_database.db?mode=ro`).
All epoch values below are UTC and were converted with the same server clock.

## Verdict

**FAIL for the requested post-deploy proof.** The N=3 live shape passes: the
grant now covers the last scheduled slot and **3 of 3** deliveries arrive; the
order settles DELIVERED only after the third. The N=2 contrast does **not**
reach 2 of 2: the interval plan received a **60 s directive term**, the second
slot is at `created_at + 120`, the runner completed the directive at that slot
with reason `expired`, and **1 of 2** was delivered while the order still
settled DELIVERED. The grant itself was extended to cover the second slot
(`18:41:51`), so this shortfall is **not** the grant layer — it is a
directive-term/plan-validation gap that the 2.58.306 change deliberately did
not touch ("собственный `expires_at` директивы не меняется"). It is exposed by
the required live N=2 contrast and is a real user-visible defect.

## 1. N=3 — PASS (3 of 3)

Natural request (msg `282`, 18:33:31Z):
«@PERMsoc_bot Каждую минуту присылай в этот чат слово ТИК-306, всего три раза.»
→ offer card `283` («Срок: 3 минуты») → click «Запустить поручение» at 18:33:42Z.

```
shop_orders            986462c86a5a4812984eadb23eda6ab9  task  created/frozen 18:34:20.063Z
quote_json             duration_seconds=180  frozen_at=18:34:20.063Z
action_directives      md1_a04a2225c6f44c748464c9f6dd842a3a
  trigger              {"every":60,"kind":"interval","misfire":"merge"}
  limits               {"max_runs":3}
  starts_at            1796322860  (18:34:20)  created_at 1796322864 (18:34:24)
  expires_at           1796323040  (18:37:20) = first_due(18:35:20) + 2*60
  next due             1796322920  (18:35:20)
  final                state=completed  run_count=3  last_error=''
action_grants          ag1_bb9baac92cb542a992c38c39034570ff  paid_directive  active
  issued_at            1796322860 (18:34:20)   expires_at 1796323100 (18:38:20)
  = last scheduled slot (18:37:20) + min(60,300) = +60
```

Grant vs directive: `grant.expires_at 18:38:20` > `directive.expires_at 18:37:20`;
the grant covers the last slot plus the bounded grace, and `created_at + 240 =
18:38:24` is the expected order-of-magnitude bound (actual 18:38:20 because the
grid anchors at activation 18:34:20, 4 s before directive creation).

Deliveries (bot): **`284` 18:35:21Z, `285` 18:36:22Z, `286` 18:37:22Z** — all
three «ТИК-306». Grant usages:
`md1:…:1:0:0` @18:35:21, `…:1:1:0` @18:36:22, `…:1:2:0` @18:37:22.
Log:
```
18:35:21 directive.started run=0 → step done / delivered
18:36:22 directive.started run=1 → step done / delivered
18:37:22 directive.started run=2 → step done / delivered
18:37:22 [shop] task delivered after execution
```
Order events: `executing 18:34:20.706 → delivered 18:37:22.708`. The order did
not settle after run 1 or run 2; it settled only after the third. The third
slot fired 2 s after `directive.expires_at` (18:37:20), inside the runner's
`min(period,300)=60 s` admission grace; the grant was still valid.

**Result:** PASS — 3 of 3; grant covers last slot + grace; order settles only
after the third; no fourth message.

## 2. N=2 contrast — FAIL (1 of 2)

Natural request (msg `287`, 18:37:54Z):
«@PERMsoc_bot Каждую минуту присылай в этот чат слово ТИК-306Б, всего два раза.»
→ offer card `288` («Срок: 1 минута») → click «Запустить поручение» at
18:38:07Z.

```
shop_orders            09354c3e0b304c738bd072519dc2fc49  task  created/frozen 18:38:45.138Z
quote_json             duration_seconds=60  frozen_at=18:38:45.138Z
action_directives      md1_b8a973e8cdaf459988b52037cf56ddb1
  trigger              {"every":60,"kind":"interval","misfire":"merge"}
  limits               {"max_runs":2}
  starts_at            null
  created_at           1796323131  (18:38:51)
  expires_at           1796323185  (18:39:45) = activation 18:38:45 + 60 s
  next due (1st)       1796323191  (18:39:51) = created_at + 60
  next due (2nd)       1796323251  (18:40:51) = created_at + 120
  final                state=expired  run_count=1  last_error=''
action_grants          ag1_756d584c222749cf9096575fb6d0008d  paid_directive  active
  issued_at            1796323125 (18:38:45)   expires_at 1796323311 (18:41:51)
  = last requested slot (18:40:51) + min(60,300) = +60
```

Grant vs directive: the grant **does** cover the last requested slot
(`18:41:51` ≥ `18:40:51`), but the directive's own `expires_at` is
`18:39:45`. The first slot (18:39:51) is 6 s after that bound and was admitted
by the 60 s grace; the second slot (18:40:51) is 66 s after the bound, outside
the grace, so the runner completed the directive at that slot:
```
18:39:52 directive.started run=0 → step done / delivered (msg 289)
18:40:52 directive.expired  run=1 state=expired reason=expired
18:40:52 [shop] task delivered after execution
```
Step rows: occurrence 0 `done` (msg `289`, 18:39:52); occurrence 1 `skipped`,
`reason=expired` (18:40:52). Grant usage:
`md1:…:1:0:0` @18:39:52. Order `09354c3e…` moved `executing → delivered` at
18:40:52.904, i.e. it settled DELIVERED on a directive that delivered
**1 of 2**.

**Result:** FAIL — short run (1 of 2). The cause is the directive term
(`plan/quote duration_seconds=60`) vs the interval span:
`first_due + (max_runs−1)·period = created_at + 120`, while
`directive.expires_at = activation + 60`; the second slot lies **66 s** past the
term and beyond the runner's 60 s admission grace. The grant floor was
correctly extended to `18:41:51`, so the grant is not the limiter here.

## 3. Negative sanity — PASS (bounded, no extra)

* N=3: exactly messages `284`, `285`, `286`; no fourth «ТИК-306» after
  `18:37:22` (checked through 18:46 UTC). The only post-`expires_at` run is the
  third at +2 s, within the documented bounded grace.
* N=2: no second «ТИК-306Б» message; the due second slot was skipped
  (`reason=expired`, 18:40:52), and no message was sent after that point.
* Nothing was sent after the directive's admission window in either task.

## 4. Regression smoke — PASS

* **Direct multi-message** (msg `290`, 18:44:05Z): «… три факта о Юпитере,
  каждый факт отдельным сообщением …» → real bot messages **`291`, `292`,
  `293`** (three separate facts, each a distinct message id).
* **Ordinary single** (msg `294`, 18:44:55Z): «… три коротких факта о Марсе …»
  → **`295`**, one message containing the three facts. No split, no error.
* Both were direct-path answers (no offer/order/directive), consistent with the
  unaffected path.

## 5. Cleanup — PASS (own messages only)

`cleanup --message-id 282 287 290 294` → `deleted=[282,287,290,294]`,
`not_deleted=[]`, `unknown=[]`. Verification
`messages --ids 282 287 290 294` → `[]`. Bot deliveries `284–286`, `289`,
`291–293`, `295` and the bot cards `283`, `288` remain (the test account cannot
delete incoming bot messages). Orders/directives are product records; no DB
row was edited or deleted.

## Honest gaps / classification

* The N=2 quote term (60 s) is produced by the existing quote/plan pipeline;
  this run is one live sample, not a statistical measurement. The defect is
  concrete and reproducible in the stored plan: `max_runs=2`, `every=60`,
  `expires_at=activation+60`, second slot at `created_at+120` → the order
  settles DELIVERED with 1 of 2.
* The approved r6 probe "interval with `until` earlier than max-run span → 1
  call, completed" covers this fail-closed shape; the live N=2 check shows it
  is reachable from an ordinary natural request and leaves a misleading
  DELIVERED order. It is outside the changed `services/managed_directives.py`
  grant path but inside the user-visible "N times" contract.
* No production clock, settings, flags or scheduler state were changed; no
  missed-slot behavior was re-induced in real time.
