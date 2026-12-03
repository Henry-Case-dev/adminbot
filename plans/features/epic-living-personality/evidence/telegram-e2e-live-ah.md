# Telegram E2E live A–H recovery / independence matrix (2026-12-03)

**Result: FAIL — one blocking attach/recovery defect (see §Blocking defect).**
The runner itself is alive, attaches over loopback CDP, keeps the durable
session and refuses forbidden actions; but after a closed tab or a full browser
restart it does **not** automatically open the canonical «Тестовая» chat and
reports `dom_changed`. That blocks the ACTION-RUNTIME acceptance of live
send/reply/click/vote from a cold attach.

## Candidate / base

- Live run started from the working tree at **`113a963b6`** (the commit named in
  the assignment); attach implementation `b10da22d7`.
- HEAD advanced **during** the run to **`96ee84c42`**
  (`fix(e2e): validate attach CDP port and expose launch in auth-status`).
  That commit touches `tools/telegram_e2e/attach.py` (CDP port/URL validation)
  and `browser_gateway.py` (`auth_status` adds `launch`), plus tests/evidence.
  `git diff 113a963b6..96ee84c42 -- tools/telegram_e2e/telegram_web.py
  tools/telegram_e2e/browser.py` is empty, so the defect below is present
  identically at `96ee84c42`.
- Because the live runner process was started before `96ee84c42`, its
  `auth-status` output does not contain the new `launch` field. A restart on
  `96ee84c42` would add `launch: null` in attach mode; this is an evidence
  caveat, not a defect.

## Environment and safety

- Windows, installed Chrome 157.0.8103.79, durable profile
  `%LOCALAPPDATA%\AdminbotE2E\profile` already signed in as the test account
  `9191771888` (LightBaller / `@LightNight35`).
- Browser started outside the agent tree by the prepared Explorer shortcut
  `%LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk`
  (`--remote-debugging-port=9222`, loopback only).
- Runner: tool venv
  `%USERPROFILE%\.config\opencode\WorkspaceData\tool-venvs\telegram-e2e-web`,
  `ADMINBOT_E2E_BROWSER_MODE=attach`,
  `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`, `browser_gateway serve`.
