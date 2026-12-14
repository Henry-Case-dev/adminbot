# Independent review — MODERATION-RELEASE-INTEGRATION-01 (re-review on candidate 574df719d)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89ec5ca4ffebr8MvMgYuTIeCa` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-moderation-integration-349` at evidence commit
> `15edcd8ef215e8cdfc5a413fdc30f529e74458e6`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate:** `574df719dcb18626f828e258c708552105e5e026`
(tree `43074a2a32bef6640a337727af7642261c121f6e`, version `2.58.348`).
**Evidence reviewed read-only:** evidence commit
`15edcd8ef215e8cdfc5a413fdc30f529e74458e6`, package
`evidence/moderation-release-integration-349/`.
**Recommended `review_ref`:** `evidence/moderation-release-integration-349/REVIEW.md`.

**Required scopes (all three exact strings):**
- `Telegram: оформление модерации, цель бана и ограничения медиа`
- `Магазин и Mini App: расписание, недостижимый срок и оформление аватара`
- `Telegram: подтверждение и отмена оформления аватара и поручения`

## Blocking findings

None. Both prior blocking findings (B1, B2) are closed on `574df719d`.

## Independent verification

### B1 — tier-priced avatar first confirm: FIXED

- Product cause actually fixed in code: `services/shop_panel.py:2006-2016,2019-2039,2885-2888`
  now persists the resolved offer tier/term (`apply_offer_selection`) before
  rendering, and `confirmation_fingerprint` hashes the offer's resolved tier
  id rather than pre-resolution session field.
  `handlers/shop_panel.py:6764-6765` also applies selection.
- Evidence substantive, not hardcoded: `scripts/build_panel_cards.py` drives
  real handlers/service/SQLite through FakeBot/FakeCallback/FakeMessage,
  asserts head `574df719d`, extracts real rendered 5-part
  `sp:c:<token>:15:<fingerprint>` callback and clicks it; 35 independent state
  assertions read actual orders/invoices/queue/session.
  - Member first click: no stale alert; 1 invoice 15★; 1 `awaiting_payment`
    order, `actual_price_xtr=15`, resolved `tier_id` retained.
  - Owner first click: no stale alert; 0 invoices;
    `authorized_unpaid`/`admin_bypass`; queued.
  - Stale negatives: changed price (15→16), tier id, term rejected with 0
    orders/invoices; fresh card/alert truthful.
  - Cancel member/owner: 0 orders/invoices, «Оформление отменено.».
  - Task member/owner confirm/cancel/result truthful (50★ invoice / free
    owner queue / cancel no order).
- Regression coverage exists: `tests/test_shop_avatar_tier_confirm_01.py`
  covers real first-click member/owner confirm, stale price/tier/term and
  resolved-tier fingerprint.

### B2 — independent Browser Use on web/Mini App refusal: CLOSED

- Independent engine evidence: `web/browser_use/results.json` +
  `raw_exec_log.json` + 6 PNGs; script `scripts/browser_use_web_scenario.py`
  uses Browser Use-only helpers (`new_tab`, `cdp`, `click_at_xy`, `js`,
  `fill_input`, `wait_for_element`, `capture_screenshot`), not Playwright.
- 3 runs PASS, 25/25 checks each: main 1280×900, main 390×844, compact
  390×844. Each shows canonical notice matching HTTP 200
  `offer_unavailable`/`schedule_unreachable` message, role=status, modal
  open/confirm enabled, zero overflow/clipped buttons/internal tokens/hex IDs,
  order `quoted`/payment null, 0 invoices, empty ledger, balance 0, natural
  planner input.
- Separate run from Playwright: different order IDs/timestamps, distinct
  viewport/full screenshots; screenshots inspected and show real rendered
  modal/notice/content at all three sizes. No repackaged Playwright evidence.
  Playwright supplementary 4/4 PASS.
- Candidate binding: both web result sets and Browser Use stand metadata bind
  `574df719d` / tree `43074a2a…` / `2.58.348`; script asserts stand
  candidate/version/dirty state.

