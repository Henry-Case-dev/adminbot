# ACTION-RUNTIME live re-run on 2.58.305 — DEF-1 / OBS-1 / OBS-2

**Date:** 2026-12-03 (UTC), live window ~16:31–16:59 UTC.
**Candidate / deployed identity:** product freeze `f892c035801f75370f6ce40cc44b4ec5812420e3`
(`version=2.58.305`, `.deploy/release.json` `effect=deploy`,
`deployed_at=2026-12-03T16:20:16Z`, `previous_sha=85e0a1d68` / 2.58.304).
Production `/var/www/admin_bot` `git rev-parse HEAD` = `f892c0358`;
`/healthz` (local and public) → 200 `{"status":"ok","version":"2.58.305"}`.
Base for the changed behavior: 2.58.303 (`f25732a2f`) + approved exec follow-up
`500df8ef2` (r5 review `4fba382bf`), merged and re-reviewed for 2.58.305
(`ffd835d42`), delivered (`3d28f65b0`).

**Canonical chat:** only `config/test_environment.py::TEST_CHAT_ID`
`-1005778012842` «Тестовая»; web peer `-5778012842`.
**Runner:** `python -m tools.telegram_e2e.browser_gateway serve`, **attach** mode,
`ADMINBOT_E2E_CDP=http://127.0.0.1:9222`; durable Chrome already authenticated
(profile untouched), runner pid `51084`, endpoint `tcp:127.0.0.1:64643`
(port fallback because an unrelated node process holds 8799),
`state=authenticated/composer_visible`, `page_peer_id=-5778012842`,
identity `9191771888` (`LightBaller`) verified.
**DB:** production SQLite read-only (`file:/var/www/admin_bot/local_database.db?mode=ro`).
No product code/config/settings changed; no Stars, no accounts, no owner chats.

## Verdict

**FAIL** — check 1 (DEF-1 interval N of N) fails on the live shop-task path:
«всего три раза» delivered **2 of 3**. OBS-1, OBS-2 and the three regression
smokes pass. The failure is a real, reproducible product defect (not a test
shape): the interval runner's new term grace admits the last slot, but the
`paid_directive` action grant still expires at the plan term and blocks it.

## Scenario results

| # | Check | Result |
|---|---|---|
| 1 | DEF-1 interval N of N (N=3) | **FAIL** — 2 of 3; last run `grant_expired` |
| 1b | Same with N=2 (different plan term) | PASS — 2 of 2; grant unbounded |
| 2 | OBS-1 order lifecycle multi-run | **PASS** — order `executing` until directive terminal |
| 3 | OBS-2 direct multi-message (positive / ordinary / negated) | **PASS** — 4 ids / 1 id / 1 id |
| 4a | Regression: at-order | PASS — msg `247` «ВРЕМЯ-305» |
| 4b | Regression: web-search + dependent follow-up | PASS — real Tavily tool call |
| 4c | Regression: cancel before execution | PASS — nothing delivered |
| 5 | Cleanup | 10/10 own messages deleted, verified |

Note: in a supergroup the bot answers when addressed; plain message `221` was
ingested but treated as ambient (`initiative_event_signal`), so the live
requests below carry `@PERMsoc_bot` and were answered by the direct path
(`[direct] triggered` in the log).

## 1. DEF-1 — interval N of N — FAIL (N=3)

**Exact request (msg `231`, 16:42:32Z):**
«@PERMsoc_bot Каждую минуту присылай в этот чат слово ТИК-305, всего три раза.»
→ offer card `232` («Срок: 3 минуты») → click «Запустить поручение» at
16:42:48Z.

`shop_orders.quote_json.duration_seconds = 180` with `frozen_at=16:43:26.268Z`,
so the grant term is `frozen_at + 180 = 16:46:26`; the directive was created
`16:43:36.0` (~9.7 s later) and anchors the grid there — the third slot is
`16:46:36`.

**Order / directive / grant (read-only DB):**

