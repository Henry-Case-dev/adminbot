# Independent review r1 — Telegram E2E browser transport (ADMINBOT-TELEGRAM-E2E-01)

- Candidate: `23b3b99f54d6675d6415a0ac703a8c18a5154106` (tree `f8e34efa54c5f26b7613efffa0f368d0b183afa4`)
- Base: `2993eb5b2` (master at review start: `730ed8d14`, two docs-only commits ahead, no overlap with the candidate paths)
- Branch: `feat/telegram-e2e-browser-transport`
- Owner input: `plans/owner_inputs/2026-12-03-telegram-web-session.md`
- Scope of the candidate: 11 files, +3253/−46 — tool harness, its tests, the project skill and AGENTS; no product code, settings or runtime requirements.

## Verdict: NEEDS_FIXES

The transport, profile, CDP and deletion code is well structured, fail-closed and honestly tested with fakes. Two in-scope contract defects remain (F1, F2); both are small, local fixes. The live browser path is not verified, and the cause is the host network, not this code (see "Live path").

## Independently verified

- `pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_runner.py` -> **85 passed, 1 skipped** (51 browser + 34 runner; the skip is the pre-existing `telethon`-not-installed test at `tests/test_telegram_e2e_runner.py:549`). No test was removed or weakened: the runner test file is unchanged from base.
- `import tools.telegram_e2e` in the tool venv (no Playwright installed) works and imports neither `playwright` nor `telethon` (lazy imports hold; the ordinary suite does not need the tool deps).
- Transport selection: `auto` prefers Telethon, falls back on failure/timeout, and never falls back for explicit `telethon`/`browser`; reasons are fixed codes and exception text is not copied (`tests/test_telegram_e2e_browser.py:172-284`).
- Profile preservation: no `rmtree`, `unlink`, `clear_cookies`, `storage_state`, `clear_permissions` or context reset anywhere in `tools/telegram_e2e/`. `launch_persistent_context` uses the profile in place, `mkdir(exist_ok=True)`, and `close()` never removes it (test asserts the directory still exists).
- CDP: `connect_over_cdp`, reuses `contexts[0]`, refuses to create a context when none exists, never calls `browser.close()`; `close()` only stops Playwright (test asserts the browser and the user page are not closed).
- Canonical chat: `assert_test_chat()` runs in `BrowserRunner.__init__`, `open_browser_runner`, `check_browser_auth` and the CLI before any adapter call; the visible title must equal `TEST_CHAT_TITLE` before any send; foreign chat id exits 2 (`error: SafetyError: refusing to act outside the canonical test chat`).
- Deletion: only bubbles with the outgoing flag; a foreign id aborts the whole call before any adapter delete (tested).
- Redaction: dry-run output and `_redact` cover API id/hash, proxy, session path, CDP endpoint (incl. userinfo) and profile dir; dry-run output contains no path.
- Scope: `git diff 2993eb5b2 23b3b99f5 -- config services web bot handlers core settings.py requirements.txt` is empty. Playwright was added only to `tools/telegram_e2e/requirements.txt`.

## Blocking findings

### F1 — `profile_persistence` is never wired into the live auth snapshot; the fresh/persisted distinction is not correct in production

- Expected (owner input §2/§4, SKILL table): `browser-check` distinguishes a new empty context from a populated durable profile that lost its session.
- Actual: `TelegramWebPage.snapshot()` builds `PageState` without `profile_persistence`, so it is always `PROFILE_UNKNOWN` in live runs (`tools/telegram_e2e/telegram_web.py:274-310`). `BrowserRunner._open_impl` and `check_browser_auth` classify that state (`browser.py:474-504`, `938-974`). The harness already knows the answer for persistent mode (`BrowserTarget.profile_dir` -> `profile_persistence()`), but uses it only in the dry-run plan (`BrowserTarget.as_dict`).
- Independent probe (real adapter, stub page: login form visible, `localStorage` empty, profile directory exists and is populated):
  - `snapshot.profile_persistence = unknown`
  - `report.state = login_required`, `reason = fresh_context_login_required`
  - `report.profile_persistence = unknown`
