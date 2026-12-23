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

from aiogram import Dispatcher
from aiogram.types import CallbackQuery, Chat, Message, Update, User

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
    DEFAULT_BUYER, DEFAULT_CHAT, RoleAccess, make_stack, settings_values,
)

_MISSING = object()
CHAT_X = int(DEFAULT_CHAT)
CHAT_Y = -100777002


class R06Memory(SQLiteHistoryMemory):
    """Real SQLite history window plus empty external fact/vector seams."""

    async def compress_and_purge(self, chat_id: int) -> None:
        return None

    async def search_long_term(self, chat_id: int, keywords, limit, *a, **k):
        return []

    async def vector_search(self, chat_id: int, query: str, limit: int):
        return []

    async def get_graph_facts(self, chat_id: int, rows, keywords):
        return []


class R06YoutubeEngine:
    """External transcript boundary: deterministic transcript fixtures."""

    def __init__(self, transcript: str = "00:01 Привет из видео\n00:12 Факт про пятницу"):
        self.transcript = transcript
        self.calls: list[str] = []

    async def fetch_transcript(self, video_id, *args, **kwargs):
        self.calls.append(str(video_id))
        return self.transcript


class R06WebExtractor:
    def __init__(self, text: str = "Текст веб-страницы: встреча в пятницу."):
        self.text = text
        self.fail = False
        self.fail_llm = False

    async def extract(self, url, max_symbols=None):
        if self.fail:
            from services.web_content_extractor import (
                WebContentExtractionFailedException,
            )
            raise WebContentExtractionFailedException("sim_extract_failed")
        return self.text


class R06SearchAggregator:
    def __init__(self, text: str = "Результат поиска: факт подтверждён."):
        self.text = text
        self.fail = False
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, *,
                     relevance_terms=None, timeout_budget=None,
                     trace=None):
        self.calls.append(str(query))
        if self.fail:
            from services.search_aggregator import (
                AllSearchEnginesFailedException,
            )
            raise AllSearchEnginesFailedException("search_unavailable")
        if isinstance(trace, dict):
            trace["provider"] = "sim"
            trace["attempts"] = [{
                "provider": "sim", "outcome": "ok", "reason": "",
                "latency_ms": 1,
            }]
        return self.text

    async def search_relevant(self, query, max_symbols=None, **kwargs):
        return await self.search(query, max_symbols, trace=kwargs.get("trace"))


_R06_DISPATCHER = None


def _r06_dispatcher():
    global _R06_DISPATCHER
    if _R06_DISPATCHER is not None:
        return _R06_DISPATCHER
    from handlers.summary import summary_observer_router, summary_router
    from handlers.factcheck import factcheck_router
    from handlers.search import search_router
    from handlers.youtube import youtube_router
    from handlers.web import web_router
    from handlers.checkup import checkup_router
    from handlers.direct_chat import direct_chat_router
    from handlers.voice_transcription import voice_transcription_router
    from handlers.video_download import video_download_router
    from handlers.shop_votes import shop_votes_router
    from handlers.shop import shop_router
    routers = [
        summary_observer_router, summary_router, factcheck_router,
        search_router, youtube_router, web_router, checkup_router,
        direct_chat_router, voice_transcription_router,
        video_download_router, panel_handler.shop_panel_router,
        shop_votes_router, shop_router,
    ]
    for router in routers:
        router._parent_router = None
    dp = Dispatcher()
    for router in routers:
        dp.include_router(router)
    _R06_DISPATCHER = dp
    return dp


