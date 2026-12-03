# Independent review — Telegram Web deep-link corrective + live C/D

Status: NEEDS_FIXES. The deep-link mapping and automatic C/D recovery work, but
the live C acceptance fails one required observable: the runner reports
`page_url` without the mapped `#-5778012842` hash. Read-only for content: no
messages, no QR, no personal profile, no profile clear, no VPN/firewall/DNS
change. Code review ran in an isolated `git archive` of `e4bfa10ad` (removed);
live attach ran against the durable Chrome and was cleaned up.

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Reviewed HEAD: `e4bfa10ad62e7a7427bcbe660b3965e1b69d9e40` (parent
  `3652ad224`).
- `e4bfa10ad`: 9 files — `config/test_environment.py`,
  `tools/telegram_e2e/telegram_web.py`, `browser_gateway.py`, tests, runbook,
  skill, `AGENTS.md` and the attach evidence. No product handlers were changed.
- Code tests used the archive under `%LOCALAPPDATA%\Temp\opencode\review-deeplink`
  (removed). Live C/D used the main checkout at this HEAD and the durable
  attach Chrome; no other agent used the environment.

## Code checks

### 1. Canonical web peer mapping — GREEN

`config/test_environment.py` exposes
`TEST_CHAT_WEB_PEER_ID: int = -5778012842` (derived only from the existing
`TEST_CHAT_RAW_PEER_ID`; no `-1000000000000` arithmetic in handlers).
`TEST_CHAT_ID` remains `-1005778012842` for Bot API/allowlist. A grep of
handlers/tools finds no hardcoded raw id; only the config mapping and the
web-URL helper import it. Tests assert the three ids and the mapping.

### 2. `chat_url` / `web_peer_id` — GREEN

`web_peer_id(TEST_CHAT_ID) == -5778012842`; other numeric ids are returned
unchanged. `chat_url(TEST_CHAT_ID, "k")` and `"a"` produce
`https://web.telegram.org/{k,a}/#-5778012842`; the Bot API `#-100...` fragment
is absent. Tests pass; RED proof: temporarily returning the input id from
`web_peer_id` failed `test_chat_url_and_variant_detection`,
`test_web_peer_mapping_is_explicit...` and
`test_open_chat_navigates_to_the_web_peer_deep_link` (3 failures); restoring it
made all 3 pass.

### 3. Attach opens the mapped link / bounded retry — GREEN

`_open_attach` calls `adapter.open_chat(TEST_CHAT_ID)` (mapped URL) and then
`wait_for_chat_surface(timeout_ms=10000)`. `probe()` re-classifies the page and,
only for `UNKNOWN` (chat list), calls `_open_canonical_chat_once()` once more
(mapped link + 10 s wait); after that it reports `dom_changed` rather than
retrying forever. Login/QR short-circuits immediately. Tests cover the mapped
navigation, two bounded attempts and typed `dom_changed`; no message send,
login or profile clearing is added. Guards, identity, locks and the operation
allowlist are unchanged.

### 4. Suite / compile / diff

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 247 passed, 4 skipped
# SKIPPED two worktree-only tests (archive is not a linked worktree)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check 3652ad224 e4bfa10ad        # exit 0
```

## Live C/D transcript

Environment: attach mode, `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`, tool venv
`.config\opencode\WorkspaceData\tool-venvs\telegram-e2e-web\Scripts\python.exe`,
CLI `gateway_cli --mode local`; durable Chrome PID tree on the AdminbotE2E
profile only. Runner PID **40788** stayed the same across all C/D steps.

### C — close only the Telegram Web page target, then relaunch shortcut

- Runner start: `2026-12-03T20:24:45.941+12:00`; endpoint published in 0.6 s
  (`127.0.0.1:62873`, port fallback from the busy 8799), startup `mode=attach`,
  `page_url=https://web.telegram.org/k/`, `launch=null`, identity verified.
- Initial `status`: 26 ms, `state=authenticated`, `reason=composer_visible`,
  `page_url=https://web.telegram.org/k/`; `auth-status`: 28 ms,
  `authorized=true`, `page_authenticated=true`.
