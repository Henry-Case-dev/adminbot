# RESULTS — LP-LIVE-TELEGRAM-ACCEPTANCE-01, attempt 2 on production 2.58.361 (2026-12-16 UTC)

Context: canonical gateway PID `1580608` (localhost, persisted durable profile, launch mode) was
already running and authenticated in the canonical test chat «Тестовая» (`-1005778012842`).
Deployed production at observation time: `2.58.361` (`https://admin-bot.duckdns.org/healthz`
HTTP 200, `raw/public-health.json`). This attempt is evidence-only: no product edits, no
gateway restart/reset, no cleanup/deletion, no paid/Stars/harmful actions. Test chat messages
sent during this attempt are preserved.

Overall result: **PARTIAL LIVE ACCEPTANCE — real delivery and shop panel verified; native
inline-button click/vote and member-state verification blocked by current Telegram Web
gateway adapter limitations.** All raw gateway responses are under `raw/`.

## Verified live checks

| # | Check | Expected | Actual | Result |
|---|---|---|---|---|
| 1 | Identity / status / auth / canonical chat | Safe account and canonical chat verified | `gateway_pid=1580608`; `state=authenticated`, `lifecycle=authenticated`, `reason=composer_visible`, `page_url=https://web.telegram.org/a/`, `page_peer_id=-1005778012842`; `identity.verified=true`, `source=user_auth`, `user_id_matches=true`; chat `-1005778012842` «Тестовая»; 1 Telegram tab, no conflict. | PASS (`raw/status-pre.json`, `raw/auth-status-pre.json`) |
| 2 | Inspect recent messages | Read-only list of recent messages | `messages --limit 15` returned live messages (`1393..1410`) with ids/text; no mutation. | PASS (`raw/messages-pre.json`) |
| 3 | Natural message + real bot response | Test account message delivered; real bot response observed | Sent `Бот, ответь коротко: связь 2.58.361 есть?` (`request_id=lp-live-361-msg1`) -> message `1411` delivered; bot replied message `1412` `Базовичок / Admin / Да, связь есть` (19.2 s wait including generation). | PASS (`raw/send-natural-1.json`, `raw/wait-after-natural-1.json`, `raw/messages-after-shop.json`) |
| 4 | Real shop panel rendered in official Telegram Web | `/shop` opens Telegram shop panel with owner-reference copy and native inline buttons | Sent `/shop` (`request_id=lp-live-361-shop-bare`) -> Telegram stored `/shop@PERMsoc_bot` message `1413`; bot posted message `1414` with exact reference copy (`Магазин Базовичка`, five service lines, «Выбери услугу, с оформлением я помогу.») and inline button labels `Личность`, `Поручения`, `Модерация`, `Аватар`, `Генерации`, `Мои покупки`, `История услуг`, `Мои активные услуги`, `Закрыть`. Screenshot of live Web page captured: `png/live-shop-panel-2.58.361.png` (1280x720, SHA-256 `a635ef6a7e80780cccea4e19bfa61baa78754a61da26a43a530e3a79d5181327`). | PASS for rendered panel/copy (`raw/send-shop-bare.json`, `raw/wait-shop-panel-2.json`, `raw/screenshot-shop-panel.json`) |
| 5 | Native inline button navigation (Мои покупки / Back / Close) | Real button press edits/navigates the shop panel | **NOT EXECUTED (adapter limitation).** Direct `click` raw response is `ok=false`, `code=internal_error`, `message="internal browser runner error"` (`raw/click-shop-mine.json`), with no typed class in the JSON; the running gateway log excerpt records the concrete cause `error=BrowserBotIdentityUnverified` for that request (`raw/gateway-log-excerpt.txt`). Indirect facts: `status-pre.json` reports `bot_identity.verified=false`, `source=none`; message `1414` has `sender_id=null`. The running gateway process was launched from a separate worktree (`raw/process-gateway.txt`); the evidence snapshot's older `browser_identity.py` has no `BOT_IDENTITY_JS`, so the typed reason is evidenced by the gateway log, not by the snapshot code. Scenario `click_inline_button` returned `ScenarioError: message has no enabled inline controls` (`raw/scenario-click-mine.json`); `buttons=0` is an inference from `browser.py`'s `total == 0` check, not a raw extracted field. No button was pressed; message 1414 remains unedited. | BLOCKED (transport adapter) |
| 6 | Native poll / vote via safe free moderation flow | Native poll created/vote cast in test chat | **NOT EXECUTED.** Requires native button/moderation flow or poll voting; gateway click/vote bot-identity guard fails for the same reason and no new moderation obligation was created. No paid/harmful action attempted. | BLOCKED (adapter + safety) |
| 7 | Apply / lift restriction with independent member-state verification | Real member state changes and is verified | **NOT EXECUTED.** `member` endpoint unsupported through Telegram Web (`member permissions are not available through Telegram Web`; attempt-1 G2) and no safe mutation performed. | BLOCKED (capability) |
| 8 | Pin / unpin via safe natural path | Real pin/unpin observed | **NOT EXECUTED.** No safe natural pin/unpin path attempted without native button/message-context interaction; no pin mutation performed. | NOT EXECUTED |

## Safety / non-mutation confirmation

- Messages created in test chat during this attempt: natural check `1411`, command `/shop@PERMsoc_bot` (`1413`), bot replies `1412` and `1414`. All preserved; no cleanup/delete. (Direct send of `/shop@PERMsoc_bot` was refused with `internal_error` / log `BrowserBotIdentityUnverified`; only bare `/shop` created `1413`.)
- No cleanup/full-wipe/delete operation; no paid Stars/purchase/invoice; no avatar/personality/moderation mutation.
- Failed send `/shop@PERMsoc_bot` and failed clicks produced no chat mutation (verified by message list).
- Gateway PID `1580608` was not stopped/restarted; no second browser/profile; profile not copied/reset/edited.
- Test messages preserved per AGENTS §6.

## Honest gaps

See `gaps.md`: current WebA adapter cannot verify bot identity for direct `click`/`vote`
and reports zero enabled inline controls for message `1414`; therefore native button flow,
poll/vote and restriction apply/lift remain unproven live. Natural delivery and the rendered
reference shop panel are proven live on production 2.58.361.
