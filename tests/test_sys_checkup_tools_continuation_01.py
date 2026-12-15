"""SYS-CHECKUP-TOOLS-CONTINUATION-01 — diagnostic tools scope/schema/catalog
alignment and budgeted continuation.

Root causes covered here:
* inspect_runtime scope validation/schema/catalog disagreed: catalog exposed
  repo-scoped probes while tool scope enum/validator omitted repo, and public
  probes rejected equivalent public labels;
* flattened per-probe arguments accepted by the executor were not declared in
  the model schema;
* the probe catalog silently dropped probes on output overflow and the router
  replaced an oversized paged bundle with an empty skeleton losing sources,
  page metadata and continuation cursors;
* research continuation truncated signed cursors to 64 chars and ignored
  next_cursor/probe_next_cursor in research gaps.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import direct_capabilities as caps
from services import direct_l1 as l1
from services import diagnostic_collector as dc
from services import diagnostic_policy as diag
from services import evidence_bundle as eb
from services import runtime_probes as rp
from services import tool_result
from services import tool_schemas
from services.checkup_prompts import (
    CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM,
    CHECKUP_SYSTEM_PROMPT,
)
from services.checkup_service import CheckupService
from services.llm_client import LLMChatResult, LLMToolCall
from services.tool_loop import (
    RESEARCH_COMPLETE,
    chat_with_tools,
)
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT_ID = -1009876543210


def _ok_signal(*_args, **_kwargs):
    return MagicMock(
        allowed=True, reason_code="allowed_public_class_default",
        message_ru="", effect="allow", capability="", role="project_owner",
        matrix_role="global_admin", data_class="PUBLIC_TECH", source="default")


def _router(collector, *, policy_allow: bool = True):
    router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                 diagnostics=collector))
    if policy_allow:
        router._diagnostic_guard = AsyncMock(return_value=None)
        router._diagnostic_output = AsyncMock(
            side_effect=lambda name, ctx, result: result)
    return router


def _ctx(**kwargs):
    return ToolContext(chat_id=kwargs.pop("chat_id", CHAT_ID),
                       query=kwargs.pop("query", "диагностика"),
                       user_id=kwargs.pop("user_id", 1), **kwargs)


def _collector(max_output_chars=9000):
    return dc.DiagnosticCollector(
        deps=rp.ProbeDeps(),
        limits=rp.ProbeLimits(max_output_chars=max_output_chars,
                              snapshot_ttl_seconds=0.0))


class _CustomProbes:
    """Register custom probes/scenario and always unregister them."""

    def __init__(self, count=5, payload_chars=300):
        self.ids = [f"media.sysprobe_{i}" for i in range(count)]
        self.scenario = "media.sysprobe_scenario"
        self.payload = "x" * payload_chars
        self.calls: list[str] = []

    def __enter__(self):
        for index, probe_id in enumerate(self.ids):
            def handler(ctx, _index=index):
                self.calls.append(str(_index))
                return rp.ProbeObservation(
                    status=eb.STATUS_OK,
                    facts={"payload": self.payload, "index": _index},
                    source_id=f"probe:sysprobe:{_index}", owner="test",
                    coverage=eb.coverage(("x",), complete=True))
            rp.register_probe(rp.ProbeSpec(
                probe_id, "media", f"Probe {index}", "test probe",
                rp.READ_SCOPE_INSTANCE, handler=handler), replace=True)
        rp.register_probe(rp.ProbeSpec(
            self.scenario, "media", "Scenario", "test scenario",
            rp.READ_SCOPE_INSTANCE, scenario=True,
            children=tuple(self.ids)), replace=True)
        return self

    def __exit__(self, *exc):
        rp.unregister_probe(self.scenario)
        for probe_id in self.ids:
            rp.unregister_probe(probe_id)
        return False


# ── schema / catalog / executor / ACL alignment ───────────────────────────

class TestSchemaCatalogAlignment:
    def test_scope_and_area_come_from_single_registry(self):
        params = tool_schemas.TOOL_INSPECT_RUNTIME["function"]["parameters"]
        props = params["properties"]
        assert tuple(props["area"]["enum"]) == tuple(rp.AREAS)
        assert tuple(props["scope"]["enum"]) == tuple(rp.REQUEST_SCOPES)
        assert "repo" in props["scope"]["enum"]
        assert params["additionalProperties"] is False

        catalog = rp.probe_catalog(deps=rp.ProbeDeps())
        assert catalog["scope_values"] == list(rp.REQUEST_SCOPES)
        assert catalog["areas"] == list(rp.AREAS)
        for entry in catalog["probes"]:
            assert entry["read_scope"] in entry["request_scopes"]
            assert entry["read_scope"] in props["scope"]["enum"]
            assert set(entry["request_scopes"]) <= set(rp.REQUEST_SCOPES)
            if entry["read_scope"] == rp.READ_SCOPE_CURRENT_CHAT:
                assert entry["request_scopes"] == [rp.READ_SCOPE_CURRENT_CHAT]

    def test_flattened_arguments_match_registered_probe_schemas(self):
        params = tool_schemas.TOOL_INSPECT_RUNTIME["function"]["parameters"]
        props = params["properties"]
        control = {"area", "probe", "scope", "time_window", "cursor",
                   "arguments"}
        expected = set()
        for spec in rp.list_probes():
            expected.update((spec.args or {}).keys())
        expected -= control
        # Flat time aliases accepted by executor alongside time_window.
        expected.update({"since", "until", "last_seconds"})
        assert expected <= set(props)
        for forbidden in rp.DENIED_ARGUMENT_KEYS:
            assert forbidden not in props, forbidden
        # Nested arguments remain the typed source of truth.
        assert "arguments" in props
        assert props["time_window"]["additionalProperties"] is False

    def test_read_source_code_self_research_fields_preserved(self):
        params = tool_schemas.TOOL_READ_SOURCE_CODE["function"]["parameters"]
        props = params["properties"]
        assert params["required"] == ["operation"]
        assert params["additionalProperties"] is False
        for name in ("operation", "target", "query", "search_terms", "repo",
                     "path", "ref", "url", "line_start", "line_end",
                     "symbol", "follow", "language", "cursor"):
            assert name in props, name
        assert props["target"]["enum"] == ["self", "external"]

    def test_capability_maps_and_checkup_tool_set_agree(self):
        assert caps.CAPABILITY_TOOLS["source_code"] == ("read_source_code",)
        assert caps.CAPABILITY_TOOLS["deep_diagnostics"] == (
            "inspect_runtime",)
        assert diag.TOOL_CAPABILITIES["read_source_code"] == "source_code"
        assert diag.TOOL_CAPABILITIES["inspect_runtime"] == "deep_diagnostics"
        assert diag.TOOL_CAPABILITIES["get_bot_health"] == "bot_server_state"
        assert "read_source_code" in diag.CAPABILITY_MAP["source_code"].tool_names
        assert "inspect_runtime" in diag.CAPABILITY_MAP[
            "deep_diagnostics"].tool_names

    def test_diagnostic_research_model_fields_preserved(self):
        decision = l1.normalize_diagnostic_research({
            "needed": True, "target": "external",
            "sources": ["source_code"],
            "query": "find mechanism", "search_terms": ["alpha_beta"],
            "repo": "acme/project", "path": "src/main.py",
            "ref": "feature/x", "url": "https://github.com/acme/project",
        })
        assert decision is not None
        assert decision.query == "find mechanism"
        assert decision.search_terms == ("alpha_beta",)
        assert decision.repo == "acme/project"
        assert decision.path == "src/main.py"
        assert decision.ref == "feature/x"
        assert decision.url == "https://github.com/acme/project"

    def test_checkup_prompts_are_not_rewritten(self):
        assert hashlib.sha256(
            CHECKUP_SYSTEM_PROMPT.encode("utf-8")).hexdigest() == (
            "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052")
        # PROMPT-LIBRARY-INHERITANCE-CHECKUP-01 (approved) aligned the hidden
        # diagnostic addendum to defer final answer form to the active prompt;
        # the owner/factory CHECKUP_SYSTEM_PROMPT bytes above stay unchanged.
        assert hashlib.sha256(
            CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM.encode("utf-8")).hexdigest() == (
            "0b8944a8a3d25735df30220b381f6872b47a9a99c90cf1029462596ee96182eb")


class TestScopeAndPermissionAlignment:
    @pytest.mark.asyncio
    async def test_public_probe_accepts_catalog_scopes_including_repo(self):
        router = _router(_collector())
        ctx = _ctx()
        out = await router.dispatch(
            "inspect_runtime",
            {"probe": "deploy.identity", "scope": "repo"}, ctx)
        payload = json.loads(out)
        assert payload["reason_code"] not in ("invalid_scope",
                                              "scope_mismatch")
        assert payload["status"] != "permission_denied"
        out = await router.dispatch(
            "inspect_runtime", {"probe": "process.self", "scope": "host"},
            _ctx())
        payload = json.loads(out)
        assert payload["reason_code"] not in ("invalid_scope",
                                              "scope_mismatch")
        assert payload["status"] != "permission_denied"

    @pytest.mark.asyncio
    async def test_chat_scoped_probe_still_refuses_other_scopes(self):
        called: list[str] = []

        def handler(ctx):
            called.append("ran")
            return rp.ProbeObservation(
                status=eb.STATUS_OK, facts={"secret_marker": "CHAT-ONLY"},
                source_id="probe:media.chatguard", owner="test",
                coverage=eb.coverage(("chat",), complete=True))

        probe_id = "media.chatguard"
        rp.register_probe(rp.ProbeSpec(
            probe_id, "media", "Chat probe", "chat scoped",
            rp.READ_SCOPE_CURRENT_CHAT, handler=handler), replace=True)
        try:
            router = _router(_collector())
            for scope in ("instance", "host", "repo"):
                ctx = _ctx()
                out = await router.dispatch(
                    "inspect_runtime",
                    {"probe": probe_id, "scope": scope}, ctx)
                payload = json.loads(out)
                assert payload["status"] == "permission_denied", scope
                assert payload["reason_code"] == "scope_mismatch", scope
                assert "CHAT-ONLY" not in out
                signal = tool_result.take_signal(ctx)
                assert signal and signal.get("status") == "denied"
            ctx = _ctx()
            out = await router.dispatch(
                "inspect_runtime",
                {"probe": probe_id, "scope": "other_chat"}, ctx)
            payload = json.loads(out)
            assert payload["status"] == "permission_denied"
            assert payload["reason_code"] == "invalid_scope"
            assert called == []
        finally:
            rp.unregister_probe(probe_id)

    @pytest.mark.asyncio
    async def test_policy_denial_still_precedes_execution_and_catalog(self,
                                                                     monkeypatch):
        async def _deny(*_args, **_kwargs):
            return MagicMock(
                allowed=False, reason_code="denied_by_class_default",
                message_ru="нет прав", effect="deny",
                capability="deep_diagnostics", role="member",
                matrix_role="user", data_class="CHAT_SCOPED",
                source="class_default")

        monkeypatch.setattr(diag, "check_tool_call", _deny)
        collector = MagicMock()
        collector.collect = AsyncMock(side_effect=AssertionError("executed"))
        router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                     diagnostics=collector))
        ctx = _ctx(user_id=5)
        out = await router.dispatch(
            "inspect_runtime",
            {"probe": "deploy.identity", "scope": "repo"}, ctx)
        assert out.startswith("ОШИБКА inspect_runtime")
        assert "denied_by_class_default" in out
        assert collector.collect.await_count == 0
        out = await router.dispatch("inspect_runtime", {}, _ctx(user_id=5))
        assert out.startswith("ОШИБКА inspect_runtime")
        assert collector.collect.await_count == 0


# ── output-budget continuation (probe page + catalog) ─────────────────────

class TestBudgetedContinuation:
    @pytest.mark.asyncio
    async def test_probe_page_overflow_returns_usable_partial_and_cursor(self):
        with _CustomProbes(count=5) as custom:
            collector = _collector(max_output_chars=1400)
            router = _router(collector)
            ctx = _ctx()
            seen: list[str] = []
            pages = 0
            cursor = ""
            first = None
            while True:
                args = {"area": "media", "probe": custom.scenario,
                        "scope": "instance"}
                if cursor:
                    args["cursor"] = cursor
                out = await router.dispatch("inspect_runtime", args, ctx)
                payload = json.loads(out)
                pages += 1
                assert len(out) <= 1400, (pages, len(out))
                if first is None:
                    first = payload
                    assert payload["sources"], "overflow returned empty page"
                    assert payload.get("next_cursor", "").startswith("d3.")
                    assert payload["truncated"] is True
                    assert payload["page"]["next_offset"] > 0
                    signal = tool_result.take_signal(ctx)
                    assert signal and signal.get("partial") is True
                seen.extend(str(src.get("source_id"))
                            for src in payload.get("sources") or ())
                cursor = str(payload.get("next_cursor") or "")
                if not cursor:
                    break
            assert pages >= 2
            assert len(seen) == len(set(seen)) == 5
            assert set(seen) == {f"probe:sysprobe:{i}" for i in range(5)}

    @pytest.mark.asyncio
    async def test_catalog_overflow_pages_without_losing_probes(
            self, monkeypatch):
        monkeypatch.setenv("SELF_DIAG_PROBE_MAX_OUTPUT_CHARS", "800")
        limits = rp.ProbeLimits.from_env()
        assert limits.max_output_chars == 800
        collector = dc.DiagnosticCollector(deps=rp.ProbeDeps(), limits=limits)
        router = _router(collector)
        cursor = ""
        seen: list[str] = []
        pages = 0
        final_payload = None
        final_signal = None
        while True:
            ctx = _ctx()
            args = {"cursor": cursor} if cursor else {}
            out = await router.dispatch("inspect_runtime", args, ctx)
            payload = json.loads(out)
            pages += 1
            assert len(out) <= 800, (pages, len(out))
            assert payload["schema"] == "self-diag-01/d3-catalog-v1"
            assert payload["scope_values"] == list(rp.REQUEST_SCOPES)
            assert payload.get("probes"), "catalog page lost all probes"
            signal = tool_result.take_signal(ctx)
            cursor = str(payload.get("next_cursor") or "")
            if cursor:
                assert payload.get("truncated") is True
                assert cursor.startswith("d3.")
                assert signal and signal.get("partial") is True
            else:
                final_payload = payload
                final_signal = signal
                assert "truncated" not in payload or payload["truncated"] is False
                assert "next_cursor" not in payload
                assert signal is not None and signal.get("partial") is False
            seen.extend(str(item.get("probe"))
                        for item in payload.get("probes") or ())
            if not cursor:
                break
        assert pages >= 2
        expected = {spec.probe_id for spec in rp.list_probes()}
        assert len(seen) == len(set(seen))
        assert set(seen) == expected
        assert final_payload is not None
        assert final_payload["page"]["total_probes"] == len(expected)
        assert final_payload["page"]["next_offset"] == len(expected)
        assert final_signal and final_signal.get("partial") is False

    @pytest.mark.asyncio
    async def test_catalog_consumption_yields_complete_checkup_research(
            self, monkeypatch):
        async def _allow(*_args, **_kwargs):
            return _ok_signal()

        monkeypatch.setattr(diag, "check_tool_call", _allow)
        collector = _collector(max_output_chars=800)
        router = ToolRouter(ToolDeps(
            search=None, memory=None, aliases=None, diagnostics=collector))

        class _CatalogLLM:
            def __init__(self):
                self.calls = 0
                self.tool_payloads: list[dict] = []
                self.cursors: list[str] = []

            async def generate_chat(self, messages, tools=None, **kwargs):
                self.calls += 1
                for message in messages:
                    if message.get("role") != "tool":
                        continue
                    try:
                        data = json.loads(str(message.get("content") or ""))
                    except Exception:
                        continue
                    if isinstance(data, dict) and "probes" in data:
                        self.tool_payloads.append(data)
                content = str(messages[-1].get("content") or "")
                tool_msgs = [m for m in messages
                             if m.get("role") == "tool"]
                if "<research_continuation>" in content:
                    match = re.search(r"d3\.[A-Za-z0-9_.-]+", content)
                    token = match.group(0) if match else ""
                    self.cursors.append(token)
                    return LLMChatResult(
                        content=None, tool_calls=[LLMToolCall(
                            id=f"c{self.calls}", name="inspect_runtime",
                            arguments=json.dumps({"cursor": token}))],
                        finish_reason="tool_calls")
                if not tool_msgs:
                    return LLMChatResult(
                        content=None, tool_calls=[LLMToolCall(
                            id="c1", name="inspect_runtime",
                            arguments=json.dumps({}))],
                        finish_reason="tool_calls")
                return LLMChatResult(content="Каталог получен.",
                                     tool_calls=None,
                                     finish_reason="stop")

            async def generate(self, messages, **kwargs):
                raise AssertionError("plain generate not expected")

        llm = _CatalogLLM()
        schemas = caps.schemas_for_names(
            ["inspect_runtime"], tool_schemas.active_tools(False, False))
        telemetry: dict = {}
        report = await CheckupService(llm).checkup(
            "logs clean", used_fallback=False, telemetry=telemetry,
            tool_runtime={
                "router": router, "ctx": _ctx(), "schemas": schemas,
                "correlation_id": "checkup:catalog"},
            research_requested=True)
        expected = {spec.probe_id for spec in rp.list_probes()}
        delivered: list[str] = []
        for payload in llm.tool_payloads:
            delivered.extend(str(item.get("probe"))
                             for item in payload.get("probes") or ())
        assert set(delivered) == expected
        assert telemetry["research_status"] == "complete"
        assert telemetry["research_unresolved"] == 0
        assert telemetry["research_continuation_available"] is False
        assert telemetry["research_calls"] >= len(expected)
        assert "частичный результат" not in report
        # The final page has no continuation signal; research gaps must be
        # cleared once all pages were consumed.
        assert telemetry["research_status"] == RESEARCH_COMPLETE

    @pytest.mark.asyncio
    async def test_catalog_fit_fallback_stays_bounded(self):
        """Even when catalog metadata + a minimal probe variant is tight,
        the response stays bounded and keeps a probe + continuation cursor."""
        page = {
            "schema": "self-diag-01/d3-catalog-v1",
            "areas": list(rp.AREAS),
            "scope_values": list(rp.REQUEST_SCOPES),
            "probes": [{"probe": "incidents.investigate_incident",
                        "area": "incidents", "title": "t" * 400,
                        "read_scope": "current_chat",
                        "request_scopes": ["current_chat"],
                        "arguments": {"limit": {"type": "integer"}}}],
            "page": {"offset": 0, "next_offset": 1, "total_probes": 2},
            "truncated": True,
            "next_cursor": "d3." + "x" * 140 + ".0123456789abcdef",
        }
        fitted = ToolRouter._fit_catalog_page(page, 800)
        text = json.dumps(fitted, ensure_ascii=False)
        assert len(text) <= 800
        assert fitted["probes"]
        assert fitted.get("next_cursor", "").startswith("d3.")
        assert fitted["page"]["next_offset"] == 1

    @pytest.mark.asyncio
    async def test_oversized_bundle_keeps_partial_source_and_next_offset(self):
        sources = [
            eb.SourceEvidence(
                kind="logs", status=eb.STATUS_OK,
                observed_at="2026-11-13T00:00:00+00:00",
                source_id=f"probe:{i}", owner="collector", scope="instance",
                latency_ms=1, coverage=eb.coverage((), complete=True),
                configured=True, probe_succeeded=True,
                facts={"payload": "x" * 300, "i": i},
                redaction=eb.redaction(0, ()))
            for i in range(400)
        ]
        bundle = eb.build_bundle(
            request_id="req", chat_scope="current_chat",
            scope="current_chat", sources=sources, claims=[],
            access={}, observed_at="2026-11-13T00:00:00+00:00",
            latency_ms=1, runtime={})
        page, next_offset = eb.render_page(bundle, max_chars=1500)
        assert len(json.dumps(page, ensure_ascii=False)) <= 1500
        assert page["sources"], "bundle page must keep a usable partial source"
        assert page["page"]["next_offset"] == next_offset > 0
        assert page["truncated"] is True
        page2, next2 = eb.render_page(bundle, max_chars=1500,
                                      offset=next_offset)
        assert page2["sources"]
        assert {s["source_id"] for s in page["sources"]}.isdisjoint(
            {s["source_id"] for s in page2["sources"]})
        assert next2 > next_offset

    @pytest.mark.asyncio
    async def test_custom_collector_oversized_page_is_compacted_not_emptied(self):
        huge_page = {
            "schema": "self-diag-01/d3-bundle-v1", "status": "ok",
            "probe": "deploy.identity", "observed_at": "t",
            "sources": [{
                "kind": "deploy", "status": "ok", "source_id": "deploy:identity",
                "facts": {"blob": "x" * 4000},
            }],
            "claims": [], "not_checked": [], "truncated": True,
            "next_cursor": "d3.token.next",
            "page": {"offset": 0, "next_offset": 1, "total_sources": 5},
            "coverage": {"state": "partial"},
        }

        class _Oversized:
            limits = type("L", (), {"max_output_chars": 1200})()

            async def collect(self, request):
                return None, copy.deepcopy(huge_page)

        router = _router(_Oversized())
        out = await router.dispatch(
            "inspect_runtime",
            {"probe": "deploy.identity", "scope": "repo"}, _ctx())
        assert len(out) <= 1200
        payload = json.loads(out)
        assert payload.get("next_cursor") == "d3.token.next"
        assert payload.get("page", {}).get("next_offset") == 1
        assert payload["sources"], "compacted page must keep source metadata"
        assert "facts" not in payload["sources"][0]
        assert payload["truncated"] is True


class TestInvestigationContinuation:
    @pytest.mark.asyncio
    async def test_checkup_loop_follows_cursor_continuation_to_completion(
            self, monkeypatch):
        async def _allow(*_args, **_kwargs):
            return _ok_signal()

        monkeypatch.setattr(diag, "check_tool_call", _allow)
        with _CustomProbes(count=5) as custom:
            collector = _collector(max_output_chars=1200)
            router = ToolRouter(ToolDeps(
                search=None, memory=None, aliases=None,
                diagnostics=collector))

            class _LLM:
                def __init__(self):
                    self.calls = 0
                    self.tokens: list[str] = []

                async def generate_chat(self, messages, tools=None, **kwargs):
                    self.calls += 1
                    content = str(messages[-1].get("content") or "")
                    tool_msgs = [m for m in messages
                                 if m.get("role") == "tool"]
                    if "<research_continuation>" in content:
                        match = re.search(r"d3\.[A-Za-z0-9_.-]+", content)
                        token = match.group(0) if match else ""
                        self.tokens.append(token)
                        return LLMChatResult(
                            content=None, tool_calls=[LLMToolCall(
                                id=f"c{self.calls}", name="inspect_runtime",
                                arguments=json.dumps({
                                    "area": "media",
                                    "probe": custom.scenario,
                                    "scope": "instance",
                                    "cursor": token}))],
                            finish_reason="tool_calls")
                    if not tool_msgs:
                        return LLMChatResult(
                            content=None, tool_calls=[LLMToolCall(
                                id="c1", name="inspect_runtime",
                                arguments=json.dumps({
                                    "area": "media",
                                    "probe": custom.scenario,
                                    "scope": "instance"}))],
                            finish_reason="tool_calls")
                    return LLMChatResult(content="Готово.",
                                         tool_calls=None,
                                         finish_reason="stop")

                async def generate(self, messages, **kwargs):
                    raise AssertionError("plain generate not expected")

            schemas = caps.schemas_for_names(
                ["inspect_runtime"], tool_schemas.active_tools(False, False))
            llm = _LLM()
            result = await chat_with_tools(
                llm,
                [{"role": "system", "content": "s"},
                 {"role": "user", "content": "u"}],
                tools=schemas, router=router, ctx=_ctx(),
                chat_id=CHAT_ID, module="checkup",
                correlation_id="checkup:sys", ensure_research_completion=True)
            assert str(result) == "Готово."
            assert result.continuation_offers >= 1
            assert result.research_state["status"] == RESEARCH_COMPLETE
            assert llm.tokens and all(len(tok) > 64 for tok in llm.tokens)
            assert len({tok for tok in llm.tokens}) >= 1
            # All sources from every page reached the model envelope.
            seen: list[str] = []
            for row in result.tool_results:
                data = row.get("data") if isinstance(row, dict) else {}
                for src in (data or {}).get("sources") or ():
                    if isinstance(src, dict) and src.get("source_id"):
                        seen.append(str(src["source_id"]))
            assert set(seen) == {f"probe:sysprobe:{i}" for i in range(5)}
            assert len(result.tool_results) >= 2
