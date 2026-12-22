"""Real product Stack/Dispatcher simulator for R06 scenario evidence.

Uses the existing virtual Telegram stack (real aiogram Bot/Dispatcher,
handlers/direct_chat.py, handlers/shop_panel.py, SQLite stores, shop
orders/ledger/worker and the real PersonalityEffect) with only external
Telegram transport, clock and model boundary isolated.  No second product
runtime is introduced.
"""
from __future__ import annotations

import copy
import json
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

from aiogram.types import Chat, Message, User

from config.settings import settings
from handlers import shop_panel as panel_handler
from handlers.direct_chat import setup_direct_chat
from handlers.shop_service_cancel import execute_service_request
from services import chat_params, hot_config as hot
from services import prompt_composer as pc
from services import shop_personality_session as sps
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.shop_catalog import ProductKey
from services.shop_personality_effect import PersonalityEffect
from services.summary_aliases import AliasResolver
from tests.support.r06_personality_sim import (
    BASE_CORE, BUYERS, ROLES, CacheSimulator, Completion, RoleStore,
)
from tests.support.virtual_semantic import SQLiteHistoryMemory
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER, DEFAULT_CHAT, make_stack,
)

CHAT_X = int(DEFAULT_CHAT)
CHAT_Y = -100777002


class MarkerCache:
    def __init__(self):
        self.markers: dict[str, str] = {}

    async def get_update_marker(self, key: str, ttl_seconds=None):
        return self.markers.get(key)

    async def set_update_marker(self, key: str, value: str, ttl_seconds=None):
        self.markers[key] = value
        return True


