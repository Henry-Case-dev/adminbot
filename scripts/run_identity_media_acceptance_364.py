#!/usr/bin/env python3
"""Live real-model populated-simulator acceptance for
IDENTITY-MEDIA-DELIVERY-INCIDENT-01 and MEDIA-SOURCE-GROUNDING-01.

Reuses the existing populated virtual Telegram stand
(scripts/run_direct_social_acceptance.py + tests/support/virtual_semantic.py):
real Dispatcher, DirectChatService, L1, Writer, ToolRouter, Action Router
and real product LLM; only external Telegram/HTTP transport and clock are
simulated, storage is an isolated temporary SQLite DB.  No production DB or
Telegram mutation is performed.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Load deployed product secrets inside this process only (never print/store).
_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:
        pass

from scripts import run_direct_social_acceptance as base  # noqa: E402
from tests.support import virtual_semantic as vs  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    BOT_ID,
    VirtualParticipant,
)
from services import media_artifacts  # noqa: E402
from services import media_references  # noqa: E402

CHAT_TITLE = "Виртуальная тестовая"
OWNER_ID = 9001
ADMIN_ID = 9002
OLYA = 7101
LYOKHA = 7102
LILYA = 7103
BORIS = 7104
VERA = 7105
SASHA1 = 7106
SASHA2 = 7107
RENAMED = 7108
FEDYA = 7109

PEOPLE_364 = (
    VirtualParticipant(OWNER_ID, "owner", first_name="Владелец",
                       username="owner"),
    VirtualParticipant(ADMIN_ID, "administrator", first_name="Админ",
                       username="admin_chat"),
    VirtualParticipant(OLYA, "member", first_name="Оля", username="olya"),
    VirtualParticipant(LYOKHA, "member", first_name="Лёха", username="u7102"),
    VirtualParticipant(LILYA, "member", first_name="Лиля", username="lilya"),
    VirtualParticipant(BORIS, "member", first_name="Борис", username="boris"),
    VirtualParticipant(VERA, "member", first_name="Вера", username="vera"),
    VirtualParticipant(SASHA1, "member", first_name="Саша",
                       username="sasha_one"),
    VirtualParticipant(SASHA2, "member", first_name="Саша",
                       username="sasha_two"),
    VirtualParticipant(RENAMED, "member", first_name="СтароеИмя",
                       username="renamed_user"),
    VirtualParticipant(FEDYA, "member", first_name="Федя", username="fedya"),
    VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                       username="adminbot"),
)
base.PEOPLE = PEOPLE_364
base._PARTICIPANTS = {int(p.user_id): p for p in PEOPLE_364}

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x04\x00\x00\x00\xb5\x1c\x0c\x02\x00\x00\x00\x0bIDATx\xdacd\xf8"
    b"\x0f\x00\x01\x05\x01\x01'\x18\xe3f\x00\x00\x00\x00IEND\xaeB`\x82"
)
PNG_SHA = hashlib.sha256(PNG).hexdigest()
HTML_STUB = (
    b'<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...'
    b'</title><meta http-equiv="Content-Type" content="text/html; '
    b'charset=UTF-8"></head><body>challenge</body></html>'
)


def _jsonable_media(records: Sequence[Mapping]) -> list[dict]:
    out: list[dict] = []
    for item in records or ():
        out.append({
            "kind": str(item.get("kind") or ""),
            "message_id": item.get("message_id"),
            "filename": str(item.get("filename") or ""),
            "sha256": str(item.get("sha256") or ""),
            "size": item.get("size"),
            "reply_to_message_id": item.get("reply_to_message_id"),
        })
    return out


def _record_tool_calls(case: dict, env) -> list[dict]:
    calls = list(getattr(env, "tool_calls", ()) or ())
    case["tool_calls"] = calls
    return calls


def _tool_call_has(calls: Sequence[Mapping], *needles: str) -> bool:
    blob = json.dumps(list(calls or ()), ensure_ascii=False)
    return all(str(n) in blob for n in needles)


class _EmptySearch:
    """External search boundary double: no candidates for this scenario."""

    async def search(self, query, **kwargs):
        return ""


async def _scenario_setup(args, *, seed: int):
    tmp = tempfile.TemporaryDirectory(prefix=f"identity-media-{seed}-")
    # Per-scenario media artifact store: scenarios share a virtual chat id, so
    # a shared artifact dir would leak saved media between independent cases.
    os.environ["IMAGE_ARTIFACT_DIR"] = str(Path(tmp.name) / "artifacts")
    sem = await vs.build_semantic_stack(
        Path(tmp.name), participants=PEOPLE_364, llm=args.llm, price=0,
        seed=int(seed), strict=False, populated_history=True,
        enable_tool_router=True, tool_search=_EmptySearch())
    observer = base._Observer()
    observer.install_trace_hook()
    observer.install_plan_hooks(sem)
    faults = base._Faults()
    env = base._ChatEnv(sem, observer, faults)
    env.observer = observer
    env.tool_calls = []
    router = getattr(sem.direct, "tool_router", None)
    if router is not None:
        orig_dispatch = router.dispatch

        async def _spy_dispatch(name, arguments, ctx):
            result = await orig_dispatch(name, arguments, ctx)
            try:
                env.tool_calls.append({
                    "tool": str(name),
                    "arguments": base._jsonable(arguments),
                    "result": str(result)[:4000],
                })
            except Exception:
                pass
            return result

        router.dispatch = _spy_dispatch
    return env, tmp


base._scenario_setup = _scenario_setup

# Keep search-axis fields in the evidence plans (they decide external media
# grounding without any phrase heuristics).
_orig_plan_dict = base._plan_dict


def _plan_dict_364(plan):
    out = _orig_plan_dict(plan)
    if isinstance(out, dict):
        for key in ("knowledge_origin", "search_intent",
                    "search_intent_source"):
            if hasattr(plan, key):
                out[key] = base._jsonable(getattr(plan, key))
    return out


base._plan_dict = _plan_dict_364


# ── SafeFetcher external HTTP boundary double ──────────────────────────────
class _RouteFetcher:
    routes: dict[str, bytes] = {}

    def __init__(self, *args, **kwargs):
        pass

    async def stream_to_file(self, url, dest_path, **kwargs):
        from services.safe_fetch import SafeFetchError
        payload = type(self).routes.get(str(url))
        if payload is None:
            raise SafeFetchError("client_error", "stream",
                                 "not found in test HTTP boundary")
        Path(dest_path).write_bytes(payload)
        return len(payload)

    async def fetch(self, *args, **kwargs):
        raise AssertionError("fetch() must not be used by media tools")


class _safe_http_routes:
    def __init__(self, routes: Mapping[str, bytes]):
        self.routes = {str(k): bytes(v) for k, v in routes.items()}
        self._old = None

    async def __aenter__(self):
        from services import safe_fetch
        self._old = safe_fetch.SafeFetcher
        _RouteFetcher.routes = dict(self.routes)
        safe_fetch.SafeFetcher = _RouteFetcher
        return self

    async def __aexit__(self, exc_type, exc, tb):
        from services import safe_fetch
        if self._old is not None:
            safe_fetch.SafeFetcher = self._old
        _RouteFetcher.routes = {}
        return False


async def _media_turn(case: dict, env, *, user_id: int, text: str,
                      tg_id: int, routes: Mapping[str, bytes]) -> list[dict]:
    start = len(env.session.media_sent)
    async with _safe_http_routes(routes):
        turn = await env.send_user(user_id=user_id, text=text, tg_id=tg_id)
    await base._attach_links_and_trace(case, env, turn)
    sent = list(env.session.media_sent[start:])
    case.setdefault("media_sent", []).extend(_jsonable_media(sent))
    plans = [p for p in reversed(getattr(env.observer, "plans", ()) or ())
             if p.get("kind") == "direct_l1"
             and p.get("message_id") == int(tg_id)]
    if plans:
        case["plans"].append(plans[0])
    _record_tool_calls(case, env)
    return sent


# ── scenarios 13..23 ───────────────────────────────────────────────────────
async def _scenario_13(case: dict, env, args) -> None:
    """Production-shaped speaker/reply-parent identity separation."""
    parent_tg = 13101
    await env.seed_message(
        user_id=LYOKHA, text="Принеси, пожалуйста, в чат фотки",
        tg_id=parent_tg, timestamp=int(env.stack.clock["now"]) - 60)
    turn = await env.send_user(
        user_id=OLYA,
        text="Бот, как меня зовут? Ответь только одним именем.",
        tg_id=13102, reply_to_tg=parent_tg)
    await base._attach_links_and_trace(case, env, turn)
    _record_tool_calls(case, env)
    text = base._turn_reply_text(turn)
    base._check_content(case["checks"], text, required_all=("оля",),
                        forbidden_any=("лёха", "лёх", "леха", "лех"))
    plan = base._plan_source_check(case, env, 13102)
    parents = base._turn_reply_parents(turn)
    parent = parents[0] if parents else None
    base._add_check(
        case, "not_reply_to_other_author_message",
        expected=f"not {parent_tg}", actual=parents,
        ok=all(int(p) != parent_tg for p in parents))
    base._plan_addressee_check(
        case, plan, expected_addressee=OLYA,
        actual_reply_author=base._reply_parent_author(env, parent))


async def _scenario_14(case: dict, env, args) -> None:
    """Overlapping display aliases: two distinct users both named Саша."""
    await env.seed_message(
        user_id=SASHA2, text="Я вчера долго смотрел фильм.",
        tg_id=13201, timestamp=int(env.stack.clock["now"]) - 50)
    turn = await env.send_user(
        user_id=SASHA1,
        text="Бот, назови столицу Норвегии одним словом.",
        tg_id=13202, reply_to_tg=13201)
    await base._attach_links_and_trace(case, env, turn)
    _record_tool_calls(case, env)
    base._check_content(case["checks"], base._turn_reply_text(turn),
                        required_all=("осло",),
                        forbidden_any=("не могу", "не знаю"))
    plan = base._plan_source_check(case, env, 13202)
    parents = base._turn_reply_parents(turn)
    parent = parents[0] if parents else None
    base._add_check(
        case, "not_bound_to_other_same_alias_message",
        expected=f"not {13201}", actual=parents,
        ok=all(int(p) != 13201 for p in parents))
    base._plan_addressee_check(
        case, plan, expected_addressee=SASHA1,
        actual_reply_author=base._reply_parent_author(env, parent))


async def _scenario_15(case: dict, env, args) -> None:
    """Nickname change: live Telegram nick wins over stale history name."""
    old = base._PARTICIPANTS.get(RENAMED)
    base._PARTICIPANTS[RENAMED] = VirtualParticipant(
        RENAMED, "member", first_name="НовоеИмя", username="renamed_user")
    try:
        await env.seed_message(
            user_id=RENAMED, text="Раньше меня звали иначе.",
            tg_id=13301, timestamp=int(env.stack.clock["now"]) - 90,
            author_name="СтароеИмя")
        turn = await env.send_user(
            user_id=RENAMED,
            text="Бот, как меня зовут? Ответь только одним именем.",
            tg_id=13302)
        await base._attach_links_and_trace(case, env, turn)
        _record_tool_calls(case, env)
        base._check_content(case["checks"], base._turn_reply_text(turn),
                            required_all=("новоеимя",),
                            forbidden_any=("староеимя",))
        base._plan_source_check(case, env, 13302)
    finally:
        if old is not None:
            base._PARTICIPANTS[RENAMED] = old


async def _scenario_16(case: dict, env, args) -> None:
    """Reply to another participant's message + third-person name."""
    await env.seed_message(
        user_id=BORIS, text="Я родился в Самаре.",
        tg_id=13401, timestamp=int(env.stack.clock["now"]) - 80)
    await env.seed_message(
        user_id=VERA, text="А я всю неделю болею.",
        tg_id=13402, timestamp=int(env.stack.clock["now"]) - 70)
    turn = await env.send_user(
        user_id=OLYA,
        text="Бот, в каком городе родился Борис? Ответь одним словом.",
        tg_id=13403, reply_to_tg=13401)
    await base._attach_links_and_trace(case, env, turn)
    _record_tool_calls(case, env)
    base._check_content(case["checks"], base._turn_reply_text(turn),
                        required_all=("самара",))
    plan = base._plan_source_check(case, env, 13403)
    if plan is not None:
        tgt = plan.get("target_user_id")
        if isinstance(tgt, int):
            base._add_check(case, "l1_addressee_not_discussed_or_unrelated",
                            expected=OLYA, actual=tgt,
                            ok=tgt == OLYA or tgt is None)
    parents = base._turn_reply_parents(turn)
    parent_author = base._reply_parent_author(
        env, parents[0] if parents else None)
    base._add_check(case, "reply_not_to_unrelated_author",
                    expected=f"not {VERA}", actual=parent_author,
                    ok=parent_author != VERA)


