# Independent review — MODERATION-OWNER-BAN-ACCEPT-01 r2

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8afa2c63ffe651PaKlGq7xKTi` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-ownerban` at evidence HEAD
> `936522ac7a06e399f0428f194e89a88dd426bedf` (parent/candidate
> `bf73c1becca6b596aa29f2162d7d90a466c7ce50`).

## Verdict: APPROVED / READY_TO_SHIP

- **Candidate commit:** `bf73c1becca6b596aa29f2162d7d90a466c7ce50`
  (tree `d0c8a05c2791b7dbc55d5c1bb119eefc776bd584`, code fix
  `e7c4d68b36b9e46521042c246550e77b9755d89b`, `APP_VERSION 2.58.347`,
  `SHOP_SCHEMA_VERSION 55`).
- **Evidence commit / remote ref:**
  `936522ac7a06e399f0428f194e89a88dd426bedf`; detached review worktree HEAD
  and `origin/evidence/moderation-owner-ban-347-r2` match. Prior
  `evidence/moderation-owner-ban-347/` remains present.
- **Executor provenance:** non-author session
  `ses_d8b23558effekaoMroNJxRg7m6`, consistent in `RESULT.md`,
  `identity.json` and `checks.json`.
- **Blocking findings:** none.

## Independently verified

- Reviewed `RESULT.md`, `identity.json`, `checks.json`, `restart.json`, raw
  reports, run events/timelines, LLM call records, runner scripts and rendered
  screenshots in read-only mode.
- **Primary owner ban:** 109/109 checks PASS in `raw/full_report.json` (109
  `ok:true` primary entries, no failed primary checks), 125/125 neighbor
  checks PASS. Verified finite/indefinite ban previews/cards, owner-free
  pricing (`price_xtr=0`, `admin_bypass`, public tariff 75), 3/0 votes,
  actual `kicked` state, exact `until=+3600` / `until=0`, one ban call per
  target, one `public_result_sent`, zero ledger/refunds, follow-up answers,
  and restart preserving orders/bans/notifications with no duplicate effect.
- **Natural unban:** `raw/unban_report.json` has 48 checks, 0 failed (48
  `ok:true`), `verdict=PASS`. Verified live ban of U11 first, honest
  `target_not_member` refusal for forward mute on banned target, then
  «Бот, разбань U11» preview `unban/7001` without `target_not_member`,
  «Разбанить @u11? / Бесплатно. Решает голосование.», confirm 3/0, one
  `unban_chat_member` call, target `member`, `delivered/admin_bypass`, zero
  ledger/refund, one result notification, truthful follow-up
  («U11 сейчас на свободе»).
- **Negative/ambiguous/neighbors:** unknown stranger and left participant
  refused with no order/effect; not-member forward target refused; foreign
  callback/draft isolation works; mute/unmute/media restrict/media allow
  effects and delete-new preview pass; focused ambiguous run 4/4 PASS asks
  for clarification and leaves both Тони as members.
- **Code-level sanity:** candidate implements opt-in `allow_banned` only for
  reverse actions (`unban`), keeps ordinary forward resolution refusing
  `kicked`, does not revive `left`/unknown identities, and has covering tests
  in `tests/test_moderation_unban_banned_target_347.py`.
- **Visual inspection:** read all key PNGs at 360 and 1024 px — finite and
  indefinite ban cards, natural-unban preview/result, no-target question.
  Text/buttons readable, no horizontal overflow, no internal tokens/IDs,
  truthful free/price/term, clear actions («Начать голосование»,
  «Изменить», «Отмена»). Evidence correctly labels these as local
  HTML/Chromium renders of actual virtual Telegram text/buttons, not the
  official Telegram client. Raw actual owner-ban result texts in
  `full_report.json`/events are truthful and contain no leaks.

## Required visual_review scopes

1. `Telegram: обычный бан владельцем, карточка подтверждения и результат`
2. `Telegram: natural unban забаненного участника — карточка и результат`

## Non-blocking notes / observed gaps

1. **Plain numeric target continuation («7006» without reply):** real observed
   reliability gap in `full_report.json` (`plain_target_answer_ignored`);
   reply path reaches preview, no order/effect created. Full report verdict
   `FAIL` is solely this non-required alternative continuation. Pre-existing
   alternative-continuation debt, not introduced by this fix; track
   separately, not a blocker for this acceptance.
2. **Ambiguous false claim in long scenario:** one model-context-dependent
   «Тони в бане…» reply with no order/effect; not reproduced in fresh focused
   run (4/4 PASS asks clarification). Residual model-context risk, no state
   effect, non-blocking.
3. **Delete-new:** preview-only verification per scope; execution not tested,
   no false claim made.
4. **No real Telegram / Stars / deploy:** simulation-first evidence with real
   product LLM calls and virtual external Telegram/Stars state; production
   untouched and deploy not claimed.
5. **Evidence manifest nit:** `SHA256SUMS` lists `raw/full_run.log`,
   `raw/unban_run.log`, `raw/ambiguous_run.log` absent from the evidence
   commit (likely `.gitignore` `*.log`). Core reports, events, timelines,
   runner hashes and screenshots are present and sufficient; manifest should
   not claim absent files.
6. **Timeline/summary check counts show 0:** log helper did not receive final
   check arrays; definitive counts are in report JSONs (109/125/48).
   Informational only.
7. **Owner-ban result PNG:** ordinary-ban result is represented by actual raw
   result text plus same result-card render component proven by
   natural-unban-result screenshots; dedicated owner-ban-result PNG would
   make mandatory visual scope exhaustive, but no material visual defect.

## Russian outcome

Кандидат `bf73c1be` подтверждён независимыми артефактами non-author executor:
обычный часовой и бессрочный бан владельцем проходят полностью (бесплатно,
`admin_bypass`, голосование 3/0, точные сроки, один эффект и одно
уведомление, restart без дублей), natural unban известного забаненного U11
теперь также полностью работает, негативные и соседние сценарии проверены.
Замечания по plain numeric continuation, одному неповторившемуся
model-dependent ответу и неполному списку логов в `SHA256SUMS` не блокируют
текущую приёмку и должны быть учтены отдельно. Визуальные материалы
читаемы, без переполнения и внутренних токенов; это локальный рендер
фактических Telegram-текстов/кнопок, а не официальный клиент. Готово к
контролируемой доставке.
