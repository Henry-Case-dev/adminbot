# F6 admin UI fix — real-backend visual re-run

- Candidate: `70a34a62db228831c9209329a904a34441e6eb29`
  (tree `48880cc89af303e7b97871d70cf917c112d42e60`)
- Base: admin visual evidence at `18e9369fd` / product `46d43fe9`; this is the
  admin-only UI fix on top.
- Stack: real `web.app.create_app`, real `web/api/shop.py` admin routes, real
  `OrderService`, `ShopPaymentService`, `ActionGrantsPort`, `ShopVoteLifecycle`,
  `ShopConfigResolver`, real SQLite order/vote/control stores. Simulated only
  Telegram/Stars/refund API, effect queue/grants worker, task planner, L1 and
  the chat-directory boot shim.
- Seed: directives now carry the buyer's `order_id`; terminal-order grants are
  not active work; active actions collapse grant+directive for the same order.

## Playwright checks

- **79/79 passed** (`admin-run.json`).
- Active actions: **7 rows = KPI 7** (3 moderation, 3 order-linked directives,
  1 distinct executing order grant). No grant is rendered for a directive's
  order; no duplicate order rows.
- Moderation: `Мут`, `Бан`, `Запрет медиа`, each with target `@u5005`.
- Avatar directive: `Смена аватара`; personality: `Временная личность`;
  task: `Поручение`.
- Order detail: `Оплачено звёздами` / `Возвращено` /
  `Административный запуск`, duration `6 часов` (not `21600 с`), scope
  `Чат: Тестовая (isolated executor)`.
- Orders list: paid `25 ★`; free/admin `Административный запуск`; no empty
  amount; chat-title scope.
- Responsive 1440/1280/390/320: no horizontal overflow.
- Emergency stop/resume/stale 409: no regression; after stop 3 directives
  remain (the avatar authority is folded into its directive).

## Browser Use

Independent browser/profile (`browseruse-results.json`):
- Desktop 1440: actions 7 / KPI 7, correct labels above, detail human values.
- Mobile 390: actions 7, horizontal overflow 0.
- Screens: `screens/browseruse-*.png` (desktop+mobile actions/orders/detail).

## Residual

- External boundaries simulated (Telegram/Stars/refund, queue/worker, planner,
  L1); no real Telegram/PG/Stars run.
- Non-shop boot endpoints emit the known harness 503/500 (config keys, chat
  lore) and do not affect the shop/admin surface.
- No deploy, DONE, visual approval or `visual_review`; Reviewer must re-check
  the exact candidate.