- Closed only page target `ADBB1D92C40286A4E049D8F1A6015E84`
  (`/json/close` response `Target is closing`, 0.02 s; no other target closed).
  After 0.64 s `status` returned in 406 ms:
  `state=transport_unavailable`, `reason=browser_not_running`,
  `last_failure.next_action=start_the_prepared_adminbot_e2e_chrome_shortcut`,
  `last_failure.detail=BrowserAttachError`; runner PID 40788 still alive.
- Relaunched the prepared shortcut at `20:25:46.888`; page seen after 0.64 s at
  `https://web.telegram.org/k/` (no hash yet). First `status` after relaunch
  took **10.69 s** (gateway `duration_ms=10517`); it returned
  `state=authenticated`, `reason=composer_visible`, identity verified, same
  PID. `auth-status` then took 0.20 s and was `authorized=true`.
- Raw CDP page URL after recovery: `https://web.telegram.org/k/#-5778012842`.
  Runner-reported `page_url`: **`https://web.telegram.org/k/`** (hash absent).
  No manual click was made.

### D — stop all Chrome processes using the durable profile, then relaunch

- Stopped 9 Chrome PIDs whose command line contained the AdminbotE2E durable
  profile only (personal Chrome processes untouched); stop took 0.73 s and CDP
  9222 went down.
- `status` after stop: 0.57 s (`duration_ms=404`), `state=transport_unavailable`,
  `reason=browser_not_running`, `next_action=start_...shortcut`; `auth-status`
  0.66 s (`duration_ms=504`) same typed state, `authorized=false`; no hang.
- Relaunched the shortcut at `20:26:41.363`; page seen after 0.72 s. First
  `status` took **10.55 s** (`duration_ms=10349`); it returned
  `state=authenticated`, `reason=composer_visible`, identity verified, same PID
  40788. `auth-status` 0.19 s `authorized=true`.
- Raw CDP page URL: `https://web.telegram.org/k/#-5778012842`; reported
  `page_url` again **`https://web.telegram.org/k/`**.

### 10 s bound / second attempt

Both recoveries took ~10.5 s, i.e. the first `wait_for_chat_surface` hit its
10,000 ms bound. After that bound the only code path is `probe()`'s single
`_open_canonical_chat_once()` retry (mapped link + another 10 s wait); the raw
page only showed the mapped hash after recovery. I therefore record that the
10 s bound caused the second, bounded mapped-link attempt; it recovered
immediately and did not fall through to `dom_changed` or loop. No third attempt
was observed.

## Blocking finding

**B1 — `page_url` does not report the mapped hash.** The live requirement for C
is `page_url == https://web.telegram.org/k/#-5778012842`, but `safe_page_url`
strips query and fragment before `PageState.url`; `RuntimeProbe.page_url`,
`status.browser.page_url`, `auth-status.page_url` and startup `page_url` all
show `https://web.telegram.org/k/`. The raw CDP target and the navigation are
correctly mapped; only the reported value is sanitized. This is a concrete C
acceptance failure and prevents confirming the mapped deep link from the runner
output. Fix: retain a numeric-only Telegram Web fragment (rejecting query/token
fragments) in `safe_page_url`, or expose a separate `page_peer_id` field while
preserving the mapped `page_url`; add an attach/status/auth test asserting
`#-5778012842`.

## Cleanup

Runner PID 40788 and its launcher 40172 were stopped; endpoint file deleted;
temporary live logs deleted; no runner process remains. The authenticated
durable Chrome was left running on
`https://web.telegram.org/k/#-5778012842`; no profile content, personal Chrome
profile, VPN/firewall/DNS or messages were touched.

## Verdict

**NEEDS_FIXES.** The code mapping, navigation, retry and C/D recovery are
functionally correct, but the required `page_url` observable is not mapped. Once
that reporting is fixed, the remaining C/D evidence should be re-run for the
mapped `page_url` assertion.