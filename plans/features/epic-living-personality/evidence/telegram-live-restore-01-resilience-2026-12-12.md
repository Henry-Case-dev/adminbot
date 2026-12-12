# TELEGRAM-LIVE-RESTORE-01 — browser resilience amendment (12.12.2026)

Owner source: `plans/owner_inputs/2026-12-12-browser-resilience.md` (commit
`0c788ff84`), plus the 2026-12-12 owner corrections about Native attachment
fluctuation and the `#-1005778012842` A link. Scope remains
EPIC-LIVING-PERSONALITY; no new harness, MCP or epic.

## Candidate

- Base commit: `a2344fd1d343968504e71b55c784952524a469c2`
- Implementation commit: `5b5e0497d` (this evidence file is amended in the follow-up evidence commit)
- Working-tree diff hash: `7e488736d4505af3d7a3bc46a148b3f1268b31c1d7bbc456504140b9b75f1f5d`
- Uncommitted Builder candidate (independent review/executor follows).

## Inventory / environment (read-only)

- `/home/node` is a real Docker volume: `findmnt -T
  /home/node/.local/share/AdminbotE2E/profile` →
  `/dev/sde[/data/docker/volumes/opencode-lean_home/_data]` (ext4).
- Dedicated profile: `/home/node/.local/share/AdminbotE2E/profile` (148 MB,
  persisted; no repository/worktree/temp path).
- Existing browser: `/usr/bin/chromium` 156.0.8078.129.
- Existing Gateway: `tools/telegram_e2e/browser_gateway.py`,
  `launch`/`attach` modes, durable profile, ScenarioLock, identity guard.
- No Xvfb/x11vnc/websockify/noVNC were installed. The delivered viewer uses
  the existing Chromium CDP screencast instead of adding native display
  packages.
- `/home/node` persistence is verified by the actual mount, not by the path
  string.

## Implemented

- Explicit variant-aware web mapping (`TEST_CHAT_WEB_URL_IDS`,
  `TEST_CHAT_WEB_URL_CANDIDATES`): A primary `#-1005778012842` (live-verified
  2026-12-12), K historical explicit value with a compatibility candidate.
  `open_canonical_chat` tries candidates on the same tab and stops on a real
  login/QR screen.
- Authoritative bot registry: `TEST_BOT_ID = 8802473181`,
  `TEST_BOT_USERNAME = "PERMsoc_bot"`. The guard requires the numeric id (and
  username) for `@PERMsoc_bot` commands and bot-message click/vote actions;
  display names are never identity.
- Lifecycle states separated from auth: `browser_starting`, `page_loading`,
  `connection_lost`, `tab_conflict`, `attachment_lost`, `auth_required`,
  `authenticated`. `tab_conflict` is deterministic and not a logout.
- Launch-profile tab reconciliation: one working Telegram tab; duplicates are
  closed only in a profile the runner launched, never in an attached owner
  browser. Attach mode reports the count/conflict without closing tabs.
- Stale Chromium `SingletonLock` recovery for dead PIDs on launch/viewer start;
  profile data is never cleared.
- Mutating-request idempotency cache (same `request_id` replays the recorded
  response); text send records an uncertain baseline and reconciles the
  visible own message before an identical retry.
- Loopback live viewer (`tools/telegram_e2e/live_viewer.py` +
  `viewer/index.html`): existing Chromium headless + CDP screencast, pointer/
  keyboard input, HTTP/CDP bound to `127.0.0.1`, no QR/frame persistence.

## Checks performed

- `python -m py_compile` for all changed tool/config/test files: PASS.
- `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py`: 11 passed.
- Viewer live: `live_viewer serve` printed
  `{"viewer_url":"http://127.0.0.1:8791/","pid":...,"profile_persistence":"persisted","loopback_only":true}`;
  `/healthz` 200; `/target` returned a loopback CDP socket.
- Independent headless Playwright opened `http://127.0.0.1:8791/` and observed
  `window.__adminbotViewer = {state:"connected", frames:29, error:null}` — the
  live viewer really streams frames, not a static QR image.
- Gateway attach check against the viewer's Chromium reported
  `state=login_required`, `lifecycle=auth_required`,
  `telegram_tab_count=1`, `profile_present=true`.
- Gateway launch check on the same persistent profile reported
  `state=login_required`, `reason=persisted_profile_login_required`,
  `profile_persistence=persisted`, `telegram_tab_count=1` — the primary
  headless launch mode works without Native or Xvfb.
- Current owner viewer: `http://127.0.0.1:8791/` (PID 107170, Chromium
  107220); it is deliberately left running for the one-time login.
- Controlled tab-conflict check: a second Telegram Web tab produced
  `state=tab_conflict`, `lifecycle=tab_conflict`, `telegram_tab_count=2`,
  `next_action=close_extra_telegram_web_tabs`; after closing the extra tab the
  state returned to `login_required` with count 1. No login/send occurred.
- Viewer graceful stop: SIGTERM exited the viewer, terminated its Chromium and
  removed `state/viewer.lock`; the profile remained on disk.

## Honest remaining acceptance (owner action)

The dedicated profile is currently on Telegram's login screen. One-time owner
login is required in the **live viewer**:

1. From the top-level visible panel open `http://127.0.0.1:8791/`.
2. Sign in as LightBaller (`@LightNight35`, id `9191771888`); QR/code stays in
   that page and is never captured here.
3. Keep one Telegram Web tab. The viewer and Gateway attach then become the
   primary autonomous path.

Not performed (prohibited inside the container / no owner authorization):
Docker restart, container recreation, real Telegram send/response/button after
login, and post-restart auth retention. These remain honestly pending until
the owner performs the safe restart/recreate and the authorized live executor
runs the safe send/response/button sequence. Native attachment fluctuation was
observed independently by the top-level session and is not treated as logout.

No QR image, cookie, token, CDP address or profile content is included in this
evidence.
