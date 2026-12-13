# SHOP-EXEC-PERSONALITY-TASK-01 — r8, truthful 409 after a failed cancel transition

Corrective round for the blocking finding M1 of the independent r7c review
(`evidence/shop-exec-personality-task-review-r7c/REVIEW.md`): the admin cancel
of a paid temporary personality reported «личность продолжает действовать»
also when the paid Core had already been removed and only the durable
transition had failed. That was a false user-facing statement introduced by
the F1 fix.

- Candidate: `98dc39412603585afc9e21378f508734c6a9da78` / tree
  `644cce61227ded5574c1cd840377ae5fa2192b5b`
- Parent (reviewed F1 fix): `654fc8bfc5376ad33e4e381716a655eb8a752a1f` /
  tree `6d43430dd675f9677919a776fcf63bb68fb2ecf0`
- Base: `70a34a62db228831c9209329a904a34441e6eb29` / tree
  `48880cc89af303e7b97871d70cf917c112d42e60`
- Scope: `services/shop_personality_effect.py`, `web/api/shop.py`,
  `tests/test_shop_personality_admin_cancel.py`. No prompt/Writer, price/ACL,
  scheduler, directive engine, schema, `bot.py`, deploy, Telegram/Stars or
  production change. Evidence is committed separately from the product fix.

## Defect and invariant

`PersonalityEffect._cancel_session` removes the `shop.personality` overlay
(the live paid Core) **before** the durable directive transition. When the
clear succeeds and the transition then fails (control-DB write failure, a race
with expiry, a refused CAS), the base personality is already back. The web
route treated every falsy result as "clear failed" and returned:

- «Не удалось вернуть обычную личность. Отмена не применена, личность
  продолжает действовать. Повторите попытку.»

The admin was told the purchased persona still acts although it is gone.

Invariant: the 409 text must describe the state the product is actually in.
`clear_failed` (the overlay write was refused) keeps the "still acts" text;
`transition_failed` (the overlay is gone, the row is unconfirmed) says the
ordinary personality is restored and asks for a retry. No failure becomes a
success.

## Fix

1. `services/shop_personality_effect.py`
   - New `CancelOutcome(ok: bool, reason: str)` named tuple and five reason
     constants: `cancelled`, `already_terminal`, `clear_failed`,
     `transition_failed`, `not_found`.
   - `_cancel_session` is still the ONE primitive, with the same ordering
     (overlay clear, then transition). It now returns `CancelOutcome`:
     - clear refused/raised or no selector → `(False, clear_failed)`; the
       session stays `ACTIVE` and the overlay stays applied;
     - no directive row to stop → `(True, cancelled)` after a real clear;
     - transition ok → `(True, cancelled)`;
     - directive already terminal → `(True, already_terminal)` (treated as a
       completed cancellation, as before);
     - transition refused/raised while the row was live →
       `(False, transition_failed)` (the overlay is already cleared).
   - `cancel(order, ...)` still returns `bool` (`outcome.ok`), so the panel,
     buyer-cancel, free-task and stop callers and their tests are unchanged.
   - `cancel_directive(directive_id, ...)` returns `CancelOutcome`; an unknown
     directive is `(False, not_found)` (the web route already 404s on its
     read-before-cancel, which is unchanged).
2. `web/api/shop.py::_cancel_personality_directive`
   - `outcome.ok` → the existing success payload (durable row state read back,
     `personality_cleared: true`).
   - `reason == transition_failed` → HTTP 409 with the NEW text
     «Обычная личность восстановлена, но отмену не удалось подтвердить.
     Повторите попытку.»
   - any other refusal (`clear_failed`, and the rare `not_found` race) → HTTP
     409 with the previous truthful «Отмена не применена, личность продолжает
     действовать. Повторите попытку.»
   - the 503 unwired/exception paths, the 404 read-before-cancel and the
     generic task/`moderation_admin_restore` paths are untouched.

### Reason → response mapping

| Effect outcome | HTTP | Admin text |
|---|---|---|
| `ok` (cancelled / already_terminal) | 200 | success payload with the actual row state |
| `transition_failed` | 409 | «Обычная личность восстановлена, но отмену не удалось подтвердить. Повторите попытку.» |
| `clear_failed` | 409 | «Не удалось вернуть обычную личность. Отмена не применена, личность продолжает действовать. Повторите попытку.» |
| `not_found` (row vanished after the 404 read) | 409 | same as `clear_failed`: the overlay is still applied |
| effect unwired | 503 | «Не удалось вернуть обычную личность. Смена личности сейчас недоступна.» |
| effect raised | 503 | «Не удалось вернуть обычную личность. Попробуйте ещё раз.» |

Copy check (unslop-ui / visual-quality, Light): the new string states the
actual result and the next step, no ids, enums, technical terms, em dashes or
joined clauses. It is surfaced verbatim by `web/app.js`
(`shopAdminCancelAction` → `shopAdminNotice = e.detail`); no markup, layout,
tokens or controls changed.

