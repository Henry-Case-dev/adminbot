# Browser runner: network diagnosis (2026-12-03)

Scope: why `browser_gateway serve` reports `transport_unavailable` and why a manual sign-in cannot complete yet.
Read-only diagnosis; no login, no account operation, no browser-profile change.

## Symptom

`serve` starts, publishes a loopback endpoint, IPC answers, guards are typed, but every browser operation ends in
`BrowserUnavailable` / `transient_network` -> `transport_unavailable`. `profile_present=true`, `playwright_available=true`,
`chromium_missing` is not reported, and the profile is written by Chromium (so the binary launches).

## Measurements

| probe | result |
| --- | --- |
| `curl.exe` (System32) `https://web.telegram.org/k/`, `--noproxy "*"` | `200`, local `10.65.1.126` |
| copy of `curl.exe` renamed into `%LOCALAPPDATA%\AdminbotE2E\tmp` | `200`, local `10.65.1.126` |
| PowerShell `Test-NetConnection 149.154.167.99:443` | `True`, source `10.65.1.126` |
| system `python.exe` socket connect to `149.154.167.99:443` | timeout |
| Playwright bundled Chromium | `ERR_CONNECTION_TIMED_OUT` |
| installed Chrome `157.0.8103.79` | `ERR_CONNECTION_TIMED_OUT` |
| installed Edge | `ERR_CONNECTION_TIMED_OUT` |
| installed Brave | `ERR_CONNECTION_TIMED_OUT` |
| Chromium `about:blank` -> `https://example.com/` | `200` |

Socket observation during a Chromium navigation attempt:

```
state=SynSent local=192.168.0.3:56383 pid=8600 name=chrome-headless-shell
state=SynSent local=192.168.0.3:56389 pid=8600 name=chrome-headless-shell
```

## Follow-up after the owner's correction (same day)

The owner reports that Chrome and Brave reach Telegram Web right now and that both are enabled in Red Shield's
split-tunnel list. Additional measurements:

| probe | result |
| --- | --- |
| installed Chrome `channel="chrome"`, isolated profile | `ERR_CONNECTION_TIMED_OUT` |
| installed Chrome launched by PowerShell (allowed app), attached over CDP | `ERR_CONNECTION_TIMED_OUT` |
| installed Chrome launched through `Shell.Application.ShellExecute` (Explorer broker) | `ERR_CONNECTION_TIMED_OUT` |
| installed Chrome with `--enable-features=NetworkServiceInProcess`, `--no-sandbox`, `--disable-quic` | all `ERR_CONNECTION_TIMED_OUT` |
| headed vs headless Chrome | both fail |
| SYN of a freshly launched Chrome to `149.154.167.99` | `SynSent` from `192.168.0.3` (physical), never the tunnel |
| `node.exe`, `curl.exe` (System32 and Git), PowerShell to the same IP | connected via `10.65.1.126` |
| public IP via system curl, via `--interface 10.65.1.126`, via `--interface 192.168.0.3`, and inside Chrome | identical `95.167.156.218` |
| Chrome profile of the owner: extensions with `proxy` permission | `Censor Tracker` 21.0.0/21.1.0 (`proxy`, `webRequestAuthProvider`) |

Red Shield's log prints `split_tunnel (custom set), enumerate apps:` followed by Chrome, Brave, Edge, Telegram Desktop,
Discord, Git and others; `enableRouteSplit` pushes 8664 CIDRs (Russian routes stay direct). Telegram Desktop and
`curl`/`node` are observed inside the tunnel, so the tunnel itself is healthy; the freshly launched browser is not.

The only measured difference between the owner's working browser and every agent-launched one is the owner's Chrome
profile, which carries the Censor Tracker proxy extension. That extension proxies censored sites independently of the
OS tunnel; an isolated test profile has no such extension and therefore relies entirely on the OS split tunnel, which
currently places the browser outside the tunnel. This is an inference from measurements, not a claim about the owner's
personal traffic.

## Open question for a controlled test

Whether the listed applications are the ones that **use** the VPN or the ones that **bypass** it cannot be settled from
the settings file (two opaque keys) and contradicts the observed routing. A single reversible UI change (remove the
test browser from the list, or add the exact runner executable to the VPN side) followed by the same SYN measurement
answers it definitively without guessing.

