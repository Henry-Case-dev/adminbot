# MODERATION-RELEASE-INTEGRATION-01 — visual evidence on exact 1fa059a (2.58.348)

Non-author visual executor, 2026-12-14. Product, tests, source, queue, production
and old evidence were read-only; only new files below
`evidence/moderation-release-integration-348/` were written. No deploy, real
Telegram/Stars, or owner browser was used.

## Exact identity

| Item | Value |
|---|---|
| Candidate / deployed product | `1fa059a40d4d141e78821edc6cba1ba034c58bac` |
| Candidate tree (evidence-only child commit) | `d2c0688fcff0e81d217373e378ddde69105a63bb` |
| Product code commit | `0e2edcdda0adadb97ca119e54da4aecea3046df9` |
| Code tree | `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77` |
| Version (`APP_VERSION`) | `2.58.348` |
| Worktree / branch | `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-348-EXEC` / `evidence/moderation-release-integration-348` |
| Product worktree status | clean except this new evidence directory (`git status --porcelain --untracked-files=all` had 0 other lines after capture) |

Machine-readable identity: `IDENTITY.json`, `identity.txt`; source equivalence
map: `source_equivalence.json`; exact commands: `checks/commands.txt`; raw
JSON/screenshots and SHA256SUMS are in this directory.

## Scope coverage on 1fa059a

### 1. `Telegram: подтверждение и отмена оформления аватара и поручения`

Rendered from the real product handler/service path (`handlers/shop_panel.py`,
`services/shop_panel.py`, `ShopPaymentService`, real SQLite order store,
virtual Telegram transport `tests/test_shop_panel.py` FakeBot/FakeCallback/
FakeMessage). Every card text/keyboard is the actual object emitted by product
code; the HTML is a clearly labelled local Telegram-like reconstruction (see
banner on every image), **not** the official Telegram client.

- 11 cards × 2 widths (360×800, 1024×900) = 22 PNG in `panel/png/`; raw cards
  in `panel/cards.json` + `panel/json/*.json`; Playwright checks in
  `panel/checks.json` (22/22 scenarios PASS, 20/20 product-state assertions
  PASS).
- Avatar member: confirm card (fixed 80 ★, «Изображение: выбрано», scope
  «во всех чатах», all-chat warning, buttons «Подтвердить и оплатить»/
  «← Назад»/«Изменить»/«Отмена»), cancel result («Оформление отменено.»,
  session closed, 0 orders / 0 invoices), confirm result («Ожидаю оплату.»,
  invoice 80 ★, order `awaiting_payment`).
- Avatar owner: confirm card shows «Стоимость: Бесплатно» + «Получить
  бесплатно»; confirm result «Запущено», 0 invoices, order
  `authorized_unpaid` / `admin_bypass`.
- Task member (periodic plan, 50 ★): confirm card shows the real schedule
  preview (`Срок: каждые 2 минуты, 3 раза, последний запуск по расписанию
  14.12 10:06 UTC`, `Масштаб: ≈ 3 запуска по расписанию…`), honest paid
  conditions; cancel result has 0 orders / 0 invoices; confirm result
  «Ожидаю оплату.» with one 50 ★ invoice and order `awaiting_payment`.
- Task owner: confirm card shows «Стоимость: Бесплатно» and free-task
  conditions (no payment/Stars wording); confirm result «Поручение принято. /
  Запущено», order `authorized_unpaid` / `admin_bypass`, queue job enqueued,
  0 invoices; cancel result has 0 orders / 0 invoices.
- All 22 rendered scenarios: zero document/body/overflow-node overflow, real
  `<button type="button">` controls not clipped, expected text/buttons present,
  clicks delivered, zero internal tokens/service hex IDs.
- **Observed separate finding (product read-only, not hidden):** with tiered
  avatar pricing the first confirm click from the preview card is rejected with
  «Условия изменились. Проверьте новую карточку и подтвердите ещё раз. Звёзды
  не списаны.» (the preview view embeds a fingerprint before `session.tier_id`
  is saved; the next re-rendered card has the matching fingerprint). No order
  or invoice is created by that rejected click. Raw observation:
  `panel/cards.json` → `scenarios.avatar-member-tiered-observation`. The main
  avatar cards above use the supported fixed-price configuration (80 ★).

### 2. `Магазин и Mini App: расписание, недостижимый срок и оформление аватара`

