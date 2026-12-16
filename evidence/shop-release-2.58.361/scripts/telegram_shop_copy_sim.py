#!/usr/bin/env python3
"""SHOP-UX-COPY-CORRECTION-01 — rendered Telegram shop simulator evidence.

Drives the real aiogram Dispatcher, panel handlers, catalog/price service,
durable stores and existing populated virtual Telegram simulator. Only the
external Telegram API/state is simulated; no real Telegram/Stars/LLM call and
no production access. The existing read-only simulator viewer renders each run.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

EVIDENCE = Path(__file__).resolve().parents[1]
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(WORKTREE))
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
RAW_RUNS = EVIDENCE / "raw" / "telegram-sim-runs"
RENDER_DIR = EVIDENCE / "raw" / "telegram-render"
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
for _d in (RAW_RUNS, RENDER_DIR, JSON_DIR, CHECKS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["ADMINBOT_VISIBLE_EVIDENCE_ROOT"] = str(RAW_RUNS)
os.environ["ADMINBOT_VISUAL_EVIDENCE_ROOT"] = str(RAW_RUNS)

import pytest  # noqa: E402,F401  (test helper modules import pytest)
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services import shop_personality_effect as personality_effect_module  # noqa: E402
from services import shop_task_effect as task_effect_module  # noqa: E402
from services import shop_moderation_effect as moderation_effect_module  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_orders import OrderStatus  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack as build_virtual_stack,
    moderation_target,
    personality_target,
    purchase as sim_purchase,
)
from tests.support.virtual_semantic import seed_identity_directory  # noqa: E402
from tests.test_shop_acceptance_virtual_e2e import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    NOW,
    RoleAccess,
    catalog_for,
    register_real_effects,
)
from tests.test_shop_visual_now import (  # noqa: E402
    _buttons,
    _data,
    _last_edit,
    _last_sent,
    _panel_dispatcher,
    _press,
    _send_command,
    _send_text,
    _start,
)
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

LENA = 8101


def reset_panel_state() -> None:
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)


class _SnapshotEffect:
    def __init__(self, live_ids) -> None:
        self.live_ids = {str(value) for value in live_ids}

    async def session_live(self, order, **kwargs):
        return str(order.order_id) in self.live_ids

    async def cancel(self, order, **kwargs):
        return True


class _VotesUnavailable:
    async def available(self, chat_id):
        return False


class FrozenIntentLLM:
    def __init__(self, payload: str) -> None:
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


def paid_values() -> dict:
    values = {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "hour", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 10, "order": 0},
            {"tier_id": "six", "name": "Шесть часов", "duration_seconds": 21600,
             "price_xtr": 25, "order": 1},
        ],
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 5,
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 50,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 75,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.price_xtr": 80,
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 20,
        "shop.products.image_generation.pack_size": 3,
        "billing.image_pack_price_xtr": 20,
        "billing.image_paid_pack_size": 3,
    }
    return values


def free_values() -> dict:
    values = paid_values()
    for key in ProductKey:
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.price_xtr"] = 0
    values["billing.image_pack_price_xtr"] = 0
    return values


async def _build(tmp: Path, *, values: dict, access=None,
                 chat_type: str = "supergroup"):
    participants = (
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Лёха",
                           username="u5005"),
        VirtualParticipant(LENA, "member", first_name="Лена",
                           username="lena"),
    )
    stack = await build_virtual_stack(
        tmp, price=0, member_count=12,
        members={uid: "member" for uid in (
            DEFAULT_OWNER, DEFAULT_BUYER, DEFAULT_TARGET, LENA,
            7002, 7003, 8102, 8103, 8104, 8105, 8106)},
        participants=participants,
        catalog=catalog_for(values=values), access_port=access,
        chat_type=chat_type, now=NOW)
    register_real_effects(stack, tmp)
    await seed_identity_directory(stack, participants, chat_id=DEFAULT_CHAT)
    return stack


def _view(entry: dict | None) -> dict:
    entry = entry or {}
    rows = []
    markup = entry.get("reply_markup")
    keyboard = getattr(markup, "inline_keyboard", None) or ()
    for row in keyboard:
        rows.append([str(getattr(button, "text", "") or "")
                     for button in row])
    return {"text": str(entry.get("text") or ""), "rows": rows}


def _record(checks, views, name, entry, *, ok=None, detail=None):
    snap = _view(entry)
    views[name] = snap
    checks.append({"check": name, "ok": True if ok is None else bool(ok),
                   "detail": None if ok else detail,
                   "text": snap["text"][:1600], "rows": snap["rows"]})
    return snap


def _surface(entry) -> str:
    return "\n".join([str(entry.get("text") or ""),
                      " ".join(str(getattr(b, "text", "") or "")
                               for b in _buttons(entry))])


def _row_labels(entry) -> list[list[str]]:
    return _view(entry)["rows"]


async def scenario_paid_member(tmp: Path, run, checks, views):
    stack = await _build(tmp, values=paid_values())
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    buyer = DEFAULT_BUYER
    try:
        await _send_command(dispatcher, stack, "/shop", buyer, 100)
        home = _last_sent(stack)
        home_id = home["message_id"]
        _record(checks, views, "home_paid_member", home,
                ok=home["text"].startswith(
                    "🛒 <b>Магазин</b> — ") or "Магазин" in home["text"],
                detail=home["text"])
        checks.append({
            "check": "home.reference_service_lines", "ok": all(
                line in home["text"] for line in (
                    "🧠 Личность — изменить мой характер.",
                    "📋 Поручения — поручить мне что-нибудь.",
                    "⚖️ Модерация — муты, баны и другие ограничения.",
                    "👤 Аватар — изменить мою аватарку.",
                    "🎨 Генерации — купить генерации изображений.",
                    "Выбери услугу, с оформлением я помогу.")),
        })
        checks.append({
            "check": "home.reference_button_layout",
            "ok": _row_labels(home) == [
                ["🧠 Личность", "📋 Поручения"],
                ["⚖️ Модерация", "👤 Аватар"],
                ["🎨 Генерации"],
                ["Мои покупки", "История услуг"],
                ["Мои активные услуги", "Закрыть"]],
            "detail": _row_labels(home),
        })

        # Personality choice reference copy + factual cheaper line.
        await _press(run, dispatcher, stack, home, "sp:per", buyer, home_id)
        choice = _last_edit(stack)
        _record(checks, views, "personality_choice", choice,
                ok=("Можно изменить личность сразу или дешевле, через "
                    "голосование в чате." in choice["text"]),
                detail=choice["text"])
        checks.append({
            "check": "personality_choice.buttons",
            "ok": _row_labels(choice) == [
                ["Изменить личность"],
                ["Предложить через голосование"],
                ["← Назад", "Закрыть"]],
            "detail": _row_labels(choice),
        })
        await _press(run, dispatcher, stack, choice, "sp:home", buyer, home_id)
        home = _last_edit(stack)
        home_id = home["message_id"]

        # Task card and prompt.
        await _press(run, dispatcher, stack, home, "sp:p:task", buyer, home_id)
        task_card = _last_edit(stack)
        _record(checks, views, "task_card", task_card,
                ok=("📋 <b>Поручения</b>" in task_card["text"]
                    and "Напомни завтра о встрече." in task_card["text"]
                    and any(b.text == "Дать поручение"
                            for b in _buttons(task_card))),
                detail=task_card["text"])
        start_task = next(d for d in _data(task_card)
                          if d.startswith("sp:start:task:"))
        await _press(run, dispatcher, stack, task_card, start_task,
                     buyer, home_id)
        task_prompt = _last_sent(stack)
        _record(checks, views, "task_prompt", task_prompt,
                ok="Расскажи, что мне нужно сделать." in task_prompt["text"],
                detail=task_prompt["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, task_prompt, f"sp:x:{token}",
                     buyer, home_id)
        cancelled = _last_edit(stack)
        _record(checks, views, "task_cancelled", cancelled,
                ok="Оформление отменено" in cancelled["text"],
                detail=cancelled["text"])

        # Fresh home -> moderation card/prompt.
        await _send_command(dispatcher, stack, "/shop", buyer, 101)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:p:moderation",
                     buyer, home_id)
        mod_card = _last_edit(stack)
        _record(checks, views, "moderation_card_paid", mod_card,
                ok=("⚖️ <b>Модерация</b>" in mod_card["text"]
                    and ("Решение принимается голосованием. Если голосов за "
                         "больше, чем против, я выполню действие.")
                    in mod_card["text"]
                    and any(b.text == "Предложить модерацию"
                            for b in _buttons(mod_card))),
                detail=mod_card["text"])
        start_mod = next(d for d in _data(mod_card)
                         if d.startswith("sp:start:moderation:"))
        await _press(run, dispatcher, stack, mod_card, start_mod,
                     buyer, home_id)
        mod_prompt = _last_sent(stack)
        _record(checks, views, "moderation_prompt", mod_prompt,
                ok="Кого и как нужно ограничить?" in mod_prompt["text"],
                detail=mod_prompt["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, mod_prompt, f"sp:x:{token}",
                     buyer, home_id)
        _last_edit(stack)

        # Fresh home -> avatar card/prompt.
        await _send_command(dispatcher, stack, "/shop", buyer, 102)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:p:avatar", buyer,
                     home_id)
        avatar_card = _last_edit(stack)
        _record(checks, views, "avatar_card", avatar_card,
                ok=("👤 <b>Аватар</b>" in avatar_card["text"]
                    and "Отправь картинку или ответь на изображение, "
                        "которое хочешь поставить." in avatar_card["text"]
                    and any(b.text == "Изменить аватар"
                            for b in _buttons(avatar_card))),
                detail=avatar_card["text"])
        start_avatar = next(d for d in _data(avatar_card)
                            if d.startswith("sp:start:avatar:"))
        await _press(run, dispatcher, stack, avatar_card, start_avatar,
                     buyer, home_id)
        avatar_prompt = _last_sent(stack)
        _record(checks, views, "avatar_prompt", avatar_prompt,
                ok=("Пришли картинку или ответь на нужное изображение."
                    in avatar_prompt["text"]),
                detail=avatar_prompt["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, avatar_prompt, f"sp:x:{token}",
                     buyer, home_id)
        _last_edit(stack)

        # Fresh home -> generations card with a real numeric balance.
        stack.service._image_credits_db = stack.db
        await _send_command(dispatcher, stack, "/shop", buyer, 103)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home,
                     "sp:p:image_generation", buyer, home_id)
        gen_card = _last_edit(stack)
        _record(checks, views, "generations_card", gen_card,
                ok=("🎨 <b>Генерации</b>" in gen_card["text"]
                    and "Купленные генерации не сгорают." in gen_card["text"]
                    and "Твой баланс:" in gen_card["text"]
                    and "сейчас недоступен" not in gen_card["text"]
                    and "куплено" in gen_card["text"]
                    and "бесплатных сегодня" in gen_card["text"]
                    and any(b.text == "Купить генерации"
                            for b in _buttons(gen_card))),
                detail=gen_card["text"])

        # Personality full checkout: prompt -> content confirm -> edit/cancel
        # then confirm -> duration -> preview -> payment waiting.
        await _send_command(dispatcher, stack, "/shop", buyer, 104)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:per", buyer, home_id)
        choice = _last_edit(stack)
        start_per = next(d for d in _data(choice)
                         if d.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start_per, buyer,
                     home_id)
        prompt = _last_sent(stack)
        _record(checks, views, "personality_prompt", prompt,
                ok="Опиши, каким я должен стать." in prompt["text"],
                detail=prompt["text"])
        await _send_text(run, stack, "доброжелательный библиотекарь",
                         buyer, 105)
        content = _last_edit(stack)
        _record(checks, views, "personality_content_confirm", content,
                ok=("Меняем мою личность на:" in content["text"]
                    and "Все верно?" in content["text"]
                    and any(b.text == "Да, изменить"
                            for b in _buttons(content))),
                detail=content["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, content, f"sp:cx:{token}",
                     buyer, home_id)
        cancel_personality = _last_edit(stack)
        _record(checks, views, "personality_cancelled", cancel_personality,
                ok="Оформление отменено" in cancel_personality["text"],
                detail=cancel_personality["text"])

        await _send_command(dispatcher, stack, "/shop", buyer, 106)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:per", buyer, home_id)
        choice = _last_edit(stack)
        start_per = next(d for d in _data(choice)
                         if d.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start_per, buyer,
                     home_id)
        await _send_text(run, stack, "доброжелательный библиотекарь",
                         buyer, 107)
        content = _last_edit(stack)
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     buyer, home_id)
        duration = _last_edit(stack)
        _record(checks, views, "personality_duration", duration,
                ok=("Выбери срок:" in duration["text"]
                    and any("10 ★" in b.text for b in _buttons(duration))),
                detail=duration["text"])
        term = next(d for d in _data(duration)
                    if d.startswith(f"sp:nd:{token}:"))
        await _press(run, dispatcher, stack, duration, term, buyer, home_id)
        preview = _last_edit(stack)
        _record(checks, views, "personality_preview_paid", preview,
                ok=("Стоимость: 10 ★" in preview["text"]
                    and "Срок личности:" in preview["text"]
                    and "Оплата звёздами Telegram" in preview["text"]),
                detail=preview["text"])
        confirm = next(d for d in _data(preview)
                       if d.startswith(f"sp:c:{token}:"))
        await _press(run, dispatcher, stack, preview, confirm, buyer,
                     home_id)
        waiting = _last_edit(stack)
        _record(checks, views, "personality_waiting_payment", waiting,
                ok=("Ожидаю оплату." in waiting["text"]
                    and bool(stack.session.invoices)),
                detail=waiting["text"])
        await stack.run_shop_worker()
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()


async def scenario_owner_free(tmp: Path, run, checks, views):
    access = RoleAccess({DEFAULT_OWNER: {
        "is_global_admin": True, "global_admin_acl": True}})
    stack = await _build(tmp, values=paid_values(), access=access)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    owner = DEFAULT_OWNER
    try:
        await _send_command(dispatcher, stack, "/shop", owner, 200)
        home = _last_sent(stack)
        home_id = home["message_id"]
        _record(checks, views, "home_owner", home, ok="Магазин" in home["text"])
        for key, data, phrase in (
                ("task_owner", "sp:p:task", "Поручения"),
                ("moderation_owner", "sp:p:moderation", "Модерация"),
                ("avatar_owner", "sp:p:avatar", "Аватар"),
                ("generations_owner", "sp:p:image_generation", "Генерации")):
            await _press(run, dispatcher, stack, home, data, owner, home_id)
            card = _last_edit(stack)
            text = card["text"]
            _record(checks, views, key, card,
                    ok=(phrase in text and "Бесплатно" in text
                        and "★" not in text
                        and "Для вас бесплатно" not in text),
                    detail=text)
            await _press(run, dispatcher, stack, card, "sp:home", owner,
                         home_id)
            home = _last_edit(stack)
            home_id = home["message_id"]

        await _press(run, dispatcher, stack, home, "sp:per", owner, home_id)
        choice = _last_edit(stack)
        start_per = next(d for d in _data(choice)
                         if d.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start_per, owner,
                     home_id)
        await _send_text(run, stack, "доброжелательный библиотекарь",
                         owner, 201)
        content = _last_edit(stack)
        token = panel_handler._sessions.get(DEFAULT_CHAT, owner).token
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     owner, home_id)
        duration = _last_edit(stack)
        term = next(d for d in _data(duration)
                    if d.startswith(f"sp:nd:{token}:"))
        await _press(run, dispatcher, stack, duration, term, owner, home_id)
        preview = _last_edit(stack)
        _record(checks, views, "personality_preview_owner", preview,
                ok=("Стоимость: Бесплатно" in preview["text"]
                    and "10 ★" not in preview["text"]
                    and "Для вас бесплатно" not in preview["text"]),
                detail=preview["text"])
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()


async def scenario_disabled_unavailable(tmp: Path, run, checks, views):
    values = paid_values()
    values["shop.products.task.enabled"] = False
    values["shop.products.image_generation.price_xtr"] = -5
    values["shop.products.image_generation.pricing_mode"] = "fixed"
    values["billing.image_pack_price_xtr"] = -5
    stack = await _build(tmp, values=values)
    stack.service.context_provider._votes = _VotesUnavailable()
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    buyer = DEFAULT_BUYER
    try:
        await _send_command(dispatcher, stack, "/shop", buyer, 300)
        home = _last_sent(stack)
        home_id = home["message_id"]
        _record(checks, views, "home_disabled_task_hidden", home,
                ok=("Поручения" not in home["text"]
                    and all("Поручения" not in b.text
                            for b in _buttons(home))),
                detail=home["text"])
        await _press(run, dispatcher, stack, home, "sp:p:moderation",
                     buyer, home_id)
        mod_card = _last_edit(stack)
        reason = "Модерация доступна только там, где я могу провести голосование."
        _record(checks, views, "moderation_unavailable_vote", mod_card,
                ok=(mod_card["text"].count(reason) == 1
                    and "Тарифы:" not in mod_card["text"]
                    and not any(b.text == "Предложить модерацию"
                                for b in _buttons(mod_card))),
                detail=mod_card["text"])
        await _press(run, dispatcher, stack, mod_card, "sp:home", buyer,
                     home_id)
        home = _last_edit(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home,
                     "sp:p:image_generation", buyer, home_id)
        bad_card = _last_edit(stack)
        _record(checks, views, "generation_invalid_price_unavailable", bad_card,
                ok=("Недоступно: цена настроена некорректно." in bad_card["text"]
                    and "Бесплатно" not in bad_card["text"]
                    and not any(b.text == "Купить генерации"
                                for b in _buttons(bad_card))),
                detail=bad_card["text"])
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()


async def scenario_active_history(tmp: Path, run, checks, views):
    values = free_values()
    values["shop.products.moderation.pricing_mode"] = "tiers"
    values["shop.products.moderation.tiers"] = [{
        "tier_id": "day", "name": "День", "duration_seconds": 86400,
        "price_xtr": 0, "order": 0}]
    stack = await _build(tmp, values=values)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    buyer = DEFAULT_BUYER
    target = DEFAULT_TARGET
    try:
        async def planner(*, order, text):
            return {
                "steps": [{"action": "deliver", "text": "готово"}],
                "trigger": {"kind": "at",
                            "at": int(stack.now.timestamp()) + 60},
                "preview": {"what": text},
            }
        stack.service.set_task_planner(planner)
        async def make_order(product, *, user_id, **kwargs):
            result = await stack.service.start_purchase(
                product, user_id=int(user_id), chat_id=DEFAULT_CHAT,
                now=stack.now, **kwargs)
            order = result.order
            if order.status in (OrderStatus.AUTHORIZED_UNPAID,
                                OrderStatus.EXECUTING):
                order = stack.orders.start_execution(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"exec:{order.order_id}", now=stack.now)
            if order.status is OrderStatus.EXECUTING:
                order = stack.orders.mark_delivered(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"del:{order.order_id}",
                    execution_ref=f"directive:{order.order_id}", now=stack.now)
            return order

        active_personality = await make_order(
            ProductKey.PERSONALITY, user_id=buyer, duration_seconds=30 * 86400,
            target={"chat_id": DEFAULT_CHAT, "text": "Пират"})
        active_task = await make_order(
            ProductKey.TASK, user_id=buyer, duration_seconds=30 * 86400,
            target={"chat_id": DEFAULT_CHAT,
                    "text": "Каждое утро присылай новости"})
        active_moderation = await make_order(
            ProductKey.MODERATION, user_id=buyer, duration_seconds=86400,
            target={"capability": "mute", "duration_seconds": 86400,
                    "needs_clarification": False,
                    "target_username": "u5005", "target_label": "Лёха"})
        indefinite_task = await make_order(
            ProductKey.TASK, user_id=buyer, duration_seconds=None,
            target={"chat_id": DEFAULT_CHAT, "indefinite": True,
                    "text": "Присылай сводку по пятницам"})
        active_avatar = await make_order(
            ProductKey.AVATAR, user_id=target, duration_seconds=30 * 86400,
            target={"file_id": "fid:avatar", "origin": "sent"})
        completed_task = await make_order(
            ProductKey.TASK, user_id=buyer, duration_seconds=30 * 86400,
            target={"chat_id": DEFAULT_CHAT,
                    "text": "Напомни полить цветы"})
        replaced_task = await make_order(
            ProductKey.TASK, user_id=buyer, duration_seconds=30 * 86400,
            target={"chat_id": DEFAULT_CHAT, "text": "Старый сторож"})
        from services import shop_auction as auction
        from services import shop_claims as claims
        key = claims.personality_key(DEFAULT_CHAT)
        stack.shop_store.insert_replacement(auction.Replacement(
            replacement_id=auction.replacement_id_for(
                active_personality.order_id, key),
            resource_key=key, kind=auction.KIND_REPLACE,
            new_order_id=active_personality.order_id,
            new_user_id=buyer, new_bid_xtr=200,
            replaced_order_id=replaced_task.order_id,
            replaced_user_id=buyer, replaced_bid_xtr=100,
            replaced_revision=1, state=auction.STATE_APPLIED,
            snapshot={"holder_order_id": replaced_task.order_id},
            created_at=int(NOW.timestamp()), updated_at=int(NOW.timestamp())))
        personality_effect_module.set_default_effect(
            _SnapshotEffect({active_personality.order_id}))
        task_effect_module.set_default_effect(
            _SnapshotEffect({active_task.order_id, indefinite_task.order_id}))
        moderation_effect_module.set_default_effect(
            _SnapshotEffect({active_moderation.order_id}))

        await _send_command(dispatcher, stack, "/shop", buyer, 400)
        home = _last_sent(stack)
        home_id = home["message_id"]
        _record(checks, views, "home_active_chat_services", home,
                ok=("⚡ <b>Активные услуги чата</b>" in home["text"]
                    and "Пират" in home["text"]
                    and "Каждое утро присылай новости" in home["text"]
                    and "Присылай сводку по пятницам" in home["text"]
                    and "бессрочно" in home["text"].lower()
                    and "мут" in home["text"].lower()
                    and "Лёха" in home["text"]
                    and "Аватар" in home["text"]
                    and "Напомни полить цветы" not in home["text"]
                    and "Старый сторож" not in home["text"]),
                detail=home["text"])

        await _press(run, dispatcher, stack, home, "sp:active", buyer,
                     home_id)
        active = _last_sent(stack)
        _record(checks, views, "my_active_services", active,
                ok=("⏳ <b>Мои активные услуги</b>" in active["text"]
                    and "Пират" in active["text"]
                    and "Каждое утро присылай новости" in active["text"]
                    and "мут" in active["text"].lower()
                    and "Напомни полить цветы" not in active["text"]
                    and "Аватар" not in active["text"]),
                detail=active["text"])
        await _press(run, dispatcher, stack, home, "sp:mine", buyer, home_id)
        purchases = _last_sent(stack)
        _record(checks, views, "my_purchases", purchases,
                ok=("🧾 <b>Мои покупки</b>" in purchases["text"]
                    and "Пират" in purchases["text"]
                    and "Напомни полить цветы" in purchases["text"]
                    and "Напомни полить цветы" in purchases["text"]),
                detail=purchases["text"])
        checks.append({
            "check": "my_purchases.completed_task_terminal",
            "ok": any("Напомни полить цветы" in line
                      and "Выполнено" in line
                      for line in purchases["text"].splitlines()),
            "detail": purchases["text"],
        })
        checks.append({
            "check": "my_purchases.replaced_service_label",
            "ok": any("Старый сторож" in line
                      and "Заменена новой услугой" in line
                      and "Выполнено" not in line
                      for line in purchases["text"].splitlines()),
            "detail": purchases["text"],
        })
        await _press(run, dispatcher, stack, home, "sp:hist", buyer, home_id)
        history = _last_edit(stack)
        _record(checks, views, "service_history", history,
                ok=("📜 <b>История услуг</b>" in history["text"]
                    and "Напомни полить цветы" in history["text"]),
                detail=history["text"])
        await _press(run, dispatcher, stack, history, "sp:home", buyer,
                     home_id)
        home = _last_edit(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:p:task", buyer,
                     home_id)
        free_task_card = _last_edit(stack)
        _record(checks, views, "free_task_card", free_task_card,
                ok=("📋 <b>Поручения</b>" in free_task_card["text"]
                    and any("Бесплатно" in line and "★" not in line
                            for line in free_task_card["text"].splitlines())
                    and "50 ★" not in free_task_card["text"]),
                detail=free_task_card["text"])
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        personality_effect_module.set_default_effect(None)
        task_effect_module.set_default_effect(None)
        moderation_effect_module.set_default_effect(None)
        await stack.close()
        reset_panel_state()


async def scenario_clarification(tmp: Path, run, checks, views):
    stack = await _build(tmp, values=paid_values())
    panel_handler.setup_shop_panel(stack.service)
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "needs_clarification": False,
    })
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=FrozenIntentLLM(payload), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    buyer = DEFAULT_BUYER
    try:
        await _send_command(dispatcher, stack, "/shop", buyer, 500)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:p:moderation",
                     buyer, home_id)
        card = _last_edit(stack)
        start = next(d for d in _data(card)
                     if d.startswith("sp:start:moderation:"))
        await _press(run, dispatcher, stack, card, start, buyer, home_id)
        prompt = _last_sent(stack)
        # Real user reply to the bot's live prompt: missing target.
        from aiogram.types import Chat, Message, Update, User
        bot_msg = Message(
            message_id=int(prompt["message_id"]), date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup",
                      title="Виртуальный чат (симулятор)"),
            from_user=User(id=int(stack.bot.id), is_bot=True,
                           first_name="Adminbot", username="adminbot"),
            text="prompt")
        message = Message(
            message_id=501, date=NOW,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup",
                      title="Виртуальный чат (симулятор)"),
            from_user=User(id=int(buyer), is_bot=False,
                           first_name="Покупатель", username="buyer"),
            text="замути на час", reply_to_message=bot_msg)
        await dispatcher.feed_update(
            stack.bot, Update(update_id=990_501, message=message))
        clar = _last_edit(stack)
        _record(checks, views, "moderation_clarification_target", clar,
                ok=("Кого замутить? Напиши ник, @username или ID — или "
                    "ответь на его сообщение." in clar["text"]
                    and "На какой срок" not in clar["text"]),
                detail=clar["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, buyer).token
        await _press(run, dispatcher, stack, clar, f"sp:ix:{token}",
                     buyer, home_id)
        cancelled = _last_edit(stack)
        _record(checks, views, "moderation_clarification_cancel", cancelled,
                ok="Оформление отменено" in cancelled["text"],
                detail=cancelled["text"])
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()


async def scenario_vote_publication(tmp: Path, run, checks, views):
    """Published moderation/personality_vote control messages for owner-free."""
    access = RoleAccess({DEFAULT_OWNER: {
        "is_global_admin": True, "global_admin_acl": True}})
    values = paid_values()
    values["shop.products.moderation.pricing_mode"] = "tiers"
    values["shop.products.moderation.tiers"] = [{
        "tier_id": "hour", "name": "Час", "duration_seconds": 3600,
        "price_xtr": 75, "order": 0}]
    values["shop.moderation.actions.mute.pricing_mode"] = "tiers"
    values["shop.products.personality_vote.pricing_mode"] = "tiers"
    values["shop.products.personality_vote.tiers"] = [{
        "tier_id": "hour", "name": "Час", "duration_seconds": 3600,
        "price_xtr": 5, "order": 0}]
    stack = await _build(tmp, values=values, access=access)
    async def _owner_admin(user_id, chat_id=None):
        return int(user_id) == int(DEFAULT_OWNER)
    stack.service.grants.is_global_admin = _owner_admin
    panel_handler.setup_shop_panel(stack.service)
    run.attach_session(stack.session)
    stack.run_log = run
    owner = DEFAULT_OWNER
    try:
        await sim_purchase(
            stack, ProductKey.MODERATION, buyer=owner, price=0,
            duration_seconds=3600,
            target=moderation_target(duration_seconds=3600))
        await stack.run_shop_worker()
        mod_msg = next(
            (m for m in reversed(stack.session.messages)
             if "Одобрено, если «За» больше «Против»." in str(m.get("text"))),
            None)
        _record(checks, views, "published_moderation_owner_free", mod_msg,
                ok=(mod_msg is not None
                    and "Бесплатно. Одобрено, если «За» больше «Против»."
                        in mod_msg["text"]
                    and "75 ★" not in mod_msg["text"]
                    and "Для вас бесплатно" not in mod_msg["text"]),
                detail=(mod_msg or {}).get("text", "message missing"))
        await sim_purchase(
            stack, ProductKey.PERSONALITY_VOTE, buyer=owner, price=0,
            duration_seconds=3600,
            target=personality_target(
                text="Отвечать исключительно стихами",
                chat_id=DEFAULT_CHAT))
        await stack.run_shop_worker()
        vote_msg = next(
            (m for m in reversed(stack.session.messages)
             if "Предложение новой личности" in str(m.get("text"))),
            None)
        _record(checks, views, "published_personality_vote_owner_free",
                vote_msg,
                ok=(vote_msg is not None
                    and "Бесплатно." in vote_msg["text"]
                    and "5 ★" not in vote_msg["text"]
                    and "Для вас бесплатно" not in vote_msg["text"]
                    and "неизменяемый" not in vote_msg["text"]
                    and "победившая ревизия" not in vote_msg["text"]
                    and "Голосование открытое" in vote_msg["text"]),
                detail=(vote_msg or {}).get("text", "message missing"))
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        await stack.close()
        reset_panel_state()


async def scenario_avatar_owner_free(tmp: Path, run, checks, views):
    """Owner-free avatar preview from both legacy /shop avatar and panel."""
    from aiogram import Dispatcher
    from aiogram.types import Chat, Message, PhotoSize, Update, User
    from handlers import shop as shop_handler
    from handlers.shop_avatar import setup_avatar_shop
    from services.shop_avatar_effect import AvatarPurchaseService
    from tests.test_shop_avatar_effect import (
        FakeProfile,
        PNG as AVATAR_PNG,
    )

    access = RoleAccess({DEFAULT_OWNER: {
        "is_global_admin": True, "global_admin_acl": True}})
    stack = await _build(tmp, values=paid_values(), access=access)
    panel_handler.setup_shop_panel(stack.service)
    shop_handler.setup_shop(stack.service)
    profile = FakeProfile()
    avatar_service = AvatarPurchaseService(
        shop=stack.service, store=stack.avatar_store,
        assets=stack.avatar_assets, profile=profile, db=stack.db,
        now_fn=lambda: stack.now)
    setup_avatar_shop(avatar_service)
    stack.session.register_file(
        "avatar-photo-1", AVATAR_PNG, file_path="upload/avatar.png",
        mime="image/png")
    run.attach_session(stack.session)
    stack.run_log = run
    owner = DEFAULT_OWNER
    try:
        panel_handler.shop_panel_router._parent_router = None
        shop_handler.shop_router._parent_router = None
        dispatcher = Dispatcher()
        dispatcher.include_router(panel_handler.shop_panel_router)
        dispatcher.include_router(shop_handler.shop_router)

        def _photo_msg(message_id: int, *, caption: str = "") -> Message:
            return Message(
                message_id=int(message_id), date=NOW,
                chat=Chat(id=DEFAULT_CHAT, type="supergroup",
                          title="Виртуальный чат (симулятор)"),
                from_user=User(id=int(owner), is_bot=False,
                               first_name="Владелец", username="owner"),
                caption=caption,
                photo=[PhotoSize(file_id="avatar-photo-1",
                                 file_unique_id="avatar-uniq-1",
                                 width=640, height=640)])

        # Entry 1: legacy /shop avatar 1 with a real photo attachment.
        legacy = _photo_msg(600, caption="/shop avatar 1")
        await dispatcher.feed_update(
            stack.bot, Update(update_id=600, message=legacy))
        sent = stack.session.messages[-1] if stack.session.messages else None
        if sent is not None:
            # The virtual session records media captions in its own message
            # list; mirror that real caption as a viewer message event.
            run.event("message_sent", source="telegram_media",
                      chat_id=DEFAULT_CHAT, message_id=sent["message_id"],
                      text=sent["text"])
        _record(checks, views, "legacy_avatar_preview_owner_free", sent,
                ok=(sent is not None
                    and "Стоимость: Бесплатно." in sent["text"]
                    and "Срок: 1 ч." in sent["text"]
                    and "ч.." not in sent["text"]
                    and "80 ★" not in sent["text"]
                    and "Для вас бесплатно" not in sent["text"]),
                detail=(sent or {}).get("text", "message missing"))

        # Entry 2: panel avatar preview (image sent to the open checkout).
        await _send_command(dispatcher, stack, "/shop", owner, 601)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:p:avatar", owner,
                     home_id)
        card = _last_edit(stack)
        start = next(d for d in _data(card)
                     if d.startswith("sp:start:avatar:"))
        await _press(run, dispatcher, stack, card, start, owner, home_id)
        prompt = _last_sent(stack)
        photo_update = Update(update_id=602,
                              message=_photo_msg(602, caption=""))
        # Bind bot explicitly for the real handler.
        photo_update.message._bot = stack.bot
        await dispatcher.feed_update(stack.bot, photo_update)
        latest = (_last_edit(stack) if stack.session.edited_messages
                  and stack.session.edited_messages[-1].get("message_id")
                  else _last_sent(stack))
        # An avatar with no preselected term may ask for the term first.
        if "Выбери срок" in latest["text"]:
            option = next(d for d in _data(latest)
                          if d.startswith("sp:nd:"))
            await _press(run, dispatcher, stack, latest, option, owner,
                         home_id)
            latest = _last_edit(stack)
        last_msg = stack.session.messages[-1]["text"] if stack.session.messages else ""
        last_edit = (stack.session.edited_messages[-1].get("text", "")
                     if stack.session.edited_messages else "")
        panel_text = "\n".join(part for part in (last_msg, last_edit) if part)
        _record(checks, views, "panel_avatar_preview_owner_free", latest,
                ok=("Стоимость: Бесплатно" in panel_text
                    and "80 ★" not in panel_text
                    and "Для вас бесплатно" not in panel_text),
                detail=panel_text)
        run.finish("PASS" if all(c["ok"] for c in checks) else "FAIL",
                   virtual_state=stack.session.export_state())
    finally:
        setup_avatar_shop(None)
        shop_handler.setup_shop(None)
        await stack.close()
        reset_panel_state()


async def _run_scenario(label, fn, *, seed=12):
    tmp = Path(tempfile.mkdtemp(prefix=f"shopux-{label}-"))
    run = _start(label, seed=seed)
    checks: list[dict] = []
    views: dict[str, dict] = {}
    await fn(tmp, run, checks, views)
    loaded = load_view(run.run_id, root=RAW_RUNS)
    html = render_run(loaded, "http://127.0.0.1:8760")
    html_path = RENDER_DIR / f"{run.run_id}.html"
    html_path.write_text(html, encoding="utf-8")
    verdict = "PASS" if all(c["ok"] for c in checks) else "FAIL"
    return {
        "run_id": run.run_id,
        "scenario": f"shop-visual-shopux-{label}",
        "verdict": verdict,
        "checks": checks,
        "views": views,
        "html": str(html_path.relative_to(EVIDENCE)),
    }


async def main() -> int:
    import subprocess
    candidate = subprocess.check_output(
        ["git", "-C", str(WORKTREE), "rev-parse", "HEAD"],
        text=True).strip()
    candidate_dirty = bool(subprocess.check_output(
        ["git", "-C", str(WORKTREE), "status", "--porcelain"],
        text=True).strip())
    runs = []
    for label, fn in (
            ("paid-member", scenario_paid_member),
            ("owner-free", scenario_owner_free),
            ("disabled-unavailable", scenario_disabled_unavailable),
            ("active-history", scenario_active_history),
            ("clarification", scenario_clarification),
            ("vote-publication", scenario_vote_publication),
            ("avatar-owner-free", scenario_avatar_owner_free)):
        runs.append(await _run_scenario(label, fn))
    verdict = "PASS" if all(
        run["verdict"] == "PASS" and all(c["ok"] for c in run["checks"])
        for run in runs) else "FAIL"
    manifest = {"runs": [
        {"run_id": r["run_id"], "scenario": r["scenario"],
         "verdict": r["verdict"], "html": r["html"],
         "visible_probes": [
             "🧠 Личность", "📋 Поручения", "⚖️ Модерация",
             "👤 Аватар", "🎨 Генерации", "Мои покупки",
             "История услуг", "Мои активные услуги", "Закрыть"]}
        for r in runs]}
    (JSON_DIR / "rendered_runs.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    result = {
        "verdict": verdict,
        "runs": runs,
        "candidate": candidate,
        "candidate_dirty": candidate_dirty,
        "simulator": (
            "tests/support/virtual_telegram_sim.py + "
            "tests/support/virtual_telegram_log.py"),
        "viewer": "tools/virtual_sim_viewer/render.py",
        "note": (
            "Local isolated populated virtual Telegram simulator/viewer; "
            "NOT official Telegram / NOT production. External Telegram "
            "updates/state and Stars are simulated; product handlers, catalog, "
            "pricing, panel/session stores and real order services are product "
            "code."),
    }
    (JSON_DIR / "telegram_shop_copy_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    lines = []
    for run in runs:
        for c in run["checks"]:
            lines.append(
                ("PASS " if c["ok"] else "FAIL ")
                + f"{run['scenario']}:{c['check']}"
                + ("" if c["ok"] else f" :: {str(c.get('detail'))[:300]}"))
    lines.append(
        f"verdict={verdict} runs={len(runs)} "
        f"checks={sum(len(r['checks']) for r in runs)} "
        f"failed={sum(1 for r in runs for c in r['checks'] if not c['ok'])}")
    (EVIDENCE / "checks" / "telegram_shop_copy.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": verdict,
        "runs": [r["run_id"] for r in runs],
        "failed": [
            (r["scenario"], c["check"])
            for r in runs for c in r["checks"] if not c["ok"]],
    }, ensure_ascii=False))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
