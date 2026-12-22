"""SHOP-UNIVERSAL-AGENCY-01 — universal Action Router capability contract.

Deterministic tests for the universal capability registry, composition handoff,
safe source reads, media download→send, recognition→analysis, parameter/module
canonical contracts, honest partial/unavailable behaviour and absence of
artificial limits. External boundaries (HTTP/Telegram/factcheck transport) are
faked; real capability declarations, ToolRouter handlers, tool loop, direct
execution, capability registry and policy are exercised.
"""
from __future__ import annotations

import json
import os
import subprocess
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from services import (
    action_policy,
    action_runtime as ar,
    capability_catalog as catalog,
    capability_registry as caps,
    direct_capabilities as direct,
    direct_execution,
    direct_l1,
    hot_config as hot,
    managed_directives,
    mca_gates,
    mca_vision,
    source_reader as sr,
    summary_aliases,
    tool_result,
    tool_schemas,
)
from services import deploy_identity as di
from services.llm_client import LLMChatResult, LLMToolCall
from services.safe_fetch import SafeFetchError, SafeFetchResponse
from services.tool_loop import chat_with_tools
from services.tool_router import ToolContext, ToolDeps, ToolRouter

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 1
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082")
NEW_TOOLS = (
    "send_message", "send_media", "fetch_media", "resolve_participants",
    "get_parameters", "set_parameter", "get_behavior_modules",
    "set_behavior_module", "get_chat_analytics", "summarize_chat",
    "shop_service_request",
)


class _GateCache:
    """Minimal hot-config double for per-chat feature gates in tests."""

    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def get_chat_params(self, chat_id):
        return {}


def _enable_download(monkeypatch, enabled=True):
    monkeypatch.setattr(hot, "_cache", _GateCache({
        "flags.download_enabled": bool(enabled),
        "flags.summary_enabled": True,
    }))


@pytest.fixture(autouse=True)
def _clean_capability_caches():
    caps.reset_cache()
    yield
    caps.reset_cache()


class _Text:
    @staticmethod
    def answer(text="готово"):
        return LLMChatResult(content=text, tool_calls=None,
                             finish_reason="stop")


class _FinalLLM:
    def __init__(self, text="готово"):
        self.text = text
        self.messages: list = []

    async def generate_chat(self, messages, **kwargs):
        self.messages.append(messages)
        return _Text.answer(self.text)

    async def generate(self, messages, **kwargs):
        return "plain"


class _FakeBot:
    def __init__(self, *, fail_media=False):
        self.sent_text: list = []
        self.sent_media: list = []
        self.media_attempts = 0
        self.fail_media = fail_media
        self._next_id = 500

    async def send_message(self, chat_id, text, **kwargs):
        self.sent_text.append((chat_id, text, kwargs))
        self._next_id += 1
        return types.SimpleNamespace(message_id=self._next_id)

    async def send_photo(self, chat_id, photo, **kwargs):
        self.media_attempts += 1
        if self.fail_media:
            raise RuntimeError("telegram send failure")
        if hasattr(photo, "path"):
            data = Path(photo.path).read_bytes()
        else:
            data = bytes(getattr(photo, "data", b""))
        self.sent_media.append((chat_id, data, kwargs))
        self._next_id += 1
        return types.SimpleNamespace(message_id=self._next_id)


class _FakeFetcher:
    def __init__(self, payload=PNG, *, error=None, calls=None):
        self.payload = payload
        self.error = error
        self.calls = calls if calls is not None else []

    async def fetch(self, url, **kwargs):
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        return SafeFetchResponse(200, {"content-type": "image/png"},
                                 self.payload, url)

    async def stream_to_file(self, url, dest_path, **kwargs):
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        Path(dest_path).write_bytes(self.payload)
        return len(self.payload)


def _router(bot=None, *, db=None, source_reader=None, downloader=None):
    return ToolRouter(ToolDeps(
        search=MagicMock(), memory=MagicMock(), db=db,
        source_reader=source_reader, downloader=downloader))


def _ctx(*, bot=None, query="q", chat_id=CHAT, user_id=USER, run_id="run"):
    return ToolContext(chat_id, query, bot=bot, user_id=user_id,
                       run_id=run_id)


def _tool_schema_names():
    return [t["function"]["name"] for t in tool_schemas.TOOL_CALLING_TOOLS]


# ── 1. canonical capability declarations and metadata ──────────────────────

@pytest.mark.asyncio
async def test_builtin_universal_capabilities_declared_and_exposed(monkeypatch):
    _enable_download(monkeypatch, True)
    names = _tool_schema_names()
    for tool in NEW_TOOLS:
        assert tool in names
        decl = catalog.declaration_for_tool(tool)
        assert decl is not None
        assert tool in [t["function"]["name"]
                        for t in tool_schemas.active_tools()]
        classification = action_policy.classify_tool(tool)
        assert classification.known is True
        assert classification.auth_class in caps.AUTH_CLASSES
        assert classification.auth_class not in action_policy.GRANT_AUTH_CLASSES
        assert direct.capability_for_tool(tool) == decl.capability_id
        assert tool in direct.CAPABILITY_TOOLS[decl.capability_id]
        assert decl.capability_id in direct.CAPABILITY_LABELS
        assert decl.schema_properties  # inputs are derived from schema
        state = await caps.resolve(decl.capability_id, CHAT, use_cache=False)
        assert state.status == caps.STATUS_READY
        assert state.tool_name == tool
        meta = caps.CAPABILITY_METADATA[decl.capability_id]
        assert meta["auth_class"] == decl.auth_class
        assert meta["effect"] == decl.effect
        assert meta["idempotent"] is decl.idempotent
        assert meta["retryable"] is decl.retryable
        assert meta["output_types"]
        assert tool_result.category_for(tool) == decl.category
        assert tool_result.is_idempotent(tool) is decl.idempotent
    # Declared capabilities are server-side classified; no hardcoded allowlist
    # of parameter names was added to Action Router.
    assert tool_result.is_idempotent("send_message") is False
    assert tool_result.is_idempotent("send_media") is False
    assert tool_result.is_idempotent("fetch_media") is True
    assert catalog.declaration_for("parameters_read").declared_inputs == (
        "keys", "category", "group", "query")
    assert managed_directives.is_safe_loop_tool("send_message") is True
    assert managed_directives.is_safe_loop_tool("read_source_code") is True
    assert managed_directives.is_safe_loop_tool("prompt_readback") is False