- Candidate-bound buyer refusal state for `task_schedule_unreachable` at
  main `/web/#/shop` **320/390/1280** and compact `/web/shop` **390**, driven by
  real `web.app.create_app` + real shop routers/`ShopPaymentService`/
  `OrderService`/`SQLiteShopStore`/catalog/ACL; only external Telegram/Stars/
  settings-storage and the task planner (LLM) are simulated.
- Task is configured fixed 7 ★ for the member, so the paid path returns and
  displays the canonical `services.shop_panel.checkout_error_text`:
  «Срок расписания уже не совпадает с планом: успевает 1 из 3 запусков.
  Подтвердите обновлённое расписание — звёзды не списаны.»
- Response captured: HTTP 200, `status=offer_unavailable`,
  `reason=schedule_unreachable`, message equals the visible
  `[data-shop-checkout-notice]`; modal remains open with confirm enabled; no
  page/body/overflow-node overflow; zero internal tokens/hex IDs; 0 invoices,
  all orders remain `quoted`, payment null, ledger empty, balance 0.
- Screenshots: `web/png/task-schedule-unreachable-{main-320,main-390,main-1280,compact-390}.png`
  and `…-modal.png`; raw DOM/responds in `web/json/results.json`; HTML snapshots
  in `web/html/`.
- Also freshly rendered candidate-bound avatar modal at 320/390/1280 and
  compact 390 (`web/png/avatar-modal-*.png`): CTA «Пришлите фото в чат»
  disabled, 0 file inputs, all-chat warning, no overflow/tokens.
- Source equivalence (`source_equivalence.json`): existing
  `evidence/shop-exact70-web-bu-347-r2` avatar/task modal evidence is
  source-equivalent for `web/index.html`, `web/static/app.css`,
  `web/api/shop.py` and shop service/catalog/context/config (byte-identical);
  `web/app.js` differs only in 3 unrelated model-settings default labels
  (lines 33004–33008), not shop code. Existing
  `evidence/shop-calendar-exec-r13` schedule-preview evidence is **not**
  source-equivalent (preview/paid conditions changed); fresh candidate-bound
  schedule preview cards are included in `panel/` (`task-member-confirm-preview`,
  `task-owner-confirm-preview` at 360/1024).

### 3. `Telegram: оформление модерации, цель бана и ограничения медиа`

- `moderation/`: fresh candidate-bound render of the real-L1 S5 p2 moderation
  cards (media restriction, target `@u6003`/Сергей, 2 days, 75 ★, poll 3/0,
  applied, until `16.12.2026 11:38 UTC`) using current candidate renderers
  (`shop_panel.intake_view`, `ShopVoteLifecycle._send_control`/`_result_facts`,
  `telegram_markup`) and S5 facts copied with hashes from existing
  `evidence/moderation-fix-d08e-r3` (`source_facts/moderation_s5_p2.json`).
  3 cards × 2 widths = 6 PNG; 6/6 Playwright checks PASS; message content
  equals old `release-2.58.347-tg-visual` cards (`all_message_content_equal=true`).
- `moderation/ban_unban/`: candidate-bound mapping of existing owner-ban/unban
  cards (finite ban @u11 1 hour, indefinite ban @u12, «Разбанить @u11?»
  preview, actual captured unban result): 4 cards × 2 widths = 8 PNG; 8/8
  checks PASS. Current `shop_panel.intake_view` reproduces the captured preview
  text/buttons exactly; vote lifecycle/result and `telegram_markup` files are
  byte-identical to existing `moderation-owner-ban-347-r2` candidate (raw
  reports in `evidence/moderation-owner-ban-347-r2`).
- Moderation UI files changed after 2.58.347, so old 347 screenshots are not
  treated as exact-candidate proof; these fresh renders with current code are
  the 1fa mapping. Details in `source_equivalence.json` and
  `moderation/cards.json`, `moderation/ban_unban/cards.json`.

## Checks summary

