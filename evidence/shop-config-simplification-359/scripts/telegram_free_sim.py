#!/usr/bin/env python3
"""Local isolated Telegram simulator / natural-panel check for 2.58.359.

Drives the real aiogram Dispatcher + shop panel + canonical semantic intake
through the existing virtual Telegram simulator. Only external Telegram state
and the model response at the semantic boundary are simulated; product
handlers, catalog, order/vote stores and free checkout are real.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import timezone
from pathlib import Path
from types import SimpleNamespace

EVIDENCE = Path(__file__).resolve().parents[1]
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(WORKTREE))
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
RAW_RUNS = EVIDENCE / "raw" / "telegram-sim-runs"
RENDER_DIR = EVIDENCE / "raw" / "telegram-render"
JSON_DIR = EVIDENCE / "json"
for _d in (RAW_RUNS, RENDER_DIR, JSON_DIR):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["ADMINBOT_VISUAL_EVIDENCE_ROOT"] = str(RAW_RUNS)

from aiogram.types import Chat, Message, Update, User  # noqa: E402

from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as votes_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from tests.support.virtual_semantic import seed_identity_directory  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack as build_virtual_stack,
)
from tests.test_shop_acceptance_virtual_e2e import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    NOW,
    catalog_for,
    register_real_effects,
    settings_values,
)
from tests.test_shop_visual_now import (  # noqa: E402
    _buttons,
    _data,
    _last_edit,
    _last_sent,
    _panel_dispatcher,
    _press,
    _send_command,
    _start,
)
from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402


class FrozenIntentLLM:
    """Deterministic labelled semantic boundary fixture for this test only."""

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls: list = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


def reset_panel_state() -> None:
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def catalog_values() -> dict:
    values = settings_values()
    values.update({
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 25, "order": 0},
            {"tier_id": "m2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 100, "order": 1},
        ],
        # Saved paid tariffs above remain; the free mode layer is active.
        "shop.products.moderation.payment_mode": "free",
        # Free personality/avatar keep saved paid tariffs; arbitrary natural
        # durations must still resolve without an exact matching tier.
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 100, "order": 0},
            {"tier_id": "p2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 500, "order": 1},
        ],
        "shop.products.personality.payment_mode": "free",
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 50, "order": 0},
        ],
        "shop.products.avatar.payment_mode": "free",
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.media_restrict.pricing_mode": "tiers",
    })
    return values


async def _send_reply(dispatcher, stack, *, text: str, user_id: int,
                      message_id: int, reply_to: int) -> None:
    """A real aiogram reply to the bot's live checkout prompt."""
    chat = Chat(id=DEFAULT_CHAT, type="supergroup",
                title="Виртуальный чат (симулятор)")
    bot_msg = Message(
        message_id=int(reply_to), date=NOW, chat=chat,
        from_user=User(id=int(stack.bot.id), is_bot=True,
                       first_name="Adminbot", username="adminbot"),
        text="prompt")
    message = Message(
        message_id=int(message_id), date=NOW, chat=chat,
        from_user=User(id=int(user_id), is_bot=False,
                       first_name="Покупатель", username="buyer"),
        text=text, reply_to_message=bot_msg)
    await dispatcher.feed_update(
        stack.bot, Update(update_id=int(message_id) + 700_000,
                          message=message))


