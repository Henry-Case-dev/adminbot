# Product acceptance 2.58.303 — universal agentic delivery via the Telegram Web runner

**Date:** 2026-12-03 (chat local 23:52–00:42, UTC 11:52–12:42).
**Scope:** product acceptance of the *live* release **2.58.303** in the canonical
test chat «Тестовая» only. Real capabilities, not replies.
**Deployed identity:** `/var/www/admin_bot` HEAD `f25732a2f` ==
`.deploy/release.json` `deployed_sha` `f25732a2fad8064b33f474da711a0c2e758154d7`,
`version=2.58.303`, `release_branch=release/2.58.303`, deployed
`2026-12-03T11:39:44Z`; `/healthz` → `{"status":"ok","version":"2.58.303"}`.
**Base (previous live):** `9923cc41c` / 2.58.275 (from `release.json.previous_sha`).
**Candidate reviewed:** `f25732a2f` (release review `release-2.58.303-review.md`).

## Environment and safety

- Runner: `python -m tools.telegram_e2e.browser_gateway serve`, **attach** mode,
  `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`; durable Chrome started by the
  prepared shortcut; profile never reset. `status`: `mode=attach`,
  `page_peer_id=-5778012842`, `authenticated/composer_visible`,
  identity `9191771888` verified.
- Chat: only `-1005778012842` «Тестовая». No Stars, no real money, no global
  admin rights, no destructive moderation.
- Product DB read-only over SSH (`sqlite3` URI `mode=ro`); logs read-only
  via `journalctl`. Product code/config untouched. No writes outside the test
  chat and test artifacts.
- Chat timezone `Asia/Yekaterinburg (UTC+05:00)` (confirmed by
  `clock_timezone` in `direct_turn_context` and by the `clock.local` delivery).

## Scenario table

| # | Request (natural) | Real ids (mine → bot) | Bot response | Real execution evidence | Verdict |
|---|---|---|---|---|---|
| S1 | «Пришли три коротких разных факта о Нептуне. Каждый факт отдельным сообщением…» (reply to bot) | `7433`/`7434` → `7435` | 3 facts **in one** message | direct turn, `tools=[]`, no directive, no order | **FAIL (form)**: answered, but “each fact separate” not honoured on the direct path |
| S2 | «Через три минуты пришли в этот чат ровно строку: ВРЕМЯ-303.» | `7436` → card `7437` → `7438` | «ВРЕМЯ-303» at 00:09 | directive `md1_b91f32b1…` `at=1796299779`, `expires_at=at+300`, step `message_ids=[142]`, order `27ecfecc…` **delivered** | **PASS** (P2 at-trigger executes, not silently cancelled) |
| S3 | «Через две минуты пришли три коротких разных факта о Сатурне. Каждый факт отдельным сообщением…» | `7439` → card `7440` → `7441`,`7442`,`7443` | three separate messages: rings / moons / density | plan `loop.separate=true`, step `count=3`, `message_ids=[145,146,147]`, order `0877e4e3…` delivered | **PASS** (P1 multi-message) |
| S4 | «Поищи в интернете, сколько жителей сейчас в Рейкьявике…» then «А сколько было в 2000 году и насколько выросло?» | `7444` → `7445`; `7446` → `7447` | 139 804 (Statistics Iceland); follow-up: ~112 000, +28 000/+25%, honest note that search returned junk | `TOOL_CALL_START/COMPLETE tool=execute_web_search`, Tavily `level ok`, 53 `web:*` sources, `llm_calls.tool=1`; second turn used the first answer's number | **PASS** (tool + synthesis + dependent follow-up); *quality note*: query results irrelevant |
| S5 | photo (3 red squares + 1 blue circle) caption «Бот, сколько красных квадратов на картинке? Ответь одним числом.» | `7448` (photo) → `7449` | «3» | media asset `38bd48cc…` `tg_message_id=152`, analysis `ready`, `visual_description="Три красных квадрата и один синий круг…"` | **PASS** (image content used, not just a caption reply) |
| S6 | «Бот, будь две минуты хмурым норвежским рыбаком: короткие сухие фразы, без шуток.» → free «Личность» offer | `7450` → card `7451` (click «Получить бесплатно») → probe `7452` → `7453` | card «Личность … 1 час … Бесплатно»; next answer dry/terse fisherman list, no pirate humour | order `415652347a…` `product_key=personality` **delivered**, `execution_ref=directive:md1_024a3ab9…` (`active`, `at=expires_at=1796303839` = 13:17:19Z), style actually changed | **PASS** (free purchase, service actually ran — observed behaviour, not a receipt) |
| S7 | «Бот, удали моё сообщение со словом МУСОР-303-УДАЛИ» (+ reply to the artifact `7454`) | `7454`,`7455`,`7457` → cards `7456`, poll `7458`, control `7459` | «ответьте реплаем на сообщение…» → «Бесплатный запуск подтверждён. Публикую голосование.» → real poll «Удалить сообщение #158? За/Против» + control card | vote `01d7eb92…` `kind=moderation` `state=open` → **cancelled** (`buyer_cancelled`), order `a549d999…` cancelled; target message still present | **PARTIAL / external gap**: real poll published and cancelled by the user; destructive action needs quorum 3 of 4 voters, only 2 human accounts exist → not executable in this chat |
| S8 | «Бот, через две минуты пришли слово ОТМЕНА-303.» → click «Отмена» on the offer | `7466` → card `7467` | «Оформление отменено. Звёзды не списаны.» | no order, no directive for this draft; **no** «ОТМЕНА-303» anywhere after the scheduled moment (12:32:30Z) | **PASS** (cancel before execution ⇒ nothing delivered) |
| S9 | «Бот, через две минуты пришли два отдельных сообщения: первое - результат 137*29, второе - текущее время чата.» | `7468` → card `7469` → `7470`,`7471` | «137 × 29 = 3973» and «03.12.2026 17:33 (Asia/Yekaterinburg, UTC+05:00)» | directive `md1_1b73df82…`: `deliver` list `["137 × 29 = 3973", {"$ref":"clock.local"}]`, step `message_ids=[174,175]`, order delivered | **PASS** (multi-deliver + at-trigger + server clock/zone, combined) |
| S10 | «Бот, из трёх фактов о Сатурне выбери самый неожиданный и объясни одной фразой, почему.» | `7472` → `7473` | picks the **density** fact, explains it | refers to the S3 directive delivery (derived from previous result) | **PASS** (dependent follow-up) |
| Extra | «Бот, каждую минуту присылай в чат слово ТИК-303, всего три раза.» | `7460` → card `7461` → `7462`,`7465` | only **two** ТИК-303 messages | directive `md1_6ef180d6…`: `interval every=60`, `max_runs=3`, `expires_at=created+178`; occurrences 0,1 `done` (`message_ids [166],[169]`), occurrence 2 `skipped/expired`; state `expired`, `run_count=2` | **DEFECT (live)** — see DEF-1 |

