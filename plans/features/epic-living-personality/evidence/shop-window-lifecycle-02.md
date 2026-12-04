# SHOP-WINDOW-LIFECYCLE-02 — visual window lifecycle (owner 2026-12-05)

Status: **candidate committed for independent review.** No push, no deploy, no
production/SSH access, no paid provider calls, no live Telegram E2E in this
unit.

## Candidate

- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-98ba8181`
- Branch: `fix/shop-window-lifecycle-02`
- Base: `6d1e66862` (deployed 2.58.310) + the verbatim owner directive commit
  `2fa2c9a98` (`plans/owner_inputs/2026-12-05-shop-window-lifecycle.md`)
- Product/evidence commit: the commit that adds this file (see branch tip)
- Owner source: `plans/owner_inputs/2026-12-05-shop-window-lifecycle.md`
  (§§1–6, read verbatim; not edited)

## What changed

### 1. One live window per user instead of a chain

`handlers/shop_panel.py`

- `open_shop_panel` looks up the user's registered main window and edits it
  via `edit_message_text`; it sends a new message only when no window exists or
  the old message cannot be edited/deleted.
- Every main-panel transition (`sp:home`, `sp:p:*`, `sp:hist`, `sp:start`)
  renders through one helper and registers the resulting message id.
- A stale main-panel button is rejected with a short `Кнопка устарела. Откройте
  /shop заново.` when a newer window is registered for that user/chat.
- `_edit_message` now retires the old message and returns/registers the
  replacement id on an edit failure instead of silently posting a second card.

`services/shop_panel_store.py` + `services/database.py`

- Additive schema v61 `shop_panel_windows` (owner `chat_id/user_id`, `kind`,
  `message_id`, activity/expiry). It is transport identity only; draft text,
  orders, claims, payments and ledger stay in their existing tables.
- `SessionStore` and `SQLitePanelDraftStore` expose the same registry methods
  (`register_window`, `window`, `touch_window`, `close_window`,
  `expired_windows`, `draft_windows_due`, `clear_session_window`), so tests and
  production use the same contract.
- `bot._shop_worker_loop` calls `sweep_shop_windows()` on the existing 300 s
  maintenance cycle. No new scheduler/service.

### 2. Checkout window lifecycle

- Starting a new checkout retires the previous draft's visual message while the
  previous durable draft row and typed text stay in the database.
- Every checkout transition (`edit`, duration, intake edit/clarification,
  errors, recovery) edits the registered `session_message_id`.
- Cancellation renders the terminal text once and then deletes the window; if
  Telegram refuses deletion the terminal text stays without a keyboard (the
  cancelled view now has no buttons).
- Closing the shop deletes the main window and also retires a parallel checkout
  window, but keeps the durable draft resumable.
- An edit failure on a checkout message deletes the old message, sends the same
  view once and registers the new `session_message_id`.
- A stale callback for a deleted/uneditable window answers with the same
  `Оформление устарело. Откройте /shop заново.` and never re-posts the card.

### 3. Independent TTLs

- `PANEL_SESSION_TTL` remains 24 h: the draft row, typed text and order state
  are never deleted by inactivity.
- New `PANEL_WINDOW_TTL = 30 min` applies only to the interactive Telegram
  message. Basis: an abandoned inline keyboard in a group chat is visual noise;
  30 min of no interaction is stale UI, while the draft's 24 h recovery window
  is unchanged. The boundary is predictable: after 30 min the window is removed
  (or de-keyboarded), the draft remains, and `/shop` offers
  `▶ Продолжить оформление`.
- The maintenance loop runs every 300 s, so deletion happens within one cycle
  after the boundary.

### 4. Multi-user / race safety

- Windows and drafts are keyed by `(chat_id, user_id)`; opening one user's shop
  never touches another user's window.
- Existing token ownership, CAS `claim_confirm`, durable drafts and grants are
  preserved unchanged.
- A late render for a superseded draft is rejected if another draft owns the
  current window (`_edit_session_message`), so an old LLM result cannot
  recreate/overwrite the newer window. The order/financial result itself is
  still durable; only the stale visual is suppressed.
- Repeated/foreign/stale callbacks keep their existing ownership checks.

### 5. Visual contract

No new visual design was invented. The previously approved dynamic main panel
(active services, initiator, remaining time, in-process orders/votes, catalog,
history, my purchases, active actions) remains the same and is still covered by
`tests/test_shop_dynamic_panel.py`. Free services still use the approved
zero/none price wording without Stars warnings. Errors/clarifications edit the
current checkout window; short non-interactive notices remain callback answers.
The only added control is the compact `▶ Продолжить оформление` resume row when
the saved draft's window no longer exists.

### 6. What is never deleted

Cleanup only touches messages registered as shop windows. It does not delete
user messages, task results, generated images, active polls/votes, payment or
refund confirmations, order history or the ledger. The `_handle_back` path uses
`retire_on_failure=False` for the message the checkout was started from, so a
legacy/user-message anchor is never deleted if Telegram refuses to edit it.

## RED baseline on `6d1e66862`

The new file `tests/test_shop_window_lifecycle_02.py` was run before the fix:

```
10 failed, 2 warnings
```

Failures reproduced the owner's §1 observations against the deployed base:

- repeated `/shop` posted another message instead of editing the registered one;
- no window registry existed (`SessionStore`/`SQLitePanelDraftStore` had no
  `window`), so an edit failure could not retire/register a replacement;
- cancellation left the checkout message with `Мои покупки/Закрыть` buttons;
- a checkout edit failure left the old window and sent an unregistered extra;
- an idle window had no cleanup path;
- two users had no independent window registry;
- a new checkout did not retire the previous checkout message;
- a late render for a superseded draft was not rejected.

## GREEN scenarios

`tests/test_shop_window_lifecycle_02.py` — **13 passed**

| Scenario | Messages before → after | Deleted / deactivated | Draft resume |
| --- | --- | --- | --- |
| Repeated `/shop` | 1 panel → same panel edited, 0 new | none | n/a |
| Edit failure on main window | 1 old → 1 new, registered | old deleted (`delete_message`) | n/a |
| Delete also refused | 1 old + 1 new | old keyboard removed via `edit_message_reply_markup(reply_markup=None)` | n/a |
| Cancellation | checkout window → terminal text then removed | checkout message deleted; terminal view has no keyboard | draft stage `cancelled` |
| Checkout edit failure | 1 old → 1 new session message | old deleted; new id saved in draft | same draft |
| Idle window (2 h > 30 min UI TTL) | main + checkout → 0 shop windows | both deleted | draft survives (`preview`, full text, 24 h expiry) and `/shop` offers resume; resume sends one new checkout message |
| Process restart | same window edited after restart | none | SQLite registry survives |
| Two users | each has one independent window; no deletions when the other reopens | none | independent per user |
| Foreign cancel | no message change | none | owner draft unchanged |
| Late render after new checkout | no send/edit | none | new window untouched |
| New checkout replaces old | old checkout removed, new one message | old checkout deleted | old durable row retained |
| Close shop with parallel checkout | main + checkout removed | both deleted | draft `preview` kept, `session_message_id=None` |
| Schema v61 fresh + v60 copy | additive table and one migration row | no existing row touched | drafts preserved |

### Existing tests and metrics

- Targeted shop/panel/draft/CAS/migration set (19 files):
  **493 passed**.
- Earlier focused panel set (12 files): **252 passed**.
- All `tests/test_shop*.py` (44 files):
  **1037 passed, 31 failed**.
- The same 31 failures are **base-identical on `6d1e66862`** (verified in a
  detached temporary worktree, then removed). Root cause is pre-existing
  `ActionGrantsPort.issue_for_order` returning `None` for the affected
  personality/task fixtures (the base emits `claim schema unavailable; legacy
  slot path` and fails `assert grant_id` before any panel change). They are not
  caused or masked by this unit.
- `py -3.12 -m py_compile handlers/shop_panel.py services/shop_panel.py
  services/shop_panel_store.py services/database.py bot.py
  tests/test_shop_window_lifecycle_02.py` — OK.
- `git diff --check` — OK.

## Test scope note

The `tests/test_shop_claims_conflict.py` version pins `user_version == 60` were
updated to `>= 60` because v61 is an additive append-only migration; the test's
real contract (v59/v58 rows survive once, index shape intact) is unchanged and
still asserted.

## Honest gaps

- **No live Telegram E2E in this unit.** The owner §7 live checklist
  (actual chat message count, visual appearance, real edit/delete permissions)
  must be run through the existing Telegram E2E Gateway in «Тестовая» during the
  epic acceptance. The fake transport here counts send/edit/delete and proves
  the handler contract, not real Telegram rendering.
- **Web panel unchanged.** §5 says the web panel stays administrative/reserve;
  no web route/UI was changed.
- **Superseded drafts are not listed in a new "drafts" screen.** The current
  active draft is resumable from `/shop` after idle cleanup; replacing a draft
  retires its visual message and explicitly tells the user the previous draft
  was replaced. Draft rows remain in the existing DB. If the owner wants every
  superseded draft individually re-openable, that is a separate visual-product
  decision, not invented here.
- **TTL value.** 30 min is a UI-only inactivity boundary with the documented
  basis above; it is independent of the 24 h draft lifetime and does not limit
  any service or purchase.
- **Pre-existing test failures.** 31 personality/task grant-fixture failures
  exist on the base commit and are reported rather than hidden or "fixed" by
  weakening the shop.
- **Close semantics.** Closing the shop removes a parallel checkout *window* but
  deliberately keeps the durable draft; a later `/shop` offers
  `▶ Продолжить оформление`. This preserves typed work and avoids accidental
  cancellation.