## Regression (review's N3)

`tests/test_shop_personality_admin_cancel.py::test_cancel_whose_transition_fails_after_clear_tells_restored`
patches only `managed_directives.cancel_directive` (the durable transition
used by `_cancel_session`) to raise, while the real overlay clear runs:

- 409, detail contains «Обычная личность восстановлена», does not contain
  «продолжает действовать», body has no success;
- `prompt_composer.resolve_core_ref(CHAT)` returns the base Core (source is
  not `temporary`, text is `BASE_CORE`, no persona) — the paid Core is really
  gone;
- the directive row is still `ACTIVE` (not reported cancelled);
- after the fault is removed the same cancel returns 200,
  `personality_cleared: true`, the row is `CANCELLED`, base Core stays.

RED control on the old candidate product files (new test present): 1 failed —
`assert 'Обычная личность восстановлена' in 'Не удалось вернуть обычную
личность. Отмена не применена, личность продолжает действовать. Повторите
попытку.'` (`test-logs/red-old-candidate-654fc8bf.txt`), i.e. the test
reproduces M1 and is not a tautology.

Mirror case (clear refused, PG down) is covered by the existing
`test_cancel_that_cannot_clear_overlay_reports_no_success`: 409, row `ACTIVE`,
paid Core still resolves; after the writer recovers the same cancel converges
to 200. Its assertions were kept and one distinguishing assertion was added
(`«личность продолжает действовать»` present), so the clear-failure text
cannot silently be replaced by the transition text. No existing expectation
was changed or weakened; there was no other test asserting the old 409 string
for the transition path.

## Tests (candidate `98dc3941`)

| Command | Result |
|---|---|
| `pytest tests/test_shop_personality_admin_cancel.py -q` | 9 passed |
| affected suites (15 files: web, web-prepay, admin-actions/expiry/free/ inheritance, cancel-intent, panel, panel-lifecycle, dynamic-panel, personality-task-effects, managed-directives, managed-directives-sequence, durable, ui-backend; same list as r7) | 442 passed |
| `pytest tests/test_shop_*.py -q` | 1905 passed, 4 failed (pre-existing on base, unchanged names) |
| `node tests/js/shop_ui_test.js` | `SHOP-UI-OK` |
| RED control on `654fc8bf` product files | 1 failed as expected (M1 text) |
| `py_compile` changed modules, `git diff --check` | OK / clean |

The 4 broad failures are the same pre-existing ones recorded in
`evidence/shop-exec-personality-cancel-r7`: `test_shop_settlement_fix_2026_12_12`
(`test_two_compatible_shared_purchases_both_hold`),
`...r2_2026_12_12` (`test_compatible_shared_behavior_overlays_coexist_and_survive_cancel`),
`...r4_2026_12_13` (`test_reverse_free_agreement_zero_price_is_not_rejected`),
`test_shop_task_plan_contract_2026_12_12`
(`test_opposite_chatwide_task_purchase_is_refused`). They fail identically on
the base with product files restored and are unrelated to this route.

Retained logs: `test-logs/admin-cancel.txt`, `test-logs/affected-suites.txt`,
`test-logs/broad-shop.txt`, `test-logs/node-shop-ui.txt`,
`test-logs/red-old-candidate-654fc8bf.txt`. An earlier broad log that
overlapped with the RED-control file swap was discarded and replaced by the
clean re-run above (during the overlap the r8 test module could be collected
against the old product file, which is not a product result).

## Honest gaps

- **F2 is still open.** No real Writer/LLM run with the paid temporary
  personality and the base persona returning after cancel/expiry was executed:
  this container has no real product LLM calls. That remains required for full
  product acceptance, not for the code correctness of this fix.
- **Rendered copy is not verified in a live interface.** The 409 and 503
  strings were not rendered in Playwright/Browser Use here (the admin panel
  needs an authenticated live app). The single changed string is server text
  shown verbatim in `shopAdminNotice`; a Reviewer-owned rendered check
  (desktop 1440/1280/1024 and mobile 390/360 portrait / 844 landscape, long
  409 wrapping, contrast, reload) is still required for full acceptance.
- No live Telegram/Stars, no deploy, no queue/DB writes, no `REVIEW.md` and no
  acceptance claim in this round.

## Package

- `candidate.diff` — `git diff 70a34a62 98dc3941` for the three files.
- `delta-r8.diff` — `git diff 654fc8bf 98dc3941` for the three files.
- `source/` — the changed files at the candidate; `source/base/` — the two
  product files at base `70a34a62` (the admin-cancel test file does not exist
  on base).
- `IDENTITY.json`, `identity.txt` — commit/tree/worktree identity.
- `SHA256SUMS` — every file above; verify with `sha256sum -c SHA256SUMS`.