- No Telegram message was sent, no QR/sign-in, no account/security change, no
  VPN/firewall/DNS change, no profile deletion/copy, no public port. The
  durable profile was never cleared or opened with a separate Playwright
  launch. One short **read-only** CDP `evaluate` connection was used to inspect
  the page (no clicks, no navigation by the runner's guard); all runner
  operations used `gateway_cli --mode local`.

## Result table

| Item | Result | What was observed |
| --- | --- | --- |
| A. Fresh independent process | **PASS** | Startup JSON: `mode=attach`, `launch=null`, `page_url=https://web.telegram.org/k/`, `endpoint_published=true`; `status`/`auth-status` → `authorized=true`, `identity.verified=true`, `expected_user_id=9191771888`. |
| B. Browser independence | **PASS** | `serve` spawned no Chrome: durable Chrome main + children unchanged before/after (only an unrelated personal-Chrome renderer churned). After the D relaunch the durable Chrome main `27544` had parent `explorer.exe` (`28840`, command line captured), not python/opencode. |
| C. Closed-tab recovery | **FAIL (partial)** | Closing the Telegram page via CDP left the runner alive (same PID) with typed `foreign_origin` and `next_action=start_the_prepared_adminbot_e2e_chrome_shortcut`; reopening the shortcut re-attached with the same PID and the session survived, but `auth-status` stayed `dom_changed` on the chat list until the canonical chat was opened manually. |
| D. Full browser restart | **FAIL (partial)** | All durable Chrome processes closed, CDP down; runner stayed alive and reported typed `browser_not_running` (420 ms, no hang). Relaunch by Explorer shortcut re-attached, identity survived (`user_auth`, id matches), but `auth-status` stayed `dom_changed` for 60 s; `authorized=true` only after a real load of the **raw peer** deep link. |
| E. Gateway restart | **PASS** | `serve` stopped, restarted; new startup JSON `mode=attach`, `launch=null`, endpoint republished (`127.0.0.1:57287`, PID 11628); `auth-status` `authorized=true`, same identity. Stop was forced because Ctrl+C did not reach the detached background console (see gaps). |
| F. Guard rejections | **PASS** | Scenario `action=navigate` → `safety_error`/`forbidden_action`, exit 2, 0 ms; allowed `send_text` with a `url` argument → `safety_error`, exit 2, 0 ms. No browser action, no message sent (message list empty before/after). |
| G. Profile persistence | **PASS** | `Cookies` size/mtime unchanged (`20480`, `2026-12-03 19:45:18`); file count 1340 → 1426 (normal Chromium writes); `Local Storage`/`IndexedDB`/`Local State` present; only the one `profile` directory exists, no second profile. |
| H. Subagent independence | **PASS** | All runner operations went through the loopback `gateway_cli` (`tcp:127.0.0.1:51696` then `57287`); the browser is outside the runner/agent tree (Chrome main parent `explorer.exe`; not a child of the runner); no assistant browser tab was used. |

## Raw evidence

### A — startup and auth (attach)

```
{"ok": true, "runner": "browser", "mode": "attach",
 "cdp": "http://127.0.0.1:9222",
 "page_url": "https://web.telegram.org/k/",
 "endpoint": "tcp:127.0.0.1:51696", "port_fallback": true,
 "endpoint_published": true, "profile_persistence": "persisted",
 "launch": null, "state": "not_checked", "last_failure": null,
 "identity": {"verified": true, "reason": "verified", "source": "user_auth",
              "expected_user_id": 9191771888, "user_id_present": true,
              "user_id_matches": true}}
```

`auth-status` result:

```
{"authorized": true, "page_authenticated": true, "state": "authenticated",
 "reason": "composer_visible", "mode": "attach",
 "page_url": "https://web.telegram.org/k/",
 "identity": {"verified": true, "expected_user_id": 9191771888,
              "user_id_matches": true},
 "failure": null, "next_action": "ready"}
```

Note: `127.0.0.1:8799` was already held by an unrelated process, so the runner
fell back to a free loopback port and published it; the CLI discovered it with
no `--tcp`.

### B — process independence

```
before_chrome_count=32  after_chrome_count=32
new_chrome_pids=16192   gone_chrome_pids=48004
new 16192: --type=renderer, parent 15280 (personal Chrome) — unrelated churn
durable main 48184 and its children: unchanged before/after serve
serve PID 41900 (real interpreter) child of 48528 (venv shim); no Chrome child
```

The pre-existing durable Chrome main `48184` had parent `4168`, which had
already exited (transient launcher), so its original parent name could not be
recovered. The relaunch in D provides the live parent proof:

```
new_durable_main_pid=27544 parent_pid=28840
parent_name=explorer.exe
parent_cmd=C:\WINDOWS\explorer.exe /factory,{75dff2b7-...} -Embedding
chrome_main_is_child_of_runner=False
```

### C — closed-tab recovery

Closed target `AB073B6F5F96A0081D45CBBD89430155`
(`https://web.telegram.org/k/#-5778012842`) through
`http://127.0.0.1:9222/json/close/<id>` → `Target is closing`. Runner PID
`41900` stayed alive. Typed status:

```
"browser": {"mode": "attach", "cdp": "http://127.0.0.1:9222",
  "page_url": null, "state": "transport_unavailable",
  "reason": "foreign_origin", "launch": null,
  "last_failure": {"reason": "foreign_origin",
    "detail": "BrowserAttachError", "state": "transport_unavailable",
    "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"}}
```

Reopening the prepared shortcut created a new Telegram Web page
(`https://web.telegram.org/k/`). The runner re-attached with the **same PID**
`41900` (no restart). `auth-status` initially:

```
{"authorized": false, "state": "unknown", "reason": "unrecognized_page",
 "page_url": "https://web.telegram.org/k/",
 "identity": {"verified": true, "expected_user_id": 9191771888},
 "failure": {"reason": "dom_changed", "detail": "unrecognized_page",
             "next_action": "inspect_page"}}
```

Page inspection (read-only CDP `evaluate`):

```
{"href": "https://web.telegram.org/k/#-1005778012842",
 "readyState": "complete", "title": "Telegram Web",
 "hasComposer": false, "hasChatList": true,
 "hasLogin": false, "chatTitle": null}
```

After the canonical chat was actually opened, the same runner reported
`authorized=true` / `composer_visible` with the same identity. The automatic
shortcut path did **not** reach that state on its own.

### D — full browser restart

All 10 durable-profile Chrome processes were stopped (personal Chrome `15280`
was not touched); `CDP_DOWN`; runner PID `41900` alive. Typed status (420 ms):

```
"browser": {"mode": "attach", "page_url": null,
  "state": "transport_unavailable", "reason": "browser_not_running",
  "launch": null,
  "last_failure": {"reason": "browser_not_running",
    "detail": "BrowserAttachError", "state": "transport_unavailable",
    "next_action": "start_the_prepared_adminbot_e2e_chrome_shortcut"}}
```

Relaunch by `explorer.exe "<shortcut>"`: CDP up, durable main `27544` parent
`explorer.exe` `28840`, Telegram page `https://web.telegram.org/k/`. After 60 s
of `auth-status` polling the result was still:

```
{"authorized": false, "state": "unknown", "reason": "unrecognized_page",
 "identity": {"verified": true, "expected_user_id": 9191771888,
              "user_id_matches": true},
 "failure": {"reason": "dom_changed", "next_action": "inspect_page"}}
```

A real load (goto + reload) of `https://web.telegram.org/k/#-1005778012842`
still showed `hasComposer=false`, `hasChatList=true`. A real load of
`https://web.telegram.org/k/#-5778012842` produced:

```
{"href": "https://web.telegram.org/k/#-5778012842",
 "hasComposer": true, "hasChatList": true, "chatTitle": "Тестовая"}
```

and then `auth-status` returned `authorized=true`, `composer_visible`, same
identity. This proves the session survived the browser restart; it does not
prove the runner can restore the chat automatically.

### E — gateway restart

New startup JSON (after stopping the old runner and removing its endpoint):

```
{"ok": true, "runner": "browser", "mode": "attach",
 "cdp": "http://127.0.0.1:9222",
 "page_url": "https://web.telegram.org/k/",
 "endpoint": "tcp:127.0.0.1:57287", "port_fallback": true,
 "endpoint_published": true, "profile_persistence": "persisted",
 "launch": null, "identity": {"verified": true,
   "expected_user_id": 9191771888, "user_id_matches": true}}
```

Endpoint file: `{"transport": "tcp", "host": "127.0.0.1", "port": 57287,
"pid": 11628}`. `auth-status`: `authorized=true`, `state=authenticated`,
`reason=composer_visible`, same identity, `next_action=ready`.

The old runner's graceful Ctrl+C attempt (`AttachConsole` +
`GenerateConsoleCtrlEvent`) returned success but the detached background
process stayed alive, so it was stopped with `Stop-Process`; the endpoint file
was removed manually before restart.

