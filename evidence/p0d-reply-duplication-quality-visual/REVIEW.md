# Independent review — P0D-REPLY-DUPLICATION-QUALITY-01 (final)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84480fdcffeurcxhkAMB4fLpj` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-p0d` at evidence HEAD
> `1bd79802148216f3c61efb42fe7b49bd60cd144d`.

## Verdict: APPROVED / READY_TO_SHIP (controlled deploy)

**Exact candidate:** `1e22471bcded10ef789fd0f56f1729c352c66732`
(tree `4f17431347b8249960ee2c82d22e6f217527d978`, base
`4e3eee74f12f699126854d752602b107262f3a1d`)
**Reviewed evidence HEAD:** `1bd79802148216f3c61efb42fe7b49bd60cd144d`
(branch `evidence/p0d-reply-duplication-quality-visual`; package identity
`408da6c1a439b100b97cd347361ec304671195ad`)
**Recommended `review_ref`:** `evidence/p0d-reply-duplication-quality-visual/REVIEW.md`

## Verified by code and evidence

- Root cause fixed at source: both failure paths (`LLMError` and `Exception`)
  call `_deliver_error_fallback` with existing pool `CHAT_LLM_DOWN_PHRASES`;
  `CHAT_ERROR_PHRASES` no longer used; pools not rewritten.
- New `_deliver_error_fallback` records `direct_fallback_delivery` event with
  `tg_message_id`, `phrase_digest`, `phrase_chars`, `fallback_kind`, `trace_id`,
  no raw text, not written into `mca_bot_outputs`; Writer/delivery stay
  `skipped`.
- Post-send phase after real send creates no second message (`_text_delivered`
  guard); `claim_update_once`/`claim_update_marker` atomic SQLite UPSERT;
  no blacklist/identical-phrase ban/mandatory reply/global cooldown/Core/
  initiative changes.
- Independent candidate runs: P0D **4 passed**; scoped **313 passed**; related
  clean **178 passed**; 5 failures in untouched
  `test_direct_fallback_recompose_asap32.py` base-identical and outside scope.
- E2E simulation: outage/recovery **PASS 34/34** (two participants, one neutral
  reply to own message, no keyboard, not aggressive pool, duplicate update no
  double, voting untouched, recovery normal Writer); post-send/concurrent dedup
  **PASS 10/10** (one response/Writer, post-send errors no second fallback/
  event).
- Render: Playwright 1280×900, 390×844, 320×640 + Browser Use 1440×813,
  390×844 — no overflow, `page_errors=[]`, simulation label present, readable
  copy, no unslop findings. Secret-scan 0 matches; product/test files unchanged
  by executor.

## Blocking findings

None.

## Nonblocking / evidence boundaries

- `usage_json.fallback_kind` instead of `reason_code` — reason exists but
  filtering by `reason_code` column won't see event.
- After successful send, injected `LLMError` logs misleading `[direct] LLM
  failed` (no user effect).
- Existing viewer fixed panel overlaps long transcript on full snapshot; emoji
  tofu in headless without font.
- Verification on simulated external model/Telegram boundary, not live
  acceptance; active vote opened by helper; post-send failure injected via
  monkeypatch.
- Existing early CB OPEN branch (busy response before claim) sends reply before
  update-claim — pre-existing outside change; separate follow-up; not regression.
- 5 baseline failures in `test_direct_fallback_recompose_asap32.py` separated,
  not candidate-caused.

## Independent visual_review

- `candidate`: `1e22471bcded10ef789fd0f56f1729c352c66732`
- `verdict`: `passed`
- `review_ref`: `evidence/p0d-reply-duplication-quality-visual/REVIEW.md`
- `scopes`:
  `["Telegram: аварийное сообщение при недоступности модели в обычном диалоге — нейтральный in-character fallback, reply, один ответ, восстановление"]`

## Russian outcome

Исправление подтверждено на точном кандидате независимыми тестами,
симуляцией и рендером; блокирующих дефектов нет, кандидат готов к
контролируемой доставке с перечисленными неблокирующими замечаниями и
границами доказательства.
