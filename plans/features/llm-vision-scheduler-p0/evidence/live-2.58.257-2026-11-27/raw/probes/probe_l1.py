# -*- coding: utf-8 -*-
"""L1 live probe on deployed 2.58.257 (in-process, real provider, no Telegram).

Run: cwd=/var/www/admin_bot, venv python, reads bot_settings READ-ONLY from PG.
No writes: ConfigCache is NOT used (it runs DDL/seeds); a read-only dict cache
is injected into services.hot_config instead. All chat I/O is patched to
in-memory doubles; the model call is the real LLMClient on the effective route.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, "/var/www/admin_bot")
os.chdir("/var/www/admin_bot")

import config.settings  # noqa: E402  (load_dotenv -> os.environ)
from config.settings import settings  # noqa: E402

CHAT_ID = -1001234567890
STUBBED: dict[str, list[str]] = {"db": [], "memory": []}
LOGS: list[str] = []


class RoCache:
    """Read-only ConfigCache stand-in: only .get(key, default) is used by
    services.hot_config.get; no `pg` attribute -> LLMClient analytics no-op."""

    def __init__(self, data: dict):
        self._data = data

    def get(self, key, default=None):
        value = self._data.get(key, default)
        return default if value is None else value


async def load_hot() -> dict:
    import asyncpg
    from services.param_catalog import normalize_value
    dsn = os.getenv("POSTGRES_DSN")
    if not dsn:
        raise RuntimeError("POSTGRES_DSN absent")
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch("SELECT key, value FROM bot_settings")
    finally:
        await conn.close()
    data = {r["key"]: normalize_value(r["key"], r["value"]) for r in rows}
    from services import hot_config
    hot_config.set_config_cache(RoCache(data))
    return data


class _LogTap(logging.Handler):
    NAMES = ("services.llm_client", "services.agentic_events")

    def emit(self, record):
        if record.name in self.NAMES:
            try:
                LOGS.append(record.getMessage())
            except Exception:
                pass


def _install_tap() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(_LogTap())


class FakeMemory:
    """Same contract as tests/test_direct_chat.py::FakeMemory (window + rag)."""

    def __init__(self, window=None, rag=""):
        self.window = window if window is not None else []
        self.rag = rag
        self.memorized = []

    async def get_window_messages(self, chat_id):
        return self.window

    async def get_rag_context(self, chat_id, query, **kw):
        return self.rag

    async def get_rag_facts(self, chat_id, query, **kw):
        return [("chat_history", self.rag, None)] if self.rag else []

    async def retrieve_fact_candidates(self, chat_id, query, **kw):
        return []

    async def rerank_rag_facts(self, query, facts):
        return list(facts)

    async def memorize_facts(self, chat_id, raw_text, source_type,
                             target_user=None, **kw):
        self.memorized.append({"raw": raw_text, "source": source_type})

    async def memorize_self_reply(self, chat_id, essence):
        return 1

    def __getattr__(self, name):
        STUBBED["memory"].append(name)

        async def _stub(*a, **k):
            return None
        return _stub


class FakeDB:
    """Same minimal double as tests/test_direct_chat.py::FakeDB."""

    async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
        return None

    async def last_bot_replies(self, chat_id, limit, now):
        return []

    async def get_user_tone_preset(self, chat_id, user_id):
        return None

    async def set_user_tone_preset(self, chat_id, user_id, preset):
        return None

    async def get_protected_facts(self, chat_id, user_name,
                                  include_chat_level=True):
        return []

    async def clear_direct_dialogue(self, chat_id, target_user):
        return 0

    async def forget_direct_facts(self, chat_id, target_user, phrase, now_ts):
        return 0

    def __getattr__(self, name):
        STUBBED["db"].append(name)

        async def _stub(*a, **k):
            return None
        return _stub


def _user(user_id=10, first_name="Вася", username="vasya"):
    u = MagicMock()
    u.id = user_id
    u.first_name = first_name
    u.last_name = "Пупкин"
    u.username = username
    u.is_bot = False
    return u


def _message(text, message_id=100, reply=None, chat_id=CHAT_ID):
    m = MagicMock()
    m.text = text
    m.message_id = message_id
    m.chat = MagicMock()
    m.chat.id = chat_id
    m.from_user = _user()
    m.reply_to_message = reply
    for attr in ("photo", "video", "video_note", "voice", "audio",
                 "animation", "sticker", "document", "web_page"):
        setattr(m, attr, None)
    return m


def _bot_reply(message_id=7, text="предыдущее сообщение"):
    m = MagicMock()
    m.message_id = message_id
    m.text = text
    m.from_user = MagicMock()
    m.from_user.id = 8802473181
    m.web_page = None
    for attr in ("photo", "video", "video_note", "voice", "audio",
                 "animation", "sticker", "document"):
        setattr(m, attr, None)
    return m


def _bot():
    bot = AsyncMock()
    sent = MagicMock()
    sent.message_id = 999
    bot.send_message = AsyncMock(return_value=sent)
    return bot


def _window(rows):
    out = []
    for who, text in rows:
        m = MagicMock()
        m.message_id = 100 + len(out)
        m.text = text
        m.from_user = _user() if who != "бот" else _bot_reply()
        m.is_bot = who == "бот"
        out.append(m)
    return out


async def build_client():
    from services.llm_client import LLMClient
    from services import hot_config as hot
    return LLMClient(
        hot.get("models.llm_base_url", settings.LLM_BASE_URL),
        hot.get("keys.llm_api_key", settings.LLM_API_KEY),
        hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
        hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
        embed_base_url=hot.get("models.embedding_base_url",
                               settings.EMBEDDING_BASE_URL),
        embed_api_key=hot.get("keys.embedding_api_key",
                              settings.EMBEDDING_API_KEY),
    )


async def make_service(llm, memory):
    from services.direct_chat_service import DirectChatService
    from services.summary_aliases import AliasResolver
    import services.direct_chat_service as dcs
    svc = DirectChatService(memory, FakeDB(), llm, AliasResolver("{}"),
                            bot_id=8802473181, bot_username="test_bot")
    svc._build_user_content = AsyncMock(return_value=[])
    svc._image_pre_gate_block = AsyncMock(return_value=None)
    svc._dig_pre_gate_block = AsyncMock(return_value=None)
    svc._send_direct_answer = AsyncMock(return_value=999)
    svc.remember_bot_reply = AsyncMock()
    react = AsyncMock()
    dcs.react_moai = react
    return svc, react


async def run_turn(llm, label, text, *, reply_to_bot=False, window_rows=None):
    from services import direct_l1 as l1
    memory = FakeMemory(window=_window(window_rows or [
        ("вася", "вчера обсуждали модели и цены"),
        ("бот", "да, дешёвая оказалась медленнее"),
    ]))
    svc, react = await make_service(llm, memory)
    msg = _message(text, message_id=555,
                   reply=_bot_reply(text="да, дешёвая оказалась медленнее")
                   if reply_to_bot else None)
    user = _user()
    LOGS.clear()
    try:
        l1.reset_turn_trace(CHAT_ID)
    except Exception:
        pass
    t0 = time.perf_counter()
    err = ""
    try:
        await svc.handle(_bot(), msg, user)
    except Exception as exc:                      # honest capture
        err = "%s: %s" % (type(exc).__name__, str(exc)[:200])
    elapsed = round(time.perf_counter() - t0, 2)
    diag = {}
    try:
        diag = l1.get_l1_diagnostics(CHAT_ID) or {}
    except Exception:
        pass
    trace = {}
    try:
        rows = l1.get_turn_trace(CHAT_ID, 1) or []
        if rows:
            trace = rows[-1] if isinstance(rows[-1], dict) else dict(rows[-1])
    except Exception:
        pass
    reply_sent = bool(svc._send_direct_answer.await_count)
    react_calls = []
    for call in react.await_args_list:
        kw = dict(call.kwargs)
        react_calls.append({"reaction": str(kw.get("reaction") or ""),
                            "reason": str(kw.get("reason") or "")})
    plan_logs = [ln for ln in LOGS if ln.startswith("event=L1_PLAN")]
    llm_logs = [ln for ln in LOGS if ln.startswith("LLM request")
                and "step=l1_planner" in ln]
    return {
        "label": label,
        "text": text[:160],
        "reply_to_bot": reply_to_bot,
        "elapsed_s": elapsed,
        "error": err,
        "reply_sent": reply_sent,
        "react_calls": react_calls,
        "l1_plan_event": plan_logs[-1] if plan_logs else "",
        "llm_request_logs": llm_logs,
        "diagnostics": {k: v for k, v in diag.items() if k.startswith("l1_")},
        "turn_trace_l1": {k: v for k, v in trace.items()
                          if k.startswith("l1") or k in ("action", "override",
                                                         "fallback", "slot")},
    }


async def negative_case(llm):
    """Real provider bytes, deliberately tiny output budget -> empty/truncated
    answer must be classified, not treated as success; bounded in time."""
    from services import direct_l1 as l1
    from services.llm_client import LLMBadResponseError
    from services import llm_client as lc
    out = {"payload": "step=l1_planner, max_output_tokens=8, output_field=max_tokens"}
    t0 = time.perf_counter()
    try:
        text = await llm.generate(
            [{"role": "system", "content": "Верни JSON-план."},
             {"role": "user", "content": "Дай JSON: {\"action\":\"reply\"}"}],
            step="l1_planner", module="direct_chat", chat_id=None,
            max_output_tokens=8, output_field="max_tokens")
        out["outcome"] = "text_returned"
        out["text_empty"] = not str(text or "").strip()
        out["text_len"] = len(str(text or ""))
        out["plan_present"] = bool(str(text or "").strip())
    except Exception as exc:
        out["outcome"] = "exception"
        out["exc_type"] = type(exc).__name__
        out["exc_is_bad_response"] = isinstance(exc, LLMBadResponseError)
        out["response_kind"] = str(getattr(exc, "response_kind", "") or "")
        out["finish_reason"] = str(getattr(exc, "llm_finish_reason", "")
                                   or getattr(exc, "finish_reason", "") or "")
        out["plan_present"] = False
    out["elapsed_s"] = round(time.perf_counter() - t0, 2)
    try:
        out["failure_mode"] = l1.resolve_failure_mode(
            plan_present=bool(out.get("plan_present")))
    except Exception as exc:
        out["failure_mode"] = "ERR %s" % type(exc).__name__
    out["failure_mode_is_success"] = out.get("failure_mode") == "success"
    try:
        out["classify_empty"] = lc.classify_chat_response(
            {"choices": [{"message": {"content": ""},
                          "finish_reason": "length"}]}).kind
        out["classify_reasoning_only"] = lc.classify_chat_response(
            {"choices": [{"message": {"content": None,
                                      "reasoning_content": "x"}}]}).kind
    except Exception as exc:
        out["classify_empty"] = "ERR %s" % type(exc).__name__
    return out


async def route_facts(llm):
    from services import direct_l1 as l1
    slot = l1.resolve_l1_model(CHAT_ID)
    route = await l1.resolve_l1_route(slot, llm)
    facts = route.as_event_fields()
    facts["model_slot_dedicated"] = bool(slot.dedicated)
    facts["key_present"] = bool(slot.api_key)
    facts["l1_timeout_override"] = l1.l1_timeout_seconds()
    facts["l1_max_output_override"] = l1.l1_max_output_tokens()
    facts["fallback_enabled"] = l1.l1_fallback_enabled()
    return facts


def flags():
    names = ("DIRECT_L1_ENABLED", "DIRECT_DECISION_MAKING_ENABLED",
             "PERSONA_ENABLED", "DIRECT_L1")
    out = {}
    for n in names:
        if hasattr(settings, n):
            v = getattr(settings, n)
            out[n] = bool(v) if isinstance(v, bool) else str(v)[:40]
    return out


async def main(out_path: str) -> None:
    hot_data = await load_hot()
    _install_tap()
    result = {}
    result["flags"] = flags()
    result["hot_keys_sample"] = {
        k: ("present" if k.startswith("keys.") else str(v)[:80])
        for k, v in hot_data.items()
        if k in ("models.llm_model_name", "models.llm_base_url",
                 "keys.llm_api_key")
    }
    llm = await build_client()
    try:
        result["route"] = await route_facts(llm)
    except Exception as exc:
        result["route"] = "ERR %s: %s" % (type(exc).__name__, str(exc)[:160])
    turns = []
    cases = [
        ("T1_reply_addressed", "Привет! Объясни в двух словах, чем "
                               "отличается TCP от UDP?", False, None),
        ("T2_react_reply_to_bot", "ахаха, ну ты выдал 😄", True, None),
        ("T3_silent_short_ack", "ок", True, None),
        ("T4_ambient_not_addressed", "кстати, завтра созвон в 11 у меня",
         False, None),
    ]
    for label, text, reply_to_bot, window in cases:
        turns.append(await run_turn(llm, label, text,
                                    reply_to_bot=reply_to_bot,
                                    window_rows=window))
    result["turns"] = turns
    try:
        result["negative_case"] = await negative_case(llm)
    except Exception as exc:
        result["negative_case"] = "ERR %s: %s" % (type(exc).__name__,
                                                  str(exc)[:200])
    result["stubbed_db_attrs"] = sorted(set(STUBBED["db"]))
    result["stubbed_memory_attrs"] = sorted(set(STUBBED["memory"]))
    with open(out_path, "w") as fh:
        json.dump(result, fh, ensure_ascii=True, indent=1, default=str)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
    print("l1_probe_done")