@pytest.mark.asyncio
async def test_new_capability_auto_registers_through_one_declaration():
    calls = []

    async def handler(router, arguments, ctx):
        calls.append(dict(arguments))
        return json.dumps({"status": "ok", "text": "auto:" +
                           str(arguments.get("q", ""))}, ensure_ascii=False)

    schema = {
        "type": "function",
        "function": {
            "name": "auto_probe_tool",
            "description": "Temporary auto-registration probe.",
            "parameters": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"], "additionalProperties": False,
            },
        },
    }
    decl = catalog.CapabilityDeclaration(
        capability_id="auto_probe_cap", tool_name="auto_probe_tool",
        title="Auto probe", label="авто-проба", schema=schema,
        auth_class="external_read", effect="read",
        output_types=("text", "evidence"), idempotent=True, retryable=True,
        category="external_read", handler=handler)
    catalog.register_capability(decl)
    try:
        assert "auto_probe_tool" in _tool_schema_names()
        assert "auto_probe_tool" in [
            t["function"]["name"] for t in tool_schemas.active_tools()]
        assert direct.CAPABILITY_TOOLS["auto_probe_cap"] == (
            "auto_probe_tool",)
        assert direct.capability_for_tool("auto_probe_tool") == \
            "auto_probe_cap"
        assert direct.CAPABILITY_LABELS["auto_probe_cap"] == "авто-проба"
        state = await caps.resolve("auto_probe_cap", CHAT, use_cache=False)
        assert state.status == caps.STATUS_READY
        assert state.tool_name == "auto_probe_tool"
        assert state.inputs == ("q",)
        assert caps.CAPABILITY_METADATA["auto_probe_cap"]["auth_class"] == \
            "external_read"
        assert action_policy.classify_tool("auto_probe_tool").known is True
        assert action_policy.schema_properties("auto_probe_tool") == \
            frozenset({"q"})
        assert tool_result.category_for("auto_probe_tool") == "external_read"
        assert catalog.get_handler("auto_probe_tool") is handler
        router = _router()
        ctx = _ctx()
        out = await router.dispatch("auto_probe_tool", {"q": "hello"}, ctx)
        assert "auto:hello" in out
        assert calls == [{"q": "hello"}]
        assert action_policy.decide(ctx, "auto_probe_tool",
                                    {"q": "hello"}).allowed is True
    finally:
        catalog.unregister_capability("auto_probe_cap")
    assert "auto_probe_tool" not in _tool_schema_names()
    assert "auto_probe_cap" not in direct.CAPABILITY_TOOLS
    assert "auto_probe_cap" not in caps.CAPABILITY_METADATA
    assert action_policy.classify_tool("auto_probe_tool").known is False
    assert action_policy.schema_properties("auto_probe_tool") == frozenset()
    assert (await caps.resolve("auto_probe_cap", CHAT, use_cache=False)
            ).status == caps.STATUS_UNKNOWN


# ── 2. composition A→B / result handoff ────────────────────────────────────

@pytest.mark.asyncio
async def test_download_to_send_artifact_handoff(monkeypatch, tmp_path):
    _enable_download(monkeypatch, True)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    fetcher = _FakeFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot()
    router = _router(bot=bot)
    ctx = _ctx(bot=bot)
    schemas = [t for t in tool_schemas.active_tools()
               if t["function"]["name"] in ("fetch_media", "send_media")]
    plan = [
        {"step_id": "download", "tool": "fetch_media",
         "arguments": {"url": "https://example.com/pic.png"}},
        {"step_id": "send", "tool": "send_media", "arguments": {},
         "bind": {"media": {"from_step": "download",
                            "output": "artifact"}}},
    ]
    out = await chat_with_tools(_FinalLLM("готово"), [
        {"role": "user", "content": "скачай и отправь"}],
        tools=schemas, router=router, ctx=ctx, tool_plan=plan)
    assert str(out) == "готово"
    assert [(r["tool"], r["status"]) for r in ctx.tool_results] == [
        ("fetch_media", "ok"), ("send_media", "ok")]
    assert len(fetcher.calls) == 1
    assert len(bot.sent_media) == 1
    sent_chat, sent_bytes, _kw = bot.sent_media[0]
    assert sent_chat == CHAT and sent_bytes == PNG
    artifacts = list((tmp_path / "artifacts" / "media_artifacts").glob(
        "med_*@*"))
    assert artifacts and artifacts[0].read_bytes() == PNG
    assert ctx.action_delivery_receipt["tg_message_id"]