### Scope 1 — moderation/media/ban

- 9 media cards × 2 widths = 18 PNG, 18/18 PASS + 4 ban/unban × 2 = 8 PNG,
  8/8 PASS.
- Whole-media preview/confirm/result use real-L1 S5 p2 facts rendered by
  current candidate code; normalized content equals prior 348 cards; preview
  verified against current `intake_view`.
- Photo-only/photo+video previews freshly produced through real panel handler
  + durable `ShopModerationIntake` preview with stored `match_media`
  assertions; confirm uses current `ShopVoteLifecycle._send_control` +
  `build_intent/build_question`; result uses current
  `_result_facts`/renderer. Wording truthfully scoped: «только фото»,
  «только фото и видео», generic remains «медиа»/«Запрет медиа»; no widening.
- Finite/indefinite ban previews freshly rendered through real handler/intake
  for @u6003, owner-free wording/buttons verified; unban preview verified
  exactly by current `intake_view`; visual checks pass no overflow/tokens,
  local reconstruction clearly labeled non-official.

### Scope 3 — panel

- 13 cards × 2 widths = 26 PNG, 26/26 render PASS, 35/35 state assertions
  PASS; includes tiered avatar member/owner preview/confirm/cancel/result and
  stale-price refreshed card plus task member/owner states. No
  overflow/internal tokens; labels/prices truthful; local reconstruction
  labelled non-official.

## Evidence integrity and limits

- `SHA256SUMS` manifested 205 files by reading; paths match package contents;
  no large source copies (~5.1MB package); no secrets/private content found.
  Cryptographic `sha256sum -c` not executed in Reviewer tool boundary;
  manifest/finalize script consistent.
- Identity/tree/commit consistently `574df719d` / `43074a2a…` / `2.58.348`;
  scripts validate expected HEAD and worktree cleanliness outside new
  evidence directory.
- Honest limits explicitly stated and acceptable: local Chromium
  reconstructions, not official Telegram client; no real Telegram/Stars/deploy;
  panel virtual Telegram transport with real handlers/service/SQLite; web
  external boundaries/planner simulated; no new live LLM/vote on 574 for
  moderation (real-L1 S5 p2 facts + controlled vote fixtures with real
  renderers/intent builder); unban result reuses prior captured product text
  with current preview/intake verification.

## Non-blocking notes

- `raw_exec_log.json` is structured post-run attestation/result rather than raw
  MCP wire transcript; script helpers, distinct screenshots and independent run
  data coherent — retain raw MCP transcript in future runs if tool provides.
- Unban result remains reused from earlier raw capture while
  `shop_vote_lifecycle.py` changed for media-scope messaging; current unban
  preview/intake and media-path renderers verified; unban result path is not a
  media action path.
- Same pre-existing copy observations remain (participant IDs `#7001/#6003`,
  repeated vote tally in result line; emoji glyph substitution in local HTML
  only); identical to accepted prior cards, non-blocking.

## Russian outcome

Повторное ревью пройдено: оба прежних блокера закрыты на точном кандидате
`574df719d` (2.58.348). Первый реальный клик подтверждения тарифного аватара
проходит без ложного «Условия изменились…»: участнику создаются один счёт 15★
и заказ `awaiting_payment` с resolved `tier_id`, владельцу — 0 счетов,
`authorized_unpaid`/`admin_bypass` и очередь; устаревшие цена/тариф/срок
отклоняются с нулём заказов/счетов, отмена ничего не создаёт; путь поручения
исправен. Независимый Browser Use (не Playwright) подтвердил состояние отказа
`task_schedule_unreachable` на main 1280/390 и compact 390 — по 25/25
проверок, каноническое уведомление совпадает с ответом сервера, без
overflow/токенов, заказ `quoted` без счёта/payment/ledger. Модерация с
ограничениями «только фото»/«только фото и видео» и карточки бана/разбана
отрендерены текущим кодом и читаемы; панель аватара/поручения — 26/26 и
35/35. Кандидат готов к контролируемой поставке.
