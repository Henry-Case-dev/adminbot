#!/usr/bin/env python3
"""One probe run against a given repository root; emits JSON."""
from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
os.environ.setdefault("UNIFIED_COMPOSER_ENABLED", "1")

ROLE_A = "ROLE_A_UNIQUE_TEXT"
ROLE_B = "ROLE_B_UNIQUE_TEXT"
BASE = "BASE_CORE_UNIQUE_TEXT"
CHAT = -100777001


class Hot:
    def __init__(self, values):
        self.values = dict(values)
    def get(self, key, default=None):
        return self.values.get(key, default)


class Cache:
    def __init__(self, overrides_by_chat):
        self.storage = {int(k): {"overrides": copy.deepcopy(v)}
                        for k, v in overrides_by_chat.items()}
        self.fail_checked = False
        self.calls = []
    async def get_chat_params(self, chat_id):
        self.calls.append("read")
        if self.fail_checked:
            return {}
        return copy.deepcopy(self.storage.get(int(chat_id), {"overrides": {}}))
    async def get_chat_params_checked(self, chat_id):
        self.calls.append("checked")
        if self.fail_checked:
            return {}, False
        return await self.get_chat_params(chat_id), True
    async def get_chat_params_fresh(self, chat_id):
        self.calls.append("fresh")
        return copy.deepcopy(self.storage.get(int(chat_id), {"overrides": {}})), "ts", True


def doc(text, order="o1", directive="d1"):
    from services.shop_personality_session import build_override
    return build_override(order_id=order, directive_id=directive,
                          core_text=text, expires_at=time.time() + 3600,
                          revision=1, chat_id=CHAT)