```
shop_orders 1dd26ef194644f7abd70e0ce66e9839f product_key=task status=executing→delivered
action_directives md1_fe7e6f99b5c74e828399f2338faf0cfa
  trigger {"every":60,"kind":"interval","misfire":"merge"} limits {"max_runs":3}
  created_at 1796316216 (16:43:36)  expires_at 1796316386 (16:46:26)
  next_due_at 1796316276 (16:44:36)  state=failed  run_count=2  last_error=grant_expired
action_grants ag1_52f1e7c1c08440a88a8bf2e873a0636b kind=paid_directive state=expired
  issued_at 1796316206 (16:43:26)  expires_at 1796316386 (16:46:26)  order=1dd26ef1…
action_grant_usages: md1:…:1:0:0 @1796316279 (16:44:39), md1:…:1:1:0 @1796316339 (16:45:39)
```

**Deliveries:** `233` («ТИК-305», 16:44:39) and `234` («ТИК-305», 16:45:39).
The third slot is at `created_at + 180 = 16:46:36`. The runner admitted it
(grace `min(60,300)=60 s`) but **the grant had expired at 16:46:26**:

```
16:46:40 [managed-directives] directive.started … run=2 state=active
16:46:40 [managed-directives] directive.step … run=2 step=0 state=failed reason=grant_expired
16:46:40 [shop] task delivered after execution | order=1dd26ef1… | directive=md1_fe7e6f99…
```

Step rows: occ0 `done` (msg 233), occ1 `done` (msg 234), occ2 `failed`
`reason=grant_expired`, `result {}`.

**User-visible:** card `232` after «Обновить» shows **«Выполнено»**, while only
two «ТИК-305» were posted. Order event timeline:
`executing 16:43:26.8 → delivered 16:46:40.2` — it settled delivered on a
terminal *failed* directive that delivered 2 of 3.

### Universal mechanism (not test-shaped)

For an interval shop task the plan term (`until`, inherited by the
`paid_directive` grant as `grant.expires_at`) is computed from the order/compile
instant, but `DirectiveRunner` anchors the `every=P` grid at
`directive.created_at`, which is later (here ~9.7 s). The last grid slot
`created_at + N*P` therefore lands after `grant.expires_at`. 2.58.305 added
`INTERVAL_EXPIRY_GRACE_SECONDS = min(period, 300)` to the runner pre-check, the
per-step gate and `_step_live_gate`, so the runner admits the slot — but the
grant validity check in `services/action_grants.py` (`_verify_candidate` /
`consume`: `if now >= grant.expires_at: return REASON_GRANT_EXPIRED`) has no
grace. Any «every P, N times» task whose plan emits an absolute `until` loses
its last run; the loss grows with the compile/creation lag. The N=2 run below
has an unbounded grant (`expires_at=None`) and delivers 2/2, isolating the grant
as the cause.

**Fix direction:** apply the same bounded interval grace to the `paid_directive`
grant validity (or set the plan term to include the last slot / anchor the grid
at grant issuance), and add a live-shaped regression with an order + bounded
grant (not only a bare directive).

## 1b. Contrast — N=2 delivers 2 of 2 — PASS

Request msg `235` «… ТИК-305Б, всего два раза.» → card `236` → click 16:49:18.

```
action_directives md1_bab5897919024ce4bbb2f8909083419d
  max_runs=2 created_at 1796316598 (16:49:58) expires_at 1796316718 (16:51:58)
  state=completed run_count=2
action_grants ag1_b4b7e82813dc46f1a4b3be00d2810fce state=expired expires_at=None
  (quote_json.duration_seconds=0 for this order -> unbounded grant)
usages md1:…:1:0:0 @1796316660 (16:51:00), md1:…:1:1:0 @1796316720 (16:52:00)
```

Deliveries `237` and `241` («ТИК-305Б»). Exactly 2, no extra after the term
(checked through 16:56). Card `236` → «Выполнено». This is the intended DEF-1
behavior when the grant does not expire at the term.

Evidence note: `action_directive_steps` retained only occurrence 1 for this
completed directive (occurrence 0 row absent); 2 deliveries are proven by
messages `237`/`241` and the two `md1:…` grant usages.

