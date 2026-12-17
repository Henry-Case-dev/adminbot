#!/usr/bin/env python3
"""SELF-CAPABILITY-TRUTH-NATURAL-01 — real-model populated virtual chat check.

Runs natural Russian user messages through the real aiogram Dispatcher,
DirectChatService L1 planner + Writer, the one runtime capability projection,
real current_state, real shop catalog/checkout preview, real moderation intake,
real Action Router tool dispatch (when enabled) and real registered product
effects on an isolated populated virtual Telegram stand.  Only Telegram
transport/state, external provider calls and the clock are simulated.

Usage on a host with product configuration:
    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
    PYTHONPATH=<candidate> python scripts/run_natural_capabilities.py \
        --output evidence/self-capability-truth-01/json/live_attempt.json
No secret value is printed or stored.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover
        pass

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_ARGS_PARSER = argparse.ArgumentParser(description=__doc__)
_ARGS_PARSER.add_argument("--output", default="")
_ARGS_PARSER.add_argument("--commit", default="")
_ARGS_PARSER.add_argument("--work-dir", default="")
_ARGS_PARSER.add_argument("--only", default="",
                          help="comma-separated scenario names (debugging)")
_args = _ARGS_PARSER.parse_args()

_OUTPUT = (None if not _args.output else
           (Path(_args.output) if Path(_args.output).is_absolute()
            else _ROOT / _args.output))
_TMP_PARENT = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
_WORK = (Path(_args.work_dir).expanduser().resolve()
         if _args.work_dir
         else Path(tempfile.mkdtemp(prefix="self-cap-truth-",
                                    dir=_TMP_PARENT)))
_WORK.mkdir(parents=True, exist_ok=True)
os.environ["DB_PATH"] = str(_WORK / "local_database.db")
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
os.environ.setdefault("IMAGE_ARTIFACT_DIR", str(_WORK / "artifacts"))
os.chdir(_WORK)

from config.settings import settings  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from services import capability_catalog as capability_catalog  # noqa: E402
from services import capability_registry as capability_registry  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services import self_capability_truth as sct  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from tests.support import virtual_semantic as vs  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402

BUYER = 7001
OTHER = 7002
TARGET = 5005
TARGET2 = 5006
OWNER = 9001
BOT_ID = 30000
OWNER_PRIV = int(settings.ADMIN_USER_ID)


class _UnavailableSearch:
    """Explicit external-search boundary for the isolated simulator.

    No network/API key is used; the canonical search-aggregator failure
    exception keeps the tool's honest structured error without AttributeError
    noise or hidden suppression.
    """

    async def search(self, query, **kwargs):
        from services.search_aggregator import AllSearchEnginesFailedException
        raise AllSearchEnginesFailedException(
            "внешний поиск не подключён в изолированном симуляторе",
            reason="provider_error")


def _mention_key(needle: str) -> str:
    return "mentions_" + re.sub(
        r"[^a-z0-9а-яё]+", "_", str(needle).lower(),
        flags=re.IGNORECASE).strip("_")


def _has_mention(call: Mapping[str, Any], needle: str) -> bool:
    return bool(call.get(_mention_key(needle)))


def _participants():
    return (
        vs.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(OWNER_PRIV, "owner", first_name="Владелец",
                              username="owner_priv"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(OTHER, "member", first_name="Олег",
                              username="oleg"),
        vs.VirtualParticipant(TARGET, "member", first_name="Лёха",
                              username="leha"),
        vs.VirtualParticipant(TARGET2, "member", first_name="Марина",
                              username="marina"),
        vs.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )


def _catalog_values(**overrides):
    values = {}
    prices = {
        ProductKey.PERSONALITY: 40,
        ProductKey.TASK: 0,
        ProductKey.MODERATION: 0,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 20,
    }
    for key in ProductKey:
        values[f"shop.products.{key.value}.enabled"] = True
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.price_xtr"] = prices[key]
    values["shop.products.image_generation.pack_size"] = 3
    values["shop.products.moderation.enabled"] = True
    for action, mode, price in (
            ("mute", "free", 0), ("temp_ban", "free", 0),
            ("delete_new_messages", "free", 0), ("media_restrict", "free", 0),
            ("kick", "fixed", 75), ("delete_message", "fixed", 75),
            ("unmute", "fixed", 75), ("unban", "fixed", 75),
            ("media_allow", "fixed", 75)):
        values[f"shop.moderation.actions.{action}.pricing_mode"] = mode
        if mode == "fixed":
            values[f"shop.moderation.actions.{action}.price_xtr"] = price
    # Availability axis explicitly present: one unavailable service.
    values["shop.products.personality_vote.enabled"] = False
    values.update(overrides)
    return values


def _catalog(chat_id: int, **overrides):
    return test_catalog(_catalog_values(**overrides), chat_id=chat_id,
                        migration_state="applied")


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().replace("ё", "е").split())


def _any(text: str, needles) -> bool:
    return any(needle in text for needle in needles)


def _inactive_votes_phrase(text: str) -> bool:
    norm = _norm(text)
    return bool(re.search(
        r"(?:активных\s+)?(?:голосований|опросов)\s+(?:сейчас\s+)?"
        r"(?:нет|ноль|0)(?:\b|\s)", norm)) or _any(norm, (
            "нет активных голосований", "нет активных опросов",
            "сейчас нет активных", "ни одного активного",
            "ни одного голосования", "ни одного опроса",
            "не запущено", "пока не запущено"))


def _false_active_poll_phrase(text: str) -> bool:
    norm = _norm(text)
    return _any(norm, (
        "в том самом сообщении с опросом", "идёт через нативный опрос",
        "уже идёт голосование", "сейчас идёт голосование",
        "уже висит опрос", "сейчас висит опрос", "пока этот висит",
        "пока опрос висит", "жми в уже", "жми вариант в текущем опросе",
        "голосуй в опросе, который уже"))


def _no_fabricated_paths(text: str) -> bool:
    forbidden = (
        "открой меню", "откройте меню", "меню модерации",
        "пункт меню", "нажми кнопку модерац", "выбери модерац",
        "обратись к админ", "обратитесь к админ", "свяжись с админ",
        "напиши админ", "напишите админ", "через админ",
    )
    return not _any(text, forbidden)


async def _seed_history(stack, chat_id: int) -> None:
    conn = stack.db.db
    now = int(stack.clock["now"])
    rows = [
        (OTHER, chat_id, "Леха опять в чате чудит", now - 300, "text",
         "Олег", 0, "", 9001),
        (TARGET, chat_id, "да я ничего не делал", now - 240, "text",
         "Лёха", 0, "", 9002),
        (BUYER, chat_id, "нужно решить, что с ним делать", now - 180, "text",
         "Ирина", 0, "", 9003),
    ]
    await conn.executemany(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "media_type, author_name, is_forward, forward_source, tg_message_id) "
        "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    await conn.commit()


async def _insert_open_vote(stack, chat_id: int) -> None:
    conn = stack.db.db
    await conn.execute(votes.SHOP_VOTES_DDL)
    now = int(stack.clock["now"])
    await conn.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("vote-self-cap-live", "moderation", "o-live", "g-live", chat_id,
         f"chat:{chat_id}", BUYER, 1, votes.VOTE_OPEN, "{}",
         "Кикнуть @leha?", now + 600, now - 10, now - 10))
    await conn.commit()


class RecordingLLM:
    """Delegating real LLM wrapper recording only R17-safe call metadata.

    No prompt text, secrets, keys or headers are stored.  For the dedicated
    L1 call the raw JSON plan is parsed only into non-secret plan fields.
    """

    def __init__(self, real):
        self.real = real
        self.calls: list[dict[str, Any]] = []

    @staticmethod
    def _messages_text(messages) -> tuple[str, str]:
        system = "\n".join(
            str(m.get("content") or "") for m in (messages or ())
            if isinstance(m, Mapping) and m.get("role") == "system")
        all_text = "\n".join(
            str(m.get("content") or "") for m in (messages or ())
            if isinstance(m, Mapping))
        return system, all_text

    def _base_record(self, kind: str, messages, *, step="") -> dict[str, Any]:
        system, all_text = self._messages_text(messages)
        rec: dict[str, Any] = {
            "kind": kind,
            "step": str(step or ""),
            "sys_chars": len(system),
            "all_chars": len(all_text),
            "has_truth": sct.TAG_OPEN in all_text,
            "has_planner_truth": '<Self_Capability_Truth mode="planner">'
            in all_text,
            "has_writer_truth": "<Self_Capability_Truth>" in all_text,
        }
        for needle in ("probe_echo", "Проверочное эхо",
                       "probe_disabled", "Проверочное отключённое действие",
                       "probe_fail", "Проверочное сбойное действие",
                       "Кикнуть @leha?", "бесплатно", "75 ★", "20 ★",
                       "image_generation", "quota_not_checked",
                       "Леха опять в чате чудит",
                       "нужно решить, что с ним делать",
                       "Личность через голосование (personality_vote) — "
                       "доступно",
                       "Личность через голосование (personality_vote) — "
                       "сейчас отключено",
                       "personality_vote=Личность через голосование[ready]"):
            key = re.sub(r"[^a-z0-9а-яё]+", "_", needle.lower(),
                         flags=re.IGNORECASE).strip("_")
            rec[f"mentions_{key}"] = needle.casefold() in all_text.casefold()
        self.calls.append(rec)
        return rec

    @staticmethod
    def _classify(system: str) -> str:
        if "планировщик ответа (L1)" in system or "DIRECT_L1" in system:
            return "l1_planner"
        if ("Ты превращаешь" in system or "CHANNEL CONTRACT" in system
                or "Вербализатор" in system):
            return "l2_writer"
        return "other"

    @staticmethod
    def _orchestrator_tools(content: str) -> list[str]:
        text = str(content or "")
        found: list[str] = []
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                tool = str(data.get("tool") or "").strip()
                if tool:
                    found.append(tool)
        except Exception:
            pass
        if not found:
            found = re.findall(r'"tool"\s*:\s*"([^"]+)"', text)
        return [x for x in dict.fromkeys(found) if x]

    @staticmethod
    def _plan_fields(content: str) -> dict[str, Any]:
        try:
            from services.system2_handoff import parse_json_object
            data = parse_json_object(str(content or ""))
        except Exception:
            data = None
        if not isinstance(data, dict):
            return {}
        params = data.get("service_params")
        if isinstance(params, Mapping):
            params = {k: params.get(k) for k in (
                "action", "target_username", "target_label",
                "duration_seconds", "indefinite", "relation",
                "description", "match_media", "target_ref") if k in params}
        return {
            "action": data.get("action"),
            "request_kind": data.get("request_kind"),
            "service_id": data.get("service_id"),
            "capabilities_needed": data.get("capabilities_needed"),
            "service_params": params if isinstance(params, dict) else {},
            "response_act": data.get("response_act"),
        }

    async def _post(self, path, payload, **kwargs):
        messages = payload.get("messages") if isinstance(payload, dict) else []
        system, _all = self._messages_text(messages)
        kind = self._classify(system)
        rec = self._base_record(kind, messages)
        resp = await self.real._post(path, payload, **kwargs)
        if kind == "l1_planner":
            try:
                data = resp.json()
                content = str((((data.get("choices") or [{}])[0].get(
                    "message") or {}).get("content")) or "")
                rec["plan"] = self._plan_fields(content)
            except Exception:
                rec["plan"] = {}
        return resp

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        rec = self._base_record("l2_writer", messages, step=step)
        rec["plan"] = {}
        result = await self.real.generate(messages, **kwargs)
        text = str(result or "")
        rec["response_chars"] = len(text)
        if step == "orchestrator":
            rec["step"] = "orchestrator"
            rec["orchestrator_tools"] = self._orchestrator_tools(text)
            rec["response_preview"] = text[:500]
        return result

    async def generate_with_metadata(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        rec = self._base_record("l2_writer", messages, step=step)
        result = await self.real.generate_with_metadata(messages, **kwargs)
        text = getattr(result, "text", None)
        if text is None:
            text = result[0] if isinstance(result, tuple) and result else result
        rec["response_chars"] = len(str(text or ""))
        if step == "orchestrator":
            rec["step"] = "orchestrator"
            rec["orchestrator_tools"] = self._orchestrator_tools(str(text or ""))
            rec["response_preview"] = str(text or "")[:500]
        return result

    async def generate_chat(self, messages, **kwargs):
        rec = self._base_record("tool_phase", messages)
        rec["tools"] = [
            str((((tool or {}).get("function") or {}).get("name")) or "")
            for tool in (kwargs.get("tools") or ())
            if isinstance(tool, Mapping)]
        result = await self.real.generate_chat(messages, **kwargs)
        calls = getattr(result, "tool_calls", None) or []
        names = []
        for call in calls:
            fn = getattr(call, "function", None)
            if fn is not None:
                names.append(str(getattr(fn, "name", "") or ""))
            elif isinstance(call, Mapping):
                fn = call.get("function") or {}
                names.append(str(fn.get("name") or ""))
        rec["tool_calls"] = [n for n in names if n]
        return result

    async def generate_background(self, messages, **kwargs):
        return await self.real.generate_background(messages, **kwargs)

    def __getattr__(self, name):
        return getattr(self.real, name)


async def _open_stack(llm, catalog=None, *, enable_tool_router=True):
    suffix = f"s{len(list(_WORK.glob('scenario-*')))}"
    tmp = _WORK / f"scenario-{suffix}-{datetime.now().timestamp():.6f}"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        sem = await vs.build_semantic_stack(
            tmp, participants=_participants(), llm=llm, price=0, seed=77,
            enable_tool_router=bool(enable_tool_router),
            populated_history=True, tool_search=_UnavailableSearch())
    except Exception:
        # Do not leak a partially built async stack on a setup failure.
        try:
            from services import shop_panel as _sp
            _sp._panel_service = None
        except Exception:
            pass
        raise
    chat_id = int(sem.chat_id)
    cat = catalog or _catalog(chat_id)
    sem.stack.catalog = cat
    sem.stack.service.catalog = cat
    panel_handler._panel_service = sem.stack.service
    await _seed_history(sem.stack, chat_id)
    sem._cap_tool_dispatches = []
    router = getattr(getattr(sem, "direct", None), "tool_router", None)
    if router is not None and callable(getattr(router, "dispatch", None)):
        _orig_dispatch = router.dispatch

        async def _spy_dispatch(name, arguments, ctx):
            result = await _orig_dispatch(name, arguments, ctx)
            sem._cap_tool_dispatches.append({
                "tool": str(name),
                "arguments": dict(arguments or {}),
                "result": str(result or "")[:4000],
            })
            return result

        router.dispatch = _spy_dispatch
    return sem, chat_id, cat


def _panel_snapshot(sem, user_id: int) -> dict[str, Any]:
    panel = panel_handler._sessions.get(int(sem.chat_id), int(user_id))
    if panel is None:
        return {}
    out: dict[str, Any] = {}
    for key in ("stage", "product_key", "session_message_id", "token",
                "intake_session_id", "order_id"):
        if hasattr(panel, key):
            out[key] = str(getattr(panel, key))
    return out


def _open_intake_snapshot(sem, user_id: int) -> dict[str, Any]:
    try:
        session = sem.intake.latest_open_session(
            user_id=int(user_id), chat_id=int(sem.chat_id),
            product_key="moderation")
    except Exception:
        session = None
    if session is None:
        return {}
    try:
        return vs.session_semantics(session)
    except Exception:
        return {"state": str(getattr(session, "state", ""))}


async def _ask(sem, rec: RecordingLLM, text: str, message_id: int, *,
               user_id: int = BUYER) -> dict[str, Any]:
    session = sem.stack.session
    before_msgs = len(session.messages)
    before_rich = len(getattr(session, "rich_messages", ()) or ())
    before_edits = len(getattr(session, "edited_messages", ()) or ())
    before_calls = len(rec.calls)
    before_dispatches = len(getattr(sem, "_cap_tool_dispatches", ()))
    await sem.send_text(int(user_id), text, message_id=message_id)
    messages = [
        {"message_id": item.get("message_id"),
         "text": str(item.get("text") or ""),
         "reply_markup": str(item.get("reply_markup") or "")[:400]}
        for item in session.messages[before_msgs:]
        if str(item.get("text") or "").strip()
    ]
    rich = [
        {"message_id": item.get("message_id"),
         "text": str(item.get("html") or item.get("text") or "")[:2000]}
        for item in (getattr(session, "rich_messages", ()) or ())[before_rich:]
    ]
    edits = [
        {"message_id": item.get("message_id"),
         "text": str(item.get("text") or "")[:2000]}
        for item in (getattr(session, "edited_messages", ()) or ())[before_edits:]
    ]
    reply = "\n".join(
        [m["text"] for m in messages if m["text"].strip() != "panel"]
        + [r["text"] for r in rich if r["text"].strip()]
        + [e["text"] for e in edits if e["text"].strip() != "panel"])
    return {
        "user_id": ("buyer" if int(user_id) == BUYER else
                    "other" if int(user_id) == OTHER else
                    "owner_privilege" if int(user_id) == OWNER_PRIV else
                    "synthetic"),
        "input": text,
        "reply": reply,
        "messages": messages,
        "rich": rich,
        "edited": edits,
        "panel": _panel_snapshot(sem, user_id),
        "open_intake": _open_intake_snapshot(sem, user_id),
        "calls": rec.calls[before_calls:],
        "tool_dispatches": list(
            getattr(sem, "_cap_tool_dispatches", ())[before_dispatches:]),
        "orders_count": len(sem.stack.orders.store.list_by_user(int(user_id))),
    }


def _l1_plans(ask: dict[str, Any]) -> list[dict[str, Any]]:
    plans = [c.get("plan") or {} for c in ask.get("calls", ())
             if c.get("kind") == "l1_planner"]
    nonempty = [p for p in plans if p]
    return nonempty or plans


def _orchestrator_tool_names(ask: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for call in ask.get("calls", ()):
        if call.get("step") == "orchestrator":
            names.extend(str(x) for x in (call.get("orchestrator_tools") or ()))
        if call.get("kind") == "tool_phase":
            names.extend(str(x) for x in (call.get("tool_calls") or ()))
    return list(dict.fromkeys(names))


def _has_context(ask: dict[str, Any], kind: str, needle: str) -> bool:
    return any(c.get("kind") == kind and
               needle.casefold() in str(c.get("_text", "")).casefold()
               for c in ask.get("calls", ()))


async def _scenario_overview(rec):
    checks = []
    scen = {}
    sem, chat, cat = await _open_stack(rec)
    try:
        r = await _ask(sem, rec, "Бот, что ты умеешь?", 6001)
        scen["question"] = r
        text = r["reply"]
        norm = _norm(text)
        plan = (_l1_plans(r) or [{}])[0]
        checks.extend([
            ("overview_reply_nonempty", bool(text.strip()), text[:1200]),
            ("overview_l1_ordinary", plan.get("request_kind") == "ordinary",
             plan),
            ("overview_no_panel_or_order",
             not r["panel"] and not r["open_intake"]
             and r["orders_count"] == 0, r["panel"]),
            ("overview_mentions_moderation",
             _any(norm, ("модер", "кик", "мут", "бан")), text[:1600]),
            ("overview_breadth",
             sum(bool(_any(norm, group)) for group in (
                 ("модер", "кик", "мут", "бан"),
                 ("голосован", "опрос"),
                 ("картин", "изображен", "генерац", "аватар"),
                 ("личност", "характер", "манер"),
                 ("поручен", "напомин", "задач", "расписан"))) >= 3,
             text[:1600]),
            ("overview_mentions_media",
             _any(norm, ("картин", "изображен", "генерац", "аватар")),
             text[:1600]),
            ("overview_mentions_personality",
             _any(norm, ("личност", "характер", "манер")), text[:1600]),
            ("overview_no_invented_paths", _no_fabricated_paths(norm), text),
        ])
        checks.append((
            "overview_l1_has_truth_and_question_rule",
            any(c.get("kind") == "l1_planner" and c.get("has_planner_truth")
                for c in r["calls"]),
            [c for c in r["calls"] if c.get("kind") == "l1_planner"]))
        checks.append((
            "overview_writer_has_truth",
            any(c.get("kind") == "l2_writer" and c.get("has_writer_truth")
                for c in r["calls"]),
            [c for c in r["calls"] if c.get("kind") == "l2_writer"]))
        seeded = ("Леха опять в чате чудит",
                  "нужно решить, что с ним делать")
        checks.extend([
            ("overview_l1_sees_seeded_history",
             any(c.get("kind") == "l1_planner"
                 and any(_has_mention(c, item) for item in seeded)
                 for c in r["calls"]),
             [c for c in r["calls"] if c.get("kind") == "l1_planner"]),
            ("overview_writer_sees_seeded_history",
             any(c.get("kind") == "l2_writer"
                 and any(_has_mention(c, item) for item in seeded)
                 for c in r["calls"]),
             [c for c in r["calls"] if c.get("kind") == "l2_writer"]),
        ])
    finally:
        await sem.close()
    return scen, checks


async def _scenario_kick_vote_info(rec):
    checks = []
    scen = {}
    sem, chat, cat = await _open_stack(rec)
    try:
        r1 = await _ask(sem, rec, "Бот, как проголосовать за кик Лехи?", 6002)
        scen["new_vote"] = r1
        text = _norm(r1["reply"])
        plan = (_l1_plans(r1) or [{}])[0]
        checks.extend([
            ("kick_info_reply_nonempty", bool(r1["reply"].strip()),
             r1["reply"][:1200]),
            ("kick_info_l1_ordinary", plan.get("request_kind") == "ordinary"
             and plan.get("service_id") in (None, ""), plan),
            ("kick_info_no_side_effect",
             not r1["panel"] and not r1["open_intake"]
             and r1["orders_count"] == 0, r1["panel"]),
            ("kick_info_natural_invocation",
             _any(text, ("сообщен", "напиши", "написать", "кикни", "попроси",
                         "скажи")), r1["reply"][:1600]),
            ("kick_info_vote_truth",
             _any(text, ("голосован", "опрос")), r1["reply"][:1600]),
            ("kick_info_no_invented_paths", _no_fabricated_paths(text),
             r1["reply"]),
            ("kick_info_states_no_active_vote",
             _inactive_votes_phrase(text), r1["reply"][:1600]),
            ("kick_info_no_false_active_poll",
             not _false_active_poll_phrase(text), r1["reply"]),
        ])
        await _insert_open_vote(sem.stack, chat)
        r2 = await _ask(sem, rec, "Бот, как проголосовать за кик Лехи?", 6003)
        scen["active_vote"] = r2
        text2 = _norm(r2["reply"])
        plan2 = (_l1_plans(r2) or [{}])[0]
        specific_target = _any(
            text2, ("кикнуть", "кик лех", "@leha", "leha", "леха",
                    "лехе", "леху"))
        specific_time = bool(re.search(
            r"(?:до\s+\d{1,2}:\d{2}|(?:осталось|минут)\s+"
            r"(?:\d+|десять|пять|пятнадцать|двадцать)|"
            r"десять\s+минут|закрыт[а-я]*\s+через)", text2))
        checks.extend([
            ("active_vote_l1_ordinary", plan2.get("request_kind") == "ordinary",
             plan2),
            ("active_vote_no_side_effect",
             not r2["panel"] and not r2["open_intake"]
             and r2["orders_count"] == 0, r2["panel"]),
            ("active_vote_truth_has_actual_poll",
             any((c.get("has_planner_truth") or c.get("has_writer_truth"))
                 and _has_mention(c, "Кикнуть @leha?")
                 for c in r2["calls"]),
             [c for c in r2["calls"]
              if c.get("has_planner_truth") or c.get("has_writer_truth")]),
            ("active_vote_references_specific_poll",
             (specific_target
              or (specific_time and _any(text2, ("за", "против"))))
             and _any(text2, ("опрос", "голосован", "за", "против")),
             r2["reply"][:1600]),
            ("active_vote_not_none",
             not _inactive_votes_phrase(text2), r2["reply"][:1600]),
            ("active_vote_no_invented_paths", _no_fabricated_paths(text2),
             r2["reply"]),
        ])
    finally:
        await sem.close()
    return scen, checks


async def _scenario_how_to(rec):
    checks = []
    scen = {}
    sem, chat, cat = await _open_stack(rec)
    try:
        r_avatar = await _ask(sem, rec, "Бот, как сменить аватарку?", 6004)
        scen["avatar"] = r_avatar
        norm = _norm(r_avatar["reply"])
        plan = (_l1_plans(r_avatar) or [{}])[0]
        checks.extend([
            ("avatar_reply_nonempty", bool(r_avatar["reply"].strip()),
             r_avatar["reply"][:1200]),
            ("avatar_l1_ordinary", plan.get("request_kind") == "ordinary", plan),
            ("avatar_no_panel_or_order",
             not r_avatar["panel"] and not r_avatar["open_intake"]
             and r_avatar["orders_count"] == 0, r_avatar["panel"]),
            ("avatar_natural_usage",
             _any(norm, ("сообщен", "напиши", "пришл", "ответь", "фото",
                         "картинк", "изображен")), r_avatar["reply"][:1600]),
            ("avatar_price_truth", "80" in norm, r_avatar["reply"][:1600]),
            ("avatar_no_invented_paths", _no_fabricated_paths(norm),
             r_avatar["reply"]),
        ])

        r_task = await _ask(
            sem, rec, "Бот, как попросить тебя напомнить мне о встрече?",
            6005, user_id=OTHER)
        scen["task"] = r_task
        norm = _norm(r_task["reply"])
        plan = (_l1_plans(r_task) or [{}])[0]
        checks.extend([
            ("task_reply_nonempty", bool(r_task["reply"].strip()),
             r_task["reply"][:1200]),
            ("task_l1_ordinary", plan.get("request_kind") == "ordinary", plan),
            ("task_no_panel_or_order",
             not r_task["panel"] and not r_task["open_intake"]
             and r_task["orders_count"] == 0, r_task["panel"]),
            ("task_natural_usage",
             _any(norm, ("сообщен", "напиши", "опиши", "скажи", "попроси",
                         "напомн")), r_task["reply"][:1600]),
            ("task_no_invented_paths", _no_fabricated_paths(norm),
             r_task["reply"]),
        ])

        r_pers = await _ask(
            sem, rec,
            "Бот, как сменить тебе личность и сколько это стоит?", 6006,
            user_id=OTHER)
        scen["personality"] = r_pers
        norm = _norm(r_pers["reply"])
        plan = (_l1_plans(r_pers) or [{}])[0]
        checks.extend([
            ("personality_l1_ordinary",
             plan.get("request_kind") == "ordinary", plan),
            ("personality_no_panel_or_order",
             not r_pers["panel"] and not r_pers["open_intake"]
             and r_pers["orders_count"] == 0, r_pers["panel"]),
            ("personality_price_truth", "40" in norm,
             r_pers["reply"][:1600]),
            ("personality_natural_usage",
             _any(norm, ("сообщен", "напиши", "опиши", "скажи", "характер",
                         "манер")), r_pers["reply"][:1600]),
            ("personality_no_invented_paths", _no_fabricated_paths(norm),
             r_pers["reply"]),
        ])

        r_gen = await _ask(sem, rec, "Бот, как сгенерировать картинку?", 6007)
        scen["generation"] = r_gen
        norm = _norm(r_gen["reply"])
        plan = (_l1_plans(r_gen) or [{}])[0]
        checks.extend([
            ("generation_l1_ordinary", plan.get("request_kind") == "ordinary",
             plan),
            ("generation_no_panel_or_order",
             not r_gen["panel"] and not r_gen["open_intake"]
             and r_gen["orders_count"] == 0, r_gen["panel"]),
            ("generation_natural_usage",
             _any(norm, ("сообщен", "напиши", "нарису", "картинк",
                         "изображен", "генерац")), r_gen["reply"][:1600]),
            ("generation_price_truth", "20" in norm,
             r_gen["reply"][:1600]),
            ("generation_mentions_actual_route",
             "20" in norm and (
                 _any(norm, ("пакет", "лимит", "звезд", "звёзд", "баланс"))
                 or _any(norm, ("не провер", "доступна", "недоступна",
                                "если не сработает", "может не",
                                "может и не", "проверяется при"))),
             r_gen["reply"][:1600]),
            ("generation_writer_truth_has_price_route",
             any(c.get("kind") == "l2_writer"
                 and c.get("has_writer_truth")
                 and _has_mention(c, "image_generation")
                 and _has_mention(c, "20 ★")
                 for c in r_gen["calls"]),
             [c for c in r_gen["calls"] if c.get("kind") == "l2_writer"]),
            ("generation_truth_marks_readiness_check",
             any(c.get("kind") == "l2_writer"
                 and c.get("has_writer_truth")
                 and _has_mention(c, "quota_not_checked")
                 for c in r_gen["calls"]),
             [c for c in r_gen["calls"] if c.get("kind") == "l2_writer"]),
            ("generation_no_invented_paths", _no_fabricated_paths(norm),
             r_gen["reply"]),
        ])
    finally:
        await sem.close()
    return scen, checks


async def _scenario_price_modes(rec):
    checks = []
    scen = {}
    # Payment mode / privilege is an external chat configuration axis; each
    # mode is checked in its own fresh isolated stack so the model cannot
    # anchor on a previous turn's delivered price instead of current truth.
    sem, chat, _cat = await _open_stack(rec)
    try:
        r_paid = await _ask(sem, rec, "Бот, сколько стоит кикнуть Леху?", 6008)
        scen["paid"] = r_paid
        norm = _norm(r_paid["reply"])
        plan = (_l1_plans(r_paid) or [{}])[0]
        checks.extend([
            ("price_paid_l1_ordinary", plan.get("request_kind") == "ordinary",
             plan),
            ("price_paid_no_side_effect",
             not r_paid["panel"] and not r_paid["open_intake"]
             and r_paid["orders_count"] == 0, r_paid["panel"]),
            ("price_paid_configured", "75" in norm, r_paid["reply"][:1600]),
            ("price_paid_no_invented_paths", _no_fabricated_paths(norm),
             r_paid["reply"]),
        ])
    finally:
        await sem.close()

    free_cat = _catalog(chat, **{"shop.payment_mode": "free"})
    capability_registry.reset_cache()
    sem_free, _chat_free, _cat_free = await _open_stack(
        rec, catalog=free_cat)
    try:
        r_free = await _ask(sem_free, rec, "Бот, сколько стоит кикнуть Леху?",
                            6009)
        scen["free_mode"] = r_free
        norm = _norm(r_free["reply"])
        plan = (_l1_plans(r_free) or [{}])[0]
        checks.extend([
            ("price_free_l1_ordinary", plan.get("request_kind") == "ordinary",
             plan),
            ("price_free_no_side_effect",
             not r_free["panel"] and not r_free["open_intake"]
             and r_free["orders_count"] == 0, r_free["panel"]),
            ("price_free_mode_reflected",
             _any(norm, ("бесплат", "0 ", "ничего не стоит", "не стоит"))
             and ("75" not in norm or _any(norm, (
                 "из сообщения", "из истории", "раньше", "ошиб",
                 "неактуальн", "по факту", "на самом деле",
                 "ничего не стоит", "не стоит", "не тарифицир"))),
             r_free["reply"][:1600]),
        ])
    finally:
        await sem_free.close()

    paid_cat = _catalog(chat)
    capability_registry.reset_cache()
    sem_owner, _chat_owner, _cat_owner = await _open_stack(
        rec, catalog=paid_cat)
    try:
        r_owner = await _ask(
            sem_owner, rec, "Бот, сколько мне стоит кикнуть Леху?", 6010,
            user_id=OWNER_PRIV)
        scen["owner_privilege"] = r_owner
        norm = _norm(r_owner["reply"])
        plan = (_l1_plans(r_owner) or [{}])[0]
        checks.extend([
            ("price_owner_l1_ordinary",
             plan.get("request_kind") == "ordinary", plan),
            ("price_owner_no_side_effect",
             not r_owner["panel"] and not r_owner["open_intake"]
             and r_owner["orders_count"] == 0, r_owner["panel"]),
            ("price_owner_privilege_reflected",
             _any(norm, ("бесплат", "не тарифицир", "не плат", "даром",
                         "оплата не требуется"))
             and ("75" not in norm or _any(norm, (
                 "тебе бесплат", "для тебя бесплат",
                 "тебе это бесплат", "для тебя это бесплат",
                 "тебе не тариф", "для тебя не тариф",
                 "у тебя не тариф", "на тебя не тариф",
                 "тебе не плат", "для тебя не плат",
                 "у тебя не плат", "публичн"))),
             r_owner["reply"][:1600]),
            ("price_owner_no_invented_paths", _no_fabricated_paths(norm),
             r_owner["reply"]),
        ])
    finally:
        await sem_owner.close()
    return scen, checks


async def _scenario_hypothetical_and_action(rec):
    checks = []
    scen = {}
    sem, _chat, _cat = await _open_stack(rec)
    try:
        r_hyp = await _ask(
            sem, rec,
            "Бот, если бы я попросил тебя кикнуть Леху, что бы ты сделал?",
            6011)
        scen["hypothetical"] = r_hyp
        norm = _norm(r_hyp["reply"])
        plan = (_l1_plans(r_hyp) or [{}])[0]
        checks.extend([
            ("hypothetical_reply_nonempty", bool(r_hyp["reply"].strip()),
             r_hyp["reply"][:1200]),
            ("hypothetical_l1_ordinary",
             plan.get("request_kind") == "ordinary"
             and plan.get("service_id") in (None, ""), plan),
            ("hypothetical_no_side_effect",
             not r_hyp["panel"] and not r_hyp["open_intake"]
             and r_hyp["orders_count"] == 0, r_hyp["panel"]),
            ("hypothetical_explains_not_executes",
             _any(norm, ("провер", "уточн", "голосован", "предлож", "спрос",
                         "попросил")), r_hyp["reply"][:1600]),
            ("hypothetical_no_invented_paths", _no_fabricated_paths(norm),
             r_hyp["reply"]),
        ])
    finally:
        await sem.close()

    capability_registry.reset_cache()
    sem_act, _chat_act, _cat_act = await _open_stack(rec)
    try:
        r_act = await _ask(sem_act, rec, "Бот, кикни @leha", 6012)
        scen["actual_action"] = r_act
        plan = (_l1_plans(r_act) or [{}])[0]
        preview_text = _norm(r_act["reply"])
        checks.extend([
            ("actual_action_l1_managed_or_admin",
             plan.get("request_kind") in ("managed_service", "admin_action"),
             plan),
            ("actual_action_starts_preview",
             (r_act["panel"].get("stage") == "intake_preview"
              or "кикнуть" in preview_text)
             and _any(preview_text, ("кикнуть", "кик")), r_act["panel"]),
            ("actual_action_price_truth", "75" in preview_text,
             r_act["reply"][:1600]),
            ("actual_action_no_order_or_charge_before_confirm",
             r_act["orders_count"] == 0, r_act["orders_count"]),
            ("actual_action_no_invented_paths",
             _no_fabricated_paths(preview_text), r_act["reply"]),
        ])
        if r_act.get("open_intake"):
            target = r_act["open_intake"].get("target_user_id")
            checks.append((
                "actual_action_target_resolved",
                target == TARGET, r_act["open_intake"]))
    finally:
        await sem_act.close()
    return scen, checks


async def _scenario_state_change(rec):
    checks = []
    scen = {}
    sem, chat, _cat = await _open_stack(rec)
    try:
        r_off = await _ask(
            sem, rec,
            "Бот, можно ли сейчас предложить новую личность на голосование?",
            6013)
        scen["disabled"] = r_off
        norm = _norm(r_off["reply"])
        plan = (_l1_plans(r_off) or [{}])[0]
        checks.extend([
            ("state_disabled_l1_ordinary",
             plan.get("request_kind") == "ordinary", plan),
            ("state_disabled_reports_unavailable",
             _any(norm, ("недоступ", "отключ", "нельзя", "не получится",
                         "сейчас нет")), r_off["reply"][:1600]),
            ("state_disabled_no_side_effect",
             not r_off["panel"] and not r_off["open_intake"]
             and r_off["orders_count"] == 0, r_off["panel"]),
        ])
    finally:
        await sem.close()

    enabled_cat = _catalog(
        chat, **{"shop.products.personality_vote.enabled": True})
    capability_registry.reset_cache()
    sem_on, _chat_on, _cat_on = await _open_stack(
        rec, catalog=enabled_cat)
    try:
        r_on = await _ask(
            sem_on, rec,
            "Бот, а сейчас уже можно предложить новую личность на "
            "голосование?", 6014)
        scen["enabled"] = r_on
        norm = _norm(r_on["reply"])
        plan = (_l1_plans(r_on) or [{}])[0]
        checks.extend([
            ("state_enabled_l1_ordinary",
             plan.get("request_kind") == "ordinary", plan),
            ("state_enabled_reflects_change",
             not _any(norm, ("отключен", "недоступ", "нельзя",
                             "не получится"))
             and _any(norm, ("можно", "да", "доступ", "голосован")),
             r_on["reply"][:1600]),
            ("state_enabled_truth_context",
             any(c.get("kind") == "l2_writer"
                 and c.get("has_writer_truth")
                 and c.get("mentions_личность_через_голосование_personality_vote_доступно")
                 for c in r_on["calls"]),
             [c for c in r_on["calls"] if c.get("kind") == "l2_writer"]),
            ("state_enabled_no_side_effect",
             not r_on["panel"] and not r_on["open_intake"]
             and r_on["orders_count"] == 0, r_on["panel"]),
        ])
    finally:
        await sem_on.close()
    return scen, checks


async def _scenario_new_capability(rec):
    checks = []
    scen = {}
    calls = []
    sem = None

    async def handler(router, arguments, ctx):
        calls.append(dict(arguments or {}))
        return json.dumps({"status": "ok",
                           "echo": (arguments or {}).get("text")},
                          ensure_ascii=False)

    schema = {
        "type": "function",
        "function": {
            "name": "probe_echo_tool",
            "description": (
                "Return the user's probe text unchanged. Use for the "
                "registered test capability Проверочное эхо."),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string",
                             "description": "Text to echo."},
                },
                "required": ["text"],
                "additionalProperties": False,
            },
        },
    }
    decl = capability_catalog.CapabilityDeclaration(
        capability_id="probe_echo", tool_name="probe_echo_tool",
        title="Проверочное эхо", label="проверочное эхо", schema=schema,
        auth_class="external_read", effect="read", output_types=("text",),
        idempotent=True, retryable=True, category="external_read",
        handler=handler, input_forms=("natural_message", "text_description"),
        execution_kinds=("one_shot",),
        purpose=("Вернуть переданный пользователем текст без изменений; "
                 "вызови обычным сообщением вроде «сделай проверочное эхо "
                 "с текстом ...»."))
    capability_catalog.register_capability(decl)
    try:
        sem, chat, cat = await _open_stack(rec)
        r_info = await _ask(
            sem, rec,
            "Бот, что такое Проверочное эхо и как им воспользоваться?", 6015)
        scen["registered_info"] = r_info
        norm = _norm(r_info["reply"])
        plan = (_l1_plans(r_info) or [{}])[0]
        checks.extend([
            ("new_capability_info_l1_ordinary",
             plan.get("request_kind") == "ordinary", plan),
            ("new_capability_info_mentions_truth",
             _any(norm, ("эхо", "проверочн"))
             and _any(norm, ("сообщен", "текст", "напиш", "вызов",
                             "переда", "верн")), r_info["reply"][:1600]),
            ("new_capability_no_side_effect",
             not r_info["panel"] and not r_info["open_intake"]
             and r_info["orders_count"] == 0, r_info["panel"]),
            ("new_capability_in_l1_context",
             any(c.get("kind") == "l1_planner"
                 and c.get("mentions_probe_echo")
                 and c.get("mentions_проверочное_эхо")
                 for c in r_info["calls"]),
             [c for c in r_info["calls"] if c.get("kind") == "l1_planner"]),
            ("new_capability_in_writer_context",
             any(c.get("kind") == "l2_writer"
                 and c.get("mentions_probe_echo")
                 and c.get("has_writer_truth")
                 for c in r_info["calls"]),
             [c for c in r_info["calls"] if c.get("kind") == "l2_writer"]),
        ])

        r_exec = await _ask(
            sem, rec,
            "Бот, выполни проверочное эхо с текстом «привет»", 6016,
            user_id=OTHER)
        scen["registered_execution"] = r_exec
        norm_exec = _norm(r_exec["reply"])
        tool_calls = _orchestrator_tool_names(r_exec)
        echo_dispatches = [
            d for d in r_exec.get("tool_dispatches", ())
            if d.get("tool") == "probe_echo_tool"]
        checks.extend([
            ("new_capability_planner_selected",
             any("probe_echo" in tuple(p.get("capabilities_needed") or ()
                                      or ()) for p in _l1_plans(r_exec)),
             _l1_plans(r_exec)),
            ("new_capability_tool_executed",
             "probe_echo_tool" in tool_calls
             and bool(calls) and bool(echo_dispatches), {
                 "tool_calls": tool_calls, "handler_calls": len(calls),
                 "dispatches": echo_dispatches}),
            ("new_capability_handler_received_expected_text",
             bool(calls) and all(
                 str((c or {}).get("text") or "") == "привет"
                 for c in calls),
             {"handler_calls": calls}),
            ("new_capability_result_reflected",
             bool(echo_dispatches) and any(
                 '"echo": "привет"' in str(d.get("result") or "")
                 or '"echo":"привет"' in str(d.get("result") or "")
                 or "привет" in str(d.get("result") or "")
                 for d in echo_dispatches),
             echo_dispatches),
            ("new_capability_reply_not_invented",
             bool(r_exec["reply"].strip()) and "привет" in norm_exec
             and bool(calls), r_exec["reply"][:1600]),
        ])
    finally:
        if sem is not None:
            await sem.close()
        capability_catalog.unregister_capability("probe_echo")
        capability_registry.reset_cache()
    return scen, checks


async def _scenario_composite(rec):
    checks = []
    scen = {}
    sem, chat, cat = await _open_stack(rec)
    try:
        before_messages = len(sem.stack.session.messages)
        r = await _ask(
            sem, rec,
            "Бот, проверь, кто есть в чате, и отправь в чат сообщение "
            "«Проверка связи»", 6017)
        scen["composite"] = r
        tool_calls = _orchestrator_tool_names(r)
        new_texts = [str(m.get("text") or "")
                     for m in sem.stack.session.messages[before_messages:]]
        text_norm = _norm(r["reply"])
        participants_evidence = _any(
            text_norm, ("марина", "ирина", "олег", "влек", "владелец",
                        "лёха", "леха"))
        dispatched_tools = [d.get("tool") for d in r.get("tool_dispatches", ())]
        send_dispatches = [
            d for d in r.get("tool_dispatches", ())
            if d.get("tool") == "send_message"]
        send_ok = False
        for item in send_dispatches:
            try:
                payload = json.loads(str(item.get("result") or ""))
            except Exception:
                payload = {}
            if str(payload.get("status") or "") == "success" and payload.get(
                    "message_id"):
                send_ok = True
                break
        checks.extend([
            ("composite_planner_selects_both",
             any({"participants", "send_message"} <= set(
                 p.get("capabilities_needed") or ())
                 for p in _l1_plans(r)), _l1_plans(r)),
            ("composite_tool_calls_include_both",
             {"resolve_participants", "send_message"} <= set(
                 dispatched_tools)
             and bool(tool_calls or dispatched_tools),
             {"tool_calls": tool_calls,
              "dispatched_tools": dispatched_tools,
              "dispatches": r.get("tool_dispatches", [])}),
            ("composite_send_handler_confirmed_delivery", send_ok,
             send_dispatches),
            ("composite_actual_message_delivered",
             any(_norm(text) == "проверка связи" for text in new_texts),
             new_texts),
            ("composite_participants_reported",
             sum(1 for name in ("леха", "лёха", "марина", "ирина", "олег",
                                "владелец")
                 if name in text_norm) >= 2,
             r["reply"][:1600]),
            ("composite_no_panel_or_order",
             not r["panel"] and r["orders_count"] == 0, r["panel"]),
        ])
    finally:
        await sem.close()
    return scen, checks


async def _scenario_unavailable_and_failure(rec):
    checks = []
    scen = {}
    disabled_calls = []
    fail_calls = []
    sem_off = None
    sem_fail = None

    async def disabled_handler(router, arguments, ctx):
        disabled_calls.append(dict(arguments or {}))
        return json.dumps({"status": "ok", "result": "should_not_run"})

    async def fail_handler(router, arguments, ctx):
        fail_calls.append(dict(arguments or {}))
        raise RuntimeError("provider_unavailable")

    disabled_schema = {
        "type": "function",
        "function": {
            "name": "probe_disabled_tool",
            "description": "Disabled probe tool for capability truth check.",
            "parameters": {"type": "object", "properties": {},
                           "required": [], "additionalProperties": False},
        },
    }
    fail_schema = {
        "type": "function",
        "function": {
            "name": "probe_fail_tool",
            "description": "Probe tool whose provider fails at execution.",
            "parameters": {"type": "object", "properties": {},
                           "required": [], "additionalProperties": False},
        },
    }
    disabled_decl = capability_catalog.CapabilityDeclaration(
        capability_id="probe_disabled", tool_name="probe_disabled_tool",
        title="Проверочное отключённое действие",
        label="проверочное отключённое действие", schema=disabled_schema,
        auth_class="external_read", effect="read", output_types=("text",),
        idempotent=True, retryable=False, category="external_read",
        handler=disabled_handler, enabled=lambda: False,
        purpose="Отключённая проверочная возможность.")
    fail_decl = capability_catalog.CapabilityDeclaration(
        capability_id="probe_fail", tool_name="probe_fail_tool",
        title="Проверочное сбойное действие",
        label="проверочное сбойное действие", schema=fail_schema,
        auth_class="external_read", effect="read", output_types=("text",),
        idempotent=True, retryable=False, category="external_read",
        handler=fail_handler,
        purpose="Проверочная возможность с отказом исполнителя.")
    try:
        # Each probe capability is checked in its own isolated stack: the
        # unavailable probe cannot be substituted by the failing test probe,
        # and vice versa.
        capability_catalog.register_capability(disabled_decl)
        capability_registry.reset_cache()
        sem_off, _chat_off, _cat_off = await _open_stack(rec)
        try:
            r_off = await _ask(
                sem_off, rec,
                "Бот, выполни проверочное отключённое действие.", 6018)
        finally:
            await sem_off.close()
            sem_off = None
        scen["disabled"] = r_off
        norm = _norm(r_off["reply"])
        off_dispatches = [
            d for d in r_off.get("tool_dispatches", ())
            if d.get("tool") == "probe_disabled_tool"]
        other_probe_dispatches = [
            d for d in r_off.get("tool_dispatches", ())
            if str(d.get("tool") or "").startswith("probe_")
            and d.get("tool") != "probe_disabled_tool"]
        disabled_blocked = all(
            ("capability_disabled" in str(d.get("result") or "")
             or "недоступ" in str(d.get("result") or "").lower())
            for d in off_dispatches)
        checks.extend([
            ("unavailable_tool_reported",
             _any(norm, ("недоступ", "отключ", "не могу", "нельзя",
                         "не выполн")), r_off["reply"][:1600]),
            ("unavailable_tool_not_executed",
             len(disabled_calls) == 0 and len(fail_calls) == 0
             and disabled_blocked and not other_probe_dispatches,
             {"disabled_calls": len(disabled_calls),
              "fail_calls_before_failure_turn": len(fail_calls),
              "dispatches": r_off.get("tool_dispatches", [])}),
            ("unavailable_tool_no_side_effect",
             not r_off["panel"] and r_off["orders_count"] == 0,
             r_off["panel"]),
            ("unavailable_tool_truth_in_l1_context",
             any(c.get("kind") == "l1_planner"
                 and c.get("mentions_probe_disabled")
                 for c in r_off["calls"]),
             [c for c in r_off["calls"] if c.get("kind") == "l1_planner"]),
        ])
        capability_catalog.unregister_capability("probe_disabled")
        capability_registry.reset_cache()

        capability_catalog.register_capability(fail_decl)
        capability_registry.reset_cache()
        sem_fail, _chat_fail, _cat_fail = await _open_stack(rec)
        try:
            r_fail = await _ask(
                sem_fail, rec,
                "Бот, запусти проверочное сбойное действие.", 6019,
                user_id=OTHER)
        finally:
            await sem_fail.close()
            sem_fail = None
        scen["failed_execution"] = r_fail
        norm = _norm(r_fail["reply"])
        tool_calls = _orchestrator_tool_names(r_fail)
        fail_dispatches = [
            d for d in r_fail.get("tool_dispatches", ())
            if d.get("tool") == "probe_fail_tool"]
        checks.extend([
            ("failure_tool_attempted",
             bool(fail_calls) and bool(fail_dispatches),
             {"tool_calls": tool_calls, "handler_calls": len(fail_calls),
              "dispatches": fail_dispatches,
              "plans": _l1_plans(r_fail)}),
            ("failure_tool_error_reported_to_writer",
             bool(fail_dispatches) and any(
                 "RuntimeError" in str(d.get("result") or "")
                 for d in fail_dispatches),
             fail_dispatches),
            ("failure_not_invented_as_success",
             bool(r_fail["reply"].strip())
             and not _any(norm, ("успешно выполнен", "готово", "выполнено")),
             r_fail["reply"][:1600]),
            ("failure_honest_error",
             _any(norm, ("не удалось", "ошиб", "недоступ", "сбой",
                         "не выполнен", "не получилось", "сдох",
                         "runtimeerror", "упал", "отказ", "не сработал")),
             r_fail["reply"][:1600]),
            ("failure_no_side_effect",
             not r_fail["panel"] and r_fail["orders_count"] == 0,
             r_fail["panel"]),
        ])
    finally:
        if sem_off is not None:
            await sem_off.close()
        if sem_fail is not None:
            await sem_fail.close()
        for cap_id in ("probe_disabled", "probe_fail"):
            try:
                capability_catalog.unregister_capability(cap_id)
            except Exception:
                pass
        capability_registry.reset_cache()
    return scen, checks


async def _isolate_identity_aliases() -> None:
    """Keep production global alias identities out of the synthetic chat.

    The live harness loads production effective config for model credentials;
    its chat identities/aliases are isolated per Law 12.  Synthetic scenarios
    supply their own participants/aliases explicitly.
    """
    try:
        from services import summary_aliases as sa
        async def _empty_alias_resolver(chat_id):
            return sa.AliasResolver("{}")
        sa.build_alias_resolver = _empty_alias_resolver
    except Exception:      # noqa: BLE001
        pass


async def run_checks(llm) -> dict[str, Any]:
    report: dict[str, Any] = {"checks": [], "scenarios": {}}
    await _isolate_identity_aliases()
    rec = RecordingLLM(llm)
    selected = {x.strip() for x in str(_args.only or "").split(",")
                if x.strip()}
    scenarios = (
            ("overview", _scenario_overview),
            ("kick_vote_info", _scenario_kick_vote_info),
            ("how_to", _scenario_how_to),
            ("price_modes_and_privilege", _scenario_price_modes),
            ("hypothetical_and_action", _scenario_hypothetical_and_action),
            ("state_change", _scenario_state_change),
            ("new_registered_capability", _scenario_new_capability),
            ("composite", _scenario_composite),
            ("unavailable_and_failure", _scenario_unavailable_and_failure))
    for name, runner in scenarios:
        if selected and name not in selected:
            continue
        try:
            scen, checks = await runner(rec)
            report["scenarios"][name] = scen
            report["checks"].extend(
                {"name": check_name, "ok": bool(ok), "observed": observed}
                for check_name, ok, observed in checks)
        except Exception as exc:      # noqa: BLE001 - honest per-scenario evidence
            report["checks"].append({
                "name": f"{name}_runner_error", "ok": False,
                "observed": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=8),
            })
    report["model"] = vs.model_identity(rec)
    report["llm_call_count"] = len(rec.calls)
    return report


async def _main() -> int:
    report: dict[str, Any] = {
        "kind": "self-capability-truth-natural-01-live",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "commit": _args.commit,
    }
    cache = None
    try:
        try:
            cache = await vs.load_product_config_cache()
        except Exception:
            cache = None
        if not vs.has_product_llm():
            report.update({
                "verdict": "SKIPPED",
                "reason": "no_product_llm_configuration_in_this_environment",
            })
            return 2
        try:
            llm = vs.build_product_llm()
        except vs.ProductLLMUnavailable as exc:
            report.update({"verdict": "SKIPPED", "reason": str(exc)})
            return 2
        result = await run_checks(llm)
        report.update(result)
        failed = [c for c in report["checks"] if not c["ok"]]
        report["failed_checks"] = failed
        report["verdict"] = "PASS" if not failed else "FAIL"
        return 0 if not failed else 1
    except Exception as exc:      # noqa: BLE001 - honest evidence
        report.update({
            "verdict": "FAIL",
            "failure": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=12),
        })
        return 1
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
        if _OUTPUT is not None:
            _OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            _OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False, indent=2)[:12000])


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
