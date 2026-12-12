# COMMERCIAL-PATH-LAW13-01 — candidate evidence

Candidate commit: `84143df38c6ba4c96a03ee0d7e868f97c6f11b91`
Base (deployed product): `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (2.58.345)
Branch: `commercial-confirm-fix`

## What was fixed

1. Indefinite moderation confirm no longer loses the term. `_confirm_claimed`
   passed the stored intent to `_offer` without `indefinite`, so an explicit
   indefinite ban was re-priced as the default finite 1-hour tier; the card
   fingerprint could never match and `refresh_preview` looped forever.
   `indefinite` now flows through `_offer`, `start_purchase`, `freeze_quote`
   and the fingerprint.
2. `preview_fingerprint` canonicalizes `ban`/`temp_ban`/`permanent_ban` and
   `None`/`0`/absent duration, includes the stable tariff id and indefinite
   flag, and excludes ticking raw restriction seconds. Real price, tier,
   authorization, conflict or policy changes still invalidate the card.
3. Foreign confirms are answered as a foreign order, not as changed
   commercial conditions; the initiator's card is untouched.
4. The preview card and buttons use the owner §5/§6 human format; the old
   technical `Действие/Участник/Срок действия` lines and the old
   `capability_action_text` phrases are gone. Target/action/term edit is one
   «Изменить» chooser.

## Files

- `incident.md` — read-only production reconstruction and root cause.
- `incident_session_and_draft.json` — exact durable session/draft rows.
- `prod_shop_config.json` — effective shop settings used in the diagnosis
  (no secrets).
- `repro_pre_fix.txt` / `repro_post_fix.txt` — exact fingerprint
  reproduction on the deployed code and on the candidate.
- `virtual_stand.txt` — deterministic populated virtual stand (real product
  code, frozen model transport): 3 passed.
- `live-real-llm/` — real product LLM live virtual-stand run: PASS, 45 checks.
- `tests.md` — commands and counts.
- `broad_suite.log` — full relevant suite run.

## Honest boundaries

- Real Telegram/native-browser acceptance was not performed in this Builder
  run: the authorized test Telegram login is still at the QR step. No
  production member was moderated and no main-chat setting was changed.
- The live real-LLM run used the existing main-branch virtual harness with one
  expectation updated to the new canonical confirm label. The harness file
  itself is not part of this branch (it is on parent main); integration must
  apply that one-line expectation update (`Подтвердить бесплатно` →
  `Запустить голосование`, paid → `Оплатить N ⭐`).
- `tests/test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`
  fails identically on the base deployed worktree; it is not caused by this
  change.