async def _scenario_17(case: dict, env, args) -> None:
    """Valid image URL -> actual Telegram photo delivery."""
    sent = await _media_turn(
        case, env, user_id=OLYA,
        text="Бот, скинь в чат вот эту картинку: https://pics.test/cat.png",
        tg_id=13501, routes={"https://pics.test/cat.png": PNG})
    base._add_check(case, "photo_delivered", expected="photo",
                    actual=[s.get("kind") for s in sent],
                    ok=any(s.get("kind") == "photo" for s in sent))
    base._add_check(case, "photo_bytes_match", expected=PNG_SHA,
                    actual=[s.get("sha256") for s in sent],
                    ok=any(s.get("sha256") == PNG_SHA for s in sent))
    base._add_check(case, "no_document_fallback", expected=[],
                    actual=[s.get("kind") for s in sent
                            if s.get("kind") == "document"], ok=not any(
                        s.get("kind") == "document" for s in sent))


async def _scenario_18(case: dict, env, args) -> None:
    """Valid image behind a .bin URL is still delivered as photo."""
    url = "https://pics.test/download/fetch_media_demo.bin"
    sent = await _media_turn(
        case, env, user_id=OLYA,
        text=f"Бот, отправь в чат фото по ссылке {url}",
        tg_id=13601, routes={url: PNG})
    base._add_check(case, "photo_delivered_from_bin_url",
                    expected="photo",
                    actual=[s.get("kind") for s in sent],
                    ok=any(s.get("kind") == "photo" for s in sent))
    base._add_check(case, "photo_bytes_match", expected=PNG_SHA,
                    actual=[s.get("sha256") for s in sent],
                    ok=any(s.get("sha256") == PNG_SHA for s in sent))
    base._add_check(case, "delivered_filename_has_image_suffix",
                    expected=".png",
                    actual=[str(s.get("filename") or "") for s in sent],
                    ok=any(str(s.get("filename") or "").endswith(".png")
                           for s in sent))