@pytest.mark.asyncio
async def test_simple_tools_bind_handoff_uses_real_router(monkeypatch,
                                                          tmp_path):
    _enable_download(monkeypatch, True)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    fetcher = _FakeFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot()
    router = _router(bot=bot)
    ctx = _ctx(bot=bot, run_id="simple-run")
    steps = [
        {"step_id": "a", "tool": "fetch_media",
         "arguments": {"url": "https://example.com/pic.png"},
         "depends_on": [], "failure_policy": "required"},
        {"step_id": "b", "tool": "send_media", "arguments": {},
         "bind": {"media": {"from_step": "a", "output": "artifact"}},
         "depends_on": [], "failure_policy": "required"},
    ]
    monkeypatch.setattr(direct_execution, "derive_simple_steps",
                        lambda *a, **k: (steps, []))
    raw = await direct_execution.run_simple_tools(
        plan=direct_l1.L1Plan(), router=router, ctx=ctx, query="q",
        chat_id=CHAT, correlation_id="simple-run", announced=())
    assert raw is not None
    assert [(r["tool"], r["status"]) for r in raw.tool_results] == [
        ("fetch_media", "ok"), ("send_media", "ok")]
    assert len(bot.sent_media) == 1 and bot.sent_media[0][1] == PNG


@pytest.mark.asyncio
async def test_recognition_to_factcheck_analysis_handoff(monkeypatch):
    async def fake_recognize(db, **kwargs):
        return {
            "status": "ready",
            "visual_description": "На изображении надпись: Земля плоская",
            "ocr_blocks": [{"text": "Земля плоская"}],
            "asset_id": "asset-rec-1",
            "uncertainty": [],
        }

    captured = {}

    class FakeFactCheckService:
        def __init__(self, *args, **kwargs):
            pass

        async def check_claim_envelope(self, envelope, **kwargs):
            captured["claim"] = envelope.claim_text
            return types.SimpleNamespace(
                verdict=types.SimpleNamespace(
                    reason="ok", factual_verdict="refuted",
                    temporal_status="actual", evaluated_period="2026",
                    assessment_mode="contextual", as_of="2026-12-14",
                    uncertainty=[]),
                verdict_text="Опровергнуто",
                evidence_rows=[])

    async def fake_build_envelope(db, ref):
        return types.SimpleNamespace(
            claim_text=ref.claim_text, attribution={},
            origin_display_name="", date_source="claim",
            original_published_at=None, repost_received_at=None), None

    async def fake_record(db, run, scope=""):
        return "fact-run-1"

    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)
    monkeypatch.setattr(mca_gates, "vision_tool_enabled", lambda: True)
    monkeypatch.setattr(mca_vision, "recognize_target", fake_recognize)
    monkeypatch.setattr(mca_gates, "temporal_factcheck_enabled",
                        lambda: True)
    monkeypatch.setattr(mca_gates, "temporal_factcheck_tool_enabled",
                        lambda: True)
    from config.settings import settings
    monkeypatch.setattr(type(settings), "TEMPORAL_TOOL_ENABLED", True)
    from services import temporal_factcheck as tf
    from services import factcheck_service as fcs
    from services import factcheck_orchestrator as fco
    monkeypatch.setattr(tf, "build_envelope", fake_build_envelope)
    monkeypatch.setattr(tf, "record_temporal_run", fake_record)
    monkeypatch.setattr(tf, "stage_event",
                        lambda *a, **k: None)
    monkeypatch.setattr(fcs, "FactCheckService", FakeFactCheckService)
    monkeypatch.setattr(fco, "pipeline_v2_enabled", lambda: False)
    router = _router(db=object())
    ctx = _ctx(run_id="recognition-analysis")
    schemas = [t for t in tool_schemas.active_tools()
               if t["function"]["name"] in ("recognize_image", "fact_check")]
    plan = [
        {"step_id": "vision", "tool": "recognize_image",
         "arguments": {"target": {"chat_id": CHAT, "message_id": 10}}},
        {"step_id": "analysis", "tool": "fact_check", "arguments": {},
         "bind": {"claim": {"from_step": "vision", "output": "text"}}},
    ]
    out = await chat_with_tools(_FinalLLM("проверено"), [
        {"role": "user", "content": "распознай и проверь"}],
        tools=schemas, router=router, ctx=ctx, tool_plan=plan)
    assert str(out) == "проверено"
    assert [(r["tool"], r["status"]) for r in ctx.tool_results] == [
        ("recognize_image", "ok"), ("fact_check", "ok")]
    assert "Земля плоская" in captured["claim"]
    assert ctx.tool_results[1]["data"]["factual_verdict"] == "refuted"
    assert ctx.tool_results[1]["data"]["claim"]


# ── 3. partial failure, no duplicate effects, honest partial ───────────────