async def main() -> int:
    reset_panel_state()
    tmp = Path(tempfile.mkdtemp(prefix="shop-cfg359-tg-"))
    run = _start("shop-cfg359-tg-free-moderation")
    checks: list[dict] = []
    views: dict[str, dict] = {}
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 15 * 60,
        "target_mention": "u5005", "needs_clarification": False,
    })
    participants = (
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(DEFAULT_TARGET, "member", first_name="Лёха",
                           username="u5005"),
    )
    stack = await build_virtual_stack(
        tmp, price=0, member_count=12,
        members={uid: "member" for uid in (
            DEFAULT_BUYER, DEFAULT_TARGET, 7002, 7003, 8101, 8102,
            8103, 8104, 8105, 8106)},
        participants=participants,
        catalog=catalog_for(values=catalog_values()), now=NOW)
    register_real_effects(stack, tmp)
    await seed_identity_directory(stack, participants, chat_id=DEFAULT_CHAT)
    llm = FrozenIntentLLM(payload)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm,
        db=stack.db, now_fn=lambda: stack.clock["now"])
    votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    run.attach_session(stack.session)
    stack.run_log = run
    try:
        # Real entry: /shop -> Модерация product card.
        await _send_command(dispatcher, stack, "/shop", DEFAULT_BUYER, 100)
        home = _last_sent(stack)
        home_id = home["message_id"]
        views["home"] = {
            "text": home["text"],
            "buttons": [b.text for b in _buttons(home)],
        }
        await _press(run, dispatcher, stack, home, "sp:p:moderation",
                     DEFAULT_BUYER, home_id)
        card = _last_edit(stack)
        card_text = card["text"]
        card_buttons = [b.text for b in _buttons(card)]
        card_data = _data(card)
        views["moderation_card_free"] = {
            "text": card_text, "buttons": card_buttons}
        from handlers.shop_panel import _duration_from_catalog
        from services.shop_catalog import ProductKey
        scoped_catalog = await stack.service.catalog_for(DEFAULT_CHAT)
        for product_key, label in (
                (ProductKey.PERSONALITY, "personality"),
                (ProductKey.AVATAR, "avatar")):
            eff = scoped_catalog.effective(product_key)
            duration_ok = _duration_from_catalog(
                None, product_key, 15 * 60, scoped_catalog) == 15 * 60
            checks.append({
                "check": f"telegram.natural_free_{label}_duration_with_saved_tiers",
                "ok": (duration_ok and eff.payment_mode == "free"
                       and len(eff.tiers) >= 1),
                "payment_mode": eff.payment_mode,
                "saved_tier_count": len(eff.tiers),
                "requested_seconds": 900,
            })
        checks.append({
            "check": "telegram.card_shows_simple_free_no_saved_tariffs",
            "ok": ("Стоимость: Бесплатно" in card_text
                   and "Тарифы:" not in card_text
                   and "Час · 1 час" not in card_text
                   and "День · 1 день" not in card_text
                   and "25 ★" not in card_text
                   and "100 ★" not in card_text
                   and "Для вас бесплатно" not in card_text),
            "text": card_text[:1200], "buttons": card_buttons,
        })
        start_candidates = [
            (data, label) for data, button, label in zip(
                card_data, _buttons(card), card_buttons)
            if data.startswith("sp:start:moderation:")]
        checks.append({
            "check": "telegram.card_has_single_free_vote_action",
            "ok": (len(start_candidates) == 1
                   and start_candidates[0][1] == "Начать голосование"
                   and "★" not in start_candidates[0][1]),
            "start_buttons": start_candidates,
        })
        if not start_candidates:
            raise AssertionError(f"no moderation start button: {card_data}")
        start_data = start_candidates[0][0]
        await _press(run, dispatcher, stack, card, start_data,
                     DEFAULT_BUYER, home_id)
        prompt = _last_sent(stack)
        prompt_id = prompt["message_id"]
        views["moderation_describe_prompt"] = {
            "text": prompt["text"],
            "buttons": [b.text for b in _buttons(prompt)],
        }
        checks.append({
            "check": "telegram.describe_prompt_visible",
            "ok": bool(prompt["text"]),
            "text": prompt["text"][:700],
        })

        # Natural user reply to the bot's live question, arbitrary 15 min term
        # absent from the saved paid tariff grid (only 1h/1d saved).
        await _send_reply(
            dispatcher, stack,
            text="замути @u5005 на 15 минут",
            user_id=DEFAULT_BUYER, message_id=101, reply_to=prompt_id)
        preview = _last_edit(stack)
        preview_text = preview["text"]
        preview_buttons = _buttons(preview)
        preview_labels = [b.text for b in preview_buttons]
        views["moderation_preview_free_15m"] = {
            "text": preview_text, "buttons": preview_labels}
        checks.append({
            "check": "telegram.preview_free_arbitrary_15m",
            "ok": ("Бесплатно" in preview_text
                   and ("15 мин" in preview_text or "15 минут" in preview_text)
                   and "25 ★" not in preview_text
                   and "100 ★" not in preview_text
                   and "★" not in "\n".join([preview_text, *preview_labels])),
            "text": preview_text[:1200], "buttons": preview_labels,
        })
        checks.append({
            "check": "telegram.preview_confirm_label_vote_free",
            "ok": any(label == "Начать голосование"
                      for label in preview_labels)
                  and not any("Оплатить" in label for label in preview_labels),
            "buttons": preview_labels,
        })
        confirm_data = next(
            (str(getattr(b, "callback_data", "") or "")
             for b in preview_buttons
             if str(getattr(b, "callback_data", "") or "").startswith(
                 "sp:ic:")), "")
        if not confirm_data:
            raise AssertionError("preview has no confirm callback")
        await _press(run, dispatcher, stack, preview, confirm_data,
                     DEFAULT_BUYER, prompt_id)
        done = _last_edit(stack)
        views["moderation_done_free"] = {
            "text": done["text"],
            "buttons": [b.text for b in _buttons(done)],
        }
        orders = stack.orders.store.list_by_user(DEFAULT_BUYER)
        checks.append({
            "check": "telegram.free_order_created",
            "ok": len(orders) == 1,
            "orders": [o.order_id for o in orders],
        })
        if orders:
            order = orders[0]
            quote = order.quote
            checks.append({
                "check": "telegram.free_order_zero_price_and_15m",
                "ok": (quote is not None
                       and int(quote.list_price_xtr or 0) == 0
                       and int(quote.actual_price_xtr or 0) == 0
                       and int(quote.duration_seconds or 0) == 900),
                "order_id": order.order_id,
                "status": str(order.status),
                "financial_state": str(order.financial_state),
                "list_price_xtr": getattr(quote, "list_price_xtr", None),
                "actual_price_xtr": getattr(quote, "actual_price_xtr", None),
                "duration_seconds": getattr(quote, "duration_seconds", None),
            })
            checks.append({
                "check": "telegram.no_invoice_sent",
                "ok": not stack.session.invoices,
                "invoices": list(stack.session.invoices),
            })
            await stack.run_shop_worker()
            votes = stack.vote_store.list_for_order(order.order_id)
            checks.append({
                "check": "telegram.free_moderation_vote_started",
                "ok": bool(votes) and stack.session.polls,
                "votes": [v.vote_id for v in votes],
                "polls": len(stack.session.polls),
                "vote_state": (str(votes[0].state) if votes else None),
            })
        verdict = ("PASS" if all(c["ok"] for c in checks) else "FAIL")
        run.check("telegram_free_moderation_natural_flow",
                  expected=True, actual=verdict == "PASS")
        run.finish(verdict, virtual_state=stack.session.export_state())
    except Exception as exc:      # noqa: BLE001 - durable FAIL evidence
        run.error(f"{exc.__class__.__name__}: {exc}")
        try:
            run.finish("FAIL", virtual_state=stack.session.export_state())
        except Exception:
            pass
        raise
    finally:
        await stack.close()
        reset_panel_state()

    loaded = load_view(run.run_id, root=RAW_RUNS)
    html = render_run(loaded, "http://127.0.0.1:8760")
    html_path = RENDER_DIR / f"{run.run_id}.html"
    html_path.write_text(html, encoding="utf-8")
    result = {
        "run_id": run.run_id,
        "scenario": "shop-cfg359-tg-free-moderation",
        "verdict": "PASS" if all(c["ok"] for c in checks) else "FAIL",
        "checks": checks,
        "views": views,
        "html": str(html_path.relative_to(EVIDENCE)),
        "simulator": (
            "tests/support/virtual_telegram_sim.py + "
            "tests/support/virtual_telegram_log.py"),
        "viewer": "tools/virtual_sim_viewer/render.py",
        "candidate": __import__("subprocess").check_output(
            ["git", "-C", str(WORKTREE), "rev-parse", "HEAD"],
            text=True).strip(),
        "candidate_dirty": bool(__import__("subprocess").check_output(
            ["git", "-C", str(WORKTREE), "status", "--porcelain"],
            text=True).strip()),
        "semantic_boundary": (
            "FrozenIntentLLM deterministic labelled fixture (no live LLM)"),
        "note": (
            "Local isolated virtual Telegram simulator; NOT official Telegram "
            "/ NOT production. External Telegram updates/state and the LLM "
            "semantic response are simulated; real handlers, catalog, free "
            "checkout, orders and vote publication are product code."),
    }
    (JSON_DIR / "telegram_free_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "run_id": run.run_id, "verdict": result["verdict"],
        "failed": [c for c in checks if not c["ok"]],
    }, ensure_ascii=False))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