- Impact: `browser-check` always reports `profile_persistence: "unknown"`; the `fresh_context_login_required` vs `persisted_profile_login_required` reason is decided only by `localStorage.length`. A populated profile whose session was lost and whose storage is empty is reported as "new empty context" — the exact misattribution the owner input was written against. The pure classifier is tested, the wiring is not, so an incomplete implementation passes all 51 browser tests.
- Fix: pass the known persistence (or the profile directory) from `BrowserSession` into `TelegramWebPage`/`PageState`; keep `unknown` only for CDP attach where the profile is genuinely not ours. Add a test that drives the adapter/`check_browser_auth` with a populated profile and empty `localStorage` and asserts `persisted_profile_login_required`.

### F2 — "profile inside the repository is refused" only covers the current checkout, not the repository

- Expected (owner input §3: profile outside the repository, temporary worktrees and cleanup directories): any path inside the Adminbot repository, including the main checkout and sibling worktrees, is refused.
- Actual: `resolve_browser_profile_dir` compares only against `repo_root()`, which in a worktree is the worktree root (`browser.py:95-158`). Probe from the candidate worktree:
  - `C:\Code\Python\adminbot\browser-profile` -> **accepted** (dry-run accepted it and reported `profile_persistence: fresh`, i.e. the directory does not exist yet)
  - `C:\Code\Python\adminbot\.cache\tg-profile` -> **accepted**
  - `...\WorkspaceData\...\temp\...\tg-profile` -> refused (temp)
  - `<current worktree>\browser-profile` -> refused (repo)
- Impact: an agent working in a worktree can put the only durable authenticated profile inside the main checkout; `git clean -fdx`/checkout there destroys it — the hazard the owner asked to prevent. The same helper is used for the Telethon session path (pre-existing behavior), so fixing the helper fixes both.
- Fix: treat a path as "inside a repository" when any ancestor (including the path itself) contains a `.git` entry (file or directory), or derive the main worktree root from the `.git` file; keep the temp check. Add tests for the main repo path and a sibling worktree path. The default profile location has no `.git` ancestor, so it stays valid.

## Non-blocking observations

- **N1 `auto` falls back on configuration errors.** Any exception except `KeyboardInterrupt`/`SystemExit`/`CancelledError` triggers the browser, including `SafetyError` (e.g. Telethon session inside the repo) and `CredentialsMissing`. The brief's rule is "fallback only when Telethon is unreachable/unauthenticated". Consider falling back only for `TelethonUnavailable`, `NotAuthorized`, `SessionRevoked`, timeout and network errors, and surfacing a misconfiguration.
- **N2 no per-action chat re-check.** The canonical title is verified once in `open()`. In CDP mode the browser is the owner's; if the tab is navigated after open, a send/`cleanup --last` would act on whatever chat is displayed (own bubbles are deletable there). Consider re-checking the title before mutating actions, or opening a dedicated tab in the existing context instead of navigating the user's tab.
- **N3 probe cancellation leaks a half-open client.** `asyncio.wait_for(open_telethon(), probe_timeout)` cancels `connect_client` inside `client.connect()`; `connect_client`'s `except Exception` does not catch `CancelledError`, so the client is not disconnected. Wrap the probe and `safe_disconnect` on cancellation.
- **N4 failure screenshots on the login screen may contain a QR/login credential.** They are written outside the repo and are not printed as content, but should not be attached to evidence. Consider skipping screenshots for auth states.
- **N5** the screenshot path printed to stderr is not passed through `_redact` (not a credential; low).
- **N6** runner-level tests do not exercise `require_authenticated`'s `SERVER_REVOKED`/unknown branches or CLI exit code 4 (classification and exit 0/3 are covered).

## Live path (owner input §1/§4/§7): environment, not code

Independently reproduced on this host, no Telegram action performed:

- `curl https://web.telegram.org/a/` -> HTTP 200, total 0.87 s; `/k/` -> 200.
- Playwright bundled Chromium (headless and headed) and system Chrome (headless) -> `ERR_CONNECTION_TIMED_OUT` after ~21 s for `web.telegram.org` (both variants), `telegram.org`, `t.me`, `core.telegram.org` and the raw IP `149.154.167.99`; `https://example.com/` loads in 1.4 s in the same browser.
- TCP `149.154.167.99:443` is reachable from the host (`Test-NetConnection` true), and the direct/IPv4-only launches fail the same way.

Conclusion: Chromium's network path to Telegram infrastructure is blocked on this host while curl succeeds — an environment/network limitation, not a defect in this candidate and not a missing code capability. The harness's CDP mode remains the intended way to use the owner's already-authenticated browser, but the OpenCode embedded browser exposes no CDP endpoint that was verified here.

