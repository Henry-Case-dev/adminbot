# Independent review — Telegram E2E runner D1–D6 fixes (r1)

**Date:** 2026-12-03, 22:12–22:25 local (10:12–10:25 UTC).
**Candidate:** `134e8e0810f0112e0ecceab7367683fbcedc82c4` (parent/base `59585081d`).
**Scope:** `tools/telegram_e2e/{telegram_web,browser,browser_gateway}.py`, two test files,
builder evidence. No product handlers changed.
**Mode:** isolated `git archive` for static/unit checks; live attach to the durable
Telegram Web profile (`ADMINBOT_E2E_BROWSER_MODE=attach`,
`ADMINBOT_E2E_CDP=http://127.0.0.1:9222`), canonical chat only:
`TEST_CHAT_ID=-1005778012842` «Тестовая», web peer `-5778012842`.

## Verdict

**APPROVED.** No blocking finding. The six reported runtime defects are fixed in the
candidate and independently reproduced as working; the live checks created only
canonical-chat test messages and all runner-created messages were removed.

## 1. Candidate and test evidence

- Archive suite (four Telegram-E2E test files, isolated archive):
  `268 passed, 4 skipped` in 17.35 s. Exact skips:
  - `tests/test_telegram_e2e_browser.py:1861` — not running from a linked worktree;
  - `tests/test_telegram_e2e_browser.py:1888` — not running from a linked worktree;
  - `tests/test_telegram_e2e_runner.py:548` — `telethon` not installed (retired transport);
  - `tests/test_telegram_e2e_browser_gateway.py:1571` — live browser smoke is opt-in via
    `TELEGRAM_E2E_BROWSER_SMOKE=1`.
- `python -m compileall -q tools/telegram_e2e` → exit 0.
- `git diff --check 59585081d 134e8e081` → exit 0; `git show --check` clean.
- New tests are substantive, not oracle-free: 19 added tests cover menu wait/timeout,
  attach-menu/file-chooser and editor timeout, chat-list stale header + composer recovery +
  one reload, screenshot write/not-written/viewport fallback, stale endpoint clear, settled
  send id, newest matching bubble, earliest album item, and waiting for the full album group.
- RED proof (independent mutation in the archive): changing
  `required = max(1, int(settle_reads))` to `required = 1` in `browser.py::_await_new_out`
  made `test_browser_send_correlates_the_settled_message_id` fail (`1 failed, 1 passed`);
  restoring the line made both selected tests pass. Thus the new D6 oracle is not vacuous.

## 2. Code inspection (D1–D6)

- **D1:** `_menu_labels` ignores icon-only lines and shortcut columns; `_menu_item` and
  right-click use bounded waits; `start_reply` is bounded and typed. Live reply passed.
- **D2:** `send_files` prefers attach button → «Photo or Video» → real file chooser with
  bounded `expect_file_chooser`; hidden file input remains a fallback for fakes/older pages;
  media editor, caption and send button are waited for with typed timeout. Live photo and
  album passed with valid images.
- **D3:** `_ensure_chat` requires canonical title **and** visible composer; if absent it
  calls `runner.open()`, waits, then one reload, then raises typed `ui_automation_error`.
  `messages` cannot return a false `ok:true []`. Live chat-list recovery passed.
- **D4:** `capture_failure_screenshot` re-checks auth from `snapshot()` in attach mode and
  rejects a path unless the file exists with non-zero size; the adapter retries a failed
  full-page capture as a viewport capture. Live screenshots were real non-empty PNGs.
- **D5:** `serve` acquires `ProcessLock` before `clear_endpoint(endpoint_file)`, so a
  force-killed runner cannot leave a dead endpoint published; clean stop clears only the
  endpoint that this runner published (`clear_endpoint(..., endpoint=published)`). Live
  force-kill + restart passed.
- **D6:** outgoing id is stable only after two consecutive identical candidate-id reads;
  text/photo use the newest own candidate, album correlation uses the earliest new own
  message; album result waits (bounded 10 s) for the full group; own detection also walks
  from `.album-item` to the `.bubble` ancestor. Live ids matched actual messages.