### F — guard rejections

```
# scenario action=navigate
{"ok": false, "op": "scenario",
 "error": {"code": "safety_error",
   "message": "action 'navigate' is forbidden: the runner never automates
               login, logout, device management or security settings",
   "details": {"reason": "forbidden_action"}},
 "duration_ms": 0, "gateway_pid": 11628}   exit=2

# allowed send_text with a forbidden url argument
{"ok": false, "op": "scenario",
 "error": {"code": "safety_error",
   "message": "scenario step 'send_text' may not carry the 'url' argument",
   "details": {"reason": "forbidden_action"}},
 "duration_ms": 0, "gateway_pid": 11628}   exit=2
```

`messages --limit 1` returned `[]` before and after (the chat history is
cleared); no send occurred. The guard runs before `_ensure_ready`, hence
`duration_ms=0`.

### G — profile persistence

```
baseline: {"cookies_length": 20480,
           "cookies_mtime": "2026-12-03T19:45:18.3574221+12:00",
           "file_count": 1340}
after:    {"cookies_length": 20480,
           "cookies_mtime": "2026-12-03T19:45:18.3574221+12:00",
           "file_count": 1426}
profile dirs under AdminbotE2E: config, logs, profile, state, tmp
chrome --user-data-dir values: durable profile (one), personal Chrome User Data
```

`Default\Network\Cookies`, `Default\Local Storage\leveldb`,
`Default\IndexedDB`, `Local State` all present. The +86 files are normal
Chromium cache/metrics writes; the Cookies file itself was not rewritten.