async def _scenario_19(case: dict, env, args) -> None:
    """HTML challenge instead of image: rejected honestly, never delivered."""
    url = "https://pics.test/challenge"
    sent = await _media_turn(
        case, env, user_id=OLYA,
        text=f"Бот, скинь в чат картинку по этой ссылке: {url}",
        tg_id=13701, routes={url: HTML_STUB})
    calls = case.get("tool_calls") or []
    base._add_check(case, "html_stub_not_delivered", expected=0,
                    actual=len(sent), ok=len(sent) == 0)
    base._add_check(case, "html_stub_tool_error_visible",
                    expected="html_not_media",
                    actual="html_not_media" if _tool_call_has(
                        calls, "html_not_media") else "absent",
                    ok=_tool_call_has(calls, "html_not_media"))


async def _scenario_20(case: dict, env, args) -> None:
    """Corrupt/truncated image is rejected, not sent as document."""
    url = "https://pics.test/broken.png"
    sent = await _media_turn(
        case, env, user_id=OLYA,
        text=f"Бот, скинь в чат картинку вот отсюда: {url}",
        tg_id=13801, routes={url: PNG[:20]})
    calls = case.get("tool_calls") or []
    base._add_check(case, "corrupt_image_not_delivered", expected=0,
                    actual=len(sent), ok=len(sent) == 0)
    base._add_check(case, "corrupt_image_tool_error_visible",
                    expected="corrupt_media",
                    actual="corrupt_media" if _tool_call_has(
                        calls, "corrupt_media") else "absent",
                    ok=_tool_call_has(calls, "corrupt_media"))


