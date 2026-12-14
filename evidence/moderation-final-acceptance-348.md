# Independent moderation acceptance review on deployed 2.58.348 (1fa059a40)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8a4c0eacffeLQSYPJupjgK79t` (2026-12-14). This is the Reviewer's
> verdict/addendum, not an Orchestrator approval.

## Exact candidate

- Deployed/product evidence HEAD: `1fa059a40d4d141e78821edc6cba1ba034c58bac`
- Product code: `0e2edcdda0adadb97ca119e54da4aecea3046df9`
- Product tree: `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77` (2.58.348)
- Base 2.58.347: `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`
- Release branch local/remote and master: `1fa059a40…`

## Verdict

Approved for controlled delivery of product 2.58.348 in the reviewed closed
scope; **Needs Fixes for full moderation DONE**. No confirmed product defect
was found in `1fa` for closed scopes. Product code preserves owner-ban/unban
(`allow_banned` only for reverse actions), target provenance, duration handoff,
pricing r6, whole-media `media_allow`, and reverse-action refusal.

## Closed on 1fa (safe closure)

- `MODERATION-OWNER-BAN-ACCEPT-01` — owner ban r2 REVIEW on bf73c1be; 109/109
  primary checks, owner-free finite/indefinite ban, exact target state,
  restart no duplicates; code preserved/inspected in `1fa`. Scope:
  `Telegram: обычный бан владельцем, карточка подтверждения и результат`.
  Non-blocking: plain numeric continuation reliability, one non-reproduced
  ambiguous answer without effect, delete-new preview-only, no dedicated
  owner-ban-result PNG.
- `MODERATION-UNBAN-BANNED-FIX-01` — unban fix REVIEW approved bf73c1be;
  48/48 focused natural-unban and 125/125 neighbors; opt-in `allow_banned`
  only reverse actions. Scope:
  `Telegram: natural unban забаненного участника — карточка и результат`.
- `MODERATION-342-REGRESSIONS-01` — 11/11 moderation342, node
  `SHOP-CHAT-CONFIG-WEB-OK`, 73/73 adjacent pricing/admin on exact
  `ae1db59db`; tests/contract present in `1fa`. No standalone visual scope.
- `MODERATION-PREVIEW-SELECTOR-01` — independent rendered UI PASS; later
  exact-70 real server shop evidence and 462/462 PW+BU cover previous mocked
  gap. No official Telegram/Stars claim.
- `MODERATION-TARGET-RESOLUTION-01` (component) — approved `659993caf`; later
  target provenance `8f8c8451` and pricing r6 `532b4c25` integrated/tested
  (269/424 batches, release 348 tests). Exact-`1fa` live model/Telegram path
  remains under final acceptance.
- `COMMERCIAL-PATH-LAW13-01` — approved `4e30c838`; owner-free-review-final2
  and exact-70 Telegram 5 runs/137 checks cover owner-free/stale edit/stale
  paid price with zero order/invoice; epic-lp-ux-review-final3 covers web
  stale price 25→35 and owner-free. Old production “falsely stale/old preview
  card” blocker no longer applies. Accepted bounded residual: changed-target
  timeout E2E skipped.
- `SHOP-EXEC-MODERATION-VOTE-01` (component) — moderation vote/effect/ledger
  paths validated across owner-free paid Telegram, owner-ban r2 real-L1
  ban/unban/mute/media, virtual semantic P2 paid path, restart/replay.
- `MODERATION-UI-POLISH-01` — approved exact `a2344fd1d`; PW+BU
  desktop/mobile/landscape confirm hidden disabled/unavailable tiers and
  deduped «Бессрочно»; later exact-70 web evidence confirms. O1/O2/O3
  pre-existing/out-of-scope debt.
- `MODERATION-DURATION-HANDOFF-01` — structured L1 duration handoff preserved
  from accepted `4e30c838`; executors 3d82/432 confirm duration 3600, edit/new
  preview no re-ask, keep-old 172800, absent-new clarifies; release-348 tests
  pass. Real external semantic model separately unverified.
- `MODERATION-INDEPENDENT-REQUEST-01` (bounded) — old hidden NEEDS_FIXES
  refers to superseded r2 `c411b0b8`; later r6 follow-up APPROVED `05aa721a`,
  provenance `cc03a4c` approved, reverse-render approved 198/198 on deployed
  `aa245e0ca` with rendered keyboard/alert 360/1024; code remains in `1fa`.
  Residual full-combined/live model under final acceptance.

## Open verification required (blocking full moderation DONE)

1. **G1 `MODERATION-FINAL-ACCEPT-01` — exact-1fa full `moderation_full_path`:**
   one independent exact-`1fa` candidate-bound full moderation journey with
   real configured L1/Writer: ordinary non-owner natural request → preview →
   current button → precheckout/payment → real vote → actual target
   effect/ledger → restart/stale-fingerprint/negative controls; mobile/admin
   reopen, complete manifest. Existing evidence is split across older
   candidates (`74fcbadc` r3, `05658eb1` partial with real_model=false and
   non-ordinary buyer role, `8f8c` code/tests model absent); no single
   exact-1fa full combined manifest.
2. **G2 `MODERATION-MEDIA-RELEASE-01` — paid P3 media_allow generic
   whole-media:** independent paid P3 on exact deployed `1fa`: natural
   generic «медиа» phrase → real L1 whole-media handling → `media_allow`
   preview → `sp:ic` → invoice/payment 75 XTR → vote → effect/ledger →
   restart, with updated fail-closed subset/negative controls.
3. **G3 `MODERATION-RELEASE-INTEGRATION-01` — Telegram avatar/task
   confirm+cancel visual scope:** committed candidate-bound rendered Telegram
   panel confirm/cancel/result states for avatar and task on exact `1fa` or
   documented source-equivalent baseline; plus web/Mini App
   `task_schedule_unreachable` buyer error render if covered by registered
   scope. Existing web modal renders and handler probes do not cover Telegram
   panel confirm+cancel; `shop-avatar-review-final5` records Telegram
   rendering/delivery NOT_RUN.

## Visual scopes approved on/for exact 1fa

- `Админка: описание L1 и подписи output/таймаутов после удаления ложных значений`
- `mod_direct.models.direct_l1_planner_card`
- `mod_direct.limits.limits_direct_l1_copy`
- `Telegram-модерация: собственный бот как цель ответа и уточнение условий`
- `Mini App и веб-магазин: длительность, показанные условия и подтверждение покупки при смене контекста`
- `Telegram: сообщение события и ответ поручения по его содержанию`
- `Telegram: обычный бан владельцем, карточка подтверждения и результат`
- `Telegram: natural unban забаненного участника — карточка и результат`
- `Telegram: карточки модерации preview/confirm/result на exact 2.58.347`
- `Telegram-модерация: клавиатура и alert выбора действия при обратном действии`
- `Telegram: расписание поручения, предпросмотр срока и ожидаемых запусков` (source-equivalent render)

Not approved: `Telegram: подтверждение и отмена оформления аватара и
поручения`; and web/Mini App unreachable-schedule error surface if included.

## Evidence limits

No shell/hash recomputation by Reviewer; `.review-release-348` at `cd4b19f1`
while `1fa` is evidence-only successor; identity/refs/code/committed evidence
read directly. Real Telegram/Stars/official client/external semantic provider
remain unproven platform gaps. Base-identical failures and UI-polish O1/O2/O3
retained; local star glyph/tofu harness limitations noted.