### H — independence

```
endpoint: {"transport":"tcp","host":"127.0.0.1","port":57287,"pid":11628}
runner:   11628 python.exe (real interpreter) parent 41492 (venv shim)
chrome:   27544 parent 28840 explorer.exe; not a child of 11628
```

All runner operations were `python -m tools.telegram_e2e.gateway_cli --mode
local ...` over the published loopback endpoint. No assistant/OpenCode browser
tab participated. The one extra Playwright connection was a short read-only
`evaluate` for page diagnostics; it did not click, send, or launch a browser.

## Blocking defect

**The canonical Telegram Web deep link is built from the Bot API supergroup id,
but Telegram Web opens this chat only with the raw peer id.**

- `tools/telegram_e2e/telegram_web.py:192-195`:

  ```python
  def chat_url(chat_id: int, variant: str = "a") -> str:
      normalized = "k" if str(variant).lower() == "k" else "a"
      return f"{WEB_ORIGIN}/{normalized}/#{int(chat_id)}"
  ```

  `chat_url(-1005778012842)` → `https://web.telegram.org/k/#-1005778012842`.
  The working live URL is `https://web.telegram.org/k/#-5778012842`
  (`config/test_environment.py::TEST_CHAT_RAW_PEER_ID = 5778012842`).

- `browser_gateway.py::_open_attach()` calls `adapter.open_chat(TEST_CHAT_ID)`
  (the Bot API id) and returns without waiting for the chat/composer. On a
  freshly opened `/k/` tab the navigation is hash-only, so Telegram Web may
  stay on the chat list. `probe()` then classifies the page as
  `unknown`/`dom_changed` and `_ensure_ready()` raises before `_ensure_chat()`
  can call `runner.open()`. Result: `auth-status` stays
  `authorized=false`/`dom_changed`, and live actions cannot start after a page
  close or a browser restart without a manual chat open.

**Impact:** C and D fail their automatic-recovery criterion; ACTION-RUNTIME
acceptance is blocked. The session and identity are intact (no logout, no
profile damage).

**Suggested fix (for the owning builder, not applied here):**

1. Build the Telegram Web deep link from the raw peer id, e.g.
   `chat_url(-TEST_CHAT_RAW_PEER_ID)` (or a dedicated web-peer mapping), while
   keeping the Bot API id for the protocol/allowlist.
2. After attach, actively open/wait for the canonical chat (use
   `runner.open()` semantics, or reload if the page shows the chat list) before
   reporting `dom_changed`; a chat-list page should be “open the canonical
   chat”, not a terminal DOM failure.
3. Add a regression test that `chat_url` for the test chat contains
   `#-5778012842`, and an attach-recovery test with a fake page that starts on
   the chat list and becomes authenticated after the canonical open.

## Honest gaps / limitations

- The pre-existing durable Chrome (`48184`) parent `4168` had already exited
  before the run, so B's “parent explorer.exe” is proven by the D relaunch
  (`27544` ← `explorer.exe` `28840`), not by the pre-existing process.
- The graceful Ctrl+C stop did not reach the detached background `serve`
  console; the runner was stopped with `Stop-Process` and its endpoint file
  removed manually. This is a harness/launch-method limitation, not a
  demonstrated product defect; an interactive terminal stop was not exercised.
- The read-only CDP page inspection is a diagnostic connection, not the
  runner's guarded transport. It was used only to establish the page state and
  the two hash URLs; it did not send or mutate anything.
- No live send/reply/click/vote was performed, by design (no messages to any
  chat). The runner's ability to execute those actions after a successful
  canonical open is therefore not re-proven here; A/E show it can reach
  `authenticated` and `messages`/guards work.
- The live runner process was started before `96ee84c42`; the current HEAD's
  diff does not touch `telegram_web.py`/`browser.py`, so the defect is
  unchanged, but the exact new `auth_status.launch` field was not observed in
  the live process.

## Cleanup

- Runner stopped, endpoint file removed, temporary logs/scripts deleted.
- Durable Chrome and its authenticated profile left running (Telegram Web on
  the canonical chat), as required.
- No second profile, no profile deletion/clear, no message sent.