## 3. Independent live acceptance (canonical chat only)

Runner: first pid `31180`, endpoint `tcp:127.0.0.1:63031`; identity
`9191771888`, `user_id_matches=true`, `state=authenticated`, reason
`composer_visible`, page peer `-5778012842`.

| Check | Result |
|---|---|
| **D1 reply** to bot message `4294967420`, text `review-runtime-reply` | PASS: returned `4294967428` in 8.49 s; result contains the quoted target and the reply text; cleanup later deleted exactly `4294967428`. |
| **D2 photo + caption** | PASS with a valid 160×160 PNG: returned `4294967430`, `media_kind=media`, 11.60 s. |
| **D2 album 2 files + caption** | PASS: returned exactly `[4294967431, 4294967432]` (2/2), 11.35 s; no off-by-one; both deleted by their returned ids. |
| **D3 chat-list recovery** | PASS: after external navigation to `https://web.telegram.org/k/` (`[data-mid]=0`, no composer), `messages --limit 5` returned `ok:true` with real message `4294967429` after 10.9 s, not `ok:true []`; URL restored to `#-5778012842`, 15 `[data-mid]`, composer visible. |
| **D4 screenshot** | PASS: `20261203T101426Z-review-runtime.png` 645,289 bytes, 2463×1140; after click `20261203T101935Z-review-runtime-final.png` 829,676 bytes, 2463×1140, `chat_title=Тестовая`, `authenticated=true`; image opened and inspected. |
| **D5 force-kill + restart** | PASS: killing pid `31180` left `endpoint.json` with the dead pid; CLI `status` returned rc 5, `network_unavailable` / `endpoint_stale` in 2.24 s. New `serve` logged `cleared a stale published runner endpoint`, published pid `43400` / `tcp:127.0.0.1:51957`, and `status` was authenticated. |
| **Click** `4294967410` → «Обновить» | PASS: `clicked:true`, 1.10 s; no new own message. |
| **D6 correlation** | PASS: reply/photo/album ids returned by the runner were the ids accepted by cleanup; album returned the complete 2-item group. |

One invalid-media attempt (1×1 PNG) is recorded honestly: photo failed typed
`ui_automation_error` after 28.2 s and album after 40.0 s; Telegram Web created local
error bubbles that were not real messages. Those bubbles were removed through the UI.
The same operations passed with valid 160×160 images, so this is a fixture/error-path
observation, not a failure of the D2 happy path.

## 4. Cleanup and side effects

- Runner-created real messages: `4294967428` (reply), `4294967430` (photo),
  `4294967431`, `4294967432` (album). All four were deleted via `cleanup` by their exact
  ids; subsequent searches for `review-photo`, `review-photo2`, `review-album`,
  `review-album2` and `review-runtime-reply` all returned `ok:true, count=0`.
- The two local failed-upload error bubbles were also removed; they were never sent.
- One incoming bot reply `4294967429` remains: the bot answered the reply test. The test
  account cannot delete incoming bot messages; it no longer exposes the test text (the
  quote now shows «Deleted message»). No other review artifacts remain.
- Runner (pid `43400`) stopped, endpoint file removed, temporary review archive/log/media
  directories removed. The durable Chrome profile was left running and authenticated; it
  was not restarted, cleared or replaced.

## 5. Residual risks (non-blocking)

- `send_album` gives up after 10 s and returns the current partial own group instead of a
  typed failure. Live returned the full group and the test suite covers the normal
  multi-item render, but a pathologically slow multi-file album could report fewer ids
  than files and leave an orphan for cleanup. This is bounded, does not affect product
  code, and was not reproduced; record as a future harness-hardening observation.
- The invalid-media path takes 28–40 s and leaves a local error bubble until removed. Valid
  media is fast (11–12 s) and typed failure is correct; no product impact.

**Final:** `APPROVED` — candidate `134e8e0810f0112e0ecceab7367683fbcedc82c4` is suitable
for release as the reviewed E2E-tooling fix.