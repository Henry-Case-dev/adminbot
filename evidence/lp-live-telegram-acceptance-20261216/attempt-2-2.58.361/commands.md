# Commands used — attempt 2 on production 2.58.361

Transport: existing canonical gateway PID `1580608` (`gateway_cli --mode local`), no restart,
no second browser, no profile changes. CLI interpreter:
`/scratch/cache/tool-venvs/telegram-e2e/bin/python`.

Commands (all recorded raw JSON under `raw/`):

- `status` -> `raw/status-pre.json` (authenticated, canonical chat, identity verified)
- `auth-status` -> `raw/auth-status-pre.json`
- `messages --limit 15` -> `raw/messages-pre.json`
- `--request-id lp-live-361-msg1 send --text "Бот, ответь коротко: связь 2.58.361 есть?"`
  -> `raw/send-natural-1.json` (message 1411)
- `wait --since-id 1411 --seconds 45 --limit 10` -> `raw/wait-after-natural-1.json`
  (bot reply message 1412)
- `--request-id lp-live-361-shop-bare send --text "/shop"` -> `raw/send-shop-bare.json`
  (message 1413; Telegram rendered `/shop@PERMsoc_bot`)
- `wait --since-id 1413 --seconds 30 --limit 10` -> `raw/wait-shop-panel-2.json`
  (bot panel message 1414)
- `messages --limit 6` -> `raw/messages-after-shop.json`
- `--request-id lp-live-361-click-mine click --message-id 1414 --text "Мои покупки"`
  -> `raw/click-shop-mine.json` (refused `BrowserBotIdentityUnverified`; no mutation)
- scenario `click_inline_button` on 1414 -> `raw/scenario-click-mine.json`
  (refused `message has no enabled inline controls`; no mutation)
- `screenshot --label lp-live-361-shop-panel` -> `raw/screenshot-shop-panel.json`
  (path copied to `png/live-shop-panel-2.58.361.png`)
- `curl -fsS https://admin-bot.duckdns.org/healthz` -> `raw/public-health.json` (`version 2.58.361`)
- Gateway diagnostics: `raw/gateway-log-excerpt.txt` (typed click/send guard lines), `raw/process-gateway.txt` (importantly gateway PID 1580608 cwd is a separate `E2E-WEB-A-TITLE-20261216` worktree).

Earlier failed attempt (`send "/shop@PERMsoc_bot"` direct before bare `/shop`) recorded in
`raw/send-shop-command.json` and wait failure in `raw/wait-shop-panel.json`; no message was
created by that refused send. Status after that refusal remained authenticated:
`raw/status-after-send-error.json`, `raw/messages-after-send-error.json`.
