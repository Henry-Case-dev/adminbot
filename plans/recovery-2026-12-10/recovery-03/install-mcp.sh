#!/usr/bin/env bash
# R3-03 staging: install pinned MCP server packages once, so Locations do not run
# `npx -y` concurrently (the npm cache rename race produced ENOTEMPTY / exit 217).
# NOT APPLIED by this task. Idempotent; no service restart.
set -euo pipefail

PREFIX="${MCP_PREFIX:-/home/node/.local/share/opencode/mcp}"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"

echo "prefix: $PREFIX"
echo "node:   $(node -v) (major $NODE_MAJOR)"
if [ "$NODE_MAJOR" -lt 24 ]; then
  echo "WARN: @modelcontextprotocol/server-* >=2.x declare engines.node >=24." >&2
  echo "      Verified to run on Node 22.24 in the lab, but Node 24 is the supported target." >&2
fi

mkdir -p "$PREFIX"
cd "$PREFIX"
[ -f package.json ] || npm init -y >/dev/null

# Pin exact versions; browsers are NOT downloaded (chromium comes from /usr/bin/chromium).
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --no-audit --no-fund --save-exact \
  @playwright/mcp@0.0.87 \
  duckduckgo-mcp-server@0.1.2 \
  @modelcontextprotocol/server-filesystem@2.4.2 \
  @modelcontextprotocol/server-memory@2.2.3 \
  @modelcontextprotocol/server-sequential-thinking@2.2.1

echo "installed:"
node - <<'JS'
for (const p of [
  "@playwright/mcp",
  "duckduckgo-mcp-server",
  "@modelcontextprotocol/server-filesystem",
  "@modelcontextprotocol/server-memory",
  "@modelcontextprotocol/server-sequential-thinking",
]) {
  try { console.log(" ", p, require(require.resolve(p + "/package.json", { paths: [process.cwd()] })).version) }
  catch (e) { console.log(" ", p, "MISSING") }
}
JS

# browser-use stays on `uvx --from browser-use[cli]` (already cached). If you prefer a
# preinstalled tool, run: uv tool install --force 'browser-use[cli]'
echo "done; update commands in mcp.servers.staging.jsonc if MCP_PREFIX differs."
