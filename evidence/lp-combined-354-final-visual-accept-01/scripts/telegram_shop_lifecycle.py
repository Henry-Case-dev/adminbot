#!/usr/bin/env python3
"""Telegram-surface virtual simulator checks for SHOP-CHECKOUT-UX-LIFECYCLE-01.

Uses the project's existing virtual Telegram simulator
(``tests/support/virtual_telegram_sim.py``: real aiogram Dispatcher,
real handlers.shop_panel, real ShopPaymentService/ShopCatalog/SQLite,
virtual Telegram transport & virtual clock; external LLM/planner/effects
frozen) and the existing local read-only renderer
(``tools/virtual_sim_viewer/render.py``).  This is a labelled local simulation,
NOT an official Telegram client and NOT a real Telegram/Stars test.

Scenarios (adapted for LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01):
  telegram-main-nested        main menu, nested explanations/examples, prices
                              & conditions from server config, personality
                              immediate-vs-vote grouping, image balance
  telegram-disabled-hidden    disabled products hidden, old buttons absent
  telegram-checkout-clarify   prompt, content confirm, intake clarification and
                              preview/public-confirmation cards
  telegram-expired-stale      terminal expired checkout card + stale callback
                              + fresh explicit start
  telegram-active-history     active services all categories, one deadline /
                              countdown from chat timezone, distinct cancel
                              buttons bound to obligations, cancel action,
                              purchases/history/status card, duplicate labels
  telegram-image-pack         generation package: no prompt field/request,
                              real pack order + invoice
  telegram-vote-active        open vote closes_at countdown + chat timezone
                              (home/active/purchases/status card)
  telegram-late-result        cancel during in-flight model result: late result
                              ignored, no card/order/reply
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
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")

from aiogram import Dispatcher  # noqa: E402
from aiogram.exceptions import TelegramBadRequest  # noqa: E402
from aiogram.types import (  # noqa: E402
    CallbackQuery, Chat, ChatMemberLeft, ChatMemberMember,
    ChatMemberUpdated, Message, Update, User,
)

from handlers import moderation_join  # noqa: E402
from handlers import shop as shop_handler  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services import moderation_restoration  # noqa: E402
from services import shop_moderation_effect as moderation_effect_mod  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services import shop_personality_effect as personality_effect_mod  # noqa: E402
from services import shop_task_effect as task_effect_mod  # noqa: E402
from services import shop_vote_conditions as conditions  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    RestrictionState,
    ViewerContext,
)
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_panel_store import SQLitePanelDraftStore  # noqa: E402
from services.shop_votes import (  # noqa: E402
    KIND_MODERATION,
    OPTION_YES,
    VOTE_CANCELLED,
    VOTE_EXECUTED,
    VOTE_FAILED,
    VOTE_OPEN,
    VOTE_REJECTED,
    VoteRecord,
)
from services.shop_orders import (  # noqa: E402
    ACTIVE_SESSION_CANCELLED_REASON,
    OrderStatus,
    PaymentRecord,
)
from services.permissions import Permissions  # noqa: E402
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    BOT_ID,
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    VirtualParticipant,
    build_stack as build_virtual_stack,
    latest_vote,
    moderation_target,
    publish_via_worker,
)
from tests.test_shop_panel import FakeMessage, pending_answer  # noqa: E402
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

EVIDENCE = Path(__file__).resolve().parents[1]
PNG = EVIDENCE / "png"
JSON_DIR = EVIDENCE / "json"
RAW = EVIDENCE / "raw"
CHECKS_DIR = EVIDENCE / "checks"
RUN_PACKAGE = RAW / "telegram-sim-runs"
TMP_ROOT = Path("/tmp/opencode/lp-combined-354-final-visual-accept-01/shop-lifecycle-runs")
for p in (PNG, JSON_DIR, RAW, CHECKS_DIR, RUN_PACKAGE, TMP_ROOT):
    p.mkdir(parents=True, exist_ok=True)

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
OWNER_ID = DEFAULT_OWNER
MEMBER_ID = DEFAULT_BUYER
FORBIDDEN = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "undefined", "NaN",
    "[object", "data-shop-", "sp:",
)
TECHNICAL_FORBIDDEN = (
    "product_key", "payment_state", "authorized_unpaid", "stars_paid",
    "zero_price", "order_id=", "user_id=", "chat_id=", "runtime",
    "null", "None", "true", "false",
)

CHECKS: list[dict] = []
CAPTURED: dict = {}
RENDERS: dict = {}
RUNS_META: list[dict] = []
TMP = Path(tempfile.mkdtemp(prefix="scl-tg-", dir=str(TMP_ROOT)))


def check(name: str, cond: bool, detail=None) -> bool:
    ok = bool(cond)
    CHECKS.append({"check": name, "ok": ok,
                   "detail": None if ok else detail})
    if not ok:
        print(f"FAIL {name}: {str(detail)[:600]}", flush=True)
    return ok


def plain(text: str) -> str:
    raw = re.sub(r"<[^>]+>", "", str(text or ""))
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def has_forbidden(text: str):
    value = str(text or "")
    # visible callback data lives in details blocks, not in plain message text
    for token in FORBIDDEN:
        if token in value:
            return token
    return None


def has_internal_status(text: str):
    value = str(text or "")
    for token in TECHNICAL_FORBIDDEN:
        if token in value:
            return token
    return None


def settings_for(*, vote_enabled: bool, free_all: bool = False,
                 avatar_enabled: bool = True) -> dict:
    p_price = 0 if free_all else 200
    t_price = 0 if free_all else 500
    mod1, mod2, mod3, mod4 = (0, 0, 0, 0) if free_all else (111, 555, 777, 3333)
    vote_price = 0 if free_all else 150
    av1, av2 = (0, 0) if free_all else (150, 350)
    img_price = 0 if free_all else 750
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": p_price // 10 if not free_all else 0},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": p_price},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": t_price,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.tiers": [
            {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": mod1},
            {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
             "price_xtr": mod2},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
             "price_xtr": mod3},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": mod4},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 0 if free_all else 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        "shop.products.personality_vote.enabled": bool(vote_enabled),
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": vote_price,
        "shop.products.avatar.enabled": bool(avatar_enabled),
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": av1},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": av2},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": img_price,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": img_price,
        "limits.image_free_per_user_per_chat_daily": 2,
        "shop.votes.poll_seconds": 600,
        "limits.chat_timezone": "Asia/Yekaterinburg",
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


class TaskPlannerStub:
    async def __call__(self, *, order, text):
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


class SwitchableIntentLLM:
    def __init__(self, payloads=None):
        self.payloads = list(payloads or [])
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if self.payloads:
            return self.payloads.pop(0)
        return json.dumps({
            "capability": "mute", "duration_seconds": 3600,
            "target_mention": "u5005", "needs_clarification": False,
        }, ensure_ascii=False)


class LiveEffectMap:
    def __init__(self, live=None):
        self.live = dict(live or {})
        self.calls = []

    async def session_live(self, order, **kwargs):
        return bool(self.live.get(str(order.order_id), False))

    async def cancel(self, order, *, actor_user_id=None, reason="",
                     actor_source=""):
        self.calls.append({"order_id": str(order.order_id),
                           "reason": reason,
                           "actor_source": actor_source})
        self.live[str(order.order_id)] = False
        return True


async def _noop_effect(order, *, grant_id, job_id, action_key):
    return f"effect:{order.order_id}"


class FakeChatParamsCache:
    """Isolated in-memory per-chat overrides boundary for timezone inherit test."""

    def __init__(self, roots=None):
        self._items = {}
        for chat_id, root in (roots or {}).items():
            self._items[int(chat_id)] = (0.0, dict(root))

    async def get_chat_params(self, chat_id):
        entry = self._items.get(int(chat_id))
        return dict(entry[1]) if entry else {}

    async def get_chat_params_full(self, chat_id):
        entry = self._items.get(int(chat_id))
        return (dict(entry[1]) if entry else {}, None)

    async def invalidate_chat(self, chat_id):
        self._items.pop(int(chat_id), None)


class TinyCache:
    is_initialized = True
    pg_available = True
    pg = None

    def __init__(self, values):
        self.values = dict(values)
        self._roles = {"admin": Permissions(wildcard=True),
                       "user": Permissions()}

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set_many(self, items, **_kwargs):
        for item in items:
            self.values[item[0]] = item[1]

    def get_role(self, telegram_id):
        return "admin" if int(telegram_id) == 1 else "user"

    def get_permissions(self, role_name):
        return self._roles.get(role_name, Permissions())

    def get_permissions_by_telegram_id(self, telegram_id):
        return self.get_permissions(self.get_role(telegram_id))

    def roles(self):
        return {"admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"}}


def _message(text: str, user_id: int, message_id: int, *, date=NOW):
    return Message(
        message_id=int(message_id), date=date,
        chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        text=text)


def _callback(data: str, user_id: int, message_id: int, *, date=NOW,
              chat_id=DEFAULT_CHAT):
    chat_type = "private" if int(chat_id) == int(user_id) else "supergroup"
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False, first_name="U"),
        chat_instance="scl-visual",
        data=data,
        message=Message(
            message_id=int(message_id), date=date,
            chat=Chat(id=int(chat_id), type=chat_type),
            from_user=User(id=int(user_id), is_bot=False, first_name="U"),
            text="panel"))


def _buttons(entry: dict | None) -> list:
    markup = getattr(entry.get("reply_markup") if entry else None,
                     "inline_keyboard", None) or []
    return [button for row in markup for button in row]


def _data(entry: dict | None) -> list[str]:
    return [str(getattr(button, "callback_data", "") or "")
            for button in _buttons(entry)]


def _labels(entry: dict | None) -> list[str]:
    return [str(getattr(button, "text", "") or "")
            for button in _buttons(entry)]


def _last_sent(stack) -> dict:
    assert stack.session.messages, "panel sent no message"
    return stack.session.messages[-1]


def _last_edit(stack) -> dict:
    assert stack.session.edited_messages, "panel edited no message"
    return stack.session.edited_messages[-1]


def _entry_with_button(stack, data: str) -> dict:
    for entry in reversed(list(stack.session.edited_messages)):
        if data in _data(entry):
            return dict(entry)
    for entry in reversed(list(stack.session.messages)):
        if data in _data(entry):
            return dict(entry)
    return dict(_last_sent(stack))


async def _press(run, dispatcher, stack, entry, data: str, user_id: int,
                 message_id: int, *, chat_id=DEFAULT_CHAT) -> None:
    button = next((item for item in _buttons(entry)
                   if str(getattr(item, "callback_data", "") or "") == data),
                  None)
    if button is None:
        raise AssertionError(f"button {data!r} not found in {_data(entry)}")
    target_message = entry.get("message_id") or message_id
    run.event("callback_pressed", source="virtual_participant",
              user_id=int(user_id), name=f"U{user_id}",
              button_text=button.text, callback_data=data,
              message_id=target_message)
    await dispatcher.feed_update(
        stack.bot,
        Update(update_id=int(message_id) + 50000,
               callback_query=_callback(data, user_id, target_message,
                                        date=stack.now, chat_id=chat_id)))


async def _send_command(dispatcher, stack, text: str, user_id: int,
                        message_id: int) -> None:
    await dispatcher.feed_update(
        stack.bot,
        Update(update_id=message_id,
               message=_message(text, user_id, message_id, date=stack.now)))


def order_summary(order) -> dict:
    quote = getattr(order, "quote", None)
    return {
        "order_id": getattr(order, "order_id", None),
        "product_key": (getattr(getattr(order, "product_key", None), "value", None)
                        or str(getattr(order, "product_key", ""))),
        "buyer_user_id": int(getattr(order, "buyer_user_id", 0) or 0),
        "status": (getattr(getattr(order, "status", None), "value", None)
                   or str(getattr(order, "status", ""))),
        "financial_state": (
            getattr(getattr(order, "financial_state", None), "value", None)
            or str(getattr(order, "financial_state", ""))),
        "list_price_xtr": getattr(quote, "list_price_xtr", None) if quote else None,
        "actual_price_xtr": getattr(quote, "actual_price_xtr", None) if quote else None,
        "authorization_source": (
            getattr(getattr(quote, "authorization_source", None), "value", None)
            if quote and getattr(quote, "authorization_source", None) else None),
        "failure_reason": getattr(order, "failure_reason", None),
    }


def _view_payload(entry: dict | None, *, source: str) -> dict:
    text = str((entry or {}).get("text") or "")
    return {
        "text": text,
        "plain": plain(text),
        "buttons": [{"text": str(getattr(b, "text", "") or ""),
                     "data": str(getattr(b, "callback_data", "") or ""),
                     "url": str(getattr(b, "url", "") or "")}
                    for b in _buttons(entry)],
        "button_labels": _labels(entry),
        "callback_data": _data(entry),
        "source": source,
        "message_id": (entry or {}).get("message_id"),
    }


def _prepare_panel_stack(stack, *, store, intake=None):
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
    panel_handler.setup_shop_panel(stack.service, store=store)
    dispatcher = Dispatcher()
    dispatcher.include_router(panel_handler.shop_panel_router)
    return dispatcher


async def _virtual_now(stack):
    return datetime.fromtimestamp(int(stack.clock["now"]), tz=timezone.utc)


def _make_clocked_store(stack, path):
    return SQLitePanelDraftStore(
        str(path),
        now_fn=lambda: datetime.fromtimestamp(int(stack.clock["now"]),
                                              tz=timezone.utc))


async def _base_stack(key: str, *, vote_enabled: bool, free_all: bool = False,
                      avatar_enabled: bool = True, clocked: bool = False,
                      values: dict | None = None, extra_people=None,
                      member_count: int | None = None):
    user_id = MEMBER_ID
    access = RoleAccess({
        OWNER_ID: {"is_global_admin": True, "global_admin_acl": True},
        MEMBER_ID: {},
    })
    people = [
        VirtualParticipant(OWNER_ID, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(MEMBER_ID, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Лёха",
                           username="u5005"),
        VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                           username="adminbot"),
    ]
    if extra_people:
        people.extend(list(extra_people))
    work = TMP / key
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    catalog = test_catalog(
        dict(values) if values is not None else settings_for(
            vote_enabled=vote_enabled, free_all=free_all,
            avatar_enabled=avatar_enabled),
        chat_id=DEFAULT_CHAT, overrides={}, migration_state="applied")
    members_map = {OWNER_ID: "member", MEMBER_ID: "member",
                   DEFAULT_TARGET: "member"}
    for item in (extra_people or ()):
        members_map[int(item.user_id)] = "member"
    stack = await build_virtual_stack(
        work, price=0, member_count=int(member_count or len(people)),
        members=members_map,
        catalog=catalog, access_port=access, now=NOW, participants=people,
        seed=1234)
    for product in (ProductKey.PERSONALITY, ProductKey.TASK,
                    ProductKey.AVATAR, ProductKey.IMAGE_GENERATION):
        stack.effects.register(product, _noop_effect)
    stack.service.context_provider._moderation_state_port = \
        FreshRestrictionPort()
    stack.service.set_task_planner(TaskPlannerStub())
    stack.service._image_credits_db = stack.db
    return stack, user_id, people, work


async def _start_run_run(key: str, stack, *, role: str,
                         extra_config: dict | None = None):
    cfg = {
        "mode": "deterministic",
        "surface": "telegram-shop-panel",
        "role": role,
        "owner_id": OWNER_ID,
        "member_id": MEMBER_ID,
        "chat_id": DEFAULT_CHAT,
        "note": "real Dispatcher/handlers/service/SQLite + virtual Telegram "
                "transport; external LLM/planner/effect boundaries frozen; "
                "local simulation, not official Telegram client",
    }
    cfg.update(extra_config or {})
    run = start_run(
        scenario=f"lp-combined-tg-shop-{key}", seed=1234, config=cfg,
        expected="SHOP-CHECKOUT-UX-LIFECYCLE-01 Telegram surfaces clarity "
                 "and truthful state/history/active/cancel",
        root=TMP_ROOT,
        version={"commit": "c14067c2da9160f0bd863d94dc60af9224dfd406",
                 "tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d"})
    run.attach_session(stack.session)
    stack.run_log = run
    return run


async def _finish_run(run, key: str, stack, surfaces: dict, *,
                      verdict: str | None = None):
    scenario_checks = [c for c in CHECKS
                       if c["check"].startswith(key + ".")]
    for item in scenario_checks:
        run.check(item["check"], expected=True,
                  actual=item["detail"] if not item["ok"] else True,
                  ok=item["ok"])
    v = verdict or ("PASS" if all(c["ok"] for c in scenario_checks)
                    else "FAIL")
    summary = run.finish(v, virtual_state=stack.session.export_state())
    CAPTURED[key] = surfaces
    RUNS_META.append({"key": key, "run_id": run.run_id,
                      "verdict": summary.get("verdict"),
                      "checks": summary.get("checks"),
                      "failed_checks": summary.get("failed_checks"),
                      "surfaces": list(surfaces.keys())})
    dest = RUN_PACKAGE / run.run_id
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("run.json", "summary.json", "events.jsonl",
                     "final_state.json", "timeline.md"):
        src = run.directory / filename
        if src.exists():
            shutil.copy2(src, dest / filename)
    model = load_view(run.run_id, root=TMP_ROOT)
    page_html = render_run(model, "http://127.0.0.1:8760")
    html_path = TMP / f"{key}-{run.run_id}.html"
    html_path.write_text(page_html, encoding="utf-8")
    await asyncio.to_thread(screenshot_render, key, run.run_id, html_path)
    return summary


def screenshot_render(key: str, run_id: str, html_path: Path) -> None:
    from playwright.sync_api import sync_playwright
    metrics = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium",
                                     headless=True, args=["--no-sandbox"])
        try:
            for width, height, label in (
                    (1280, 900, "desktop"), (360, 1024, "mobile360")):
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1, is_mobile=width < 500,
                    has_touch=width < 500)
                page = ctx.new_page()
                page.goto(html_path.as_uri(), wait_until="networkidle")
                page.wait_for_timeout(300)
                page.add_style_tag(content=(
                    "html,body,*{font-family:'DejaVu Sans',sans-serif "
                    "!important;} #replay{display:none !important;} "
                    ".wrap{padding-bottom:20px !important;}"))
                page.evaluate(r"""(() => {
                  const walker = document.createTreeWalker(
                    document.body, NodeFilter.SHOW_TEXT);
                  let node;
                  while ((node = walker.nextNode())) {
                    if (node.nodeValue && node.nodeValue.includes('⭐')) {
                      node.nodeValue = node.nodeValue.replace(/⭐️?/g, '★');
                    }
                  }
                })()""")
                out_path = PNG / f"telegram-{key}-{label}.png"
                page.screenshot(path=str(out_path), full_page=True)
                info = page.evaluate(r"""(() => {
                  const transcript = document.querySelector('#transcript');
                  const items = [...document.querySelectorAll(
                    '#transcript .item')];
                  const kbdRects = [...document.querySelectorAll(
                    '#transcript .kbd-btn')].map(el => {
                      const r = el.getBoundingClientRect();
                      return {text: (el.innerText||'').trim(),
                              left: Math.round(r.left),
                              right: Math.round(r.right)};
                    });
                  return {
                    innerWidth: window.innerWidth,
                    docOverflow: document.documentElement.scrollWidth
                      - window.innerWidth,
                    transcriptOverflow: transcript ?
                      transcript.scrollWidth - transcript.clientWidth : 0,
                    transcriptText: transcript ? (() => {
                      const clone = transcript.cloneNode(true);
                      clone.querySelectorAll('details.tech, details.msg-raw')
                        .forEach(e => e.remove());
                      return clone.innerText;
                    })() : '',
                    kbdOverflow: kbdRects.filter(r => r.left < -1
                      || r.right > window.innerWidth + 1),
                    kbdCount: kbdRects.length,
                    messageCount: items.length,
                    topBadge: (document.querySelector('.badge.sim')
                               || {}).innerText || '',
                  };
                })()""")
                metrics[label] = {
                    "screenshot": str(out_path.relative_to(EVIDENCE)),
                    "width": width, "height": height,
                    **info,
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
                ctx.close()
        finally:
            browser.close()
    RENDERS[key] = {"run_id": run_id, "html_path": str(html_path),
                    "metrics": metrics}


# ---------------------------------------------------------------------------
# Scenario 1: main menu + nested explanations/examples
# ---------------------------------------------------------------------------
async def scenario_main_nested():
    key = "telegram-main-nested"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({"limits.chat_timezone":
                                    "Asia/Yekaterinburg"}))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"vote_enabled": True})
    surfaces: dict = {}
    msg_id = 100
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        surfaces["home"] = _view_payload(
            home, source="Dispatcher /shop -> handlers.shop_panel.open_shop_panel")
        hv = surfaces["home"]
        check(f"{key}.home_intro",
              "Здесь можно временно изменить мой характер" in hv["plain"]
              and "Выбери услугу" in hv["plain"]
              and "уточню" in hv["plain"], hv["plain"][:600])
        check(f"{key}.home_buttons_exact",
              hv["button_labels"] == [
                  "🧠 Личность", "📋 Поручения", "⚖️ Модерация",
                  "👤 Аватар", "🎨 Генерации", "Мои покупки",
                  "История услуг", "Мои активные услуги", "Закрыть"],
              hv["button_labels"])
        check(f"{key}.home_no_old_buttons",
              all(x not in hv["button_labels"] for x in
                  ("Обновить", "Решение конфы", "Открыть витрину")),
              hv["button_labels"])
        check(f"{key}.home_no_tokens", has_forbidden(hv["plain"]) is None,
              has_forbidden(hv["plain"]))
        check(f"{key}.home_no_internal_status",
              has_internal_status(hv["plain"]) is None,
              has_internal_status(hv["plain"]))

        # personality grouping card: immediate vs vote distinction
        await _press(run, dispatcher, stack, home, "sp:per", user_id, msg_id)
        per_choice = dict(_last_edit(stack))
        surfaces["personality_choice"] = _view_payload(
            per_choice, source="sp:per -> personality_choice_view")
        pc = surfaces["personality_choice"]
        check(f"{key}.personality_choice_explanation",
              "Можешь временно изменить мой характер" in pc["plain"]
              and "Изменить сразу" in pc["plain"]
              and "Через голосование" in pc["plain"]
              and "участники чата решат" in pc["plain"],
              pc["plain"][:800])
        check(f"{key}.personality_choice_buttons",
              pc["button_labels"] == ["Изменить сразу", "Через голосование",
                                      "← Назад"],
              pc["button_labels"])
        check(f"{key}.personality_choice_no_tokens",
              has_forbidden(pc["plain"]) is None, has_forbidden(pc["plain"]))

        # product cards via real callback sp:p:<key>
        card_expect = {
            "task": {
                "must": [
                    "Можешь попросить меня выполнить разовое действие, "
                    "работать по расписанию или реагировать на события в чате.",
                    "Например:", "напомнить о встрече", "присылать подборку "
                    "по утрам", "выполнить цепочку действий с фотографией",
                    "Опиши задачу обычными словами",
                    "Как оформить:", "500 ⭐",
                ],
                "example_label": "500 ⭐",
            },
            "moderation": {
                "must": [
                    "Предложи действие в отношении участника",
                    "После оформления участники чата проголосуют",
                    "Например:", "замутить на час", "запретить отправлять медиа",
                    "Мут", "Бесплатно до 1 дня, далее по тарифам",
                    "Запрет медиа", "Бесплатно до 3 дней, далее по тарифам",
                    "Бан", "По тарифам", "Разбан", "321 ⭐",
                    "Решение:", "голосование идёт по таймеру",
                    "«За» больше", "Цена: от 111 ⭐",
                ],
            },
            "avatar": {
                "must": [
                    "Можешь на время сменить мне фотографию профиля",
                    "во всех чатах", "после окончания срока вернётся прежний "
                    "аватар", "Например:", "своя картинка на день",
                    "Выбери срок и пришли изображение",
                    "Область:", "изменение затронет все чаты",
                    "от 150", "150 ⭐", "350 ⭐",
                ],
            },
            "image_generation": {
                "must": [
                    "Здесь можно пополнять баланс генераций изображений",
                    "купленные генерации не сгорают",
                    "бесплатные доступны по действующему дневному лимиту",
                    "Например:", "пополнить баланс",
                    "Промпт здесь не нужен: выбери пакет",
                    "Пакет:", "5 генераций", "Цена:", "750 ⭐",
                    "Баланс:",
                ],
            },
        }
        for product_key, spec in card_expect.items():
            await _send_command(dispatcher, stack, "/shop", user_id,
                                msg_id + 10 + len(surfaces))
            home_x = dict(_last_sent(stack))
            data = f"sp:p:{product_key}"
            await _press(run, dispatcher, stack, home_x, data, user_id, msg_id)
            card_entry = dict(_last_edit(stack))
            surfaces[f"{product_key}_card"] = _view_payload(
                card_entry, source=f"sp:p:{product_key} -> product_view")
            card = surfaces[f"{product_key}_card"]
            for needle in spec["must"]:
                check(f"{key}.{product_key}.card_has_{needle[:16]}",
                      needle in card["plain"], card["plain"][:1400])
            check(f"{key}.{product_key}.card_no_tokens",
                  has_forbidden(card["plain"]) is None,
                  has_forbidden(card["plain"]))
            check(f"{key}.{product_key}.card_no_internal_status",
                  has_internal_status(card["plain"]) is None,
                  has_internal_status(card["plain"]))
            if product_key == "moderation":
                for disabled in ("Удаление новых сообщений",
                                 "Удаление одного сообщения",
                                 "Снятие запрета медиа"):
                    check(f"{key}.moderation.disabled_absent_{disabled[:8]}",
                          disabled not in card["plain"], disabled)
                check(f"{key}.moderation.vote_rules_present",
                      "при равенстве или отсутствии голосов" in card["plain"],
                      card["plain"][:1500])
        # generic wording check: explanation is not a huge instruction
        for surface_name in ("task_card", "moderation_card", "avatar_card",
                             "image_generation_card"):
            check(f"{key}.{surface_name}.not_huge",
                  len(surfaces[surface_name]["plain"]) < 1800,
                  len(surfaces[surface_name]["plain"]))
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 2: disabled products hidden / old buttons not returned
# ---------------------------------------------------------------------------
async def scenario_disabled_hidden():
    key = "telegram-disabled-hidden"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=False, avatar_enabled=False)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"vote_enabled": False, "avatar_enabled": False})
    surfaces: dict = {}
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, 100)
        home = dict(_last_sent(stack))
        surfaces["home"] = _view_payload(
            home, source="/shop with disabled vote and avatar")
        hv = surfaces["home"]
        check(f"{key}.avatar_hidden",
              all("Аватар" not in label for label in hv["button_labels"]),
              hv["button_labels"])
        check(f"{key}.vote_hidden",
              all("голосовани" not in label.lower()
                  for label in hv["button_labels"])
              and "sp:per" not in hv["callback_data"],
              {"labels": hv["button_labels"],
               "data": hv["callback_data"]})
        check(f"{key}.personality_immediate_direct",
              any(d == "sp:start:personality:0"
                  for d in hv["callback_data"]), hv["callback_data"])
        check(f"{key}.compact_buttons_preserved",
              hv["button_labels"] == [
                  "🧠 Личность", "📋 Поручения", "⚖️ Модерация",
                  "🎨 Генерации", "Мои покупки", "История услуг",
                  "Мои активные услуги", "Закрыть"],
              hv["button_labels"])
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 3: checkout prompt / content confirm / clarification / preview
# ---------------------------------------------------------------------------
async def scenario_checkout_clarify():
    key = "telegram-checkout-clarify"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=False)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    intent_llm = SwitchableIntentLLM([
        json.dumps({"capability": "mute", "duration_seconds": 0,
                    "target_ref": "reply", "target_mention": "его",
                    "needs_clarification": True,
                    "question": "На какой срок?"},
                   ensure_ascii=False),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_ref": "reply", "target_mention": "его",
                    "needs_clarification": False},
                   ensure_ascii=False),
    ])
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=intent_llm,
        now_fn=lambda: int(stack.clock["now"]), db=stack.db)
    dispatcher = _prepare_panel_stack(stack, store=store, intake=intake)
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"vote_enabled": False})
    surfaces: dict = {}
    msg_id = 200
    try:
        # personality: prompt -> content confirmation -> tariff/preview
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home, "sp:start:personality:0",
                     user_id, msg_id)
        prompt_entry = dict(_last_sent(stack))
        surfaces["personality_prompt"] = _view_payload(
            prompt_entry, source="start personality -> prompt_view")
        pp = surfaces["personality_prompt"]
        check(f"{key}.personality_prompt_expected_input",
              "Опиши" in pp["plain"]
              or "Напиши обычным сообщением" in pp["plain"]
              or "Опишите" in pp["plain"], pp["plain"][:600])
        check(f"{key}.personality_prompt_no_charge",
              "Пока ничего не запущено" in pp["plain"]
              and "Отмена" in pp["button_labels"], pp["plain"][:600])
        # answer with a real description
        answer = pending_answer("Строгий экскурсовод с сухим юмором",
                                bot=stack.bot, message_id=msg_id + 1)
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name=f"U{user_id}",
                  text="Строгий экскурсовод с сухим юмором")
        await panel_handler.shop_panel_pending_input(answer)
        confirm_entry = dict(_last_edit(stack))
        surfaces["personality_content_confirm"] = _view_payload(
            confirm_entry,
            source="pending description -> content_confirm_view")
        cc = surfaces["personality_content_confirm"]
        check(f"{key}.content_confirm_known_data",
              "Строгий экскурсовод с сухим юмором" in cc["plain"],
              cc["plain"])
        check(f"{key}.content_confirm_next_press_not_execute",
              "ещё не запускает услугу" in cc["plain"]
              and "окончательную стоимость" in cc["plain"], cc["plain"])
        check(f"{key}.content_confirm_buttons",
              cc["button_labels"] == ["Да", "Изменить", "Отмена"],
              cc["button_labels"])
        # press Да -> tariff/preview card with final price and back/cancel
        token = panel_handler._sessions.get(DEFAULT_CHAT, user_id).token
        yes_data = next((d for d in cc["callback_data"]
                         if d.startswith("sp:cc:")), None)
        check(f"{key}.content_confirm_yes_callback",
              bool(yes_data), cc["callback_data"])
        if yes_data:
            await _press(run, dispatcher, stack, confirm_entry, yes_data,
                         user_id, msg_id)
            duration_entry = dict(_last_edit(stack))
            surfaces["personality_duration_card"] = _view_payload(
                duration_entry,
                source="content_confirm -> duration_choice_view")
            dc = surfaces["personality_duration_card"]
            check(f"{key}.duration_card_asks_term",
                  "Выбери срок" in dc["plain"],
                  dc["plain"][:700])
            check(f"{key}.duration_card_back_cancel",
                  any("Назад" in x for x in dc["button_labels"])
                  and any("Отмена" in x for x in dc["button_labels"]),
                  dc["button_labels"])
            check(f"{key}.duration_card_no_tokens",
                  has_forbidden(dc["plain"]) is None,
                  has_forbidden(dc["plain"]))
            dur_data = next((d for d in dc["callback_data"]
                             if d.startswith("sp:nd:")
                             or d.startswith("sp:tw:")), None)
            check(f"{key}.duration_card_has_term_buttons",
                  bool(dur_data), dc["callback_data"])
            if dur_data:
                await _press(run, dispatcher, stack, duration_entry,
                             dur_data, user_id, msg_id)
                preview_p = dict(_last_edit(stack))
                surfaces["personality_preview"] = _view_payload(
                    preview_p,
                    source="duration selection -> preview_view")
                pv0 = surfaces["personality_preview"]
                check(f"{key}.personality_preview_final_cost",
                      "Стоимость:" in pv0["plain"]
                      and ("200 ⭐" in pv0["plain"]
                           or "20 ⭐" in pv0["plain"]),
                      pv0["plain"][:900])
                check(f"{key}.personality_preview_confirm_cancel",
                      any(("оплатить" in x.lower()
                           or "запустить" in x.lower())
                          for x in pv0["button_labels"])
                      and any(("Назад" in x or "Изменить" in x)
                              for x in pv0["button_labels"])
                      and any("Отмена" in x for x in pv0["button_labels"]),
                      pv0["button_labels"])
                check(f"{key}.personality_preview_no_tokens",
                      has_forbidden(pv0["plain"]) is None,
                      has_forbidden(pv0["plain"]))

        # moderation: prompt -> clarification -> real preview card
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id + 20)
        home2 = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home2, "sp:p:moderation",
                     user_id, msg_id + 20)
        mod_card = dict(_last_edit(stack))
        mod_start = next((d for d in _data(mod_card)
                          if d.startswith("sp:start:moderation:")), None)
        check(f"{key}.moderation_card_start_callback", bool(mod_start),
              _data(mod_card))
        await _press(run, dispatcher, stack, mod_card, mod_start,
                     user_id, msg_id + 20)
        mod_prompt = dict(_last_sent(stack))
        surfaces["moderation_prompt"] = _view_payload(
            mod_prompt, source="start moderation -> prompt_view")
        mp = surfaces["moderation_prompt"]
        check(f"{key}.moderation_prompt_hint",
              "участник" in mp["plain"].lower()
              or "действ" in mp["plain"].lower(), mp["plain"][:500])
        # answer the prompt by replying to the intended participant
        from types import SimpleNamespace
        target = FakeMessage("сообщение участника", user_id=DEFAULT_TARGET,
                             bot=stack.bot, message_id=msg_id + 21)
        target.from_user = SimpleNamespace(
            id=DEFAULT_TARGET, username="u5005", first_name="Лёха",
            last_name="", is_bot=False)
        answer2 = FakeMessage("Замутить его", bot=stack.bot,
                              message_id=msg_id + 22,
                              reply_to_message=target)
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name=f"U{user_id}",
                  text="Замутить его (reply to participant)")
        await panel_handler.shop_panel_pending_input(answer2)
        clarify_entry = dict(_last_edit(stack)) if stack.session.edited_messages \
            else dict(_last_sent(stack))
        surfaces["moderation_clarification"] = _view_payload(
            clarify_entry,
            source="moderation clarification from real intake")
        mc = surfaces["moderation_clarification"]
        check(f"{key}.moderation_clarification_question",
              "На какой срок" in mc["plain"]
              or "Какой у него ник" in mc["plain"]
              or "Выберите срок" in mc["plain"]
              or "проверить участника" in mc["plain"],
              mc["plain"][:700])
        check(f"{key}.moderation_clarification_expected_input",
              "Ответьте обычным сообщением" in mc["plain"]
              or "Пока ничего не списано" in mc["plain"]
              or "Выберите срок кнопкой" in mc["plain"],
              mc["plain"][:700])
        check(f"{key}.moderation_clarification_no_order",
              len(stack.shop_store.list_by_user(user_id)) == 0,
              len(stack.shop_store.list_by_user(user_id)))
        # next answer gives preview (second intent payload has duration)
        answer3 = pending_answer("на час", bot=stack.bot,
                                 message_id=msg_id + 23)
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name=f"U{user_id}",
                  text="на час")
        await panel_handler.shop_panel_pending_input(answer3)
        preview_entry = dict(_last_edit(stack)) if stack.session.edited_messages \
            else dict(_last_sent(stack))
        surfaces["moderation_preview"] = _view_payload(
            preview_entry, source="intake preview card")
        pv = surfaces["moderation_preview"]
        check(f"{key}.moderation_preview_conditions",
              "Предложение" in pv["plain"] or "Замутить" in pv["plain"]
              or "мут" in pv["plain"].lower(), pv["plain"][:900])
        check(f"{key}.moderation_preview_cost_and_vote",
              ("Стоимость" in pv["plain"] or "Бесплатно" in pv["plain"])
              and ("голосован" in pv["plain"].lower()
                   or "Начать голосование" in pv["button_labels"]
                   or "Оплатить" in " ".join(pv["button_labels"])),
              {"plain": pv["plain"][:1000],
               "buttons": pv["button_labels"]})
        check(f"{key}.moderation_preview_no_tokens",
              has_forbidden(pv["plain"]) is None, has_forbidden(pv["plain"]))
        check(f"{key}.moderation_preview_no_internal_status",
              has_internal_status(pv["plain"]) is None,
              has_internal_status(pv["plain"]))
        # public confirmation: no order created before explicit confirm
        check(f"{key}.moderation_preview_no_order_yet",
              len(stack.shop_store.list_by_user(user_id)) == 0,
              len(stack.shop_store.list_by_user(user_id)))
    except Exception as exc:
        run.error(f"scenario exception: {type(exc).__name__}: {exc}")
        raise
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 4: expired checkout terminal card + stale callbacks + fresh start
# ---------------------------------------------------------------------------
async def scenario_expired_stale():
    key = "telegram-expired-stale"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=False)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"vote_enabled": False})
    surfaces: dict = {}
    msg_id = 300
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home,
                     "sp:start:personality:0", user_id, msg_id)
        prompt_entry = dict(_last_sent(stack))
        session = panel_handler._sessions.get(DEFAULT_CHAT, user_id)
        assert session is not None
        old_token = session.token
        surfaces["open_checkout_card"] = _view_payload(
            prompt_entry, source="open checkout prompt_view")
        # advance virtual clock beyond the default 3-minute wait and run
        # the existing maintenance sweep
        stack.clock["now"] += 181
        stack.now = datetime.fromtimestamp(int(stack.clock["now"]),
                                           tz=timezone.utc)
        await panel_handler.sweep_shop_windows(now=stack.now)
        expired = store.by_token_any(old_token)
        check(f"{key}.expired_stage_terminal",
              expired is not None and expired.stage == "expired",
              getattr(expired, "stage", None))
        # Capture the rendered state of the old checkout surface (edited or
        # sent expired card) and any keyboard.
        edited = stack.session.edited_messages
        sent = stack.session.messages
        expired_entry = edited[-1] if edited else sent[-1]
        surfaces["expired_card"] = _view_payload(
            expired_entry,
            source="sweep_shop_windows -> terminal expired card")
        ec = surfaces["expired_card"]
        check(f"{key}.expired_card_explains_closed",
              "Оформление отменено" in ec["plain"]
              and "не было ответа" in ec["plain"]
              and "Ничего не списано" in ec["plain"]
              and "откройте /shop" in ec["plain"], ec["plain"][:700])
        check(f"{key}.expired_card_no_interactive_keyboard",
              ec["button_labels"] == [], ec["button_labels"])
        check(f"{key}.expired_card_no_stale_buttons",
              all(d == "" for d in ec["callback_data"]),
              ec["callback_data"])
        # stale callbacks must explain expired and never revive/create order
        stale_results = []
        for cb_data in (f"sp:c:{old_token}", f"sp:e:{old_token}",
                        f"sp:x:{old_token}", f"sp:r:{old_token}",
                        f"sp:cc:{old_token}", f"sp:nd:{old_token}:3600"):
            cb = _callback(cb_data, user_id, msg_id,
                           date=stack.now)
            # use real dispatcher for the stale callback
            run.event("callback_pressed", source="virtual_participant",
                      user_id=user_id, name=f"U{user_id}",
                      button_text="stale button", callback_data=cb_data,
                      message_id=msg_id)
            await dispatcher.feed_update(stack.bot, Update(
                update_id=int(msg_id) + 60000,
                callback_query=cb))
            ans = stack.session.callback_answers[-1] if \
                stack.session.callback_answers else {}
            stale_results.append({"data": cb_data, "answer": ans})
        surfaces["stale_callback_answers"] = stale_results
        joined_ans = " | ".join(
            str(item["answer"].get("text") or "")
            for item in stale_results)
        check(f"{key}.stale_callbacks_explain_expired",
              "Оформление отменено" in joined_ans
              or "устарел" in joined_ans.lower(), joined_ans)
        check(f"{key}.stale_callbacks_no_revival",
              store.by_token_any(old_token).stage == "expired"
              and stack.shop_store.list_by_user(user_id) == []
              and stack.bot.session and
              len(stack.service.orders.store.list_by_user(user_id)) == 0,
              {"stage": store.by_token_any(old_token).stage,
               "orders": len(stack.service.orders.store.list_by_user(user_id))})
        # explicit new start creates a fresh checkout (new token)
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id + 50)
        home2 = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home2,
                     "sp:start:personality:0", user_id, msg_id + 50)
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, user_id)
        surfaces["fresh_start_after_expiry"] = _view_payload(
            dict(_last_sent(stack)),
            source="explicit fresh start after terminal expiry")
        check(f"{key}.fresh_start_new_token",
              fresh is not None and fresh.token != old_token
              and fresh.stage == "awaiting_description",
              {"fresh_stage": getattr(fresh, "stage", None),
               "same_token": bool(fresh and fresh.token == old_token)})
        check(f"{key}.fresh_start_prompt_clean",
              "Опиши" in surfaces["fresh_start_after_expiry"]["plain"]
              or "Напиши" in surfaces["fresh_start_after_expiry"]["plain"],
              surfaces["fresh_start_after_expiry"]["plain"][:500])
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 5: active services / cancel buttons / history / timezone
# ---------------------------------------------------------------------------
async def _ensure_claim_schema(path: str):
    import sqlite3
    from services import shop_claims
    conn = sqlite3.connect(path)
    try:
        for statement in shop_claims.SHOP_CLAIMS_DDL:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()


async def scenario_active_history():
    key = "telegram-active-history"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True)
    await _ensure_claim_schema(stack.path)
    # External Telegram chat-directory boundary only: the virtual Telegram
    # sim returns the same title for every chat; override get_chat to model
    # two real chats with distinct human titles (still not product logic).
    other_chat_id = DEFAULT_CHAT - 1
    _orig_virtual_get_chat = stack.session._virtual_GetChat
    async def _titled_virtual_get_chat(bot, method):
        chat = await _orig_virtual_get_chat(bot, method)
        titles = {int(DEFAULT_CHAT): "Тестовая",
                  int(other_chat_id): "Семейный чат"}
        title = titles.get(int(method.chat_id),
                           getattr(chat, "title", "Тестовая"))
        try:
            return chat.model_copy(update={"title": title})
        except Exception:
            return Chat(id=int(method.chat_id), type="supergroup",
                        title=title)
    stack.session._virtual_GetChat = _titled_virtual_get_chat
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({"limits.chat_timezone":
                                    "Asia/Yekaterinburg"}))
    live = LiveEffectMap()
    personality_effect_mod.set_default_effect(live)
    task_effect_mod.set_default_effect(live)
    moderation_effect_mod.set_default_effect(live)
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"free_all": True,
                      "chat_timezone": "Asia/Yekaterinburg"})
    surfaces: dict = {}

    async def finalize(order, *, at=None):
        moment = at or stack.now
        if order.status is OrderStatus.AWAITING_PAYMENT:
            q = order.quote
            if int(q.actual_price_xtr or 0) == 0:
                order = stack.orders.authorize_free(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"seed-free-{order.order_id}",
                    now=moment)
        if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID):
            order = stack.orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"seed-exec-{order.order_id}", now=moment)
        if order.status is OrderStatus.EXECUTING:
            order = stack.orders.mark_delivered(
                order.order_id, expected_version=order.version,
                idempotency_key=f"seed-deliver-{order.order_id}",
                execution_ref=f"seed:{order.order_id}", now=moment)
        return order

    seeded = {}
    try:
        async def create_in_chat(chat_id, duration, text, *, at=None):
            moment = at or stack.now
            catalog_x = test_catalog(
                settings_for(vote_enabled=True, free_all=True),
                chat_id=chat_id, overrides={}, migration_state="applied")
            ctx = await stack.service._context_for_product(
                ProductKey.PERSONALITY, user_id=user_id, chat_id=chat_id,
                duration_seconds=duration,
                target={"chat_id": chat_id, "text": text})
            draft = stack.orders.create_draft(
                buyer_user_id=user_id, product_key=ProductKey.PERSONALITY,
                chat_id=chat_id, now=moment)
            quoted = stack.orders.freeze_quote(
                draft.order_id, context=ctx, expected_version=draft.version,
                idempotency_key=f"seed-quote-{draft.order_id}",
                duration_seconds=duration, catalog=catalog_x, now=moment)
            ck = stack.orders.begin_checkout(
                quoted.order_id, expected_version=quoted.version,
                idempotency_key=f"seed-checkout-{quoted.order_id}",
                now=moment)
            return await finalize(ck, at=moment)

        # History in the SAME chat: expired delivered, stopped, and replaced.
        old_moment = stack.now - __import__("datetime").timedelta(hours=3)
        expired = await create_in_chat(
            DEFAULT_CHAT, 3600, "Василиса Премудрая", at=old_moment)
        live.live[expired.order_id] = False
        seeded["expired"] = expired.order_id
        stopped_initial = await create_in_chat(
            DEFAULT_CHAT, 3600, "Робот-учитель")
        stopped = stack.orders.cancel_active_session(
            stopped_initial.order_id, expected_version=stopped_initial.version,
            idempotency_key=f"seed-stop-{stopped_initial.order_id}",
            reason=ACTIVE_SESSION_CANCELLED_REASON, now=stack.now)
        live.live[stopped.order_id] = False
        seeded["stopped"] = stopped.order_id
        old_replaced = await create_in_chat(
            DEFAULT_CHAT, 3600, "Старый сторож",
            at=stack.now - __import__("datetime").timedelta(hours=1))
        old_replaced = stack.orders.cancel_active_session(
            old_replaced.order_id, expected_version=old_replaced.version,
            idempotency_key=f"seed-release-{old_replaced.order_id}",
            reason="seed_displaced", now=stack.now)
        live.live[old_replaced.order_id] = False
        seeded["replaced_old"] = old_replaced.order_id

        # Two active personalities with identical detail and identical end
        # time in two different chats (duplicate label protection + scope).
        p1 = await create_in_chat(DEFAULT_CHAT, 86400, "Пират")
        p2 = await create_in_chat(other_chat_id, 86400, "Пират")
        seeded["p1"], seeded["p2"] = p1.order_id, p2.order_id
        seeded["replaced_new"] = p1.order_id
        from services import shop_auction
        stack.shop_store.insert_replacement(shop_auction.Replacement(
            replacement_id=f"seed-repl-{old_replaced.order_id}",
            resource_key=f"personality.core:chat:{DEFAULT_CHAT}",
            kind=shop_auction.KIND_REPLACE,
            new_order_id=p1.order_id, new_user_id=user_id,
            new_bid_xtr=0, replaced_order_id=old_replaced.order_id,
            replaced_user_id=user_id, replaced_bid_xtr=0,
            replaced_revision=1, state=shop_auction.STATE_SWAPPED,
            created_at=int(stack.now.timestamp()) - 60,
            updated_at=int(stack.now.timestamp()) - 60,
            reason="seed_test_replacement"))
        # active task with distinct detail (1 day term)
        task_order = await finalize((await stack.service.start_purchase(
            ProductKey.TASK, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=86400,
            target={"chat_id": DEFAULT_CHAT,
                    "text": "Отвечать Лёхе на латинском"},
            now=stack.now)).order)
        seeded["task"] = task_order.order_id
        # active avatar (global scope, 1 day term, description)
        avatar_order = await finalize((await stack.service.start_purchase(
            ProductKey.AVATAR, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=86400,
            target={"chat_id": DEFAULT_CHAT, "file_id": "photo-1",
                    "description": "Ночной город"},
            now=stack.now)).order)
        seeded["avatar"] = avatar_order.order_id
        # active moderation order (1 day term) via real service free quote
        mod_order = None
        try:
            mod_target = {
                "capability": "mute", "duration_seconds": 86400,
                "target_user_id": DEFAULT_TARGET, "target_username": "u5005",
                "target_label": "Лёха", "chat_id": DEFAULT_CHAT,
            }
            res = await stack.service.start_purchase(
                ProductKey.MODERATION, user_id=user_id, chat_id=DEFAULT_CHAT,
                duration_seconds=86400, target=mod_target, now=stack.now)
            mod_order = await finalize(res.order)
            seeded["moderation"] = mod_order.order_id
        except Exception as exc:
            run.error(f"moderation seed failed: {type(exc).__name__}: {exc}")

        live.live.update({
            p1.order_id: True, p2.order_id: True,
            task_order.order_id: True, avatar_order.order_id: False,
            expired.order_id: False, stopped.order_id: False,
            old_replaced.order_id: False,
        })
        if mod_order is not None:
            live.live[mod_order.order_id] = True

        # /shop main menu
        await _send_command(dispatcher, stack, "/shop", user_id, 400)
        home = dict(_last_sent(stack))
        surfaces["home_with_active"] = _view_payload(
            home, source="home_view with active services")
        hv = surfaces["home_with_active"]
        check(f"{key}.home_shows_active_section",
              "Сейчас активно" in hv["plain"], hv["plain"][:900])
        check(f"{key}.home_mentions_details",
              "Пират" in hv["plain"]
              and "Отвечать Лёхе на латинском" in hv["plain"]
              and "Ночной город" in hv["plain"], hv["plain"][:1200])
        home_active_part = hv["plain"].split("Недавно завершено")[0]
        check(f"{key}.home_hides_expired_stopped_replaced",
              "Василиса Премудрая" not in home_active_part
              and "Робот-учитель" not in home_active_part
              and "Старый сторож" not in home_active_part,
              home_active_part[:1500])
        check(f"{key}.home_shows_chat_scope",
              "чат: Тестовая" in home_active_part
              and "во всех чатах" in home_active_part
              and "Пират" in home_active_part,
              home_active_part[:1600])
        check(f"{key}.home_no_duplicate_dates",
              home_active_part.count("действует до 16.12 14:00") >= 2
              and " — до " not in home_active_part,
              home_active_part[:1600])
        # active services list in private DM
        await _press(run, dispatcher, stack, home, "sp:active",
                     user_id, 400)
        active_entry = dict(_last_sent(stack))
        surfaces["active_services"] = _view_payload(
            active_entry, source="sp:active -> active_view private card")
        av = surfaces["active_services"]
        check(f"{key}.active_has_all_categories",
              "Пират" in av["plain"]
              and "Отвечать Лёхе на латинском" in av["plain"]
              and "Ночной город" in av["plain"]
              and (mod_order is None or "Лёх" in av["plain"]),
              av["plain"][:2000])
        check(f"{key}.active_global_scope_shown",
              "во всех чатах" in av["plain"], av["plain"][:1600])
        surfaces["active_scope_observation"] = {
            "chat_scoped_lines_show_chat_title":
                ("Чат " in av["plain"] or "Чат:" in av["plain"]),
            "global_scope_shown": "во всех чатах" in av["plain"],
            "two_different_chats_same_detail":
                av["plain"].count("Пират") >= 2,
            "plain": av["plain"][:2200],
        }
        pirate_lines = [part for part in av["plain"].split("• ")
                        if "Пират" in part]
        check(f"{key}.active_two_pirate_lines_distinct_chats",
              len(pirate_lines) == 2
              and any("чат: Тестовая" in part for part in pirate_lines)
              and any("чат: Семейный чат" in part for part in pirate_lines),
              pirate_lines)
        check(f"{key}.active_chat_scope_titles",
              "чат: Тестовая" in av["plain"]
              and "чат: Семейный чат" in av["plain"],
              av["plain"][:2000])
        check(f"{key}.active_moderation_grammar",
              "мут — Лёха" in av["plain"]
              and "мут для Лёха" not in av["plain"],
              av["plain"][:2000])
        check(f"{key}.active_no_duplicate_dates",
              " — до " not in av["plain"]
              and all(
                  line.count("действует до") <= 1
                  and line.count("осталось") <= 1
                  for line in av["text"].split("\n")
                  if line.strip().startswith("• ")),
              av["plain"][:1800])
        check(f"{key}.active_one_deadline_per_line",
              av["text"].count("действует до") >= 4
              and av["text"].count("осталось") >= 4,
              av["plain"][:1600])
        check(f"{key}.active_timezone_is_chat_local",
              "14:00" in av["plain"] and "09:00" not in av["plain"],
              av["plain"][:1600])
        check(f"{key}.active_hides_expired_stopped_replaced",
              "Василиса Премудрая" not in av["plain"]
              and "Робот-учитель" not in av["plain"]
              and "Старый сторож" not in av["plain"],
              av["plain"][:1800])
        check(f"{key}.active_no_tokens",
              has_forbidden(av["plain"]) is None,
              has_forbidden(av["plain"]))
        check(f"{key}.active_no_internal_status",
              has_internal_status(av["plain"]) is None,
              has_internal_status(av["plain"]))
        labels = av["button_labels"]
        check(f"{key}.active_cancel_buttons_count",
              len(labels) >= 4, labels)
        check(f"{key}.active_cancel_buttons_distinct",
              len(labels) == len(set(labels)), labels)
        check(f"{key}.active_cancel_buttons_bound_by_detail",
              any("Пират" in x for x in labels)
              and any("латинском" in x or "Отвечать" in x for x in labels),
              labels)
        pirate_buttons = [x for x in labels if "Пират" in x]
        check(f"{key}.active_pirate_buttons_compact_distinct_chats",
              len(pirate_buttons) == 2
              and len(set(pirate_buttons)) == 2
              and len(pirate_buttons[0]) <= 64
              and len(pirate_buttons[1]) <= 64
              and any("Тестовая" in x for x in pirate_buttons)
              and any("Семейный чат" in x for x in pirate_buttons),
              pirate_buttons)
        check(f"{key}.active_moderation_button_has_detail_scope",
              any("мут" in x and "Лёха" in x and "Тестовая" in x
                  for x in labels), labels)
        # duplicate identical detail + same end time label check
        dup_labels = [x for x in labels if "Пират" in x]
        surfaces["active_duplicate_labels"] = dup_labels
        if len(dup_labels) >= 2:
            dup_issue = [x for x in dup_labels
                         if x.count("15.12") > 1 or x.count("17:00") > 1]
            surfaces["active_duplicate_label_issue"] = {
                "labels": dup_labels,
                "duplicated_date_labels": dup_issue,
            }
        # cancel the first Pirate obligation (specific order id in callback)
        p1_data = next((d for d in av["callback_data"]
                        if d == f"sp:oc:{seeded['p1']}"), None)
        check(f"{key}.active_cancel_callback_bound_to_order",
              bool(p1_data), av["callback_data"])
        if p1_data:
            await _press(run, dispatcher, stack, active_entry, p1_data,
                         user_id, 400, chat_id=user_id)
            cancel_ans = (stack.session.callback_answers[-1]
                          if stack.session.callback_answers else {})
            surfaces["cancel_answer"] = cancel_ans
            check(f"{key}.cancel_answer_stopped",
                  "остановлен" in str(cancel_ans.get("text") or "").lower(),
                  cancel_ans)
            check(f"{key}.cancel_called_external_effect_once",
                  any(c["order_id"] == seeded["p1"]
                      for c in live.calls), live.calls)
            p1_now = stack.orders.store.get(seeded["p1"])
            p2_now = stack.orders.store.get(seeded["p2"])
            check(f"{key}.cancel_only_selected_order",
                  p1_now.failure_reason == ACTIVE_SESSION_CANCELLED_REASON
                  and p2_now.failure_reason != ACTIVE_SESSION_CANCELLED_REASON,
                  {"p1": p1_now.failure_reason,
                   "p2": p2_now.failure_reason})
            # refreshed private active surface should no longer contain the
            # cancelled p1, still contain p2
            refreshed = stack.session.edited_messages[-1] if \
                stack.session.edited_messages else stack.session.messages[-1]
            surfaces["active_after_cancel"] = _view_payload(
                refreshed, source="active surface refresh after cancel")
            ac = surfaces["active_after_cancel"]
            check(f"{key}.active_refresh_removed_cancelled",
                  ac["plain"].count("Пират") <= 1
                  and f"sp:oc:{seeded['p1']}" not in ac["callback_data"],
                  ac["plain"][:1200])

        # purchases (Мои покупки) — check truthfulness & timezone
        await _press(run, dispatcher, stack, home, "sp:mine", user_id, 400)
        mine_entry = dict(_last_sent(stack))
        surfaces["purchases"] = _view_payload(
            mine_entry, source="sp:mine -> purchases_text private message")
        mp = surfaces["purchases"]
        purchase_parts = [part for part in mp["plain"].split("• ")
                          if part.strip()]
        def _purchase_part(needle: str) -> str:
            return next((part for part in purchase_parts if needle in part),
                        "")
        pirate_parts = [part for part in purchase_parts if "Пират" in part]
        check(f"{key}.purchases_truthful_statuses",
              "Действует до 16.12 14:00" in mp["plain"]
              and "Отменено" in mp["plain"]
              and "Заменена новой услугой" in mp["plain"]
              and "Выполнено" in mp["plain"], mp["plain"][:1800])
        check(f"{key}.purchases_timezone_chat_local",
              "14:00" in mp["plain"]
              and "09:00" not in mp["plain"]
              and "UTC" not in mp["plain"], mp["plain"][:1800])
        check(f"{key}.purchases_has_obligation_details",
              "Пират" in mp["plain"]
              and "Отвечать Лёхе на латинском" in mp["plain"]
              and "мут — Лёха" in mp["plain"]
              and "Ночной город" in mp["plain"]
              and "мут для Лёха" not in mp["plain"], mp["plain"][:2000])
        check(f"{key}.purchases_two_pirates_distinct_chats",
              len(pirate_parts) == 2
              and any("чат: Тестовая" in part for part in pirate_parts)
              and any("чат: Семейный чат" in part for part in pirate_parts)
              and all("Выполнено" not in part for part in pirate_parts),
              pirate_parts)
        check(f"{key}.purchases_active_rows_not_completed",
              all(
                  "Выполнено" not in _purchase_part(needle)
                  and "Действует до 16.12 14:00" in _purchase_part(needle)
                  for needle in ("Отвечать Лёхе", "мут — Лёха",
                                 "Ночной город")),
              {needle: _purchase_part(needle) for needle in (
                  "Отвечать Лёхе", "мут — Лёха", "Ночной город")})
        check(f"{key}.purchases_stopped_replaced_expired_truthful",
              "Отменено" in _purchase_part("Робот-учитель")
              and "Заменена новой услугой" in _purchase_part("Старый сторож")
              and "Выполнено" in _purchase_part("Василиса Премудрая")
              and "Действует" not in _purchase_part("Василиса Премудрая"),
              {needle: _purchase_part(needle) for needle in (
                  "Робот-учитель", "Старый сторож",
                  "Василиса Премудрая")})
        surfaces["purchases_detail_observation"] = {
            "shows_content_detail": any(
                x in mp["plain"] for x in ("Пират", "Ночной город",
                                            "латинском", "мут — Лёха")),
            "plain": mp["plain"],
        }
        check(f"{key}.purchases_no_tokens",
              has_forbidden(mp["plain"]) is None,
              has_forbidden(mp["plain"]))
        # status card via sp:st:<order_id> alert
        st_cb = _callback(f"sp:st:{seeded['p2']}", user_id, 400,
                          date=stack.now, chat_id=user_id)
        run.event("callback_pressed", source="virtual_participant",
                  user_id=user_id, name=f"U{user_id}",
                  button_text="status", callback_data=f"sp:st:{seeded['p2']}",
                  message_id=400)
        await dispatcher.feed_update(stack.bot, Update(
            update_id=70001, callback_query=st_cb))
        status_ans = stack.session.callback_answers[-1] if \
            stack.session.callback_answers else {}
        surfaces["order_status_answer"] = status_ans
        check(f"{key}.status_card_shows_active_state",
              "Действует до" in str(status_ans.get("text") or ""),
              status_ans)
        check(f"{key}.status_card_timezone_chat_local",
              "16.12 14:00" in str(status_ans.get("text") or "")
              and "09:00" not in str(status_ans.get("text") or "")
              and "UTC" not in str(status_ans.get("text") or ""),
              status_ans)
        st_cb_stopped = _callback(f"sp:st:{seeded['stopped']}", user_id, 400,
                                  date=stack.now, chat_id=user_id)
        await dispatcher.feed_update(stack.bot, Update(
            update_id=70002, callback_query=st_cb_stopped))
        stopped_ans = stack.session.callback_answers[-1] if \
            stack.session.callback_answers else {}
        surfaces["order_status_stopped_answer"] = stopped_ans
        check(f"{key}.status_card_stopped_is_truthful",
              "Отменено" in str(stopped_ans.get("text") or ""),
              stopped_ans)

        # history (История услуг)
        await _press(run, dispatcher, stack, home, "sp:hist", user_id, 400)
        hist_entry = dict(_last_edit(stack))
        surfaces["history"] = _view_payload(
            hist_entry, source="sp:hist -> history_view on main panel")
        hv2 = surfaces["history"]
        history_parts = [part for part in hv2["plain"].split("• ")
                         if part.strip()]
        def _history_part(needle: str) -> str:
            return next((part for part in history_parts if needle in part),
                        "")
        check(f"{key}.history_distinguishes_terminal_states",
              "Василиса Премудрая" in hv2["plain"]
              and "Робот-учитель" in hv2["plain"]
              and "Старый сторож" in hv2["plain"]
              and "Выполнено" in _history_part("Василиса Премудрая")
              and "Отменено" in _history_part("Робот-учитель")
              and "Заменена новой услугой" in _history_part("Старый сторож"),
              {needle: _history_part(needle) for needle in (
                  "Василиса Премудрая", "Робот-учитель",
                  "Старый сторож")})
        check(f"{key}.history_hides_still_active",
              "Новый капитан" not in hv2["plain"]
              and "Отвечать Лёхе на латинском" not in hv2["plain"]
              and "Ночной город" not in hv2["plain"]
              and "мут — Лёха" not in hv2["plain"],
              hv2["plain"][:1600])
        check(f"{key}.history_no_tokens",
              has_forbidden(hv2["plain"]) is None,
              has_forbidden(hv2["plain"]))
        # timezone consistency across active/purchases/status + explicit
        # UTC fallback only when no chat timezone is available.
        explicit_utc = panel._format_moment(
            datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc),
            chat_id=None)
        local_chat = panel._format_moment(
            datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc),
            chat_id=DEFAULT_CHAT)
        from dataclasses import replace as _replace_order
        _p2_loaded = stack.orders.store.get(seeded["p2"])
        unknown_order = _replace_order(
            _p2_loaded, chat_id=None, origin_chat_id=None)
        fallback_status = panel.status_text(
            unknown_order, now=stack.now, chat_id=None)
        fallback_purchases = panel.purchases_text(
            [unknown_order], chat_id=None, chat_labels={}, now=stack.now)
        surfaces["timezone_comparison"] = {
            "chat_timezone": "Asia/Yekaterinburg",
            "chat_timezone_source": "global limits.chat_timezone",
            "active_view_deadline_text": [
                line for line in av["plain"].split(" • ")
                if "действует до" in line.lower()],
            "purchases_text": mp["plain"],
            "order_status_card": status_ans.get("text"),
            "active_view_shows_local_14_00": "14:00" in av["plain"],
            "purchases_shows_local_14_00":
                "14:00" in mp["plain"] and "09:00" not in mp["plain"],
            "status_card_shows_local_14_00":
                "14:00" in str(status_ans.get("text") or ""),
            "explicit_utc_fallback_format": explicit_utc,
            "chat_local_format": local_chat,
            "utc_fallback_status_text": fallback_status,
            "utc_fallback_purchases_text": fallback_purchases,
        }
        check(f"{key}.timezone_surfaces_consistent_local",
              "16.12 14:00" in av["plain"]
              and "16.12 14:00" in mp["plain"]
              and "16.12 14:00" in str(status_ans.get("text") or "")
              and "09:00" not in mp["plain"]
              and "09:00" not in str(status_ans.get("text") or ""),
              surfaces["timezone_comparison"])
        check(f"{key}.explicit_utc_fallback_labelled",
              explicit_utc == "16.12 09:00 UTC"
              and local_chat == "16.12 14:00"
              and "09:00 UTC" in fallback_status
              and "09:00 UTC" in fallback_purchases,
              {"explicit": explicit_utc, "local": local_chat,
               "status": fallback_status,
               "purchases": fallback_purchases})
    except Exception as exc:
        run.error(f"scenario exception: {type(exc).__name__}: {exc}")
        raise
    finally:
        personality_effect_mod.set_default_effect(None)
        task_effect_mod.set_default_effect(None)
        moderation_effect_mod.set_default_effect(None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 6: generation package — no prompt field, real pack purchase
# ---------------------------------------------------------------------------
async def scenario_image_pack():
    key = "telegram-image-pack"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=False)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({"limits.chat_timezone":
                                    "Asia/Yekaterinburg"}))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"image_pack": True})
    surfaces: dict = {}
    msg_id = 650
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        surfaces["home"] = _view_payload(home, source="/shop -> home")
        await _press(run, dispatcher, stack, home, "sp:p:image_generation",
                     user_id, msg_id)
        card = dict(_last_edit(stack))
        surfaces["image_card"] = _view_payload(
            card, source="sp:p:image_generation -> product_view")
        cv = surfaces["image_card"]
        check(f"{key}.card_explains_no_prompt",
              "Промпт здесь не нужен: выбери пакет" in cv["plain"], cv["plain"])
        check(f"{key}.card_pack_5",
              "Пакет: 5 генераций" in cv["plain"], cv["plain"])
        check(f"{key}.card_price_750",
              "750 ⭐" in cv["plain"], cv["plain"])
        check(f"{key}.card_no_prompt_input",
              "Что нарисовать" not in cv["plain"]
              and "Пришлите изображение" not in cv["plain"]
              and "Опиши" not in cv["plain"], cv["plain"][:900])
        check(f"{key}.card_no_tokens",
              has_forbidden(cv["plain"]) is None, cv["plain"][:900])
        start_cb = next((d for d in cv["callback_data"]
                         if d.startswith("sp:start:image_generation:")), None)
        check(f"{key}.card_has_pack_cta", bool(start_cb),
              cv["callback_data"])
        if start_cb:
            await _press(run, dispatcher, stack, card, start_cb, user_id,
                         msg_id)
            preview = dict(_last_sent(stack))
            if not any("Пакет" in str(x.get("text") or "")
                       for x in [preview]):
                preview = dict(_last_edit(stack))
            surfaces["image_preview"] = _view_payload(
                preview, source="pack CTA -> preview_view")
            pv = surfaces["image_preview"]
            check(f"{key}.preview_pack_and_price",
                  "Пакет: 5 генераций" in pv["plain"]
                  and "Стоимость: 750 ⭐" in pv["plain"], pv["plain"][:900])
            check(f"{key}.preview_explains_balance",
                  "Купленные генерации добавляются к балансу и не сгорают."
                  in pv["plain"], pv["plain"][:900])
            check(f"{key}.preview_no_prompt_request",
                  "Что нарисовать" not in pv["plain"]
                  and "Пришлите изображение" not in pv["plain"]
                  and "промпт" not in pv["plain"].lower(),
                  pv["plain"][:900])
            check(f"{key}.preview_confirm_cta",
                  "Подтвердить и оплатить" in pv["button_labels"],
                  pv["button_labels"])
            check(f"{key}.preview_no_tokens",
                  has_forbidden(pv["plain"]) is None, pv["plain"][:900])
            confirm_cb = next((d for d in pv["callback_data"]
                               if d.startswith("sp:c:")), None)
            check(f"{key}.preview_has_confirm_callback", bool(confirm_cb),
                  pv["callback_data"])
            if confirm_cb:
                await _press(run, dispatcher, stack, preview, confirm_cb,
                             user_id, msg_id)
                result = dict(_last_edit(stack))
                if not any("sp:o:" in str(x) for x in _data(result)):
                    result = dict(_last_sent(stack))
                surfaces["image_result"] = _view_payload(
                    result, source="confirm -> order result")
                orders = stack.orders.store.list_by_user(user_id)
                order = orders[-1] if orders else None
                info = order_summary(order) if order else None
                check(f"{key}.order_created_awaiting_payment",
                      len(orders) == 1 and info is not None
                      and info["product_key"] == "image_generation"
                      and info["list_price_xtr"] == 750
                      and info["actual_price_xtr"] == 750
                      and info["status"] == "awaiting_payment",
                      info)
                check(f"{key}.invoice_750",
                      len(stack.session.invoices) == 1
                      and int(stack.session.invoices[0].get("amount") or 0)
                      == 750, stack.session.invoices)
                terms = dict(getattr(order.quote, "terms", {}) or {}) if order else {}
                check(f"{key}.quote_pack_5_no_prompt",
                      int(terms.get("pack_size") or 0) == 5
                      and not terms.get("target")
                      and not terms.get("resume_prompt")
                      and not terms.get("prompt"), terms)
                check(f"{key}.result_awaiting_payment_copy",
                      "Ожидаю оплату." in surfaces["image_result"]["plain"],
                      surfaces["image_result"]["plain"])
                check(f"{key}.no_prompt_request_in_transcript",
                      all("Что нарисовать" not in str(m.get("text") or "")
                          and "Пришлите изображение" not in str(m.get("text") or "")
                          for m in stack.session.messages),
                      [str(m.get("text") or "")[:120]
                       for m in stack.session.messages][-6:])
                check(f"{key}.result_no_tokens",
                      has_forbidden(surfaces["image_result"]["plain"]) is None,
                      surfaces["image_result"]["plain"])
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 7: open vote countdown uses real shop_votes.closes_at + timezone
# ---------------------------------------------------------------------------
async def scenario_vote_active():
    key = "telegram-vote-active"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    intent_llm = SwitchableIntentLLM([json.dumps({
        "capability": "media_restrict",
        "duration_seconds": 604800,
        "match_media": "photo,video",
        "target_ref": "reply",
        "needs_clarification": False,
    }, ensure_ascii=False)])
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=intent_llm,
        now_fn=lambda: int(stack.clock["now"]), db=stack.db)
    dispatcher = _prepare_panel_stack(stack, store=store, intake=intake)
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"vote_active": True,
                                             "free_all": True})
    surfaces: dict = {}
    msg_id = 700
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home, "sp:p:moderation",
                     user_id, msg_id)
        card = dict(_last_edit(stack))
        start = next((d for d in _data(card)
                      if d.startswith("sp:start:moderation:")), None)
        check(f"{key}.moderation_start_callback", bool(start), _data(card))
        await _press(run, dispatcher, stack, card, start, user_id, msg_id)
        prompt = dict(_last_sent(stack))
        surfaces["moderation_prompt"] = _view_payload(
            prompt, source="start moderation -> prompt_view")
        target = Message(
            message_id=77, date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=DEFAULT_TARGET, is_bot=False, first_name="Лёха",
                           username="u5005"),
            text="привет")
        reply_text = "запрети присылать фото и видео на неделю"
        reply_msg = Message(
            message_id=710, date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=user_id, is_bot=False, first_name="Покупатель",
                           username="buyer"),
            text=reply_text, reply_to_message=target)
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name="Покупатель",
                  message_id=710, text=reply_text, reply_to_message_id=77)
        await dispatcher.feed_update(stack.bot, Update(
            update_id=40710, message=reply_msg))
        fresh = panel_handler._sessions.get(DEFAULT_CHAT, user_id)
        check(f"{key}.preview_stage",
              fresh is not None and fresh.stage == "intake_preview",
              fresh.stage if fresh else None)
        preview = dict(_last_edit(stack))
        surfaces["preview"] = _view_payload(
            preview, source="real moderation reply -> intake preview")
        pv = surfaces["preview"]
        check(f"{key}.preview_subset_scope",
              "только фото и видео" in pv["plain"], pv["plain"][:900])
        check(f"{key}.preview_free_vote",
              "Бесплатно. Решает голосование." in pv["plain"]
              or "Решает голосование." in pv["plain"], pv["plain"][:900])
        check(f"{key}.preview_start_vote_cta",
              "Начать голосование" in pv["button_labels"],
              pv["button_labels"])
        confirm = next((d for d in pv["callback_data"]
                        if d.startswith("sp:ic:")), None)
        check(f"{key}.preview_confirm_callback", bool(confirm),
              pv["callback_data"])
        if confirm:
            await _press(run, dispatcher, stack, preview, confirm, user_id,
                         710)
            ans = (stack.session.callback_answers[-1]
                   if stack.session.callback_answers else {})
            surfaces["confirm_answer"] = ans
            check(f"{key}.confirm_starts_vote",
                  "Запускаю голосование." in str(ans.get("text") or ""),
                  ans)
            await publish_via_worker(stack)
            orders = stack.orders.store.list_by_user(user_id)
            check(f"{key}.moderation_order_created", len(orders) == 1,
                  len(orders))
            order = orders[-1] if orders else None
            votes_for_order = (stack.vote_store.list_for_order(order.order_id)
                               if order else [])
            vote = latest_vote(stack, order.order_id) if order else None
            order_quote_duration = int(
                getattr(getattr(order, "quote", None), "duration_seconds", 0)
                or 0)
            surfaces["vote_record"] = {
                "vote_id": getattr(vote, "vote_id", None),
                "order_id": getattr(vote, "order_id", None),
                "state": getattr(vote, "state", None),
                "created_at": getattr(vote, "created_at", None),
                "closes_at": getattr(vote, "closes_at", None),
                "poll_id": getattr(vote, "poll_id", None),
                "proposal_text": getattr(vote, "proposal_text", None),
                "order_quote_duration_seconds": order_quote_duration,
            }
            poll_seconds = (int(vote.closes_at) - int(vote.created_at)
                            if vote is not None else 0)
            check(f"{key}.real_vote_open_record",
                  vote is not None and len(votes_for_order) == 1
                  and vote.state == "open"
                  and poll_seconds == 3600
                  and order_quote_duration == 7 * 86400,
                  {**surfaces["vote_record"], "poll_seconds": poll_seconds})
            from zoneinfo import ZoneInfo
            close_dt = datetime.fromtimestamp(
                int(vote.closes_at), tz=timezone.utc)
            close_local = close_dt.astimezone(
                ZoneInfo("Asia/Yekaterinburg")).strftime("%d.%m %H:%M")
            left_label = panel._remaining_label(int(vote.closes_at), now=NOW)
            surfaces["expected_vote_deadline"] = {
                "poll_seconds": poll_seconds,
                "closes_at_utc": close_dt.isoformat(),
                "close_local_yekaterinburg": close_local,
                "left_label": left_label,
            }
            # /shop then active list: vote row closes at real closes_at
            await _send_command(dispatcher, stack, "/shop", user_id, 750)
            home2 = dict(_last_sent(stack))
            surfaces["home_with_vote"] = _view_payload(
                home2, source="/shop -> home with active vote")
            hv = surfaces["home_with_vote"]
            check(f"{key}.home_shows_open_vote_closes_at",
                  "идёт голосование" in hv["plain"]
                  and f"до {close_local}" in hv["plain"]
                  and f"осталось {left_label}" in hv["plain"]
                  and "чат: Тестовая" in hv["plain"],
                  hv["plain"][:1600])
            check(f"{key}.home_vote_countdown_not_role_ttl",
                  "22.12" not in hv["plain"]
                  and "7 дн" not in hv["plain"], hv["plain"][:1600])
            await _press(run, dispatcher, stack, home2, "sp:active",
                         user_id, 750)
            active = dict(_last_sent(stack))
            surfaces["active_services"] = _view_payload(
                active, source="sp:active -> active_view with open vote")
            av = surfaces["active_services"]
            check(f"{key}.active_shows_open_vote",
                  "Идёт голосование" in av["plain"]
                  and "запрет медиа" in av["plain"]
                  and "Лёха" in av["plain"],
                  av["plain"][:1600])
            # Record the private active-surface deadline fact for review.
            surfaces["active_vote_deadline_observation"] = {
                "row": av["plain"],
                "expected_closes_at_local": close_local,
                "expected_left": left_label,
                "uses_closes_at_local":
                    f"до {close_local}" in av["plain"],
                "shows_quote_ttl_22_12_14_00":
                    "до 22.12 14:00" in av["plain"],
            }
            check(f"{key}.active_vote_deadline_uses_closes_at",
                  f"до {close_local}" in av["plain"]
                  and f"осталось {left_label}" in av["plain"]
                  and "до 22.12 14:00" not in av["plain"],
                  surfaces["active_vote_deadline_observation"])
            check(f"{key}.active_vote_exact_t01_copy",
                  f"Идёт голосование · до {close_local} · осталось {left_label}"
                  in av["plain"],
                  av["plain"][:1600])
            check(f"{key}.active_vote_cancel_callback_bound",
                  f"sp:oc:{order.order_id}" in av["callback_data"]
                  and any("Отменить: Модерация" in label
                          and "чат: Тестовая" in label
                          for label in av["button_labels"]),
                  {"buttons": av["button_labels"],
                   "callbacks": av["callback_data"]})
            await _press(run, dispatcher, stack, home2, "sp:mine",
                         user_id, 750)
            mine = dict(_last_sent(stack))
            surfaces["purchases"] = _view_payload(
                mine, source="sp:mine -> purchases with open vote")
            mp = surfaces["purchases"]
            surfaces["purchases_vote_deadline_observation"] = {
                "plain": mp["plain"],
                "uses_closes_at_local":
                    f"до {close_local}" in mp["plain"],
                "shows_quote_ttl_22_12_14_00":
                    "до 22.12 14:00" in mp["plain"],
                "has_deadline": "до " in mp["plain"],
            }
            check(f"{key}.purchases_vote_truthful_open_status",
                  "Идёт голосование" in mp["plain"]
                  and "запрет медиа — Лёха" in mp["plain"],
                  mp["plain"][:1600])
            check(f"{key}.purchases_vote_no_quote_ttl",
                  "22.12" not in mp["plain"] and "7 дн" not in mp["plain"],
                  mp["plain"][:1600])
            # status card alert for the open vote order
            status_cb = f"sp:st:{order.order_id}"
            cb = _callback(status_cb, user_id, 750, date=stack.now,
                           chat_id=user_id)
            run.event("callback_pressed", source="virtual_participant",
                      user_id=user_id, name=f"U{user_id}",
                      button_text="status", callback_data=status_cb,
                      message_id=750)
            await dispatcher.feed_update(stack.bot, Update(
                update_id=40950, callback_query=cb))
            status_ans = (stack.session.callback_answers[-1]
                          if stack.session.callback_answers else {})
            surfaces["order_status_answer"] = status_ans
            st_text = str(status_ans.get("text") or "")
            check(f"{key}.status_card_vote_truthful",
                  "Идёт голосование" in st_text, status_ans)
            surfaces["status_card_vote_observation"] = {
                "text": st_text,
                "uses_closes_at_local": f"до {close_local}" in st_text,
                "shows_quote_ttl_22_12_14_00": "до 22.12 14:00" in st_text,
            }
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 8: late model result after cancellation is ignored (no card/order)
# ---------------------------------------------------------------------------
class _LateBlockingL1:
    def __init__(self, plan):
        self.plan = plan
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.l1_calls = 0
        self.steps = []

    async def generate(self, messages, *, step=None, **kwargs):
        self.steps.append(str(step))
        if step == "l1_planner":
            self.l1_calls += 1
            self.started.set()
            await self.release.wait()
            return json.dumps(self.plan, ensure_ascii=False)
        return "Обычный ответ Writer."


class _LateMarkerCache:
    def __init__(self):
        self.markers = {}

    async def get_update_marker(self, key, ttl_seconds=None):
        return self.markers.get(key)

    async def set_update_marker(self, key, value, ttl_seconds=None):
        self.markers[key] = value
        return True


def _late_plan(description: str) -> dict:
    return {
        "action": "reply", "reaction": None, "response_act": "answer",
        "extent": "auto", "tone": "inherit", "emotional_mirroring": "none",
        "structure": "chat", "delivery_hint": "plain",
        "tool_policy": "none", "capabilities_needed": [],
        "needs_clarification": False, "clarification_target": None,
        "confidence": 0.9,
        "request_kind": "managed_service", "service_id": "personality",
        "service_params": {"description": description, "duration_seconds": 0,
                           "relation": "continue"},
    }


async def scenario_late_result():
    key = "telegram-late-result"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=False)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    from handlers import direct_chat as direct_module
    from handlers.shop_service_cancel import execute_service_request
    from services.direct_chat_service import (
        DirectChatService, DirectChatThrottle,
    )
    from services.summary_aliases import AliasResolver
    from tests.support.virtual_semantic import EmptyMemorySeam

    panel_handler.shop_panel_router._parent_router = None
    votes_handler.shop_votes_router._parent_router = None
    direct_module.direct_chat_router._parent_router = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=None, lifecycle=stack.lifecycle)
    panel_handler.setup_shop_panel(stack.service, store=store)
    dispatcher = Dispatcher()
    dispatcher.include_router(direct_module.direct_chat_router)
    dispatcher.include_router(panel_handler.shop_panel_router)
    dispatcher.include_router(votes_handler.shop_votes_router)

    llm = _LateBlockingL1(_late_plan("Поздняя личность"))
    service = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username="adminbot",
        throttle=DirectChatThrottle(50, 0.0), tool_router=None,
        cache=_LateMarkerCache(),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    direct_module.setup_direct_chat(service, stack.bot.id, "adminbot")
    run = await _start_run_run(key, stack, role="member",
                               extra_config={"late_result": True})
    surfaces: dict = {}
    msg_id = 900
    try:
        home_msg = Message(
            message_id=msg_id, date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=user_id, is_bot=False,
                           first_name="Покупатель", username="buyer"),
            text="/shop@adminbot")
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name="Покупатель", message_id=msg_id,
                  text="/shop@adminbot")
        await dispatcher.feed_update(stack.bot, Update(
            update_id=40900, message=home_msg))
        home = dict(_last_sent(stack))
        surfaces["home"] = _view_payload(home, source="/shop@adminbot -> home")
        start = "sp:start:personality:0"
        check(f"{key}.home_has_personality_start",
              start in _data(home), _data(home))
        await _press(run, dispatcher, stack, home, start, user_id, msg_id)
        prompt = dict(_last_sent(stack))
        surfaces["prompt"] = _view_payload(
            prompt, source="start personality -> prompt_view")
        session = panel_handler._sessions.get(DEFAULT_CHAT, user_id)
        check(f"{key}.draft_open",
              session is not None and session.stage == "awaiting_description",
              session.stage if session else None)
        if session is None:
            raise AssertionError("personality draft not opened")
        token = session.token
        prompt_id = int(prompt.get("message_id") or msg_id)

        description = "Поздняя личность"
        desc_msg = Message(
            message_id=910, date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=user_id, is_bot=False,
                           first_name="Покупатель", username="buyer"),
            text=description)
        run.event("user_message", source="virtual_participant",
                  user_id=user_id, name="Покупатель", message_id=910,
                  text=description)
        feed_task = asyncio.create_task(dispatcher.feed_update(
            stack.bot, Update(update_id=40910, message=desc_msg)))
        await asyncio.wait_for(llm.started.wait(), timeout=10)
        check(f"{key}.model_call_inflight_before_cancel",
              panel_handler._sessions.by_token_any(token).stage
              == "awaiting_description",
              panel_handler._sessions.by_token_any(token).stage)
        # buyer cancels while the model result is still in flight
        await _press(run, dispatcher, stack, prompt, f"sp:x:{token}",
                     user_id, prompt_id)
        cancelled = store.by_token_any(token)
        check(f"{key}.cancelled_before_result",
              cancelled is not None and cancelled.stage == "cancelled",
              getattr(cancelled, "stage", None))
        messages_before_release = len(stack.session.messages)
        edited_before_release = len(stack.session.edited_messages)
        llm.release.set()
        await asyncio.wait_for(feed_task, timeout=10)
        after = store.by_token_any(token)
        surfaces["late_result_state"] = {
            "stage": getattr(after, "stage", None),
            "orders": len(stack.orders.store.list_by_user(user_id)),
            "invoices": len(stack.session.invoices),
            "l1_calls": llm.l1_calls,
            "steps": list(llm.steps),
            "messages_added_after_release":
                len(stack.session.messages) - messages_before_release,
            "edits_added_after_release":
                len(stack.session.edited_messages) - edited_before_release,
            "last_card_text": str(
                (stack.session.edited_messages[-1]
                 if stack.session.edited_messages
                 else stack.session.messages[-1]).get("text") or "")[:500],
        }
        check(f"{key}.late_result_ignored_keeps_cancelled",
              after is not None and after.stage == "cancelled",
              surfaces["late_result_state"])
        check(f"{key}.no_order_or_invoice_after_late_result",
              not stack.orders.store.list_by_user(user_id)
              and not stack.session.invoices,
              surfaces["late_result_state"])
        check(f"{key}.no_late_card_or_reply",
              len(stack.session.messages) == messages_before_release
              and len(stack.session.edited_messages) == edited_before_release,
              surfaces["late_result_state"])
        check(f"{key}.no_writer_reply_duplicate",
              "l2_writer" not in llm.steps, llm.steps)
        edited = stack.session.edited_messages[-1] if stack.session.edited_messages else stack.session.messages[-1]
        surfaces["cancelled_card"] = _view_payload(
            edited, source="cancel during model call -> terminal cancelled card")
        check(f"{key}.cancelled_card_copy",
              "Оформление отменено." in surfaces["cancelled_card"]["plain"]
              and surfaces["cancelled_card"]["button_labels"] == [],
              surfaces["cancelled_card"])
    finally:
        direct_module.setup_direct_chat(None, None, None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)




# ---------------------------------------------------------------------------
# Scenario 9: T-01 active surface refresh + delivered/timed/indefinite rows
# ---------------------------------------------------------------------------
async def scenario_t01_active_refresh():
    key = "telegram-t01-active-refresh"
    refresh_values = settings_for(vote_enabled=True, free_all=True)
    refresh_values["shop.products.personality.tiers"] = [
        {"tier_id": "p7", "name": "7 дней",
         "duration_seconds": 7 * 86400, "price_xtr": 0},
    ]
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True, values=refresh_values)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    from services import chat_params as chat_params_mod
    chat_cache = FakeChatParamsCache({
        DEFAULT_CHAT: {
            "overrides": {"limits.chat_timezone": "Europe/Moscow"},
            "gates": {}, "keys": {}, "perm_overrides": {}, "meta": {}, "v": 1,
        }
    })
    chat_params_mod.set_chat_params_cache(chat_cache)
    live = LiveEffectMap()
    personality_effect_mod.set_default_effect(live)
    task_effect_mod.set_default_effect(live)
    moderation_effect_mod.set_default_effect(live)
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"free_all": True, "t01_active_refresh": True,
                      "timezone_initial": "Europe/Moscow",
                      "timezone_inherited": "Asia/Yekaterinburg"})
    surfaces: dict = {}
    msg_id = 800

    async def finalize(order, *, deliver=True, tag="order"):
        if (order.status is OrderStatus.AWAITING_PAYMENT
                and order.quote is not None
                and int(order.quote.actual_price_xtr or 0) == 0):
            order = stack.orders.authorize_free(
                order.order_id, expected_version=order.version,
                idempotency_key=f"t01-free-{tag}-{order.order_id}", now=NOW)
        if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID):
            order = stack.orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"t01-exec-{tag}-{order.order_id}", now=NOW)
        if deliver and order.status is OrderStatus.EXECUTING:
            order = stack.orders.mark_delivered(
                order.order_id, expected_version=order.version,
                idempotency_key=f"t01-deliver-{tag}-{order.order_id}",
                execution_ref=f"directive:{order.order_id}", now=NOW)
        return order

    now_ts = int(NOW.timestamp())
    seeded = {}
    try:
        # Open media_restrict vote: quote TTL 7d, durable closes_at 1h.
        vote_target = {
            "chat_id": DEFAULT_CHAT, "capability": "media_restrict",
            "target_user_id": DEFAULT_TARGET, "target_username": "u5005",
            "target_label": "Лёха", "duration_seconds": 7 * 86400,
            "match_media": "photo,video",
            "proposal_text": "запретить присылать фото и видео на неделю",
        }
        vote_res = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=7 * 86400, target=vote_target, now=NOW)
        vote_order = await finalize(vote_res.order, deliver=False, tag="vote")
        vote_intent = {
            "capability": "media_restrict", "match_media": "photo,video",
            "duration_seconds": 7 * 86400, "target_user_id": DEFAULT_TARGET,
            "target_username": "u5005", "target_label": "Лёха",
            "proposal_text": "запретить присылать фото и видео на неделю",
        }
        vote_rec = VoteRecord(
            vote_id="t01-refresh-vote", kind=KIND_MODERATION,
            order_id=vote_order.order_id,
            grant_id=f"grant:{vote_order.order_id}",
            chat_id=DEFAULT_CHAT, scope_key=f"chat:{DEFAULT_CHAT}",
            buyer_user_id=user_id, revision=1, state=VOTE_OPEN,
            intent=vote_intent, question="Применить предложенное действие?",
            proposal_text="запретить присылать фото и видео на неделю",
            closes_at=now_ts + 3600, created_at=now_ts,
            updated_at=now_ts, opens_at=now_ts)
        assert stack.vote_store.create(vote_rec)
        seeded["vote"] = vote_order.order_id

        # Delivered live personality (role term 7d).
        per_res = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=7 * 86400,
            target={"chat_id": DEFAULT_CHAT, "text": "Пират"}, now=NOW)
        pirate = await finalize(per_res.order, tag="pirate")
        seeded["pirate"] = pirate.order_id

        # Delivered live timed task (1d).
        task_res = await stack.service.start_purchase(
            ProductKey.TASK, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=86400,
            target={"chat_id": DEFAULT_CHAT,
                    "text": "Отвечать Лёхе на латинском"}, now=NOW)
        timed_task = await finalize(task_res.order, tag="timed_task")
        seeded["timed_task"] = timed_task.order_id

        # Delivered live indefinite directive (ban forever).
        indef_res = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=None, indefinite=True,
            target={
                "chat_id": DEFAULT_CHAT, "capability": "ban",
                "target_user_id": DEFAULT_TARGET, "target_username": "u5005",
                "target_label": "Лёха", "indefinite": True,
                "proposal_text": "забанить навсегда",
            }, now=NOW)
        indef_order = await finalize(indef_res.order, tag="indef")
        seeded["indef"] = indef_order.order_id

        # Executing timed task (cancel path, not delivered/live).
        cancel_res = await stack.service.start_purchase(
            ProductKey.TASK, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=86400,
            target={"chat_id": DEFAULT_CHAT,
                    "text": "Разовое поручение к отмене"}, now=NOW)
        cancel_task = await finalize(cancel_res.order, deliver=False,
                                     tag="cancel_task")
        seeded["cancel_task"] = cancel_task.order_id

        live.live.update({
            pirate.order_id: True, timed_task.order_id: True,
            indef_order.order_id: True, cancel_task.order_id: False,
            vote_order.order_id: False,
        })
        surfaces["seeded_orders"] = {
            "vote": {"id": vote_order.order_id, "status": str(vote_order.status),
                     "quote_duration": int(
                         getattr(vote_order.quote, "duration_seconds", 0) or 0),
                     "closes_at": vote_rec.closes_at,
                     "created_at": vote_rec.created_at},
            "pirate": {"id": pirate.order_id, "status": str(pirate.status)},
            "timed_task": {"id": timed_task.order_id,
                           "status": str(timed_task.status)},
            "indef": {"id": indef_order.order_id,
                      "status": str(indef_order.status),
                      "indefinite": panel.order_indefinite(indef_order)},
            "cancel_task": {"id": cancel_task.order_id,
                            "status": str(cancel_task.status)},
        }
        check(f"{key}.orders_seeded_real",
              getattr(vote_order, "status", None) is OrderStatus.EXECUTING
              and getattr(pirate, "status", None) is OrderStatus.DELIVERED
              and getattr(timed_task, "status", None) is OrderStatus.DELIVERED
              and getattr(indef_order, "status", None) is OrderStatus.DELIVERED
              and panel.order_indefinite(indef_order)
              and getattr(cancel_task, "status", None) is OrderStatus.EXECUTING,
              surfaces["seeded_orders"])

        # Initial active view with chat override Europe/Moscow: closes_at
        # 10:00 UTC renders 13:00 (not global Yekaterinburg 15:00).
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home0 = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home0, "sp:active", user_id, msg_id)
        active0 = dict(_last_sent(stack))
        surfaces["active_initial_moscow"] = _view_payload(
            active0, source="sp:active initial with chat timezone override")
        a0 = surfaces["active_initial_moscow"]
        check(f"{key}.initial_vote_uses_override_moscow",
              "Идёт голосование" in a0["plain"]
              and "до 15.12 13:00" in a0["plain"]
              and "осталось 1 ч" in a0["plain"],
              a0["plain"][:2200])
        check(f"{key}.initial_vote_not_yet_global_yekaterinburg",
              "до 15.12 15:00" not in a0["plain"], a0["plain"][:2200])
        # Delivered/timed/indefinite rows and bound controls.
        pirate_line = next((line for line in a0["text"].splitlines()
                            if "Пират" in line), "")
        timed_line = next((line for line in a0["text"].splitlines()
                           if "Отвечать Лёхе на латинском" in line), "")
        indef_line = next((line for line in a0["text"].splitlines()
                           if "бан — Лёха" in line), "")
        cancel_line = next((line for line in a0["text"].splitlines()
                            if "Разовое поручение к отмене" in line), "")
        check(f"{key}.initial_delivered_directive_row_role_term",
              "действует до 22.12 12:00" in pirate_line
              and "осталось 7 дн" in pirate_line,
              pirate_line)
        check(f"{key}.initial_timed_directive_row_role_term",
              "действует до 16.12 12:00" in timed_line
              and "осталось 1 дн" in timed_line, timed_line)
        check(f"{key}.initial_indefinite_directive_row",
              "действует бессрочно" in indef_line
              and "22.12" not in indef_line, indef_line)
        check(f"{key}.initial_executing_order_row_and_control",
              "Выполняю поручение" in cancel_line
              and "до 16.12 12:00" in cancel_line,
              cancel_line)
        labels0 = a0["button_labels"]
        data0 = a0["callback_data"]
        check(f"{key}.initial_all_controls_bound_and_distinct",
              all(f"sp:oc:{seeded[name]}" in data0
                  for name in ("vote", "pirate", "timed_task", "indef",
                               "cancel_task"))
              and len([label for label in labels0 if label]) >= 5
              and len(labels0) == len(set(labels0))
              and all(len(label) <= 64 for label in labels0),
              {"labels": labels0, "callbacks": data0})
        check(f"{key}.initial_control_labels_semantic",
              any(label.startswith("Остановить: Личность — Пират")
                  for label in labels0)
              and any(label.startswith("Остановить: Поручение — Отвечать")
                      for label in labels0)
              and any(label.startswith("Остановить: Модерация — бан — Лёха")
                      for label in labels0)
              and any(label.startswith("Отменить: Поручение — Разовое")
                      for label in labels0)
              and any(label.startswith("Отменить: Модерация — запрет медиа")
                      for label in labels0),
              labels0)

        # Inherit change: remove per-chat timezone override; then stop the
        # delivered personality -> in-place refresh must use inherited global
        # Yekaterinburg (15:00) and keep vote closes_at.
        chat_cache._items[DEFAULT_CHAT] = (
            0.0, {"overrides": {}, "gates": {}, "keys": {},
                  "perm_overrides": {}, "meta": {}, "v": 1})
        sent_before = len(stack.session.messages)
        edited_before = len(stack.session.edited_messages)
        await _press(run, dispatcher, stack, active0,
                     f"sp:oc:{seeded['pirate']}", user_id, msg_id + 1,
                     chat_id=user_id)
        ans_stop = (stack.session.callback_answers[-1]
                    if stack.session.callback_answers else {})
        surfaces["stop_answer"] = ans_stop
        check(f"{key}.stop_personality_answer",
              "Действие остановлено." in str(ans_stop.get("text") or ""),
              ans_stop)
        check(f"{key}.stop_personality_no_new_private_message",
              len(stack.session.messages) == sent_before
              and len(stack.session.edited_messages) == edited_before + 1,
              {"messages": len(stack.session.messages),
               "sent_before": sent_before,
               "edits": len(stack.session.edited_messages)})
        refreshed1 = dict(stack.session.edited_messages[-1])
        surfaces["active_after_stop_inherit"] = _view_payload(
            refreshed1,
            source="stop personality + inherited timezone -> in-place refresh")
        a1 = surfaces["active_after_stop_inherit"]
        vote_line1 = next((line for line in a1["text"].splitlines()
                           if "запрет медиа" in line), "")
        check(f"{key}.refresh_inherit_vote_uses_global_yekaterinburg",
              "Идёт голосование" in vote_line1
              and "до 15.12 15:00" in vote_line1
              and "осталось 1 ч" in vote_line1
              and "22.12" not in vote_line1,
              vote_line1)
        check(f"{key}.refresh_removed_stopped_personality",
              "Пират" not in a1["plain"]
              and f"sp:oc:{seeded['pirate']}" not in a1["callback_data"],
              a1["plain"][:2200])
        check(f"{key}.refresh_keeps_timed_indefinite_and_controls",
              "Отвечать Лёхе на латинском" in a1["plain"]
              and "действует до 16.12 14:00" in a1["plain"]
              and "действует бессрочно" in a1["plain"]
              and all(f"sp:oc:{seeded[name]}" in a1["callback_data"]
                      for name in ("vote", "timed_task", "indef",
                                   "cancel_task")),
              {"text": a1["plain"][:1800], "callbacks": a1["callback_data"]})
        check(f"{key}.refresh_stop_recorded_once",
              sum(1 for c in live.calls
                  if c["order_id"] == seeded["pirate"]) == 1,
              live.calls)
        check(f"{key}.stop_order_cancelled_state_only_selected",
              stack.orders.store.get(seeded["pirate"]).failure_reason
              == ACTIVE_SESSION_CANCELLED_REASON
              and stack.orders.store.get(seeded["vote"]).status
              is OrderStatus.EXECUTING,
              {"pirate": stack.orders.store.get(
                  seeded["pirate"]).failure_reason,
               "vote_status": str(
                   stack.orders.store.get(seeded["vote"]).status)})

        # Cancel path: cancel the executing task; in-place refresh keeps
        # vote closes_at and delivered/timed/indefinite rows.
        sent_before2 = len(stack.session.messages)
        edited_before2 = len(stack.session.edited_messages)
        await _press(run, dispatcher, stack, refreshed1,
                     f"sp:oc:{seeded['cancel_task']}", user_id, msg_id + 2,
                     chat_id=user_id)
        ans_cancel = (stack.session.callback_answers[-1]
                      if stack.session.callback_answers else {})
        surfaces["cancel_answer"] = ans_cancel
        check(f"{key}.cancel_executing_task_answer",
              "Отменено." in str(ans_cancel.get("text") or ""),
              ans_cancel)
        check(f"{key}.cancel_no_new_private_message",
              len(stack.session.messages) == sent_before2
              and len(stack.session.edited_messages) == edited_before2 + 1,
              {"messages": len(stack.session.messages),
               "edits": len(stack.session.edited_messages)})
        refreshed2 = dict(stack.session.edited_messages[-1])
        surfaces["active_after_cancel"] = _view_payload(
            refreshed2, source="cancel executing task -> in-place refresh")
        a2 = surfaces["active_after_cancel"]
        vote_line2 = next((line for line in a2["text"].splitlines()
                           if "запрет медиа" in line), "")
        check(f"{key}.refresh_after_cancel_vote_still_closes_at",
              "до 15.12 15:00" in vote_line2
              and "осталось 1 ч" in vote_line2
              and "22.12" not in vote_line2
              and f"sp:oc:{seeded['vote']}" in a2["callback_data"],
              {"vote_line": vote_line2,
               "callbacks": a2["callback_data"]})
        check(f"{key}.refresh_removed_cancelled_task",
              "Разовое поручение к отмене" not in a2["plain"]
              and f"sp:oc:{seeded['cancel_task']}" not in a2["callback_data"]
              and "Отвечать Лёхе на латинском" in a2["plain"]
              and "действует бессрочно" in a2["plain"],
              a2["plain"][:2200])

        # Stop indefinite directive as well; refresh must preserve vote
        # closes_at and timed row.
        await _press(run, dispatcher, stack, refreshed2,
                     f"sp:oc:{seeded['indef']}", user_id, msg_id + 3,
                     chat_id=user_id)
        refreshed3 = dict(stack.session.edited_messages[-1])
        surfaces["active_after_stop_indefinite"] = _view_payload(
            refreshed3, source="stop indefinite directive -> in-place refresh")
        a3 = surfaces["active_after_stop_indefinite"]
        vote_line3 = next((line for line in a3["text"].splitlines()
                           if "запрет медиа" in line), "")
        check(f"{key}.refresh_after_stop_indefinite_vote_still_closes_at",
              "Идёт голосование" in vote_line3
              and "до 15.12 15:00" in vote_line3
              and "осталось 1 ч" in vote_line3
              and "22.12" not in vote_line3,
              vote_line3)
        check(f"{key}.refresh_remaining_rows_and_controls",
              "бан — Лёха" not in a3["plain"]
              and "Отвечать Лёхе на латинском" in a3["plain"]
              and "действует бессрочно" not in a3["plain"]
              and f"sp:oc:{seeded['vote']}" in a3["callback_data"]
              and f"sp:oc:{seeded['timed_task']}" in a3["callback_data"],
              {"text": a3["plain"][:1600],
               "callbacks": a3["callback_data"]})
    finally:
        personality_effect_mod.set_default_effect(None)
        task_effect_mod.set_default_effect(None)
        moderation_effect_mod.set_default_effect(None)
        chat_params_mod.set_chat_params_cache(None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


# ---------------------------------------------------------------------------
# Scenario 10: missing / unknown / zero / closed vote rows honest states
# ---------------------------------------------------------------------------
async def scenario_t01_edge_votes():
    key = "telegram-t01-edge-votes"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"free_all": True, "t01_edge_votes": True})
    surfaces: dict = {}
    msg_id = 900
    now_ts = int(NOW.timestamp())

    async def make_exec(order_id_seed, capability, target_label):
        target = {
            "chat_id": DEFAULT_CHAT, "capability": capability,
            "target_user_id": DEFAULT_TARGET,
            "target_username": f"u_{order_id_seed}",
            "target_label": target_label,
            "duration_seconds": 7 * 86400,
            "proposal_text": f"тест {order_id_seed}",
        }
        res = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=user_id, chat_id=DEFAULT_CHAT,
            duration_seconds=7 * 86400, target=target, now=NOW)
        order = res.order
        if (order.status is OrderStatus.AWAITING_PAYMENT
                and order.quote is not None
                and int(order.quote.actual_price_xtr or 0) == 0):
            order = stack.orders.authorize_free(
                order.order_id, expected_version=order.version,
                idempotency_key=f"edge-free-{order_id_seed}-{order.order_id}",
                now=NOW)
        if order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID):
            order = stack.orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"edge-exec-{order_id_seed}-{order.order_id}",
                now=NOW)
        return order, target

    def vote_rec(order, *, vote_id, state, closes_at, capability, target_label):
        return VoteRecord(
            vote_id=vote_id, kind=KIND_MODERATION,
            order_id=order.order_id, grant_id=f"grant:{order.order_id}",
            chat_id=DEFAULT_CHAT, scope_key=f"chat:{DEFAULT_CHAT}",
            buyer_user_id=user_id, revision=1, state=state,
            intent={"capability": capability,
                    "target_label": target_label,
                    "duration_seconds": 7 * 86400},
            question="Применить предложенное действие?",
            proposal_text=f"тест {target_label}",
            closes_at=closes_at, created_at=now_ts,
            updated_at=now_ts, opens_at=now_ts)

    try:
        # missing row
        o_missing, t_missing = await make_exec(
            "missing", "mute", "Без голоса")
        # unknown state row
        o_unknown, t_unknown = await make_exec(
            "unknown", "ban", "Неизвестный")
        stack.vote_store.create(vote_rec(
            o_unknown, vote_id="edge-unknown", state="mystery",
            closes_at=now_ts + 3600, capability="ban",
            target_label="Неизвестный"))
        # open row with zero closes_at
        o_zero, t_zero = await make_exec(
            "zero", "media_restrict", "Нулевой срок")
        stack.vote_store.create(vote_rec(
            o_zero, vote_id="edge-zero", state=VOTE_OPEN, closes_at=0,
            capability="media_restrict", target_label="Нулевой срок"))
        # closed rejected row
        o_rejected, t_rejected = await make_exec(
            "rejected", "ban", "Отклонённый")
        stack.vote_store.create(vote_rec(
            o_rejected, vote_id="edge-rejected", state=VOTE_REJECTED,
            closes_at=now_ts + 3600, capability="ban",
            target_label="Отклонённый"))
        # closed cancelled row
        o_cancelled, t_cancelled = await make_exec(
            "cancelled", "mute", "Отменённый")
        stack.vote_store.create(vote_rec(
            o_cancelled, vote_id="edge-cancelled", state=VOTE_CANCELLED,
            closes_at=now_ts + 3600, capability="mute",
            target_label="Отменённый"))
        # owner-confirmation open row (canonical status + real closes_at)
        o_owner, t_owner = await make_exec(
            "owner", "ban", "Решает владелец")
        r_owner = vote_rec(
            o_owner, vote_id="edge-owner", state=VOTE_OPEN,
            closes_at=now_ts + 3600, capability="ban",
            target_label="Решает владелец")
        r_owner = VoteRecord(**{**r_owner.__dict__,
            "intent": {"capability": "ban",
                       "target_label": "Решает владелец",
                       "decision_mode": "owner_confirmation"}})
        stack.vote_store.create(r_owner)

        seeded = {
            "missing": o_missing.order_id,
            "unknown": o_unknown.order_id,
            "zero": o_zero.order_id,
            "rejected": o_rejected.order_id,
            "cancelled": o_cancelled.order_id,
            "owner": o_owner.order_id,
        }
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home, "sp:active", user_id, msg_id)
        active_entry = dict(_last_sent(stack))
        surfaces["active_edge_votes"] = _view_payload(
            active_entry, source="sp:active with missing/unknown/zero/closed votes")
        av = surfaces["active_edge_votes"]
        plain_text = av["plain"]
        surfaces["order_ids"] = seeded

        def line_for(label):
            return next((line for line in av["text"].splitlines()
                         if label in line), "")

        missing_line = line_for("Без голоса")
        unknown_line = line_for("Неизвестный")
        zero_line = line_for("Нулевой срок")
        rejected_line = line_for("Отклонённый")
        cancelled_line = line_for("Отменённый")
        owner_line = line_for("Решает владелец")
        surfaces["edge_lines"] = {
            "missing": missing_line, "unknown": unknown_line,
            "zero": zero_line, "rejected": rejected_line,
            "cancelled": cancelled_line, "owner": owner_line,
        }
        for name, line in (("missing", missing_line),
                           ("unknown", unknown_line),
                           ("zero", zero_line)):
            check(f"{key}.{name}_vote_honest_no_false_done_or_ttl",
                  bool(line)
                  and "Идёт голосование" in line
                  and "до " not in line
                  and "осталось" not in line
                  and "15.12" not in line
                  and "22.12" not in line
                  and "Выполнено" not in line,
                  line)
        check(f"{key}.rejected_vote_honest_terminal",
              bool(rejected_line)
              and "Голосование отклонено" in rejected_line
              and "до " not in rejected_line
              and "осталось" not in rejected_line
              and "15.12" not in rejected_line
              and "22.12" not in rejected_line
              and "Выполнено" not in rejected_line,
              rejected_line)
        check(f"{key}.cancelled_vote_honest_terminal",
              bool(cancelled_line)
              and "Отменено" in cancelled_line
              and "до " not in cancelled_line
              and "осталось" not in cancelled_line
              and "15.12" not in cancelled_line
              and "22.12" not in cancelled_line
              and "Выполнено" not in cancelled_line,
              cancelled_line)
        check(f"{key}.owner_confirmation_vote_uses_closes_at",
              bool(owner_line)
              and "Ожидает подтверждения владельца" in owner_line
              and "до 15.12 15:00" in owner_line
              and "осталось 1 ч" in owner_line
              and "22.12" not in owner_line,
              owner_line)
        check(f"{key}.edge_rows_controls_bound",
              all(f"sp:oc:{seeded[name]}" in av["callback_data"]
                  for name in seeded),
              {"callbacks": av["callback_data"], "seeded": seeded})
        check(f"{key}.edge_no_forbidden_tokens",
              has_forbidden(plain_text) is None
              and has_internal_status(plain_text) is None,
              plain_text[:1600])
    finally:
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)




# ---------------------------------------------------------------------------
# Moderation durable hotfix user-facing scenarios (2.58.354)
# ---------------------------------------------------------------------------
def _install_moderation_ban_boundary(stack, mode: str = "reject") -> None:
    session = stack.session
    session.ban_mode = str(mode)
    original = session.make_request

    async def make_request(bot, method, timeout=None):
        if type(method).__name__ == "BanChatMember" \
                and getattr(session, "ban_mode", "apply") == "reject":
            raise TelegramBadRequest(
                method=None, message="Bad Request: USER_NOT_PARTICIPANT")
        return await original(bot, method, timeout=timeout)

    session.make_request = make_request


async def _open_moderation_vote(stack, uid: int, *, capability: str = "ban",
                                duration: int | None = None,
                                indefinite: bool = True):
    doc = conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=(None if indefinite else duration),
        cadence=1, target_scope="member",
        target_user_id=DEFAULT_TARGET,
        target_username=f"u{DEFAULT_TARGET}",
        target_label="Лёха",
        initiator_user_id=uid, revision=1,
        decision_mode="poll", poll_duration_seconds=600,
        indefinite=indefinite)
    target = moderation_target(
        duration_seconds=(0 if (indefinite or duration is None) else duration),
        capability=capability)
    target["indefinite"] = bool(indefinite)
    target["target_label"] = "Лёха"
    target["target_username"] = f"u{DEFAULT_TARGET}"
    if indefinite or duration is None:
        target.pop("duration_seconds", None)
    result = await stack.service.start_purchase(
        ProductKey.MODERATION, user_id=int(uid), chat_id=DEFAULT_CHAT,
        duration_seconds=(0 if indefinite else duration), target=target,
        vote_policy=doc, now=NOW)
    order = result.order
    await publish_via_worker(stack)
    vote = latest_vote(stack, order.order_id)
    return order, vote


async def _approve_moderation_vote(stack, vote, *, leave_target: bool = False):
    await stack.cast(vote.vote_id, 100, OPTION_YES)
    await stack.cast(vote.vote_id, 101, OPTION_YES)
    if leave_target:
        stack.session.set_member_status(DEFAULT_TARGET, "left")
    stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
    await stack.run_vote_worker()
    return stack.vote_store.get(vote.vote_id)


async def _moderation_directives(stack):
    rows = await md.list_directives(stack.db, states=(md.STATE_ACTIVE,))
    return [
        {"directive_id": row.directive_id, "state": str(row.state),
         "kind": str((row.targets or {}).get("kind") or ""),
         "order_id": row.order_id,
         "target_user_id": (row.targets or {}).get("target_user_id"),
         "indefinite": bool(row.indefinite),
         "expires_at": row.expires_at}
        for row in rows
    ]


async def _make_legacy_failed_cancelled(stack, order, vote, *,
                                         stale_text: str):
    stale = await stack.bot.send_message(chat_id=DEFAULT_CHAT,
                                         text=stale_text)
    result = {
        "approved": True, "yes": 2, "no": 0, "eligible": 2, "valid": 2,
        "recorded": 2, "period_recorded": 2,
        "tally_source": "durable_period_ballots",
        "public_result": {
            "state": "sent", "message_id": int(stale.message_id),
            "sent_at": int(stack.clock["now"]),
        },
    }
    assert stack.vote_store.transition(
        vote.vote_id, expected=(vote.state,), state=VOTE_FAILED,
        result=result, failure_reason="target:target_not_member")
    stack.vote_store.record_event(
        vote.vote_id, "execution_failed", actor="system",
        detail="target:target_not_member")
    current = stack.shop_store.get(order.order_id)
    stack.orders.cancel(
        current.order_id, expected_version=current.version,
        idempotency_key=f"moderation-cancel:{current.order_id}",
        reason="moderation_target_unavailable")
    return int(stale.message_id)


def _message_rows(stack) -> list[dict]:
    return [
        {"message_id": m.get("message_id"), "chat_id": m.get("chat_id"),
         "text": str(m.get("text") or ""),
         "plain": plain(m.get("text") or ""),
         "reply_to_message_id": m.get("reply_to_message_id")}
        for m in stack.session.messages
    ]


def _clarification_messages(stack) -> list[dict]:
    return [
        row for row in _message_rows(stack)
        if "Уточнение по голосованию" in row["plain"]
    ]


def _edits_for_message(stack, message_id: int) -> list[dict]:
    return [
        {"message_id": e.get("message_id"),
         "text": str(e.get("text") or ""),
         "plain": plain(e.get("text") or "")}
        for e in stack.session.edited_messages
        if int(e.get("message_id") or 0) == int(message_id)
    ]


async def scenario_moderation_deferred():
    key = "moderation-deferred"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True,
        extra_people=[
            VirtualParticipant(100, "member", first_name="U100",
                               username="u100"),
            VirtualParticipant(101, "member", first_name="U101",
                               username="u101"),
        ], member_count=6)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    moderation_effect_mod.set_default_effect(
        moderation_effect_mod.build_moderation_effect(lifecycle=stack.lifecycle))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"moderation_hotfix_deferred": True})
    surfaces: dict = {}
    try:
        _install_moderation_ban_boundary(stack, "reject")
        order, vote = await _open_moderation_vote(stack, user_id)
        fresh = await _approve_moderation_vote(
            stack, vote, leave_target=True)
        fresh_order = stack.shop_store.get(order.order_id)
        directives = await _moderation_directives(stack)
        deferred = [d for d in directives
                    if d["kind"] == "moderation_deferred"]
        messages = _message_rows(stack)
        result_messages = [m for m in messages
                           if "Голосование прошло" in m["plain"]
                           or "применится" in m["plain"]]
        surfaces["after_deferred_approval"] = {
            "order": order_summary(fresh_order),
            "vote": {"vote_id": vote.vote_id, "state": str(fresh.state),
                     "effect_state": (fresh.result or {}).get("effect_state"),
                     "effect_ref": fresh.execution_ref,
                     "deferred_directive_id": (fresh.result or {}).get(
                         "deferred_directive_id")},
            "directives": directives,
            "messages": messages,
            "result_messages": result_messages,
            "banned": list(stack.session.banned),
            "clarifications": _clarification_messages(stack),
        }
        check(f"{key}.vote_executed_deferred_real",
              fresh is not None and fresh.state == VOTE_EXECUTED
              and (fresh.result or {}).get("effect_state") == "deferred"
              and str(fresh.execution_ref or "").startswith("deferred:"),
              surfaces["after_deferred_approval"]["vote"])
        check(f"{key}.order_delivered_pending_enforcement",
              fresh_order is not None
              and fresh_order.status is OrderStatus.DELIVERED
              and fresh_order.failure_reason is None,
              order_summary(fresh_order) if fresh_order else None)
        check(f"{key}.durable_deferred_obligation_active",
              len(deferred) == 1
              and deferred[0]["order_id"] == order.order_id
              and deferred[0]["indefinite"] is True,
              deferred)
        check(f"{key}.no_false_ban_applied",
              list(stack.session.banned) == []
              and stack.session._state_for(DEFAULT_TARGET).status == "left",
              {"banned": stack.session.banned,
               "target_status": stack.session._state_for(DEFAULT_TARGET).status})
        check(f"{key}.one_truthful_deferred_result_message",
              len(result_messages) == 1
              and "применится сразу после его возвращения" in
              result_messages[0]["plain"]
              and "ожидает применения" not in result_messages[0]["plain"],
              result_messages)
        check(f"{key}.no_duplicate_result_or_clarification_before_restore",
              len(result_messages) == 1
              and len(_clarification_messages(stack)) == 0,
              {"result": len(result_messages),
               "clarifications": len(_clarification_messages(stack))})
        check(f"{key}.result_no_tokens",
              has_forbidden(result_messages[0]["plain"]) is None
              and has_internal_status(result_messages[0]["plain"]) is None,
              result_messages[0]["plain"][:800] if result_messages else "")

        # User-visible active services: deferred obligation present + control.
        msg_id = 760
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        surfaces["home_after_deferred"] = _view_payload(
            home, source="/shop after deferred absent-target approval")
        h = surfaces["home_after_deferred"]
        check(f"{key}.home_shows_active_deferred_service",
              "Сейчас активно" in h["plain"]
              and "Модерация" in h["plain"]
              and "бан — Лёха" in h["plain"]
              and "Сейчас нет активных услуг" not in h["plain"],
              h["plain"][:1600])
        await _press(run, dispatcher, stack, home, "sp:active", user_id,
                     msg_id)
        active = dict(_last_sent(stack))
        surfaces["active_after_deferred"] = _view_payload(
            active, source="sp:active after deferred approval")
        av = surfaces["active_after_deferred"]
        row = next((line for line in av["plain"].split("• ")
                    if "бан — Лёха" in line), "")
        surfaces["deferred_active_row"] = row
        check(f"{key}.active_shows_deferred_obligation",
              "Модерация" in row and "бан — Лёха" in row
              and "Выполнено" not in row and "Отменено" not in row,
              row)
        check(f"{key}.active_control_bound_to_order",
              f"sp:oc:{order.order_id}" in av["callback_data"]
              and any(label.startswith("Остановить: Модерация — бан — Лёха")
                      for label in av["button_labels"]),
              {"labels": av["button_labels"],
               "callbacks": av["callback_data"]})
        check(f"{key}.active_no_tokens",
              has_forbidden(av["plain"]) is None
              and has_internal_status(av["plain"]) is None,
              av["plain"][:1200])

        # Stop control cancels the deferred obligation in place.
        messages_before_stop = len(stack.session.messages)
        await _press(run, dispatcher, stack, active,
                     f"sp:oc:{order.order_id}", user_id, msg_id + 1,
                     chat_id=user_id)
        ans = (stack.session.callback_answers[-1]
               if stack.session.callback_answers else {})
        surfaces["stop_answer"] = ans
        surfaces["active_after_stop"] = _view_payload(
            stack.session.edited_messages[-1]
            if stack.session.edited_messages else _last_sent(stack),
            source="stop deferred obligation -> in-place refresh")
        as_top = surfaces["active_after_stop"]
        after_order = stack.shop_store.get(order.order_id)
        after_dirs = await _moderation_directives(stack)
        surfaces["after_stop"] = {
            "order": order_summary(after_order),
            "directives_active": after_dirs,
            "messages_after": _message_rows(stack)[messages_before_stop:],
            "clarifications": _clarification_messages(stack),
        }
        check(f"{key}.stop_toast_one_truthful",
              "Действие остановлено." in str(ans.get("text") or ""),
              ans)
        check(f"{key}.stop_marks_order_cancelled_session",
              after_order.failure_reason == ACTIVE_SESSION_CANCELLED_REASON,
              order_summary(after_order))
        check(f"{key}.stop_cancels_deferred_directive",
              not [d for d in after_dirs
                   if d["kind"] == "moderation_deferred"],
              after_dirs)
        check(f"{key}.active_refresh_empty_after_stop_no_duplicate_msg",
              "Активных услуг пока нет" in as_top["plain"]
              and len(stack.session.messages) == messages_before_stop,
              {"text": as_top["plain"][:500],
               "new_messages": len(stack.session.messages) - messages_before_stop})
        check(f"{key}.stop_no_duplicate_clarification",
              len(_clarification_messages(stack)) == 0,
              _clarification_messages(stack))
    finally:
        moderation_effect_mod.set_default_effect(None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


async def scenario_moderation_restore_applied():
    key = "moderation-restore-applied"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True,
        extra_people=[
            VirtualParticipant(100, "member", first_name="U100",
                               username="u100"),
            VirtualParticipant(101, "member", first_name="U101",
                               username="u101"),
        ], member_count=6)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    moderation_effect_mod.set_default_effect(
        moderation_effect_mod.build_moderation_effect(lifecycle=stack.lifecycle))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"moderation_hotfix_restore_applied": True})
    surfaces: dict = {}
    try:
        order, vote = await _open_moderation_vote(stack, user_id)
        await stack.cast(vote.vote_id, 100, OPTION_YES)
        await stack.cast(vote.vote_id, 101, OPTION_YES)
        stale_id = await _make_legacy_failed_cancelled(
            stack, order, vote,
            stale_text="Голосование прошло. Действие ожидает применения.")
        stack.session.set_member_status(DEFAULT_TARGET, "kicked")
        surfaces["before_restore"] = {
            "order": order_summary(stack.shop_store.get(order.order_id)),
            "vote_state": str(stack.vote_store.get(vote.vote_id).state),
            "stale_message": next((m for m in _message_rows(stack)
                                   if m["message_id"] == stale_id), None),
        }
        # Cancelled/failed state is truthful and not "waiting execution".
        msg_id = 780
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home0 = dict(_last_sent(stack))
        surfaces["home_cancelled"] = _view_payload(
            home0, source="/shop in legacy failed/cancelled state")
        check(f"{key}.cancelled_home_truthful",
              "Отменено" in surfaces["home_cancelled"]["plain"]
              and "Сейчас нет активных услуг" in surfaces["home_cancelled"]["plain"]
              and "ожидает применения" not in surfaces["home_cancelled"]["plain"],
              surfaces["home_cancelled"]["plain"][:1200])
        await _press(run, dispatcher, stack, home0, "sp:active", user_id,
                     msg_id)
        empty_ans = (stack.session.callback_answers[-1]
                     if stack.session.callback_answers else {})
        surfaces["active_cancelled_answer"] = empty_ans
        check(f"{key}.cancelled_active_empty",
              "Активных действий пока нет" in str(empty_ans.get("text") or ""),
              empty_ans)
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id + 10)
        home1 = dict(_last_sent(stack))
        await _press(run, dispatcher, stack, home1, "sp:mine", user_id,
                     msg_id + 10)
        mine0 = dict(_last_sent(stack))
        surfaces["purchases_cancelled"] = _view_payload(
            mine0, source="sp:mine in legacy failed/cancelled state")
        check(f"{key}.cancelled_purchases_truthful",
              "Отменено" in surfaces["purchases_cancelled"]["plain"]
              and "ожидает применения" not in surfaces["purchases_cancelled"]["plain"]
              and "Ожидает выполнения" not in surfaces["purchases_cancelled"]["plain"],
              surfaces["purchases_cancelled"]["plain"][:1200])
        # status card
        st_cb = _callback(f"sp:st:{order.order_id}", user_id, msg_id + 10,
                          date=stack.now, chat_id=user_id)
        run.event("callback_pressed", source="virtual_participant",
                  user_id=user_id, name=f"U{user_id}", button_text="status",
                  callback_data=f"sp:st:{order.order_id}",
                  message_id=msg_id + 10)
        await dispatcher.feed_update(stack.bot, Update(
            update_id=78001, callback_query=st_cb))
        cancel_status = (stack.session.callback_answers[-1]
                         if stack.session.callback_answers else {})
        surfaces["status_cancelled"] = cancel_status
        check(f"{key}.cancelled_status_truthful",
              "Отменено" in str(cancel_status.get("text") or "")
              and "ожидает применения" not in str(cancel_status.get("text") or ""),
              cancel_status)

        # Restore already-applied ban: edit stale result in place + ONE
        # clarification, no second ban/order/vote/charge.
        orders_before = len(stack.shop_store.list_all(limit=500))
        run.event("moderation_restoration_started",
                  source="admin_restore", order_id=order.order_id,
                  stale_public_result_message_id=stale_id)
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        fresh_vote = stack.vote_store.get(vote.vote_id)
        fresh_order = stack.shop_store.get(order.order_id)
        dirs = await _moderation_directives(stack)
        clar = _clarification_messages(stack)
        edits = [
            {"message_id": e.get("message_id"),
             "text": str(e.get("text") or ""),
             "plain": plain(e.get("text") or "")}
            for e in stack.session.edited_messages
        ]
        edited_stale = next((e for e in edits
                             if e["message_id"] == stale_id), None)
        result_like = [m for m in _message_rows(stack)
                       if "Голосование прошло" in m["plain"]]
        surfaces["restored_applied"] = {
            "result": restored.as_dict(),
            "vote": {"state": str(fresh_vote.state),
                     "effect_state": (fresh_vote.result or {}).get("effect_state"),
                     "restoration": (fresh_vote.result or {}).get("restoration"),
                     "clarification_marker": (fresh_vote.result or {}).get(
                         "restoration_clarification")},
            "order": order_summary(fresh_order),
            "directives_active": dirs,
            "messages": _message_rows(stack),
            "clarification_messages": clar,
            "edited_messages": edits,
            "edited_stale_result": edited_stale,
            "banned": list(stack.session.banned),
            "orders_count": len(stack.shop_store.list_all(limit=500)),
            "orders_before": orders_before,
        }
        check(f"{key}.restored_applied_real",
              restored.ok and restored.changed and restored.applied
              and not restored.deferred
              and restored.reason == "restored_applied"
              and fresh_vote.state == VOTE_EXECUTED
              and (fresh_vote.result or {}).get("effect_state") == "applied"
              and fresh_order.status is OrderStatus.DELIVERED
              and fresh_order.failure_reason is None,
              surfaces["restored_applied"])
        check(f"{key}.no_second_ban_or_new_order",
              list(stack.session.banned) == []
              and len(stack.shop_store.list_all(limit=500)) == orders_before,
              {"banned": stack.session.banned,
               "orders_now": len(stack.shop_store.list_all(limit=500))})
        check(f"{key}.stale_pending_message_edited_in_place_truthful",
              edited_stale is not None
              and "Действие выполнено" in edited_stale["plain"]
              and "ожидает применения" not in edited_stale["plain"]
              and len(result_like) == 1,
              {"edited": edited_stale,
               "result_like": result_like})
        check(f"{key}.restored_result_no_stale_waiting",
              all("ожидает применения" not in m["plain"]
                  for m in _message_rows(stack)),
              [m["plain"][:300] for m in _message_rows(stack)])
        check(f"{key}.exactly_one_truthful_clarification",
              len(clar) == 1
              and "заблокирован" in clar[0]["plain"].lower()
              and "активную проверку" in clar[0]["plain"].lower()
              and "ожида" not in clar[0]["plain"].lower(),
              clar)
        check(f"{key}.guard_and_active_obligation_truthful",
              any(d["kind"] == "moderation_deferred"
                  and d["order_id"] == order.order_id for d in dirs),
              dirs)
        check(f"{key}.clarification_no_tokens",
              len(clar) == 1
              and has_forbidden(clar[0]["plain"]) is None
              and has_internal_status(clar[0]["plain"]) is None,
              clar[0]["plain"][:600] if clar else "")

        # Idempotent repeat: no new message/edit/effect.
        messages_before = [m["message_id"] for m in _message_rows(stack)]
        edits_before = len(stack.session.edited_messages)
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id,
            now=int(stack.clock["now"]) + 5)
        surfaces["repeat_restore"] = {
            "result": again.as_dict(),
            "messages_after": [m["message_id"] for m in _message_rows(stack)],
            "clarifications": _clarification_messages(stack),
            "banned": list(stack.session.banned),
            "edits_delta": len(stack.session.edited_messages) - edits_before,
        }
        check(f"{key}.repeat_idempotent_no_duplicate",
              again.ok and again.reason == "already_restored"
              and again.changed is False
              and [m["message_id"] for m in _message_rows(stack)]
              == messages_before
              and len(_clarification_messages(stack)) == 1
              and len(stack.session.edited_messages) == edits_before
              and list(stack.session.banned) == [],
              surfaces["repeat_restore"])

        # User-facing active services after restore: present + control bound.
        await _send_command(dispatcher, stack, "/shop", user_id,
                            msg_id + 20)
        home2 = _entry_with_button(stack, "sp:active")
        surfaces["home_restored"] = _view_payload(
            home2, source="/shop after restored applied ban")
        await _press(run, dispatcher, stack, home2, "sp:active", user_id,
                     msg_id + 20)
        active2 = dict(_last_sent(stack))
        surfaces["active_restored"] = _view_payload(
            active2, source="sp:active after restored applied ban")
        av2 = surfaces["active_restored"]
        row2 = next((line for line in av2["plain"].split("• ")
                     if "бан — Лёха" in line), "")
        surfaces["restored_active_row"] = row2
        check(f"{key}.active_after_restore_present_and_bound",
              "Модерация" in row2 and "бан — Лёха" in row2
              and f"sp:oc:{order.order_id}" in av2["callback_data"]
              and "Отменено" not in row2 and "Выполнено" not in row2,
              {"row": row2, "callbacks": av2["callback_data"]})
    finally:
        moderation_effect_mod.set_default_effect(None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


async def scenario_moderation_restore_deferred():
    key = "moderation-restore-deferred"
    stack, user_id, people, work = await _base_stack(
        key, vote_enabled=True, free_all=True,
        extra_people=[
            VirtualParticipant(100, "member", first_name="U100",
                               username="u100"),
            VirtualParticipant(101, "member", first_name="U101",
                               username="u101"),
        ], member_count=6)
    store = _make_clocked_store(stack, work / "panel.db")
    panel_handler._now = lambda: datetime.fromtimestamp(
        int(stack.clock["now"]), tz=timezone.utc)
    hot.set_config_cache(TinyCache({
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "shop.votes.poll_seconds": 600,
    }))
    moderation_effect_mod.set_default_effect(
        moderation_effect_mod.build_moderation_effect(lifecycle=stack.lifecycle))
    dispatcher = _prepare_panel_stack(stack, store=store)
    run = await _start_run_run(
        key, stack, role="member",
        extra_config={"moderation_hotfix_restore_deferred": True})
    surfaces: dict = {}
    try:
        _install_moderation_ban_boundary(stack, "reject")
        order, vote = await _open_moderation_vote(stack, user_id)
        await stack.cast(vote.vote_id, 100, OPTION_YES)
        await stack.cast(vote.vote_id, 101, OPTION_YES)
        stale_id = await _make_legacy_failed_cancelled(
            stack, order, vote,
            stale_text="Голосование прошло. Действие ожидает применения.")
        stack.session.set_member_status(DEFAULT_TARGET, "left")
        surfaces["before_restore"] = {
            "order": order_summary(stack.shop_store.get(order.order_id)),
            "vote_state": str(stack.vote_store.get(vote.vote_id).state),
            "stale_message": next((m for m in _message_rows(stack)
                                   if m["message_id"] == stale_id), None),
        }
        restored = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id, now=int(stack.clock["now"]))
        fresh_vote = stack.vote_store.get(vote.vote_id)
        fresh_order = stack.shop_store.get(order.order_id)
        dirs = await _moderation_directives(stack)
        clar = _clarification_messages(stack)
        stale_after = next((m for m in _message_rows(stack)
                            if m["message_id"] == stale_id), None)
        edits_restore = _edits_for_message(stack, stale_id)
        marker_restore = (fresh_vote.result or {}).get("public_result") or {}
        surfaces["restored_deferred"] = {
            "result": restored.as_dict(),
            "vote": {"state": str(fresh_vote.state),
                     "effect_state": (fresh_vote.result or {}).get("effect_state"),
                     "deferred_directive_id": (fresh_vote.result or {}).get(
                         "deferred_directive_id"),
                     "clarification_marker": (fresh_vote.result or {}).get(
                         "restoration_clarification"),
                     "public_result_marker": marker_restore},
            "order": order_summary(fresh_order),
            "directives_active": dirs,
            "messages": _message_rows(stack),
            "clarification_messages": clar,
            "stale_message_after": stale_after,
            "stale_message_edits": edits_restore,
            "banned": list(stack.session.banned),
        }
        check(f"{key}.restored_deferred_real",
              restored.ok and restored.changed and restored.deferred
              and not restored.applied
              and restored.reason == "restored_deferred"
              and fresh_vote.state == VOTE_EXECUTED
              and (fresh_vote.result or {}).get("effect_state") == "deferred"
              and fresh_order.status is OrderStatus.DELIVERED
              and fresh_order.failure_reason is None,
              surfaces["restored_deferred"])
        check(f"{key}.deferred_directive_active_and_cancellable",
              any(d["kind"] == "moderation_deferred"
                  and d["order_id"] == order.order_id for d in dirs)
              and list(stack.session.banned) == [],
              {"directives": dirs, "banned": stack.session.banned})
        check(f"{key}.exactly_one_truthful_deferred_clarification",
              len(clar) == 1
              and "Участник сейчас отсутствует" in clar[0]["plain"]
              and "применится сразу после его возвращения" in clar[0]["plain"]
              and "ожида" not in clar[0]["plain"].lower(),
              clar)
        # Contract checks (M-01): restoring a failed/cancelled row to deferred
        # must edit the already-sent stale pending result in place to the
        # truthful absent-target statement, exactly once.
        check(f"{key}.stale_pending_result_not_left_waiting",
              stale_after is not None
              and "ожидает применения" not in stale_after["plain"]
              and ("применится" in stale_after["plain"]
                   or "отсутствует" in stale_after["plain"]),
              {"stale_message_after": stale_after,
               "messages": [m["plain"][:300]
                            for m in _message_rows(stack)]})
        check(f"{key}.stale_pending_result_edited_in_place_to_deferred",
              len(edits_restore) == 1
              and int(edits_restore[0]["message_id"]) == int(stale_id)
              and "ожидает применения" not in edits_restore[0]["plain"]
              and "применится" in edits_restore[0]["plain"]
              and "отсутствует" in edits_restore[0]["plain"]
              and str(marker_restore.get("state") or "") == "sent"
              and int(marker_restore.get("message_id") or 0) == int(stale_id)
              and str(marker_restore.get("presented_effect_state") or "")
              == "deferred",
              {"edits": edits_restore, "marker": marker_restore})

        # Repeat idempotent: no duplicate clarification/message.
        messages_before = [m["message_id"] for m in _message_rows(stack)]
        edits_before_repeat = len(_edits_for_message(stack, stale_id))
        again = await moderation_restoration.restore_approved_moderation_order(
            stack.lifecycle, order.order_id,
            now=int(stack.clock["now"]) + 2)
        surfaces["repeat_restore"] = {
            "result": again.as_dict(),
            "messages_after": [m["message_id"] for m in _message_rows(stack)],
            "clarifications": _clarification_messages(stack),
            "stale_edits": len(_edits_for_message(stack, stale_id)),
        }
        check(f"{key}.repeat_idempotent_one_clarification",
              again.ok and again.reason == "already_restored"
              and again.changed is False
              and len(_clarification_messages(stack)) == 1
              and [m["message_id"] for m in _message_rows(stack)]
              == messages_before
              and len(_edits_for_message(stack, stale_id))
              == edits_before_repeat,
              surfaces["repeat_restore"])

        # Target returns: real join handler applies the deferred ban once.
        stack.session.ban_mode = "apply"
        stack.session.set_member_status(DEFAULT_TARGET, "member")
        moderation_join.setup_moderation_join(stack.db, stack.bot)
        event = ChatMemberUpdated(
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=DEFAULT_TARGET, is_bot=False, first_name="Лёха"),
            date=datetime.fromtimestamp(int(stack.clock["now"]) + 5,
                                        tz=timezone.utc),
            old_chat_member=ChatMemberLeft(
                user=User(id=DEFAULT_TARGET, is_bot=False, first_name="Лёха")),
            new_chat_member=ChatMemberMember(
                user=User(id=DEFAULT_TARGET, is_bot=False, first_name="Лёха")))
        run.event("chat_member_returned", source="virtual_participant",
                  user_id=DEFAULT_TARGET, name="Лёха",
                  event_key="join:chat:target:test")
        messages_before_join = [m["message_id"] for m in _message_rows(stack)]
        await moderation_join.on_chat_member(event)
        after_join_vote = stack.vote_store.get(vote.vote_id)
        target_state = stack.session._state_for(DEFAULT_TARGET)
        after_join_messages = _message_rows(stack)
        stale_after_join = next((m for m in after_join_messages
                                 if m["message_id"] == stale_id), None)
        edits_after_join = _edits_for_message(stack, stale_id)
        marker_join = (after_join_vote.result or {}).get("public_result") or {}
        surfaces["after_join"] = {
            "vote": {"state": str(after_join_vote.state),
                     "effect_state": (after_join_vote.result or {}).get(
                         "effect_state"),
                     "deferred_applied_at": (after_join_vote.result or {}).get(
                         "deferred_applied_at"),
                     "public_result_marker": marker_join},
            "target_status": target_state.status,
            "banned": list(stack.session.banned),
            "messages": after_join_messages,
            "clarifications": _clarification_messages(stack),
            "stale_message_after_join": stale_after_join,
            "stale_message_edits_after_join": edits_after_join,
        }
        check(f"{key}.join_applies_ban_once_and_marks_vote_applied",
              after_join_vote.state == VOTE_EXECUTED
              and (after_join_vote.result or {}).get("effect_state") == "applied"
              and target_state.status == "kicked"
              and len([b for b in stack.session.banned
                       if b.get("user_id") == DEFAULT_TARGET]) == 1,
              surfaces["after_join"])
        check(f"{key}.join_no_duplicate_clarification_or_extra_message",
              len(_clarification_messages(stack)) == 1
              and [m["message_id"] for m in after_join_messages]
              == messages_before_join,
              {"clarifications": _clarification_messages(stack),
               "before": messages_before_join,
               "after": [m["message_id"] for m in after_join_messages]})
        check(f"{key}.public_result_no_stale_waiting_after_join_executed",
              stale_after_join is not None
              and "ожидает применения" not in stale_after_join["plain"]
              and "отсутствует" not in stale_after_join["plain"]
              and "Действие выполнено" in stale_after_join["plain"],
              stale_after_join)
        check(f"{key}.join_edits_same_result_once_to_applied",
              len(edits_after_join) == 2
              and "Действие выполнено" in edits_after_join[-1]["plain"]
              and "ожидает применения" not in edits_after_join[-1]["plain"]
              and "отсутствует" not in edits_after_join[-1]["plain"]
              and str(marker_join.get("state") or "") == "sent"
              and int(marker_join.get("message_id") or 0) == int(stale_id)
              and str(marker_join.get("presented_effect_state") or "")
              == "applied",
              {"edits": edits_after_join, "marker": marker_join})
        # Duplicate join/recovery must not edit, message or clarify again.
        messages_after_join = [m["message_id"] for m in _message_rows(stack)]
        await moderation_join.on_chat_member(event)
        await stack.lifecycle.recover_stale()
        edits_after_duplicate = _edits_for_message(stack, stale_id)
        events_now = stack.vote_store.events(vote.vote_id)
        actions_now = [e.get("action") for e in events_now]
        surfaces["duplicate_join_recovery"] = {
            "stale_edits": len(edits_after_duplicate),
            "messages": [m["message_id"] for m in _message_rows(stack)],
            "clarifications": _clarification_messages(stack),
            "public_result_edited_events": actions_now.count(
                "public_result_edited"),
            "deferred_applied_events": actions_now.count("deferred_applied"),
        }
        check(f"{key}.duplicate_join_recovery_no_duplicate_edit_or_message",
              len(edits_after_duplicate) == 2
              and [m["message_id"] for m in _message_rows(stack)]
              == messages_after_join
              and len(_clarification_messages(stack)) == 1
              and actions_now.count("public_result_edited") == 2
              and actions_now.count("deferred_applied") == 1,
              surfaces["duplicate_join_recovery"])
    finally:
        moderation_effect_mod.set_default_effect(None)
        try:
            await stack.close()
        except Exception:
            pass
        store.close()
        await _finish_run(run, key, stack, surfaces)


async def amain():
    scenarios = [
        scenario_main_nested,
        scenario_disabled_hidden,
        scenario_checkout_clarify,
        scenario_expired_stale,
        scenario_active_history,
        scenario_image_pack,
        scenario_vote_active,
        scenario_late_result,
        scenario_t01_active_refresh,
        scenario_t01_edge_votes,
        scenario_moderation_deferred,
        scenario_moderation_restore_applied,
        scenario_moderation_restore_deferred,
    ]
    for scenario in scenarios:
        await scenario()
    result = {
        "surface": "existing project virtual Telegram simulator + local "
                   "read-only simulation viewer renderer (NOT official "
                   "Telegram client; simulated Telegram/Stars)",
        "not_official_client": True,
        "product_candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": "real aiogram Dispatcher + handlers.shop_panel + "
                       "ShopPaymentService/ShopCatalog/SQLite via "
                       "tests/support/virtual_telegram_sim.py; recorded with "
                       "virtual_telegram_log; rendered by "
                       "tools.virtual_sim_viewer.render.render_run",
        "external_boundaries_simulated": [
            "Telegram Bot API transport and virtual clock",
            "external semantic LLM/clarification payloads",
            "external task planner",
            "external effect liveness/cancel map (personality/task/"
            "moderation)",
        ],
        "screenshot_font_note": "Local headless Chromium has no modern emoji "
                                "font: PNG uses DejaVu Sans and renders ⭐ as "
                                "★; exact raw server text with ⭐/emoji is "
                                "preserved in captured views/raw events.",
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "checks_failed": [c for c in CHECKS if not c["ok"]],
        "checks": CHECKS,
        "runs": RUNS_META,
        "captured_views": CAPTURED,
        "renders": RENDERS,
    }
    (JSON_DIR / "telegram_shop_lifecycle.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Telegram virtual simulator checks — SHOP-CHECKOUT-UX-LIFECYCLE-01",
        "candidate=c14067c2da9160f0bd863d94dc60af9224dfd406 tree=ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        f"total={result['checks_total']} passed={result['checks_passed']} "
        f"failed={len(result['checks_failed'])}",
    ]
    for item in result["checks_failed"]:
        lines.append(f"FAIL {item['check']}: {str(item['detail'])[:500]}")
    if not result["checks_failed"]:
        lines.append("ALL_CHECKS_PASS")
    (CHECKS_DIR / "telegram-shop-lifecycle.txt").write_text("\n".join(lines) + "\n",
                                             encoding="utf-8")
    print(f"TELEGRAM_SIM_CHECKS total={result['checks_total']} "
          f"passed={result['checks_passed']} "
          f"failed={len(result['checks_failed'])}")
    for item in result["checks_failed"]:
        print("FAIL", item["check"], str(item["detail"])[:400])
    return 1 if result["checks_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