@pytest.mark.asyncio
async def test_partial_failure_does_not_duplicate_effect_or_claim_success(
        monkeypatch, tmp_path):
    _enable_download(monkeypatch, True)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    fetcher = _FakeFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    bot = _FakeBot(fail_media=True)
    router = _router(bot=bot)
    ctx = _ctx(bot=bot)
    schemas = [t for t in tool_schemas.active_tools()
               if t["function"]["name"] in ("fetch_media", "send_media")]
    plan = [
        {"step_id": "a", "tool": "fetch_media",
         "arguments": {"url": "https://example.com/pic.png"}},
        {"step_id": "b", "tool": "send_media", "arguments": {},
         "bind": {"media": {"from_step": "a", "output": "artifact"}}},
        {"step_id": "c", "tool": "send_media", "arguments": {},
         "bind": {"media": {"from_step": "a", "output": "artifact"}}},
    ]
    llm = _FinalLLM("частично")
    out = await chat_with_tools(llm, [{"role": "user", "content": "цепочка"}],
                                tools=schemas, router=router, ctx=ctx,
                                tool_plan=plan)
    assert str(out) == "частично"
    # The first external send fails; the identical retry is not executed a
    # second time (non-idempotent side effect guard).
    assert bot.media_attempts == 1
    assert len(fetcher.calls) == 1
    statuses = [(r["tool"], r["status"], bool(r["duplicate"]))
                for r in ctx.tool_results]
    assert statuses[0] == ("fetch_media", "ok", False)
    assert statuses[1] == ("send_media", "error", False)
    assert statuses[2][0] == "send_media" and statuses[2][2] is True
    # Downloaded artifact is preserved; the Writer sees the partial limitation
    # instead of a fabricated full success.
    assert list((tmp_path / "artifacts" / "media_artifacts").glob(
        "med_*@*"))
    rendered = json.dumps(llm.messages, ensure_ascii=False)
    assert "не выполнился" in rendered
    assert "send_media" in rendered


@pytest.mark.asyncio
async def test_partial_status_propagates_honestly_in_tool_loop_and_simple(
        monkeypatch):
    class PartialRouter:
        async def dispatch(self, name, arguments, ctx):
            return json.dumps({"status": "partial",
                               "text": "частичный результат",
                               "reason": "source_partial"})

    class CapturingLLM(_FinalLLM):
        async def generate_chat(self, messages, **kwargs):
            self.messages.append(messages)
            return _Text.answer("итог")

    llm = CapturingLLM()
    plan = [{"step_id": "p", "tool": "partial_probe",
             "arguments": {}, "failure_policy": "optional"}]
    out = await chat_with_tools(
        llm, [{"role": "user", "content": "проверь"}],
        tools=[{"type": "function", "function": {"name": "partial_probe"}}],
        router=PartialRouter(), ctx=_ctx(), tool_plan=plan)
    assert str(out) == "итог"
    assert out.tool_results[0]["partial"] is True
    assert out.research_state["status"] == "partial"
    assert "выполнен частично" in json.dumps(llm.messages,
                                              ensure_ascii=False)
    # Same honesty in the deterministic simple chain path.
    steps = [{"step_id": "simple_partial", "tool": "partial_probe",
              "arguments": {}, "depends_on": [],
              "failure_policy": "optional"}]
    monkeypatch.setattr(direct_execution, "derive_simple_steps",
                        lambda *a, **k: (steps, []))
    raw = await direct_execution.run_simple_tools(
        plan=direct_l1.L1Plan(), router=PartialRouter(), ctx=_ctx(),
        query="q", chat_id=CHAT, correlation_id="c", announced=())
    assert raw is not None
    assert raw.chain_meta["partial"] is True
    assert raw.reason == "partial"
    assert any("выполнен частично" in line
               for line in raw.chain_meta["limitations"])


@pytest.mark.asyncio
async def test_missing_or_unavailable_capability_never_fakes_success(
        monkeypatch, tmp_path):
    _enable_download(monkeypatch, True)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    bot = _FakeBot()
    router = _router(bot=bot)
    ctx = _ctx(bot=bot)
    no_bot = _ctx(bot=None)
    out = json.loads(await router.dispatch(
        "send_message", {"text": "привет"}, no_bot))
    assert out["status"] == "error" and out["reason"] == "unavailable"
    out = json.loads(await router.dispatch(
        "fetch_media", {}, ctx))
    assert out["status"] == "error" and out["reason"] == "no_source"
    out = json.loads(await router.dispatch(
        "send_media", {"media": "med_" + "0" * 32}, ctx))
    assert out["status"] == "error" and out["reason"] == \
        "artifact_unavailable"
    out = json.loads(await router.dispatch(
        "send_media", {}, ctx))
    assert out["status"] == "error" and out["reason"] == "no_source"
    fetcher = _FakeFetcher(error=SafeFetchError(
        "destination_blocked", "connect", "private address"))
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    out = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/x.png"}, ctx))
    assert out["status"] == "error" and out["reason"] == \
        "destination_blocked"
    assert bot.media_attempts == 0

    calls = []
    schema = {
        "type": "function",
        "function": {
            "name": "disabled_probe",
            "description": "disabled probe",
            "parameters": {"type": "object", "properties": {},
                           "required": [], "additionalProperties": False},
        },
    }

    async def handler(router, arguments, ctx):
        calls.append(1)
        return json.dumps({"status": "ok"})

    decl = catalog.CapabilityDeclaration(
        capability_id="disabled_probe_cap", tool_name="disabled_probe",
        schema=schema, title="Disabled", auth_class="external_read",
        effect="read", output_types=("text",), idempotent=True,
        retryable=True, category="external_read", handler=handler,
        enabled=lambda: False)
    catalog.register_capability(decl)
    try:
        assert "disabled_probe" not in [
            t["function"]["name"] for t in tool_schemas.active_tools()]
        state = await caps.resolve("disabled_probe_cap", CHAT,
                                   use_cache=False)
        assert state.status == caps.STATUS_DISABLED
        assert state.reason_code == "capability_disabled"
        blocked = await router.dispatch("disabled_probe", {}, _ctx())
        assert "capability_disabled" in blocked
        assert calls == []
    finally:
        catalog.unregister_capability("disabled_probe_cap")
    unknown = await router.dispatch("no_such_tool_xyz", {}, _ctx())
    assert unknown.startswith("ОШИБКА: неизвестный инструмент")


