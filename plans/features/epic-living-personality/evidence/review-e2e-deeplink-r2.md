# Independent review — numeric Telegram Web page peer id (r2)

Status: APPROVED. The r1 blocking finding (`page_url` lacked the mapped hash) is
fixed by keeping `page_url` sanitized and adding a separate numeric
`page_peer_id`. No blocking finding. Code review ran in an isolated
`git archive` of `570e29d62` (removed); live attach was read-only and was
cleaned up. No messages, QR, profile clear, personal profile or VPN/system
change.

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Reviewed HEAD: `570e29d62e2a8585af53645d56b70bba64a91090` (parent
  `f2e2cbe32`).
- Candidate: 9 files — `config`/`telegram_web`/`browser_auth`/
  `browser_gateway`, two test files, runbook, skill, `AGENTS.md` and the attach
  evidence. No product handlers were changed.
- Code tests used `%LOCALAPPDATA%\Temp\opencode\review-deeplink-r2` (removed).
  Live attach used the main checkout at this HEAD and the durable Chrome.

## Code findings — all green

### 1. Sanitized URL + numeric peer id — GREEN

`safe_page_url` still strips query and fragment, so `page_url` remains
`https://web.telegram.org/k/` with no token/hash. `web_peer_id_from_url` parses
the **real** page URL and returns a number only for an exact optional-minus-plus-
digits fragment on `https://web.telegram.org/a|k` with no query, credentials,
port or userinfo. `#-0`/`#0` return `None` via `value or None`; tokens, text
fragments, query strings and foreign origins return `None`. `PageState.peer_id`
is the only new value; no raw fragment is copied elsewhere.

Tests cover the canonical mapped id, another numeric id, no fragment, token
fragment, query-string fragment, query-plus-fragment, foreign origin and
`#-0`; snapshot tests assert `page_url` has no `#` while `peer_id` is numeric,
and a token fragment yields `None`.

### 2. Reporting surfaces — GREEN

`page_peer_id` is emitted in:
- startup JSON (`_startup_payload`),
- `status.browser`,
- `auth-status`,
- `diagnose`, and
- `probe_report` (through `RuntimeProbe.as_dict`).

`mode`, `cdp`, sanitized `page_url` and `launch` are unchanged (launch `null` in
attach). On probe failure the field defaults to `None`. Attach mapping, bounded
wait, guards, identity, locks, profile rules and error taxonomy are untouched;
the commit adds only the URL parser, PageState/Probe fields and reporting.

### 3. Suite / compile / diff

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 249 passed, 4 skipped
# SKIPPED two worktree-only tests (archive is not a linked worktree)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check f2e2cbe32 570e29d62        # exit 0
```

RED/GREEN proof: temporarily making `web_peer_id_from_url` return `None` failed
`test_web_peer_id_from_url_exposes_only_numeric_fragments` and
`test_snapshot_sanitizes_url_and_exposes_only_numeric_peer_id`; restoring the
parser made both pass, and the full suite returned 249 passed / 4 skipped.

## Live attach — GREEN

Environment: attach mode, `ADMINBOT_E2E_CDP=http://127.0.0.1:9222`, tool venv
`...\tool-venvs\telegram-e2e-web\Scripts\python.exe`, CLI
`gateway_cli --mode local`; durable Chrome only. Runner PID **52708**, endpoint
`127.0.0.1:59547` (fallback from busy 8799).

Startup JSON:
```
"mode": "attach", "cdp": "http://127.0.0.1:9222",
"page_url": "https://web.telegram.org/k/" (sanitized; no fragment),
"page_peer_id": -5778012842, "launch": null,
"identity": {"verified": true, ...}
```

`gateway_cli --mode local status` (0.20 s):
```
browser.mode       = attach
browser.cdp        = http://127.0.0.1:9222
browser.page_url   = https://web.telegram.org/k/
browser.page_peer_id = -5778012842
browser.state      = authenticated
browser.reason     = composer_visible
browser.launch     = null
identity.verified  = true
```

`auth-status` (0.18 s): `authorized=true`, `page_authenticated=true`,
`state=authenticated`, `reason=composer_visible`, `mode=attach`, `cdp` set,
`page_url=https://web.telegram.org/k/`, `page_peer_id=-5778012842`,
`launch=null`.

`diagnose` (0.18 s): same `page_peer_id`, sanitized `page_url`, `mode`, `cdp`,
`launch=null`, authenticated/composer_visible.

The live hash is `https://web.telegram.org/k/#-5778012842`; the sanitized
`page_url` intentionally omits it and `page_peer_id` supplies the exact numeric
id. No Telegram Web page exists without a closed tab; the `None` case is
covered by the parser/snapshot tests and by `_probe_failure` defaulting to
`None`; the authenticated tab was not closed for this check.

## Cleanup

Runner/launcher processes 52708/3420 stopped; endpoint file deleted; temporary
attach logs deleted; no runner remains. Durable Chrome was left running on
`https://web.telegram.org/k/#-5778012842`; no profile content, personal Chrome,
messages, QR, VPN/firewall/DNS were touched.

## Verdict

**APPROVED.** The r1 blocking finding is resolved: `page_url` stays sanitized and
the exact numeric `page_peer_id` is reported consistently in startup, status,
auth-status, diagnose and probe_report. No blocking finding.