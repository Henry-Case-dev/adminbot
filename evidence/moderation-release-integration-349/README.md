# MODERATION-RELEASE-INTEGRATION-01 — visual evidence on corrected candidate 574df719d (2.58.348)

Non-author visual evidence executor, 2026-12-14. Product, tests, workflow,
production and old evidence were read-only; only new files below
`evidence/moderation-release-integration-349/` were written. No deploy, real
Telegram/Stars or owner browser was used.

## Exact identity

| Item | Value |
|---|---|
| Candidate (integration product) | `574df719dcb18626f828e258c708552105e5e026` |
| Candidate tree | `43074a2a32bef6640a337727af7642261c121f6e` |
| Version (`APP_VERSION`) | `2.58.348` (no version bump) |
| Worktree / branch | `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-349-EXEC` / `evidence/moderation-release-integration-349` |
| Included product fixes | moderation media scope (`9b25333a9`, `ae9d681db`), numeric target continuation (`47c75fefd`), tiered avatar first confirm (`19aa819fb`), retention fix (`40553fdcc`) |
| Product worktree status | clean except this new evidence directory (`git status --porcelain --untracked-files=all` had 0 other lines) |

Machine-readable identity: `IDENTITY.json`, `identity.txt`; source/reuse map:
`source_equivalence.json`; exact commands: `checks/commands.txt`; SHA-256:
`SHA256SUMS`. All card renders are **local Chromium reconstructions of actual
product text/buttons, clearly labelled, not the official Telegram client**.

## Closure of prior Reviewer findings (old candidate 1fa059a40 / 348)

### B1 — tier-priced avatar first confirm (FIXED in `19aa819fb`, re-proven on 574)

Re-rendered through the real `handlers/shop_panel.py` + `services/shop_panel.py`
+ `ShopPaymentService` + SQLite order store with the project's virtual Telegram
transport (`tests/test_shop_panel.py` FakeBot/FakeCallback/FakeMessage), using
tier pricing 1 час = 5 ★, 24 часа = 15 ★ and the real rendered callback format
`sp:c:<token>:<price>:<fingerprint>`:

- **Member first click from rendered preview:** 5-part callback with price
  `15` and a fingerprint; no stale/warning alert; exactly 1 invoice of 15 ★;
  exactly 1 order `awaiting_payment`, `actual_price_xtr=15`, resolved `tier_id`
  saved from preview. Result card «Ожидаю оплату.».
- **Owner first click from rendered preview:** callback price `0`; no stale
  alert; 0 invoices; 1 order `authorized_unpaid` / `admin_bypass`; execution
  queued; result «Запущено».
- **Stale negatives:** changed price (15→16) → alert «Условия изменились…»,
  zero orders/invoices, refreshed card shows 16 with a new callback; changed
  tier id → alert «Услуга временно недоступна: этот тариф больше недоступен.»,
  zero orders/invoices; changed tier term (24ч→2ч) → alert «Условия
  изменились…», zero orders/invoices.
- **Cancellation:** member and owner tier-priced cancel leave 0 orders and
  0 invoices, terminal text «Оформление отменено.».
- **Task states:** member paid 50 ★ confirm creates one invoice and
  `awaiting_payment`; owner free confirm creates 0 invoices,
  `authorized_unpaid`/`admin_bypass` and queues one job; member/owner cancel
  create 0 orders/invoices.
- **Renders:** 13 cards × 360×1024 / 1024×1024 = 26 PNG, 26/26 Playwright
  scenarios PASS, 35/35 state assertions PASS (`panel/checks.json`,
  `panel/cards.json`).

### B2 — independent Browser Use on web/Mini App refusal (CLOSED on 574)

- **Playwright driver:** real product stand (real `web.app.create_app`, shop
  routers/service/store/catalog/ACL; external Telegram/Stars/settings and task
  planner LLM boundary simulated) at main 320/390/1280 and compact 390:
  **4/4 runs PASS** (`web/json/results.json`, 12 PNG in `web/png/` including
  avatar modal).
- **Independent Browser Use driver (NOT Playwright):** ran in this executor's
  Browser Use MCP (`browser_exec`/`browser_screenshot`, own Chromium temp
  profile) on a fresh isolated stand for **main 1280×900, main 390×844 and
  compact 390×844**: **3/3 runs PASS, 25/25 checks each**; 6 raw PNG screenshots
  + `web/browser_use/results.json` + `web/browser_use/raw_exec_log.json`; scenario
  script `scripts/browser_use_web_scenario.py`.
- In every run the canonical server sentence is shown as the visible
  `[data-shop-checkout-notice]` (`role=status`) and equals the HTTP 200
  `offer_unavailable`/`schedule_unreachable` response message; modal stays
  open with confirm enabled; zero page/body/overflow-node overflow, zero
  clipped buttons, zero internal tokens/hex IDs; order remains `quoted` with
  `payment=null`, 0 invoices, empty ledger, balance 0; planner was called with
  the natural task text.

## Scope 1 — `Telegram: оформление модерации, цель бана и ограничения медиа`

