# Independent review — MODERATION-UNBAN-BANNED-FIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8afa2c62ffeASDlqFnZkP7AK7` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-ownerban` at evidence HEAD
> `936522ac7a06e399f0428f194e89a88dd426bedf`, whose parent/product candidate
> is `bf73c1becca6b596aa29f2162d7d90a466c7ce50`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate to record:** `bf73c1becca6b596aa29f2162d7d90a466c7ce50`
(tree `d0c8a05c2791b7dbc55d5c1bb119eefc776bd584`, code fix
`e7c4d68b36b9e46521042c246550e77b9755d89b`, base `0b9a2004d`,
`APP_VERSION 2.58.347`). Do not bind verdict to the evidence-only commit.

## What was verified independently

- **Code (5-file scope):** read `participant_directory.py`,
  `addressee_resolution.py`, `shop_moderation_intent.py`,
  `shop_moderation_intake.py`, `test_moderation_unban_banned_target_347.py`.
  - `allow_banned` is opt-in (default `False`) through `resolve_explicit`,
    `resolve_explicit_identity`, `resolve_explicit_target` /
    `_materialize_target`; only live-verified `kicked`/`banned` admitted;
    `left`, unknown, `source_unavailable`, bot, no-rights and forward actions
    keep honest refusals.
  - Reverse identity admission derives from formal
    `moderation_interaction.REVERSE_ACTIONS` (`unban`/`unmute`/`media_allow`)
    via `is_reverse_capability`; no phrase/keyword table (Law 01).
  - `_describe_moderation` numeric-answer path passes `allow_banned` based on
    carried action; `verify_target(reverse=...)` used at preview/finalize/
    confirm; target editing uses reverse capability. No ACL, payment,
    self/own-bot, protected-target or shop-origin relaxation; no prompts/
    settings or new limits changed.
- **Tests/evidence:** `tests/test_moderation_unban_banned_target_347.py` = 11
  passed; adjacent focused set = 215 passed; full moderation = 567 passed,
  5 failed; same 5 fail identically on base `0b9a2004d` (pre-existing,
  unrelated); RED/GREEN numeric-hunk log shows 1 failed/2 passed → 3 passed.
  No existing test deleted/weakened.
- **Live semantic acceptance on exact `bf73c1be`**
  (`evidence/moderation-owner-ban-347-r2/`): real Dispatcher/Direct L1 → real
  moderation intake → panel card → confirm → poll/vote → effect, real
  configured product LLM, virtual Telegram/Stars. 109/109 primary, 48/48
  focused natural unban, 125/125 neighbor checks. U11 ban → forward mute
  refused `target_not_member` → «Бот, разбань U11» preview `unban` with
  target 7001/card, vote 3/0, one `unban_chat_member`, target `member`,
  `delivered/admin_bypass`, 0 ledger/refund, one `public_result_sent`,
  follow-up truthful; left/unknown/forward negatives pass.
- **Visual review (mandatory scope):**
  `Telegram: natural unban забаненного участника — карточка и результат`.
  Inspected `screenshots/natural-unban-preview-{360,1024}.png` and
  `natural-unban-result-{360,1024}.png`: readable at both widths, no
  horizontal overflow, no internal tokens/IDs, truthful wording/buttons
  («Начать голосование», «Изменить», «Отмена»; result states разбанен,
  3/0, эффект применён). UI copy is existing product copy, not changed by
  this diff; passes `unslop-ui`/`visual-quality` in read-only mode.

## Blocking findings

None.

## Non-blocking findings / honest gaps

- No real Telegram client, real messages or real Stars were used;
  Telegram/Stars are virtual, while product LLM and product handlers are
  real. Acceptable under simulation-first for this identity-resolution fix;
  not deployed.
- `delete_new_messages` neighbor verified to preview only (no execution).
- Visual evidence is a local HTML/Chromium render of actual virtual-stand
  card/result text and buttons, not the official Telegram client; acceptable
  for this scoped text/button check, no overflow observed.
- Plain non-reply numeric answer `7006` to a target question in the long full
  run stayed `collecting` while reply-to-card advanced; LLM-plan description
  on the plain path (not the reverse-unban contract) appears to bypass the
  bare-number shortcut. Intake seam is unit-tested, reply path works, no
  order/effect created. Non-blocking for this fix; existing
  alternative-continuation gap.
- One model-context-dependent false “Тони в бане…” claim in long full run (no
  order/effect/membership change); fresh focused run of same phrase correctly
  asked for clarification. Not reproduced as product regression; non-blocking,
  visible in evidence.
- No README change required: internal bug fix, no public feature/setup change.

## Russian outcome

Кандидат `bf73c1be` исправляет разбан/размут/возврат медиа для известного
участника в live-статусе `kicked`/`banned` только как opt-in обратное
действие, сохраняя честный отказ для `left`, неизвестных и прямых действий.
Тесты (11/215/567, 5 базовых падений идентичны) и независимая
live-семантическая приёмка на точном кандидате подтверждают natural unban
U11, карточку, голосование 3/0, эффект, доставку и отсутствие списаний.
Рендеры 360/1024 читаемы, без переполнения и внутренних токенов.
Блокирующих замечаний нет; честные ограничения не блокируют этот фикс.
Готово к контролируемой доставке.