## Breakthrough: the launch chain decides the routing

A clean, isolated profile launched **through an Explorer shortcut** (parent `explorer.exe`) loads
`https://web.telegram.org/k/` normally (`title = "Telegram Web"`) and `api.telegram.org` redirects to
`core.telegram.org` as expected. All established connections of that browser come from the tunnel address
`10.65.1.126`.

The same executable, same profile, same flags, launched by Python or PowerShell (agent tree), sends its SYN from
`192.168.0.3` and times out. This matches Red Shield's documented warning that an application started from another
application can inherit that application's tunneling behaviour, and it explains why the owner's Chrome works while the
agent-launched one does not. Censor Tracker was a red herring: the owner disabled it and Telegram Web kept working.

Reproduction (three runs, same result):

| launch chain | parent of chrome.exe | Telegram Web |
| --- | --- | --- |
| Explorer shortcut (`Adminbot E2E Chrome.lnk`) | `explorer.exe` | loads, connections from `10.65.1.126` |
| PowerShell `Start-Process` | `powershell.exe` | `ERR_CONNECTION_TIMED_OUT`, SYN from `192.168.0.3` |
| Python / Playwright | `python.exe` | `ERR_CONNECTION_TIMED_OUT`, SYN from `192.168.0.3` |

## Chosen design

Split the browser lifecycle from the gateway lifecycle:

1. The browser is started by a normal Windows mechanism (the prepared shortcut, optionally a Task Scheduler job in the
   interactive user session), so it inherits the Explorer/user tunneling profile.
2. Chrome runs with the durable profile `%LOCALAPPDATA%\AdminbotE2E\profile` and a loopback-only DevTools endpoint.
3. The gateway attaches over CDP (`connect_over_cdp`), keeps its own allowlisted IPC, guards and identity check, and
   never launches a second browser, never clears the profile and never exposes CDP to agents.

The shortcut `%LOCALAPPDATA%\AdminbotE2E\config\Adminbot E2E Chrome.lnk` was created for this. No VPN, firewall, DNS or
Windows setting was changed.

## Conclusion

The VPN client (Red Shield VPN 4.1.63, AmneziaWG tunnel `redlinks9vl5nws` 10.65.1.126 plus the Mullvad split-tunnel
driver) routes `curl.exe` and PowerShell through the tunnel, but browser processes and `python.exe` originate their
connections from the physical adapter `192.168.0.3`. Telegram is therefore unreachable for every browser process while
general internet access (example.com) still works. DNS is not the cause: a direct connection to
`149.154.167.99:443` fails the same way. No Windows Firewall rule references these programs or the Telegram ranges;
the route table sends `0.0.0.0/1` and `128.0.0.0/1` through `redlinks9vl5nws`, so the split-tunnel driver, not routing,
decides per process.

Consequence: this is an environment prerequisite, not a defect of the runner. `transport_unavailable` is the correct
honest state, and it is explicitly not treated as a logout or a revocation.

## Required action (owner, single switch)

Make browser traffic pass through the Red Shield tunnel, then retry:

1. Red Shield VPN -> split tunneling: switch to full tunnel (`весь трафик через VPN`) for the duration of the test, or
2. add the exact executable `C:\Users\main\AppData\Local\ms-playwright\chromium-1255\chrome-win64\chrome.exe` to the
   tunneled applications.

Resume condition (agent-verified, no owner QA): a fresh Chromium launched from the durable profile reaches
`https://web.telegram.org/k/`, `gateway_cli --mode local auth-status` reports `not_signed_in`/`login_required` instead of
`transport_unavailable`, and only then the single manual sign-in is requested.

## Rejected alternatives

- Routing the browser through a PowerShell/curl-based local forwarder would defeat the purpose of the owner's split
  tunnel and is not implemented.
- Reusing an already running personal browser or its profile is forbidden by the owner architecture (isolated durable
  profile, no personal data, no second Chromium).
- Renaming/copying the Chromium binary to dodge the exclusion would silently work around an owner security setting.