async def probes() -> dict:
    from services import chat_params, hot_config as hot
    from services import prompt_composer as pc
    from services.shop_personality_session import (
        PERSONALITY_OVERRIDE_KEY, personality_user_key,
    )
    out = {}
    hot.set_config_cache(Hot({
        "character.core": {"enabled": True, "detail_level": "full",
                           "full_text": BASE, "compact_text": BASE},
        "flags.unified_composer_enabled": True,
        "flags.character_core_enabled": True,
        "flags.persona_enabled": True,
        "flags.character_layers_enabled": True,
        "flags.speech_style_policy_enabled": True,
    }))
    # 1. participant overlay under active chat-wide paid personality
    cache = Cache({CHAT: {
        PERSONALITY_OVERRIDE_KEY: doc(ROLE_A, "o1", "d1"),
        personality_user_key(7): doc(ROLE_B, "o2", "d2"),
    }})
    chat_params.set_chat_params_cache(cache)
    pc.reset_state()
    ref = await pc.resolve_core_ref(CHAT, speaker_user_id=7)
    out["participant_under_chat_temp"] = {
        "ok": ref.text == ROLE_A and ROLE_B not in ref.text,
        "core_has_A": ROLE_A in ref.text,
        "core_has_B": ROLE_B in ref.text,
        "actual": ref.text,
    }
    # 2. cache read failure with authoritative fresh source available
    cache2 = Cache({CHAT: {PERSONALITY_OVERRIDE_KEY: doc(ROLE_A)}})
    cache2.fail_checked = True
    chat_params.set_chat_params_cache(cache2)
    pc.reset_state()
    ref2 = await pc.resolve_core_ref(CHAT)
    out["cache_failure_fresh_fallback"] = {
        "ok": ref2.text == ROLE_A and ref2.source == "temporary"
              and "fresh" in cache2.calls,
        "source": ref2.source,
        "has_A": ROLE_A in ref2.text,
        "fresh_used": "fresh" in cache2.calls,
    }
    # 3. both sources unavailable -> truthful degradation, no false success
    cache3 = Cache({CHAT: {PERSONALITY_OVERRIDE_KEY: doc(ROLE_A)}})
    cache3.fail_checked = True
    async def _fresh_down(chat_id):
        return {}, None, False
    cache3.get_chat_params_fresh = _fresh_down
    chat_params.set_chat_params_cache(cache3)
    pc.reset_state()
    ref3 = await pc.resolve_core_ref(CHAT)
    out["cache_unavailable_truthful"] = {
        "ok": bool(getattr(ref3, "degraded", False))
              and getattr(ref3, "resolution_state", "") == "unavailable"
              and ref3.source != "temporary" and ROLE_A not in ref3.text,
        "degraded": bool(getattr(ref3, "degraded", False)),
        "resolution_state": getattr(ref3, "resolution_state", ""),
        "source": ref3.source,
    }
    # 4. summary L2 composer role
    cache4 = Cache({CHAT: {PERSONALITY_OVERRIDE_KEY: doc(ROLE_A)}})
    chat_params.set_chat_params_cache(cache4)
    pc.reset_state()
    from services import summary_l2_writer as slw
    pkg = {
        "schema_version": 2, "status": "ok",
        "threads": [{"thread_id": "t", "name": "t", "description": "d",
                     "chronology": [{"message_id": 1, "timestamp": 1,
                                     "topic_ids": ["t"]}],
                     "facts": [{"text": "f", "evidence_message_ids": [1]}],
                     "evidence_ids": [1],
                     "fragments": [{"message_id": 1, "author_id": 1,
                                    "display_name": "A", "timestamp": 1,
                                    "reply_to_id": None, "text": "f"}]}],
        "unassigned_message_ids": [], "service": {"response_mode": "serious"},
        "budget": {"kind": "tokens", "limit": 30000, "estimated": 1,
                   "fits": True},
    }
    class LLM:
        def __init__(self): self.calls = []
        async def generate(self, messages, **kwargs):
            self.calls.append([dict(m) for m in messages])
            return json.dumps({"schema_version": 1, "title": "T",
                               "paragraphs": [{"text": "f", "emphasis": None}]})
    llm = LLM()
    await slw.run_l2(llm, pkg, chat_id=CHAT, correlation_id="probe-l2",
                     system_prompt="SUMMARY GENRE CANON")
    sys0 = llm.calls[0][0]["content"] if llm.calls else ""
    out["summary_l2_active_role"] = {
        "ok": sys0.count(ROLE_A) == 1 and ROLE_B not in sys0,
        "count_A": sys0.count(ROLE_A),
        "count_B": sys0.count(ROLE_B),
    }
    # 5. summary revision role helper / composition
    try:
        from services import summary_l2_review as slr
        helper = getattr(slr, "_with_active_role", None)
        if helper is not None:
            rev_sys = await helper("REVISER BASE", chat_id=CHAT,
                                   run_id="probe-rev")
            out["summary_review_revision_role"] = {
                "ok": rev_sys.count(ROLE_A) == 1,
                "count_A": rev_sys.count(ROLE_A),
            }
        else:
            out["summary_review_revision_role"] = {"ok": False,
                                                   "reason": "no_revision_role_layer"}
    except Exception as exc:
        out["summary_review_revision_role"] = {"ok": False,
                                               "reason": type(exc).__name__}
    # 6. metadata dedup on a reused composed request (production helper
    # called by Direct continuation / summary correction; base lacks it)
    try:
        cache6 = Cache({CHAT: {PERSONALITY_OVERRIDE_KEY: doc(ROLE_A)}})
        chat_params.set_chat_params_cache(cache6)
        pc.reset_state()
        sys1, m1 = await pc.compose_speech_system(
            chat_id=CHAT, writer="l2_writer", run_id="probe-meta",
            base_prompt="BASE CANON", base_source="code",
            profile="speech_plain", channel="plain", html_safe=True,
            include_mode_block=True, include_speech_base=True,
            identity_skipped="identity_absent")
        reuse = getattr(pc, "reuse_composed_speech_system", None)
        if reuse is None:
            out["metadata_dedup"] = {"ok": False,
                                     "reason": "no_reused_request_path"}
        else:
            sys2 = await reuse(
                chat_id=CHAT, writer="l2_writer", run_id="probe-meta",
                system=sys1, profile="speech_plain", channel="plain",
                html_safe=True, include_speech_base=True)
            out["metadata_dedup"] = {
                "ok": sys2 == sys1 and sys2.count(ROLE_A) == 1,
                "count_A": sys2.count(ROLE_A),
                "same_system": sys2 == sys1,
            }
    except Exception as exc:
        out["metadata_dedup"] = {"ok": False,
                                 "reason": type(exc).__name__}
    # 7. authorial fallback pinned snapshot despite cache flip during build
    cache7 = Cache({CHAT: {PERSONALITY_OVERRIDE_KEY: doc(ROLE_B)}})
    chat_params.set_chat_params_cache(cache7)
    pc.reset_state()
    from services import mca_authorial_speech as au
    orig_compose = pc.compose_prompt
    def _boom(plan):
        cache7.storage[CHAT]["overrides"][PERSONALITY_OVERRIDE_KEY] = doc(ROLE_A)
        raise RuntimeError("builder boom")
    pc.compose_prompt = _boom
    try:
        system7, _m = await au.authorial_system(
            chat_id=CHAT, writer="nostalgia_writer", genre="nostalgia",
            legacy_canon="NOSTALGIA LEGACY", core_canon="NOSTALGIA CORE")
    finally:
        pc.compose_prompt = orig_compose
    out["authorial_fallback_pinned_role"] = {
        "ok": system7.count(ROLE_B) == 1 and ROLE_A not in system7,
        "has_B": ROLE_B in system7,
        "has_A": ROLE_A in system7,
    }
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(probes()), ensure_ascii=False))
