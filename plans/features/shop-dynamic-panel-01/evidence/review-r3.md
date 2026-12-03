# SHOP-DYNAMIC-PANEL-01 (Wave 3) — independent review r3 (R2-F1 corrective)

Status: **APPROVED_FOR_RELEASE_PREPARATION** — the R2-F1 refund-label
regression is fixed, and the r2-verified labels are preserved.
Read-only product review; only this evidence file was added. No product edit,
push, deploy, SSH, or real Stars.

## Exact candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DYNAMIC-PANEL-01-e82f6f03cf64-ee830631`
- Branch tip before this evidence commit: `ddfeb3f13fb8cce72b797177eeca9f8a33253c10`
- Tip tree: `d8804055dcc9836e9eee86c13d2d649e2e7e04e3`
- Product commit: `c9c3d4d551db5e857b7edb9674471e2515dacdec`
- Product tree: `e8a95731d171a5990e652368f21d213d101df8db`
- Base: `fd0e8465a9ef738fee97a909a9187e3b9797e593` (2.58.299; verified ancestor)
- R2-reviewed candidate: `ffa7bfa5`

Product delta `ffa7bfa5..HEAD` is exactly the two claimed files:

```
M services/shop_panel.py            (+11)
M tests/test_shop_dynamic_panel.py  (+87/-1)
```

plus docs (`implementation.md` modified, prior `review-r2.md` added by the r2
review). The r3 product commit itself is 2 files, 97 insertions / 1 deletion.
No claim-release, auction/conflict, migration, settings, prompt, media, key,
web-route, JS or version file is in the delta. `implementation.md` records
R1-N2 (global avatar bought in another chat absent from this chat's main
list/history) as backlog and does not claim it fixed.

## R2-F1 RED/GREEN

- Reverting only `services/shop_panel.py` to `ffa7bfa5` (tests at HEAD):
  **1 failed, 12 passed** — the failure is exactly
  `test_refund_pending_delivered_effect_keeps_refund_label`.
- Restored HEAD: **13 passed** (12 prior + 1 new).

The new test is real-store, not a fake label check: it starts a real paid
personality purchase, drives the real `handle_successful_payment` /
`start_execution` / `mark_delivered` path, calls the real
`record_refund_pending` (asserting the order stays `DELIVERED` with
`financial_state=REFUND_PENDING`), then drives the real panel handler. It
asserts both `/shop` «Недавно завершено» and `sp:hist` show `Возвращаю звёзды`
and never `Выполнено`, then calls `mark_refunded` and asserts `Звёзды
возвращены` and still no `Выполнено`.

## Reverse-case matrix (independent probe, real store + real handler)

A temporary standalone probe (removed after use) reproduced the full matrix:

| State | `/shop` recent | `sp:hist` | Forbidden |
|---|---|---|---|
| delivered + `REFUND_PENDING` | `Возвращаю звёзды` | `Возвращаю звёзды` | `Выполнено` absent |
| `REFUNDED` (status/financial) | `Звёзды возвращены` | `Звёзды возвращены` | `Выполнено` absent |
| delivered + `REFUND_ATTENTION` | `Проверяю состояние платежа` | same | `Выполнено` absent |
| replaced (`applied` row) | `Заменена новой услугой` | same | `Выполнено` absent |
| genuinely completed delivered effect | `Выполнено` | `Выполнено` | — |
| buyer-stopped delivered effect | `Отменено` | `Отменено` | `Выполнено` absent |
| still-active delivered effect | `Сейчас активно` | empty history | `Выполнено` absent; card `Сейчас: активно` |

The r2 replacement test, stopped-effect test, completed test and full card
state test all still pass (13/13), so the r2 labels did not regress.

## Diff-level safety

- The delta edits only `_completion_status`: it now returns `status_text` for
  `REFUND_ATTENTION`/`REFUND_PENDING`, then `Звёзды возвращены` for
  `REFUNDED`, before the buyer-cancel and delivered-effect shortcuts. No other
  label path, claim release, auction/conflict code or write path is changed.
- `git diff ffa7bfa5..HEAD -- services/shop_orders.py services/shop_claims.py`
  is empty; the r1/r2 claim-release seam is untouched.
- `git diff --check ffa7bfa5..HEAD` and `fd0e8465a..HEAD` — OK.
- `py -3 -m compileall -q services handlers web bot.py` — OK.
- No forbidden change category in the r3 delta.

## Tests and counts

- `tests/test_shop_dynamic_panel.py`: **13 passed**.
- Full shop set (26 `tests/test_shop_*.py` files): **619 passed, 4 failed**.
- The 4 failures are the pre-existing `grant_unavailable` set, reproduced
  base-identical on a temporary detached `fd0e8465a` worktree (removed
  afterwards): `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`,
  `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`.
  One was re-checked with `--tb=line`: `reason='grant_unavailable'`. No new
  failure exists.

## Non-blocking notes / evidence gap

- A delivered effect that is both buyer-stopped and later put into
  `REFUND_PENDING` now takes the refund label (matching `status_text`'s
  refund-first priority) instead of `Отменено`. The normal buyer-stopped case
  remains `Отменено`; the combined state is rare and consistent with the
  existing status contract.
- A refund requested while the effect is still live stays in the active branch
  (`Действует до`); that is pre-existing behavior outside this delta and not
  part of R2-F1.
- Native Telegram text/inline-keyboard surfaces only. Playwright/Browser Use
  cannot render them; a live Telegram rendering check would require deploying
  this candidate (forbidden here). The text/keyboard contracts are exercised
  through the real handler with real stores. This is the honest remaining
  evidence gap, not a claim the live client was observed.

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION** — R2-F1 is fixed (RED/GREEN, real stores),
the r2 reverse labels are preserved, no new failure or forbidden change exists,
and R1-N2 remains honestly recorded backlog.