#!/usr/bin/env python3
"""Prompt inheritance + checkup Telegram message simulation on exact candidate.

Real candidate prompt registry/journal/CheckupService + real Dispatcher
handler ``handlers.checkup.checkup_handler`` + real ``tests/support/
virtual_telegram_sim.py`` virtual Telegram transport/SQLite.  External
boundaries simulated: Telegram transport, deterministic model provider
(tool-call + final text), source-reader response, log fetcher content.

Not a real LLM, not official Telegram.  Rendered later with the project's
existing ``tools.virtual_sim_viewer.render``.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORKTREE))
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")

from aiogram import Dispatcher  # noqa: E402
from aiogram.types import Chat, Message, Update, User  # noqa: E402

from prompt_stand import OWNER_ID, build_stand  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import chat_params  # noqa: E402
from services import checkup_prompts as cp  # noqa: E402
from services import diagnostic_policy  # noqa: E402
from services import memory_diagnostics  # noqa: E402
from services import prompt_readback  # noqa: E402
from services import prompt_registry as pr  # noqa: E402
from services import prompt_release_policy as prp  # noqa: E402
from services import tool_schemas  # noqa: E402
from services.diagnostic_collector import DiagnosticCollector  # noqa: E402
from services.runtime_probes import ProbeDeps, ProbeLimits  # noqa: E402
from services.tool_router import ToolContext, ToolDeps, ToolRouter  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    BOT_ID, DEFAULT_CHAT, VirtualParticipant, build_stack as build_virtual_stack,
)
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tools.virtual_sim_viewer.model import load_view  # noqa: E402

PNG = EVIDENCE / "png"
JSON_DIR = EVIDENCE / "json"
RAW = EVIDENCE / "raw"
CHECKS_DIR = EVIDENCE / "checks"
RUN_PACKAGE = RAW / "telegram-sim-runs"
TMP_ROOT = Path("/tmp/opencode/lp-combined-354-final-visual-accept-01/checkup-runs")
for _p in (PNG, JSON_DIR, RAW, CHECKS_DIR, RUN_PACKAGE, TMP_ROOT):
    _p.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="lp-tg-checkup-", dir=str(TMP_ROOT)))

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
CHAT = int(DEFAULT_CHAT)
KEY = "prompts.checkup_system_prompt"
BLOCK = "checkup.base.system"
REPO = "Henry-Case-dev/adminbot"
DEPLOYED = "d" * 40
CHECKOUT = "c" * 40
PATH = "services/mca_watchdog.py"
TOOL_MARKER = "STRUCTURED_TOOL_RAW_MARKER_DO_NOT_DUMP"

LOCAL_PROMPT = (
    "СОХРАНЁННЫЙ ЧАТОВЫЙ ПРОМПТ ЧЕКАПА (TELEGRAM):\n"
    "Опиши состояние коротко, по-человечески, своим тоном.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
GLOBAL_PROMPT_2 = (
    "ОБНОВЛЁННЫЙ ГЛОБАЛЬНЫЙ ПРОМПТ ЧЕКАПА (TELEGRAM):\n"
    "Новая редакция после наследования; форма и тон — из этого текста.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
CHAT_FINAL = (
    "Проверил состояние: критичных ошибок не видно. "
    "Сон для этого чата выключен, а один запуск пропущен по бюджету."
)
INHERIT_FINAL = (
    "Короткий отчёт по глобальной редакции: служба на связи, "
    "инцидентов в свежем окне нет."
)
GLOBAL2_FINAL = (
    "Ответ после смены глобального промпта: состояние стабильное, "
    "замечаний к памяти нет."
)
RESTORED_FINAL = (
    "Снова действует чатовая редакция: коротко и по-человечески, "
    "критичных проблем не найдено."
)
FORBIDDEN_FINAL = (
    "STRUCTURED_TOOL_RAW_MARKER", "raw_field", "gate_disabled",
    "budget_skip", "dream_gate_disabled_skips", "dream_budget_skipped",
    "{\"", "\"status\"", "provider_preview", "probe_internal_error",
)

CHECKS: list[dict] = []
CAPTURED: dict = {}


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:600]}", flush=True)
    return ok


class Checks:
    pass


def plain(text: str) -> str:
    raw = re.sub(r"<[^>]+>", "", str(text or ""))
    return re.sub(r"\s+", " ", raw).strip()


def has_forbidden_final(text: str):
    value = str(text or "")
    for token in FORBIDDEN_FINAL:
        if token in value:
            return token
    return None


class ReaderStub:
    """External source-read boundary only: fixed evidence-contract payload."""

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
                             "progress_id": "srp_tg"},
            "not_checked": {},
            "raw_field": TOOL_MARKER,
        }


class ProviderStub:
    """Deterministic model boundary (not a real model; no network)."""

    def __init__(self, final_text: str):
        self.final_text = final_text
        self.chat_calls = []
        self.generate_calls = []
        self.tool_schemas = []
        self._round = 0

    async def generate_chat(self, messages, *, tools=None, **kwargs):
        from services.llm_client import LLMChatResult, LLMToolCall
        self.chat_calls.append(copy.deepcopy(messages))
        self.tool_schemas.append(copy.deepcopy(tools))
        self._round += 1
        if self._round == 1:
            call = LLMToolCall(
                id="call_1", name="inspect_runtime",
                arguments=json.dumps(
                    {"probe": "memory.health", "scope": "current_chat"},
                    ensure_ascii=False))
            return LLMChatResult(content=None, tool_calls=[call],
                                 finish_reason="tool_calls")
        return LLMChatResult(content=self.final_text, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, **kwargs):
        self.generate_calls.append(copy.deepcopy(messages))
        return self.final_text


class FetcherStub:
    last_state = "ok"
    last_journal_state = "ok"
    last_used_fallback = False

    def __init__(self, text: str):
        self.text = text

    async def fetch(self):
        return self.text, False


RECORDED_CHECKS_IN_RUN: list[str] = []


async def main() -> int:
    from services import checkup_service as svc_mod
    from handlers import checkup as checkup_mod

    # Deterministic, internal-only composition seams (no real model network).
    async def _owner_block(_chat_id):
        return ""

    async def _passthrough_style(text, chat_id):
        return text

    svc_mod.speech_owner_block = _owner_block
    svc_mod.CheckupService._apply_outbound_style = staticmethod(_passthrough_style)

    app, cache, conn, journal, reset, prp_mod = build_stand(WORKTREE, None)
    await cache.init()
    await reset()
    # Explicit test-stand cooldown 0 so sequential state checks in the same
    # chat are not throttled; product cooldown logic itself remains active.
    await cache.set("limits.checkup_cooldown_seconds", 0, "limits")
    conn.ensure_profile(CHAT)

    owner_prompt = cp.CHECKUP_SYSTEM_PROMPT
    owner_sha = hashlib.sha256(owner_prompt.encode("utf-8")).hexdigest()
    check("owner_factory_prompt_bytes_preserved",
          len(owner_prompt) == 3462
          and owner_sha == "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052",
          {"len": len(owner_prompt), "sha256": owner_sha})
    check("seeded_global_prompt_equals_owner_bytes",
          str(cache.get(KEY) or "") == owner_prompt,
          {"len": len(str(cache.get(KEY) or ""))})

    # Real virtual Telegram stack (external transport only; SQLite real).
    people = [
        VirtualParticipant(OWNER_ID, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(7001, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                           username="adminbot"),
    ]
    catalog = test_catalog({
        "shop.products.personality.enabled": False,
        "shop.products.task.enabled": False,
        "shop.products.moderation.enabled": False,
        "shop.products.avatar.enabled": False,
        "shop.products.image_generation.enabled": False,
        "shop.products.personality_vote.enabled": False,
    }, chat_id=CHAT, overrides={}, migration_state="applied")
    (TMP / "stack").mkdir(parents=True, exist_ok=True)
    stack = await build_virtual_stack(
        TMP / "stack", price=0, member_count=len(people),
        members={OWNER_ID: "member", 7001: "member"},
        catalog=catalog, now=NOW, participants=people, seed=42,
        owner_id=OWNER_ID)

    run = start_run(
        scenario="lp-combined-tg-checkup-prompt-states", seed=42,
        config={
            "mode": "deterministic",
            "surface": "telegram-populated-group-checkup",
            "chat_id": CHAT,
            "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
            "note": "real prompt registry/journal/CheckupService + real "
                    "Dispatcher handler checkup + virtual Telegram transport; "
                    "deterministic model provider and source-reader boundary; "
                    "local simulation, not official Telegram",
        },
        expected="Saved chat/global checkup prompt drives the real system "
                 "context and delivered Telegram report; inherit/restore "
                 "states; dream diagnostic counts truthful; no raw tool dump",
        root=TMP_ROOT,
        version={"commit": "c14067c2da9160f0bd863d94dc60af9224dfd406",
                 "tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d"})
    run.attach_session(stack.session)
    stack.run_log = run
    surfaces: dict = {}

    # Seed real memory_dream_log rows for truthful gate_disabled/budget_skip
    # diagnostics counts read by the real collector's memory.health probe.
    now_ts = int(NOW.timestamp())
    await stack.db.db.execute(
        "INSERT INTO memory_dream_log "
        "(chat_id, run_at, kind, cluster_id, source_ids, belief_id, tokens, status) "
        "VALUES (?, ?, 'skipped', ?, ?, NULL, 0, ?)",
        (CHAT, now_ts - 100, 77, "[1,2]", "budget_skip"))
    await stack.db.db.execute(
        "INSERT INTO memory_dream_log "
        "(chat_id, run_at, kind, cluster_id, source_ids, belief_id, tokens, status) "
        "VALUES (?, ?, 'skipped', NULL, NULL, NULL, 0, 'gate_disabled')",
        (CHAT, now_ts - 60))
    await stack.db.db.commit()
    diag_counts = await memory_diagnostics.memory_health_diagnostics(
        stack.db, chat_id=CHAT, now_ts=now_ts, flags={
            "memory.dream_enabled": False},
        vector_runtime=False)
    surfaces["dream_diagnostics"] = {
        "dream_gate_disabled_skips":
            diag_counts.get("counts", {}).get("dream_gate_disabled_skips"),
        "dream_budget_skipped":
            diag_counts.get("counts", {}).get("dream_budget_skipped"),
        "dream_legacy_gate_skips":
            diag_counts.get("counts", {}).get("dream_legacy_gate_skips"),
        "dream_skipped_by_status":
            diag_counts.get("counts", {}).get("dream_skipped_by_status"),
    }
    check("dream_diagnostics_counts_truthful",
          surfaces["dream_diagnostics"]["dream_gate_disabled_skips"] == 1
          and surfaces["dream_diagnostics"]["dream_budget_skipped"] == 1
          and surfaces["dream_diagnostics"]["dream_legacy_gate_skips"] == 0,
          surfaces["dream_diagnostics"])

    # Simulate a Telegram transport without sendRichMessage support so the
    # real handler exercises its documented plain-text fallback; the text is
    # then recorded by the virtual Telegram session and rendered by the viewer.
    async def _rich_unsupported(*args, **kwargs):
        raise RuntimeError("sendRichMessage unsupported in local simulation transport")
    stack.bot.send_rich_message = _rich_unsupported

    # Real ToolRouter + real DiagnosticCollector + deterministic external
    # source-reader/log-fetcher boundary.
    reader = ReaderStub()
    fetcher = FetcherStub("ERROR watchdog.jobs stuck in queue\n"
                          "Traceback: sample synthetic diagnostic line")
    collector = DiagnosticCollector(
        deps=ProbeDeps(db=stack.db, memory=None, logs_fetcher=fetcher,
                       status=None),
        limits=ProbeLimits.from_env())
    router = ToolRouter(ToolDeps(
        search=SimpleNamespace(), memory=SimpleNamespace(), aliases=None,
        source_reader=reader, diagnostics=collector, db=stack.db))

    checkup_mod.checkup_router._parent_router = None
    dispatcher = Dispatcher()
    dispatcher.include_router(checkup_mod.checkup_router)
    open_checks = len(run.checks)

    saved_prompt_spec = pr.by_pg_key(KEY)
    local_rev = None
    message_cursor = [500]
    update_cursor = [7000]

    async def run_checkup_state(label: str, provider: ProviderStub,
                                expected_system_prefix: str,
                                expect_local_absent: str | None = None):
        service = svc_mod.CheckupService(
            provider, db=stack.db, memory=None, metrics_enabled=False)
        checkup_mod.setup_checkup(service, fetcher, db=stack.db,
                                  diagnostics=collector)
        checkup_mod.setup_checkup_tool_router(router)
        message_cursor[0] += 1
        msg_id = message_cursor[0]
        update_cursor[0] += 1
        user = User(id=OWNER_ID, is_bot=False, first_name="Владелец",
                    username="owner")
        msg = Message(
            message_id=msg_id, date=NOW,
            chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
            from_user=user, text="чекап")
        run.event("user_message", source="virtual_participant",
                  user_id=OWNER_ID, name="Владелец", message_id=msg_id,
                  text="чекап")
        before_messages = len(stack.session.messages)
        await dispatcher.feed_update(stack.bot, Update(
            update_id=update_cursor[0], message=msg))
        new_messages = [dict(m) for m in stack.session.messages[before_messages:]]
        bot_messages = [m for m in new_messages
                        if str(m.get("text") or "").strip()]
        report_msgs = [m for m in bot_messages
                       if str(m.get("text") or "").strip() == provider.final_text]
        check(f"checkup.{label}.delivered_exact_final_message",
              len(report_msgs) == 1, {
                  "new_messages": [str(m.get("text") or "")[:200]
                                   for m in new_messages],
                  "expected": provider.final_text[:200]})
        first_messages = (provider.chat_calls[0] if provider.chat_calls
                          else provider.generate_calls[0]
                          if provider.generate_calls else [])
        system = next((str(m.get("content") or "") for m in first_messages
                       if isinstance(m, dict) and m.get("role") == "system"), "")
        user_content = "\n".join(
            str(m.get("content") or "") for m in first_messages
            if isinstance(m, dict) and m.get("role") == "user")
        tool_contents = [str(m.get("content") or "")
                         for msgs in provider.chat_calls
                         for m in msgs
                         if isinstance(m, dict) and m.get("role") == "tool"]
        delivered = str(report_msgs[0].get("text") or "") if report_msgs else ""
        check(f"checkup.{label}.system_starts_saved_prompt_bytes",
              bool(system) and system.startswith(expected_system_prefix),
              {"system_len": len(system),
               "expected_prefix_len": len(expected_system_prefix),
               "system_head": system[:120]})
        if expect_local_absent:
            check(f"checkup.{label}.no_other_layer_prompt_leak",
                  expect_local_absent not in system,
                  {"forbidden_prefix": expect_local_absent[:60]})
        tool_joined = "\n".join(tool_contents)
        check(f"checkup.{label}.tool_schema_and_model_tool_round",
              len(provider.chat_calls) >= 2
              and any(((s or {}).get("function") or {}).get("name")
                      == "inspect_runtime"
                      for s in (provider.tool_schemas[0] or []))
              and any("memory:health" in t for t in tool_contents),
              {"chat_rounds": len(provider.chat_calls),
               "schemas": [((s or {}).get("function") or {}).get("name")
                           for s in (provider.tool_schemas[0] or [])],
               "tool_contents_len": [len(t) for t in tool_contents]})
        check(f"checkup.{label}.model_saw_dream_diagnostics_facts",
              "dream_gate_disabled_skips" in tool_joined
              and "dream_budget_skipped" in tool_joined
              and "memory:health" in user_content,
              {"user_content_has_memory_health":
                  "memory:health" in user_content,
               "tool_has_gate_disabled": "gate_disabled" in tool_joined,
               "tool_has_budget_skip": "budget_skip" in tool_joined,
               "tool_has_gate_disabled_count":
                   "dream_gate_disabled_skips" in tool_joined,
               "tool_has_budget_skip_count":
                   "dream_budget_skipped" in tool_joined,
               "tool_head": tool_joined[:400]})
        bad = has_forbidden_final(delivered)
        check(f"checkup.{label}.delivered_no_raw_tool_dump_or_enums",
              bool(delivered) and bad is None
              and TOOL_MARKER not in delivered
              and "{" not in delivered and "}" not in delivered,
              {"delivered": delivered[:400], "forbidden_token": bad,
               "raw_marker": TOOL_MARKER in delivered})
        captured = {
            "system_head": system[:400],
            "system_len": len(system),
            "system_sha16": hashlib.sha256(system.encode()).hexdigest()[:16],
            "delivered": delivered,
            "model_rounds": len(provider.chat_calls),
            "reader_calls": [dict(c) for c in reader.calls[-2:]],
            "user_content_has_dream_diagnostics":
                ("dream_gate_disabled_skips" in tool_joined
                 or "gate_disabled" in tool_joined),
            "tool_len": len(tool_joined),
            "tool_has_dream_diagnostics_counts":
                "dream_gate_disabled_skips" in tool_joined
                and "dream_budget_skipped" in tool_joined,
            "tool_has_enums": ("gate_disabled" in tool_joined
                               and "budget_skip" in tool_joined),
            "tool_head": tool_joined[:1200],
            "telegram_message_ids": [m.get("message_id") for m in new_messages],
        }
        surfaces[label] = captured
        run.check(f"checkup.{label}.delivered",
                  expected=provider.final_text,
                  actual=delivered, ok=delivered == provider.final_text)
        return captured

    try:
        # 1) Chat own saved prompt
        res_local = await prp.write_prompt_values(
            [prp.PromptWriteItem(block_id=BLOCK, text=LOCAL_PROMPT)],
            scope="chat", chat_id=CHAT, cache=cache, store=journal,
            actor=str(OWNER_ID), reason="evidence_chat_prompt",
            kind="manual_edit")
        check("chat_local_prompt_saved_through_real_service",
              KEY in (res_local.get("applied") or []),
              res_local.get("prompt_snapshots"))
        local_rev = (res_local.get("prompt_snapshots") or [{}])[0].get(
            "revision_id")
        surfaces["local_revision"] = local_rev
        max_symbols = str(hot.get("limits.checkup_max_symbols", 3000))
        expected_local = LOCAL_PROMPT.replace("{max_symbols}", max_symbols)
        expected_owner = owner_prompt.replace("{max_symbols}", max_symbols)
        expected_global2 = GLOBAL_PROMPT_2.replace("{max_symbols}", max_symbols)
        await run_checkup_state("chat_own", ProviderStub(CHAT_FINAL),
                                expected_local, expected_owner)
        local_saved = await chat_params.get_chat_param(CHAT, KEY, None)
        check("chat_own_saved_local_prompt_exact",
              str(local_saved or "") == LOCAL_PROMPT,
              {"len": len(str(local_saved or "")),
               "profile_override_equal":
                   str((conn.chat_profiles.get(CHAT) or {}).get("chat_params", {}).get("overrides", {}).get(KEY, ""))
                   == LOCAL_PROMPT})

        # 2) Inherit true global
        removed = await prp.remove_prompt_override(
            BLOCK, chat_id=CHAT, actor=OWNER_ID, cache=cache, store=journal,
            pg=cache.pg)
        view_inh = await prp.list_versions(
            BLOCK, scope="chat", chat_id=CHAT, cache=cache, store=journal,
            actor=str(OWNER_ID))
        check("chat_inherit_true_global_state",
              bool(removed)
              and view_inh.get("effective_origin") == "global"
              and view_inh.get("effective_status") == "matched",
              {k: view_inh.get(k) for k in (
                  "effective_origin", "effective_status",
                  "effective_revision_id", "effective_content_hash")})
        await run_checkup_state("inherit_global", ProviderStub(INHERIT_FINAL),
                                expected_owner, LOCAL_PROMPT)

        # 3) Global edit after inherit reaches chat immediately
        res_global2 = await prp.write_prompt_values(
            [prp.PromptWriteItem(block_id=BLOCK, text=GLOBAL_PROMPT_2)],
            scope="global", chat_id=None, cache=cache, store=journal,
            actor=str(OWNER_ID), reason="evidence_global_edit",
            kind="manual_edit")
        check("global_edit_saved_through_real_service",
              KEY in (res_global2.get("applied") or []),
              res_global2.get("prompt_snapshots"))
        await run_checkup_state("global_edited", ProviderStub(GLOBAL2_FINAL),
                                expected_global2, LOCAL_PROMPT)

        # 4) Restore saved local version (chat override only, global kept)
        restored = await prp.activate_revision(
            BLOCK, local_rev, scope="chat", chat_id=CHAT, actor=OWNER_ID,
            cache=cache, store=journal)
        check("restore_local_activates_chat_override_only",
              restored.get("applied") is True
              and restored.get("scope") == "chat"
              and str(cache.get(KEY) or "") == GLOBAL_PROMPT_2,
              {"applied": restored.get("applied"),
               "scope": restored.get("scope"),
               "activation_kind": restored.get("activation_kind")})
        await run_checkup_state("restored_local", ProviderStub(RESTORED_FINAL),
                                expected_local, GLOBAL_PROMPT_2)

        # Prompt bytes / readback exactness and no Telegram history/restore UI
        artifact = await prompt_readback.load_artifact(BLOCK, CHAT, cache=cache)
        check("prompt_readback_effective_matches_restored_local_bytes",
              artifact is not None and artifact.text == LOCAL_PROMPT,
              {"chars": len(getattr(artifact, "text", "") or "")})
        check("owner_factory_prompt_bytes_unchanged_after_states",
              len(cp.CHECKUP_SYSTEM_PROMPT) == 3462
              and hashlib.sha256(cp.CHECKUP_SYSTEM_PROMPT.encode("utf-8")).hexdigest()
              == "3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052",
              {"len": len(cp.CHECKUP_SYSTEM_PROMPT)})
        check("global_prompt_exact_after_restore",
              str(cache.get(KEY) or "") == GLOBAL_PROMPT_2,
              {"global_len": len(str(cache.get(KEY) or ""))})
        # Confirm no Telegram prompt-library edit/history/409 UI surface.
        handlers_dir = WORKTREE / "handlers"
        surface_hits = []
        for path in sorted(handlers_dir.glob("*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            for needle in ("activate_revision", "remove_prompt_override",
                           "prompts/.*activate", "operation_id_conflict"):
                if re.search(needle, text):
                    surface_hits.append({"file": path.name, "needle": needle})
        check("no_telegram_prompt_history_or_409_ui_surface",
              not surface_hits, surface_hits)
    finally:
        try:
            await stack.close()
        except Exception:
            pass

    scenario_checks = [c for c in CHECKS]
    for item in scenario_checks:
        run.check(item["check"], expected=True,
                  actual=item["detail"] if not item["ok"] else True,
                  ok=item["ok"])
    verdict = "PASS" if all(c["ok"] for c in scenario_checks) else "FAIL"
    summary = run.finish(verdict, virtual_state=stack.session.export_state())
    dest = RUN_PACKAGE / run.run_id
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("run.json", "summary.json", "events.jsonl",
                     "final_state.json", "timeline.md"):
        src = run.directory / filename
        if src.exists():
            shutil.copy2(src, dest / filename)
    out = {
        "surface": "real CheckupService + prompt registry/journal + "
                   "handlers.checkup Dispatcher + virtual Telegram transport "
                   "+ local read-only viewer (NOT official Telegram; "
                   "deterministic model provider boundary)",
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "version": "2.58.352",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_id": run.run_id,
        "verdict": verdict,
        "summary": summary,
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "checks_failed": [c for c in CHECKS if not c["ok"]],
        "checks": CHECKS,
        "captured": surfaces,
    }
    (JSON_DIR / "telegram_checkup_checks.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (CHECKS_DIR / "telegram-checkup.txt").write_text(
        "Telegram checkup/prompt-inheritance simulator checks — "
        "LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01\n"
        "candidate=c14067c2da9160f0bd863d94dc60af9224dfd406 "
        "tree=ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d\n"
        f"total={len(CHECKS)} passed={out['checks_passed']} "
        f"failed={len(out['checks_failed'])} run_id={run.run_id}\n"
        + "".join(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}: "
                  f"{str(c['detail'])[:500]}\n" for c in CHECKS),
        encoding="utf-8")
    print(f"TELEGRAM_CHECKUP_CHECKS total={len(CHECKS)} "
          f"passed={out['checks_passed']} failed={len(out['checks_failed'])} "
          f"run_id={run.run_id}")
    for c in CHECKS:
        if not c["ok"]:
            print("FAIL", c["check"], str(c["detail"])[:500])
    return 0 if not out["checks_failed"] else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    raise SystemExit(asyncio.run(main()))
