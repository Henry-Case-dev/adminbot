# Release 2.58.323 — исправления живой приёмки модерации (2026-12-07)

## Identity

- **Base:** `2.58.322` / `ae6e0d3a3b6a835b45c1fd9c9b41a81ea4553a94`
  (`release/2.58.322-speech`, approved: 2.58.321 moderation + speech merge).
- **Branch:** `fix/moderation-live-fixes-258323` (from `ae6e0d3a`).
- **Code candidate:** `5cc699400caa53900c070feb91648d9d206b1143`.
- **Code candidate tree:** `865922763b100f63c289ec35fefe91c75755cc37`.
- **Version:** `2.58.323`.
- **Evidence date:** 2026-12-07.
- **Schema:** unchanged (SQLite v48, DDL 0, no migrations).

Live production evidence used: 2.58.321, chat «Тестовая», UTC
(msg 799 service-request refusal, msg 802 unanswered ordinary reply,
`loop_lag 5265–10901 ms`, `[shop-vote] notification tick failed`,
`shop_panel_store.get → _expire_due → database is locked`,
`shop_votes.py:838 atomic (BEGIN IMMEDIATE)`).

## Diagnosis (mechanism)

### 1. Moderation could not start: write on the read path

`SQLitePanelDraftStore.get()` / `peek()` / `by_token_any()` / `by_token()`
executed `_expire_due()` (an `UPDATE`) + `self._conn.commit()` on every read.
With another writer active, that UPDATE waited `busy_timeout=5000 ms` and then
raised `sqlite3.OperationalError: database is locked`.

Two real callers made this a user-visible failure:

- `handlers.shop_panel.execute_service_request` reads `_sessions.get()` before
  starting the checkout. The exception propagated to
  `services.direct_chat_service` (`[direct] service request branch failed`),
  which converted it into `handled=False` and the generic refusal
  «Сейчас запустить его не удалось» (msg 799). The turn was not retried and the
  refusal did not distinguish contention from a real business refusal.
- `handlers.shop_panel._has_pending_session` is an aiogram router **filter**
  installed before the normal conversation handlers. It calls
  `_sessions.peek()` on every incoming message. A raised `OperationalError`
  escapes the filter before the Direct router, so the update can be dropped
  without any reply (the observed loss of the ordinary turn around msg 802).

The durable `stage='expired'` sweep is housekeeping, not a read-side
correctness requirement: the read already has `expires_at`, so it can compute
the same view without writing.

### 2. Event-loop freeze: a write transaction spanning an `await`

`ShopPaymentService.authorize_free()` opened `with self._atomic():`
(`BEGIN IMMEDIATE`) and then did `scoped_catalog = await self.catalog_for(...)`
inside that transaction. The loop suspended while holding the SQLite write
lock. On the same loop, `ShopVoteNotifier.tick()` executed synchronous
`cancel_terminal_notifications()` → `ShopVoteStore.atomic()` →
`BEGIN IMMEDIATE`, which waited its `busy_timeout` (5 s). The lock holder could
only resume on the very loop that was blocked, so each tick froze the loop for
~5 s and then raised `[shop-vote] notification tick failed`. This is the
`loop_lag 5265–10901 ms` and the general unresponsiveness; it also widened the
window for every other `database is locked`.

An AST audit of `with *.atomic()` bodies in non-test code found exactly this
one `await` inside a transaction; all other atomic bodies are synchronous.

### 3. Ordinary conversation lost its answer

The lost turn was not a “pending order swallowed normal text” rule:
`_pending_session_accepts_text` already returns `False` for a plain
`awaiting_description` message that is not a reply to the session prompt, so
the pre-L1 `try_pending_session` correctly returns `False`. The actual loss is
the combination above: the router filter performed a write on read and could
raise before L1, and the loop was blocked by the tick. The draft itself was
never supposed to become a global text mode.

### 4. Identity source unavailable ≠ participant not found

`services.participant_directory` already returned the typed
`source_unavailable`. But `_RESOLUTION_REASONS` in
`services.shop_moderation_intent` had no entry for it, so `_explicit_target`
fell through to bounded roster matching and returned `target_unresolved_reply`.
`_unresolved_target_text` also derived the prefix only from the transient
`parsed.target_resolution`, and the clarification params did not persist that
typed status. A later parse/answer therefore lost “source unavailable” and
rendered «Не нашёл участника» (the observed edit).

### 5. MTProto dependency

The missing `telethon` in the production venv is a deployment issue, not a
code defect. The resolver already works without MTProto through the durable
registry, membership via Bot API, reply/history/roster evidence; when the
canonical source is not available it now reports the typed unavailable status
instead of not-found.

## Changes

- `services/shop_panel_store.py`
  - reads (`get`/`peek`/`by_token_any`/`by_token`) apply expiry logically via
    `_expire_view` and issue no UPDATE/COMMIT;
  - durable `_expire_due()` runs only on the real write path (`create`).
- `services/shop_service.py`
  - `authorize_free` resolves `catalog_for` **before** `atomic()`; the
    `BEGIN IMMEDIATE` transaction never spans an `await`.