Counts: **18** messages created by the runner, **18** deleted (verified after a
page reload: only bot messages remain in the loaded window). Bot messages
cannot be deleted by the test account and are left in place.

## Defects found

### DEF-1 (product, medium) — interval task with `max_runs=N` and duration `N×period` loses the last run

Live: «каждую минуту … всего три раза» → `expires_at = created_at + 178 s`;
the third occurrence is scheduled at `+180 s` and therefore never runs
(`occurrence 2 state=skipped reason=expired`). The user asked for three
deliveries and got two. The `at` path has `AT_TRIGGER_GRACE_SECONDS=300`
(`expires_at` rose to `at+300` in S2/S3/S9); the `interval` path has no
equivalent grace covering the last scheduled slot.

Raw:

```
directive md1_6ef180d6bc44425bbbda395f06c63716
  trigger_json {"every":60,"kind":"interval","misfire":"merge"}
  limits_json  {"_delivery_confirmed":true,"_runs_completed":2,"max_runs":3}
  created_at 1796300632  expires_at 1796300810  state expired  run_count 2
  step occ0 done    {"message_ids":[166],"text":"ТИК-303"}
  step occ1 done    {"message_ids":[169],"text":"ТИК-303"}
  step occ2 skipped {"reason":"expired"}
```

Impact: any “every N minutes, M times” поручение silently loses its last
message; for a paid periodic task the promise and the settlement would diverge.

### OBS-1 (product, minor semantics) — multi-run order settles as delivered after the first run

Order `05f0db16c7bb4c7a995fc3aefacb71ae` (`product_key=task`) reached
`status=delivered` at `12:24:55Z`, while its directive kept running
(`occurrence 1` delivered at `12:25:56Z`) and only expired at `12:26:50Z`.
The shop surface therefore shows «Поручение — Выполнено» while the task is
still live. Zero-price here, so no financial effect; for attention/refund
semantics on paid variants this early settlement needs a decision.

### OBS-2 (product, direct path) — “separate messages” is honoured only on the task/directive path

S1 was answered by the direct reply path as one message with three facts; no
offer/directive was produced, so the universal multi-message delivery never
ran. This is unchanged from the previous live run; the 2.58.303 corrective
covers directive delivery only. The same request routed through a «Поручение»
card (S3) delivered three real messages.

