#!/usr/bin/env python3
"""Combined-candidate Telegram populated-group simulator + local viewer.

Real ``aiogram.Dispatcher`` / ``handlers.shop_panel`` / ``handlers.shop_votes``
/ ``handlers.direct_chat`` / ``ShopPaymentService`` / ``ShopModerationIntake``
/ SQLite stores on the project's ``tests/support/virtual_telegram_sim.py``
transport (populated group with other participants; virtual clock).  External
loop is the Telegram Bot API, Stars payment result and model boundary only.

Rendered by the existing ``tools/virtual_sim_viewer/render.py`` local read-only
simulation viewer and captured with Playwright screenshots of the local HTML.
This is a clearly-labelled LOCAL SIMULATION, not the official Telegram client.
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aiogram import Dispatcher  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from config.settings import settings  # noqa: E402
from handlers import direct_chat as direct_module  # noqa: E402
from handlers import shop as shop_handler  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from handlers.shop_service_cancel import execute_service_request  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.direct_chat_service import (  # noqa: E402
    DirectChatService,
    DirectChatThrottle,
)
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    RestrictionState,
    ViewerContext,
)
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_votes import ShopVoteStore  # noqa: E402
from services.summary_aliases import AliasResolver  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.support.virtual_semantic import EmptyMemorySeam  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    BOT_ID,
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    VirtualParticipant,
    build_stack as build_virtual_stack,
)
from tests.test_shop_acceptance_virtual_e2e import register_real_effects  # noqa: E402
from tests.test_shop_natural_personality_group_2026_12_15 import (  # noqa: E402
    _FakeL1,
    _ordinary_reply,
    _personality_continue,
)
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

OUT = Path(os.environ.get(
    "TELEGRAM_COMBINED_OUT",
    str(Path(__file__).resolve().parents[1])))
PNG = OUT / "png"
JSON = OUT / "json"
RAW = OUT / "raw"
CHECKS_DIR = OUT / "checks"
RUN_PACKAGE = RAW / "telegram-sim-runs"
TMP_ROOT = Path(os.environ.get(
    "TELEGRAM_COMBINED_RUN_ROOT",
    "/tmp/opencode/lp-combined-354-final-visual-accept-01/tg-combined"))
for _p in (PNG, JSON, RAW, CHECKS_DIR, RUN_PACKAGE, TMP_ROOT):
    _p.mkdir(parents=True, exist_ok=True)

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
OWNER_ID = int(settings.ADMIN_USER_ID)
MEMBER_ID = int(DEFAULT_BUYER)
TARGET_ID = int(DEFAULT_TARGET)
FOREIGN_ID = 7002
OBSERVER_ID = 7003
CHAT_ID = int(DEFAULT_CHAT)
FOR_YOU_FREE = "Для вас бесплатно"
DISABLED_MOD_STRINGS = (
    "Удаление новых сообщений",
    "Удаление одного сообщения",
    "Снятие запрета медиа",
)
FORBIDDEN_TOKENS = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "undefined", "NaN",
    "[object", "data-shop-", "sp:", "token=", "callback_data",
)
RELEASE_CANDIDATE = "c14067c2da9160f0bd863d94dc60af9224dfd406"
RELEASE_TREE = "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d"
PRODUCT_CANDIDATE = "c14067c2da9160f0bd863d94dc60af9224dfd406"
PRODUCT_TREE = "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d"

PEOPLE = {
    OWNER_ID: ("Владелец", "owner"),
    MEMBER_ID: ("Покупатель", "member"),
    TARGET_ID: ("Лёха", "member"),
    FOREIGN_ID: ("Другой", "member"),
    OBSERVER_ID: ("Наблюдатель", "member"),
    BOT_ID: ("Adminbot", "bot"),
}

CHECKS: list[dict] = []
CAPTURED: dict = {}
RENDERS: dict = {}
RUNS_META: list[dict] = []
TMP = Path(tempfile.mkdtemp(prefix="epic-lp350-tg-", dir=str(TMP_ROOT)))


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:500]}", flush=True)
    return ok


def plain(text: str) -> str:
    raw = re.sub(r"<[^>]+>", "", str(text or ""))
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def has_forbidden(text: str):
    value = str(text or "")
    for token in FORBIDDEN_TOKENS:
        if token in value:
            return token
    return None


def settings_values() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 200},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 500},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 111},
            {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 555},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
             "price_xtr": 777},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 3333},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        "shop.products.personality_vote.enabled": False,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 150},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 350},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.pack_size": 5,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 750,
        "shop.votes.poll_seconds": 600,
    }


class RoleAccess:
    def __init__(self, roles: dict[int, dict]) -> None:
        self.roles = {int(k): dict(v) for k, v in roles.items()}

    async def snapshot(self, user_id, chat_id):
        flags = self.roles.get(int(user_id), {})
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id),
                                                  **flags))


class FreshRestrictionPort:
    async def remaining(self, **_kwargs):
        return RestrictionState(indefinite=False, remaining_seconds=0,
                                revision=0)


class MarkerCache:
    """In-memory update-identity dedup marker boundary (isolation only)."""

    def __init__(self) -> None:
        self.markers: dict[str, str] = {}

    async def get_update_marker(self, key: str, ttl_seconds=None):
        return self.markers.get(key)

    async def set_update_marker(self, key: str, value: str, ttl_seconds=None):
        self.markers[key] = value
        return True


class FrozenIntakeLLM:
    """Deterministic model boundary for moderation intent only."""

    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(str(purpose))
        if isinstance(self.payload, str):
            return self.payload
        return json.dumps(self.payload, ensure_ascii=False)


class TaskPlannerStub:
    async def __call__(self, *, order, text):
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


async def _noop_effect(order, *, grant_id, job_id, action_key):
    return f"effect:{order.order_id}"


def make_message(text: str, user_id: int, message_id: int, *,
                 chat_id: int = CHAT_ID, reply_to=None, thread_id=None,
                 forum: bool = False, is_topic_message=None) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая",
                  is_forum=True if forum else None),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=PEOPLE.get(int(user_id), ("U", "member"))[0],
                       username=(
                           "u5005" if int(user_id) == TARGET_ID else
                           "buyer" if int(user_id) == MEMBER_ID else
                           "owner" if int(user_id) == OWNER_ID else
                           "other" if int(user_id) == FOREIGN_ID else
                           None)),
        message_thread_id=thread_id,
        is_topic_message=(True if forum and thread_id is not None
                          else is_topic_message),
        text=text, reply_to_message=reply_to)


def make_bot_message(message_id: int, *, text: str = "panel",
                     thread_id=None, forum: bool = False) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=CHAT_ID, type="supergroup", title="Тестовая",
                  is_forum=True if forum else None),
        from_user=User(id=BOT_ID, is_bot=True, first_name="Adminbot",
                       username="adminbot"),
        message_thread_id=thread_id,
        is_topic_message=True if forum and thread_id is not None else None,
        text=text)


def make_callback(data: str, user_id: int, message_id: int, *,
                  chat_id: int = CHAT_ID, thread_id=None,
                  forum: bool = False) -> CallbackQuery:
    msg_from = User(id=BOT_ID, is_bot=True, first_name="Adminbot",
                    username="adminbot")
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=PEOPLE.get(int(user_id), ("U", ""))[0]),
        chat_instance="epic-lp-350-combined",
        data=data,
        message=Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая",
                      is_forum=True if forum else None),
            from_user=msg_from,
            message_thread_id=thread_id,
            is_topic_message=True if forum and thread_id is not None else None,
            text="panel"))


def entry_data(entry: dict | None) -> list[str]:
    markup = getattr((entry or {}).get("reply_markup"), "inline_keyboard", None) or []
    return [str(getattr(b, "callback_data", "") or "")
            for row in markup for b in row]


def entry_labels(entry: dict | None) -> list[str]:
    markup = getattr((entry or {}).get("reply_markup"), "inline_keyboard", None) or []
    return [str(getattr(b, "text", "") or "") for row in markup for b in row]


def entry_buttons(entry: dict | None) -> list[dict]:
    markup = getattr((entry or {}).get("reply_markup"), "inline_keyboard", None) or []
    return [{
        "text": str(getattr(b, "text", "") or ""),
        "data": str(getattr(b, "callback_data", "") or ""),
        "url": str(getattr(b, "url", "") or ""),
    } for row in markup for b in row if getattr(b, "text", None)]


def all_entries(stack) -> list[dict]:
    entries: list[dict] = []
    for item in stack.session.messages:
        entries.append(dict(item))
    for item in stack.session.edited_messages:
        entries.append(dict(item))
    return entries


def latest_entry(stack, *, needle: str | None = None,
                 prefix: str | None = None,
                 contains_data: str | None = None) -> dict | None:
    for item in reversed(all_entries(stack)):
        ds = entry_data(item)
        if prefix and any(d.startswith(prefix) for d in ds):
            return item
        if contains_data and any(contains_data in d for d in ds):
            return item
        if needle and needle in str(item.get("text") or ""):
            return item
    return None


def view_payload(entry: dict | None, source: str) -> dict:
    text = str((entry or {}).get("text") or "")
    return {
        "text": text,
        "plain": plain(text),
        "buttons": entry_buttons(entry),
        "button_labels": entry_labels(entry),
        "source": source,
        "message_id": (entry or {}).get("message_id"),
    }


def user_event(run, user_id: int, text: str, message_id: int, *,
               reply_to_id: int | None = None, thread_id: int | None = None):
    name = PEOPLE.get(int(user_id), (f"U{user_id}", "member"))[0]
    run.event("user_message", source="virtual_participant",
              user_id=int(user_id), name=name, text=str(text),
              message_id=int(message_id),
              reply_to_message_id=reply_to_id,
              thread_id=thread_id)


async def press(run, stack, entry: dict, data: str, user_id: int, *,
                message_id: int | None = None, thread_id=None,
                forum: bool = False) -> None:
    button = next((b for b in entry_buttons(entry) if b["data"] == data), None)
    if button is None:
        raise AssertionError(
            f"button {data!r} not found in {entry_data(entry)}")
    target = message_id or entry.get("message_id")
    run.event("callback_pressed", source="virtual_participant",
              user_id=int(user_id),
              name=PEOPLE.get(int(user_id), ("U", ""))[0],
              button_text=button["text"], callback_data=data,
              message_id=target)
    await stack.feed(callback_query=make_callback(
        data, user_id, int(target), thread_id=thread_id, forum=forum))


async def open_shop(run, stack, user_id: int, message_id: int = 100, *,
                    thread_id=None, forum: bool = False) -> dict:
    user_event(run, user_id, "/shop@adminbot", message_id,
               thread_id=thread_id)
    await stack.feed(message=make_message(
        "/shop@adminbot", user_id, message_id, thread_id=thread_id,
        forum=forum, is_topic_message=True if forum and thread_id else None))
    entry = latest_entry(stack, contains_data="sp:p:moderation")
    assert entry is not None, "shop home not rendered"
    return entry


async def open_personality(run, stack, user_id: int, message_id: int = 100,
                           *, thread_id=None, forum: bool = False):
    home = await open_shop(run, stack, user_id, message_id,
                           thread_id=thread_id, forum=forum)
    if not any(d.startswith("sp:start:personality:0")
               for d in entry_data(home)):
        raise AssertionError(f"no personality start in home: {entry_data(home)}")
    await press(run, stack, home, "sp:start:personality:0", user_id,
                message_id=home.get("message_id"),
                thread_id=thread_id, forum=forum)
    session = panel_handler._sessions.get(CHAT_ID, user_id)
    assert session is not None, "no personality session"
    prompt = latest_entry(stack, needle="Напиши обычным сообщением",
                          prefix=None)
    assert prompt is not None, "personality prompt not rendered"
    return home, prompt, session


def order_summary(order) -> dict:
    quote = order.quote
    return {
        "order_id": order.order_id,
        "product_key": order.product_key.value,
        "buyer_user_id": int(order.buyer_user_id),
        "status": order.status.value,
        "financial_state": order.financial_state.value,
        "list_price_xtr": quote.list_price_xtr if quote else None,
        "actual_price_xtr": quote.actual_price_xtr if quote else None,
        "authorization_source": (quote.authorization_source.value
                                 if quote and quote.authorization_source
                                 else None),
        "failure_reason": order.failure_reason,
    }


async def build_scenario(key: str, *, llm, intake_payload=None,
                         buttons=None, clock=None, scenario: str = "",
                         expected: str = "", config_extra: dict | None = None):
    work = TMP / key
    work.mkdir(parents=True, exist_ok=True)
    people = [
        VirtualParticipant(OWNER_ID, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(MEMBER_ID, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(TARGET_ID, "member", first_name="Лёха",
                           username="u5005"),
        VirtualParticipant(FOREIGN_ID, "member", first_name="Другой",
                           username="other"),
        VirtualParticipant(OBSERVER_ID, "member", first_name="Наблюдатель",
                           username="observer"),
        VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                           username="adminbot"),
    ]
    access = RoleAccess({
        OWNER_ID: {"is_global_admin": True, "global_admin_acl": True},
        MEMBER_ID: {}, TARGET_ID: {}, FOREIGN_ID: {}, OBSERVER_ID: {},
    })
    catalog = test_catalog(
        settings_values(), chat_id=CHAT_ID, overrides={},
        migration_state="applied")
    stack = await build_virtual_stack(
        work, price=0, member_count=len(people),
        members={MEMBER_ID: "member", TARGET_ID: "member",
                 FOREIGN_ID: "member", OBSERVER_ID: "member"},
        catalog=catalog, access_port=access, now=NOW,
        participants=people, seed=350, owner_id=OWNER_ID)
    register_real_effects(stack, work)
    stack.effects.register(ProductKey.TASK, _noop_effect)

    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    clock_fn = (lambda: clock[0]) if clock is not None else None
    store = panel.SessionStore(now_fn=clock_fn)
    shop_handler.setup_shop(None)
    intake = None
    intake_store = None
    intake_llm = None
    if intake_payload is not None:
        intake_store = ShopVoteStore(str(work / "intake-store.db"))
        intake_llm = FrozenIntakeLLM(intake_payload)
        intake = ShopModerationIntake(
            store=intake_store, service=stack.service, llm=intake_llm,
            now_fn=lambda: int((clock[0] if clock is not None else NOW
                                ).timestamp()), db=stack.db)
    votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
    panel_handler.setup_shop_panel(stack.service, store=store)
    stack.service.context_provider._moderation_state_port = \
        FreshRestrictionPort()
    stack.service.set_task_planner(TaskPlannerStub())
    cache = MarkerCache()
    service = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username="adminbot",
        throttle=DirectChatThrottle(50, 0.0), tool_router=None,
        cache=cache, pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    direct_module.setup_direct_chat(service, stack.bot.id, "adminbot")
    run = start_run(
        scenario=f"lp-combined-tg-{key}", seed=350,
        config={
            "mode": "deterministic",
            "surface": "telegram-populated-group-shop",
            "release_candidate": RELEASE_CANDIDATE,
            "product_candidate": PRODUCT_CANDIDATE,
            "chat_id": CHAT_ID,
            "participants": len(people),
            "note": "real Dispatcher/handlers/services/SQLite + virtual "
                    "Telegram transport; external LLM/Stars boundary frozen; "
                    "local simulation, not official client",
            **(config_extra or {}),
        },
        expected=expected,
        version={"commit": PRODUCT_CANDIDATE, "tree": PRODUCT_TREE},
        root=TMP_ROOT)
    run.attach_session(stack.session)
    stack.run_log = run
    return stack, run, intake_store, intake_llm, service


async def finish_scenario(key: str, stack, run, surfaces: dict, *,
                          intake_store=None, extra: dict | None = None,
                          visible_texts: list[str] | None = None):
    scenario_checks = [c for c in CHECKS if c["check"].startswith(key + ".")]
    for item in scenario_checks:
        run.check(item["check"], expected=True,
                  actual=item["detail"] if not item["ok"] else True,
                  ok=item["ok"])
    verdict = "PASS" if all(c["ok"] for c in scenario_checks) else "FAIL"
    summary = run.finish(verdict, virtual_state=stack.session.export_state())
    await asyncio.sleep(0.1)
    try:
        await stack.close()
    except Exception:  # noqa: BLE001
        pass
    if intake_store is not None:
        try:
            intake_store.close()
        except Exception:  # noqa: BLE001
            pass
    CAPTURED[key] = surfaces
    RUNS_META.append({
        "key": key,
        "run_id": run.run_id,
        "verdict": summary.get("verdict"),
        "summary": summary,
        "surfaces": list(surfaces.keys()),
        "extra": extra or {},
    })
    dest = RUN_PACKAGE / run.run_id
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("run.json", "summary.json", "events.jsonl",
                     "final_state.json", "timeline.md"):
        src = run.directory / filename
        if src.exists():
            shutil.copy2(src, dest / filename)
    model = load_view(run.run_id, root=TMP_ROOT)
    html_page = render_run(model, "http://127.0.0.1:8760")
    html_path = TMP / f"{key}-{run.run_id}.html"
    html_path.write_text(html_page, encoding="utf-8")
    await asyncio.to_thread(screenshot_render, key, run.run_id,
                            html_path, surfaces, visible_texts)
    return summary


def screenshot_render(key: str, run_id: str, html_path: Path,
                      surfaces: dict,
                      visible_texts: list[str] | None = None) -> None:
    from playwright.sync_api import sync_playwright

    metrics = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        try:
            for width, height, label in (
                    (1280, 900, "desktop"), (360, 1024, "mobile360")):
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    is_mobile=width < 500, has_touch=width < 500)
                page = ctx.new_page()
                page.goto(html_path.as_uri(), wait_until="networkidle")
                page.wait_for_timeout(300)
                page.add_style_tag(content=(
                    "html,body,*{font-family:'DejaVu Sans',sans-serif "
                    "!important;} #replay{display:none !important;} "
                    ".wrap{padding-bottom:20px !important;}"))
                page.evaluate(r"""(() => {
                  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                  let node;
                  while ((node = walker.nextNode())) {
                    if (node.nodeValue && node.nodeValue.includes('⭐')) {
                      node.nodeValue = node.nodeValue.replace(/⭐️?/g, '★');
                    }
                  }
                })()""")
                out_path = PNG / f"telegram-combined-{key}-{label}.png"
                page.screenshot(path=str(out_path), full_page=True)
                transcript = page.locator("#transcript")
                transcript_path = (PNG / f"telegram-combined-{key}-{label}"
                                   "-transcript.png")
                if transcript.count():
                    transcript.screenshot(path=str(transcript_path))
                info = page.evaluate(r"""(() => {
                  const transcript = document.querySelector('#transcript');
                  const items = [...document.querySelectorAll('#transcript .item')];
                  const kbdRects = [...document.querySelectorAll('#transcript .kbd-btn')].map(el => {
                    const r = el.getBoundingClientRect();
                    return {text: (el.innerText||'').trim(), left: Math.round(r.left), right: Math.round(r.right)};
                  });
                  const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
                  const transcriptOverflow = transcript ? transcript.scrollWidth - transcript.clientWidth : 0;
                  return {
                    innerWidth: window.innerWidth,
                    docScrollWidth: document.documentElement.scrollWidth,
                    docOverflow,
                    transcriptOverflow,
                    transcriptText: transcript ? transcript.innerText : '',
                    kbdOverflow: kbdRects.filter(r => r.left < -1 || r.right > window.innerWidth + 1),
                    kbdCount: kbdRects.length,
                    messageCount: items.length,
                    topBadge: (document.querySelector('.badge.sim') || {}).innerText || '',
                    title: document.title,
                  };
                })()""")
                metrics[label] = {
                    "screenshot": str(out_path.relative_to(OUT)),
                    "transcript_screenshot": (
                        str(transcript_path.relative_to(OUT))
                        if transcript.count() else None),
                    "width": width, "height": height,
                    "innerWidth": info["innerWidth"],
                    "docScrollWidth": info["docScrollWidth"],
                    "docOverflow": info["docOverflow"],
                    "transcriptOverflow": info["transcriptOverflow"],
                    "kbdOverflow": info["kbdOverflow"],
                    "kbd_count": info["kbdCount"],
                    "message_count": info["messageCount"],
                    "not_official_sim_badge": info["topBadge"],
                    "title": info["title"],
                }
                check(f"{key}.render.{label}.no_doc_overflow",
                      info["docOverflow"] <= 1, info["docOverflow"])
                check(f"{key}.render.{label}.no_transcript_overflow",
                      info["transcriptOverflow"] <= 1,
                      info["transcriptOverflow"])
                check(f"{key}.render.{label}.no_kbd_overflow",
                      len(info["kbdOverflow"]) == 0, info["kbdOverflow"])
                check(f"{key}.render.{label}.simulation_badge",
                      "не реальный Telegram" in info["topBadge"],
                      info["topBadge"])
                tok = has_forbidden(info["transcriptText"])
                check(f"{key}.render.{label}.no_tokens", tok is None, tok)
                rendered_text = re.sub(
                    r"\s+", " ", str(info["transcriptText"] or ""))
                for probe in (visible_texts or []):
                    check(f"{key}.render.{label}.visible_{abs(hash(probe)) % 100000}",
                          re.sub(r"\s+", " ", probe) in rendered_text,
                          probe)
                ctx.close()
        finally:
            browser.close()
    RENDERS[key] = {"run_id": run_id, "html_path": str(html_path),
                    "metrics": metrics}


# ───────────────────────────────────────────────────────────────────────
# Scenarios
# ───────────────────────────────────────────────────────────────────────
VISIBLE = {
    "group-personality-member-reply": [
        "Ожидаю оплату.",
        "Привет, иностранец."],
    "group-unrelated-writer": [
        "Норм, сам как?",
        "Напиши обычным сообщением, каким я должен стать."],
    "group-cancel": ["Оформление отменено."],
    "group-expiry": [
        "Меняем личность на эту?",
        "После окна: стань спокойным радиоведущим."],
    "group-forum-isolation": [
        "Меняем личность на эту?",
        "описание из темы Б"],
    "moderation-media-subset-owner": ["Запускаю голосование."],
    "moderation-media-subset-member": [
        "Ожидаю оплату. Счёт отправлен в чат."],
}

DESCRIPTION_OWNER = (
    "Ты жизнерадостная молодая учительница музыки: говори легко, шути, "
    "мягко подкалывай собеседников и проявляй инициативу в разговоре.")
DESCRIPTION_MEMBER = (
    "Говори как спокойный экскурсовод по старым библиотекам.")


async def scenario_personality_owner():
    key = "group-personality-owner"
    desc = DESCRIPTION_OWNER
    llm = _FakeL1(_personality_continue(desc))
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm,
        expected="owner plain description in populated group continues the "
                 "open personality checkout exactly once; content confirm; "
                 "tariff/preview with real 500 and «Для вас бесплатно · 0 ⭐»; "
                 "owner-free order result")
    surfaces: dict = {}
    try:
        home, prompt, session = await open_personality(run, stack, OWNER_ID)
        token = session.token
        surfaces["home"] = view_payload(home, "Dispatcher /shop@adminbot -> home")
        surfaces["prompt"] = view_payload(prompt, "real panel start -> prompt_view")
        check(f"{key}.home_no_disabled_vote",
              "personality_vote" not in " ".join(entry_data(home))
              and "Личность через голосование" not in " ".join(
                  entry_labels(home)), entry_labels(home))
        check(f"{key}.prompt_canonical_question",
              "Напиши обычным сообщением, каким я должен стать."
              in surfaces["prompt"]["plain"], surfaces["prompt"]["plain"])
        check(f"{key}.prompt_buttons",
              surfaces["prompt"]["button_labels"] == ["← Назад", "Отмена"],
              surfaces["prompt"]["button_labels"])
        check(f"{key}.prompt_no_tokens",
              has_forbidden(surfaces["prompt"]["plain"]) is None,
              surfaces["prompt"]["plain"])

        # Populated group: another participant speaks while draft is open.
        foreign_text = "Всем привет, что нового?"
        user_event(run, FOREIGN_ID, foreign_text, 151)
        await stack.feed(message=make_message(foreign_text, FOREIGN_ID, 151))
        still = panel_handler._sessions.by_token_any(token)
        check(f"{key}.other_participant_draft_untouched",
              still is not None and still.token == token
              and still.stage == "awaiting_description"
              and still.description == "" and llm.l1_calls == 0,
              (still.stage if still else None, llm.l1_calls))

        # Plain non-reply description from the owner continues via L1 once.
        user_event(run, OWNER_ID, desc, 200)
        plain_msg = make_message(desc, OWNER_ID, 200)
        await stack.feed(message=plain_msg)
        await stack.feed(message=plain_msg)  # duplicate exact delivery
        fresh = panel_handler._sessions.by_token_any(token)
        check(f"{key}.same_draft_continued",
              fresh is not None and fresh.token == token
              and fresh.stage == "awaiting_content_confirm"
              and fresh.description == desc,
              fresh.stage if fresh else None)
        check(f"{key}.l1_called_once",
              llm.l1_calls == 1 and "l2_writer" not in llm.steps,
              (llm.l1_calls, llm.steps))
        check(f"{key}.no_order_or_invoice_before_confirm",
              not stack.orders.store.list_by_user(OWNER_ID)
              and not stack.session.invoices,
              stack.session.invoices)
        l1_messages = llm.l1_messages[-1] if llm.l1_messages else []
        l1_text = "\n".join(
            str(m.get("content") or "") for m in l1_messages
            if isinstance(m, dict))
        check(f"{key}.l1_context_canonical",
              "Напиши обычным сообщением, каким я должен стать." in l1_text
              and 'service_id="personality"' in l1_text
              and 'relation="continue"' in l1_text
              and "Срок: 0 с" not in l1_text, l1_text[:600])

        confirm = latest_entry(stack, needle="Меняем личность на эту?")
        surfaces["content_confirm"] = view_payload(
            confirm, "real pre-L1/L1 continuation -> content_confirm_view")
        check(f"{key}.content_confirm_text",
              confirm is not None
              and "Меняем личность на эту?" in surfaces["content_confirm"]["plain"]
              and desc in surfaces["content_confirm"]["plain"]
              and "Всё верно?" in surfaces["content_confirm"]["plain"]
              and "Нажатие «Да» ещё не запускает услугу"
              in surfaces["content_confirm"]["plain"],
              surfaces["content_confirm"]["plain"][:500])
        check(f"{key}.content_confirm_buttons",
              surfaces["content_confirm"]["button_labels"]
              == ["Да", "Изменить", "Отмена"],
              surfaces["content_confirm"]["button_labels"])
        check(f"{key}.content_confirm_callbacks",
              all(any(d.startswith(p) for d in entry_data(confirm))
                  for p in ("sp:cc:", "sp:ce:", "sp:cx:")),
              entry_data(confirm))
        check(f"{key}.content_confirm_no_tokens",
              has_forbidden(surfaces["content_confirm"]["plain"]) is None,
              surfaces["content_confirm"]["plain"])

        cc = next(d for d in entry_data(confirm) if d.startswith("sp:cc:"))
        await press(run, stack, confirm, cc, OWNER_ID,
                    message_id=confirm.get("message_id"))
        dur = latest_entry(stack, prefix=f"sp:nd:{token}:")
        surfaces["duration"] = view_payload(
            dur, "real content confirm Да -> duration_choice_view")
        dur_labels = surfaces["duration"]["button_labels"]
        check(f"{key}.duration_tariff_grid",
              any("200 ⭐" in x for x in dur_labels)
              and any("500 ⭐" in x for x in dur_labels)
              and dur is not None,
              dur_labels)
        check(f"{key}.duration_no_duplicate_privilege",
              surfaces["duration"]["text"].count(FOR_YOU_FREE) <= 1,
              surfaces["duration"]["text"])
        check(f"{key}.duration_no_tokens",
              has_forbidden(surfaces["duration"]["plain"]) is None,
              surfaces["duration"]["plain"])
        nd = next(d for d in entry_data(dur)
                  if d.startswith(f"sp:nd:{token}:86400"))
        await press(run, stack, dur, nd, OWNER_ID,
                    message_id=dur.get("message_id"))
        prev = latest_entry(stack, prefix=f"sp:c:{token}")
        surfaces["preview"] = view_payload(
            prev, "real tariff selection -> preview_view")
        preview_plain = surfaces["preview"]["plain"]
        check(f"{key}.preview_real_tariff_500",
              "Стоимость: 500 ⭐" in surfaces["preview"]["text"]
              and "Срок: Сутки · 1 день" in preview_plain,
              surfaces["preview"]["text"])
        check(f"{key}.preview_owner_privilege_once",
              surfaces["preview"]["text"].count(FOR_YOU_FREE) == 1
              and f"{FOR_YOU_FREE} · 0 ⭐" in surfaces["preview"]["text"],
              surfaces["preview"]["text"])
        check(f"{key}.preview_terms",
              "После нажатия кнопки ниже личность изменится." in preview_plain,
              preview_plain)
        check(f"{key}.preview_free_cta",
              "Получить бесплатно" in surfaces["preview"]["button_labels"],
              surfaces["preview"]["button_labels"])
        check(f"{key}.preview_no_tokens",
              has_forbidden(preview_plain) is None, preview_plain)

        cf = next(d for d in entry_data(prev)
                  if d.startswith(f"sp:c:{token}"))
        await press(run, stack, prev, cf, OWNER_ID,
                    message_id=prev.get("message_id"))
        result = latest_entry(stack, contains_data="sp:o:") or \
            latest_entry(stack, prefix="sp:o:")
        surfaces["result"] = view_payload(
            result, "real confirm -> purchase/order card")
        orders = stack.orders.store.list_by_user(OWNER_ID)
        info = order_summary(orders[-1]) if orders else None
        check(f"{key}.owner_order_created",
              len(orders) == 1 and info is not None
              and info["product_key"] == "personality"
              and info["list_price_xtr"] == 500
              and info["actual_price_xtr"] == 0
              and info["authorization_source"] == "admin_bypass"
              and info["financial_state"] == "admin_bypass",
              info)
        check(f"{key}.owner_no_invoice",
              not stack.session.invoices, stack.session.invoices)
        check(f"{key}.result_shown",
              result is not None
              and "Запущено" in surfaces["result"]["plain"]
              and "Ошибка" not in surfaces["result"]["plain"],
              surfaces["result"]["plain"])
        check(f"{key}.result_no_tokens",
              has_forbidden(surfaces["result"]["plain"]) is None,
              surfaces["result"]["plain"])
        extra = {"order": info, "l1_calls": llm.l1_calls,
                 "steps": llm.steps}
    finally:
        if not CHECKS or not any(c["check"].startswith(key + ".") for c in CHECKS):
            pass
    summary = await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=["Запущено"])
    return summary


async def scenario_personality_member_reply():
    key = "group-personality-member-reply"
    desc = DESCRIPTION_MEMBER
    llm = _FakeL1(plans=[_ordinary_reply()], text="Привет, иностранец.")
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm,
        expected="member reply-chain description to the live bot prompt in "
                 "populated group continues pre-L1 exactly once; foreign "
                 "reply is ordinary Writer; content confirm; member payable "
                 "real 500 tariff preview/invoice without owner-free label")
    surfaces: dict = {}
    extra: dict = {}
    try:
        home, prompt, session = await open_personality(run, stack, MEMBER_ID)
        token = session.token
        prompt_id = session.session_message_id or prompt.get("message_id")
        surfaces["home"] = view_payload(home, "Dispatcher /shop@adminbot -> home")
        surfaces["prompt"] = view_payload(prompt, "real panel start -> prompt_view")
        bot_prompt = make_bot_message(
            int(prompt_id), text="Напиши обычным сообщением, каким я должен стать.")

        # Other participant replies to the bot prompt: explicit ordinary
        # address, must be Writer, never touch the member's draft.
        foreign_text = "привет"
        user_event(run, FOREIGN_ID, foreign_text, 210,
                   reply_to_id=int(prompt_id))
        await stack.feed(message=make_message(
            foreign_text, FOREIGN_ID, 210, reply_to=bot_prompt))
        foreign_reply = latest_entry(stack, needle="Привет, иностранец.")
        surfaces["writer_reply"] = view_payload(
            foreign_reply, "Direct Chat L1/WRITER ordinary reply")
        still = panel_handler._sessions.by_token_any(token)
        check(f"{key}.foreign_reply_not_captured",
              still is not None and still.token == token
              and still.stage == "awaiting_description"
              and still.description == ""
              and llm.l1_calls == 1
              and llm.steps.count("l2_writer") == 1,
              (still.stage if still else None, llm.l1_calls, llm.steps))
        check(f"{key}.foreign_writer_message_plain",
              foreign_reply is not None
              and surfaces["writer_reply"]["plain"] == "Привет, иностранец."
              and not entry_buttons(foreign_reply),
              surfaces["writer_reply"])

        # Buyer reply-chain message (Telegram non-forum message_thread_id
        # root) reaches pre-L1 continuation without a new L1 call.
        user_event(run, MEMBER_ID, desc, 201, reply_to_id=int(prompt_id),
                   thread_id=prompt.get("message_id"))
        reply = make_message(
            desc, MEMBER_ID, 201, reply_to=bot_prompt,
            thread_id=int(prompt.get("message_id") or 1002),
            is_topic_message=None)
        await stack.feed(message=reply)
        await stack.feed(message=reply)  # duplicate exact delivery
        fresh = panel_handler._sessions.by_token_any(token)
        check(f"{key}.same_draft_pre_l1_once",
              fresh is not None and fresh.token == token
              and fresh.stage == "awaiting_content_confirm"
              and fresh.description == desc,
              (fresh.stage if fresh else None, fresh.description
               if fresh else None))
        check(f"{key}.pre_l1_no_extra_l1_or_writer",
              llm.l1_calls == 1 and llm.steps.count("l2_writer") == 1,
              (llm.l1_calls, llm.steps))
        check(f"{key}.no_order_or_invoice_yet",
              not stack.orders.store.list_by_user(MEMBER_ID)
              and not stack.session.invoices, stack.session.invoices)
        confirm = latest_entry(stack, needle="Меняем личность на эту?")
        surfaces["content_confirm"] = view_payload(
            confirm, "pre-L1 reply continuation -> content_confirm_view")
        check(f"{key}.content_confirm_text",
              confirm is not None
              and desc in surfaces["content_confirm"]["plain"]
              and "Всё верно?" in surfaces["content_confirm"]["plain"],
              surfaces["content_confirm"]["plain"])
        check(f"{key}.content_confirm_buttons",
              surfaces["content_confirm"]["button_labels"]
              == ["Да", "Изменить", "Отмена"],
              surfaces["content_confirm"]["button_labels"])
        check(f"{key}.content_confirm_no_tokens",
              has_forbidden(surfaces["content_confirm"]["plain"]) is None,
              surfaces["content_confirm"]["plain"])

        cc = next(d for d in entry_data(confirm) if d.startswith("sp:cc:"))
        await press(run, stack, confirm, cc, MEMBER_ID,
                    message_id=confirm.get("message_id"))
        dur = latest_entry(stack, prefix=f"sp:nd:{token}:")
        surfaces["duration"] = view_payload(
            dur, "real content confirm Да -> duration_choice_view")
        check(f"{key}.duration_member_no_owner_label",
              FOR_YOU_FREE not in surfaces["duration"]["text"],
              surfaces["duration"]["text"])
        nd = next(d for d in entry_data(dur)
                  if d.startswith(f"sp:nd:{token}:86400"))
        await press(run, stack, dur, nd, MEMBER_ID,
                    message_id=dur.get("message_id"))
        prev = latest_entry(stack, prefix=f"sp:c:{token}")
        surfaces["preview"] = view_payload(
            prev, "real tariff selection -> preview_view")
        ptext = surfaces["preview"]["text"]
        pplain = surfaces["preview"]["plain"]
        check(f"{key}.preview_real_price_500",
              "Стоимость: 500 ⭐" in ptext and "Срок: Сутки · 1 день" in pplain,
              ptext)
        check(f"{key}.preview_member_payable",
              "Оплата звёздами Telegram." in pplain
              and "Подтвердить и оплатить"
              in surfaces["preview"]["button_labels"],
              (pplain, surfaces["preview"]["button_labels"]))
        check(f"{key}.preview_no_owner_free",
              FOR_YOU_FREE not in ptext, ptext)
        check(f"{key}.preview_no_duplicate_labels",
              ptext.count("500 ⭐") == 1, ptext)
        check(f"{key}.preview_no_tokens",
              has_forbidden(pplain) is None, pplain)
        cf = next(d for d in entry_data(prev)
                  if d.startswith(f"sp:c:{token}"))
        await press(run, stack, prev, cf, MEMBER_ID,
                    message_id=prev.get("message_id"))
        result = latest_entry(stack, contains_data="sp:o:")
        surfaces["result"] = view_payload(
            result, "real confirm -> awaiting payment card")
        orders = stack.orders.store.list_by_user(MEMBER_ID)
        info = order_summary(orders[-1]) if orders else None
        check(f"{key}.member_order_invoice",
              len(orders) == 1 and info is not None
              and info["product_key"] == "personality"
              and info["list_price_xtr"] == 500
              and info["actual_price_xtr"] == 500
              and info["authorization_source"] == "stars"
              and info["status"] == "awaiting_payment",
              info)
        check(f"{key}.member_invoice_500",
              len(stack.session.invoices) == 1
              and int(stack.session.invoices[0].get("amount") or 0) == 500,
              stack.session.invoices)
        check(f"{key}.result_awaiting_payment",
              result is not None
              and "Ожидаю оплату." in surfaces["result"]["plain"],
              surfaces["result"]["plain"])
        check(f"{key}.result_no_tokens",
              has_forbidden(surfaces["result"]["plain"]) is None,
              surfaces["result"]["plain"])
        # Distinct surfaces: Writer reply had no keyboard; shop cards carry
        # inline keyboard callbacks.
        check(f"{key}.distinct_writer_vs_shop",
              foreign_reply is not None and confirm is not None
              and not entry_buttons(foreign_reply)
              and bool(entry_buttons(confirm))
              and foreign_reply.get("message_id") != confirm.get("message_id"),
              (foreign_reply.get("message_id") if foreign_reply else None,
               confirm.get("message_id") if confirm else None))
        extra = {"order": info, "invoices": stack.session.invoices,
                 "l1_calls": llm.l1_calls, "steps": llm.steps}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def scenario_unrelated_writer():
    key = "group-unrelated-writer"
    llm = _FakeL1(_ordinary_reply(), text="Норм, сам как?")
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm,
        expected="active personality draft; unrelated same-buyer message is "
                 "answered by ordinary Writer while priority draft remains; "
                 "distinct shop card vs Writer bubble")
    surfaces: dict = {}
    extra: dict = {}
    try:
        home, prompt, session = await open_personality(run, stack, MEMBER_ID)
        token = session.token
        surfaces["home"] = view_payload(home, "Dispatcher /shop@adminbot -> home")
        surfaces["prompt"] = view_payload(prompt, "real panel start -> prompt_view")
        text = "как сам вообще?"
        user_event(run, MEMBER_ID, text, 301)
        await stack.feed(message=make_message(text, MEMBER_ID, 301))
        fresh = panel_handler._sessions.by_token_any(token)
        reply = latest_entry(stack, needle="Норм, сам как?")
        surfaces["writer_reply"] = view_payload(
            reply, "Direct Chat L1/WRITER ordinary reply")
        check(f"{key}.draft_remains",
              fresh is not None and fresh.token == token
              and fresh.stage == "awaiting_description"
              and fresh.description == "", fresh.stage if fresh else None)
        check(f"{key}.writer_replied",
              reply is not None and llm.l1_calls == 1
              and "l2_writer" in llm.steps
              and surfaces["writer_reply"]["plain"] == "Норм, сам как?",
              (llm.l1_calls, llm.steps, surfaces["writer_reply"]["plain"]))
        check(f"{key}.no_content_confirm_or_order",
              latest_entry(stack, needle="Меняем личность на эту?") is None
              and not stack.orders.store.list_by_user(MEMBER_ID)
              and not stack.session.invoices, None)
        check(f"{key}.distinct_shop_card_vs_writer",
              prompt is not None and reply is not None
              and bool(entry_buttons(prompt))
              and not entry_buttons(reply)
              and "🧠" in surfaces["prompt"]["plain"]
              and "Норм, сам как?" == surfaces["writer_reply"]["plain"]
              and prompt.get("message_id") != reply.get("message_id"),
              (entry_buttons(prompt), entry_buttons(reply)))
        check(f"{key}.shop_card_no_tokens",
              has_forbidden(surfaces["prompt"]["plain"]) is None,
              surfaces["prompt"]["plain"])
        extra = {"l1_calls": llm.l1_calls, "steps": llm.steps}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def scenario_cancel():
    key = "group-cancel"
    desc = "Говори как спокойный экскурсовод по старым библиотекам."
    llm = _FakeL1(_personality_continue(desc))
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm,
        expected="personality preview cancelled by Отмена; terminal cancelled "
                 "text; no order/invoice/effect")
    surfaces: dict = {}
    extra: dict = {}
    try:
        home, prompt, session = await open_personality(run, stack, MEMBER_ID)
        token = session.token
        surfaces["prompt"] = view_payload(prompt, "prompt_view")
        user_event(run, MEMBER_ID, desc, 250)
        await stack.feed(message=make_message(desc, MEMBER_ID, 250))
        confirm = latest_entry(stack, needle="Меняем личность на эту?")
        cc = next(d for d in entry_data(confirm) if d.startswith("sp:cc:"))
        await press(run, stack, confirm, cc, MEMBER_ID,
                    message_id=confirm.get("message_id"))
        dur = latest_entry(stack, prefix=f"sp:nd:{token}:")
        nd = next(d for d in entry_data(dur)
                  if d.startswith(f"sp:nd:{token}:86400"))
        await press(run, stack, dur, nd, MEMBER_ID,
                    message_id=dur.get("message_id"))
        prev = latest_entry(stack, prefix=f"sp:c:{token}")
        surfaces["preview"] = view_payload(prev, "preview_view")
        cancel_data = f"sp:x:{token}"
        check(f"{key}.preview_has_cancel",
              cancel_data in entry_data(prev), entry_data(prev))
        await press(run, stack, prev, cancel_data, MEMBER_ID,
                    message_id=prev.get("message_id"))
        cancelled = latest_entry(stack, contains_data="sp:home") or \
            latest_entry(stack, needle="Оформление отменено.")
        # Cancel terminal view is edited/sent without keyboard.
        terminal = None
        for item in reversed(all_entries(stack)):
            if "Оформление отменено." in str(item.get("text") or ""):
                terminal = item
                break
        surfaces["cancelled"] = view_payload(
            terminal or cancelled, "real cancel -> cancelled_session_view")
        check(f"{key}.cancelled_text_shown",
              terminal is not None
              and surfaces["cancelled"]["plain"] == "Оформление отменено."
              and not entry_buttons(terminal),
              surfaces["cancelled"])
        check(f"{key}.no_order_invoice",
              not stack.orders.store.list_by_user(MEMBER_ID)
              and not stack.session.invoices, stack.session.invoices)
        check(f"{key}.cancel_no_tokens",
              has_forbidden(surfaces["cancelled"]["plain"]) is None,
              surfaces["cancelled"]["plain"])
        extra = {"l1_calls": llm.l1_calls, "steps": llm.steps}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def scenario_expiry():
    key = "group-expiry"
    desc = "После окна: стань спокойным радиоведущим."
    llm = _FakeL1(_personality_continue(desc))
    clock = [NOW]
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm, clock=clock,
        expected="tariff selection deadline expiry during populated group "
                 "selects tariff with no automatic order; old confirm is "
                 "rejected; /shop resumes preserved draft to content confirm")
    surfaces: dict = {}
    extra: dict = {}
    try:
        home, prompt, session = await open_personality(run, stack, MEMBER_ID)
        token = session.token
        surfaces["prompt"] = view_payload(prompt, "prompt_view")
        user_event(run, MEMBER_ID, desc, 260)
        await stack.feed(message=make_message(desc, MEMBER_ID, 260))
        confirm = latest_entry(stack, needle="Меняем личность на эту?")
        surfaces["content_confirm"] = view_payload(confirm, "content_confirm_view")
        cc = next(d for d in entry_data(confirm) if d.startswith("sp:cc:"))
        await press(run, stack, confirm, cc, MEMBER_ID,
                    message_id=confirm.get("message_id"))
        dur = latest_entry(stack, prefix=f"sp:nd:{token}:")
        surfaces["duration"] = view_payload(dur, "duration_choice_view")
        waiting = panel_handler._sessions.by_token_any(token)
        check(f"{key}.awaiting_duration_deadline",
              waiting is not None and waiting.stage == "awaiting_duration"
              and waiting.tariff_deadline_epoch is not None,
              waiting.stage if waiting else None)
        # Advance controlled clock past the 30s tariff selection deadline.
        clock[0] = NOW + timedelta(seconds=31)
        epoch = int(clock[0].timestamp())
        if isinstance(getattr(stack.session, "clock", None), dict):
            stack.session.clock["now"] = epoch
        if isinstance(getattr(stack, "clock", None), dict):
            stack.clock["now"] = epoch
        sweep = await panel_handler.sweep_shop_windows(now=clock[0])
        run.event("expiry_sweep", source="scheduled_maintenance",
                  **{k: int(v) for k, v in sweep.items()})
        expired = panel_handler._sessions.by_token_any(token)
        check(f"{key}.tariff_expired_state",
              sweep.get("expired", 0) >= 1 and expired is not None
              and expired.stage == "awaiting_content_confirm"
              and expired.content_confirmed is False
              and expired.session_message_id is None
              and expired.window_lost is True,
              (sweep, expired.stage if expired else None))
        check(f"{key}.expiry_no_order_invoice",
              not stack.orders.store.list_by_user(MEMBER_ID)
              and not stack.session.invoices, stack.session.invoices)
        stale_data = f"sp:c:{token}:0:stale"
        run.event("callback_pressed", source="virtual_participant",
                  user_id=MEMBER_ID, name="Покупатель",
                  button_text="Подтвердить и оплатить (устаревшая)",
                  callback_data=stale_data,
                  message_id=dur.get("message_id"))
        await stack.feed(callback_query=make_callback(
            stale_data, MEMBER_ID, int(dur.get("message_id"))))
        check(f"{key}.stale_confirm_rejected",
              not stack.orders.store.list_by_user(MEMBER_ID)
              and not stack.session.invoices, stack.session.invoices)
        # Reopen /shop: preserved draft is resumable via Продолжить.
        user_event(run, MEMBER_ID, "/shop@adminbot", 500)
        await stack.feed(message=make_message("/shop@adminbot", MEMBER_ID, 500))
        resumed_home = latest_entry(stack, prefix=f"sp:r:{token}")
        surfaces["resumed_home"] = view_payload(
            resumed_home, "after expiry /shop -> with_resume home_view")
        check(f"{key}.resume_button_visible",
              resumed_home is not None
              and f"sp:r:{token}" in entry_data(resumed_home)
              and "Продолжить" in " ".join(entry_labels(resumed_home)),
              (entry_data(resumed_home), entry_labels(resumed_home)))
        await press(run, stack, resumed_home, f"sp:r:{token}", MEMBER_ID,
                    message_id=resumed_home.get("message_id"))
        restored = latest_entry(stack, needle="Меняем личность на эту?")
        surfaces["restored_confirm"] = view_payload(
            restored, "resume -> preserved content_confirm_view")
        check(f"{key}.preserved_description_restored",
              restored is not None and desc in surfaces["restored_confirm"]["plain"]
              and "Всё верно?" in surfaces["restored_confirm"]["plain"],
              surfaces["restored_confirm"]["plain"])
        check(f"{key}.restored_no_tokens",
              has_forbidden(surfaces["restored_confirm"]["plain"]) is None,
              surfaces["restored_confirm"]["plain"])
        extra = {"sweep": sweep, "l1_calls": llm.l1_calls}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def scenario_forum():
    key = "group-forum-isolation"
    desc_a = "описание из темы А"
    llm = _FakeL1(_personality_continue(desc_a))
    stack, run, istore, _, _ = await build_scenario(
        key, llm=llm,
        expected="real forum topics isolate the open draft: topic-B message is "
                 "not captured; topic-A description continues the same topic-A "
                 "draft to content confirmation")
    surfaces: dict = {}
    extra: dict = {}
    topic_a, topic_b = 11, 22
    try:
        home = await open_shop(run, stack, MEMBER_ID, 100,
                               thread_id=topic_a, forum=True)
        surfaces["home"] = view_payload(home, "forum topic A home")
        start = next(d for d in entry_data(home)
                     if d.startswith("sp:start:personality:0"))
        await press(run, stack, home, start, MEMBER_ID,
                    message_id=home.get("message_id"),
                    thread_id=topic_a, forum=True)
        session = panel_handler._sessions.get(CHAT_ID, MEMBER_ID)
        token = session.token
        prompt = latest_entry(stack, needle="Напиши обычным сообщением")
        surfaces["prompt"] = view_payload(prompt, "forum topic A prompt")
        check(f"{key}.topic_a_scope",
              session.thread_id == topic_a
              and panel_handler._thread_id_of(make_message(
                  "x", MEMBER_ID, 1, thread_id=topic_b,
                  forum=True)) == topic_b,
              session.thread_id)
        other_topic = make_message(
            "описание из темы Б", MEMBER_ID, 502,
            thread_id=topic_b, forum=True)
        check(f"{key}.topic_b_not_pending",
              panel_handler.pending_input_trigger(other_topic) is None
              and panel_handler.pending_input_context(
                  CHAT_ID, MEMBER_ID, thread_id=topic_b) == "",
              panel_handler.pending_input_context(
                  CHAT_ID, MEMBER_ID, thread_id=topic_b))
        user_event(run, MEMBER_ID, "описание из темы Б", 502,
                   thread_id=topic_b)
        await stack.feed(message=other_topic)
        still = panel_handler._sessions.by_token_any(token)
        check(f"{key}.topic_b_ignored",
              still is not None and still.token == token
              and still.thread_id == topic_a
              and still.description == "" and llm.l1_calls == 0,
              (still.description if still else None, llm.l1_calls))
        same_topic = make_message(
            desc_a, MEMBER_ID, 503, thread_id=topic_a, forum=True)
        check(f"{key}.topic_a_pending",
              panel_handler.pending_input_trigger(same_topic)
              == "pending_input",
              panel_handler.pending_input_trigger(same_topic))
        user_event(run, MEMBER_ID, desc_a, 503, thread_id=topic_a)
        await stack.feed(message=same_topic)
        fresh = panel_handler._sessions.by_token_any(token)
        check(f"{key}.topic_a_continues",
              fresh is not None and fresh.token == token
              and fresh.stage == "awaiting_content_confirm"
              and fresh.description == desc_a and llm.l1_calls == 1,
              (fresh.stage if fresh else None, llm.l1_calls))
        confirm = latest_entry(stack, needle="Меняем личность на эту?")
        surfaces["content_confirm"] = view_payload(
            confirm, "forum topic A content_confirm_view")
        check(f"{key}.forum_confirm_text",
              confirm is not None and desc_a in surfaces["content_confirm"]["plain"],
              surfaces["content_confirm"]["plain"])
        check(f"{key}.forum_no_tokens",
              has_forbidden(surfaces["content_confirm"]["plain"]) is None,
              surfaces["content_confirm"]["plain"])
        extra = {"l1_calls": llm.l1_calls}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def scenario_moderation(role: str):
    key = f"moderation-media-subset-{role}"
    user = OWNER_ID if role == "owner" else MEMBER_ID
    payload = {
        "capability": "media_restrict",
        "duration_seconds": 604800,
        "match_media": "photo,video",
        "target_ref": "reply",
        "needs_clarification": False,
    }
    llm = _FakeL1(_ordinary_reply(), text="обычный ответ")
    stack, run, istore, intake_llm, _ = await build_scenario(
        key, llm=llm, intake_payload=payload,
        expected="combined moderation card/preview/confirm with media_restrict "
                 "subset wording and real 777 tariff; owner-free vs member "
                 "payable; disabled products hidden")
    surfaces: dict = {}
    extra: dict = {}
    try:
        home = await open_shop(run, stack, user, 100)
        surfaces["home"] = view_payload(home, "Dispatcher /shop@adminbot -> home")
        check(f"{key}.disabled_vote_hidden",
              "personality_vote" not in " ".join(entry_data(home))
              and "Личность через голосование" not in " ".join(
                  entry_labels(home))
              and all("personality_vote" not in d for d in entry_data(home)),
              entry_labels(home))
        await press(run, stack, home, "sp:p:moderation", user,
                    message_id=home.get("message_id"))
        card = latest_entry(stack, prefix="sp:start:moderation:")
        surfaces["moderation_card"] = view_payload(
            card, "real panel callback sp:p:moderation -> product_view")
        ctext = surfaces["moderation_card"]["text"]
        cplain = surfaces["moderation_card"]["plain"]
        for needle in (
                "Час · 1 час — 111 ⭐",
                "День · 1 день — 555 ⭐",
                "Неделя · 7 дней — 777 ⭐",
                "бессрочно — 3333 ⭐",
                "Мут — Бесплатно до 1 дня, далее по тарифам",
                "Запрет медиа — Бесплатно до 3 дней, далее по тарифам",
                "Бан — По тарифам", "Разбан — 321 ⭐",
                "Кик — Бесплатно", "Снятие мута — Бесплатно"):
            check(f"{key}.card_has_{abs(hash(needle)) % 100000}",
                  needle in ctext, ctext[:1500])
        for disabled in DISABLED_MOD_STRINGS:
            check(f"{key}.disabled_absent_{abs(hash(disabled)) % 100000}",
                  disabled not in ctext, disabled)
        check(f"{key}.card_tariff_buttons",
              surfaces["moderation_card"]["button_labels"][:4]
              == ["Час · 1 час — 111 ⭐", "День · 1 день — 555 ⭐",
                  "Неделя · 7 дней — 777 ⭐", "бессрочно — 3333 ⭐"]
              and surfaces["moderation_card"]["button_labels"][4:]
              == ["← Назад", "Закрыть"],
              surfaces["moderation_card"]["button_labels"])
        if role == "owner":
            check(f"{key}.card_owner_privilege_once",
                  ctext.count(FOR_YOU_FREE) == 1, ctext)
        else:
            check(f"{key}.card_member_no_owner_label",
                  FOR_YOU_FREE not in ctext, ctext)
        check(f"{key}.card_no_tokens",
              has_forbidden(cplain) is None, cplain)
        await press(run, stack, card, "sp:start:moderation:604800", user,
                    message_id=card.get("message_id"))
        prompt = latest_entry(stack, needle="Назовите участника")
        surfaces["moderation_prompt"] = view_payload(
            prompt, "real start -> moderation prompt")
        check(f"{key}.prompt_scope",
              prompt is not None
              and "Назовите участника" in surfaces["moderation_prompt"]["plain"],
              surfaces["moderation_prompt"]["plain"][:600])
        target = Message(
            message_id=77, date=NOW,
            chat=Chat(id=CHAT_ID, type="supergroup", title="Тестовая"),
            from_user=User(id=TARGET_ID, is_bot=False, first_name="Лёха",
                           username="u5005"),
            text="привет")
        reply_text = "запрети присылать фото и видео на неделю"
        user_event(run, user, reply_text, 300, reply_to_id=77)
        await stack.feed(message=make_message(
            reply_text, user, 300, reply_to=target))
        fresh = panel_handler._sessions.get(CHAT_ID, user)
        check(f"{key}.preview_stage",
              fresh is not None and fresh.stage == "intake_preview",
              fresh.stage if fresh else None)
        preview = latest_entry(stack, prefix="sp:ic:")
        surfaces["preview"] = view_payload(
            preview, "real moderation pending reply -> intake preview")
        ptext = surfaces["preview"]["text"]
        pplain = surfaces["preview"]["plain"]
        check(f"{key}.subset_scope_wording",
              "Запретить @u5005 отправлять только фото и видео на 7 дней?"
              in pplain or "только фото и видео" in pplain, pplain)
        check(f"{key}.price_777",
              "777 ⭐" in ptext, ptext)
        if role == "owner":
            check(f"{key}.owner_privilege_once",
                  f"{FOR_YOU_FREE} · 0 ⭐" in ptext
                  and ptext.count(FOR_YOU_FREE) == 1
                  and "Стоимость: 777 ⭐." in ptext, ptext)
            check(f"{key}.owner_vote_cta",
                  "Начать голосование"
                  in surfaces["preview"]["button_labels"],
                  surfaces["preview"]["button_labels"])
        else:
            check(f"{key}.member_no_owner_label",
                  FOR_YOU_FREE not in ptext, ptext)
            check(f"{key}.member_payable_copy",
                  "При отклонении голосования — возврат." in pplain,
                  pplain)
            check(f"{key}.member_pay_cta",
                  "Оплатить 777 ⭐" in surfaces["preview"]["button_labels"],
                  surfaces["preview"]["button_labels"])
        check(f"{key}.preview_no_tokens",
              has_forbidden(pplain) is None, pplain)
        check(f"{key}.preview_buttons",
              any(b["data"].startswith("sp:ie:") for b in
                  surfaces["preview"]["buttons"])
              and any(b["data"].startswith("sp:ix:") for b in
                      surfaces["preview"]["buttons"]),
              surfaces["preview"]["button_labels"])
        ic = next(d for d in entry_data(preview) if d.startswith("sp:ic:"))
        await press(run, stack, preview, ic, user,
                    message_id=preview.get("message_id"))
        result = latest_entry(stack, contains_data="sp:st:") or \
            latest_entry(stack, contains_data="sp:o:")
        surfaces["result"] = view_payload(
            result, "real confirm -> moderation checkout result")
        orders = stack.orders.store.list_by_user(user)
        info = order_summary(orders[-1]) if orders else None
        if role == "owner":
            check(f"{key}.owner_order_free",
                  len(orders) == 1 and info is not None
                  and info["product_key"] == "moderation"
                  and info["list_price_xtr"] == 777
                  and info["actual_price_xtr"] == 0
                  and info["authorization_source"] == "admin_bypass",
                  info)
            check(f"{key}.owner_no_invoice",
                  not stack.session.invoices, stack.session.invoices)
            check(f"{key}.vote_started_result",
                  "Запускаю голосование." in surfaces["result"]["plain"],
                  surfaces["result"]["plain"])
        else:
            check(f"{key}.member_order_paid_pending",
                  len(orders) == 1 and info is not None
                  and info["product_key"] == "moderation"
                  and info["list_price_xtr"] == 777
                  and info["actual_price_xtr"] == 777
                  and info["authorization_source"] == "stars"
                  and info["status"] == "awaiting_payment",
                  info)
            check(f"{key}.member_invoice_777",
                  len(stack.session.invoices) == 1
                  and int(stack.session.invoices[0].get("amount") or 0) == 777,
                  stack.session.invoices)
            check(f"{key}.member_awaiting_payment_result",
                  "Ожидаю оплату." in surfaces["result"]["plain"],
                  surfaces["result"]["plain"])
        check(f"{key}.result_no_tokens",
              has_forbidden(surfaces["result"]["plain"]) is None,
              surfaces["result"]["plain"])
        extra = {"order": info, "invoices": stack.session.invoices,
                 "intake_calls": len(intake_llm.calls) if intake_llm else 0,
                 "l1_calls": llm.l1_calls}
    finally:
        pass
    return await finish_scenario(
        key, stack, run, surfaces, intake_store=istore, extra=extra,
        visible_texts=VISIBLE[key])


async def main() -> int:
    await scenario_personality_owner()
    await scenario_personality_member_reply()
    await scenario_unrelated_writer()
    await scenario_cancel()
    await scenario_expiry()
    await scenario_forum()
    await scenario_moderation("owner")
    await scenario_moderation("member")
    result = {
        "surface": "project virtual populated-group Telegram simulator + "
                   "existing local read-only simulation viewer renderer "
                   "(NOT official Telegram client)",
        "not_official_client": True,
        "rendering": "real aiogram Dispatcher + handlers.shop_panel/"
                     "handlers.shop_votes/handlers.direct_chat + "
                     "ShopPaymentService/ShopModerationIntake/SQLite via "
                     "tests/support/virtual_telegram_sim.py; recorded with "
                     "virtual_telegram_log; rendered by "
                     "tools.virtual_sim_viewer.render.render_run; screenshots "
                     "are of the local rendered HTML",
        "screenshot_font_note": "Local headless Chromium has no modern emoji "
                                "font: PNG screenshots use DejaVu Sans and show "
                                "⭐ as ★; exact raw server text is preserved in "
                                "captured_views and raw run events.",
        "external_boundaries_simulated": [
            "Telegram Bot API transport, populated group participants and "
            "virtual clock (tests/support/virtual_telegram_sim.py)",
            "model boundary: deterministic L1 planner/intake fixture, not a "
            "real LLM",
            "Stars payment result is not executed (invoice creation only)",
            "drawing local viewer HTML to PNG (Playwright screenshot of local "
            "simulation page, not a Telegram client)",
        ],
        "release_candidate": RELEASE_CANDIDATE,
        "release_candidate_tree": RELEASE_TREE,
        "product_candidate": PRODUCT_CANDIDATE,
        "product_candidate_tree": PRODUCT_TREE,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "checks_failed": [c for c in CHECKS if not c["ok"]],
        "checks": CHECKS,
        "runs": RUNS_META,
        "captured_views": CAPTURED,
        "renders": RENDERS,
    }
    (JSON / "telegram_combined_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (CHECKS_DIR / "telegram-combined.txt").write_text(
        "Telegram combined populated-group simulator checks — "
        "LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01\n"
        "candidate=" + PRODUCT_CANDIDATE + " tree=" + PRODUCT_TREE + "\n"
        f"total={len(CHECKS)} passed={result['checks_passed']} "
        f"failed={len(result['checks_failed'])}\n"
        + "".join(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']}: "
                  f"{str(c['detail'])[:400]}\n" for c in CHECKS),
        encoding="utf-8")
    print(f"TELEGRAM_COMBINED_CHECKS total={len(CHECKS)} "
          f"passed={result['checks_passed']} "
          f"failed={len(result['checks_failed'])}")
    if result["checks_failed"]:
        for item in result["checks_failed"]:
            print("FAILED:", item["check"], str(item["detail"])[:400])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
