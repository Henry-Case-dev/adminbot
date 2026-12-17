# Telegram Web A gateway identity / inline buttons — live evidence (2026-12-17)

Task: `TELEGRAM-WEB-A-GATEWAY-IDENTITY-BUTTONS-01`
Branch: `fix/2.58.362-weba-gateway-adapter` (base `756de6e6d`)
Canonical worktree: `/scratch/worktrees/b09e23f3a1543f6e/GATEWAY-WEBA-IDENTITY-01`

## Root causes fixed

1. **Bot identity (Web A)**. The current Web A profile stores the user map in
   IndexedDB database `tt-data`, object store `store`, key `tt-global-state`
   (`users.byId["8802473181"].usernames[0].username == "PERMsoc_bot"`), not in
   localStorage `tt-global-state`. `BOT_IDENTITY_JS` now reads the persisted
   Web K localStorage state and the Web A IndexedDB state, extracting both the
   numeric id and the active `usernames[]` entry. The numeric guard still
   requires `8802473181` and the matching username; mismatch/unverified stays
   refused.
2. **Gateway probe double parse**. `BrowserRuntime.probe()` re-parsed the
   already-parsed `BotIdentity` returned by `BrowserRunner.read_bot_identity()`,
   turning it into `none`, so status/auth-status always reported
   `bot_identity.verified=false`. The probe now compares the returned verdict
   directly.
3. **Sender id (Web A DOM)**. Web A places the sender avatar as a sibling
   wrapper in `.sender-group-container`, outside the message node
   `[data-message-id]`. Extraction now resolves the sender `[data-peer-id]`
   from that group (excluding poll voter avatars inside the message bubble),
   so bot messages report `sender_id=8802473181` and own messages remain
   `null`.
4. **Inline buttons (Web A DOM)**. Web A renders the inline keyboard as a
   direct non-`.message-content` child of `.message-content-wrapper`
   (`div.JfgqLeFe` / `div.KFQUc8W5`) containing `<button class="Button ...">`;
   the old `reply-markup`/`InlineButtons`/`inline-buttons` selectors matched
   nothing. New structural selectors detect all 9 shop buttons while keeping
   poll/action buttons excluded; painted oracle counts them and both
   click-by-text and click-by-index work.
5. **Web A chat surface and deep link**. `CHAT_TITLE_SELECTORS` now includes
   `.ChatInfo .fullName` (Web A header is `<h3 class="fullName">Тестовая</h3>`)
   and the canonical Web A hash mapping (`#-1005778012842`) plus the newer
   browser resilience harness pieces present on the repository feature branch
   were brought onto this branch (base `756de6e6d` lacked them).

## Live gateway

- PID: `3352764` (PPID 1), detached `browser_gateway serve --headless --log-level INFO`
- CWD: `/scratch/worktrees/b09e23f3a1543f6e/GATEWAY-WEBA-IDENTITY-01`
- Durable profile: `/home/node/.local/share/AdminbotE2E/profile` (preserved, not reset/cleared)
- Old gateway PID `1580608` (old worktree) stopped gracefully first; no second Chromium on the profile.

Resulting status (`status.json`, `auth-status.json`):

- `state=authenticated`, `lifecycle=authenticated`, `reason=composer_visible`
- `profile_persistence=persisted`, `page_peer_id=-1005778012842`, `page_url=https://web.telegram.org/a/`
- `identity.verified=true`, `source=user_auth`, `expected_user_id=9191771888`
- `bot_identity.verified=true`, `source=tt-global-state`, `expected_bot_id=8802473181`,
  `bot_id_matches=true`, `username_matches=true`

## Live canonical chat actions («Тестовая», chat -1005778012842)

All requests through canonical gateway CLI; all messages preserved (no cleanup/delete, no Stars/payment).

1. `send-shop.json` — `send --text "/shop"` → ok, `message_id=1417` (rendered as `/shop@PERMsoc_bot`).
2. Bot replied with shop panel `message_id=1418`, `sender_id=8802473181`, with 9 inline buttons
   (`Личность`, `Поручения`, `Модерация`, `Аватар`, `Генерации`, `Мои покупки`,
   `История услуг`, `Мои активные услуги`, `Закрыть`). `messages-after-shop.json`
3. `click --message-id 1418 --text "Мои покупки"` (`request_id=live-weba-shop-mine-01`) → ok
   (`click-mine.json`). This is a personal surface: the public group message stayed unchanged
   and the bot private chat showed an unread indicator (`messages-after-click-mine.json`).
4. `click --message-id 1418 --text "Личность"` (`request_id=live-weba-shop-personality-01`) → ok
   (`click-personality.json`). Message 1418 was **edited in place** to the personality panel
   (`«Личность»` + buttons `Изменить личность`, `Предложить через голосование`, `← Назад`, `Закрыть`).
   `messages-after-personality.json`, `screenshots/weba-shop-personality.png`
5. `click --message-id 1418 --index 2` (`request_id=live-weba-shop-back-index-01`) → ok
   (`click-back-index.json`). Button index click («← Назад») **edited message 1418 back**
   to the main shop panel. `messages-after-back.json`, `screenshots/weba-shop-back-main.png`
6. Final read (`messages-final.json`): messages 1417 (own, `sender_id=null`) and 1418
   (bot, `sender_id=8802473181`, main shop panel) intact.

## Checks

- `/scratch/oc-abvenv312/bin/pytest -q tests/test_telegram_e2e_browser_resilience.py tests/test_test_environment_registry.py`
  → `87 passed, 1 warning` (`pytest-resilience-and-registry.txt`)
- Live DOM probe verification (`dom-probe-verify.txt`):
  bot identity `8802473181 / PERMsoc_bot / tt-global-state` verified; message 1416/1418
  `senderId=8802473181`, `buttons=9`, 9 painted captions; message 1407 poll sender id corrected
  to bot id instead of poll-voter id.

## Honest gaps / notes

- No real Stars/payment/purchase flow was invoked, and no poll vote was cast (safe free checks only).
- `screenshot` response metadata still returns `chat_title: null` (pre-existing field in the
  browser runner); `status`/`diagnose` report `chat_title: "Тестовая"` and the copied screenshot
  visibly shows the canonical chat.
- The branch base `756de6e6d` did not contain the audited newer browser-harness code (bot
  identity, sender id, Web A URL mapping, resilience ledger/tests); those existing repository
  files plus the Web A DOM fixes above are included in this candidate.
