# R3-03 upstream fix proposal — MCP auto-probe fallback race

Status: analysis/proposal only. Not applied. The staging config pins `protocol` to avoid
the race; this note records the general fix for arbitrary modern-only servers.

## Symptom

Log (and live `/api/mcp`):

```
mcp connect failed server=browseruse
status.error="connection is serving the 2026-07-28 protocol; the initialize handshake
is not accepted; the server supports 2026-07-28. Set \"protocol\" ... or to \"legacy\"."
```

## Mechanism (verified)

1. OpenCode sets `versionNegotiation: { mode: "auto", probe: { timeoutMs: 5000 } }`
   (`packages/core/src/mcp/client.ts`, `ProbeTimeout` default 5 s).
2. For stdio, the SDK sends a modern `server/discover` with the 2026-07-28 envelope.
   The server's dual-era loop picks the era from the **first request**: receiving the
   discover locks the connection into the modern era.
3. If the probe times out client-side (cold `uvx`/Python start under load) or is closed,
   the SDK's stdio verdict is `legacy` and it sends the legacy `initialize`
   **on the same connection**. The server rejects it with JSON-RPC `-32022`
   (`supported: ["2026-07-28"]`), and OpenCode reports the message above.
4. The next attempt uses a fresh process; if it starts within 5 s the probe succeeds.
   Hence intermittent failures and retry churn.

Reproduced in the lab without touching the live server:
`/scratch/temp/recovery-lab/R3-03/probe_pipeline.py` pipelines discover+initialize and
gets exactly `-32022`; `probe_browseruse.py` shows legacy-first and modern-pinned both work.

## Recommended upstream fix

Where the SDK currently turns a stdio probe timeout/closure into `legacy` and sends
`initialize` on the same transport, do one of:

- **Respawn (preferred, matches OpenCode's existing catch):** treat an inconclusive
  stdio probe as an error, close the transport, and spawn a fresh process for the legacy
  handshake, as `packages/core/src/mcp/client.ts` already does for
  `ConnectionClosed | EraNegotiationFailed`.
- **Corrective re-probe (matches the Python SDK):** if the fallback `initialize` returns
  `-32022` with a modern-only `supported` list, re-probe at the named modern version
  instead of failing the connect.

Do not raise the 5 s probe timeout as the only fix: startup time is load-dependent and a
larger timeout only widens the race while slowing every legacy server.

## Alternatives

- **Config pin** (staging): `protocol: "2026-07-28"` for modern-only servers,
  `protocol: "legacy"` for servers that only speak the handshake. Eliminates the probe
  entirely; verified for browser-use and Playwright in this image.
- **Independent facade** (already in `../bin/mcp_modern_facade.py`, authored by a parallel
  task): presents a legacy stateless backend as 2026-07-28 so it can be pooled. Lab test
  passed discover/list/call for sequential-thinking. Treat as reviewed code: it must
  forward roots/sampling/cancellation/errors and modern result fields correctly before
  production use; the official package upgrade is the supported path.
