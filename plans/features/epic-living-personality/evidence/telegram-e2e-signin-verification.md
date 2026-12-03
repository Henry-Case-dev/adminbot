# Telegram Web sign-in verified (2026-12-03, attach mode)

The owner performed the single manual sign-in in the Chrome window started by the prepared shortcut, using the durable
profile `%LOCALAPPDATA%\AdminbotE2E\profile`. No QR code, password or session data passed through an agent.

## Verification transcript (attach mode, loopback CDP)

Runner started with `ADMINBOT_E2E_BROWSER_MODE=attach`, `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`, on the committed
attach implementation `25e2a8f4f`. It did not launch a browser (`launch=null`), and it connected to the already open
page `https://web.telegram.org/k/`.

`gateway_cli --mode local auth-status`:

```json
{
  "authorized": true,
  "page_authenticated": true,
  "state": "authenticated",
  "reason": "composer_visible",
  "transport": "browser",
  "mode": "attach",
  "cdp": "http://127.0.0.1:9222",
  "page_url": "https://web.telegram.org/k/",
  "identity": {
    "verified": true,
    "reason": "verified",
    "source": "user_auth",
    "expected_user_id": 9191771888,
    "user_id_present": true,
    "user_id_matches": true,
    "username_present": false,
    "username_matches": null
  },
  "failure": null,
  "next_action": "ready"
}
```

`status` additionally reports `canonical_chat = {"id": -1005778012842, "title": "Тестовая"}`.

`diagnose` reports the same state plus the attach note: the runner never resets or deletes the profile and never launches
a fallback browser in attach mode.

## Cleanup

The verification runner was stopped, its loopback endpoint file removed, the temporary logs deleted, and the Chrome
window with the authenticated profile was left running. No message was sent, no chat was modified, nothing was
downloaded, and no account setting was touched.

## Scope

This proves the transport, identity binding and canonical chat in attach mode. It does not yet prove the A–H recovery
matrix (closed tab, browser restart, gateway restart, new agent session, OpenCode independence, security rejections) or
the ACTION-RUNTIME acceptance; those follow on the reviewed attach candidate.
