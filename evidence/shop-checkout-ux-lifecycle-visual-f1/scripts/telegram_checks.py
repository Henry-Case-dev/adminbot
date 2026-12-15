#!/usr/bin/env python3
"""Telegram-surface virtual simulator checks for SHOP-CHECKOUT-UX-LIFECYCLE-01.

Uses the project's existing virtual Telegram simulator
(``tests/support/virtual_telegram_sim.py``: real aiogram Dispatcher,
real handlers.shop_panel, real ShopPaymentService/ShopCatalog/SQLite,
virtual Telegram transport & virtual clock; external LLM/planner/effects
frozen) and the existing local read-only renderer
(``tools/virtual_sim_viewer/render.py``).  This is a labelled local simulation,
NOT an official Telegram client and NOT a real Telegram/Stars test.

Scenarios:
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
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from handlers import shop as shop_handler  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services import shop_personality_effect as personality_effect_mod  # noqa: E402
from services import shop_task_effect as task_effect_mod  # noqa: E402
from services import shop_moderation_effect as moderation_effect_mod  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    RestrictionState,
    ViewerContext,
)
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_panel_store import SQLitePanelDraftStore  # noqa: E402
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
TMP_ROOT = Path("/tmp/opencode/shop-scl-f1/telegram-runs")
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
                      avatar_enabled: bool = True, clocked: bool = False):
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
    work = TMP / key
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    catalog = test_catalog(
        settings_for(vote_enabled=vote_enabled, free_all=free_all,
                     avatar_enabled=avatar_enabled),
        chat_id=DEFAULT_CHAT, overrides={}, migration_state="applied")
    stack = await build_virtual_stack(
        work, price=0, member_count=len(people),
        members={OWNER_ID: "member", MEMBER_ID: "member",
                 DEFAULT_TARGET: "member"},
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
        scenario=f"scl-telegram-{key}", seed=1234, config=cfg,
        expected="SHOP-CHECKOUT-UX-LIFECYCLE-01 Telegram surfaces clarity "
                 "and truthful state/history/active/cancel",
        root=TMP_ROOT,
        version={"commit": "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
                 "tree": "69e0e0ccde165f225ffebafa24241d4a2dfa1117"})
    run.attach_session(stack.session)
    stack.run_log = run
    return run


async def _finish_run(run, key: str, stack, surfaces: dict, *,
                      verdict: str | None = None):
    v = verdict or ("PASS" if all(c["ok"] for c in CHECKS
                                  if c["check"].startswith(key + "."))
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


async def amain():
    scenarios = [
        scenario_main_nested,
        scenario_disabled_hidden,
        scenario_checkout_clarify,
        scenario_expired_stale,
        scenario_active_history,
    ]
    for scenario in scenarios:
        await scenario()
    result = {
        "surface": "existing project virtual Telegram simulator + local "
                   "read-only simulation viewer renderer (NOT official "
                   "Telegram client; simulated Telegram/Stars)",
        "not_official_client": True,
        "product_candidate": "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5",
        "candidate_tree": "69e0e0ccde165f225ffebafa24241d4a2dfa1117",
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
    (JSON_DIR / "telegram_simulator_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "Telegram virtual simulator checks — SHOP-CHECKOUT-UX-LIFECYCLE-01",
        "candidate=03a96c7668faac93c9f19e7712f8e3fdf9e83ad5 tree=69e0e0ccde165f225ffebafa24241d4a2dfa1117",
        f"total={result['checks_total']} passed={result['checks_passed']} "
        f"failed={len(result['checks_failed'])}",
    ]
    for item in result["checks_failed"]:
        lines.append(f"FAIL {item['check']}: {str(item['detail'])[:500]}")
    if not result["checks_failed"]:
        lines.append("ALL_CHECKS_PASS")
    (CHECKS_DIR / "telegram.txt").write_text("\n".join(lines) + "\n",
                                             encoding="utf-8")
    print(f"TELEGRAM_SIM_CHECKS total={result['checks_total']} "
          f"passed={result['checks_passed']} "
          f"failed={len(result['checks_failed'])}")
    for item in result["checks_failed"]:
        print("FAIL", item["check"], str(item["detail"])[:400])
    return 1 if result["checks_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