## 2. OBS-1 — order lifecycle — PASS

For the N=3 task the order stayed `executing` through run 1 (16:44:39) and run 2
(16:45:39) and only moved to `delivered` at 16:46:40, when the directive became
terminal. It did **not** settle after the first run (the 2.58.303 OBS-1 defect).
`shop_order_events`:

```
16:43:26.268 created / quote_frozen / checkout_started / free_authorization
16:43:26.836 authorized_unpaid → executing (execution_started)
16:43:36.022 executing → executing (execution_enqueued, pending:directive)
16:46:40.192 executing → delivered
```

Caveat (same root cause as DEF-1): the terminal transition followed a *failed*
third occurrence, so the card shows «Выполнено» with 2 of 3 delivered.

## 3. OBS-2 — direct multi-message — PASS

Direct path (`[direct] triggered` for msg 222). No offer/order/directive was
created.

* **Positive** msg `222` «… три факта о Юпитере. Пришли каждый факт отдельным
  сообщением.» → real ids **`223` (intro), `224`, `225`, `226`** (3 facts).
  Multiple real message ids, each fact separate. Non-blocking nuance: the
  lead-in line is itself a separate message, so the answer is 4 ids, not 3.
* **Ordinary** msg `227` «Расскажи три коротких факта о Марсе.» → **`228`**
  one message (three facts, blank-line separated, not split). PASS.
* **Negated** msg `229` «… но не отдельными сообщениями — одним сообщением.» →
  **`230`** one message. PASS (fail-closed single, documented).

## 4. Regression smokes

**4a. At-order — PASS.** msg `243` «… Через две минуты … ВРЕМЯ-305.» → card
`244` → click 16:53:36. Directive `md1_9ccdacda1dbd4baab0e14379d95bef14`
`{"at":1796316974,"kind":"at"}` `expires_at=at+300`, state `completed`,
msg `247` «ВРЕМЯ-305» delivered, order `70477566…` delivered, card «Выполнено».

**4b. Web search + follow-up — PASS.** msg `238` → answer `239` («139 804 …
Statistics Iceland»). Log:
`L1_PLAN … capabilities=web_search tools=execute_web_search`,
`TOOL_CALL_START/COMPLETE tool=execute_web_search status=ok`,
`SearchAggregator: level ok provider=tavily chars=5397`,
`direct_turn_context … llm_calls {"tool":1}`. Follow-up msg `240` → `242`
(«В 2000-м … ~112 тысяч … сейчас 139 804 … +25%»), i.e. it used the first
answer's figure; it honestly noted the search returned irrelevant 2000 data.

**4c. Cancel before execution — PASS.** msg `245` «… ОТМЕНА-305.» → card `246`
→ click «Отмена» 16:54:00. Card became «Оформление отменено. Звёзды не
списаны.» No directive/order was created; search for «ОТМЕНА-305» returns only
your request `245` and the cancelled card `246`, no delivery after the would-be
16:55:50 moment.

## 5. Cleanup

Own messages only: `221, 222, 227, 229, 231, 235, 238, 240, 243, 245` — 10/10
deleted (`cleanup` first removed 8, then 221/222 after being brought on-screen
via `messages --ids`). Verification `messages --ids 221 222 … 245` → `[]`.
Bot messages (223–226, 228, 230, 232–234, 236, 237, 239, 241, 242, 244, 246,
247) remain; the test account cannot delete incoming bot messages.

## Honest gaps

* The live "missed slot must not fire" boundary was **not** re-induced in real
  time: the scheduler ticks ~1 s, and no production clock/process was touched.
  For the natural term `expires_at + min(P,300) < next grid slot`; the miss
  behavior was proven in controlled time by the r2/r5 review (0 sends on a
  genuinely missed slot). Live, both schedules produced **no extra** delivery.
* `action_directive_steps` retention omitted occurrence 0 for the completed N=2
  directive (deliveries still proven by messages + grant usages).
* OBS-2 positive produced an extra lead-in message (223) before the three facts;
  behavior is multi-message as required, but the intro splitting is a quality
  nuance, not a contract failure.