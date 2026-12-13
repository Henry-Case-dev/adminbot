# F6 admin orders / active actions — independent visual executor

Status: **functional checks PASS (69/69)**; **7 visual findings** (6 minor,
1 medium) and one info note. Not a deployment, not DONE, not a visual
approval.

## Candidate binding

- Candidate: `265d49c0bafb78a5fa3065f93a3d5523807225b5`, tree
  `82a8abd84f35b6842db463fac5a801eac6bc70c8`.
- Product code: `46d43fe97cf99bc7dc1908ffe6ff45b7016325fd`, tree
  `b9a56b07b3b56807ac082c49a78161bd29a53ff3`.
- `git diff --quiet 46d43fe9 265d49c0 -- . ':(exclude)evidence' ':(exclude)tests'`
  → product code unchanged. The only non-evidence delta is the one-line
  test oracle `tests/support/virtual_semantic_scenario.py` (free-vote CTA).
- `git diff --quiet 265d49c0 HEAD -- . ':(exclude)evidence'` → true;
  `binding.json` records the worktree HEAD/tree at execution.

## Real stack and seed

Reused the committed real-backend harness: real `web.app.create_app`, real
`web/api/shop.py` admin routes, real `OrderService`, `ShopPaymentService`,
`ActionGrantsPort`, `ShopVoteLifecycle`, `ShopConfigResolver`, real SQLite
order/vote/control stores. Simulated only external boundaries: Telegram/Stars
invoice/refund API, effect queue/grants worker, task planner, L1 transport,
chat directory boot shim.

Seed through real services (`_exec/admin_stack.py`):

| Order | State | Amount | Buyer |
|---|---|---|---|
| personality | paid | 25 ★ | @member |
| personality | executing | 25 ★ | @member |
| personality | delivered | 25 ★ | @member |
| task | authorized_unpaid (admin_bypass) | — | owner |
| personality | awaiting_payment | 25 ★ | @member |
| personality | refunded (real outbox + reconcile) | 25 ★ | @member |
| avatar | executing (admin_bypass) | — | owner |
| personality | cancelled | 25 ★ | @member |

Active actions: 3 real moderation grants (mute/ban/media_restrict capability
in the grant scope), 3 real managed directives (personality/task/avatar), the
paid-order grants and the global avatar grant; emergency switch initially
`работает` (generation 0).

## Results

| Scenario | Result |
|---|---|
| Orders list: 8 rows, status labels, buyer @member/you, amounts 25 ★; free rows no amount; filters executing/avatar/empty; 1440 | PASS |
| Order detail: buyer, order id, refundable 25 ★, long content, history/ledger blocks | PASS |
| Active actions: 15 rows, 3 moderation, 3 directives, initiator labels @member/you, emergency `работает` | PASS |
| Emergency stop A→B: `остановлено`, resume enabled, generation 0→1, real stop API 200, **11 grants revoked**, actions 15→4 | PASS |
| Resume: `работает`, stop enabled, generation 1→2 | PASS |
| Stale-generation error: server bumped to generation 4, UI stop with old token → HTTP 409, notice «Не удалось включить аварийную остановку.» | PASS |
| Responsive 1440/1280/390/320 orders+actions: no horizontal overflow (`scroll-area` width = client width); 320 uses vertical inner scroll, bottom screenshots included | PASS |
| Browser Use independent: desktop orders/detail/actions and mobile 390 orders/detail/actions, own browser/profile | PASS |

Screenshots: `screens/` (19 Playwright + 6 Browser Use). Raw:
`admin-run.json` (checks, network bodies, console, final API state),
`seeded-state.json`, `browseruse-results.json`, `_exec/` scripts.

## Visual findings

1. **actions-duplicates (medium).** Active actions lists both order grants and
   directives for the same logical work: 15 rows = 5 `Платное поручение`
   grants + 3 `Поручение` directives (plus 3 moderation, avatar), so
   personality/task appear twice and KPI «Активные 15» counts both.
   `screens/actions-1440.png`.
2. **detail-raw-financial-enum (minor).** Detail prints raw
   `stars_paid`/`refunded`/`admin_bypass`/`awaiting_payment`/`none`.
   `screens/order-detail-paid-1440.png`.
3. **detail-duration-seconds (minor).** Detail prints `21600 с` instead of a
   human term. Same screenshot.
4. **scope-numeric-chat (minor).** Orders list/detail and emergency banner
   print `Чат -1005778012842`; action rows use the chat title. Inconsistent
   scope labels. `screens/orders-1440.png`.
5. **free-amount-absent (minor).** Free/admin orders (task, avatar) show no
   amount in the list; only paid rows show `25 ★`.
   `screens/orders-1440.png`.
6. **avatar-action-mislabeled (minor).** The avatar grant (`identity_change`)
   renders as `Временная личность` in active actions, while the avatar order
   is correctly `Сменить аватар`. `screens/actions-1440.png`.
7. **moderation-action-not-named (minor).** Three moderation grants render as
   three identical `Модерация · ограничение` rows; mute/ban/media_restrict
   are not named in the UI (the distinction lives only in the grant scope).
   Same screenshot.
8. **Info:** emergency stop revoked the 11 chat grants; three directives and
   the global avatar grant remained and the switch resumed. This is the real
   stop effect, not a data bug.

## Gaps

- External boundaries are simulated (Telegram/Stars/refund API, queue/worker,
  planner, L1); this is not a real Telegram or production-PG run.
- Non-shop boot calls produce console 503/500/404 (memory/config endpoints);
  `page_errors=[]`. They are not shop failures.
- 320 px content is reachable through the admin inner vertical scroll;
  the initial screenshot shows the first viewport, bottom screenshots show
  the rest. No horizontal overflow was measured.
- No live model, no real Stars spend, no deployment.

No visual approval / DONE; evidence for the final Reviewer.