## Harness findings (E2E tooling, not product)

1. **`cleanup` reports success on a stale DOM.** For `7468`, `7472`, `7474`
   the op returned `{"deleted":[id]}` but the bubbles stayed until a page
   reload; after reload they were gone. The op should verify removal instead
   of echoing the menu click.
2. **Callback alert blocks the composer.** Clicking «Активные действия» on the
   shop panel in a supergroup produced a blocking Telegram alert modal
   («Активные действия … OK»); two subsequent `send` calls failed with
   `network_unavailable / transient_network (TimeoutError)` until the modal was
   dismissed (Escape). The runner has no overlay-dismiss step before send.
3. **`vote` cannot vote in a real poll.** `vote --message-id 7458 --option 0`
   → `ui_automation_error: has no poll option at index 0`; `click --text "За"`
   → `message has no inline buttons`. Real Telegram polls published by the bot
   are not votable through the whitelist.
4. **Off-screen cleanup fails** with `context menu could not be opened` until
   the message is brought into view (`messages --ids <id>`); a batch aborts on
   the first such id.

## Gaps and limits (honest)

- Moderation could not be executed end-to-end: the vote requires **3 of 4**
  eligible voters and the chat has two human accounts. The real poll, its
  publication and the user-side cancellation were verified; the delete itself
  remained unexecuted (and is correctly not simulated).
- The web search behind S4 executed (`Tavily ok`, 53 sources) but the results
  for “Reykjavik population 2000” were irrelevant (US census/world population);
  the bot refused to use them and answered from its own knowledge, saying so.
  That is a data-source/relevance issue, not a delivery-mechanism failure.
- Leftover: the S6 personality overlay («хмурый норвежский рыбак») is active
  until `13:17:19Z` and self-expires. The in-chat surface has no stop control —
  stopping a live effect is only offered in the private «Активные действия»
  panel, which the runner (canonical chat only) does not drive. No DB writes
  were performed to cancel it.
- Visual/UI review of the shop panels was not part of this run (behavioural
  acceptance only).

## Raw evidence (read-only)

Tool calls (S4):

```
L1_PLAN ... action=reply response_act=answer | capabilities=web_search | tools=execute_web_search
evidence_policy_decided {"required": true, "evidence_class": "externally_factual", "source_kind": "web"}
TOOL_CALL_START tool=execute_web_search round=1
SearchAggregator: level ok | provider=tavily | latency_ms=1122 | chars=5592
TOOL_CALL_COMPLETE tool=execute_web_search status=ok out_chars=5692
direct_turn_delivery ... "llm_calls": {"planning": 1, "tool": 1, "final": 1}
```

Vision (S5):

```
mca_media_assets: asset_id=38bd48cc63402c19a2ac7b2a2040017b chat=-1005778012842 tg_message_id=152
mca_media_analyses: status=ready analyzer_model=nvidia/nemotron-3.5-super-vl:free
  visual_description="Три красных квадрата и один синий круг на белом фоне, расположенные горизонтально в ряд."
```

Moderation (S7):

```
shop_votes: vote_id=01d7eb92b930454a98e43593a3229793 kind=moderation state=cancelled
  intent_json={"capability":"delete_message","configured_quorum":3,"effective_quorum":3,"eligible_voters":4,...}
  poll_id=5228937848962423957 message_id=162 control_message_id=163 failure_reason=buyer_cancelled
shop_orders: a549d999005640d2b6241a390f525bb4 product_key=moderation status=cancelled
  failure_reason=buyer_cancelled_before_execution
```

Directives (delivery evidence):

```
md1_b91f32b1… at=1796299779 completed step {"count":1,"message_ids":[142],"text":"ВРЕМЯ-303"}
md1_f65fe057… loop.separate step {"count":3,"message_ids":[145,146,147]}
md1_1b73df82… steps [{"text":"137 × 29 = 3973"},{"text":{"$ref":"clock.local"}}]
                step results message_ids [174] and [175] ("03.12.2026 17:33 (Asia/Yekaterinburg, UTC+05:00)")
md1_6ef180d6… interval expired after 2 of 3 (DEF-1)
```

## Cleanup

- Runner messages: 18 created, 18 deleted; after reload the loaded window holds
  only bot messages (including «Deleted message» quote markers left by Telegram).
- Leftover directives/orders created by this run: all terminal except the
  self-expiring personality overlay (see gaps). Moderation vote and order are
  cancelled; the cancelled draft created no order.
- Runner stopped at the end; endpoint file and temp scripts/logs removed.
  Chrome left running and authenticated (profile untouched).