- **`moderation/`**: 9 cards × 360×1024 / 1024×1024 = 18 PNG, 18/18 PASS.
  - Whole-media preview/confirm/result from real-L1 S5 p2 facts (target
    @u6003/Сергей, 2 days, 75 ★, poll 3/0, applied, until 16.12.2026 11:38 UTC)
    rendered by current 574 code; normalized content equals old 348 cards
    (`all_whole_media_content_equal=true`). Preview additionally verified by
    candidate `intake_view` reproducing S5 p2 text/buttons exactly.
  - Photo-only and photo+video previews are freshly rendered through the real
    panel handler + durable `ShopModerationIntake` preview (75 ★, 2 days):
    «Запретить @u6003 отправлять только фото…», «…только фото и видео…»;
    generic media says «отправлять медиа».
  - Confirm cards use current `ShopVoteLifecycle._send_control` with
    `moderation.build_intent`/`build_question` (poll question names only
    restricted kinds) and 75 ★ paid terms (+ «Отменить предложение» button).
  - Result cards use current `_result_facts`/`_render_factual_fallback` +
    `telegram_markup`: «Действие: Запрет только фото.» and «Запрет только фото
    и видео.» (whole media remains «Запрет медиа»), target/term/end/votes.
- **`moderation/ban_unban/`**: 4 cards × 2 widths = 8 PNG, 8/8 PASS.
  - Finite ban (1 hour) and indefinite ban: freshly rendered through real
    panel handler + durable intake preview, owner-free target @u6003,
    «Начать голосование»/«Изменить»/«Отмена».
  - Unban preview: existing captured product card
    (`moderation-owner-ban-347-r2`) verified exactly by current `intake_view`;
    unban result: existing captured product result kept with renderer hash
    record (media-scope changes do not alter unban path).

## What was reused vs re-rendered

- **Fresh on 574:** all panel cards, all moderation media cards (including
  subset preview/confirm/result), fresh finite/indefinite ban previews, all
  Playwright web renders + avatar modal, all Browser Use web renders.
- **Reused inputs:** real-L1 S5 p2 facts (`source_facts/moderation_s5_p2.json`,
  hashes recorded, real-L1 from `moderation-fix-d08e-r3`), unban raw capture
  (`evidence/moderation-owner-ban-347-r2`), committed web stand
  (`evidence/epic-lp-final-release/rendered/_exec/server_stack.py`).
- Old 1fa/348 screenshots are not treated as candidate proof.

## Honest gaps / limits

1. **Not the official Telegram client.** All Telegram cards are local
   Chromium renders of actual product text/buttons; no official client/WebView
   rendering and no real Telegram/Stars delivery. Local HTML shows `⭐` as `★`
   because the container lacks a color-emoji font; captured product text keeps
   `⭐`.
2. **Panel transport/effects.** Virtual Telegram test transport with real
   handlers/service/SQLite; avatar `setMyProfilePhoto` and task directive
   execution are not run (owner confirm verifies real enqueue and
   `authorized_unpaid`).
3. **Web stand boundaries.** Real app/routers/service/store/catalog/ACL;
   external Telegram/Stars/settings storage and task planner LLM are simulated.
   Browser Use uses its own local headless Chromium, not official Telegram
   WebView; no real payment occurred.
4. **Moderation facts.** Subset media confirm/result use the real candidate
   renderers with controlled fixture vote facts (same 75 ★ / 2 days / 3-0 /
   applied shape) and real intent builder; no live LLM run or live vote was
   performed on 574. Whole-media uses existing real-L1 S5 p2 facts.
5. **No deployment/workflow changes** were made by this executor.

## Russian outcome

На исправленном кандидате `574df719d` (2.58.348) собраны и заново
отрендерены все три визуальных объёма. **B1 закрыт:** первый клик по реальной
кнопке `sp:c:<token>:15:<fingerprint>` тарифного аватара из отрендеренного
превью проходит без ложного предупреждения — участнику создаётся ровно один счёт
15 ★ и заказ `awaiting_payment`, владельцу — ноль счетов и заказ
`authorized_unpaid`/`admin_bypass` с постановкой в очередь; устаревшие изменения
цены/тарифа/срока отклоняются с нулём заказов и счетов; отмена не создаёт
заказ/счёт (26/26 сценариев, 35/35 проверок состояния). **B2 закрыт:** отказ
`task_schedule_unreachable` снят независимым **Browser Use** (собственный
Chromium, не Playwright) на main 1280, main 390 и compact 390 — 3/3 PASS,
25/25 проверок в каждом, 6 сырых скриншотов и JSON/лог; Playwright-прогон
дополнительно 4/4 PASS. По модерации заново сняты медиа-ограничения для всех
медиа, только фото и фото+видео (preview/confirm/result, 18/18 PASS; текст
«только фото» / «Запрет только фото» без расширения до всех медиа) и карточки
бана/разбана (8/8 PASS). Ограничения: локальные реконструкции, не официальный
клиент Telegram; реальные Telegram/Stars/деплой не использовались; для
модерации повторно использованы real-L1 факты S5 p2 и старое сырьё разбана с
проверкой текущим кодом, новых live-LLM прогонов на 574 не было.