- `services/shop_vote_notify.py`
  - synchronous SQLite work of `ShopVoteNotifier.tick` (cancel/recover/claim/
    pace/plan/deliver bookkeeping, markers) runs via `asyncio.to_thread`;
    outbox CAS/at-most-once semantics are unchanged.
- `services/shop_moderation_intent.py`
  - `source_unavailable` maps to the typed `target_source_unavailable`;
  - an exact matching reply/roster identity is still accepted even when the
    canonical source is unavailable;
  - `known_unresolved` prevents re-querying the same `@username`.
- `services/shop_moderation_intake.py`
  - typed unresolved identity (`target_username` / `target_mention` /
    `target_resolution`) is persisted across a clarification;
  - unavailable and not-found render different texts;
  - no cyclic re-ask of the same username.
- Version pins: `config/settings.py`,
  `plans/docs/param-registry-round1025.meta.md`,
  `tests/test_q07_field_stats.py`,
  `tools/ui_mod_acl_m4b2_status_e2e.py`,
  `tools/ui_mod_acl_m4b3_status_e2e.py`.

## RED → GREEN (regression tests)

New tests were first run against a clean worktree at base `ae6e0d3a` with only
the test files copied in, then on the candidate.

| test | base `ae6e0d3a` | candidate `5cc6994` |
|---|---|---|
| `test_shop_panel_lifecycle_58.py::test_panel_read_path_does_not_require_write_lock` | FAIL `database is locked` | PASS |
| `test_shop_panel_lifecycle_58.py::test_open_draft_does_not_swallow_ordinary_turn_under_lock` | FAIL `database is locked` | PASS |
| `test_shop_auction.py::test_authorize_free_does_not_hold_write_lock_across_await` | FAIL `locked:database is locked` | PASS |
| `test_shop_vote_notify.py::test_notification_tick_does_not_block_event_loop_while_db_locked` | FAIL `1 heartbeat in 250 ms` | PASS |
| `test_shop_moderation_intake.py::test_source_unavailable_status_survives_clarification_without_requery` | FAIL `2 == 1` (re-query, status lost) | PASS |

Command shape:

```text
python -m pytest -q <the five node ids> --no-header -p no:cacheprovider
# base: 5 failed
# candidate: 5 passed
```

## Tests on candidate

- Moderation 4-file core (`test_moderation_production_fix`,
  `test_shop_moderation_intake`, `test_shop_moderation_intent`,
  `test_mtproto_identity_01`) → **163 passed**.
- `pytest tests -k moderation` → **146 passed**, 26325 deselected.
- `test_shop_panel.py`, `test_shop_panel_lifecycle_58.py`,
  `test_shop_vote_notify.py`, `test_shop_vote_store.py` → **119 passed**
  (the runner also printed `WARNING: closed 1 leaked aiosqlite connection(s)`;
  the same warning was present before this change).
- `test_shop_vote_lifecycle.py`, `test_shop_vote_lifecycle_adaptive.py`,
  `test_shop_vote_effects.py`, `test_shop_votes_handlers.py`,
  `test_shop_vote_policy.py` → **131 passed**.
- `test_shop_dynamic_panel.py`, `test_shop_adaptive_votes.py` → **33 passed**.
- `test_addressee_resolution.py`, `test_mtproto_identity_01.py` →
  **76 passed**.
- `test_direct_chat.py`, `test_direct_chat_prompts.py`,
  `test_direct_chat_handlers.py`, `test_direct_chat_concurrency.py` →
  **280 passed**.
- `test_direct_chat_semantic_stand.py`, `test_direct_chat_semantic_p0.py`,
  `test_direct_chat_speech_01.py`, `test_speech_p0_corrective_l1_route.py` →
  **90 passed**.
- `test_database.py`, `test_mca14_schema_additive_round1027.py`,
  `test_t5150_startup_migrations_round1046.py` → **122 passed**.
- `test_evol018_prompt_audit.py` → **11 passed**.
- Version pins: `test_q07_field_stats.py`, `test_release_manifest.py`,
  `test_hotfix_round1025_cachebust.py` → **35 passed**.

Static:

- `py_compile` of every changed `.py` → exit 0.
- `node --check web/app.js` and `node --check web/static/telegram-init.js` → exit 0.
- `git diff --cached --check` → clean.

The full test tree was not run; the sets above are the relevant release
profile. No new base failures were observed in the exercised sets.

## Rollback

- Code-only rollback to `ae6e0d3a3b6a835b45c1fd9c9b41a81ea4553a94` is safe.
- No schema/migration/flag/endpoint change: SQLite v48, DDL 0.

## Not performed / remaining

- **No deploy**, no production change.
- **No live Telegram acceptance** was run from this change.
- Reviewer must independently review the candidate and run live re-check on
  the affected paths:
  - start moderation from normal text with a concurrent shop tick;
  - ordinary message while a moderation/checkout draft exists;
  - identity source unavailable (including the current no-MTProto state)
    shows «Не удалось проверить…», never «Не нашёл…», and does not re-query the
    same username;
  - no `[shop-vote] notification tick failed` / multi-second loop lag.
- DevOps deploy of `2.58.323` remains after independent approval; rollback
  target is `ae6e0d3a`.
