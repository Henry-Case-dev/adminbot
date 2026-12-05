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
  `expired_windows`, `claim_expired_window`, `draft_windows_due`,
  `claim_draft_window`, `clear_session_window`), so tests and production use the
  same contract. Sweep claims a window/draft atomically before deleting it (F3).
- Draft `superseded` is monotonic: ordinary `save()` no longer writes that
  column and is a CAS on `revision + superseded=0`. A partial unique index
  (`superseded=0 AND stage NOT IN ('done','cancelled')` per owner) plus a
  repair-before-create step guarantees exactly one active draft even across two
  independent SQLite connections. Stale `save()` returns `None`; callers do not
  redraw.
- `bot._shop_worker_loop` calls `sweep_shop_windows()` on the existing 300 s
  maintenance cycle. No new scheduler/service.

### 2. Checkout window lifecycle

- Starting a new checkout retires the previous draft's visual message for every
  non-terminal draft, including early `awaiting_description`/`awaiting_image`/
  `awaiting_duration`/`awaiting_clarification` with no typed data (F1). The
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
refund confirmations, order history or the ledger. `_handle_back` distinguishes
the checkout source: a bot panel anchor (`panel_message_from_bot=True`) may be
retired on edit failure, while a user-message anchor is never deleted (F7).

## RED baseline on `6d1e66862`

The new file `tests/test_shop_window_lifecycle_02.py` was run before the fix:

```
13 failed
```

All 13 scenarios then in the file failed against the deployed base (the review
independently reproduced the same 13/13). Failures reproduced the owner's §1
observations:

- repeated `/shop` posted another message instead of editing the registered one;
- no window registry existed (`SessionStore`/`SQLitePanelDraftStore` had no
  `window`), so an edit failure could not retire/register a replacement;
- cancellation left the checkout message with `Мои покупки/Закрыть` buttons;
- a checkout edit failure left the old window and sent an unregistered extra;
- an idle window had no cleanup path;
- two users had no independent window registry;
- a new checkout did not retire the previous checkout message;
- a late render for a superseded draft was not rejected.

## Corrective RED/GREEN on `6a6049529` (review F1/F2)

Five new tests were added specifically for the two blockers and run on the
previous candidate `6a6049529` in a detached temporary worktree (then removed):

```
5 failed, 13 deselected
```

- `test_replacing_early_awaiting_draft_removes_old_window` — F1: personality
  3600 → 21600 with the old draft still in `awaiting_description` left the old
  window 9001 and sent 9002.
- `test_sqlite_late_render_and_save_cannot_revive_superseded` — F2 on real
  SQLite: after B superseded A, a late A render/save made A `superseded=0`
  again and edited 9001.
- `test_sqlite_two_connections_leave_exactly_one_active_draft` — F2 race: two
  independent connections left two active rows and no unique index.
- `test_sqlite_supersede_survives_restart` — F2: after restart a stale
  `save(old)` resurrected the old row.
- `test_sqlite_concurrent_start_retires_late_window` — F2 handler race: a first
  start blocked in Telegram while a second start completed left two active
  rows (`9001` and `9002`) and no deletion.

After the corrective the same five tests **pass** (19 passed in the file at that
stage; it later grew with R3/R4 tests).

## Corrective R3 on `ca1138ac5` (review r2 F3/F4)

Five new tests were added for the second review round and run on
`ca1138ac5` in a detached temporary worktree (then removed):

```
4 failed, 1 passed, 19 deselected
```

- `test_done_card_survives_concurrent_start_during_edit` — F3 RED: the
  post-edit guard retired the done card `4242` when a new active draft appeared
  during the edit.
- `test_pending_input_during_first_send_keeps_valid_draft` — F4 RED: a blocked
  first prompt plus a user description saved a valid `preview`, but the late
  send CAS conflict made `_handle_start` cancel it (`get()` → `None`).
- `test_clear_and_claim_bump_revision_and_reject_stale_save` — RED on
  `ca1138ac5`: `clear_session_window` did not advance `revision`, so a stale
  save could restore the cleared `session_message_id`.
- `test_sqlite_claim_cas_and_revision` — RED on `ca1138ac5`: SQLite
  `claim_draft_window` did not advance `revision`.
- `test_repair_legacy_duplicate_active_drafts` — already passed on
  `ca1138ac5` (it locks the repair behaviour in a committed test rather than
  only the reviewer probe).

After the R3 corrective all five pass (24 passed at that stage).

## Corrective R4 on `e4b7b227b` (review r3 F5)

Two new tests were added and run on `e4b7b227b` in a detached temporary
worktree (then removed):

```
2 failed, 24 deselected
```

- `test_edit_fail_and_send_fail_keeps_preview_resumable` — F5 RED: edit failed,
  old window `9001` was deleted before the replacement send; two transport
  failures left `session_message_id=9001` pointing at the deleted message and
  `/shop` had no resume row.