| Area | Result | Raw |
|---|---|---|
| Panel render | 22/22 scenarios PASS; 11 cards × 360/1024; overflow 0; internal tokens 0; clicks delivered | `panel/checks.json`, `panel/json/*.json` |
| Panel state invariants | 20/20 PASS (cancel no order/invoice; confirm statuses/invoices/queue truthful) | `panel/cards.json` |
| Web/Mini App refusal | 4/4 runs PASS; canonical text matches response; order quoted, invoices 0, ledger empty, balance 0, overflow 0, tokens 0 | `web/json/results.json` |
| Avatar modal web | PASS at main 320/390/1280 and compact 390 | `web/json/results.json` |
| Moderation cards | 6/6 PASS; old content equal true | `moderation/pw/checks.json`, `moderation/cards.json` |
| Moderation ban/unban mapping | 8/8 PASS; current intake_view verifies 3 preview cards | `moderation/ban_unban/checks.json` |
| Product worktree untouched | PASS (0 non-evidence status lines) | `checks/commands.txt` |

## Reproduction

See `checks/commands.txt` for exact commands. All scripts use the exact
worktree through `EXEC_PRODUCT_ROOT`/`Path(__file__)` and write only under
`evidence/moderation-release-integration-348/` (web stand uses a disposable
`/tmp/opencode/mod-348-web-root` removed after capture). Chromium versions used:
Playwright `/usr/bin/chromium` 156.0.8078.129 (panel, web, ban cards) and
Playwright bundled 160.0.8195.19 (moderation cards).

## Honest gaps / limits

1. **Not the official Telegram client.** All Telegram surfaces are local
   Chromium renders of actual product text/buttons (virtual Telegram transport),
   clearly labelled on every card; no official client/WebView rendering and no
   real Telegram/Stars delivery.
2. **Panel transport/effects.** Panel states use the project's virtual test
   transport (`tests/test_shop_panel.py` FakeBot/FakeCallback/FakeMessage) with
   real handlers/service/SQLite store. Avatar `setMyProfilePhoto` and task
   directive execution are not run; task owner confirm only verifies the real
   enqueue (`FakeQueue`) and `authorized_unpaid` status.
3. **Web refusal scope.** Canonical refusal UI was captured for the paid member
   path (task 7 ★); the source-level free/owner branch in `web/app.js` shows its
   generic neutral notice instead of the server sentence and was not used as
   canonical-refusal evidence. No real Stars payment occurred.
4. **Moderation facts reuse.** Media-restriction cards use existing real-L1 S5
   p2 facts (product `74fcbadc`, 2.58.346) rendered by 1fa code; no new live LLM
   run on 1fa was performed. Ban/unban mapping reuses existing captured
   owner-ban raw cards and verifies current `intake_view`/byte-identical vote
   renderers; the unban result text is the existing captured product result.
5. **No Browser Use engine** was used; rendered checks are Playwright Chromium
   only (DOM, overflow, tokens, buttons, screenshots).
6. **Glyph substitution.** In local HTML `⭐` is displayed as `★` because the
   container lacks a color-emoji font; captured product text/JSON keeps `⭐`.
7. **Tiered avatar first-confirm behavior** described above is an observed
   product behavior outside the fixed-price visual cards; no product change
   was made (executor is read-only on product).

## Russian outcome

На exact candidate `1fa059a` (2.58.348, code `0e2edcdda`, tree `6865f72d…`)
собраны и отрендерены три заявленных визуальных объёма. Для Telegram-панели
аватара и поручения показаны подтверждение, отмена и результат для участника
и владельца на 360 и 1024 (11 карточек, 22 скриншота, 22/22 PASS, 20/20
проверок состояния: отмена не создаёт заказ/счёт, подтверждение правдиво
отражает `awaiting_payment`/`authorized_unpaid` и счёт/очередь; переполнения
и внутренних токенов нет). Для web/Mini App отрендерен покупательский отказ
`task_schedule_unreachable` на 320/390/1280 и compact 390 с каноническим
текстом «успевает 1 из 3 запусков… звёзды не списаны», без счёта, списания и
overflow; дополнительно снята модалка аватара и подтверждена эквивалентность
старой web-модалки (кроме неотносящихся строк в `app.js`), а старое
расписание-превью заменено свежими карточками. Для модерации заново
отрендерены preview/confirm/result (медиа-ограничение, цель `@u6003`, 75 ★,
3/0) и ban/unban-карточки (finite/indefinite ban, unban preview/result) с
проверкой текущим `intake_view`; содержимое совпадает со старым evidence.
Ограничения: это локальные реконструкции, не официальный клиент Telegram;
реальные Telegram/Stars/деплой не использовались; для тарифного аватара
обнаружен отдельный продуктовый нюанс первого подтверждения (зафиксирован в
`panel/cards.json`, продукт не менялся).
