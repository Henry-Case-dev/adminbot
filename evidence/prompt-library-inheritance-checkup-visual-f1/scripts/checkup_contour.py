#!/usr/bin/env python3
"""Deterministic checkup-contour verification on isolated real product code.

Non-author evidence probe for PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1.
Exercises the real candidate path:
  saved prompt -> chat/global resolution -> CheckupService context build ->
  real tool schema subset + real ToolRouter.dispatch (external source boundary
  stubbed) -> deterministic provider boundary -> exact final model text.
No real LLM provider is available in this container; this is explicitly a
deterministic provider-boundary probe, not a live real-model run.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORKTREE))

from stand import CHAT_A, CHAT_B, OWNER_ID  # noqa: E402

KEY = "prompts.checkup_system_prompt"
BLOCK = "checkup.base.system"
LOCAL_PROMPT = (
    "СОХРАНЁННЫЙ ЧАТОВЫЙ ПРОМПТ ЧЕКАПА (КОНТУР):\n"
    "Опиши состояние коротко, по-человечески, своим тоном.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
GLOBAL_PROMPT_2 = (
    "ОБНОВЛЁННЫЙ ГЛОБАЛЬНЫЙ ПРОМПТ ЧЕКАПА (КОНТУР):\n"
    "Новая редакция после наследования; форма и тон — из этого текста.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
REPO = "Henry-Case-dev/adminbot"
DEPLOYED = "d" * 40
CHECKOUT = "c" * 40
PATH = "services/mca_watchdog.py"
TOOL_MARKER = "STRUCTURED_TOOL_RAW_MARKER_DO_NOT_DUMP"
FINAL_TEXT = (
    "Проверил актуальный код и журналы: watchdog.jobs продолжает писать "
    "ошибки, а причина в обработке задания.\n\n"
    "Проблема подтверждена чтением исходника; сырые технические структуры "
    "остались материалом анализа и в сообщение не попали."
)


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, ok, details=""):
        self.items.append({"name": name, "ok": bool(ok),
                           "details": details if isinstance(details, (dict, list, str, int, float, bool, type(None))) else str(details)})
        return bool(ok)

    def finding(self, severity, area, text, evidence=""):
        self.findings.append({"severity": severity, "area": area,
                              "text": text, "evidence": evidence})


class ChecksFull(Checks):
    def __init__(self):
        super().__init__()
        self.findings = []


class ReaderStub:
    """External source boundary only: returns a fixed Evidence-Contract payload."""

    def __init__(self):
        self.calls = []

    async def run(self, **kwargs):
        self.calls.append(dict(kwargs))
        snippet = (
            "def _process_job(job):\n"
            f"    # {TOOL_MARKER}\n"
            "    process_id = 'watchdog.jobs'\n"
            "    return job\n"
        )
        return {
            "status": "ok", "outcome": "ok", "verified": True,
            "path": kwargs.get("path") or PATH,
            "path_depth": (kwargs.get("path") or PATH).count("/"),
            "line_range": [1, 4], "snippet": snippet,
            "snippet_chars": len(snippet), "file_total_lines": 4,
            "read_level": "parsed", "repo": REPO, "commit": DEPLOYED,
            "ref": DEPLOYED, "provider": "github", "host": "github.com",
            "network_calls": 0, "match_count": 1,
            "match_material": "implementation",
            "source_id": f"src:{REPO}@{DEPLOYED}:{PATH}",
            "verified_url": f"https://github.com/{REPO}/blob/{DEPLOYED}/{PATH}",
            "provenance": {"provider": "github", "commit": DEPLOYED,
                           "path": PATH, "sha256": "deadbeef"},
            "truncation": {"truncated": False, "why": "",
                           "retrievable_remainder_lines": 0},
            "continuation": {"kind": "", "cursor": "", "remaining": False,
                             "reason": "", "next_arguments": {},
                             "progress_id": "srp_visual"},
            "not_checked": {},
            "raw_field": TOOL_MARKER,
        }


class ProviderStub:
    """Deterministic model boundary (not a real model; no network)."""

    def __init__(self, final_text=FINAL_TEXT, *, with_tool=True):
        self.final_text = final_text
        self.with_tool = with_tool
        self.chat_calls = []
        self.generate_calls = []
        self.tool_schemas = []
        self._stage = 0

    async def generate_chat(self, messages, *, tools=None, **kwargs):
        from services.llm_client import LLMChatResult, LLMToolCall
        self.chat_calls.append(copy.deepcopy(messages))
        self.tool_schemas.append(copy.deepcopy(tools))
        self._stage += 1
        if self.with_tool and self._stage == 1:
            call = LLMToolCall(
                id="call_1", name="read_source_code",
                arguments=json.dumps(
                    {"operation": "read", "repo": REPO, "path": PATH},
                    ensure_ascii=False))
            return LLMChatResult(content=None, tool_calls=[call],
                                 finish_reason="tool_calls")
        return LLMChatResult(content=self.final_text, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, **kwargs):
        self.generate_calls.append(copy.deepcopy(messages))
        return self.final_text


class MultiStepProvider:
    """Deterministic model boundary with two consecutive tool rounds."""

    def __init__(self, final_text=FINAL_TEXT):
        self.final_text = final_text
        self.chat_calls = []
        self.generate_calls = []
        self.tool_schemas = []

    async def generate_chat(self, messages, *, tools=None, **kwargs):
        from services.llm_client import LLMChatResult, LLMToolCall
        self.chat_calls.append(copy.deepcopy(messages))
        self.tool_schemas.append(copy.deepcopy(tools))
        idx = len(self.chat_calls)
        if idx == 1:
            call = LLMToolCall(
                id="call_1", name="read_source_code",
                arguments=json.dumps(
                    {"operation": "read", "repo": REPO, "path": PATH},
                    ensure_ascii=False))
            return LLMChatResult(content=None, tool_calls=[call],
                                 finish_reason="tool_calls")
        if idx == 2:
            call = LLMToolCall(
                id="call_2", name="read_source_code",
                arguments=json.dumps(
                    {"operation": "read", "repo": REPO, "path": PATH,
                     "line_start": 1, "line_end": 2},
                    ensure_ascii=False))
            return LLMChatResult(content=None, tool_calls=[call],
                                 finish_reason="tool_calls")
        return LLMChatResult(content=self.final_text, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, **kwargs):
        self.generate_calls.append(copy.deepcopy(messages))
        return self.final_text


async def main_async(args):
    from stand import build_stand
    app, cache, conn, journal, reset, prp = build_stand(WORKTREE, None)
    await cache.init()
    await reset()

    from services import hot_config as hot
    from services import prompt_registry as pr
    from services import checkup_service as svc_mod
    from services import checkup_prompts as cp
    from services import direct_capabilities as caps
    from services import tool_schemas
    from services import diagnostic_policy as diag
    from services import prompt_readback
    from services.llm_client import LLMChatResult
    from services.tool_router import ToolContext, ToolDeps, ToolRouter

    checks = ChecksFull()
    max_symbols = str(hot.get("limits.checkup_max_symbols", 3000))
    owner_prompt = cp.CHECKUP_SYSTEM_PROMPT
    owner_prompt_sha = hashlib.sha256(owner_prompt.encode("utf-8")).hexdigest()
    expected_owner_global = owner_prompt.replace("{max_symbols}", max_symbols)
    checks.add("candidate owner/factory checkup prompt bytes preserved",
               len(owner_prompt) == 3462
               and owner_prompt_sha == "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052",
               {"len": len(owner_prompt), "sha256": owner_prompt_sha})
    checks.add("seeded global prompt in real cache equals candidate owner bytes",
               str(cache.get(KEY) or "") == owner_prompt,
               {"len": len(str(cache.get(KEY) or ""))})

    async def _owner_block(_chat_id):
        return ""

    async def _passthrough_style(text, chat_id):
        return text

    svc_mod.speech_owner_block = _owner_block
    svc_mod.CheckupService._apply_outbound_style = staticmethod(_passthrough_style)

    # Save a chat override through the real prompt journal/write service.
    spec = pr.by_pg_key(KEY)
    res_local = await prp.write_prompt_values(
        [prp.PromptWriteItem(block_id=BLOCK, text=LOCAL_PROMPT)],
        scope="chat", chat_id=CHAT_A, cache=cache, store=journal,
        actor=str(OWNER_ID), reason="contour_seed", kind="manual_edit")
    checks.add("chat local prompt saved through real service",
               KEY in (res_local.get("applied") or []), res_local.get("prompt_snapshots"))
    local_rev = res_local["prompt_snapshots"][0]["revision_id"]

    reader = ReaderStub()
    router = ToolRouter(ToolDeps(
        search=SimpleNamespace(), memory=SimpleNamespace(), aliases=None,
        source_reader=reader, diagnostics=None))
    names = []
    for capability in ("source_code", "deep_diagnostics"):
        for tool_name in caps.CAPABILITY_TOOLS.get(capability, ()):
            if tool_name not in names:
                names.append(tool_name)
    schemas = caps.schemas_for_names(names, tool_schemas.active_tools(False, False))
    schema_names = [((s or {}).get("function") or {}).get("name") for s in schemas]
    checks.add("real capability schema subset includes diagnostic tools",
               "read_source_code" in schema_names
               and "inspect_runtime" in schema_names, schema_names)
    ctx = ToolContext(CHAT_A, "чекап", user_id=OWNER_ID,
                      correlation_id="checkup:contour")
    ctx.diagnostic_research = {
        "target": "self", "repo": REPO, "ref": DEPLOYED,
        "ref_source": "deployed_sha", "deployed_sha": DEPLOYED,
        "checkout_sha": CHECKOUT, "deployed_matches_checkout": False,
        "local_source_verification": "verified", "dirty": False,
        "conflict": [], "identity_error": "", "note": "",
    }
    runtime = {
        "router": router, "ctx": ctx, "schemas": schemas,
        "correlation_id": "checkup:contour",
    }

    # Server-side diagnostic policy checks (real policy + isolated cache).
    owner_decision = await diag.check_tool_call(
        "read_source_code", telegram_id=OWNER_ID, chat_id=CHAT_A,
        cache=cache, pg=cache.pg)
    checks.add("server diagnostic policy allows owner source tool",
               bool(owner_decision and owner_decision.allowed),
               {"effect": getattr(owner_decision, "effect", None),
                "reason_code": getattr(owner_decision, "reason_code", None),
                "role": getattr(owner_decision, "role", None),
                "source": getattr(owner_decision, "source", None)})
    member_actor = diag.Actor(999999, CHAT_A, diag.ROLE_MEMBER,
                              diag.VERIFIED_MEMBER, diag.R_DENY_CLASS_DEFAULT)
    owner_actor = diag.Actor(OWNER_ID, CHAT_A, diag.ROLE_PROJECT_OWNER,
                             diag.VERIFIED_OWNER, diag.R_ALLOW_OWNER)
    prompt_member = await diag.evaluate(
        "prompts", "view", member_actor, cache=cache, pg=cache.pg)
    checks.add("server diagnostic policy denies prompt content to member",
               not prompt_member.allowed
               and prompt_member.reason_code == diag.R_DENY_PROMPT_MEMBER,
               {"effect": prompt_member.effect,
                "reason_code": prompt_member.reason_code,
                "source": prompt_member.source})
    secret_decision = await diag.evaluate(
        "prompts", "view",
        diag.Actor(OWNER_ID, CHAT_A, diag.ROLE_PROJECT_OWNER,
                   diag.VERIFIED_OWNER, diag.R_ALLOW_OWNER),
        cache=cache, pg=cache.pg)
    checks.add("owner prompt-policy decision is real server evaluate",
               secret_decision.allowed,
               {"effect": secret_decision.effect,
                "reason_code": secret_decision.reason_code})

    max_symbols = str(hot.get("limits.checkup_max_symbols", 3000))
    expected_local_system = LOCAL_PROMPT.replace("{max_symbols}", max_symbols)
    expected_addendum = cp.CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM

    async def run_once(*, chat_id=CHAT_A, with_tool=True, final_text=FINAL_TEXT):
        provider = ProviderStub(final_text=final_text, with_tool=with_tool)
        telemetry: dict = {}
        service = svc_mod.CheckupService(provider, db=None, memory=None,
                                         metrics_enabled=False)
        result = await service.checkup(
            "ERROR watchdog.jobs stuck in queue", False, chat_id=chat_id,
            telemetry=telemetry,
            tool_runtime=runtime if with_tool else None,
            research_requested=True)
        return provider, result, telemetry

    provider, result, telemetry = await run_once(chat_id=CHAT_A, with_tool=True)
    first_messages = provider.chat_calls[0] if provider.chat_calls else []
    system = next((m.get("content", "") for m in first_messages
                   if m.get("role") == "system"), "")
    checks.add("saved chat prompt bytes applied at top of system context",
               system.startswith(expected_local_system),
               {"system_len": len(system), "prompt_len": len(LOCAL_PROMPT),
                "local_sha": hashlib.sha256(LOCAL_PROMPT.encode()).hexdigest()[:16]})
    checks.add("saved chat prompt not replaced by factory/global",
               "ОБНОВЛЁННЫЙ ГЛОБАЛЬНЫЙ" not in system
               and "СИСТЕМНАЯ РОЛЬ И ЗАДАЧА:" not in system[:len(expected_local_system) + 40],
               {"telemetry_prompt_source": telemetry.get("prompt_source"),
                "telemetry_prompt_layer": telemetry.get("prompt_layer")})
    checks.add("telemetry reports chat layer and saved prompt hash",
               telemetry.get("prompt_source") == "chat"
               and telemetry.get("prompt_layer") == "chat"
               and telemetry.get("prompt_base_hash") == hashlib.sha256(
                   LOCAL_PROMPT.encode("utf-8")).hexdigest()[:16],
               {k: telemetry.get(k) for k in (
                   "prompt_source", "prompt_layer", "prompt_base_hash",
                   "prompt_chars", "prompt_withheld")})
    checks.add("checkup context includes diagnostic addendum with tools",
               expected_addendum in system, "addendum_len=%d" % len(expected_addendum))
    checks.add("addendum defers final form to active prompt and treats tool data as material",
               "Окончательное сообщение пиши по действующему системному промпту выше" in system
               and "материал для анализа, а не готовый текст" in system,
               "new addendum lines present")
    checks.add("addendum no longer forces report format/table ban",
               "Форма отчёта:" not in system
               and "Таблицы и HTML запрещены" not in system,
               {"old_format_line": "Форма отчёта:" in system,
                "old_table_ban": "Таблицы и HTML запрещены" in system})
    checks.add("real tool schemas passed to provider",
               bool(provider.tool_schemas and provider.tool_schemas[0])
               and any(((s.get("function") or {}).get("name") == "read_source_code")
                       for s in provider.tool_schemas[0]),
               [((s or {}).get("function") or {}).get("name")
                for s in (provider.tool_schemas[0] or [])])
    checks.add("real ToolRouter dispatched model-selected diagnostic tool",
               len(reader.calls) == 1
               and reader.calls[0].get("path") == PATH
               and reader.calls[0].get("chat_id") == CHAT_A,
               {"source_reader_calls": len(reader.calls),
                "path": reader.calls[0].get("path") if reader.calls else None})
    tool_msgs = []
    for msgs in provider.chat_calls:
        for m in msgs:
            if m.get("role") == "tool":
                tool_msgs.append(str(m.get("content") or ""))
    checks.add("structured tool result delivered to model as material",
               any(TOOL_MARKER in t for t in tool_msgs),
               {"tool_messages": len(tool_msgs),
                "marker_in_tool_message": any(TOOL_MARKER in t for t in tool_msgs)})
    checks.add("final answer is exact deterministic model text, not tool dump/postprocessed",
               result == FINAL_TEXT
               and TOOL_MARKER not in result
               and "raw_field" not in result
               and "watchdog.jobs" in result,
               {"result_len": len(result or ""),
                "exact_match": result == FINAL_TEXT,
                "tool_marker_in_final": TOOL_MARKER in (result or "")})
    checks.add("telemetry reports completed tool investigation",
               telemetry.get("research_status") == "complete"
               and int(telemetry.get("research_calls") or 0) >= 1
               and "read_source_code" in str(telemetry.get("research_tools") or ""),
               {k: telemetry.get(k) for k in (
                   "research_status", "research_calls", "research_tools",
                   "research_rounds", "research_degraded", "research_reason")})

    schema_read = next((s for s in schemas
                        if ((s or {}).get("function") or {}).get("name")
                        == "read_source_code"), None)
    read_props = (((schema_read or {}).get("function") or {})
                  .get("parameters") or {}).get("properties") or {}
    read_required = (((schema_read or {}).get("function") or {})
                     .get("parameters") or {}).get("required") or []
    read_additional = (((schema_read or {}).get("function") or {})
                       .get("parameters") or {}).get("additionalProperties")
    checks.add("read_source_code schema preserves path/depth/continuation args",
               all(k in read_props for k in (
                   "operation", "path", "symbol", "line_start", "line_end",
                   "cursor", "follow"))
               and "operation" in read_required
               and read_additional is False,
               {"keys": sorted(read_props), "required": read_required,
                "additionalProperties": read_additional})

    reader.calls.clear()
    multi_provider = MultiStepProvider(final_text="Многошаговый ответ чекапа.")
    telemetry_multi: dict = {}
    multi_service = svc_mod.CheckupService(
        multi_provider, db=None, memory=None, metrics_enabled=False)
    multi_result = await multi_service.checkup(
        "ERROR watchdog.jobs stuck in queue", False, chat_id=CHAT_A,
        telemetry=telemetry_multi, tool_runtime=runtime,
        research_requested=True)
    multi_tool_msgs = [str(m.get("content") or "")
                       for msgs in multi_provider.chat_calls for m in msgs
                       if m.get("role") == "tool"]
    checks.add("multi-round diagnostic investigation depth preserved",
               len(reader.calls) >= 2
               and len(multi_provider.chat_calls) >= 3
               and multi_result == "Многошаговый ответ чекапа."
               and any(call.get("line_start") == 1 for call in reader.calls[1:]),
               {"reader_calls": len(reader.calls),
                "model_chat_rounds": len(multi_provider.chat_calls),
                "calls": [{"path": c.get("path"),
                           "line_start": c.get("line_start"),
                           "line_end": c.get("line_end")}
                          for c in reader.calls],
                "result_exact": multi_result == "Многошаговый ответ чекапа."})
    checks.add("multi-round structured tool data remains material only",
               any(TOOL_MARKER in t for t in multi_tool_msgs)
               and TOOL_MARKER not in multi_result
               and "raw_field" not in multi_result,
               {"tool_messages": len(multi_tool_msgs),
                "marker_in_tool": any(TOOL_MARKER in t for t in multi_tool_msgs),
                "marker_in_final": TOOL_MARKER in multi_result})

    deep_member = await diag.evaluate(
        "deep_diagnostics", "run", member_actor, cache=cache, pg=cache.pg)
    deep_owner = await diag.evaluate(
        "deep_diagnostics", "run",
        diag.Actor(OWNER_ID, CHAT_A, diag.ROLE_PROJECT_OWNER,
                   diag.VERIFIED_OWNER, diag.R_ALLOW_OWNER),
        cache=cache, pg=cache.pg)
    deep_member_denied = await diag.evaluate(
        "deep_diagnostics", "run", member_actor, cache=cache, pg=cache.pg,
        chat_overrides={"deep_diagnostics": {
            "view_roles": ["local_admin"],
            "run_roles": ["local_admin"], "edit_roles": []}})
    checks.add("server policy evaluates deep diagnostics by class matrix "
               "(owner implicit, member CHAT_SCOPED default)",
               deep_owner.allowed
               and deep_owner.reason_code == diag.R_ALLOW_OWNER
               and deep_member.allowed
               and deep_member.reason_code == diag.R_ALLOW_PUBLIC
               and deep_member.source == diag.SOURCE_CLASS_DEFAULT,
               {"owner": {"allowed": deep_owner.allowed,
                          "reason": deep_owner.reason_code,
                          "source": deep_owner.source},
                "member": {"allowed": deep_member.allowed,
                           "reason": deep_member.reason_code,
                           "source": deep_member.source}})
    checks.add("server chat matrix override denies deep diagnostics for member",
               not deep_member_denied.allowed
               and deep_member_denied.source == diag.SOURCE_CHAT_OVERRIDE,
               {"allowed": deep_member_denied.allowed,
                "reason": deep_member_denied.reason_code,
                "source": deep_member_denied.source})

    reader.calls.clear()
    provider_g0, result_g0, telemetry_g0 = await run_once(
        chat_id=CHAT_B, with_tool=True,
        final_text="Ответ чата B по глобальному промпту.")
    system_g0 = next((m.get("content", "") for m in provider_g0.chat_calls[0]
                      if m.get("role") == "system"), "")
    checks.add("saved global owner prompt bytes applied to inheriting chat B",
               system_g0.startswith(expected_owner_global)
               and telemetry_g0.get("prompt_source") == "global"
               and telemetry_g0.get("prompt_layer") == "global"
               and telemetry_g0.get("prompt_base_hash") == owner_prompt_sha[:16],
               {"system_len": len(system_g0),
                "global_prefix_len": len(expected_owner_global),
                "telemetry": {k: telemetry_g0.get(k) for k in (
                    "prompt_source", "prompt_layer", "prompt_base_hash",
                    "prompt_chars", "prompt_withheld")}})
    checks.add("global owner prompt prefix bytes exact (no rewrite/truncation)",
               hashlib.sha256(
                   system_g0[:len(expected_owner_global)].encode("utf-8")
               ).hexdigest()
               == hashlib.sha256(expected_owner_global.encode("utf-8")).hexdigest()
               and LOCAL_PROMPT not in system_g0,
               {"prefix_sha": hashlib.sha256(
                   system_g0[:len(expected_owner_global)].encode("utf-8")
               ).hexdigest()[:16]})

    # Global edit after inherit must be used immediately; no stale cache.
    await prp.remove_prompt_override(
        BLOCK, chat_id=CHAT_A, actor=OWNER_ID, cache=cache, store=journal,
        pg=cache.pg)
    view_inh = await prp.list_versions(
        BLOCK, scope="chat", chat_id=CHAT_A, cache=cache, store=journal,
        actor=str(OWNER_ID))
    checks.add("inherit resolves chat immediately to true global layer",
               view_inh.get("effective_origin") == "global"
               and view_inh.get("effective_status") == "matched",
               {k: view_inh.get(k) for k in (
                   "effective_origin", "effective_status",
                   "effective_revision_id", "effective_content_hash")})
    res_global2 = await prp.write_prompt_values(
        [prp.PromptWriteItem(block_id=BLOCK, text=GLOBAL_PROMPT_2)],
        scope="global", chat_id=None, cache=cache, store=journal,
        actor=str(OWNER_ID), reason="contour_global_edit", kind="manual_edit")
    provider_g, result_g, telemetry_g = await run_once(
        chat_id=CHAT_A, with_tool=True, final_text="Короткий ответ после смены глобального промпта.")
    system_g = next((m.get("content", "") for m in provider_g.chat_calls[0]
                     if m.get("role") == "system"), "")
    expected_global2 = GLOBAL_PROMPT_2.replace("{max_symbols}", max_symbols)
    checks.add("global edit after inherit reaches chat without restart/stale cache",
               system_g.startswith(expected_global2)
               and telemetry_g.get("prompt_source") == "global"
               and telemetry_g.get("prompt_layer") == "global"
               and LOCAL_PROMPT not in system_g,
               {"source": telemetry_g.get("prompt_source"),
                "layer": telemetry_g.get("prompt_layer"),
                "base_hash": telemetry_g.get("prompt_base_hash")})
    checks.add("global-layer checkup keeps addendum and exact model final",
               expected_addendum in system_g
               and result_g == "Короткий ответ после смены глобального промпта.",
               {"result_exact": result_g == "Короткий ответ после смены глобального промпта."})

    # Restore previous local version from history: chat override only, global stays GLOBAL_2.
    restored = await prp.activate_revision(
        BLOCK, local_rev, scope="chat", chat_id=CHAT_A, actor=OWNER_ID,
        cache=cache, store=journal)
    checks.add("restore local version activates chat override only",
               restored.get("applied") is True
               and restored.get("scope") == "chat"
               and str(cache.get(KEY) or "") == GLOBAL_PROMPT_2,
               {"applied": restored.get("applied"),
                "scope": restored.get("scope"),
                "activation_kind": restored.get("activation_kind")})
    provider_r, result_r, telemetry_r = await run_once(
        chat_id=CHAT_A, with_tool=True, final_text=FINAL_TEXT)
    system_r = next((m.get("content", "") for m in provider_r.chat_calls[0]
                     if m.get("role") == "system"), "")
    checks.add("checkup after restore uses restored local prompt bytes",
               system_r.startswith(expected_local_system)
               and telemetry_r.get("prompt_source") == "chat"
               and telemetry_r.get("prompt_layer") == "chat",
               {"source": telemetry_r.get("prompt_source"),
                "layer": telemetry_r.get("prompt_layer")})
    checks.add("restored local prompt does not change global value",
               str(cache.get(KEY) or "") == GLOBAL_PROMPT_2,
               {"global_len": len(str(cache.get(KEY) or ""))})

    # Independent chat without override resolves global.
    provider_b, _, telemetry_b = await run_once(
        chat_id=CHAT_B, with_tool=True, final_text="Чат B по глобальному.")
    system_b = next((m.get("content", "") for m in provider_b.chat_calls[0]
                     if m.get("role") == "system"), "")
    checks.add("independent chat B resolves global while A has local override",
               system_b.startswith(expected_global2)
               and telemetry_b.get("prompt_source") == "global"
               and LOCAL_PROMPT not in system_b,
               {"source": telemetry_b.get("prompt_source"),
                "layer": telemetry_b.get("prompt_layer")})

    # Saved prompt bytes via prompt_readback still exact for chat A.
    artifact = await prompt_readback.load_artifact(BLOCK, CHAT_A, cache=cache)
    checks.add("prompt_readback artifact matches restored local bytes",
               artifact is not None and artifact.text == LOCAL_PROMPT,
               {"source": getattr(artifact, "source", None),
                "chars": len(getattr(artifact, "text", "") or "")})

    out = {
        "candidate_source_commit": "23bfdfccfc0fed478d4ca7fde7fb059ec2981d68",
        "evidence_branch_head": "19b3e74cd0b0469b862f1256c08ece72e6cedba6",
        "mode": "deterministic provider boundary + real product services (not real LLM)",
        "checks": checks.items,
        "total_checks": len(checks.items),
        "failed_checks": sum(1 for x in checks.items if not x["ok"]),
        "failures": [x for x in checks.items if not x["ok"]],
        "final_text_exact": result == FINAL_TEXT,
        "final_text_sha256": hashlib.sha256((result or "").encode()).hexdigest(),
        "final_text": result,
        "telemetry_first": telemetry,
        "telemetry_global_after_edit": telemetry_g,
        "telemetry_after_restore": telemetry_r,
        "telemetry_multi_round": telemetry_multi,
        "multi_round_result": multi_result,
        "telemetry_global_owner": telemetry_g0,
        "owner_prompt_len": len(owner_prompt),
        "owner_prompt_sha256": owner_prompt_sha,
        "diagnostic_policy": {
            "owner_read_source": {
                "allowed": owner_decision.allowed if owner_decision else None,
                "reason_code": getattr(owner_decision, "reason_code", None),
                "role": getattr(owner_decision, "role", None),
                "source": getattr(owner_decision, "source", None),
            },
            "member_prompt_view": {
                "allowed": prompt_member.allowed,
                "reason_code": prompt_member.reason_code,
                "source": prompt_member.source,
            },
        },
    }
    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    # write deterministic message viewer evidence (clearly labelled, not product)
    viewer = (
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Checkup message — deterministic contour view</title>"
        "<style>html,body{margin:0;background:#0b1220;color:#e7edf7;"
        "font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}"
        ".wrap{max-width:720px;margin:0 auto;padding:16px}"
        ".label{font-size:12px;line-height:1.4;color:#9fb0c8;margin-bottom:10px}"
        ".bubble{background:#172033;border:1px solid rgba(255,255,255,.12);"
        "border-radius:14px;padding:14px 16px;font-size:15px;line-height:1.55;"
        "white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%;"
        "box-sizing:border-box}"
        "@media (max-width:420px){.wrap{padding:10px}.bubble{padding:12px;"
        "font-size:14px;line-height:1.5}}"
        "</style></head><body><div class='wrap'>"
        "<div class='label'>Изолированный просмотр текста ответа чекапа · "
        "детерминированная граница провайдера (не реальная модель)</div>"
        "<div class='bubble' id='msg'></div></div>"
        "<script>document.getElementById('msg').textContent="
        + json.dumps(result, ensure_ascii=False)
        + ";</script></body></html>"
    )
    viewer_path = EVIDENCE / "raw" / "checkup_message_viewer.html"
    viewer_path.write_text(viewer, encoding="utf-8")
    if args.html:
        Path(args.html).write_text(viewer, encoding="utf-8")
    print("CHECKS=%d FAILED=%d" % (out["total_checks"], out["failed_checks"]))
    for f in out["failures"]:
        print("FAIL:", f["name"], str(f["details"])[:300])
    if out["failed_checks"]:
        return 1
    print("CHECKUP-CONTOUR-OK")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--html", default="")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