- `test_edit_fail_and_send_fail_keeps_done_card` — F5 RED: the done card
  `4242` was deleted on the same exception path, violating §6.

After the R4 corrective both pass; the whole file is **26 passed** (24 + 2 F5).
**R5/F6** then added three parametrized execute-transport tests, bringing the
file to **29 passed**.

## Corrective R5 on `bafa19c3c` (review r4 F6)

Three parametrized `execute_service_request` transport tests were added and run
on `bafa19c3c` in a detached temporary worktree (then removed):

```
3 failed, 26 deselected
```

- preview plan (`personality` 3600) → no reply, `answers=[]`;
- awaiting-duration plan (`personality` None) → no reply, `answers=[]`;
- intake plan (`moderation`) → no reply, `answers=[]`.

After the R5 corrective all three pass.

**F6 fix:** `_render_session_preview_outcome` and
`_send_duration_choice_outcome` return `SendOutcome`; `_handle_intake_describe`
returns the delivery outcome for the intake branch. `execute_service_request`
uses one `_report_execute_outcome` helper for preview, duration, intake and
awaiting-description: any non-ok outcome for the current token replies with
«Не удалось отправить окно оформления. Откройте /shop, чтобы продолжить.» and
keeps the resumable draft. The earlier empty `_answer` in `_handle_start`'s
preview branch now shows the same text.

**F5 fix:** `_edit_session_message` no longer retires the old window before the
replacement is delivered.

- edit success → terminal cards stay; non-terminal stale windows are retired as
  before.
- edit failure → try `_send_session_message` first. Only on a successful send
  is the old message retired/deactivated.
- send also fails (`transport_error`/`revision_conflict`) → keep the old
  message, remove its keyboard, clear the durable `session_message_id` with
  `revision+1`, set `window_lost=True`, and tell the callback user to continue
  from `/shop`.
- terminal (`done`/`cancelled`) on the exception path → never call
  `_retire_message`; at most deactivate buttons; the confirmation remains.
- `execute_service_request` transport failure now replies with the same
  `/shop` continuation text.

**Resume condition:** `/shop` and `sp:home` show the resume row when
`session_message_id is None`, `stage == "expired"`, **or** `window_lost` is
set. `clear_session_window`/`claim_draft_window` persist `window_lost` and bump
`revision`; `_send_session_message`/successful preview render clears it.

**F3 fix:** the post-edit guard now never retires a terminal card
(`_TERMINAL_DRAFT_STAGES`); done/purchase/refund confirmations stay in the chat
even when a new checkout starts during the edit. Only a stale non-terminal
checkout window is retired.

**F4 fix:** `_send_session_message` returns `SendOutcome(ok, reason)` with
`superseded`, `revision_conflict` and `transport_error`.
`_handle_start`/`execute_service_request` no longer `pop` on a CAS conflict:
a same-token revision conflict keeps the draft and its preview, a transport
error keeps the draft resumable via `/shop`, and only a confirmed supersede is
reported as stale. The late prompt window is still deleted.

## GREEN scenarios

`tests/test_shop_window_lifecycle_02.py` — **29 passed**
(13 original + 5 F1/F2 + 1 sweep-CAS + 5 R3 F3/F4/revision/claim/repair + 2 F5 + 3 F6)

| Scenario | Messages before → after | Deleted / deactivated | Draft resume |
| --- | --- | --- | --- |
| Repeated `/shop` | 1 panel → same panel edited, 0 new | none | n/a |
| Edit failure on main window | 1 old → 1 new, registered | old deleted (`delete_message`) | n/a |
| Delete also refused | 1 old + 1 new | old keyboard removed via `edit_message_reply_markup(reply_markup=None)` | n/a |
| Cancellation | checkout window → terminal text then removed | checkout message deleted; terminal view has no keyboard | draft stage `cancelled` |
| Checkout edit failure | 1 old → 1 new session message | old deleted; new id saved in draft | same draft |
| Idle window (2 h > 30 min UI TTL) | main + checkout → 0 shop windows | both deleted; sweep claims by message-id + unchanged expiry first (F3) | draft survives (`preview`, full text, 24 h expiry) and `/shop` offers resume; resume sends one new checkout message |
| Process restart | same window edited after restart | none | SQLite registry survives; superseded stays superseded |
| Two users | each has one independent window; no deletions when the other reopens | none | independent per user |
| Foreign cancel | no message change | none | owner draft unchanged |
| Late render after new checkout | no send/edit | none | new window untouched |
| New checkout replaces old | old checkout removed, new one message | old checkout deleted | old durable row retained |
| Early awaiting draft replaced (F1) | old prompt window → new prompt window | old `awaiting_description` window deleted | exactly one active row |
| Late SQLite render/save after other connection (F2) | no send/edit | none | old row stays `superseded=1`; only B active |
| Two SQLite connections create concurrently (F2) | one active row | none | partial unique index enforces it |
| Blocked first start after second start (F2) | late window created then deleted | late window deleted | one active row, second window kept |
| Blocked first send + pending description (F4) | prompt window removed, preview kept | late prompt deleted | same draft `preview`, description + preview id preserved |
| Done card + concurrent start during edit (F3) | done card kept | none | done row/message id unchanged; newer draft active |
| Preview edit fail + both sends fail (F5) | old preview kept, keyboard removed | none (old message not deleted) | `session_message_id=None`, `window_lost=True`, revision+1; `/shop` resume reopens the preview |
| Done edit fail + both sends fail (F5) | done card kept | none (keyboard removed only) | done row/sid 4242 unchanged; confirmation preserved |
| execute_service_request transport fail: preview/duration/intake (F6) | no window created | none | draft preserved (`sid=None`, stage kept), user gets `/shop` continuation reply, `/shop` resume works |
| clear/claim revision bump | cleared id cannot be restored by stale save | none | `revision+1`, stale `save` → `None` |
| Legacy duplicate repair | one newest active row, terminal/other users untouched | none | v61 index present, text preserved |
| Close shop with parallel checkout | main + checkout removed | both deleted | draft `preview` kept, `session_message_id=None` |
| Schema v61 fresh + v60 copy | additive table, unique index and one migration row | no existing row touched | drafts preserved |