async def _hot_set(obj, key, value):
    obj.values[key] = value
    return True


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
        self.l1_service_action = "start"
        self.l1_reaction = None
        self.l1_delivery = "plain"
        self.l1_delivery_shape = "single"
        self.l1_target_user_id = None
        self.l1_target_message_id = None
        self.l1_free_task = None
        self.l1_capabilities = []
        self.response_text = "Готовый ответ в действующем чате."
        self.continuation_text = " Продолжение ответа."
        self.finish_first = "stop"
        self.short_reply_text = "Короткая реплика в действующей роли."
        self.summary_text = "Итог обсуждения."
        self.factcheck_text = "Проверенный ответ."
        self.factcheck_verdict = "supported"
        self.checkup_text = "Отчёт чекапа: два таймаута."
        self.nostalgia_text = "Вспомнил, как всё тогда было."
        self.fail_all = False
        self.fail_steps: set[str] = set()
        self.scripts: list[str] = []
        self.summary_doc: dict | None = None
        self.summary_l1_payload: dict | None = None
        self.summary_scripts: list[str] = []
        self.summary_review_scripts: list[str] = []
        self.summary_revision_scripts: list[str] = []
        self.youtube_summary_text: str = "Выжимка видео: встреча в пятницу, таймкод 00:01."
        self.web_summary_text: str = "Выжимка страницы: встреча в пятницу."
        self.search_summary_text: str = "Результат поиска: расписание на пятницу."
        self.summary_stage1_digest: str = "# Итог\n\n- факт один\n- факт два"
        self.summary_stage1_mode: str = "serious"
        self.summary_stage1_cover: str = ""
        self.summary_review_revise_once: bool = False
        self._summary_review_revised: bool = False
        self.summary_l2_invalid_once: bool = False
        self.summary_revised_text: str = "Исправленный абзац по фактической ошибке."
        self._continuation_done: set[str] = set()
        self._metadata_calls = 0
        self.l1_response_act = "answer"
        self.l1_structure = "chat"
        self.chat_tool_script: list[dict] = []
        self.chat_final_text = ""
        self.short_reply_prefix = ""
        self.short_reply_echo_tokens = True
        self.lore_story_text = "Давным-давно в чате жил дракон."
        self.fail_l2_primary_once = False
        self.fallback_model_name = "reserve-model"

    def reset(self) -> None:
        self.calls.clear()
        self.l1_action = "reply"
        self.l1_request_kind = "ordinary"
        self.l1_service_id = ""
        self.l1_service_params = {}
        self.l1_service_action = "start"
        self.l1_reaction = None
        self.l1_delivery = "plain"
        self.l1_delivery_shape = "single"
        self.l1_target_user_id = None
        self.l1_target_message_id = None
        self.l1_free_task = None
        self.l1_capabilities = []
        self.response_text = "Готовый ответ в действующем чате."
        self.continuation_text = " Продолжение ответа."
        self.finish_first = "stop"
        self.short_reply_text = "Короткая реплика в действующей роли."
        self.summary_text = "Итог обсуждения."
        self.factcheck_text = "Проверенный ответ."
        self.factcheck_verdict = "supported"
        self.checkup_text = "Отчёт чекапа: два таймаута."
        self.nostalgia_text = "Вспомнил, как всё тогда было."
        self.fail_all = False
        self.fail_steps = set()
        self.scripts.clear()
        self.summary_doc = None
        self.summary_l1_payload = None
        self.summary_scripts.clear()
        self.summary_review_scripts.clear()
        self.summary_revision_scripts.clear()
        self.youtube_summary_text = "Выжимка видео: встреча в пятницу, таймкод 00:01."
        self.web_summary_text = "Выжимка страницы: встреча в пятницу."
        self.search_summary_text = "Результат поиска: расписание на пятницу."
        self.summary_stage1_digest = "# Итог\n\n- факт один\n- факт два"
        self.summary_stage1_mode = "serious"
        self.summary_stage1_cover = ""
        self.summary_review_revise_once = False
        self._summary_review_revised = False
        self.summary_l2_invalid_once = False
        self.summary_revised_text = "Исправленный абзац по фактической ошибке."
        self._continuation_done.clear()
        self._metadata_calls = 0
        self.l1_response_act = "answer"
        self.l1_structure = "chat"
        self.chat_tool_script.clear()
        self.chat_final_text = ""
        self.short_reply_prefix = ""
        self.short_reply_echo_tokens = True
        self.lore_story_text = "Давным-давно в чате жил дракон."
        self.fail_l2_primary_once = False
        self.fallback_model_name = "reserve-model"

    def next_script(self, text: str) -> None:
        self.scripts.append(str(text))

    def _plan(self) -> dict:
        return {
            "action": str(self.l1_action or "reply"),
            "reaction": self.l1_reaction,
            "response_act": str(self.l1_response_act or "answer"),
            "extent": "auto", "tone": "inherit",
            "emotional_mirroring": "none",
            "structure": str(self.l1_structure or "chat"),
            "delivery_hint": str(self.l1_delivery or "plain"),
            "tool_policy": "none", "capabilities_needed": [],
            "needs_clarification": False, "clarification_target": None,
            "confidence": 0.9,
            "delivery": str(self.l1_delivery or "plain"),
            "delivery_shape": str(self.l1_delivery_shape or "single"),
            "target_user_id": self.l1_target_user_id,
            "target_message_id": self.l1_target_message_id,
            "request_kind": str(self.l1_request_kind or "ordinary"),
            "service_id": str(self.l1_service_id or ""),
            "service_action": str(self.l1_service_action or "start"),
            "service_params": dict(self.l1_service_params or {}),
            "capabilities_needed": list(self.l1_capabilities or []),
            **({"free_task": self.l1_free_task}
               if self.l1_free_task is not None else {}),
        }

    def _system_of(self, messages) -> str:
        return "\n".join(str(m.get("content") or "") for m in (messages or ())
                         if isinstance(m, Mapping) and m.get("role") == "system")

    def _reply(self, messages, kwargs) -> str:
        step = str(kwargs.get("step") or "")
        if self.fail_all or step in self.fail_steps:
            raise RuntimeError("simulated model failure")
        system = self._system_of(messages)
        system_low = system.lower()
        if "летописец" in system_low:
            return self.lore_story_text
        if self.scripts:
            return self.scripts.pop(0)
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
        module = str(kwargs.get("module") or "")
        if step == "l1_clusterizer" or (
                module == "summary" and "l1_clusterizer" in system_low):
            import re as _re
            items = []
            anchor_items = []
            for line in user_text.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and isinstance(
                        item.get("message_id"), int):
                    items.append(item)
                if isinstance(item, dict) and item.get("source_anchor"):
                    anchor_items.append(item)
            if anchor_items or "source_anchor" in system_low:
                if self.summary_l1_payload is not None and \
                        "topics" in self.summary_l1_payload:
                    return json.dumps(self.summary_l1_payload,
                                      ensure_ascii=False)
                anchors = [str(i["source_anchor"]) for i in anchor_items]
                topics = []
                for pos, item in enumerate(anchor_items, start=1):
                    text = str(item.get("text") or "").strip()
                    topics.append({
                        "topic_id": "topic_%03d" % pos,
                        "title": (text[:80] or f"Тема {pos}"),
                        "source_anchors": [str(item["source_anchor"])],
                        "participants": ([str(item.get("display_name"))]
                                         if item.get("display_name") else []),
                        "short_hint": text[:120],
                    })
                return json.dumps({
                    "schema_version": 2,
                    "topics": topics,
                    "events": [],
                    "unassigned_anchors": [],
                }, ensure_ascii=False)
            if self.summary_l1_payload is not None:
                return json.dumps(self.summary_l1_payload,
                                  ensure_ascii=False)
            ids = [int(i["message_id"]) for i in items]
            facts = []
            for item in items:
                mid = int(item["message_id"])
                text = str(item.get("text") or "").strip()
                if text:
                    facts.append({
                        "text": text[:160],
                        "evidence_message_ids": [mid],
                    })
            return json.dumps({
                "schema_version": 2,
                "threads": [{
                    "thread_id": "thread_001", "topic": "Обсуждение",
                    "message_ids": ids or [101],
                    "facts": facts or [{
                        "text": "Факт обсуждения",
                        "evidence_message_ids": [ids[0] if ids else 101],
                    }],
                }],
                "unassigned_message_ids": [],
            }, ensure_ascii=False)
        if step == "l2_writer" and module == "summary":
            import re as _re
            # Reviewer/revision reuse the L2 writer step name; distinguish by
            # the actual product system prompt, not by caller helpers.
            if ("семантический проверяющий" in system_low
                    or "l2 reviewer" in system_low):
                if self.summary_review_scripts:
                    return self.summary_review_scripts.pop(0)
                if self.summary_review_revise_once \
                        and not self._summary_review_revised:
                    self._summary_review_revised = True
                    anchors = _re.findall(
                        r'm\d{4}-[0-9A-Z]{2}', user_text)
                    anchor = anchors[0] if anchors else ""
                    issue = {
                        "paragraph_id": 0,
                        "reason": "unsupported",
                        "source_anchors": [anchor] if anchor else [],
                        "repair_instruction": "исправь фактическую ошибку",
                    }
                    return json.dumps({
                        "status": "needs_fixes", "issues": [issue],
                    }, ensure_ascii=False)
                return json.dumps({"status": "approved", "findings": []},
                                  ensure_ascii=False)
            if "редактор статьи" in system_low or "перепиши" in system_low:
                if self.summary_revision_scripts:
                    return self.summary_revision_scripts.pop(0)
                if self.summary_review_revise_once:
                    anchors = _re.findall(
                        r'm\d{4}-[0-9A-Z]{2}', user_text)
                    anchor = anchors[0] if anchors else ""
                    return json.dumps({"replace_paragraphs": [{
                        "paragraph_id": 0,
                        "text": self.summary_revised_text,
                        "source_anchors": [anchor] if anchor else [],
                    }]}, ensure_ascii=False)
                return json.dumps({"replace_paragraphs": []},
                                  ensure_ascii=False)
            if self.summary_l2_invalid_once:
                self.summary_l2_invalid_once = False
                return "not json"
            if self.summary_scripts:
                return self.summary_scripts.pop(0)
            if self.summary_doc is not None:
                return json.dumps(self.summary_doc, ensure_ascii=False)
            import re as _re
            anchors = sorted(set(_re.findall(
                r'"source_anchor"\s*:\s*"([^"]+)"', user_text)))
            ids = sorted({int(m.group(1)) for m in _re.finditer(
                r'"message_id"\s*:\s*(\d+)', user_text)})
            refs = ids[:1] if ids else []
            para = {
                "text": self.summary_text or "Итог обсуждения.",
                "emphasis": None,
            }
            if anchors:
                para["source_anchors"] = anchors[:1]
            elif refs:
                para["evidence_message_ids"] = refs
            doc = {
                "schema_version": 1, "title": "Итог обсуждения",
                "paragraphs": [para],
            }
            return json.dumps(doc, ensure_ascii=False)
        if step == "l2_review" and module == "summary":
            if "редактор статьи" in system_low or "перепиши" in system_low:
                if self.summary_revision_scripts:
                    return self.summary_revision_scripts.pop(0)
                return json.dumps({"replace_paragraphs": []},
                                  ensure_ascii=False)
            if self.summary_review_scripts:
                return self.summary_review_scripts.pop(0)
            return json.dumps({"status": "approved", "findings": []},
                              ensure_ascii=False)
        if step == "stage1" and module == "summary" and (
                "фактчек" not in system_low and "фактчекер" not in system_low):
            return json.dumps({
                "response_mode": self.summary_stage1_mode,
                "digest": self.summary_stage1_digest,
                "cover_prompt": self.summary_stage1_cover,
            }, ensure_ascii=False)
        if step == "stage2" and module == "summary":
            return self.summary_text
        if step == "single" and module == "summary":
            return self.summary_text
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
        if step in ("temporal_verdict", "temporal_fallback"):
            return json.dumps({
                "factual_verdict": str(self.factcheck_verdict or "supported"),
                "temporal_status": "unknown",
                "evaluated_period": {},
                "uncertainty": {"basis": "evidence_checked"},
            }, ensure_ascii=False)
        if step == "semantic_verify_writer":
            import re as _re
            ans_m = _re.search(
                r"<answer_text>(.*?)</answer_text>", user_text, _re.S)
            final_text = ans_m.group(1) if ans_m else self.factcheck_text
            claims_m = _re.search(
                r"<verified_claims>(.*?)</verified_claims>", user_text, _re.S)
            ev_m = _re.search(
                r"<evidence>(.*?)</evidence>", user_text, _re.S)
            try:
                claims_rows = (json.loads(claims_m.group(1))
                               if claims_m else [])
            except Exception:
                claims_rows = []
            try:
                ev_rows = json.loads(ev_m.group(1)) if ev_m else []
            except Exception:
                ev_rows = []
            cid = ""
            eid = ""
            quote = ""
            for row in claims_rows if isinstance(claims_rows, list) else []:
                if not isinstance(row, dict):
                    continue
                cid = str(row.get("claim_id") or row.get("part_id") or "")
                linked = row.get("linked_evidence_ids") or []
                if isinstance(linked, list) and linked:
                    eid = str(linked[0])
                    break
            if not eid:
                for row in ev_rows if isinstance(ev_rows, list) else []:
                    if not isinstance(row, dict):
                        continue
                    if not cid and row.get("claim_ids"):
                        cid = str((row.get("claim_ids") or [""])[0])
                    eid = str(row.get("evidence_id") or "")
                    if eid:
                        break
            for row in ev_rows if isinstance(ev_rows, list) else []:
                if isinstance(row, dict) and str(
                        row.get("evidence_id") or "") == eid:
                    quote = str(row.get("support") or "")[:120]
            if cid and eid:
                seg = {
                    "text": final_text,
                    "claim_ids": [cid],
                    "evidence_ids": [eid],
                }
                if quote:
                    seg["quotes"] = [{"evidence_id": eid, "quote": quote}]
                return json.dumps({
                    "ok": True, "defects": [], "segments": [seg],
                }, ensure_ascii=False)
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": final_text, "non_factual": True}],
            }, ensure_ascii=False)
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
            if self.short_reply_echo_tokens:
                import re as _re
                user_texts = [str(m.get("content") or "")
                              for m in (messages or ())
                              if isinstance(m, Mapping)
                              and m.get("role") == "user"]
                user_text = user_texts[-1] if user_texts else ""
                tokens = list(dict.fromkeys(
                    _re.findall(r"\{\{F\d+\}\}", user_text)))
                if tokens:
                    prefix = self.short_reply_prefix or "В роли"
                    return f"{prefix}: " + " ".join(tokens)
            base = self.short_reply_text
            if self.short_reply_prefix:
                base = f"{self.short_reply_prefix} {base}".strip()
            return base
        if module == "youtube_summarizer_service":
            return self.youtube_summary_text
        if module == "web_summarizer_service":
            return self.web_summary_text
        if module == "search_service":
            if step == "rerank":
                return ""
            return self.search_summary_text
        if module == "summary" and step in ("l1_clusterizer", "l2_writer",
                                            "stage1", "stage2", "single"):
            # Handled by the summary-specific branches above.
            pass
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
        if step == "l2_writer" and self.fail_l2_primary_once:
            self.fail_l2_primary_once = False
            self.calls[-1]["provider_error"] = "simulated_primary_failure"
            adapter = kwargs.get("fallback_payload_adapter")
            fb_messages = [dict(m) for m in (messages or ())]
            if callable(adapter):
                try:
                    payload = {
                        "messages": fb_messages,
                        "model": "primary-model",
                        "tools": None,
                    }
                    out = adapter(payload)
                    adapted = out[0] if isinstance(out, tuple) else out
                    if isinstance(adapted, dict) and adapted.get("messages"):
                        fb_messages = [dict(m) for m in adapted["messages"]]
                except Exception:
                    fb_messages = [dict(m) for m in (messages or ())]
            fb_kwargs = dict(kwargs)
            fb_kwargs["fallback"] = True
            fb_kwargs["model"] = str(self.fallback_model_name or "reserve-model")
            self.calls.append({
                "messages": [dict(m) for m in fb_messages],
                "kwargs": fb_kwargs,
                "metadata": True,
                "fallback_model": True,
            })
            finish = "stop"
            return Completion(text=self._reply(fb_messages, fb_kwargs),
                              finish_reason=finish)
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
        from services.llm_client import LLMChatResult, LLMToolCall
        self.calls.append({"messages": [dict(m) for m in (messages or ())],
                           "kwargs": dict(kwargs), "chat": True})
        if self.chat_tool_script:
            item = self.chat_tool_script.pop(0)
            call = LLMToolCall(
                id=str(item.get("id") or "call_r06_1"),
                name=str(item.get("name") or ""),
                arguments=json.dumps(item.get("arguments") or {},
                                     ensure_ascii=False))
            return LLMChatResult(content=None, tool_calls=[call],
                                 finish_reason="tool_calls",
                                 sent_body={"r06": True})
        final = self.chat_final_text or self._reply(messages, kwargs)
        return LLMChatResult(content=str(final), tool_calls=None,
                             finish_reason="stop",
                             sent_body={"r06": True})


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
        self.aliases = AliasResolver("{}")
        self.memory = None
        self.summary_runs: list[dict] = []
        self.factcheck_aggregator = R06SearchAggregator(
            "Документ суда: значение 13. Суд не установил событие преступлений; "
            "обвинение отдельно заявляло о недокорме.\nhttps://example.com/doc")
        self.factcheck_sources: dict[str, str] = {
            "https://example.com/doc":
                "Документ: значение 13. Суд не установил событие преступлений; "
                "обвинение отдельно заявляло о недокорме."}
        self.search_aggregator = R06SearchAggregator(
            "Результат поиска: факт подтверждён.")
        self.youtube_engine = R06YoutubeEngine()
        self.web_extractor = R06WebExtractor()

    async def __aenter__(self) -> "RealR06World":
        self.owner_id = int(settings.ADMIN_USER_ID)
        _shop_values = settings_values()
        _shop_values.update({
            "shop.votes.poll_seconds": 600,
            "shop.moderation.actions.kick.pricing_mode": "fixed",
            "shop.moderation.actions.kick.price_xtr": 200,
            "shop.moderation.actions.kick.enabled": True,
        })
        self.stack = await make_stack(
            self.tmp, values=_shop_values,
            access=RoleAccess({self.owner_id: {
                "is_global_admin": True, "global_admin_acl": True}}))
        self._orig_dispatcher = self.stack.dispatcher
        self.stack.dispatcher = _r06_dispatcher()
        # Every product clock in the simulated stack reads the same simulated
        # epoch (shop service/orders/worker included), not only Telegram time.
        _clock_now = lambda: datetime.fromtimestamp(
            int(self.stack.clock["now"]), tz=timezone.utc)
        for _holder in (
                self.stack.service, self.stack.orders, self.stack.worker,
                getattr(self.stack.service, "context_provider", None),
                getattr(self.stack, "lifecycle", None),
                getattr(self.stack, "vote_worker", None)):
            if _holder is not None and hasattr(_holder, "_now_fn"):
                _holder._now_fn = _clock_now
        self.base_now = int(self.stack.clock["now"])
        # Minimal external Bot API surface used by background chat actions;
        # not a product decision.
        _orig_request = self.stack.session.make_request

        async def _make_request(bot, method, timeout=None):
            name = type(method).__name__
            if name in ("SendChatAction",):
                return True
            result = await _orig_request(bot, method, timeout=timeout)
            if name == "SendRichMessage":
                rich = getattr(method, "rich_message", None)
                html_text = str(getattr(rich, "html", "") or "")
                if not html_text:
                    md = str(getattr(rich, "markdown", "") or "")
                    html_text = md
                from services.telegram_send import current_delivery_meta
                rich_msg = {
                    "chat_id": int(getattr(method, "chat_id", CHAT_X)),
                    "message_id": int(getattr(result, "message_id", 0) or 0),
                    "text": html_text,
                    "reply_markup": None,
                    "rich": True,
                }
                meta = current_delivery_meta()
                if meta:
                    rich_msg["delivery"] = meta
                self.stack.session.messages.append(rich_msg)
            hook = getattr(self, "_after_send_hook", None)
            if callable(hook) and name in ("SendMessage", "SendRichMessage"):
                try:
                    await hook(method, result)
                except Exception:
                    pass
            return result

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
        # Real summary hybrid/l2 review/anchors paths run under pytest too
        # (conftest disables some flags for unmarked legacy tests).
        self._saved["settings_flags"] = {}
        for _name in (
            "SUMMARY_HYBRID_L2_ENABLED", "SUMMARY_LEGACY_FALLBACK_ENABLED",
            "SUMMARY_L2_REVIEW_ENABLED", "SUMMARY_REVISION_PATCH_ENABLED",
            "SUMMARY_SOURCE_ANCHORS_ENABLED",
            "SUMMARY_L1_ANCHOR_REPAIR_ENABLED",
            "SUMMARY_L2_EVIDENCE_REPAIR_ENABLED",
            "SUMMARY_L2_TARGETED_REVISION_ENABLED",
            "SUMMARY_COVER_ARTICLE_ENABLED",
            "SUMMARY_COVER_FALLBACK_ENABLED",
            "SYSTEM2_SUMMARY_ENABLED",
            "SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED",
            "SUMMARY_WHOLE_WINDOW_FIRST_ENABLED",
            "SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED",
            "SUMMARY_L1_SEMANTIC_MAP_ENABLED",
            "SUMMARY_WRITER_SOURCE_INPUT_ENABLED",
            "SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED",
            "SUMMARY_LLM_SUPERVISOR_ENABLED",
            "SUMMARY_RUN_DURABLE_ENABLED",
            "SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED",
            "SUMMARY_COVERAGE_CHUNKING_ENABLED",
            "SUMMARY_L1_CAPACITY_GUARD_ENABLED",
            "SUMMARY_QUOTE_REPAIR_ENABLED",
            "SUMMARY_LEGACY_FULL_WINDOW_ENABLED",
            "SUMMARY_PIPELINE_EVENTS_ENABLED",
            "SUMMARY_SEMANTIC_REDUCTION_ENABLED",
        ):
            self._saved["settings_flags"][_name] = (
                _MISSING if _name not in settings.__dict__
                else settings.__dict__[_name])
            try:
                object.__setattr__(settings, _name, True)
            except Exception:
                pass
        try:
            from services import image_provider_sim as _sim
            self._saved["img_sim"] = getattr(
                settings, "IMAGE_PROVIDER_SIMULATION_ENABLED", None)
            object.__setattr__(settings, "IMAGE_PROVIDER_SIMULATION_ENABLED",
                               True)
            self._img_sim_token = _sim.activate([
                _sim.SimulationContext(
                    operation=_sim.OPERATION_GENERATE, chat_id=CHAT_X,
                    scenario=_sim.SCENARIO_SUCCESS),
                _sim.SimulationContext(
                    operation=_sim.OPERATION_EDIT, chat_id=CHAT_X,
                    scenario=_sim.SCENARIO_SUCCESS),
            ], durable=False)
        except Exception:
            self._img_sim_token = None
            self._saved["img_sim"] = None
        effect = PersonalityEffect(
            db=self.stack.db, overrides=self.store,
            now_fn=lambda: datetime.fromtimestamp(
                int(self.stack.clock["now"]), tz=timezone.utc))
        self.personality_effect = effect
        from services import shop_personality_effect as _spe
        self._saved["personality_default_effect"] = _spe.default_effect()
        _spe.set_default_effect(effect)
        self._active_orders: dict[int, str] = {}
        self.stack.effects.register(ProductKey.PERSONALITY, effect.handler)
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(self.stack.service)
        self.memory = R06Memory(self.stack.db)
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
                "flags.image_generation_module_enabled": True,
                "models.image_base_url": "https://sim.invalid/image-provider",
                "models.image_model": "r06-image-test",
                "keys.image_api_key": "r06-sim-key",
                "flags.upload_photos_enabled": True,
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
                "flags.summary_hybrid_l2_enabled": True,
                "flags.summary_legacy_fallback_enabled": True,
                "flags.summary_source_anchors_enabled": True,
                "flags.summary_l2_evidence_repair_enabled": True,
                "flags.summary_l2_targeted_revision_enabled": True,
                "flags.summary_l2_review_enabled": True,
                "flags.summary_revision_patch_enabled": True,
                "flags.summary_l1_anchor_repair_enabled": True,
                "prompts.checkup_system_prompt": "CHECKUP BASE {max_symbols}",
            },
            "get": lambda self, key, default=None: self.values.get(key, default),
            "set": lambda self, key, value, *a, **k: _hot_set(self, key, value),
            "get_config_cache": lambda self: self,
            "get_role": lambda self, telegram_id: None,
            "roles": lambda self: {},
            "admins": lambda self: {},
            "pg_available": False,
            "pg": None,
        })()

    def _wire_direct(self) -> None:
        from services.tool_router import ToolDeps, ToolRouter
        from services import managed_directives as _md
        from services import free_tasks as _ft
        self.tool_router = ToolRouter(ToolDeps(
            search=self.search_aggregator, memory=self.memory,
            aliases=self.aliases, db=self.stack.db, llm=self.llm,
            extractor=self.web_extractor,
            diagnostics=False))
        async def _directive_sender(chat_id, text, reply_to=None):
            kwargs = {}
            if reply_to:
                kwargs["reply_to_message_id"] = int(reply_to)
            sent = await self.stack.bot.send_message(
                int(chat_id), str(text), **kwargs)
            return getattr(sent, "message_id", None)
        self.directive_sender = _directive_sender
        self.directive_executor = _md.build_tool_executor(
            self.tool_router, self.stack.bot,
            sender=_directive_sender, db=self.stack.db, llm=self.llm,
            now_fn=lambda: int(self.stack.clock["now"]))
        _ft.setup(
            self.stack.db, executor=self.directive_executor,
            sender=_directive_sender,
            active_tools=lambda chat_id: (),
            clock=lambda: int(self.stack.clock["now"]),
            worker_id="r06-free-task")
        from services import free_tasks as _free_tasks
        self.direct = DirectChatService(
            self.memory, self.stack.db, self.llm,
            self.aliases, bot_id=self.stack.bot.id,
            bot_username="adminbot",
            throttle=DirectChatThrottle(1000, 0.0),
            tool_router=self.tool_router,
            cache=self._marker,
            pending_session=panel_handler.try_pending_session,
            service_request=execute_service_request,
            free_task=_free_tasks.submit_plan)
        setup_direct_chat(self.direct, self.stack.bot.id, "adminbot")

    def _wire_handlers(self) -> None:
        import handlers.summary as summary_h
        import handlers.checkup as checkup_h
        import handlers.factcheck as factcheck_h
        import handlers.youtube as youtube_h
        import handlers.web as web_h
        import handlers.search as search_h
        from services.summary_generator import SummaryGenerator
        from services.summary_xml import XmlGroundingBuilder
        from services.youtube_summarizer_service import YoutubeSummarizerService
        from services.web_summarizer_service import WebSummarizerService
        from services.search_service import SearchService

        # Real SummaryGenerator (not a stub): handler /summary and scheduled
        # runs execute the real pipeline and deliver through the real Bot.
        self.summary_generator = SummaryGenerator(
            self.memory, XmlGroundingBuilder(), self.llm, self.stack.bot,
            self.aliases)
        summary_h.setup_summary(self.summary_generator, db=self.stack.db,
                                aliases=self.aliases,
                                bot_id=self.stack.bot.id)

        from services.checkup_service import CheckupService
        self.checkup_service = CheckupService(
            self.llm, db=self.stack.db, memory=self.memory,
            metrics_enabled=False)
        self.checkup_fetcher = SimpleNamespace(
            fetch=self._checkup_fetch, last_state="ok",
            last_journal_state="ok")
        checkup_h.setup_checkup(self.checkup_service, self.checkup_fetcher,
                                db=self.stack.db, diagnostics=False)

        from services.factcheck_service import FactCheckService
        self.factcheck_service = FactCheckService(
            self.factcheck_aggregator, self.llm, memory=self.memory,
            tool_router=None)
        factcheck_h.setup_factcheck(self.factcheck_service, db=None)

        self.youtube_service = YoutubeSummarizerService(
            self.youtube_engine, self.llm, memory=self.memory)
        youtube_h.setup_youtube(self.youtube_service, db=self.stack.db)

        self.web_service = WebSummarizerService(
            self.web_extractor, self.llm, memory=self.memory)
        web_h.setup_web(self.web_service, db=self.stack.db)

        self.search_service = SearchService(
            self.search_aggregator, self.llm, memory=self.memory)
        search_h.setup_search(self.search_service, db=self.stack.db)

    async def _checkup_fetch(self):
        return "ERROR timeout exceeded\nERROR second timeout", False

    async def __aexit__(self, *exc) -> None:
        try:
            if getattr(self, "_orig_dispatcher", None) is not None \
                    and self.stack is not None:
                self.stack.dispatcher = self._orig_dispatcher
        except Exception:
            pass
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
            from services import free_tasks as _ft
            _ft.reset()
        except Exception:
            pass
        try:
            import handlers.factcheck as fh
            import handlers.summary as sh
            import handlers.youtube as yh
            import handlers.web as wh
            import handlers.search as sh2
            import handlers.checkup as ch
            fh._service = None
            sh._generator = None
            yh._service = None
            wh._service = None
            sh2._service = None
            ch._service = None
            ch._fetcher = None
        except Exception:
            pass
        try:
            from services import shop_personality_effect as _spe
            if "personality_default_effect" in self._saved:
                _spe.set_default_effect(
                    self._saved.get("personality_default_effect"))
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
        try:
            from services import image_provider_sim as _sim
            if getattr(self, "_img_sim_token", None) is not None:
                _sim.deactivate(self._img_sim_token)
            if "img_sim" in self._saved:
                object.__setattr__(
                    settings, "IMAGE_PROVIDER_SIMULATION_ENABLED",
                    bool(self._saved.get("img_sim")))
        except Exception:
            pass
        for _name, _val in (
                self._saved.get("settings_flags") or {}).items():
            try:
                if _val is _MISSING:
                    settings.__dict__.pop(_name, None)
                else:
                    object.__setattr__(settings, _name, _val)
            except Exception:
                pass
        pc.reset_state()
        try:
            from services.smart_cache import close_smart_cache
            await close_smart_cache()
        except Exception:
            pass
        if self.stack is not None:
            await self.stack.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def reset(self) -> None:
        pc.reset_state()
        try:
            from services.smart_cache import close_smart_cache
            await close_smart_cache()
        except Exception:
            pass
        try:
            from services import capability_registry as _capreg
            _capreg.reset_cache()
        except Exception:
            pass
        self.cache.storage.clear()
        self.cache.fail_checked = False
        self.cache.fail_fresh = False
        self.cache.fail_read_raises = False
        self.cache.delay_fresh = 0.0
        self.cache.calls.clear()
        self.cache.ensure(CHAT_X)
        self.cache.ensure(CHAT_Y)
        self.stack.clock["now"] = self.base_now
        self.stack.now = self.dt()
        self.stack.session.messages.clear()
        for attr in ("edited_messages", "ephemeral_messages",
                     "deleted_ephemeral", "media_sent", "callback_answers",
                     "invoices", "rich_messages", "edited_markups",
                     "deleted", "pinned", "unpins", "photos"):
            bucket = getattr(self.stack.session, attr, None)
            if isinstance(bucket, list):
                bucket.clear()
            elif isinstance(bucket, set):
                bucket.clear()
        self._marker.markers.clear()
        self._after_send_hook = None
        if hasattr(self, "_active_orders"):
            self._active_orders.clear()
        if hasattr(self.llm, "reset"):
            try:
                self.llm.reset()
            except Exception:
                pass
        try:
            for _table in (
                "smart_messages", "action_directive_steps",
                "action_directive_events", "action_directive_audit",
                "action_directives", "nostalgia_log", "summary_runs",
                "summary_run_stages", "summary_source_windows",
                "semantic_schedule", "mca_intents", "lore_stories",
                "throttle_state", "image_free_usage",
                "image_credit_reservations", "image_credit_lots",
                "mca_media_assets", "mca_media_analyses",
                "mca_bot_outputs", "task_jobs",
                "shop_orders", "shop_order_events", "shop_service_claims",
                "shop_ledger", "shop_idempotency", "shop_panel_drafts",
                "shop_panel_windows", "shop_replacements",
                "shop_runtime_cursors", "shop_checkout_sessions",
                "action_grants", "action_grant_usages",
                "shop_votes", "shop_vote_ballots", "shop_vote_events",
                "slot_claims", "chat_publish_claim",
            ):
                try:
                    await self.stack.db.db.execute(f"DELETE FROM {_table}")
                except Exception:
                    pass
            await self.stack.db.db.commit()
        except Exception:
            pass
        self.summary_runs.clear()
        self.factcheck_aggregator.fail = False
        self.factcheck_aggregator.text = (
            "Документ суда: значение 13. Суд не установил событие преступлений; "
            "обвинение отдельно заявляло о недокорме.\nhttps://example.com/doc")
        self.search_aggregator.fail = False
        self.search_aggregator.text = (
            "Результат поиска: факт подтверждён.")
        self.web_extractor.fail = False
        self.web_extractor.fail_llm = False
        try:
            from services import image_provider_sim as _sim
            _sim.reset()
            for _op in (_sim.OPERATION_GENERATE, _sim.OPERATION_EDIT):
                _ctx = _sim.current(_op)
                if _ctx is not None:
                    _ctx.scenario = _sim.SCENARIO_SUCCESS
                    _ctx.attempts = []
                    _ctx.delay_seconds = 0.0
                    _ctx.response_form = _sim.FORM_B64
                    _ctx.image_format = _sim.FORMAT_PNG
        except Exception:
            pass
        try:
            import handlers.youtube as yh
            import handlers.web as wh
            import handlers.search as sh2
            import handlers.checkup as ch
            import handlers.factcheck as fh
            for mod in (yh, wh, sh2, ch, fh):
                cd = getattr(mod, "_cooldown", None)
                if cd is not None and hasattr(cd, "_last"):
                    cd._last.clear()
                elif cd is not None and hasattr(cd, "clear"):
                    cd.clear()
            import handlers.summary as sum_h
            for attr in ("outer_middleware", "middleware"):
                mgr = getattr(sum_h.summary_router.message, attr, None)
                for mw in list(getattr(mgr, "_middlewares", ()) or ()):
                    if hasattr(mw, "_last"):
                        mw._last.clear()
            for mod in (yh, wh, sh2, ch, fh, sum_h):
                svc = getattr(mod, "_service", None)
                cd = getattr(svc, "_cooldown", None) if svc is not None else None
                if cd is not None and hasattr(cd, "_last"):
                    cd._last.clear()
        except Exception:
            pass
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(self.stack.service, llm=self.llm)
        try:
            import handlers.checkup as _ch
            _ch.setup_checkup_tool_router(None)
        except Exception:
            pass
        try:
            from handlers import shop as _shop_h
            _shop_h.setup_shop(self.stack.service, llm=self.llm)
        except Exception:
            pass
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
                     message_thread_id=None, is_topic_message=None,
                     video=None, document=None, voice=None,
                     successful_payment=None):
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
            video=video,
            document=document,
            voice=voice,
            successful_payment=successful_payment,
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

    def ephemeral_messages(self, user_id: int | None = None) -> list[dict]:
        rows = [dict(item) for item in self.stack.session.ephemeral_messages]
        if user_id is not None:
            rows = [item for item in rows
                    if int(item.get("receiver_user_id") or 0) == int(user_id)]
        return rows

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
        before_eph = len(self.stack.session.ephemeral_messages)
        before_calls = len(self._llm_calls())
        await self.say(user_id, text, mention=mention, **kwargs)
        new_msgs = self.stack.session.messages[before:]
        new_eph = self.stack.session.ephemeral_messages[before_eph:]
        personal = [str(item.get("text") or "") for item in new_eph
                    if int(item.get("receiver_user_id") or 0) == int(user_id)]
        delivered = [str(m.get("text") or "") for m in new_msgs]
        if personal:
            delivered.extend(personal)
        calls = [c for c in self._llm_calls()[before_calls:]
                 if str((c.get("kwargs") or {}).get("module") or "direct_chat")
                 in ("direct_chat", "")]
        turn_ids = list(dict.fromkeys(
            str((c.get("kwargs") or {}).get("correlation_id") or "")
            for c in calls
            if str((c.get("kwargs") or {}).get("correlation_id") or "")))
        return {
            "delivered": delivered,
            "messages": new_msgs,
            "ephemeral": [dict(item) for item in new_eph],
            "calls": calls,
            "turn_id": turn_ids[-1] if turn_ids else "",
            "last_text": delivered[-1] if delivered else "",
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

    async def nostalgia_tick(self, *, response: str | None = None,
                             seed_episode: bool = True,
                             extra_forwarded: bool = False) -> dict:
        """Run the real scheduled NostalgiaWorker tick with DB archive data."""
        from services.nostalgia_worker import NostalgiaWorker
        worker = NostalgiaWorker(
            self.stack.db, memory=self.memory, store=None, llm=self.llm,
            bot=self.stack.bot, bot_id=self.stack.bot.id)
        worker._random = self._det_source
        if response is not None:
            self.llm.nostalgia_text = response
        if seed_episode:
            now_ts = int(self.stack.clock["now"])
            # One calendar year ago (anniversary episode) using the worker's
            # local timezone; DB rows are the real archive source.
            tz_name = str(hot.get("limits.summary_timezone",
                                  settings.SUMMARY_TIMEZONE) or "UTC")
            try:
                from zoneinfo import ZoneInfo
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = timezone.utc
            current = datetime.fromtimestamp(now_ts, tz=tz)
            try:
                old_dt = current.replace(year=current.year - 1, hour=12,
                                         minute=0, second=0, microsecond=0)
            except ValueError:
                old_dt = current.replace(year=current.year - 1, month=2,
                                         day=28, hour=12, minute=0,
                                         second=0, microsecond=0)
            old_ts = int(old_dt.timestamp())
            await self.seed_smart_message(
                BUYERS["pavel"],
                "Павел забыл ключи, Марина сказала: Запасные у меня",
                timestamp=old_ts, author_name="Павел", message_id=201)
            await self.seed_smart_message(
                BUYERS["marina"],
                "Запасные у меня, приходи забирать",
                timestamp=old_ts + 60, author_name="Марина", message_id=202)
            if extra_forwarded:
                await self.seed_smart_message(
                    BUYERS["marina"],
                    "Чужое происшествие: на трассе перевернулась фура",
                    timestamp=old_ts + 120, author_name="Марина",
                    message_id=204, forward_source="Чужой канал")
            await self.seed_smart_message(
                BUYERS["pavel"],
                "Напомни, что было тогда с ключами?",
                timestamp=now_ts - 30, author_name="Павел", message_id=203)
        before = len(self.stack.session.messages)
        before_calls = len(self._llm_calls())
        result = await worker.run_once(chat_id=CHAT_X)
        new_msgs = self.stack.session.messages[before:]
        return {
            "result": result,
            "out": result,
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls()[before_calls:],
        }

    async def schedule_intent(self, *, goal: str, not_before: int,
                              kind: str = "follow_up",
                              origin: str = "explicit_request",
                              expires_at: int | None = None) -> dict:
        """Create a real durable initiative intent through IntentService."""
        from services import mca_intents as _mi
        svc = _mi.get_service(self.stack.db)
        now = int(self.stack.clock["now"])
        intent_id, created = await svc.create_intent(
            CHAT_X, kind, origin, goal=str(goal),
            source_refs=("msg:410",), topic_refs=("r06",),
            not_before=int(not_before),
            expires_at=(int(expires_at) if expires_at is not None
                        else int(not_before) + 7200),
            activation_condition="time_due", priority=1,
            created_at=now)
        return {"intent_id": intent_id, "created": bool(created),
                "not_before": int(not_before)}

    async def initiative_due_turn(self, *, now: int | None = None,
                                  run_id: str | None = None,
                                  kind: str = "follow_up",
                                  goal: str = "продолжить разговор") -> dict:
        """Run the real due-intent initiative path through handle_initiative."""
        from services import mca_intents as _mi
        from services.direct_chat_service import handle_initiative
        svc = _mi.get_service(self.stack.db)
        ts = int(self.stack.clock["now"] if now is None else now)
        candidates = await svc.due_candidates(now=ts)
        chosen = next((c for c in candidates if c.chat_id == CHAT_X), None)
        before = len(self.stack.session.messages)
        before_calls = len(self._llm_calls())
        if chosen is None:
            return {"result": None, "status": "no_due_candidate",
                    "delivered": [], "last_text": "", "calls": [],
                    "candidate": None}
        situation = _mi.InitiativeSituation(
            trigger_kind="intent_due", chat_id=CHAT_X,
            intent_id=chosen.intent_id, open_intent_ids=(chosen.intent_id,))
        res = await handle_initiative(
            bot=self.stack.bot, chat_id=CHAT_X, situation=situation,
            candidates=[chosen], db=self.stack.db, correlation_id=run_id,
            writer_service=self.direct)
        new_msgs = self.stack.session.messages[before:]
        return {
            "result": res,
            "status": str((res or {}).get("status") or ""),
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls()[before_calls:],
            "candidate": {
                "intent_id": chosen.intent_id,
                "trigger_kind": chosen.trigger_kind,
                "kind": chosen.kind,
                "source": chosen.source,
                "goal": chosen.goal,
            },
        }

    async def seed_archive_story(self, *, lines, start_ts: int,
                                 title: str, summary: str,
                                 author: str = "Павел") -> str:
        """Seed real archived messages plus a real mca story/episode record."""
        from services.mca_episodes import (
            EpisodeRepository, message_key, segment_key,
        )
        ids = []
        for i, text in enumerate(lines):
            uid = BUYERS["pavel"] if i % 2 == 0 else BUYERS["marina"]
            author_name = "Павел" if i % 2 == 0 else "Марина"
            ids.append(await self.seed_smart_message(
                uid, text, timestamp=int(start_ts) + i * 60,
                author_name=author_name, message_id=700 + i))
        rows = []
        for row_id in ids:
            cur = await self.stack.db.db.execute(
                "SELECT * FROM smart_messages WHERE id = ?", (int(row_id),))
            row = await cur.fetchone()
            if row is not None:
                rows.append(dict(row))
        keys = [message_key(row) for row in rows]
        repo = EpisodeRepository(self.stack.db)
        episode_id = await repo.insert_episode(
            chat_id=CHAT_X, title=title, summary=summary,
            participants=[str(BUYERS["pavel"]), str(BUYERS["marina"])],
            claims=[], event_start=int(start_ts),
            event_end=int(start_ts) + max(0, len(ids) - 1) * 60,
            outcome="", outcome_known=False, open_questions=[],
            message_keys=keys, seg_key=segment_key(keys),
            extraction_version="r06-sim", now=int(start_ts))
        story_id, _version, _created = await repo.upsert_story(
            chat_id=CHAT_X, title=title, summary=summary,
            participants=[str(BUYERS["pavel"]), str(BUYERS["marina"])],
            claims=[], event_start=int(start_ts),
            event_end=int(start_ts) + max(0, len(ids) - 1) * 60,
            outcome="", state="open", verification="tentative",
            open_questions=[], episode_ids=[episode_id],
            extractor_version="r06-sim", now=int(start_ts))
        return f"story:{story_id}"

    async def nostalgia_conversation_recall(
            self, *, response: str | None = None,
            story_ref: str | None = None) -> dict:
        """Run the real current-conversation recall seam through the worker.

        Seeds a real archived episode plus current conversation rows, then calls
        ``NostalgiaWorker.recall_in_conversation`` (the same seam the Observer
        invokes for a live message).  It returns the real published text,
        journal/log facts and provider calls.
        """
        from services.nostalgia_worker import NostalgiaWorker
        from services.database import DatabaseService  # noqa: F401
        now = int(self.stack.clock["now"])
        if story_ref is None:
            old_ts = now - 365 * 24 * 3600
            story_ref = await self.seed_archive_story(
                lines=["Павел забыл ключи, Марина сказала: Запасные у меня",
                       "Запасные у меня, приходи забирать"],
                start_ts=old_ts,
                title="Запасные ключи", summary="искали запасные ключи")
        await self.seed_smart_message(
            BUYERS["pavel"],
            "Помнишь, как мы искали запасные ключи?",
            timestamp=now - 120, author_name="Павел", message_id=801)
        await self.seed_smart_message(
            BUYERS["marina"],
            "Запасные ключи тогда были у меня",
            timestamp=now - 60, author_name="Марина", message_id=802)
        cur = await self.stack.db.db.execute(
            "SELECT id, user_id, chat_id, text, timestamp, author_name "
            "FROM smart_messages WHERE chat_id = ? AND id IN ("
            "SELECT id FROM smart_messages WHERE chat_id = ? "
            "ORDER BY timestamp DESC, id DESC LIMIT 6) ORDER BY timestamp ASC, id ASC",
            (CHAT_X, CHAT_X))
        context_rows = [dict(r) for r in await cur.fetchall()]
        worker = NostalgiaWorker(
            self.stack.db, memory=self.memory, store=None, llm=self.llm,
            bot=self.stack.bot, bot_id=self.stack.bot.id)
        worker._random = self._det_source
        if response is not None:
            self.llm.nostalgia_text = response
        before = len(self.stack.session.messages)
        before_calls = len(self._llm_calls())
        result = await worker.recall_in_conversation(
            CHAT_X, now=now, memory_refs=[str(story_ref)],
            context_rows=context_rows)
        cur_log = await self.stack.db.db.execute(
            "SELECT ts, kind, status, meta FROM nostalgia_log ORDER BY id DESC LIMIT 1")
        row = await cur_log.fetchone()
        new_msgs = self.stack.session.messages[before:]
        return {
            "result": result,
            "status": str((result or {}).get("status") or ""),
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "calls": self._llm_calls()[before_calls:],
            "story_ref": str(story_ref),
            "context_rows": context_rows,
            "log": dict(row) if row is not None else None,
        }

    async def update_global_core_via_api(self, core_text: str) -> dict:
        """Update permanent Core through the standard prompt write API."""
        from services import prompt_release_policy as _prp
        store = _prp.MemoryPromptJournal()
        return await _prp.write_prompt_values(
            [_prp.PromptWriteItem(block_id="core.personality",
                                  text=str(core_text))],
            scope="global", cache=hot.get_config_cache(), store=store,
            actor=str(getattr(settings, "ADMIN_USER_ID", "owner")),
            reason="r06_p09_permanent_update", kind="manual_edit")

    async def seed_smart_message(self, user_id: int, text: str, *,
                                 timestamp: int | None = None,
                                 author_name: str = "Павел",
                                 chat_id: int = CHAT_X,
                                 message_id: int | None = None,
                                 forward_source: str = "") -> int:
        ts = int(self.stack.clock["now"] if timestamp is None else timestamp)
        return await self.stack.db.save_smart_message(
            int(user_id), int(chat_id), str(text), None, ts, "text",
            author_name, is_forward=bool(forward_source),
            forward_source=str(forward_source or ""),
            message_id=message_id)

    async def feed_message(self, user_id: int, text: str, *,
                           chat_id: int = CHAT_X, reply_to=None,
                           forward_origin=None, photo=None, caption=None,
                           message_id: int | None = None,
                           video=None, document=None, voice=None,
                           successful_payment=None) -> dict:
        """Feed a real Telegram Message through the product Dispatcher."""
        before = len(self.stack.session.messages)
        before_eph = len(self.stack.session.ephemeral_messages)
        before_rich = len(self.stack.session.rich_messages)
        before_edits = len(self.stack.session.edited_messages)
        before_calls = len(self._llm_calls())
        msg = self.make_message(
            user_id, text, message_id=message_id, chat_id=chat_id,
            reply_to=reply_to, forward_origin=forward_origin, photo=photo,
            caption=caption, video=video, document=document, voice=voice,
            successful_payment=successful_payment)
        await self.stack.feed(message=msg)
        new_msgs = self.stack.session.messages[before:]
        new_eph = self.stack.session.ephemeral_messages[before_eph:]
        personal = [str(item.get("text") or "") for item in new_eph
                    if int(item.get("receiver_user_id") or 0) == int(user_id)]
        delivered = [str(m.get("text") or "") for m in new_msgs]
        if personal:
            delivered.extend(personal)
        return {
            "message": msg,
            "delivered": delivered,
            "messages": new_msgs,
            "ephemeral": [dict(m) for m in new_eph],
            "rich": self.stack.session.rich_messages[before_rich:],
            "edited": self.stack.session.edited_messages[before_edits:],
            "calls": self._llm_calls()[before_calls:],
            "last_text": delivered[-1] if delivered else "",
        }

    async def feed_callback(self, user_id: int, data: str, *,
                            message_id: int = 999001,
                            ephemeral_message_id: int | None = None,
                            chat_id: int = CHAT_X, message_text: str = ""):
        before = len(self.stack.session.callback_answers)
        before_edits = len(self.stack.session.edited_messages)
        before_messages = len(self.stack.session.messages)
        before_eph = len(self.stack.session.ephemeral_messages)
        before_calls = len(self._llm_calls())
        if ephemeral_message_id is not None:
            bot_msg = Message(
                message_id=0, ephemeral_message_id=int(ephemeral_message_id),
                date=self.dt(),
                chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
                from_user=User(id=int(user_id), is_bot=False,
                               first_name=f"U{int(user_id)}"),
                text=str(message_text or "panel"))
        else:
            bot_msg = Message(
                message_id=int(message_id), date=self.dt(),
                chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
                from_user=User(id=int(self.stack.bot.id), is_bot=True,
                               first_name="Adminbot", username="adminbot"),
                text=str(message_text or ""))
        cb = CallbackQuery(
            id=f"r06cb-{self.stack.update_id + 1}", from_user=User(
                id=int(user_id), is_bot=False, first_name=f"U{int(user_id)}"),
            chat_instance="r06-sim", data=str(data), message=bot_msg)
        await self.stack.feed(callback_query=cb)
        return {
            "answers": self.stack.session.callback_answers[before:],
            "calls": self._llm_calls()[before_calls:],
            "edited": self.stack.session.edited_messages[before_edits:],
            "messages": self.stack.session.messages[before_messages:],
            "ephemeral": [
                dict(item) for item in
                self.stack.session.ephemeral_messages[before_eph:]],
        }

    async def summary_turn(self, *, manual: bool = True,
                           command_text: str = "/summary",
                           user_id: int = DEFAULT_BUYER) -> dict:
        """Run the real /summary handler + real SummaryGenerator delivery."""
        if manual:
            r = await self.feed_message(user_id, command_text)
            r["manual"] = True
            return r
        before_msgs = len(self.stack.session.messages)
        before_rich = len(self.stack.session.rich_messages)
        before_calls = len(self._llm_calls())
        await self.summary_generator.generate_and_send(CHAT_X, manual=False)
        new_msgs = self.stack.session.messages[before_msgs:]
        return {
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "messages": new_msgs,
            "rich": self.stack.session.rich_messages[before_rich:],
            "calls": self._llm_calls()[before_calls:],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "manual": False,
        }

    async def factcheck_turn(self, claim: str) -> dict:
        """Run the real factcheck handler via Dispatcher and capture delivery.

        Only the external web-fetch boundary is supplied with deterministic
        synthetic pages; the product handler/service/orchestrator/renderer
        and delivery remain real.
        """
        from services import factcheck_planner as _fp
        from services.factcheck_orchestrator import EvidenceRef
        orig_fetch = _fp.fetch_primary_evidence

        async def _fetch(url, *, fetch_text=None, max_bytes=0, timeout=0,
                         excerpt_chars=None, claim=None, meta=None):
            text = self.factcheck_sources.get(str(url),
                                               f"Документ источника {url}: факт подтверждён.")
            if meta is not None:
                meta.update({
                    "passage_matched": True, "full_text_available": True,
                    "published_at_source": "", "date_status": "unknown",
                    "failure": "",
                })
            return EvidenceRef(evidence_id="", url=str(url), support=text,
                               source_kind="secondary")

        _fp.fetch_primary_evidence = _fetch
        try:
            r = await self.feed_message(
                DEFAULT_BUYER, f"фактчек: правда ли, что {claim}?")
        finally:
            _fp.fetch_primary_evidence = orig_fetch
        return r

    async def checkup_turn(self, *, used_fallback: bool = False,
                           user_id: int = DEFAULT_BUYER) -> dict:
        """Run the real checkup handler via Dispatcher and capture delivery."""
        if used_fallback:
            # External log-source boundary returns partial data; the real
            # handler/service emits the fallback notice and report.
            orig = self.checkup_fetcher.fetch
            async def _partial():
                return "ERROR timeout exceeded", True
            self.checkup_fetcher.fetch = _partial
            try:
                r = await self.feed_message(user_id, "чекап")
            finally:
                self.checkup_fetcher.fetch = orig
        else:
            r = await self.feed_message(user_id, "чекап")
        r["report"] = r["last_text"]
        return r

    async def run_directives_due(self, *, now: int | None = None) -> dict:
        """Run the real durable directive scheduler for due free tasks."""
        from services import managed_directives as md
        from services import free_tasks as free_tasks
        before = len(self.stack.session.messages)
        # free_tasks module holds the real runner executor/sender/clock setup.
        executor = free_tasks._state.get("executor")
        runner = md.DirectiveRunner(
            self.stack.db, executor=executor, worker_id="r06-directive-runner")
        ts = int(self.stack.clock["now"] if now is None else now)
        result = await runner.run_due(now=ts)
        new_msgs = self.stack.session.messages[before:]
        return {
            "result": result,
            "delivered": [str(m.get("text") or "") for m in new_msgs],
            "last_text": str(new_msgs[-1].get("text") or "") if new_msgs else "",
            "messages": new_msgs,
        }

    async def youtube_turn(self, text: str) -> dict:
        return await self.feed_message(DEFAULT_BUYER, text)

    async def web_turn(self, text: str) -> dict:
        return await self.feed_message(DEFAULT_BUYER, text)

    async def search_turn(self, text: str) -> dict:
        return await self.feed_message(DEFAULT_BUYER, text)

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