class RouteLLM:
    """External model boundary: records actual product payloads and returns
    route-appropriate synthetic completions (never decides product state)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.l1_action = "reply"
        self.l1_request_kind = "ordinary"
        self.l1_service_id = ""
        self.l1_service_params: dict = {}
        self.l1_reaction = None
        self.l1_delivery = "plain"
        self.l1_target_user_id = None
        self.l1_target_message_id = None
        self.response_text = "Готовый ответ в действующем чате."
        self.continuation_text = " Продолжение ответа."
        self.finish_first = "stop"
        self.short_reply_text = "Короткая реплика в действующей роли."
        self.summary_text = "Итог обсуждения."
        self.factcheck_text = "Проверенный ответ."
        self.checkup_text = "Отчёт чекапа: два таймаута."
        self.nostalgia_text = "Вспомнил, как всё тогда было."
        self.fail_all = False
        self.fail_steps: set[str] = set()
        self.scripts: list[str] = []
        self._continuation_done: set[str] = set()
        self._metadata_calls = 0

    def reset(self) -> None:
        self.calls.clear()
        self.l1_action = "reply"
        self.l1_request_kind = "ordinary"
        self.l1_service_id = ""
        self.l1_service_params = {}
        self.l1_reaction = None
        self.l1_delivery = "plain"
        self.l1_target_user_id = None
        self.l1_target_message_id = None
        self.response_text = "Готовый ответ в действующем чате."
        self.continuation_text = " Продолжение ответа."
        self.finish_first = "stop"
        self.short_reply_text = "Короткая реплика в действующей роли."
        self.summary_text = "Итог обсуждения."
        self.factcheck_text = "Проверенный ответ."
        self.checkup_text = "Отчёт чекапа: два таймаута."
        self.nostalgia_text = "Вспомнил, как всё тогда было."
        self.fail_all = False
        self.fail_steps = set()
        self.scripts.clear()
        self._continuation_done.clear()
        self._metadata_calls = 0

    def next_script(self, text: str) -> None:
        self.scripts.append(str(text))

    def _plan(self) -> dict:
        return {
            "action": str(self.l1_action or "reply"),
            "reaction": self.l1_reaction,
            "response_act": "answer", "extent": "auto", "tone": "inherit",
            "emotional_mirroring": "none", "structure": "chat",
            "delivery_hint": str(self.l1_delivery or "plain"),
            "tool_policy": "none", "capabilities_needed": [],
            "needs_clarification": False, "clarification_target": None,
            "confidence": 0.9,
            "delivery": str(self.l1_delivery or "plain"),
            "target_user_id": self.l1_target_user_id,
            "target_message_id": self.l1_target_message_id,
            "request_kind": str(self.l1_request_kind or "ordinary"),
            "service_id": str(self.l1_service_id or ""),
            "service_params": dict(self.l1_service_params or {}),
        }

    def _system_of(self, messages) -> str:
        return "\n".join(str(m.get("content") or "") for m in (messages or ())
                         if isinstance(m, Mapping) and m.get("role") == "system")

    def _reply(self, messages, kwargs) -> str:
        step = str(kwargs.get("step") or "")
        if self.fail_all or step in self.fail_steps:
            raise RuntimeError("simulated model failure")
        if self.scripts:
            return self.scripts.pop(0)
        system = self._system_of(messages)
        system_low = system.lower()
        user_text = "\n".join(
            str(m.get("content") or "") for m in (messages or ())
            if isinstance(m, Mapping) and m.get("role") == "user")
        if step == "l1_planner" or "ПРОФИЛЬ РЕШЕНИЙ" in system \
                or "планировщик ответа (l1)" in system_low:
            return json.dumps(self._plan(), ensure_ascii=False)
        if step == "subject_resolve":
            import re as _re
            m = _re.search(r"<original_material>(.*?)</original_material>",
                           user_text, _re.S)
            material = (m.group(1) if m else user_text).strip()
            return json.dumps({
                "subject": material, "material_part": material,
                "request_part": "", "form_request": ""},
                ensure_ascii=False)
        if step == "semantic_scope_analyze":
            import re as _re
            ids = _re.findall(r"\[([a-zA-Z0-9_-]+)\]", user_text)
            fids = [x for x in ids if x.startswith("src-")] or ["src-1"]
            blocks = _re.findall(
                r"<source_fragments>(.*?)</source_fragments>",
                user_text, _re.S)
            text = blocks[0].strip() if blocks else self.factcheck_text
            # separate bracket metadata lines from fragment text
            body = [line.strip() for line in text.splitlines()
                    if line.strip() and not line.strip().startswith("[")]
            claim_text = " ".join(body)[:500] or self.factcheck_text
            return json.dumps({
                "claims": [{
                    "fragment_ids": fids[:1], "text": claim_text,
                    "role": "fact", "claim_type": "fact",
                    "negation": None, "modality": "fact"}],
                "exclusions": [],
                "queries": [{"text": claim_text[:120], "purpose": "base",
                             "public_safe": True}],
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            import re as _re
            dm = _re.search(r"<documents>(.*?)</documents>", user_text, _re.S)
            cm = _re.search(r"<claims>(.*?)</claims>", user_text, _re.S)
            docs = json.loads(dm.group(1)) if dm else []
            claims = json.loads(cm.group(1)) if cm else []
            out = []
            for cl in claims:
                for doc in docs:
                    parts = doc.get("parts") or []
                    part = parts[0] if parts else {
                        "part_id": "part-1",
                        "text": doc.get("snippet", "")}
                    out.append({
                        "claim_id": cl.get("claim_id"),
                        "doc_id": doc.get("doc_id"),
                        "part_id": part.get("part_id", "part-1"),
                        "relation": "support", "rationale": "совпадает",
                        "quote": str(part.get("text", ""))[:120]})
            return json.dumps({"assessments": out, "documents": []},
                              ensure_ascii=False)
        if step == "stage1" and ("фактчек" in system_low
                                 or "аналитик" in system_low
                                 or "analyst" in system_low):
            return json.dumps({
                "claim": self.factcheck_text[:200],
                "findings": [{"assertion": self.factcheck_text[:160],
                              "status": "true",
                              "human_time": "недавно", "author": "источник",
                              "evidence": self.factcheck_text[:160]}],
                "verdict": self.factcheck_text[:200],
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step == "semantic_verify_writer":
            return json.dumps({"ok": True, "defects": [],
                               "segments": []})
        if step in ("temporal_verbalize", "temporal_verbalize_repair",
                    "temporal_fallback"):
            return self.factcheck_text
        if step == "l2_continuation":
            key = str(kwargs.get("correlation_id") or "")
            self._continuation_done.add(key)
            return self.continuation_text
        if str(kwargs.get("purpose") or "") == "shop_outcome_reaction":
            return self.response_text
        if str(kwargs.get("task_id") or "") == "nostalgia":
            return self.nostalgia_text
        if step in ("short_reply",):
            return self.short_reply_text
        if step in ("l2_writer", "initiative_writer",
                    "single", "l2_recovery") or "окончательное сообщение" in system_low:
            if ("фактчек" in system_low or "factcheck" in system_low) \
                    and step in ("single", "stage2", "l2_recovery"):
                return self.factcheck_text
            return self.response_text
        if "genre_nostalgia" in system_low or "ностальг" in system_low:
            return self.nostalgia_text
        if "чекап" in system_low or "checkup" in system_low:
            return self.checkup_text
        if "фактчек" in system_low or "фактчекер" in system_low:
            return self.factcheck_text
        if "напиши" in system_low or "план" in system_low:
            return json.dumps(self._plan(), ensure_ascii=False)
        return self.summary_text

    async def generate(self, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs)})
        text = self._reply(messages, kwargs)
        if kwargs.get("return_completion"):
            step = str(kwargs.get("step") or "")
            finish = "length" if (step == "l2_writer"
                                  and self.finish_first == "length"
                                  and str(kwargs.get("correlation_id") or "")
                                  not in self._continuation_done) else "stop"
            return Completion(text=text, finish_reason=finish)
        return text

    async def generate_with_metadata(self, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "metadata": True})
        step = str(kwargs.get("step") or "")
        finish = "stop"
        if step == "l2_writer" and self.finish_first == "length":
            key = str(kwargs.get("correlation_id") or "")
            if key not in self._continuation_done:
                finish = "length"
        return Completion(text=self._reply(messages, kwargs),
                          finish_reason=finish)

    async def generate_background(self, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "background": True})
        return self._reply(messages, kwargs)

    async def generate_worker(self, role, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "worker": role})
        return self._reply(messages, kwargs)

    async def generate_worker_with_metadata(self, role, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "worker": role,
                           "metadata": True})
        return Completion(text=self._reply(messages, kwargs))

    async def generate_chat(self, messages, **kwargs):
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "chat": True})
        return SimpleNamespace(text=self._reply(messages, kwargs),
                               tool_calls=())


class DeterministicRandomSource:
    """Controlled external randomness boundary (Law 12): deterministic PRNG
    replacement for the external quantum/PRNG provider.  Never decides product
    actions: it only returns fixed draws so optional random gates are not
    blocked by an unavailable external provider."""

    db = None

    def bind_db(self, db):
        self.db = db

    async def choose(self, primary, alternatives, **kwargs):
        from services.mca_random_source import PolicyChoice
        return PolicyChoice(primary=primary, selected=primary,
                            explored=False, reason="controlled",
                            source="controlled")

    async def draw_probability(self, **kwargs):
        from services.mca_random_source import DrawResult
        return DrawResult(value=0.0, source="controlled",
                          provider="controlled", draw_id="det-prob")

    async def draw_index(self, n, **kwargs):
        from services.mca_random_source import DrawResult
        return DrawResult(index=0, source="controlled", draw_id="det-idx")

    async def exploration_probability(self, *args, **kwargs):
        return 0.0

    async def fallback_enabled(self, chat_id=None):
        return True


class RealR06World:
    """One real virtual-Telegram product world; reset between variants."""

    def __init__(self, llm=None) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r06-real-", dir="/tmp/opencode"))
        self.cache = CacheSimulator()
        self.store = RoleStore(self.cache)
        self.llm = llm if llm is not None else RouteLLM()
        self.stack = None
        self.direct = None
        self.base_now = None
        self._saved: dict[str, Any] = {}
        self._marker = MarkerCache()
        self.bot_messages: list[dict] = []
        self._next_message_id = 1000

    async def __aenter__(self) -> "RealR06World":
        self.stack = await make_stack(self.tmp)
        self.base_now = int(self.stack.clock["now"])
        # Minimal external Bot API surface used by background chat actions;
        # not a product decision.
        _orig_request = self.stack.session.make_request

        async def _make_request(bot, method, timeout=None):
            if type(method).__name__ in ("SendChatAction",):
                return True
            return await _orig_request(bot, method, timeout=timeout)

        self.stack.session.make_request = _make_request
        self.stack.session.messages.clear()
        self._saved["hot"] = hot.get_config_cache()
        self._saved["chat"] = chat_params.get_chat_params_cache()
        self._saved["sps_now"] = sps._now
        try:
            from services.llm_client import get_default_chat_llm, set_default_chat_llm
            self._saved["llm"] = get_default_chat_llm()
        except Exception:
            self._saved["llm"] = None
        try:
            from services import mca_random_source as _mrs
            from services import semantic_schedule as _ss
            self._saved["mrs_service"] = _mrs._service
            self._saved["ss_source"] = getattr(_ss, "_INJECTED_SOURCE", None)
            self._det_source = DeterministicRandomSource()
            _mrs._service = self._det_source
            _ss.set_source(self._det_source)
        except Exception:
            self._saved["mrs_service"] = None
            self._saved["ss_source"] = None
        import os
        self._saved["composer_env"] = os.environ.get("UNIFIED_COMPOSER_ENABLED")
        os.environ["UNIFIED_COMPOSER_ENABLED"] = "1"
        hot.set_config_cache(self._hot())
        chat_params.set_chat_params_cache(self.cache)
        sps._now = lambda: float(self.stack.clock["now"])
        try:
            from services.llm_client import set_default_chat_llm
            set_default_chat_llm(self.llm)
        except Exception:
            pass
        effect = PersonalityEffect(
            db=self.stack.db, overrides=self.store,
            now_fn=lambda: datetime.fromtimestamp(
                int(self.stack.clock["now"]), tz=timezone.utc))
        self.personality_effect = effect
        self._active_orders: dict[int, str] = {}
        self.stack.effects.register(ProductKey.PERSONALITY, effect.handler)
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(self.stack.service)
        self._wire_direct()
        self._wire_handlers()
        return self

    def _hot(self) -> Any:
        return type("Hot", (), {
            "values": {
                "character.core": {
                    "enabled": True, "detail_level": "full",
                    "full_text": BASE_CORE, "compact_text": BASE_CORE,
                },
                "character.expression": {
                    "enabled": True, "profanity": "off", "wit": "none",
                    "sharpness": "soft", "verbosity": "normal",
                },
                "flags.unified_composer_enabled": True,
                "flags.character_core_enabled": True,
                "flags.speech_style_policy_enabled": True,
                "flags.persona_enabled": True,
                "flags.character_layers_enabled": True,
                "flags.humor_library_enabled": False,
                "flags.humor_craft_enabled": False,
                "flags.expression_examples_enabled": False,
                "flags.smart_verbalizer_modes_enabled": False,
                "flags.response_plan_enabled": True,
                "flags.direct_chat_botword_enabled": True,
                "flags.summary_enabled": True,
                "flags.factcheck_enabled": True,
                "flags.checkup_enabled": True,
                "flags.youtube_enabled": True,
                "flags.video_summary_enabled": True,
                "flags.search_enabled": True,
                "flags.webpage_enabled": True,
                "flags.shop_enabled": True,
                "flags.initiative_enabled": True,
                "flags.initiative_observer_enabled": True,
                "flags.intent_decision_enabled": True,
                "flags.memory_nostalgia_enabled": True,
                "flags.nostalgia_enabled": True,
                "memory.nostalgia_enabled": True,
                "memory.random_enabled": True,
                "memory.random_uses_conversation_variant": True,
                "random.uses.conversation_variant": True,
                "flags.search_enabled": True,
                "flags.webpage_enabled": True,
                "flags.youtube_enabled": True,
                "prompts.checkup_system_prompt": "CHECKUP BASE {max_symbols}",
                "prompts.checkup_system_prompt": "CHECKUP BASE {max_symbols}",
            },
            "get": lambda self, key, default=None: self.values.get(key, default),
            "get_config_cache": lambda self: self,
        })()

    def _wire_direct(self) -> None:
        self.direct = DirectChatService(
            SQLiteHistoryMemory(self.stack.db), self.stack.db, self.llm,
            AliasResolver("{}"), bot_id=self.stack.bot.id,
            bot_username="adminbot",
            throttle=DirectChatThrottle(1000, 0.0), tool_router=None,
            cache=self._marker,
            pending_session=panel_handler.try_pending_session,
            service_request=execute_service_request)
        setup_direct_chat(self.direct, self.stack.bot.id, "adminbot")

    def _wire_handlers(self) -> None:
        import handlers.summary as summary_h
        import handlers.checkup as checkup_h
        import handlers.factcheck as factcheck_h
        class _Gen:
            def __init__(self, world): self.world = world; self.calls = []
            async def generate_and_send(self, chat_id, manual=False, focus=None,
                                        trigger_message_id=None):
                self.calls.append({"chat_id": chat_id, "manual": manual,
                                   "focus": focus,
                                   "trigger": trigger_message_id})
                return True
        self.summary_generator = _Gen(self)
        summary_h.setup_summary(self.summary_generator, db=self.stack.db,
                                aliases=AliasResolver("{}"),
                                bot_id=self.stack.bot.id)
        from services.checkup_service import CheckupService
        checkup_service = CheckupService(self.llm, db=self.stack.db,
                                         memory=None, metrics_enabled=False)
        fetcher = SimpleNamespace(fetch=self._checkup_fetch,
                                  last_state="ok",
                                  last_journal_state="ok")
        checkup_h.setup_checkup(checkup_service, fetcher,
                                db=self.stack.db, diagnostics=False)
        from services.factcheck_service import FactCheckService
        from services.factcheck_orchestrator import bind_runtime
        class _Agg:
            async def search(self, query, limit=None): return ""
            async def search_relevant(self, query, limit=None, **kw): return ""
        fact_service = FactCheckService(_Agg(), self.llm, memory=None,
                                        tool_router=None)
        factcheck_h.setup_factcheck(fact_service, db=self.stack.db)
        bind_runtime(db=self.stack.db, service=fact_service)

    async def _checkup_fetch(self):
        return "ERROR timeout one\nERROR timeout two", False

    async def __aexit__(self, *exc) -> None:
        try:
            panel_handler.shop_panel_router._parent_router = None
            panel_handler._panel_service = None
            setup_direct_chat(None, None, None)
        except Exception:
            pass
        try:
            from services.factcheck_orchestrator import bind_runtime
            bind_runtime(db=None, service=None)
        except Exception:
            pass
        try:
            import handlers.factcheck as fh
            import handlers.summary as sh
            fh._service = None
            sh._generator = None
        except Exception:
            pass
        hot.set_config_cache(self._saved.get("hot"))
        chat_params.set_chat_params_cache(self._saved.get("chat"))
        sps._now = self._saved.get("sps_now", time.time)
        import os as _os
        if self._saved.get("composer_env") is None:
            _os.environ.pop("UNIFIED_COMPOSER_ENABLED", None)
        else:
            _os.environ["UNIFIED_COMPOSER_ENABLED"] = str(
                self._saved.get("composer_env"))
        try:
            from services import mca_random_source as _mrs
            from services import semantic_schedule as _ss
            _mrs._service = self._saved.get("mrs_service")
            if self._saved.get("ss_source") is None:
                _ss.reset_source()
            else:
                _ss.set_source(self._saved.get("ss_source"))
        except Exception:
            pass
        try:
            from services.llm_client import set_default_chat_llm
            set_default_chat_llm(self._saved.get("llm"))
        except Exception:
            pass
        pc.reset_state()
        if self.stack is not None:
            await self.stack.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def reset(self) -> None:
        pc.reset_state()
        self.cache.storage.clear()
        self.cache.fail_checked = False
        self.cache.fail_fresh = False
        self.cache.fail_read_raises = False
        self.cache.delay_fresh = 0.0
        self.cache.calls.clear()
        self.cache.ensure(CHAT_X)
        self.cache.ensure(CHAT_Y)
        self.stack.clock["now"] = self.base_now
        self.stack.session.messages.clear()
        for attr in ("edited_messages", "media_sent", "callback_answers",
                     "invoices", "rich_messages", "edited_markups",
                     "deleted", "pinned", "unpins"):
            bucket = getattr(self.stack.session, attr, None)
            if isinstance(bucket, list):
                bucket.clear()
            elif isinstance(bucket, set):
                bucket.clear()
        self._marker.markers.clear()
        if hasattr(self.llm, "reset"):
            try:
                self.llm.reset()
            except Exception:
                pass
        self.summary_generator.calls.clear()
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(self.stack.service)
        self._wire_direct()

    def _llm_calls(self) -> list[dict]:
        calls = getattr(self.llm, "calls", None)
        return list(calls) if isinstance(calls, list) else []

    def dt(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    async def activate(self, role_id: str, *, buyer: int = DEFAULT_BUYER,
                       duration: int = 3600, chat_id: int = CHAT_X,
                       free: bool = False) -> Mapping | None:
        """Activate role through the real shop; O clears/keeps base."""
        # End a prior paid personality only in the SAME chat before buying
        # the next one (per-chat order tracking).
        active_orders = getattr(self, "_active_orders", None)
        if active_orders is None:
            active_orders = self._active_orders = {}
        prev_id = active_orders.pop(int(chat_id), None)
        if prev_id:
            try:
                prev = self.stack.orders.store.get(prev_id)
                if prev is not None:
                    await self.personality_effect.cancel(
                        prev, reason="r06_switch", actor_source="shop_panel")
                    fresh = self.stack.orders.store.get(prev_id)
                    if fresh is not None and str(
                            getattr(fresh.status, "value", fresh.status)
                    ) == "delivered":
                        self.stack.orders.cancel_active_session(
                            fresh.order_id, expected_version=fresh.version,
                            idempotency_key=(
                                f"r06-switch:{fresh.order_id}:{fresh.version}"),
                            reason="r06_switch")
            except Exception:
                pass
        if role_id == "O":
            self.cache.ensure(chat_id)["overrides"].pop(
                "shop.personality", None)
            pc.reset_state()
            return None
        if chat_id != CHAT_X:
            # Isolated second chat: same authoritative overlay document via
            # existing session builder (shop catalog is scoped to X).
            from services.shop_personality_session import build_override
            doc = build_override(
                order_id=f"y-{role_id}-{self.stack.clock['now']}",
                directive_id=f"ydir-{role_id}", core_text=ROLES[role_id],
                expires_at=float(self.stack.clock["now"]) + duration,
                revision=1, chat_id=chat_id)
            await self.store.apply(chat_id, doc)
            pc.reset_state()
            return doc
        res = await self.stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=int(buyer), chat_id=int(chat_id),
            now=self.dt(), duration_seconds=int(duration),
            target={"text": ROLES[role_id]})
        self._active_orders[int(chat_id)] = res.order.order_id
        if res.invoice is not None:
            pay = await self.stack.service.handle_successful_payment(
                payer_user_id=int(buyer), chat_id=int(chat_id),
                currency="XTR", total_amount=int(res.invoice.amount_xtr),
                invoice_payload=res.invoice.payload,
                charge_id=f"r06-{res.order.order_id}",
                paid_at=self.dt(), now=self.dt())
            if not pay.enqueued and pay.outcome not in ("replayed",):
                raise RuntimeError(f"payment not enqueued: {pay.reason}")
            worker = await self.stack.run_shop_worker()
            if not any(r.status == "completed" for r in worker):
                raise RuntimeError(f"shop effect failed: {worker}")
        else:
            await self.stack.run_shop_worker()
        return await self.store.get(chat_id)

    def clear_role(self, chat_id: int = CHAT_X) -> None:
        # External storage mutation only: keep composer's pinned turn refs
        # (same as R06World), so one pinned response snapshot stays stable
        # after a cancel until a new run/response id is used.
        self.cache.ensure(chat_id)["overrides"].pop("shop.personality", None)

    def participant_overlay(self, chat_id: int, user_id: int, text: str) -> dict:
        from services.shop_personality_session import (
            build_override, personality_user_key,
        )
        doc = build_override(
            order_id=f"part-{user_id}", directive_id=f"pdir-{user_id}",
            core_text=text,
            expires_at=float(self.stack.clock["now"]) + 3600,
            revision=1, chat_id=chat_id)
        doc["target_user_id"] = int(user_id)
        self.cache.ensure(chat_id)["overrides"][
            personality_user_key(user_id)] = copy.deepcopy(doc)
        pc.reset_state()
        return doc

    def role_of(self, chat_id: int = CHAT_X) -> str:
        raw = self.cache.ensure(chat_id)["overrides"].get("shop.personality")
        doc = sps.active_personality(raw, now=float(self.stack.clock["now"]))
        text = sps.core_text_of(doc) if doc is not None else BASE_CORE
        for rid, value in ROLES.items():
            if value == text:
                return rid
        return "MIXED"

    def make_message(self, user_id: int, text: str, *, message_id: int | None = None,
                     chat_id: int = CHAT_X, reply_to=None,
                     photo=None, caption=None, forward_origin=None,
                     new_chat_members=None, left_chat_member=None,
                     message_thread_id=None, is_topic_message=None):
        if message_id is None:
            self._next_message_id += 1
            message_id = self._next_message_id
        return Message(
            message_id=int(message_id), date=self.dt(),
            chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
            from_user=User(id=int(user_id), is_bot=False,
                           first_name=f"U{int(user_id)}",
                           username=f"u{int(user_id)}"),
            text=text if caption is None else None,
            caption=caption,
            reply_to_message=reply_to,
            photo=photo,
            forward_origin=forward_origin,
            new_chat_members=new_chat_members,
            left_chat_member=left_chat_member,
            message_thread_id=message_thread_id,
            is_topic_message=is_topic_message)

    async def say(self, user_id: int, text: str, *, mention: bool = True,
                  message_id: int | None = None, **kwargs) -> Message:
        body = text
        if mention and "@adminbot" not in body:
            body = "@adminbot " + body
        msg = self.make_message(user_id, body, message_id=message_id,
                                **kwargs)
        await self.stack.feed(message=msg)
        return msg

    def delivered_messages(self) -> list[dict]:
        return [dict(m) for m in self.stack.session.messages]

    def last_delivered(self) -> str:
        msgs = self.stack.session.messages
        return str(msgs[-1].get("text") or "") if msgs else ""

    def provider_calls(self, *, step: str | None = None,
                       writer_contains: str | None = None) -> list[dict]:
        out = []
        for call in self._llm_calls():
            kw = call.get("kwargs") or {}
            if step is not None and str(kw.get("step") or "") != str(step):
                continue
            msgs = call.get("messages") or []
            system = "\n".join(str(m.get("content") or "") for m in msgs
                               if isinstance(m, Mapping)
                               and m.get("role") == "system")
            if writer_contains and writer_contains not in system:
                continue
            out.append(call)
        return out


    async def direct_turn(self, user_id: int, text: str, *,
                          mention: bool = True, **kwargs):
        """Run one real Direct turn through the real Dispatcher/Backend."""
        before = len(self.stack.session.messages)
        await self.say(user_id, text, mention=mention, **kwargs)
        new_msgs = self.stack.session.messages[before:]
        calls = [c for c in self._llm_calls()
                 if str((c.get("kwargs") or {}).get("module") or "direct_chat")
                 in ("direct_chat", "")]
        return {
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "messages": new_msgs,
            "calls": calls,
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
        }

    async def initiative_turn(self, *,
                              prepared_text: str | None = None,
                              trigger_kind: str = "nostalgia_due",
                              db=None,
                              use_writer: bool = True,
                              run_id: str | None = None,
                              publish_guard=None) -> dict:
        """Run the real unified initiative entry point and sender."""
        from services import mca_intents as _mi
        from services.direct_chat_service import handle_initiative
        before = len(self.stack.session.messages)
        cand = _mi.candidate_from_trigger(
            trigger_kind=trigger_kind, chat_id=CHAT_X,
            source="nostalgia" if prepared_text is not None else "observer",
            prepared_text_ref="nostalgia:test" if prepared_text is not None else None,
            reason_code="default")
        situation = _mi.InitiativeSituation(
            trigger_kind=trigger_kind, chat_id=CHAT_X)
        res = await handle_initiative(
            bot=self.stack.bot, chat_id=CHAT_X, situation=situation,
            candidates=[cand] if cand is not None else [],
            prepared_text=prepared_text, db=db,
            correlation_id=run_id,
            writer_service=self.direct if use_writer else None,
            publish_guard=publish_guard)
        new_msgs = self.stack.session.messages[before:]
        return {
            "result": res,
            "status": str((res or {}).get("status") or ""),
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls(),
        }

    async def nostalgia_turn(self, *, text: str | None = None,
                             response: str | None = None,
                             candidate: dict | None = None,
                             active: bool = True) -> dict:
        """Run the real NostalgiaWorker single-candidate path and sender."""
        from services.nostalgia_worker import NostalgiaWorker
        worker = NostalgiaWorker(
            self.stack.db, memory=None, store=None, llm=self.llm,
            bot=self.stack.bot, bot_id=self.stack.bot.id)
        worker._random = self._det_source
        if response is not None:
            self.llm.nostalgia_text = response
        if candidate is None:
            body = str(text or "Раньше мы пили чай в пятницу.")
            candidate = {
                "kind": "memory_recall", "fact_id": None,
                "weight": 0.8, "text": body,
                "year_lines": [body], "episodes": [],
                "golden_lines": [], "context_rows": [],
            }
        before = len(self.stack.session.messages)
        out = {"candidates": 0, "sent": 0, "skipped": 0, "errors": 0}
        await worker._candidate_llm_send(
            CHAT_X, int(self.stack.clock["now"]), out, active=active,
            candidate=candidate, pick_info={"mode": "conversation"},
            trigger="event")
        new_msgs = self.stack.session.messages[before:]
        return {
            "out": out,
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls(),
        }

    async def factcheck_turn(self, claim: str) -> dict:
        """Run the real factcheck handler/service and capture delivery."""
        import handlers.factcheck as fh
        from services.factcheck_service import FactCheckService

        class _Aggregator:
            async def search(self, query, limit=None):
                return "Источник: проверяемый факт подтверждён."
            async def search_relevant(self, query, limit=None, **kwargs):
                return "Источник: проверяемый факт подтверждён."

        service = FactCheckService(
            _Aggregator(), self.llm, memory=None, tool_router=None)
        fh.setup_factcheck(service, db=None)
        before = len(self.stack.session.messages)
        msg = self.make_message(
            DEFAULT_BUYER, f"фактчек: правда ли, что {claim}?")
        try:
            await fh.factcheck_handler(msg, bot=self.stack.bot)
        finally:
            fh._service = None
        new_msgs = self.stack.session.messages[before:]
        return {
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls(),
        }

    async def checkup_turn(self, *, used_fallback: bool = False) -> dict:
        """Run the real CheckupService path against the virtual world."""
        from services.checkup_service import CheckupService
        before = len(self._llm_calls())
        service = CheckupService(
            self.llm, db=None, memory=None, metrics_enabled=False)
        telemetry: dict = {}
        report = await service.checkup(
            "timeout exceeded\nsecond timeout", used_fallback,
            chat_id=CHAT_X, telemetry=telemetry, tool_runtime=None)
        return {
            "report": str(report or ""),
            "calls": self._llm_calls()[before:],
            "telemetry": telemetry,
        }

    def calls_with_writer(self, *, step: str | None = None,
                          writer: str | None = None) -> list[dict]:
        out = []
        for call in self._llm_calls():
            kw = call.get("kwargs") or {}
            if step is not None and str(kw.get("step") or "") != str(step):
                continue
            system = "\n".join(
                str(m.get("content") or "")
                for m in (call.get("messages") or [])
                if isinstance(m, Mapping) and m.get("role") == "system")
            if writer is not None and writer not in system:
                continue
            out.append({**call, "_system": system})
        return out

    def system_text(self, call: dict) -> str:
        return "\n".join(
            str(m.get("content") or "")
            for m in (call.get("messages") or [])
            if isinstance(m, Mapping) and m.get("role") == "system")


__all__ = ["CHAT_X", "CHAT_Y", "MarkerCache", "RealR06World", "RouteLLM"]
