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
