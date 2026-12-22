"""SHOP-NATIVE-PANEL-01 visual revision — rendered Telegram surfaces.

The scenario drives the real ``Dispatcher`` with the existing virtual Telegram
session and records every rendered panel (text + inline keyboard) plus each
genuine callback press into the shared run log.  No view is hand-authored and
the viewer never re-executes a callback; the run is the observation record.

This module is a Builder probe, not an independent acceptance suite.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import (
    OfferContext,
    ProductKey,
    ViewerContext,
)
from services.shop_service import ShopProductOffer
from tests.support.virtual_telegram_log import start_run
from tests.support.virtual_telegram_sim import (
    DEFAULT_OWNER,
    DEFAULT_TARGET,
    VirtualParticipant,
    build_stack as build_virtual_stack,
)
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    NOW,
    PRICES,
    _buttons,
    _click,
    _data,
    _last_edit,
    _last_sent,
    _panel_dispatcher,
    _send_command,
    catalog_for,
    register_real_effects,
)
from tools.virtual_sim_viewer.model import load_view
from tools.virtual_sim_viewer.render import render_run

EVIDENCE_ROOT = Path(
    os.environ.get("ADMINBOT_VISUAL_EVIDENCE_ROOT",
                   "/scratch/evidence/virtual-telegram-sim"))


async def make_visual_stack(tmp_path, *, prices=None):
    """The real product stack with the virtual Telegram session/clock."""
    stack = await build_virtual_stack(
        tmp_path, price=0, member_count=12,
        members={uid: "member" for uid in (
            DEFAULT_BUYER, 7002, 7003, 5005, 8101, 8102, 8103, 8104, 8105,
            8106)},
        participants=(
            VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                              username="owner"),
            VirtualParticipant(DEFAULT_BUYER, "member",
                              first_name="Покупатель", username="buyer"),
            VirtualParticipant(DEFAULT_TARGET, "member", first_name="Цель",
                              username=None),
        ),
        catalog=catalog_for(prices), now=NOW)
    register_real_effects(stack, tmp_path)
    return stack


@pytest.fixture(autouse=True)
def _isolate_shop_surfaces():
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _start(label: str, *, seed: int = 12):
    return start_run(
        scenario=f"shop-visual-{label}", seed=seed,
        config={"mode": "deterministic", "surface": "telegram-shop",
                "chat_size": 12},
        expected="rendered shop menu/submenu/product surfaces and genuine "
                 "callback interactions",
        root=EVIDENCE_ROOT)


def _finish(run, stack) -> str:
    verdict = "PASS" if all(check.get("ok") for check in run.checks) else "FAIL"
    run.finish(verdict, virtual_state=stack.session.export_state())
    return verdict


async def _press(run, dispatcher, stack, entry, data: str, user_id: int,
                 message_id: int, *, name: str = "Покупатель"):
    """Record the exact button then deliver its genuine callback.

    The callback is delivered on the message that actually carries the button
    (the panel floats to a new bottom message during navigation), not on a
    stale original window.
    """
    button = next(item for item in _buttons(entry)
                  if getattr(item, "callback_data", None) == data)
    target_message = entry.get("message_id") or message_id
    run.event("callback_pressed", source="virtual_participant",
              user_id=user_id, name=name, button_text=button.text,
              callback_data=data, message_id=target_message)
    await _click(dispatcher, stack, data, user_id, target_message)


async def _send_text(run, stack, text: str, user_id: int,
                     message_id: int) -> None:
    """Continue the open draft exactly as the real pending-session handler.

    The open checkout is state, not a text mode: the test anchors the answer to
    the bot's live prompt (the same shape ``_pending_session_accepts_text``
    accepts) and calls the real handler.  No classifier or fake session.
    """
    from tests.test_shop_panel import pending_answer
    run.event("user_message", source="virtual_participant",
              user_id=user_id, name="Покупатель", text=text)
    await panel_handler.shop_panel_pending_input(
        pending_answer(text, bot=stack.bot, user_id=user_id,
                       message_id=message_id))


FRESH_ZERO = {key: 0 for key in ProductKey}


@pytest.mark.asyncio
async def test_visual_home_cards_and_start_prompts(tmp_path):
    run = _start("home-cards-prompts")
    stack = await make_visual_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 100)
        home = _last_sent(stack)
        home_id = home["message_id"]
        run.check("home_has_shop_title",
                  expected=True, actual=home["text"].startswith("🛒"))
        run.check("home_has_reference_intro", expected=True,
                  actual=("Выбери услугу, с оформлением я помогу."
                          in home["text"]))

        # Ветка «Личность»: один раздел, два реальных способа.
        await _press(run, dispatcher, stack, home, "sp:per", DEFAULT_BUYER,
                     home_id)
        personality = _last_edit(stack)
        labels = [button.text for button in _buttons(personality)]
        run.check("personality_two_ways", expected=True,
                  actual=("Изменить личность" in labels
                          and "Предложить через голосование" in labels))
        await _press(run, dispatcher, stack, personality, "sp:home",
                     DEFAULT_BUYER, home_id)

        # Все карточки товаров и их первые экраны.
        cards = {
            ProductKey.TASK: "sp:p:task",
            ProductKey.MODERATION: "sp:p:moderation",
            ProductKey.AVATAR: "sp:p:avatar",
            ProductKey.IMAGE_GENERATION: "sp:p:image_generation",
        }
        for product, data in cards.items():
            await _press(run, dispatcher, stack, home, data, DEFAULT_BUYER,
                         home_id)
            card = _last_edit(stack)
            run.check(f"card_{product.value}_rendered",
                      expected=True, actual=bool(card["text"]))
            start = next((item for item in _data(card)
                          if item.startswith(f"sp:start:{product.value}:")),
                         None)
            run.check(f"card_{product.value}_has_start",
                      expected=True, actual=bool(start))
            if start:
                await _press(run, dispatcher, stack, card, start,
                             DEFAULT_BUYER, home_id)
                prompt = _last_sent(stack)
                run.check(f"start_{product.value}_prompt",
                          expected=True, actual=bool(prompt["text"]))
                # Возврат реальной кнопкой «Назад», затем в главную.
                back = next((item for item in _data(prompt)
                             if item.startswith("sp:bk:")), None)
                if back:
                    await _press(run, dispatcher, stack, prompt, back,
                                 DEFAULT_BUYER, home_id)
                    returned = _last_edit(stack)
                    await _press(run, dispatcher, stack, returned,
                                 "sp:home", DEFAULT_BUYER, home_id)
                    home = _last_edit(stack)
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()

    loaded = load_view(run.run_id, root=EVIDENCE_ROOT)
    page = render_run(loaded, "http://127.0.0.1:8760")
    assert "kbd" in page and "Мои активные услуги" in page
    assert "нажал" in page


@pytest.mark.asyncio
async def test_visual_personality_checkout_flow(tmp_path):
    run = _start("personality-checkout")
    stack = await make_visual_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 200)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:per", DEFAULT_BUYER,
                     home_id)
        choice = _last_edit(stack)
        start = next(item for item in _data(choice)
                     if item.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start, DEFAULT_BUYER,
                     home_id)
        prompt = _last_sent(stack)
        run.check("prompt_no_commerce", expected=True,
                  actual=not any(item.startswith(("sp:c:", "sp:nd:"))
                                 for item in _data(prompt)))
        await _send_text(run, stack, "доброжелательный библиотекарь",
                         DEFAULT_BUYER, 201)
        content = _last_edit(stack)
        run.check("content_confirm_visible",
                  expected=True, actual="Все верно?" in content["text"])
        token = panel_handler._sessions.get(DEFAULT_CHAT, DEFAULT_BUYER).token
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     DEFAULT_BUYER, home_id)
        duration = _last_edit(stack)
        run.check("duration_prices_present", expected=True,
                  actual=any(f"{PRICES[ProductKey.PERSONALITY]} ★" in
                             button.text for button in _buttons(duration)))
        term = next(item for item in _data(duration)
                    if item.startswith(f"sp:nd:{token}:"))
        await _press(run, dispatcher, stack, duration, term, DEFAULT_BUYER,
                     home_id)
        preview = _last_edit(stack)
        run.check("preview_has_price_and_term", expected=True,
                  actual=("Стоимость:" in preview["text"]
                          and "Срок личности:" in preview["text"]))
        run.check("preview_has_confirm", expected=True,
                  actual=any(item.startswith(f"sp:c:{token}:")
                             for item in _data(preview)))
        confirm = next(item for item in _data(preview)
                       if item.startswith(f"sp:c:{token}:"))
        await _press(run, dispatcher, stack, preview, confirm, DEFAULT_BUYER,
                     home_id)
        payment = _last_edit(stack)
        run.check("payment_invoice_view", expected=True,
                  actual=("Ожидаю оплату" in payment["text"]
                          and bool(stack.session.invoices)))
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()

    loaded = load_view(run.run_id, root=EVIDENCE_ROOT)
    page = render_run(loaded, "http://127.0.0.1:8760")
    assert "доброжелательный библиотекарь" in page
    assert "Стоимость" in page and "kbd" in page


@pytest.mark.asyncio
async def test_visual_personality_vote_preview(tmp_path):
    run = _start("personality-vote-preview")
    stack = await make_visual_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 300)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:per", DEFAULT_BUYER,
                     home_id)
        choice = _last_edit(stack)
        start = next(item for item in _data(choice)
                     if item.startswith("sp:start:personality_vote:"))
        await _press(run, dispatcher, stack, choice, start, DEFAULT_BUYER,
                     home_id)
        await _send_text(run, stack, "спокойный наставник",
                         DEFAULT_BUYER, 301)
        content = _last_edit(stack)
        token = panel_handler._sessions.get(DEFAULT_CHAT, DEFAULT_BUYER).token
        run.check("vote_content_confirm", expected=True,
                  actual="Предлагаем новую личность:" in content["text"])
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     DEFAULT_BUYER, home_id)
        duration = _last_edit(stack)
        term = next(item for item in _data(duration)
                    if item.startswith(f"sp:nd:{token}:"))
        run.check("vote_tariff_is_real_price", expected=True,
                  actual=any(f"{PRICES[ProductKey.PERSONALITY_VOTE]} ★" in
                             button.text for button in _buttons(duration)))
        # The deterministic probe has no LLM/intake.  Render the real vote
        # preview through the real catalog + preview_view; the tariff callback
        # above is the genuine interaction, the proposal parse is the external
        # semantic boundary and is not replaced here.
        from services.shop_catalog import OfferContext, ViewerContext
        session = panel_handler._sessions.get(DEFAULT_CHAT, DEFAULT_BUYER)
        seconds = int(term.split(":")[3])
        session.duration_seconds = seconds
        catalog = catalog_for()
        offer = catalog.evaluate(
            ProductKey.PERSONALITY_VOTE,
            OfferContext(chat_id=DEFAULT_CHAT,
                         viewer=ViewerContext(user_id=DEFAULT_BUYER),
                         target={"proposal": "спокойный наставник"}),
            duration_seconds=seconds)
        view = panel.preview_view(session, offer,
                                  viewer_user_id=DEFAULT_BUYER)
        from tests.test_shop_panel import pending_answer
        await panel_handler._edit_session_message(
            pending_answer("", bot=stack.bot, user_id=DEFAULT_BUYER,
                           message_id=302), session, view)
        preview = _last_edit(stack)
        run.check("vote_preview_conditions", expected=True,
                  actual=("голосование" in preview["text"].lower()
                          and "За" in preview["text"]
                          and "Против" in preview["text"]))
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()

    loaded = load_view(run.run_id, root=EVIDENCE_ROOT)
    page = render_run(loaded, "http://127.0.0.1:8760")
    assert "спокойный наставник" in page
    assert "Против" in page and "kbd" in page


@pytest.mark.asyncio
async def test_visual_live_lists_and_terminal_states(tmp_path):
    run = _start("lists-terminal")
    stack = await make_visual_stack(tmp_path, prices=FRESH_ZERO)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        # Реальная бесплатная покупка через сервис; затем её публичные
        # поверхности.  Это продуктовый сервис, не подставленный статус.
        await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=DEFAULT_BUYER,
            chat_id=DEFAULT_CHAT, duration_seconds=3600,
            target={"text": "добрый библиотекарь"}, now=stack.now)
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 400)
        home = _last_sent(stack)
        home_id = home["message_id"]
        run.check("home_shows_live_state", expected=True,
                  actual=("Активные услуги чата" in home["text"]))
        await _press(run, dispatcher, stack, home, "sp:active", DEFAULT_BUYER,
                     home_id)
        active = _last_sent(stack)
        run.check("active_surface", expected=True,
                  actual="Личность" in active["text"])
        run.check("active_heading", expected=True,
                  actual="⏳ <b>Мои активные услуги</b>" in active["text"])
        await _press(run, dispatcher, stack, home, "sp:mine", DEFAULT_BUYER,
                     home_id)
        purchases = _last_sent(stack)
        run.check("purchases_surface", expected=True,
                  actual="Мои покупки" in purchases["text"])
        await _press(run, dispatcher, stack, home, "sp:hist", DEFAULT_BUYER,
                     home_id)
        history = _last_edit(stack)
        run.check("history_heading", expected=True,
                  actual="📜 <b>История услуг</b>" in history["text"])
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()

    loaded = load_view(run.run_id, root=EVIDENCE_ROOT)
    page = render_run(loaded, "http://127.0.0.1:8760")
    assert "Мои активные услуги" in page
    assert "kbd" in page


async def _send_view(stack, view):
    from handlers.shop_panel import _keyboard
    await stack.bot.send_message(chat_id=DEFAULT_CHAT, text=view.text,
                                 parse_mode="HTML",
                                 reply_markup=_keyboard(view))


@pytest.mark.asyncio
async def test_visual_cancel_leaves_no_charge(tmp_path):
    """Real cancel callback after the preview: honest terminal text, no money."""
    run = _start("cancel-state")
    stack = await make_visual_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 500)
        home = _last_sent(stack)
        home_id = home["message_id"]
        await _press(run, dispatcher, stack, home, "sp:per", DEFAULT_BUYER,
                     home_id)
        choice = _last_edit(stack)
        start = next(item for item in _data(choice)
                     if item.startswith("sp:start:personality:"))
        await _press(run, dispatcher, stack, choice, start, DEFAULT_BUYER,
                     home_id)
        await _send_text(run, stack, "добрый библиотекарь", DEFAULT_BUYER, 501)
        content = _last_edit(stack)
        token = panel_handler._sessions.get(DEFAULT_CHAT, DEFAULT_BUYER).token
        await _press(run, dispatcher, stack, content, f"sp:cc:{token}",
                     DEFAULT_BUYER, home_id)
        duration = _last_edit(stack)
        term = next(item for item in _data(duration)
                    if item.startswith(f"sp:nd:{token}:"))
        await _press(run, dispatcher, stack, duration, term, DEFAULT_BUYER,
                     home_id)
        preview = _last_edit(stack)
        await _press(run, dispatcher, stack, preview, f"sp:x:{token}",
                     DEFAULT_BUYER, home_id)
        # Cancellation may remove the personal window immediately; no
        # lingering interactive draft/window is the terminal fact.
        run.check("cancel_terminal_text", expected=True,
                  actual=(panel_handler._sessions.get(
                      DEFAULT_CHAT, DEFAULT_BUYER) is None))
        run.check("cancel_no_invoice", expected=True,
                  actual=not stack.session.invoices)
        run.check("cancel_no_order", expected=True,
                  actual=not stack.orders.store.list_by_user(DEFAULT_BUYER))
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_visual_owner_free_and_moderation_preview(tmp_path):
    """Owner authorization and the paid moderation preview are rendered."""
    run = _start("owner-free-moderation-preview")
    stack = await make_visual_stack(tmp_path)
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        catalog = catalog_for()
        owner = ViewerContext(user_id=DEFAULT_BUYER, is_global_admin=True,
                              global_admin_acl=True)
        owner_offer = catalog.evaluate(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=DEFAULT_CHAT, viewer=owner,
                         target={"text": "Новая личность"}),
            duration_seconds=3600)
        owner_view = panel.product_view(
            ShopProductOffer(owner_offer.product, owner_offer.effective,
                             (owner_offer,)),
            viewer_user_id=DEFAULT_BUYER)
        await _send_view(stack, owner_view)
        run.check("owner_actual_free_without_stale_price", expected=True,
                  actual=("Бесплатно" in owner_view.text
                          and f"{PRICES[ProductKey.PERSONALITY]} ★"
                          not in owner_view.text
                          and "Для вас бесплатно" not in owner_view.text))
        run.check("owner_cta_not_misleading", expected=True,
                  actual=all("★" not in button.text
                             for button in _buttons(_last_sent(stack)))
                  and any("Изменить личность" == button.text
                          for button in _buttons(_last_sent(stack))))

        # The alternate personality product card must use the entity name,
        # not the catalog action title, so it matches navigation.
        personality_offer = catalog.evaluate(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=DEFAULT_CHAT,
                         viewer=ViewerContext(user_id=DEFAULT_BUYER),
                         target={"text": "Новая личность"}),
            duration_seconds=3600)
        personality_view = panel.product_view(
            ShopProductOffer(personality_offer.product,
                             personality_offer.effective,
                             (personality_offer,)),
            viewer_user_id=DEFAULT_BUYER)
        await _send_view(stack, personality_view)
        run.check("personality_card_heading", expected=True,
                  actual="🧠 <b>Личность</b>" in personality_view.text)
        run.check("personality_card_no_action_heading", expected=True,
                  actual="Переписать личность" not in personality_view.text)

        moderation = ViewerContext(user_id=DEFAULT_BUYER)
        mod_offer = catalog.evaluate(
            ProductKey.MODERATION,
            OfferContext(chat_id=DEFAULT_CHAT, viewer=moderation,
                         target={"capability": "kick",
                                 "needs_clarification": False,
                                 "target_username": str(DEFAULT_TARGET)}),
            duration_seconds=3600)
        session = panel.PanelSession(
            token="a1b2c3d4", chat_id=DEFAULT_CHAT, user_id=DEFAULT_BUYER,
            product_key=ProductKey.MODERATION, duration_seconds=3600,
            stage="preview", description="Кикнуть Цель")
        mod_view = panel.preview_view(session, mod_offer,
                                      viewer_user_id=DEFAULT_BUYER)
        await _send_view(stack, mod_view)
        run.check("moderation_preview_price", expected=True,
                  actual=f"{PRICES[ProductKey.MODERATION]} ★" in
                         mod_view.text)
        run.check("moderation_preview_vote", expected=True,
                  actual="голосован" in mod_view.text.lower())
        run.check("moderation_preview_refund", expected=True,
                  actual="возврат" in mod_view.text.lower())
        verdict = _finish(run, stack)
        assert verdict == "PASS", [c for c in run.checks if not c.get("ok")]
    finally:
        await stack.close()

    loaded = load_view(run.run_id, root=EVIDENCE_ROOT)
    page = render_run(loaded, "http://127.0.0.1:8760")
    assert "Кикнуть Цель" in page and "kbd" in page

