# Release 2.58.323 — исправления живой приёмки модерации (2026-12-07)

## Identity

- **Base:** `2.58.322` / `ae6e0d3a3b6a835b45c1fd9c9b41a81ea4553a94`
  (`release/2.58.322-speech`, approved: 2.58.321 moderation + speech merge).
- **Branch:** `fix/moderation-live-fixes-258323` (from `ae6e0d3a`).
- **Code candidate:** `aae6073d82fb2735856a3f402add189e55941a6b`.
- **Code candidate tree:** `7ed67eee71e0b66ba7778549053ca66f6ca31fb3`.
- **Previous candidate:** `5cc6994` (lock/loop/identity base) + `aa7f245` evidence.
- **Version:** `2.58.323`.
- **Evidence date:** 2026-12-07.
- **Schema:** unchanged (`PRAGMA user_version = 63`, DDL 0, no migrations).

Live production evidence used: 2.58.321/2.58.322, chat «Тестовая», UTC
(msg 799 service-request refusal, msg 802 unanswered ordinary reply,
msg 809 kick «Опишите действие иначе», msg 812/813 finite-mute
«Укажите, как часто повторять» loop, `loop_lag 5265–10901 ms`,
`[shop-vote] notification tick failed`,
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

### 5. Typed unavailable lost again at a natural clarification

The first fix restored the carried `source_unavailable` only when the new
parse had no target fields at all and `reply is None`
(`_apply_established`). A real clarification violates both assumptions:

- «ну да, Леха» makes the model return `target_mention` only. That is not
  resolver-verified identity, but it blocked the restore; `_explicit_target`
  then produced `target_unresolved_reply` and the text became
  «Не нашёл участника «Леха»».
- A reply to the bot's own question makes `reply` non-`None`, so the
  `reply is None` gate blocked the restore. The bot reply was then treated as
  the target candidate (`target_ref="reply"`), and `resolve_target` returned
  `target_protected` — «Владельца чата, администраторов и бота нельзя
  выбирать целью».

The restore now depends on whether the turn contains real identity evidence
(canonical resolution, a valid roster ref or an exact matching live reply), not
on the absence of mention/ref fields or on `reply is None`. Bot replies,
display-name mentions and invented refs are not evidence; when the typed state
is restored, `_explicit_target` refuses to turn a bot/mismatched reply into a
target and keeps `target_source_unavailable`. That also removes the fabricated
owner/admin/bot refusal: it now appears only for a real roster/reply candidate
that is actually protected.

### 6. Capability parameter type was taken from the model artifact

`build_intent` treated the generic structured fields as mandatory for every
capability:

- `indefinite=true` on `kick` hit
  `if parsed.indefinite and not allows_indefinite → indefinite_not_available`.
  Kick is a one-shot action and has no term, so the model artifact dead-ended
  the turn (msg 809).
- `effect_duration_seconds` without `schedule` on a finite `mute` hit
  `schedule_required`. The model routinely fills this field for a plain term,
  so the bot asked «Укажите, как часто повторять» for a one-shot mute
  (msg 812/813); the clarification appended text but never removed the
  missing parameter, a loop.

The capability now owns its mandatory parameter type: non-term capabilities
ignore model `indefinite`/`effect_duration`; `effect_duration_seconds` is only
meaningful when a real `schedule` is present; `schedule` is only required when
the model actually supplied one. A genuine periodic mute still requires and
keeps both term and occurrence length. An explicitly selected indefinite term
for a capability that cannot honour it is still refused (the caller-selected
case, not a model artifact).

### 7. MTProto dependency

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
    canonical source is unavailable; bot/mismatched replies are not target
    evidence and cannot produce the protected-target refusal;
  - `known_unresolved` prevents re-querying the same `@username`;
  - `build_intent` normalizes capability-owned parameters: one-shot
    capabilities ignore model `indefinite`/`effect_duration`; a real
    `schedule` is the only reason to require `effect_duration_seconds`;
    explicit indefinite on a term-required capability is still refused.
- `services/shop_moderation_intake.py`
  - typed unresolved identity (`target_username` / `target_mention` /
    `target_resolution`) is persisted across a clarification and restored when
    the new turn has no resolver-verified identity;
  - mention-only and reply-to-bot answers keep the typed unavailable status;
    an exact matching live reply or valid roster ref clears it normally;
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

| test | base `ae6e0d3a` | candidate `aae6073` |
|---|---|---|
| `test_shop_panel_lifecycle_58.py::test_panel_read_path_does_not_require_write_lock` | FAIL `database is locked` | PASS |
| `test_shop_panel_lifecycle_58.py::test_open_draft_does_not_swallow_ordinary_turn_under_lock` | FAIL `database is locked` | PASS |
| `test_shop_auction.py::test_authorize_free_does_not_hold_write_lock_across_await` | FAIL `locked:database is locked` | PASS |
| `test_shop_vote_notify.py::test_notification_tick_does_not_block_event_loop_while_db_locked` | FAIL `1 heartbeat in 250 ms` | PASS |
| `test_shop_moderation_intake.py::test_source_unavailable_status_survives_clarification_without_requery` | FAIL `2 == 1` (re-query, status lost) | PASS |
| `test_shop_moderation_intake.py::test_source_unavailable_survives_mention_only_clarification` | FAIL «Не нашёл участника «Леха»» | PASS |
| `test_shop_moderation_intake.py::test_source_unavailable_survives_reply_to_bot_question` | FAIL «Владельца чата… нельзя выбирать целью» | PASS |
| `test_shop_moderation_intake.py::test_kick_with_model_indefinite_artifact_still_reaches_preview` | FAIL `indefinite_not_available` / «Опишите действие иначе» | PASS |
| `test_shop_moderation_intake.py::test_finite_mute_with_effect_artifact_asks_no_schedule` | FAIL `schedule_required` / «как часто повторять» | PASS |
| `test_shop_moderation_intent.py::test_kick_ignores_model_indefinite_and_builds_a_one_shot` | FAIL `indefinite_not_available` | PASS |
| `test_shop_moderation_intent.py::test_finite_mute_ignores_effect_duration_without_schedule` | FAIL `schedule_required` | PASS |
| `test_shop_moderation_intent.py::test_one_shot_capabilities_ignore_indefinite_and_effect_artifacts` | FAIL on kick `indefinite_not_available` | PASS |
| `test_shop_moderation_intent.py::test_term_required_capability_treats_indefinite_artifact_as_finite` | FAIL `indefinite_not_available` | PASS |

Positive guards (green on both sides; they prove the fix does not weaken the
normal path):

| test | base `ae6e0d3a` | candidate `aae6073` |
|---|---|---|
| `test_matching_reply_restores_target_after_source_unavailable` | PASS | PASS |
| `test_roster_ref_restores_target_after_source_unavailable` | PASS | PASS |
| `test_periodic_mute_with_real_schedule_still_requires_and_keeps_effect` | PASS | PASS |
| `test_schedule_clarification_clears_missing_and_reaches_preview` | PASS | PASS |
| `test_explicit_indefinite_on_term_required_capability_is_still_refused` | PASS | PASS |

Command shape:

```text
python -m pytest -q <the listed node ids> --no-header -p no:cacheprovider
# base: 13 failed (5 lock/loop/identity + 8 identity/intent additions)
# candidate: all listed tests passed
```

## Tests on candidate

- Moderation 4-file core (`test_moderation_production_fix`,
  `test_shop_moderation_intake`, `test_shop_moderation_intent`,
  `test_mtproto_identity_01`) → **176 passed**.
- `pytest tests -k moderation` → **159 passed**, 26325 deselected.
- Intent/edit regression set (`test_shop_moderation_intent`,
  `test_shop_moderation_intake`, `test_shop_ux_corrective_01`,
  `test_shop_duration_limits`, `test_moderation_durable_slice_corrective`) →
  **145 passed**.
- Moderation payment/lifecycle set (`test_moderation_production_fix`,
  `test_shop_natural_purchase`, `test_shop_vote_lifecycle`,
  `test_shop_vote_lifecycle_adaptive`) → **168 passed**.
- `test_shop_panel.py`, `test_shop_panel_lifecycle_58.py`,
  `test_shop_vote_notify.py`, `test_shop_vote_store.py` → **119 passed**
  (the runner also printed `WARNING: closed 1 leaked aiosqlite connection(s)`;
  the same warning was present before this change).
- Vote/dynamic/addressee set (`test_shop_vote_lifecycle`,
  `test_shop_vote_lifecycle_adaptive`, `test_shop_vote_effects`,
  `test_shop_votes_handlers`, `test_shop_vote_policy`,
  `test_shop_dynamic_panel`, `test_shop_adaptive_votes`,
  `test_addressee_resolution`, `test_mtproto_identity_01`) → **240 passed**.
- Direct chat main + speech/semantic sets → **370 passed**.
- `test_database.py`, `test_mca14_schema_additive_round1027.py`,
  `test_t5150_startup_migrations_round1046.py`,
  `test_evol018_prompt_audit.py` → **133 passed** (122 db/schema + 11 audit).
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
- No schema/migration/flag/endpoint change: `PRAGMA user_version = 63`, DDL 0.

## Not performed / remaining

- **No deploy**, no production change.
- **No live Telegram acceptance** was run from this change.
- Reviewer must independently review the candidate and run live re-check on
  the affected paths:
  - start moderation from normal text with a concurrent shop tick;
  - ordinary message while a moderation/checkout draft exists;
  - identity source unavailable (including the current no-MTProto state)
    shows «Не удалось проверить…», never «Не нашёл…», and does not re-query the
    same username; mention-only and reply-to-bot clarifications keep that
    status, while a matching reply/roster ref reaches preview;
  - kick reaches preview without an `indefinite` term;
  - a finite mute does not ask «как часто повторять»; a real periodic mute
    asks for the occurrence length once and then reaches preview;
  - no `[shop-vote] notification tick failed` / multi-second loop lag.
- DevOps deploy of `2.58.323` remains after independent approval; rollback
  target is `ae6e0d3a`.
