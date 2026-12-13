# Independent executor — rendered web / Mini App acceptance

Status: **functional PASS (133/133 checks)**; **one visual-scope finding**
(see below). Not a deployment, not a DONE declaration, not a substitute for
the independent Reviewer.

## Candidate binding

- Worktree HEAD at execution start: `53602fccdb93bfb69b1c921d8ef50f70a7d29447`
  (evidence commit), tree `a23a7eacadcb73ba25d16a0507537b2d3fd7969f`.
- Product candidate: `46d43fe97cf99bc7dc1908ffe6ff45b7016325fd`, tree
  `b9a56b07b3b56807ac082c49a78161bd29a53ff3`.
- `git diff --quiet 46d43fe9 HEAD -- . ':(exclude)evidence/epic-lp-final-release'`
  → identical. `harness/check_candidate.py` was run in a temporary clean
  detached worktree at `53602fcc` (because the new evidence files are
  untracked here) and printed `code_matches_product=True`, `dirty=False`,
  `CANDIDATE-BOUND OK`.
- Raw binding/logs: `rendered-run.json` (`binding`), `virtual/candidate-check.txt`,
  `_exec/` scripts. The temporary clean worktree was removed after the check.

## Environment and real stack

Served `web.app.create_app(cache)` at `127.0.0.1:8831` with the **real**
`web/api/shop.py` / `web/api/shop_votes.py` routers, real
`ShopPaymentService`, `ShopModerationIntake`, `OrderService`,
`SQLiteShopStore`, `ShopVoteStore`, `ShopConfigResolver` and `ShopCatalog`.
Isolated synthetic data only; no production writes, no real Stars.

Isolated external boundaries (disclosed, not product logic):

- Telegram Bot API invoice/member/delivery: fake bot (`FakeBot`).
- Stars successful-payment result: injected through the real
  `ShopPaymentService.handle_successful_payment` boundary (no real spend).
- effect queue/grants, task-plan compiler (deterministic planner stub).
- L1 intent transport: frozen typed payload; **no LLM key exists in this
  container**, so live semantic parsing is not claimed here.
- chat directory (`/api/access/me`, `/api/access/chats`) and empty
  `/api/config` boot shell, marked `X-Executor-Shim: access-boot|config-boot`.
  They never supply prices, availability, ACL or orders.

Commands (from the worktree):

```bash
python -m pytest -q tests/test_shop_web.py           # 68 passed (sanity)
python evidence/epic-lp-final-release/rendered/_exec/real_backend.py \
  --port 8831 --root /scratch/temp/epic-lp-final/web-46d43fe/backend
EXEC_ROOT=... EXEC_OUT=... EXEC_CANDIDATE=... EXEC_TREE=... \
  python evidence/epic-lp-final-release/rendered/_exec/web_acceptance.py
```

Screenshots: `screens/` (27 Playwright + 6 Browser Use). Raw JSON:
`rendered-run.json` (network bodies redacted of initData/payload, console,
page errors, boot errors, final order/DB state), `session-payload.json`,
`db/shop-state.sql`, `db/vote-state.sql`. Browser Use used its **own**
browser/profile; results are in `browseruse-results.json`.

## Functional matrix (all PASS)

| Area | Actual observed |
|---|---|
| Owner storefront, fixed/tiered | 6 cards; one «Бесплатно» per price; no public price, «Для вас» or «привилегия владельца» |
| Owner personality/task/generation | summary «Бесплатно»; CTA «Изменить личность» / «Запустить поручение» / «Получить пакет»; orders `admin_bypass`, no payment/invoice |
| Owner avatar | modal CTA «Установить аватар», «Бесплатно», no public 5/15 ★; confirm not exercised (file-upload payload seam, gap) |
| Owner moderation / personality_vote | real preview `free=true`, `price_xtr=0`, `effective_price_xtr=25`, one «Бесплатно»; CTA «Начать голосование»; confirm `free_authorized`, `invoice_sent=false`; DB `admin_bypass`, no ledger/invoice; notice «Голосование начинается.» |
| Member paid personality | tier 6 ч = 25 ★; CTA «Оплатить 25 ★»; invoice created; order `awaiting_payment` («Ожидаю оплату»), no spend |
| Member generation pack | CTA «Купить 5 генераций за 100 ★»; invoice 100 ★; `awaiting_payment` |
| Member moderation | preview 25 ★; CTA «Оплатить 25 ★»; invoice sent; `awaiting_payment` |
| Free intake unavailable before preview | owner sees neutral «не удалось/недоступно» copy with no Stars/оплата/счёт/возврат; member keeps «Звёзды не списаны» |
| Stale fingerprint | real preview 25 ★ → global price 35 ★ → old confirm created **no** order/invoice; UI showed «Условия предложения изменились…», fresh 35 ★; second confirm created order 35 ★ |
| Execution / Active | free order «Запущено» → real `start_execution` «Выполняется» → `mark_delivered` «Выполнено»; Active count decreased by one. Paid order: payment boundary → «Оплачено», executing → «Выполняется» (not «Оплачено»), delivered → «Выполнено» |
| `/session` payload | 200; preview contains fingerprint/policy_material_id but no `material`, `previous` or `vote_rules` |
| Admin checkout | exactly one «При административном запуске Stars не списываются.», one «Бесплатно», CTA «Изменить личность», order `admin_bypass`, no payment/invoice |
| Admin UI | real global save of personality 77 ★ → notice «Настройки сохранены.», reopen shows 77, server catalog 77; invalid `-5` keeps editor open with error; inheritance/source label shown; orders tab renders |
| Sizes | 1440/1280 desktop, 390/360 portrait, 844×390 landscape: no horizontal page scroll; modal no horizontal overflow |

## Visual-scope finding (not functional)

**intake-price-star-glyph (minor).** The server intake preview returns
`price_text` with U+2B50 (`25 ⭐`) for moderation/personality_vote, while the
CTA uses U+2605 (`Оплатить 25 ★`). The self-hosted app font has no U+2B50
glyph, so the preview card and tier buttons render a missing-glyph box
(`25 ⬜`) in Chromium. Evidence: `screens/member-moderation-preview.png`,
`screens/member-stale-refresh.png`; codepoint recorded in
`rendered-run.json.visual_findings`. One price should use one glyph (use
U+2605 consistently).

## Gaps / not verified

- No live LLM key: semantic L1 parsing and live-model virtual acceptance are
  **not** verified; the deterministic/frozen transport is labelled.
- Telegram/Stars/queue/grants/task planner/chat directory are simulated
  boundaries (`FakeBot`, injected payment, boot shims); this is not a live
  Telegram or production-PG run.
- Avatar confirm, chat-scope (override) admin save, and real TMA
  safe-area/fullscreen are not exercised. Global admin save was exercised.
- `page_errors=0`; console/boot errors from non-shop admin endpoints
  (`/api/memory/*`, `/api/config/keys/status`, `/api/direct/*`) are recorded
  in `boot_errors` and are not shop failures.

No deploy, no DONE, no visual approval.
