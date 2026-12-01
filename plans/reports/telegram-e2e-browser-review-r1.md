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


