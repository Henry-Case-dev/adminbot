#!/usr/bin/env python3
"""Combined-candidate Telegram shop panels via virtual simulator + local renderer.

Release candidate 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d; local
simulation viewer output, not an official Telegram client.

Drives real product handlers (``handlers.shop_panel`` through a real
``aiogram.Dispatcher``), the real ``ShopPaymentService`` / ``ShopCatalog`` /
SQLite stores and the existing ``tests/support/virtual_telegram_sim.py``
virtual transport (only Telegram side, virtual clock and external effect /
task-planner boundaries are simulated).  Each run is recorded with the
existing ``tests/support/virtual_telegram_log.py`` and rendered by the
existing ``tools/virtual_sim_viewer/render.py`` (labelled simulation, not an
official Telegram client).  Screenshots are taken of the rendered local HTML.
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

from aiogram import Dispatcher  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from handlers import shop as shop_handler  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    RestrictionState,
    ViewerContext,
)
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
from tests.test_shop_panel import pending_answer  # noqa: E402
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

OUT = Path(os.environ.get(
    "TELEGRAM_VISUAL_OUT",
    str(ROOT / "evidence" / "epic-lp-release-350-visual")))
PNG = OUT / "png"
JSON = OUT / "json"
RAW = OUT / "raw"
RUN_PACKAGE = RAW / "telegram-sim-runs"
TMP_ROOT = Path(os.environ.get(
    "TELEGRAM_RUN_ROOT",
    "/tmp/opencode/epic-lp-release-350-visual/telegram-runs"))
for p in (PNG, JSON, RAW, RUN_PACKAGE, TMP_ROOT):
    p.mkdir(parents=True, exist_ok=True)

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
OWNER_ID = DEFAULT_OWNER
MEMBER_ID = DEFAULT_BUYER
FOR_YOU_FREE = "Для вас бесплатно"
DISABLED_MOD_STRINGS = (
    "Удаление новых сообщений",
    "Удаление одного сообщения",
    "Снятие запрета медиа",
)
FORBIDDEN_TOKENS = (
    "price_xtr", "payable_price", "owner_privilege", "privilege_label",
    "pricing_mode", "free_upto", "admin_bypass", "undefined", "NaN",
    "[object", "data-shop-", "sp:",
)
CHECKS: list[dict] = []
CAPTURED: dict = {}
RENDERS: dict = {}
RUNS_META: list[dict] = []
TMP = Path(tempfile.mkdtemp(prefix="shop349-tg-", dir=str(TMP_ROOT)))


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


def settings_for(*, vote_enabled: bool) -> dict:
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
        "shop.products.personality_vote.enabled": bool(vote_enabled),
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


class TaskPlannerStub:
    async def __call__(self, *, order, text):
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


async def _noop_effect(order, *, grant_id, job_id, action_key):
    return f"effect:{order.order_id}"


def _message(text: str, user_id: int, message_id: int) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        text=text)


def _callback(data: str, user_id: int, message_id: int) -> CallbackQuery:
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False, first_name="U"),
        chat_instance="shop-price-349",
        data=data,
        message=Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup"),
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
                 message_id: int) -> None:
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
               callback_query=_callback(data, user_id, target_message)))


async def _send_command(dispatcher, stack, text: str, user_id: int,
                        message_id: int) -> None:
    await dispatcher.feed_update(
        stack.bot,
        Update(update_id=message_id,
               message=_message(text, user_id, message_id)))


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
        "source": source,
        "message_id": (entry or {}).get("message_id"),
    }


def _prepare_panel_stack(stack):
    panel_handler.reset_shop_panel_state()
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=None, lifecycle=stack.lifecycle)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = Dispatcher()
    dispatcher.include_router(panel_handler.shop_panel_router)
    return dispatcher


async def run_scenario(key: str, *, role: str, vote_enabled: bool,
                       grouping: bool = False) -> None:
    user_id = OWNER_ID if role == "owner" else MEMBER_ID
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
    work.mkdir(parents=True, exist_ok=True)
    catalog = test_catalog(
        settings_for(vote_enabled=vote_enabled), chat_id=DEFAULT_CHAT,
        overrides={}, migration_state="applied")
    stack = await build_virtual_stack(
        work, price=0, member_count=len(people),
        members={OWNER_ID: "member", MEMBER_ID: "member",
                 DEFAULT_TARGET: "member"},
        catalog=catalog, access_port=access, now=NOW, participants=people,
        seed=349)
    for product in (ProductKey.PERSONALITY, ProductKey.TASK,
                    ProductKey.AVATAR, ProductKey.IMAGE_GENERATION):
        stack.effects.register(product, _noop_effect)
    stack.service.context_provider._moderation_state_port = \
        FreshRestrictionPort()
    stack.service.set_task_planner(TaskPlannerStub())
    dispatcher = _prepare_panel_stack(stack)
    run = start_run(
        scenario=f"epic-lp-350-telegram-{key}", seed=349,
        config={
            "mode": "deterministic",
            "surface": "telegram-shop-panel",
            "release_candidate": "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d",
            "product_candidate": "8046e01ad2fad570649790e4c6afbca259930318",
            "role": role,
            "owner_id": OWNER_ID,
            "member_id": MEMBER_ID,
            "chat_id": DEFAULT_CHAT,
            "personality_vote_enabled": vote_enabled,
            "grouping_supplementary": grouping,
            "note": "real Dispatcher/handlers/service/SQLite + virtual "
                    "Telegram transport; external LLM/effect/planner "
                    "boundaries frozen; local simulation, not official client",
        },
        expected=(
            "owner/member Telegram cards and preview expose real prices, "
            "dynamic moderation conditions/tariffs, disabled product absent, "
            "approved personality grouping and no duplicate privilege line"),
        root=TMP_ROOT)
    run.attach_session(stack.session)
    stack.run_log = run
    surfaces: dict = {}
    msg_id = 100
    try:
        await _send_command(dispatcher, stack, "/shop", user_id, msg_id)
        home = dict(_last_sent(stack))
        surfaces["home"] = _view_payload(
            home, source="Dispatcher /shop -> handlers.shop_panel command")
        home_view = surfaces["home"]
        check(f"{key}.home_title", home_view["plain"].startswith("🛒 Магазин"),
              home_view["plain"][:120])
        check(f"{key}.home_no_vote_entry",
              "Личность через голосование" not in home_view["plain"]
              and all("Личность через голосование" not in label
                      for label in home_view["button_labels"])
              and all("personality_vote" not in data
                      for data in _data(home)),
              {"text": home_view["plain"][:500],
               "buttons": home_view["button_labels"]})

        if grouping:
            # Supplementary config with both personality ways enabled: one
            # approved «Личность» section groups immediate and vote ways.
            check(f"{key}.home_personality_group_button",
                  any(label == "🧠 Личность" and data == "sp:per"
                      for label, data in zip(home_view["button_labels"],
                                             _data(home)))
                  or any(str(getattr(b, "callback_data", "")) == "sp:per"
                         for b in _buttons(home)),
                  home_view["button_labels"])
            await _press(run, dispatcher, stack, home, "sp:per",
                         user_id, msg_id)
            group_entry = dict(_last_edit(stack))
            surfaces["personality_grouping"] = _view_payload(
                group_entry,
                source="real panel callback sp:per -> personality_choice_view")
            grp = surfaces["personality_grouping"]
            check(f"{key}.grouping_heading",
                  "🧠 <b>Личность</b>" in grp["text"], grp["text"][:300])
            check(f"{key}.grouping_immediate_vote",
                  grp["button_labels"] == [
                      "Изменить сразу", "Через голосование", "← Назад"],
                  grp["button_labels"])
            check(f"{key}.grouping_callbacks",
                  [b["data"] for b in grp["buttons"]] == [
                      "sp:start:personality:0",
                      "sp:start:personality_vote:0", "sp:home"],
                  [b["data"] for b in grp["buttons"]])
            check(f"{key}.grouping_no_tokens",
                  has_forbidden(grp["plain"]) is None,
                  has_forbidden(grp["plain"]))
        else:
            check(f"{key}.home_personality_immediate_only",
                  any(str(getattr(b, "callback_data", "")).startswith(
                      "sp:start:personality:") for b in _buttons(home)),
                  home_view["button_labels"])
            check(f"{key}.home_no_vote_product_buttons",
                  not any("personality_vote" in str(getattr(b, "callback_data", ""))
                          or "Личность через голосование" in str(getattr(b, "text", ""))
                          for b in _buttons(home)),
                  home_view["button_labels"])
            check(f"{key}.home_no_tokens",
                  has_forbidden(home_view["plain"]) is None,
                  has_forbidden(home_view["plain"]))

            # Task card + task preview through the real panel handler.
            await _press(run, dispatcher, stack, home, "sp:p:task",
                         user_id, msg_id)
            task_card_entry = dict(_last_edit(stack))
            surfaces["task_card"] = _view_payload(
                task_card_entry,
                source="real panel callback sp:p:task -> product_view")
            tcard = surfaces["task_card"]
            check(f"{key}.task_card_price_500",
                  "500 ⭐" in tcard["plain"], tcard["plain"][:500])
            if role == "owner":
                check(f"{key}.task_card_priv_once",
                      tcard["text"].count(FOR_YOU_FREE) == 1, tcard["text"])
                check(f"{key}.task_card_no_free_rewrite",
                      "Цена: Бесплатно" not in tcard["plain"], tcard["plain"])
                check(f"{key}.task_card_owner_cta",
                      "Запустить поручение" in tcard["button_labels"],
                      tcard["button_labels"])
            else:
                check(f"{key}.task_card_no_priv",
                      FOR_YOU_FREE not in tcard["text"], tcard["text"])
                check(f"{key}.task_card_member_cta",
                      any("500 ⭐" in label and "Оформить" in label
                          for label in tcard["button_labels"]),
                      tcard["button_labels"])
            check(f"{key}.task_card_no_tokens",
                  has_forbidden(tcard["plain"]) is None,
                  has_forbidden(tcard["plain"]))

            # Follow the real start callback -> prompt -> pending text ->
            # preview rendered by the real preview_view.
            start_data = next((str(getattr(b, "callback_data", ""))
                               for b in _buttons(task_card_entry)
                               if str(getattr(b, "callback_data", "")).startswith(
                                   "sp:start:task:")), None)
            check(f"{key}.task_start_callback", start_data is not None,
                  _data(task_card_entry))
            await _press(run, dispatcher, stack, task_card_entry, start_data,
                         user_id, msg_id)
            prompt = dict(_last_sent(stack))
            surfaces["task_prompt"] = _view_payload(
                prompt, source="real panel start -> prompt_view")
            run.event("user_message", source="virtual_participant",
                      user_id=user_id, name=f"U{user_id}",
                      text="Напомни полить цветы")
            pending_msg = pending_answer(
                "Напомни полить цветы", bot=stack.bot,
                message_id=msg_id + 7, user_id=user_id)
            await panel_handler.shop_panel_pending_input(pending_msg)
            preview_entry = dict(_last_edit(stack))
            surfaces["task_preview"] = _view_payload(
                preview_entry,
                source="real pending_input -> preview_for_session/preview_view")
            tprev = surfaces["task_preview"]
            check(f"{key}.task_preview_cost_500",
                  "Стоимость: 500 ⭐" in tprev["plain"], tprev["plain"][:600])
            if role == "owner":
                check(f"{key}.task_preview_priv_0",
                      f"{FOR_YOU_FREE} · 0 ⭐" in tprev["text"],
                      tprev["text"])
                check(f"{key}.task_preview_priv_once",
                      tprev["text"].count(FOR_YOU_FREE) == 1, tprev["text"])
                check(f"{key}.task_preview_no_stars_payment",
                      "Оплата звёздами Telegram" not in tprev["plain"],
                      tprev["plain"][:600])
                check(f"{key}.task_preview_cta",
                      "Запустить поручение" in tprev["button_labels"],
                      tprev["button_labels"])
            else:
                check(f"{key}.task_preview_no_priv",
                      FOR_YOU_FREE not in tprev["text"], tprev["text"])
                check(f"{key}.task_preview_pay_cta",
                      "Подтвердить и оплатить" in tprev["button_labels"],
                      tprev["button_labels"])
            check(f"{key}.task_preview_no_tokens",
                  has_forbidden(tprev["plain"]) is None,
                  has_forbidden(tprev["plain"]))

            # Moderation card through the real handler callback.
            await _send_command(dispatcher, stack, "/shop", user_id,
                                msg_id + 20)
            home2 = dict(_last_sent(stack))
            await _press(run, dispatcher, stack, home2, "sp:p:moderation",
                         user_id, msg_id)
            mod_card_entry = dict(_last_edit(stack))
            surfaces["moderation_card"] = _view_payload(
                mod_card_entry,
                source="real panel callback sp:p:moderation -> product_view")
            mcard = surfaces["moderation_card"]
            mtext = mcard["text"]
            for needle in (
                    "Час · 1 час — 111 ⭐",
                    "День · 1 день — 555 ⭐",
                    "Неделя · 7 дней — 777 ⭐",
                    "бессрочно — 3333 ⭐",
                    "Мут — Бесплатно до 1 дня, далее по тарифам",
                    "Запрет медиа — Бесплатно до 3 дней, далее по тарифам",
                    "Бан — По тарифам",
                    "Разбан — 321 ⭐",
                    "Кик — Бесплатно",
                    "Снятие мута — Бесплатно"):
                check(f"{key}.mod_card_has_{needle.split()[0]}",
                      needle in mtext, mtext[:1200])
            for disabled in DISABLED_MOD_STRINGS:
                check(f"{key}.mod_card_disabled_absent_{disabled[:10]}",
                      disabled not in mtext, disabled)
            check(f"{key}.mod_card_buttons",
                  mcard["button_labels"] == [
                      "Час · 1 час — 111 ⭐",
                      "День · 1 день — 555 ⭐",
                      "Неделя · 7 дней — 777 ⭐",
                      "бессрочно — 3333 ⭐",
                      "← Назад", "Закрыть"],
                  mcard["button_labels"])
            if role == "owner":
                check(f"{key}.mod_card_priv_once",
                      mtext.count(FOR_YOU_FREE) == 1, mtext)
                check(f"{key}.mod_card_no_free_rewrite",
                      "Цена: Бесплатно" not in mcard["plain"],
                      mcard["plain"][:600])
            else:
                check(f"{key}.mod_card_no_priv",
                      FOR_YOU_FREE not in mtext, mtext)
            check(f"{key}.mod_card_no_tokens",
                  has_forbidden(mcard["plain"]) is None,
                  has_forbidden(mcard["plain"]))

        verdict = "PASS" if all(c["ok"] for c in CHECKS
                                if c["check"].startswith(key + ".")) else "FAIL"
        summary = run.finish(verdict, virtual_state=stack.session.export_state())
    finally:
        try:
            await stack.close()
        except Exception:  # noqa: BLE001
            pass

    CAPTURED[key] = surfaces
    RUNS_META.append({
        "key": key,
        "run_id": run.run_id,
        "role": role,
        "personality_vote_enabled": vote_enabled,
        "grouping_supplementary": grouping,
        "verdict": summary.get("verdict"),
        "summary": summary,
        "surfaces": list(surfaces.keys()),
    })
    # Preserve compact readable run files in the evidence package.
    dest = RUN_PACKAGE / run.run_id
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("run.json", "summary.json", "events.jsonl",
                     "final_state.json", "timeline.md"):
        src = run.directory / filename
        if src.exists():
            shutil.copy2(src, dest / filename)

    # Render through the existing local read-only viewer renderer + screenshot.
    model = load_view(run.run_id, root=TMP_ROOT)
    page_html = render_run(model, "http://127.0.0.1:8760")
    html_path = TMP / f"{key}-{run.run_id}.html"
    html_path.write_text(page_html, encoding="utf-8")
    await asyncio.to_thread(
        screenshot_render, key, run.run_id, html_path, surfaces)


def screenshot_render(key: str, run_id: str, html_path: Path,
                      surfaces: dict) -> None:
    from playwright.sync_api import sync_playwright

    metrics = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for width, height, label in (
                    (1280, 900, "desktop"), (360, 1024, "mobile360")):
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    is_mobile=width < 500,
                    has_touch=width < 500)
                page = ctx.new_page()
                page.goto(html_path.as_uri(), wait_until="networkidle")
                page.wait_for_timeout(300)
                # Local headless Chromium has no modern emoji font.  Use the
                # available DejaVu Sans and show the Telegram currency star as
                # ★ for readable local screenshots only (exact raw server text
                # including ⭐ is preserved in captured_views/events).
                page.add_style_tag(content="html,body,*{font-family:'DejaVu Sans',sans-serif !important;} #replay{display:none !important;} .wrap{padding-bottom:20px !important;}")
                page.evaluate(r"""(() => {
                  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                  let node;
                  while ((node = walker.nextNode())) {
                    if (node.nodeValue && node.nodeValue.includes('⭐')) {
                      node.nodeValue = node.nodeValue.replace(/⭐️?/g, '★');
                    }
                  }
                })()""")
                out_path = PNG / f"telegram-{key}-{label}.png"
                page.screenshot(path=str(out_path), full_page=True)
                # Also keep a transcript-focused crop from the same renderer.
                transcript = page.locator("#transcript")
                transcript_path = PNG / f"telegram-{key}-{label}-transcript.png"
                if transcript.count():
                    transcript.screenshot(path=str(transcript_path))
                info = page.evaluate(r"""(() => {
                  const transcript = document.querySelector('#transcript');
                  const items = [...document.querySelectorAll('#transcript .item')];
                  const rects = items.map(el => { const r = el.getBoundingClientRect(); return {left: Math.round(r.left), right: Math.round(r.right)}; });
                  const kbdRects = [...document.querySelectorAll('#transcript .kbd-btn')].map(el => { const r = el.getBoundingClientRect(); return {text: (el.innerText||'').trim(), left: Math.round(r.left), right: Math.round(r.right)}; });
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
                if label == "mobile360":
                    # The renderer must keep the exact privilege line text
                    # visible once in each rendered owner card/preview bubble.
                    rendered_msgs = page.evaluate(
                        "() => [...document.querySelectorAll('#transcript .item.msg.bot .msg-body')].map(e => e.innerText)")
                    rendered_text = "\n---\n".join(rendered_msgs)
                    if key.startswith("telegram-owner-"):
                        for surface, needle in (
                                ("task_card", "Для вас бесплатно"),
                                ("task_preview", "Для вас бесплатно · 0 ★"),
                                ("moderation_card", "Для вас бесплатно")):
                            raw = surfaces.get(surface, {}).get("plain", "")
                            if needle in raw:
                                check(f"{key}.mobile.privilege_surface_{surface}",
                                      needle in rendered_text,
                                      f"{needle!r} missing in rendered transcript")
                ctx.close()
        finally:
            browser.close()
    RENDERS[key] = {"run_id": run_id, "html_path": str(html_path),
                    "metrics": metrics}


def main() -> int:
    asyncio.run(run_scenario("telegram-owner-main", role="owner",
                             vote_enabled=False))
    asyncio.run(run_scenario("telegram-member-main", role="member",
                             vote_enabled=False))
    asyncio.run(run_scenario("telegram-grouped-personality", role="member",
                             vote_enabled=True, grouping=True))
    result = {
        "surface": "existing project Telegram simulator + local read-only "
                   "simulation viewer renderer (NOT official Telegram client)",
        "not_official_client": True,
        "rendering": "real aiogram Dispatcher + handlers.shop_panel + "
                     "ShopPaymentService/ShopCatalog/SQLite via "
                     "tests/support/virtual_telegram_sim.py; recorded with "
                     "virtual_telegram_log; rendered by "
                     "tools.virtual_sim_viewer.render.render_run; screenshots "
                     "are of the local rendered HTML",
        "screenshot_font_note": "Local headless Chromium has no modern emoji font: PNG screenshots use DejaVu Sans and show the Telegram currency star ⭐ as ★; modern emoji pictographs may appear as □. Exact raw server text (including ⭐ and emoji) is preserved in captured_views and raw events; this is a local viewer font limitation, not a product change.",
        "external_boundaries_simulated": [
            "Telegram Bot API transport and virtual clock "
            "(virtual_telegram_sim)",
            "external task-plan compiler (deterministic stub)",
            "drawing the local viewer HTML to PNG (Playwright screenshot of "
            "the local simulation page; not a Telegram client)",
        ],
        "release_candidate": "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d",
        "release_candidate_tree":
            "c885277d53b03e629f66026a45f2de7ae50046b2",
        "product_candidate": "8046e01ad2fad570649790e4c6afbca259930318",
        "product_candidate_tree":
            "4fb3ff7243f0623f17539c45dd32cf70ed1d3d28",
        "head_commit": "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d",
        "head_tree": "c885277d53b03e629f66026a45f2de7ae50046b2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(CHECKS),
        "checks_passed": sum(1 for c in CHECKS if c["ok"]),
        "checks_failed": [c for c in CHECKS if not c["ok"]],
        "checks": CHECKS,
        "runs": RUNS_META,
        "captured_views": CAPTURED,
        "renders": RENDERS,
    }
    (JSON / "telegram_simulator_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"TELEGRAM_SIM_CHECKS total={len(CHECKS)} "
          f"passed={result['checks_passed']} "
          f"failed={len(result['checks_failed'])}")
    if result["checks_failed"]:
        for item in result["checks_failed"]:
            print("FAILED:", item["check"], str(item["detail"])[:400])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
