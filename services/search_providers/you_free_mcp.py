"""You.com free profile MCP adapter (keyless; no paid profile/tools).

Uses the MCP Streamable HTTP JSON-RPC transport directly over httpx (the
official ``mcp`` Python SDK is optional: when installed its Streamable HTTP
client is used, otherwise this module speaks the same documented
``initialize`` / ``tools/list`` / ``tools/call`` protocol).  Only the free
profile endpoint and free-profile search tool are ever called; there is no
OAuth, card or paid endpoint here.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from services.search_hits import (
    ProbeOutcome,
    ProviderOutcome,
    QueryVariant,
    SearchHit,
    SearchRequest,
)
from services.search_providers.base import (
    ProviderAdapter,
    deadline_exhausted,
    epoch_now,
    make_hit,
    normalize_date,
    outcome_from_exception,
    probe_outcome_from_outcome,
)

YOU_FREE_MCP_URL = "https://api.you.com/mcp?profile=free"
_MCP_PROTOCOL_VERSION = "2025-03-26"


class _McpRpcError(Exception):
    def __init__(self, code: Any = None, message: str = "") -> None:
        super().__init__(message or "mcp rpc error")
        self.code = code


class YouFreeMcpAdapter(ProviderAdapter):
    provider_id = "you_free_mcp"
    index_identity = "you.com"
    requires_key = False
    free_mode = True
    capabilities = frozenset({"general", "fresh_news", "technical"})
    pg_key = ""
    env_name = ""
    default_timeout = 12.0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._session_id: str | None = None
        self._next_id = 0
        self._tool_name: str | None = None
        self._tool_input_props: set[str] = set()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _reset_session(self) -> None:
        self._session_id = None
        self._tool_name = None
        self._tool_input_props = set()

    @staticmethod
    def _parse_rpc_body(response: Any, request_id: int | None) -> dict | None:
        ctype = str(response.headers.get("content-type") or "").lower()
        text = response.text.strip() if hasattr(response, "text") else ""
        if not text:
            return None
        if "text/event-stream" in ctype or text.startswith(("event:", "data:")):
            messages: list[dict] = []
            current: list[str] = []
            for line in text.splitlines():
                if line.startswith("data:"):
                    current.append(line[5:].strip())
                elif not line.strip() and current:
                    raw = "\n".join(current)
                    current = []
                    try:
                        obj = json.loads(raw)
                        if isinstance(obj, dict):
                            messages.append(obj)
                    except Exception:
                        continue
            if current:
                try:
                    obj = json.loads("\n".join(current))
                    if isinstance(obj, dict):
                        messages.append(obj)
                except Exception:
                    pass
            for msg in messages:
                if request_id is None or msg.get("id") == request_id:
                    return msg
            return messages[-1] if messages else None
        try:
            data = response.json()
        except Exception:
            return None
        if isinstance(data, list):
            for msg in data:
                if isinstance(msg, dict) and (
                        request_id is None or msg.get("id") == request_id):
                    return msg
            return data[-1] if data and isinstance(data[-1], dict) else None
        return data if isinstance(data, dict) else None

    async def _post_rpc(self, *, method: str, params: dict | None,
                        notification: bool = False,
                        timeout: float | None = None) -> dict | None:
        client = await self.get_client()
        request_id = None
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notification:
            self._next_id += 1
            request_id = self._next_id
            body["id"] = request_id
        effective_timeout = max(0.05, float(timeout or self._timeout))
        try:
            response = await client.post(
                YOU_FREE_MCP_URL,
                headers=self._headers(),
                json=body,
                timeout=httpx.Timeout(effective_timeout),
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            code = int(getattr(exc.response, "status_code", 0) or 0)
            if self._session_id and code in (400, 404):
                error = _McpRpcError(code=code, message="invalid transport session")
                error.__cause__ = exc
                raise error from exc
            raise
        session_hdr = response.headers.get("Mcp-Session-Id") or \
            response.headers.get("mcp-session-id")
        if session_hdr:
            self._session_id = str(session_hdr)
        if notification or int(getattr(response, "status_code", 200)) == 202:
            return None
        msg = self._parse_rpc_body(response, request_id)
        if msg is None:
            raise ValueError("empty mcp response")
        if msg.get("error"):
            err = msg.get("error") or {}
            raise _McpRpcError(code=err.get("code"),
                               message=str(err.get("message") or "mcp error"))
        result = msg.get("result")
        return result if isinstance(result, dict) else {}

    async def _ensure_session(self, timeout: float) -> None:
        if self._session_id and self._tool_name:
            return
        self._reset_session()
        result = await self._post_rpc(
            method="initialize",
            params={
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "adminbot", "version": "1.0"},
            },
            timeout=timeout,
        )
        if result is None:
            raise ValueError("mcp initialize empty")
        try:
            await self._post_rpc(
                method="notifications/initialized", params={},
                notification=True, timeout=timeout)
        except Exception:
            # Some servers do not require/accept the notification with auth
            # errors; session remains usable if tools/list succeeds.
            pass
        tools_result = await self._post_rpc(
            method="tools/list", params={}, timeout=timeout)
        tools = (tools_result or {}).get("tools") or []
        if not isinstance(tools, list):
            raise ValueError("mcp tools/list malformed")
        chosen = None
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            name = str(tool.get("name") or "")
            low = name.lower()
            if "search" in low:
                if chosen is None or low in ("web_search", "search"):
                    chosen = tool
                if low in ("web_search", "search"):
                    break
        if chosen is None:
            raise ValueError("mcp search tool absent")
        self._tool_name = str(chosen.get("name") or "")
        schema = chosen.get("inputSchema") or chosen.get("input_schema") or {}
        props = schema.get("properties") if isinstance(schema, dict) else {}
        self._tool_input_props = set(props) if isinstance(props, dict) else set()

    def _tool_arguments(self, query: str, request: SearchRequest
                        ) -> dict[str, Any]:
        props = self._tool_input_props
        args: dict[str, Any] = {}
        query_key = "query"
        for candidate in ("query", "q", "search_query", "queryText"):
            if candidate in props:
                query_key = candidate
                break
        args[query_key] = query
        if request.freshness:
            for candidate in ("freshness", "recency", "time_range"):
                if candidate in props:
                    args[candidate] = request.freshness
                    break
        if request.site:
            for candidate in ("site", "domain", "site_filter"):
                if candidate in props:
                    args[candidate] = request.site
                    break
        return args

    @staticmethod
    def _extract_result_payload(result: Any) -> list | None:
        if not isinstance(result, dict):
            return None
        if result.get("isError"):
            raise ValueError("mcp tool returned error")
        payload: Any = result.get("structuredContent")
        if payload is None:
            content = result.get("content")
            if isinstance(content, list):
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    if str(item.get("type") or "") != "text":
                        continue
                    text = item.get("text")
                    if not isinstance(text, str) or not text.strip():
                        continue
                    try:
                        payload = json.loads(text)
                    except Exception:
                        continue
                    break
        if payload is None:
            for key in ("results", "search_results", "web_results", "documents",
                        "items", "data"):
                if key in result:
                    payload = result.get(key)
                    break
        if isinstance(payload, dict):
            for key in ("results", "search_results", "web_results", "documents",
                        "items", "data", "webPages", "hits"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
                if isinstance(value, dict) and isinstance(value.get("value"), list):
                    return value["value"]
            return None
        if isinstance(payload, list):
            return payload
        return None

    async def _call_search(self, query: str, request: SearchRequest,
                           variant: QueryVariant, round_index: int = 0,
                           timeout_override: float | None = None
                           ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        if deadline_exhausted(request):
            return (self._base_outcome(
                status="timeout", error_code="deadline",
                round_index=round_index), ())
        timeout = timeout_override if timeout_override is not None else \
            self.timeout_for(request)
        if timeout <= 0.0:
            return (self._base_outcome(
                status="timeout", error_code="deadline",
                round_index=round_index), ())
        started = time.monotonic()
        for attempt in range(2):
            try:
                await self._ensure_session(timeout)
                args = self._tool_arguments(query, request)
                result = await self._post_rpc(
                    method="tools/call",
                    params={"name": self._tool_name, "arguments": args},
                    timeout=timeout,
                )
                items = self._extract_result_payload(result)
                if items is None:
                    raise ValueError("mcp tool result has no results list")
                if not items:
                    return (self._base_outcome(
                        status="empty",
                        latency_ms=int((time.monotonic() - started) * 1000),
                        round_index=round_index,
                        error_code="empty_results"), ())
                hits: list[SearchHit] = []
                stamp = epoch_now()
                for idx, item in enumerate(items, start=1):
                    if not isinstance(item, dict):
                        continue
                    url = str(item.get("url") or item.get("link")
                              or item.get("href") or "").strip()
                    if not url:
                        continue
                    title = str(item.get("title") or item.get("name") or "")
                    snippet = (item.get("snippet") or item.get("text")
                               or item.get("content") or item.get("description")
                               or "")
                    published = normalize_date(
                        item.get("published_date") or item.get("publishedDate")
                        or item.get("date") or item.get("published_at"))
                    hits.append(make_hit(
                        provider=self.provider_id,
                        upstream_index=self.index_identity,
                        index_identity=self.index_identity,
                        variant=variant,
                        request=request,
                        title=title,
                        url=url,
                        snippet=str(snippet)[:2000],
                        rank=idx,
                        published_at=published,
                        published_at_source="provider" if published else "",
                        discovered_at=stamp,
                    ))
                usage = _safe_usage(result)
                latency = int((time.monotonic() - started) * 1000)
                return (ProviderOutcome(
                    provider=self.provider_id,
                    index_identity=self.index_identity,
                    status="ok" if hits else "empty",  # type: ignore[arg-type]
                    latency_ms=latency,
                    result_count=len(hits),
                    usage=usage,
                    error_code="" if hits else "empty_results",
                    round_index=round_index,
                ), tuple(hits))
            except _McpRpcError as exc:
                if attempt == 0 and self._session_id:
                    self._reset_session()
                    continue
                latency = int((time.monotonic() - started) * 1000)
                return (self._base_outcome(
                    status="bad_payload",
                    latency_ms=latency,
                    round_index=round_index,
                    error_code=f"mcp_error_{str(exc.code)[:16] or 'unknown'}",
                ), ())
            except Exception as exc:  # noqa: BLE001
                latency = int((time.monotonic() - started) * 1000)
                return (outcome_from_exception(
                    provider=self.provider_id,
                    index_identity=self.index_identity,
                    exc=exc, latency_ms=latency, round_index=round_index,
                ), ())
        return (self._base_outcome(
            status="unavailable", error_code="mcp_reconnect_exhausted",
            round_index=round_index), ())

    async def search(self, variant: QueryVariant, request: SearchRequest
                     ) -> tuple[ProviderOutcome, tuple[SearchHit, ...]]:
        return await self._call_search(
            variant.text, request, variant, round_index=0)

    async def probe(self) -> ProbeOutcome:
        if not self.is_configured():
            return self._probe_outcome(
                status="not_configured", latency_ms=0,
                error_code="key_absent")
        request = SearchRequest(query="ping", intent_class="general")
        variant = QueryVariant(text="ping", purpose="initial")
        outcome, _hits = await self._call_search(
            "ping", request, variant, timeout_override=self.default_timeout)
        return probe_outcome_from_outcome(outcome)

    async def close(self) -> None:
        self._reset_session()
        return None


def _safe_usage(result: Any) -> dict | None:
    if not isinstance(result, dict):
        return None
    usage: dict = {}
    raw_usage = result.get("usage")
    if isinstance(raw_usage, dict):
        safe = {str(k): v for k, v in raw_usage.items()
                if isinstance(v, (int, float, str, bool))
                and len(str(k)) < 64}
        usage.update(safe)
    for key in ("quota_state", "remaining_queries", "quota"):
        value = result.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            usage[key] = value
        elif isinstance(value, str) and len(value) < 64:
            usage[key] = value
    return usage or None
