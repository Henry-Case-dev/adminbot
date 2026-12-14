# Independent review — MODERATION-MEDIA-SCOPE-01 (re-review after accumulation fix)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d89b2da43ffeG83k8h54fcNe9q` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-media-scope` at new candidate
> `ae9d681db761b890c9b876dd521deb4f95426fcc`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact candidate:** `ae9d681db761b890c9b876dd521deb4f95426fcc`
(branch `fix/moderation-media-scope-2026-12-14`, parent `9b25333a`; remote ref
confirmed). Changes vs `9b25333a`: only
`services/shop_moderation_intent.py`,
`tests/test_moderation_media_scope_01.py` and evidence (SHA of other
services/tests in `SHA256SUMS` match prior review). Files unchanged by
Reviewer; `REVIEW.md` not created by Reviewer.

## Blocking findings

None. Previously identified defect fixed.

**Fix verification:**
- `services/shop_moderation_intent.py:3607-3638` — new
  `_merge_accumulated_media_snapshot`: fields already owned by shop
  (`previous_fields`) keep value from `previous_snapshot`; new requested
  fields take fresh observed value; if no observation entry is removed
  (`pop`) rather than granted.
- `services/shop_moderation_intent.py:5479-5499` — merge called on
  accumulation into `intent["restricted_fields"]` and `_record_pending`, so
  merged snapshot and restricted_fields are atomically persisted in
  `desired_json`, then used by `media_allow`, restart/expiry/renewal and
  whole-media accumulation.
- Scenario `photo` → admin `video=false` → shop `media_restrict(video)` →
  `media_allow` now preserves `can_send_videos=false`
  (`test_accumulated_subset_does_not_restore_independent_admin_video`).
- Whole-media accumulation, restart accumulation, expired origin + independent
  admin video covered; existing single-origin/admin-rights/renewal/price/vote/
  ledger tests not weakened.

## Tests / evidence

- `RED-accumulation-prefix-9b25333a.txt`: 3 failed / 49 passed — three new
  regression tests fail on old candidate.
- `RED-new-tests-base.txt`: 25 failed / 27 passed; `GREEN-new-tests.txt`:
  52 passed.
- `GREEN-focused-suite.txt`: 388 passed; `GREEN-moderation-broad.txt`:
  632 passed / 5 failed, five FAILED identical to
  `BASE-moderation-broad.txt` (578 passed / 5 failed).
- `GREEN-shop-media-suites.txt`: 733 passed / 1 skipped;
  `GREEN-prompt-seals.txt`: 13 passed.
- Logs/SHA256SUMS/commands.txt updated; `VISUAL-REUSE.txt` confirms no
  UI/copy-file changes and only helper/accumulation block modified.

## Visual review

**Scope:** `Telegram: модерация — ограничение запрошенных видов медиа и карточка/результат`
**Exact candidate:** `ae9d681db761b890c9b876dd521deb4f95426fcc`
**visual_review verdict: passed**
Equivalence confirmed: `web/api/shop.py`, lifecycle/intake/effects/
managed_directives/prompt_registry unchanged vs `9b25333a`; in
`shop_moderation_intent.py` only `_merge_accumulated_media_snapshot` and
accumulation block changed; `build_question`, `action_text`,
`_action_details_lines`, buttons/callbacks/result copy unchanged. Existing 8
PNG and `rendered_checks.json` (0 overflow, expected text) valid for new
candidate.

## Non-blocking

- `evidence/moderation-media-scope-01/commands.txt:12` stale comment «21
  failed, 27 passed» for `RED-new-tests-base.txt`, while actual log/README
  say 25 failed / 27 passed.
- Prior non-blocking notes retained: `всё медиа` with `ё` not recognized as
  whole-media marker, safely goes to clarification; `condition_invalid` in
  intake uses deletion wording for unknown media-filter fallback path; no
  separate candidate log for two old legacy prompt-pin tests (README says
  same fail on base and candidate).
- Evidence logs/PNG produced by Builder; Reviewer read-only checked code,
  logs, SHA composition and visual artifacts, did not rerun tests/browser via
  separate executor. Real Telegram/Stars/live LLM/deploy not performed or
  claimed — honest non-functional gap for this local candidate.

## Russian outcome

Исправление корректное: при накоплении запретов медиа старый снимок
сохраняется только для уже принадлежащих магазину полей, новые поля получают
актуальное состояние, независимое ограничение администратора больше не
снимается обратным `media_allow`. Регрессионные тесты и обновлённые логи
подтверждают фикс; визуальная часть эквивалентна ранее принятой. Кандидат
`ae9d681db761b890c9b876dd521deb4f95426fcc` готов к контролируемой поставке;
замечания только неблокирующие.
