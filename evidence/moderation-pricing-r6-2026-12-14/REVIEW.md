# Independent review — MODERATION-PRICING-01 r6

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8a813f28ffe3EmAoJ86PBnr3K` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected
> `/workspace/adminbot/.review-pricing-r6` at evidence HEAD
> `83cae45670950cc152ba1e3b149b895147183ec8`.

## Verdict: APPROVED / READY_TO_SHIP

- **Candidate:** `532b4c25dff70ef8341cfb5c0468508a0ea704fc`
  (tree `26bae8dcbf1014c8cb28322d7f013dceee7899b2`).
- **Evidence HEAD verified:** `83cae45670950cc152ba1e3b149b895147183ec8`
  (worktree HEAD matches; base `aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a`).
- **Recommended review_ref:** `evidence/moderation-pricing-r6-2026-12-14/REVIEW.md`.
- **Narrow scope:** `handlers/shop_panel.py`,
  `services/shop_moderation_intake.py`,
  `tests/test_moderation_target_edit_stage_panel.py`,
  `tests/test_shop_moderation_intake.py`.

## Previous blocking finding — closed

- `is_target_scoped_missing` (`services/shop_moderation_intake.py:685-689`)
  covers `target` and every `target*` form.
- Consistently used in describe handler durable check
  (`handlers/shop_panel.py:3326-3339`), `_intake_target_scope`
  (`:4050-4062`), describe clarification/no-progress pointer clearing
  (`:3464-3469`, `:3520-3524`), intake `stored_target_absent`/grounding
  (`services/shop_moderation_intake.py:1718-1731`, `:1909-1916`), `_clarify`
  (`:2583-2620`), `edit_field` (`:3755-3760`, `:3851-3852`), and no-progress
  category comparison (`:705-717`).
- Stale `PanelSession.reply_target` is now cleared on target-scoped describe
  snapshot, clarification, no-progress and edit outcomes.
- `_clarify` removes old confirmed identity (`target_user_id`, `message_id`,
  nested params, `addressee`) for all target-scoped clarifications, while
  `pending_source`/`has_source_unavailable_target` retains only the honest
  typed `target_resolution == "source_unavailable"` candidate.
- New evidence tests are substantive: prior candidate `15073890` fails exactly
  the two describe-path cases (`2 failed, 22 passed`); fixed candidate passes
  `24 passed`; probes confirm old human 5005 removed from panel and durable
  flat/nested intent, pending `@net_takogo` source-unavailable wait remains,
  later no-reply continuation asks for participant instead of previewing 5005.
- Remaining exact `"target"` occurrences in
  `services/shop_moderation_intake.py:2145,2389` are question-text selection
  only, not target-identity clearing/grounding loopholes; no same-contract
  bypass found.
- Non-target clarifications retain established person; current-card, ordinary
  non-card bot reply, forged/ordinary reply provenance, named-human
  precedence, source-unavailable direct regression, stale-confirm and
  buyer-isolation controls remain intact.
- No UI strings, callback data, templates, limits or phrase/keyword hardcoding
  added.

## Evidence assessment

- Targeted suites: `242 passed`; extended: `182 passed, 1 failed`
  base-identical; broad candidate `10 failed, 2508 passed`, consisting of same
  7 base failures plus 3 order-sensitive
  `test_shop_task_preview_truth_60235` failures outside changed paths
  (`grant_id=None` in shared task-effects stack). Classification plausible
  from log; isolation/combo logs not retained in evidence — non-blocking
  evidence-packaging note.
- Manifest lists all 28 evidence files present; SHA-256 values declared and not
  independently recomputed because read-only lane has no hash/shell tool.
- Semantic L1/Writer remains honestly `UNVERIFIED` (no local product LLM
  config; one failed VPS auth attempt, not retried; no fake result).
  Deterministic provenance/state engineering proof is sufficient for this
  formal fix; real-model semantic acceptance remains explicit unverified scope
  and is not claimed.

## Visual review

Logic-only diff; no rendered UI/copy/keyboard/callback/template or
price/consent/duration change. Prior rendered evidence (`b255ac19` final3 and
2.58.347 Telegram/web visual evidence) remains applicable to unchanged
surfaces; new paths only route to existing target/source-unavailable question
cards. No blocking visual gap. Visual review on exact candidate `532b4c25`
feasible citing this diff and prior unchanged-surface evidence, with required
scopes:

- `Telegram-модерация: собственный бот как цель ответа и уточнение условий`
- `Mini App и веб-магазин: длительность, показанные условия и подтверждение покупки при смене контекста`

## Non-blocking findings

- `TEST-REPORT.md:24-27` still references `GREEN-candidate-r6-tests.log` for
  prior `b9db3675` `8 passed`, while log now contains fixed candidate's
  `24 passed`; documentation-only stale reference (actual follow-up RED/GREEN
  logs clear).
- Broad-run isolation/combo claims for `test_shop_task_preview_truth_60235`
  stated without retained log files; unrelated to changed paths.
- Manifest hash recomputation not possible in read-only lane; all declared
  paths exist and were reviewed.

## Russian outcome

Follow-up `532b4c25…` закрывает найденный дефект: единый target-scoped
предикат применяется в describe/handler/intake, панельный указатель
очищается при target-scoped уточнении и no-progress, старый подтверждённый
адресат удаляется из плоского и вложенного intent, а pending
`source_unavailable` сохраняется без старого человека 5005. RED на прошлом
кандидате и GREEN на исправленном подтверждают именно этот путь; UI,
callback-данные и лимиты не изменены, визуальные evidence применимы к
неизменённой поверхности. Реальный L1/Writer остаётся честно непроверенным.