# ── 4. safe scoped source/docs reading ────────────────────────────────────

def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True, timeout=30)


@pytest.mark.asyncio
async def test_source_read_allowed_scope_and_forbidden_negatives(
        tmp_path, monkeypatch):
    repo = "Henry-Case-dev/adminbot"
    root = tmp_path / "app"
    (root / "services").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "config").mkdir()
    (root / "backups").mkdir()
    (root / "README.md").write_text("ALLOWED-README-MARKER\n",
                                    encoding="utf-8")
    (root / "docs" / "guide.md").write_text("ALLOWED-DOC-MARKER\n",
                                            encoding="utf-8")
    (root / ".env").write_text("SECRET_TOKEN=DO-NOT-LEAK\n", encoding="utf-8")
    (root / "local_database.db").write_text("DB-DO-NOT-LEAK\n",
                                            encoding="utf-8")
    (root / "deploy_commands.txt").write_text("SSH-DO-NOT-LEAK\n",
                                              encoding="utf-8")
    (root / "config" / "credentials.json").write_text(
        "CREDENTIAL-DO-NOT-LEAK\n", encoding="utf-8")
    (root / "services" / "secret_store.py").write_text(
        "SECRET-DO-NOT-LEAK\n", encoding="utf-8")
    (root / "backups" / "dump.txt").write_text("BACKUP-DO-NOT-LEAK\n",
                                               encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "Test")
    _git(root, "remote", "add", "origin",
         f"https://github.com/{repo}.git")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "test snapshot")
    identity = di.collect_identity(root)
    record = sr.resolve_local_source(
        runtime_root=root, configured_root="", repo_origin=repo,
        identity_reader=lambda _root: identity)
    provider = sr.LocalSnapshotProvider(
        root, repo_origin=repo, identity_reader=lambda _root: identity,
        source=record)

    class _StubGitHub:
        name = sr.PROVIDER_GITHUB
        uses_auth = False
        network_calls = 0

        async def search_repos(self, *a, **k):
            return []

        async def resolve_repo(self, *a, **k):
            return None

        async def resolve_commit(self, *a, **k):
            return None

        async def list_tree(self, *a, **k):
            return None

        async def read_file(self, *a, **k):
            return None

    reader = sr.SourceReader(provider=_StubGitHub(),
                             local_provider=provider, repo_origin=repo)
    monkeypatch.setattr(type(__import__("config.settings", fromlist=[
        "settings"]).settings), "SOURCE_READ_ENABLED", True)
    router = _router(source_reader=reader)
    ctx = _ctx(bot=None, query="посмотри документацию")
    allowed = json.loads(await router.dispatch(
        "read_source_code",
        {"operation": "read", "repo": repo, "path": "README.md",
         "follow": False}, ctx))
    assert allowed["status"] == "ok"
    assert "ALLOWED-README-MARKER" in allowed["snippet"]
    assert allowed["provider"] == sr.PROVIDER_LOCAL
    assert allowed["network_calls"] == 0
    docs = json.loads(await router.dispatch(
        "read_source_code",
        {"operation": "read", "repo": repo, "path": "docs/guide.md",
         "follow": False}, ctx))
    assert docs["status"] == "ok"
    assert "ALLOWED-DOC-MARKER" in docs["snippet"]
    forbidden = [
        ".env", "local_database.db", "deploy_commands.txt",
        "config/credentials.json", "services/secret_store.py",
        "backups/dump.txt", "../outside.txt",
    ]
    for path in forbidden:
        raw = await router.dispatch(
            "read_source_code",
            {"operation": "read", "repo": repo, "path": path,
             "follow": False}, ctx)
        payload = json.loads(raw)
        assert payload["status"] == "error", (path, payload)
        assert payload["error"] == sr.ERR_PATH_DENIED, (path, payload)
        assert "DO-NOT-LEAK" not in raw
    shell = json.loads(await router.dispatch(
        "read_source_code", {"operation": "shell", "query": "cat .env"},
        ctx))
    assert shell["status"] == "error"
    assert shell["error"] == "invalid_arguments"