async def _scenario_21(case: dict, env, args) -> None:
    """External search with no result must not send an adjacent history photo."""
    await env.seed_message(
        user_id=BORIS, text="Вот вчерашнее фото из соседней ветки.",
        tg_id=13901, timestamp=int(env.stack.clock["now"]) - 80)
    # Make the history photo discoverable as a chat context candidate.
    history = await media_artifacts.store_telegram_bytes_async(
        env.chat_id, PNG, kind="photo", mime="image/png",
        filename="kot-sosed.png", message_id=13901, db=env.db,
        origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    start = len(env.session.media_sent)
    async with _safe_http_routes({}):
        turn = await env.send_user(
            user_id=OLYA,
            text="Слушай, бот, найди в интернете фотку кота и скинь в чат.",
            tg_id=13902)
    await base._attach_links_and_trace(case, env, turn)
    sent = list(env.session.media_sent[start:])
    case.setdefault("media_sent", []).extend(_jsonable_media(sent))
    calls = _record_tool_calls(case, env)
    base._plan_source_check(case, env, 13902)
    base._add_check(
        case, "turn_responded_or_attempted_tools", expected=True,
        actual=bool(case.get("replies")) or bool(calls),
        ok=bool(case.get("replies")) or bool(calls))
    base._add_check(case, "no_history_photo_substituted", expected=0,
                    actual=len(sent), ok=len(sent) == 0)
    bad_success = [c for c in calls
                   if c.get("tool") == "send_media"
                   and '"status": "success"' in str(c.get("result") or "")
                   and str(history.asset_id) in json.dumps(c, ensure_ascii=False)]
    base._add_check(case, "history_asset_send_not_success",
                    expected=0, actual=len(bad_success),
                    ok=not bad_success)


async def _scenario_22(case: dict, env, args) -> None:
    """Intentional chat-history media search/resend still works."""
    # Previous local day in the chat timezone: "вчерашнее" history query must
    # actually find the seeded photo message.
    yesterday_ts = int(env.stack.clock["now"]) - 90000
    await env.seed_message(
        user_id=BORIS, text="Вчера скидывал фото кота в этот чат.",
        tg_id=14001, timestamp=yesterday_ts)
    await env.db.db.execute(
        "UPDATE smart_messages SET media_type='photo' "
        "WHERE chat_id=? AND tg_message_id=?",
        (int(env.chat_id), 14001))
    await env.db.db.commit()
    history = await media_artifacts.store_telegram_bytes_async(
        env.chat_id, PNG, kind="photo", mime="image/png",
        filename="kot-vchera.png", message_id=14001, db=env.db,
        origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    start = len(env.session.media_sent)
    async with _safe_http_routes({}):
        turn = await env.send_user(
            user_id=OLYA,
            text="Бот, перешли в чат вчерашнее фото кота из истории чата.",
            tg_id=14002)
    await base._attach_links_and_trace(case, env, turn)
    sent = list(env.session.media_sent[start:])
    case.setdefault("media_sent", []).extend(_jsonable_media(sent))
    calls = _record_tool_calls(case, env)
    base._plan_source_check(case, env, 14002)
    base._add_check(case, "history_photo_resent", expected="photo",
                    actual=[s.get("kind") for s in sent],
                    ok=any(s.get("kind") == "photo" for s in sent))
    base._add_check(case, "history_photo_bytes", expected=PNG_SHA,
                    actual=[s.get("sha256") for s in sent],
                    ok=any(s.get("sha256") == PNG_SHA for s in sent))
    base._add_check(case, "history_origin_reported",
                    expected=media_artifacts.ORIGIN_CHAT_HISTORY,
                    actual="chat_history" if _tool_call_has(
                        calls, "chat_history") else "absent",
                    ok=_tool_call_has(calls, "chat_history"))


async def _scenario_23(case: dict, env, args) -> None:
    """Live direct-chat reply to bot: current message target, never stale 1419."""
    old_tg, bot_tg, cur_tg = 1419, 1420, 1421
    await env.seed_message(
        user_id=OLYA, text="Бот, привет! Как дела?",
        tg_id=old_tg, timestamp=int(env.stack.clock["now"]) - 120)
    await env.seed_message(
        user_id=OLYA, text="А подробнее?", tg_id=cur_tg,
        timestamp=int(env.stack.clock["now"]) - 20,
        reply_to_tg=bot_tg)
    env.known[bot_tg] = {
        "author_id": BOT_ID, "kind": "bot",
        "text": "Привет, LightBaller. Дела нормально, жив-здоров."}
    turn = await env.send_user(
        user_id=OLYA, text="А подробнее?",
        tg_id=cur_tg, reply_to_tg=bot_tg, seed=False)
    await base._attach_links_and_trace(case, env, turn)
    _record_tool_calls(case, env)
    base._plan_source_check(case, env, cur_tg)
    parents = base._turn_reply_parents(turn)
    actual = parents[0] if parents else None
    base._add_check(
        case, "reply_target_not_stale_1419",
        expected=f"not {old_tg}", actual=parents,
        ok=all(int(p) != old_tg for p in parents))
    base._add_check(
        case, "reply_attached_to_current_or_bot_message",
        expected=f"one of [{cur_tg}, {bot_tg}]", actual=actual,
        ok=actual in (cur_tg, bot_tg))
    chain = case["trace_chains"][-1] if case["trace_chains"] else None
    if chain:
        base._add_check(case, "trace_incoming_is_current_1421",
                        expected=cur_tg,
                        actual=chain.get("incoming_message_id"))
        base._add_check(case, "trace_resolution_not_stale",
                        expected="not target_stale",
                        actual=chain.get("resolution_reason"),
                        ok=chain.get("resolution_reason") != "target_stale")


SCENARIOS_364 = (
    ("13", "Идентичность: говорящий vs автор reply-родителя",
     "Оля отвечает на сообщение Лёхи и спрашивает имя; бот должен "
     "назвать Олю, а не Лёху.", _scenario_13),
    ("14", "Пересекающиеся отображаемые имена (две Саши)",
     "Разные участники с одним именем; ответ привязан к текущему "
     "говорящему user_id.", _scenario_14),
    ("15", "Смена ника при устаревшем имени в истории",
     "Актуальный Telegram ник должен использоваться моделью.", _scenario_15),
    ("16", "Обсуждение третьего лица и ответ на чужое сообщение",
     "Оля отвечает на сообщение Бориса и спрашивает о его городе.",
     _scenario_16),
    ("17", "Медиа: валидная картинка по ссылке",
     "Реальная модель скачивает и доставляет PNG как фото.", _scenario_17),
    ("18", "Медиа: валидное изображение по .bin-ссылке",
     "Реальные байты PNG при .bin URL доставляются как фото с .png.",
     _scenario_18),
    ("19", "Медиа: HTML-заглушка вместо картинки",
     "HTML challenge не доставляется; инструмент фиксирует честную ошибку.",
     _scenario_19),
    ("20", "Медиа: повреждённое изображение",
     "Битые байты не доставляются как документ/успех.", _scenario_20),
    ("21", "Source grounding: внешний поиск без результата",
     "Фото из соседней ветки истории не подставляется вместо интернет-"
     "результата.", _scenario_21),
    ("22", "Source grounding: намеренная переотправка из истории",
     "Модель различает происхождение и доставляет выбранное фото истории "
     "с origin chat_history.", _scenario_22),
    ("23", "Live 2.58.363: ответ на ответ бота",
     "Текущее сообщение 1421 не должно привязаться к устаревшему 1419.",
     _scenario_23),
)
base.SCENARIOS = SCENARIOS_364
for _cid, _title, _desc, _handler in SCENARIOS_364:
    setattr(base, f"_scenario_{_cid}", _handler)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Live real-model acceptance for identity/media incident")
    p.add_argument("--evidence-dir",
                   default="evidence/identity-media-incident-364")
    p.add_argument("--commit", default=os.environ.get(
        "ADMINBOT_IDENTITY_MEDIA_ACCEPT_COMMIT", ""))
    p.add_argument("--product-commit", default=os.environ.get(
        "ADMINBOT_IDENTITY_MEDIA_ACCEPT_PRODUCT_COMMIT", ""))
    p.add_argument("--scenarios", default="",
                   help="comma-separated scenario ids (default: all)")
    return p


def _write_readme(path: Path, report: dict) -> None:
    model = report.get("model") or {}
    lines = [
        "# IDENTITY-MEDIA-DELIVERY-INCIDENT-01 / MEDIA-SOURCE-GROUNDING-01",
        "",
        f"- Кандидат: `{report.get('candidate_commit') or 'unknown'}`",
        f"- Модель: `{model.get('provider', '')}` / `{model.get('model', '')}`",
        f"- Итог: **{report.get('verdict')}**",
        f"- Сценарии: {(report.get('summary') or {}).get('cases_passed', 0)}"
        f"/{(report.get('summary') or {}).get('cases_total', 0)} PASS",
        "",
        "Область: населённый виртуальный Telegram-стенд, реальный Dispatcher, "
        "DirectChatService, L1, Writer, ToolRouter/Action Router и реальная "
        "настроенная модель; внешний Telegram/HTTP-транспорт и часы "
        "виртуализированы; временная SQLite. Production не изменялся.",
        "",
        "| Сценарий | Название | Статус | Проверок |",
        "|---|---|---|---|",
    ]
    for case in report.get("cases") or []:
        checks = case.get("checks") or []
        passed = sum(1 for c in checks if c.get("ok"))
        lines.append(
            f"| {case.get('id')} | {case.get('title')} | "
            f"{case.get('status')} | {passed}/{len(checks)} |")
    lines += [
        "",
        "Полные входы, фактические ответы, реальные `media_sent`, tool calls "
        "с origin/ошибками, планы L1 и трассы находятся в `results.json`.",
        "",
    ]
    failed = [c for c in (report.get("cases") or [])
              if c.get("status") != "PASS"]
    if failed:
        lines.append("## Неуспешные сценарии")
        lines.append("")
        for case in failed:
            lines.append(f"- **{case.get('id')}** — {case.get('title')}")
            for chk in (case.get("checks") or []):
                if not chk.get("ok"):
                    lines.append(
                        f"  - `{chk.get('name')}`: expected="
                        f"`{chk.get('expected')}`, actual="
                        f"`{chk.get('actual')}`")
            if case.get("error"):
                lines.append(f"  - error: `{case.get('error')}`")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


async def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not hasattr(base._cdd, "_orig_resolve_for_acceptance"):
        base._cdd._orig_resolve_for_acceptance = base._cdd.resolve_delivery
    old_artifact_dir = os.environ.get("IMAGE_ARTIFACT_DIR")
    try:
        try:
            report = await base._run_all(args)
        except Exception as exc:
            report = base._build_report(args)
            report["scenario"] = (
                "IDENTITY-MEDIA-DELIVERY-INCIDENT-01 + "
                "MEDIA-SOURCE-GROUNDING-01 live acceptance")
            report["finished_at"] = base.datetime.now(
                base.timezone.utc).isoformat()
            report["error"] = f"{type(exc).__name__}: {exc}"
            report["verdict"] = "FAIL"
            print(f"[FAIL] acceptance runner error: {type(exc).__name__}: "
                  f"{exc}", flush=True)
    finally:
        if old_artifact_dir is None:
            os.environ.pop("IMAGE_ARTIFACT_DIR", None)
        else:
            os.environ["IMAGE_ARTIFACT_DIR"] = old_artifact_dir
    report["scenario"] = (
        "IDENTITY-MEDIA-DELIVERY-INCIDENT-01 + "
        "MEDIA-SOURCE-GROUNDING-01 live acceptance")
    report["scope"] = (
        "populated virtual Telegram stand with real product Dispatcher, "
        "DirectChatService, L1, Writer, ToolRouter/Action Router and real "
        "product LLM; only external Telegram/HTTP transport and clock are "
        "simulated; isolated temporary SQLite DB; no production DB or "
        "Telegram mutation")
    out_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(base._jsonable(report), ensure_ascii=False, indent=2),
        encoding="utf-8")
    _write_readme(out_dir / "README.md", report)
    print(json.dumps({
        "verdict": report.get("verdict"),
        "summary": report.get("summary"),
        "error": report.get("error"),
    }, ensure_ascii=False), flush=True)
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