Remaining unproven (must not be presented as live): real DOM contract on WebA/WebK (composer, message nodes and outgoing flag, chat title, file input, media confirm button, context menu, delete confirm dialog), real send/reply/album/inline-button/delete, auth persistence across browser restarts, and CDP attach to the owner's embedded browser. The 51 browser tests are fake-backed by design and are not live evidence.

## Integration steps after the fixes

1. Fix F1 and F2 in `feat/telegram-e2e-browser-transport`; rerun `pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_runner.py`; request r2 review of the exact correction (impacted invariants: auth report wiring, profile guard, new tests).
2. After r2 approval: `git checkout master && git cherry-pick 23b3b99f5` (clean: master's `730ed8d14` adds only `plans/` docs; AGENTS.md, `.opencode/`, `tools/` and `tests/` are untouched since the base). Cherry-pick the corrective commit(s) on top.
3. AGENTS.md merge note: the candidate's AGENTS hunk (items 2/3/4/6) applies without conflict; keep the permanent rule text as written, and update the "browser profile — only outside repo/temp" sentence only if F2 changes the wording of the guarantee.
4. Cherry-pick this report commit (docs-only) or copy `plans/reports/telegram-e2e-browser-review-r1.md` to master. No push/deploy by the reviewer; this is tool-only infrastructure and needs no product deploy. Do not install Playwright into the product venv.



---

# Independent review r2 — corrective for F1/F2

- Corrective candidate: `1bd5dee758947babc7e60495a4ff7a6b82e92fd9` (tree `baec3ba34bcec913037d0e179cc3613e97396daa`), parent `5046208d5` (r1 report); code parent `23b3b99f5`.
- Base unchanged: `2993eb5b2`. Branch unchanged: `feat/telegram-e2e-browser-transport`.
- Corrective diff: 10 files, +664/−78 — `paths.py` (new), `browser.py`, `browser_auth.py`, `telegram_web.py`, `transport.py`, `client.py`, `__main__.py`, tests, SKILL, AGENTS. No product code, settings or runtime requirements.

## Verdict: APPROVED_FOR_INTEGRATION

F1 and F2 are closed; N1–N6 are implemented as claimed; the test suite is honest and RED was reproduced on the old code. Residual items below are non-blocking. The live browser path remains unverified for the r1 environment reason (unchanged), and nothing here is live evidence.

## F1 closed — persistence is carried from the durable profile, not from storage

- `BrowserSession.__init__` captures `profile_persistence(target.profile_dir)` before any launch (a post-launch read would always look persisted), passes it into `TelegramWebPage`, and `snapshot()` puts it into `PageState` (`browser.py:244-258`, `295-300`; `telegram_web.py:218-231`, `311-315`).
- `classify_auth` now branches only on `profile_persistence`: `fresh_context_login_required` only for `fresh`, `persisted_profile_login_required` only for `persisted`, generic `login_required` for `unknown` (CDP). `storage_present` is no longer used to claim "fresh" (`browser_auth.py:147-165`).
- Independent probe with the real `BrowserSession` + adapter (fake Playwright, login form visible, empty `localStorage`):
  - populated profile -> `persistence=persisted`, `reason=persisted_profile_login_required` (the r1 misattribution is gone);
  - absent profile -> `persistence=fresh`, `reason=fresh_context_login_required` (negative branch correct);
  - CDP target -> `persistence=unknown`, `reason=login_required` for both empty and non-empty storage.
- End-to-end `check_browser_auth` test asserts `state/reason/profile_persistence` through the real session wiring.

## F2 closed — the guard covers every checkout of the repository

- New shared `tools/telegram_e2e/paths.py`: `repository_roots()` = package repo root + current git top-level + main checkout derived from a linked worktree's `.git` file; `is_inside_repository()` also walks ancestors for any `.git` entry (nested repos, other worktrees); `is_inside_temp()` keeps the temp rule. `client.resolve_session_path` uses the same helper, so the Telethon session and the browser profile cannot diverge.
- Independent probe from the candidate worktree:
  - `C:\Code\Python\adminbot\browser-profile` -> refused;
  - `C:\Code\Python\adminbot\.cache\tg-profile` -> refused;
  - sibling worktree `...\ar-c1-action-contract-...\browser-profile` -> refused;
  - `C:\Code\Python\adminbot\.git\..\browser-profile` -> refused;
  - nested repo under the workspace -> refused; temp -> refused;
  - external `...\WorkspaceData\telegram-e2e\browser-profile` and the default -> accepted;
  - Telethon session in the main checkout -> refused; external session -> accepted.
- `repository_roots()` on this host contains the worktree and `C:\Code\Python\adminbot`; the default profile has no `.git` ancestor, so it stays valid.

## N1–N6

- **N1**: `transport.should_fallback` returns True only for `TimeoutError`/`OSError`/`TelethonUnavailable`/`NotAuthorized`/`SessionRevoked`/`FloodWaitExceeded`; `CredentialsMissing`, `SafetyError`, `ScenarioError`, `ValueError` surface. Test `test_auto_does_not_fall_back_on_configuration_errors` covers credentials and safety.
- **N2**: `open_browser_runner` sets `recheck_chat=True` for CDP only; `_preflight()` re-checks auth and the canonical title before text/photo/album/reply/inline-click/delete. Tests cover CDP blocking after a title change and persistent mode not paying for rechecks.
- **N3**: `connect_client` gained `except BaseException` that disconnects the half-open client on probe cancellation; `test_connect_client_disconnects_when_probe_is_cancelled` proves it.
- **N4**: `capture_failure_screenshot` returns None unless `authentication.state == AUTHENTICATED`; tests prove no screenshot on login and on revoked-open.
- **N5**: the CLI screenshot path is passed through `_redact`.
- **N6**: typed `BrowserSessionRevoked` on open, typed `BrowserUiError` for the unknown state, and CLI exit code 4 are tested.

## Tests, RED and scope

- `pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_runner.py` -> **101 passed, 1 skipped** (67 browser + 34 runner; the skip is the pre-existing telethon-not-installed test). No test was removed: the runner test file is unchanged from base.
- RED reconstructed against `23b3b99f5` (old tools + new tests in an isolated temp tree): 5 failed / 2 skipped. `test_unknown_profile_with_empty_storage_is_not_called_fresh`, `test_persisted_profile_reaches_snapshot_without_storage`, `test_new_profile_reports_fresh_context_login_required`, `test_browser_check_reports_persisted_profile_end_to_end` and `test_profile_in_nested_repository_is_refused` fail; the two worktree-only F2 tests skip in that reconstruction because the temp tree is not a worktree. The main-checkout F2 case was reproduced directly with the old guard: it accepted `C:\Code\Python\adminbot\browser-profile` and the main-checkout Telethon session path, while the new guard refuses both.
- `python -m compileall -q tools/telegram_e2e` -> rc 0; `git diff --check 5046208d5 1bd5dee75` -> clean.
- Scope: the full candidate diff touches only `tools/telegram_e2e/`, its tests, the skill, AGENTS and the review report; `requirements.txt` is tool-only and unchanged by the corrective.

## Residual non-blocking observations

1. `capture_failure_screenshot` still writes an authenticated screenshot when `BrowserChatMismatch` is raised after a successful auth (e.g. the owner's other chat is displayed), because `authentication` is set before the title check. Consider skipping screenshots on title mismatch.
2. `auto` now surfaces any Telethon exception not in the fallback list; that is deliberately conservative, but a transient non-`OSError` transport error would not try the browser. Keep the list under review if such errors appear.
3. `test_profile_in_main_checkout_is_refused_from_worktree` skips when the suite runs from the main checkout (the scenario does not apply there); CI on master does not exercise the worktree case.
4. N5 (screenshot-path redaction) is implemented but not directly asserted by a test.

## Live path

Unchanged from r1: Playwright-driven Chromium cannot reach Telegram infrastructure from this host (curl HTTP 200, Chromium `ERR_CONNECTION_TIMED_OUT`, `example.com` loads), so the real DOM contract and real send/delete remain unproven. No live Telegram action was performed in r2 and no mock is presented as live.

## Integration steps

1. `git checkout master`
2. `git cherry-pick 23b3b99f5` (browser transport; clean — master touched only `plans/` since the base)
3. `git cherry-pick 1bd5dee75` (F1/F2 corrective; the AGENTS hunk applies on top of step 2)
4. `git cherry-pick 5046208d5` (r1 report) and then the r2 report commit, or copy the final `plans/reports/telegram-e2e-browser-review-r1.md`; docs-only.
5. AGENTS merge note: keep items 3 and 6 as updated by the corrective (any checkout/worktree + temp refusal; durable-profile reason; CDP re-check). No conflict expected because master has not changed AGENTS.md since `2993eb5b2`.
6. No push/deploy by the reviewer; this is tool-only infrastructure and needs no product deploy. Do not install Playwright into the product venv.