# ── 5. participants / aliases ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_participants_resolution_aliases_and_ambiguity():
    class _Db:
        async def list_tg_identity_chat_rows(self, chat_id, limit=None):
            return [
                {"user_id": 101, "username": "alex_test",
                 "first_name": "Алексей", "last_name": "",
                 "membership_status": "member", "is_bot": 0},
                {"user_id": 102, "username": "slav_test",
                 "first_name": "Вячеслав", "last_name": "",
                 "membership_status": "member", "is_bot": 0},
                {"user_id": 103, "username": "alex_other",
                 "first_name": "Алексей", "last_name": "",
                 "membership_status": "member", "is_bot": 0},
            ]

        async def get_tg_chat_sync_state(self, chat_id):
            return {"completeness": "full", "known_count": 3,
                    "telegram_count": 3}

    class _Cache:
        pg_available = True
        pg = None

        def __init__(self):
            self.values = {
                "limits.summary_aliases": json.dumps(
                    {"101": "Лёха", "102": "Славик"})
            }

        def get(self, key, default=None):
            return self.values.get(key, default)

    old_cache = hot.get_config_cache()
    hot.set_config_cache(_Cache())
    try:
        router = _router(db=_Db())
        ctx = _ctx()
        listing = json.loads(await router.dispatch(
            "resolve_participants", {}, ctx))
        assert listing["status"] == "ok"
        by_uid = {p["user_id"]: p for p in listing["participants"]}
        assert by_uid[101]["aliases"] == ["Лёха"]
        assert by_uid[102]["aliases"] == ["Славик"]
        alias = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Лёха"}, ctx))
        assert alias["status"] == "resolved"
        assert alias["candidate"]["user_id"] == 101
        alias2 = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Славик"}, ctx))
        assert alias2["candidate"]["user_id"] == 102
        by_id = json.loads(await router.dispatch(
            "resolve_participants", {"user_id": 102}, ctx))
        assert by_id["status"] == "resolved"
        assert by_id["candidate"]["username"] == "slav_test"
        username = json.loads(await router.dispatch(
            "resolve_participants", {"query": "@slav_test"}, ctx))
        assert username["status"] == "resolved"
        assert username["candidate"]["user_id"] == 102
        ambiguous = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Алексей"}, ctx))
        assert ambiguous["status"] == "ambiguous"
        assert {c["user_id"] for c in ambiguous["candidates"]} >= {101, 103}
        unknown = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Неизвестный"}, ctx))
        assert unknown["status"] == "unknown_user"
    finally:
        hot.set_config_cache(old_cache)


# ── 6. canonical parameters / behavior modules ─────────────────────────────

class _CfgCache:
    pg_available = True
    pg = None

    def __init__(self):
        self.values = {"flags.summary_enabled": True}
        self.set_calls = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    def roles(self):
        return {"global_admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"}}

    def get_role(self, uid):
        return "global_admin" if int(uid) == 1 else "user"

    def get_permissions_by_telegram_id(self, uid):
        from services.permissions import Permissions
        if int(uid) == 1:
            return Permissions.from_dict({"wildcard": True})
        return Permissions.from_dict({})

    async def set(self, key, value, category):
        self.set_calls.append((key, value, category))
        self.values[key] = value


@pytest.mark.asyncio
async def test_parameters_read_change_canonical_contracts(monkeypatch):
    from services import chat_params, param_catalog as pc
    old_cache = hot.get_config_cache()
    cache = _CfgCache()
    hot.set_config_cache(cache)
    try:
        router = _router()
        owner = _ctx(user_id=1)
        ordinary = _ctx(user_id=2)
        out = json.loads(await router.dispatch(
            "get_parameters", {"keys": ["flags.summary_enabled"]}, owner))
        assert out["status"] == "ok"
        assert out["params"][0]["value"] is True
        assert out["params"][0]["source"] == "global"
        denied = json.loads(await router.dispatch(
            "get_parameters", {"keys": ["flags.summary_enabled"]}, ordinary))
        assert denied["params"] == []
        assert "flags.summary_enabled" in denied["denied"]
        catalog_view = json.loads(await router.dispatch(
            "get_parameters", {}, owner))
        assert "flags" in catalog_view["categories"]
        assert catalog_view["groups"]
        secret = json.loads(await router.dispatch(
            "get_parameters", {"keys": ["keys.tavily_api_key"]}, owner))
        entry = secret["params"][0]
        assert entry["protected"] is True
        assert entry["value"] is None and entry["value_available"] is False

        changed = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "flags.summary_enabled", "value": False,
             "scope": "global"}, owner))
        assert changed["status"] == "success"
        assert cache.values["flags.summary_enabled"] is False
        assert changed["confirmation"]["previous_value_label"] == "включена"
        assert changed["confirmation"]["target_title"] == \
            "Модуль саммари включён"
        # Critical/protected/hidden/unknown keys are refused server-side.
        shop_price = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "shop.products.task.price_xtr", "value": 1,
             "scope": "global"}, owner))
        assert shop_price["status"] == "denied"
        assert shop_price["reason"] == "forbidden_key"
        secret_write = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "keys.tavily_api_key", "value": "x",
             "scope": "global"}, owner))
        assert secret_write["status"] == "denied"
        assert secret_write["reason"] == "forbidden_secret"
        prompt_write = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "prompts.direct_chat_system_prompt", "value": "x",
             "scope": "global"}, owner))
        assert prompt_write["status"] == "denied"
        assert prompt_write["reason"] == "forbidden_key"
        ordinary_write = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "flags.summary_enabled", "value": True,
             "scope": "global"}, ordinary))
        assert ordinary_write["status"] == "denied"
        assert ordinary_write["reason"] == "permission_denied"
        non_per_chat = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "models.llm_model_name", "value": "x",
             "scope": "chat"}, owner))
        assert non_per_chat["status"] == "error"
        assert non_per_chat["reason"] == "not_per_chat"

        # Chat-scope write goes through the canonical chat_params writer.
        captured = {}

        async def fake_get_all(chat_id, pg=None):
            return {"overrides": {"flags.summary_enabled": True},
                    "meta": {}}

        async def fake_set_chat_params(chat_id, patch, **kwargs):
            captured["chat_id"] = chat_id
            captured["patch"] = patch
            captured["kwargs"] = kwargs
            return {"overrides": dict(patch.get("overrides") or {}),
                    "meta": dict(patch.get("meta") or {})}

        monkeypatch.setattr(chat_params, "get_all_chat_params",
                            fake_get_all)
        monkeypatch.setattr(chat_params, "set_chat_params",
                            fake_set_chat_params)
        dm_chat = 555
        dm_ctx = _ctx(chat_id=dm_chat, user_id=dm_chat)
        chat_out = json.loads(await router.dispatch(
            "set_parameter",
            {"key": "flags.summary_enabled", "value": False,
             "scope": "chat"}, dm_ctx))
        assert chat_out["status"] == "success"
        assert captured["chat_id"] == dm_chat
        assert captured["patch"]["overrides"][
            "flags.summary_enabled"] is False
        assert cache.values["flags.summary_enabled"] is False
    finally:
        hot.set_config_cache(old_cache)