### Existing tests and metrics

- New file `tests/test_shop_window_lifecycle_02.py`: **29 passed**.
- Reviewer key set (`test_shop_claims_conflict`, `test_shop_panel`,
  `test_shop_dynamic_panel`, `test_shop_window_lifecycle_02`): **107 passed**.
- Focused 12-file set from the R2 report
  (`panel`, `dynamic_panel`, `claims_conflict`, `window_lifecycle`,
  `natural_purchase`, `editable_preview`, `preview_term`, `durable`,
  `panel_lifecycle_58`, `release_258298`, `release_258297`, `union_grants`):
  **268 passed**.
- All `tests/test_shop*.py` (40 files):
  **1056 passed, 31 failed**.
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

The `tests/test_shop_claims_conflict.py` version pins were made exact:
`PRAGMA user_version == 61` for fresh/upgraded and a v58-runner database that is
already at head. The v58/v59 migration rows and index shape remain explicitly
asserted, so the exact head pin does not mask the older contracts.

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
- **Close semantics (F5).** `Закрыть` on the main panel closes the shop and also
  retires a parallel checkout window. `Закрыть` on a checkout card closes only
  that card; the main shop remains reachable. Both keep the durable draft. This
  is the explicit semantic; no new product decision was invented.
- **Terminal cards (F3 r2).** The post-edit guard never removes a terminal
  `done`/purchase/refund card; a successful purchase/status card is kept as the
  payment/result confirmation required by §6. Cancelled checkout windows are
  removed (or left as text without a keyboard) by the explicit cancel path,
  not by the guard. Free-service completion cards are the task result and are
  kept for the same §6 reason.
- **Sweep CAS (F3 r1).** The sweep no longer deletes by snapshot: it atomically
  claims a window only if the message id and expiry are unchanged, and a draft
  window only if the id and `updated_at` are unchanged. A concurrent button
  press wins and the window is left alive.
- **Revision seam (r2).** `clear_session_window` and `claim_draft_window` now
  increment `revision`, so a stale `save()` holding the old revision cannot
  restore a cleared `session_message_id`.
- **`_handle_back` / `_handle_recover` (r2).** Back cancels only the clicked
  token, not any newer active draft. An old superseded-token resume is rejected
  when the newer active draft already has material user data; an empty newer
  draft may still be replaced by explicit resume.
- **Repair test (r2).** `test_repair_legacy_duplicate_active_drafts` now locks
  the legacy duplicate repair in the committed suite: newest row active,
  older duplicates superseded, done/cancelled/other-user rows untouched,
  unique index present, text preserved.
- **Exception-path window replacement (F5).** Edit failure now tries the new
  window before touching the old one. If both edit and send fail, the old
  message is kept and de-keyboarded, `session_message_id` is cleared with
  `revision+1`, `window_lost` is persisted, and the user is told to continue
  from `/shop`. Terminal `done`/`cancelled` cards are never retired on this
  path; only their keyboard is removed.
- **execute_service_request failures (F6).** Preview, duration, intake and
  awaiting-description all return `SendOutcome`; any non-ok outcome for the
  current token replies with the `/shop` continuation text and keeps the
  draft. `_handle_start` preview failure also shows text instead of an empty
  callback answer.
- **Pins (F4 r1).** `test_shop_claims_conflict.py` and the v61 tests now pin
  exact head `user_version == 61` while still asserting the v58/v59 rows and
  index shape explicitly.