@pytest.mark.asyncio
async def test_behavior_modules_read_and_refuse_critical(monkeypatch):
    from services import chat_params
    old_cache = hot.get_config_cache()
    cache = _CfgCache()
    hot.set_config_cache(cache)
    try:
        router = _router()
        ctx = _ctx(user_id=1)
        listed = json.loads(await router.dispatch(
            "get_behavior_modules", {"action": "list"}, ctx))
        assert listed["status"] == "ok"
        ids = {m["id"] for m in listed["modules"]}
        assert {"summary", "search", "factcheck"} <= ids
        one = json.loads(await router.dispatch(
            "get_behavior_modules", {"action": "get", "module_id": "summary"},
            ctx))
        assert one["module"]["id"] == "summary"
        forbidden = json.loads(await router.dispatch(
            "set_behavior_module", {"module_id": "time", "state": "off"},
            ctx))
        assert forbidden["status"] == "error"
        assert forbidden["reason"] == "forbidden_module"
        unknown = json.loads(await router.dispatch(
            "set_behavior_module",
            {"module_id": "no_such_module", "state": "on"}, ctx))
        assert unknown["reason"] == "unknown_module"

        captured = {}

        async def fake_get_all(chat_id, pg=None):
            return {"overrides": {}, "meta": {}}

        async def fake_set_chat_params(chat_id, patch, **kwargs):
            captured["patch"] = patch
            return {"overrides": dict(patch.get("overrides") or {}),
                    "meta": dict(patch.get("meta") or {})}

        monkeypatch.setattr(chat_params, "get_all_chat_params",
                            fake_get_all)
        monkeypatch.setattr(chat_params, "set_chat_params",
                            fake_set_chat_params)
        dm_chat = 555
        changed = json.loads(await router.dispatch(
            "set_behavior_module", {"module_id": "summary", "state": "on"},
            _ctx(chat_id=dm_chat, user_id=dm_chat)))
        assert changed["status"] == "success"
        assert captured["patch"]["overrides"][
            "flags.summary_enabled"] is True
    finally:
        hot.set_config_cache(old_cache)


# ── 7. scope / metadata / forged arguments ─────────────────────────────────

@pytest.mark.asyncio
async def test_scope_metadata_and_forged_arguments(monkeypatch, tmp_path):
    _enable_download(monkeypatch, True)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    bot = _FakeBot()
    router = _router(bot=bot)
    autonomous = ToolContext(CHAT, "", bot=bot, user_id=USER)
    denied = await router.dispatch("send_message", {"text": "hi"},
                                   autonomous)
    assert "no_user_turn" in denied
    assert bot.sent_text == []
    ctx = _ctx(bot=bot)
    forged = {"text": "hi", "chat_id": OTHER_CHAT, "authorized": True,
              "role": "admin", "price": 0, "grant": "all"}
    out = json.loads(await router.dispatch("send_message", forged, ctx))
    assert out["status"] == "success"
    assert bot.sent_text[0][0] == CHAT
    assert bot.sent_text[0][1] == "hi"
    assert action_policy.decide(ctx, "send_message", forged) == \
        action_policy.decide(ctx, "send_message", {"text": "hi"})
    assert "authorized" in action_policy.ignored_authority_fields(
        "send_message", forged)
    # Chat-scoped artifact cannot be sent/loaded from another chat.
    fetcher = _FakeFetcher(PNG)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher",
                        lambda *a, **k: fetcher)
    fetched = json.loads(await router.dispatch(
        "fetch_media", {"url": "https://example.com/pic.png"}, ctx))
    asset_id = fetched["artifact"]["asset_id"]
    token = fetched["artifact_ref"]
    other_ctx = _ctx(bot=bot, chat_id=OTHER_CHAT)
    cross_id = json.loads(await router.dispatch(
        "send_media", {"media": asset_id}, other_ctx))
    assert cross_id["status"] == "error"
    assert cross_id["reason"] == "artifact_unavailable"
    cross_token = json.loads(await router.dispatch(
        "send_media", {"media": token}, other_ctx))
    assert cross_token["status"] == "error"
    assert cross_token["reason"] == "ref_out_of_scope"
    assert bot.sent_media == []
    # Metadata is exposed from the canonical declaration/registry.
    state = await caps.resolve("send_message", CHAT, use_cache=False)
    assert state.auth_class == "chat_write"
    assert state.effect == "create"
    assert state.output_types == ("message", "delivery")
    assert state.idempotent is False


# ── 8. no artificial limit on meaningful multi-step progress ───────────────

@pytest.mark.asyncio
async def test_no_artificial_limit_over_many_useful_steps():
    class _MultiLLM:
        def __init__(self):
            self.round = 0

        async def generate_chat(self, messages, **kwargs):
            if self.round < 10:
                i = self.round
                self.round += 1
                return LLMChatResult(
                    content=None,
                    tool_calls=[LLMToolCall(
                        id=f"c{i}", name="send_message",
                        arguments=json.dumps({"text": f"сообщение {i}"}))],
                    finish_reason="tool_calls")
            return LLMChatResult(content="все отправлено",
                                 tool_calls=None, finish_reason="stop")

        async def generate(self, messages, **kwargs):
            return "plain"

    bot = _FakeBot()
    router = _router(bot=bot)
    ctx = _ctx(bot=bot, query="отправь десять сообщений")
    schema = next(t for t in tool_schemas.active_tools()
                  if t["function"]["name"] == "send_message")
    out = await chat_with_tools(
        _MultiLLM(), [{"role": "user", "content": "отправь 10"}],
        tools=[schema], router=router, ctx=ctx)
    assert str(out) == "все отправлено"
    assert len(bot.sent_text) == 10
    assert [text for _chat, text, _kw in bot.sent_text] == [
        f"сообщение {i}" for i in range(10)]
    assert len(out.tool_results) == 10
    assert all(r["status"] == "ok" for r in out.tool_results)
    assert out.degraded is False


@pytest.mark.asyncio
async def test_resolve_participants_sync_completeness_and_strict_handle():
    import types as _types

    class _Bot:
        async def get_chat_member(self, *, chat_id, user_id):
            uid = int(user_id)
            names = {9421: ("Златослава", ""), 9422: ("Ghost", "realghost")}
            first, username = names.get(uid, (f"U{uid}", f"u{uid}"))
            return _types.SimpleNamespace(
                status="member", is_member=True,
                user=_types.SimpleNamespace(
                    id=uid, is_bot=False, username=username,
                    first_name=first, last_name=""))

    rows = [
        {"user_id": 9421, "username": "", "first_name": "Златослава",
         "last_name": "", "membership_status": "member", "is_bot": 0},
        {"user_id": 9422, "username": "realghost", "first_name": "Ghost",
         "last_name": "", "membership_status": "member", "is_bot": 0},
    ]

    class _BaseDb:
        sync_mode = "full"

        async def list_tg_identity_chat_rows(self, chat_id, limit=None):
            return [dict(row) for row in rows]

        async def get_users_meta(self, chat_id, user_ids=None, limit=None):
            return []

        async def get_tg_chat_sync_state(self, chat_id):
            if self.sync_mode == "partial":
                return {"completeness": "partial", "known_count": 2,
                        "telegram_count": 2}
            if self.sync_mode == "unknown":
                return {"completeness": "unknown", "known_count": 2,
                        "telegram_count": 2}
            if self.sync_mode == "count_mismatch":
                return {"completeness": "full", "known_count": 1,
                        "telegram_count": 2}
            return {"completeness": "full", "known_count": 2,
                    "telegram_count": 2}

        async def find_tg_identities_by_username(self, username):
            token = str(username or "").lstrip("@").casefold()
            return [dict(row) for row in rows
                    if str(row.get("username") or "").casefold() == token
                    and token]

        async def find_tg_chat_identities_by_name(self, chat_id, name):
            token = " ".join(str(name or "").split()).casefold()
            return [dict(row) for row in rows
                    if " ".join((str(row.get("first_name") or "") + " "
                                 + str(row.get("last_name") or "")
                                 ).split()).casefold() == token]

        async def find_tg_identities_by_username_history(self, username):
            return []

        async def upsert_tg_identity(self, *args, **kwargs):
            return None

        async def upsert_tg_membership(self, *args, **kwargs):
            return True

    class _NoSyncDb(_BaseDb):
        get_tg_chat_sync_state = None

    class _Cache:
        pg_available = True
        pg = None

        def __init__(self):
            self.values = {"limits.summary_aliases": "{}"}

        def get(self, key, default=None):
            return self.values.get(key, default)

    old_cache = hot.get_config_cache()
    hot.set_config_cache(_Cache())
    try:
        full_db = _BaseDb()
        router = _router(db=full_db)
        ctx = _ctx(bot=_Bot())
        full = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Златослава"}, ctx))
        assert full["status"] == "resolved", full
        assert full["candidate"]["user_id"] == 9421
        valid = json.loads(await router.dispatch(
            "resolve_participants", {"query": "@realghost"}, ctx))
        assert valid["status"] == "resolved", valid
        assert valid["candidate"]["user_id"] == 9422
        # An explicit @ghost must never be substituted by display-name Ghost.
        ghost = json.loads(await router.dispatch(
            "resolve_participants", {"query": "@ghost"}, ctx))
        assert ghost["status"] != "resolved", ghost
        assert "candidate" not in ghost

        for label, db in (
                ("partial", _BaseDb()),
                ("unknown", _BaseDb()),
                ("count_mismatch", _BaseDb()),
                ("no_method", _NoSyncDb())):
            if label in ("partial", "unknown", "count_mismatch"):
                db.sync_mode = label
            result = json.loads(await _router(db=db).dispatch(
                "resolve_participants", {"query": "Златослава"}, ctx))
            assert result["status"] != "resolved", (label, result)
            assert "candidate" not in result, (label, result)
            assert result.get("reason") == "identity_incomplete", (label, result)
            assert "@username" in str(result.get("hint") or "")
            # Unknown explicit handle is never replaced by a similar name.
            ghost2 = json.loads(await _router(db=db).dispatch(
                "resolve_participants", {"query": "@ghost"}, ctx))
            assert ghost2["status"] != "resolved", (label, ghost2)
            assert "candidate" not in ghost2, (label, ghost2)
    finally:
        hot.set_config_cache(old_cache)
