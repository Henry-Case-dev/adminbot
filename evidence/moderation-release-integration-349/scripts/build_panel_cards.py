#!/usr/bin/env python3
"""Candidate-bound Telegram-panel visual states for avatar and task.

Evidence-only tooling: imports the exact product worktree (read-only), runs the
real handlers/shop_panel.py + services/shop_panel.py + ShopPaymentService +
SQLite order store through the project's virtual Telegram test transport
(tests/test_shop_panel.py FakeBot/FakeCallback/FakeMessage), captures the actual
messages/keyboards produced by the product and renders a clearly labelled local
Telegram-like reconstruction (not the official Telegram client).

Candidate 574df719d: tier-priced avatar (5/15 stars) first real confirm click
from the rendered preview, plus changed price/tier/term stale negatives, and
task confirm/cancel/result states.

Writes only below this evidence directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
PRODUCT_ROOT = Path(os.environ.get(
    "EXEC_PRODUCT_ROOT", Path(__file__).resolve().parents[3])).resolve()
OUT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT_ROOT))

from handlers import shop_panel as panel_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    BUYER,
    CHAT,
    FakeAccess,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_stack,
    pending_answer,
    setup,
    settings_values,
)

EXPECTED_HEAD = "574df719dcb18626f828e258c708552105e5e026"
EXPECTED_VERSION = "2.58.348"
OWN_EVIDENCE = "evidence/moderation-release-integration-349/"


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT_ROOT), *args], text=True).strip()


def product_dirty() -> list[str]:
    """Status lines except our own new evidence directory."""
    raw = subprocess.check_output(
        ["git", "-C", str(PRODUCT_ROOT), "status", "--porcelain",
         "--untracked-files=all"], text=True)
    out = []
    for line in raw.splitlines():
        path = line[3:].strip()
        if path.startswith(OWN_EVIDENCE) or path == OWN_EVIDENCE.rstrip("/"):
            continue
        out.append(line)
    return out


def plain(value: str) -> str:
    return panel.plain_text(value or "")


def rows_of(markup) -> list[list[dict]]:
    rows = []
    for row in getattr(markup, "inline_keyboard", None) or []:
        cells = []
        for button in row:
            cells.append({
                "text": str(getattr(button, "text", "") or ""),
                "callback_data": str(getattr(button, "callback_data", "") or ""),
                "url": getattr(button, "url", None),
            })
        if cells:
            rows.append(cells)
    return rows


def flat_labels(markup) -> list[str]:
    return [c["text"] for row in rows_of(markup) for c in row if c["text"]]


def confirm_data(markup) -> str:
    for row in rows_of(markup):
        for cell in row:
            if str(cell["callback_data"]).startswith("sp:c:"):
                return cell["callback_data"]
    raise AssertionError("confirm callback not found")


def cancel_data(markup) -> str:
    for row in rows_of(markup):
        for cell in row:
            if str(cell["callback_data"]).startswith("sp:x:"):
                return cell["callback_data"]
    raise AssertionError("cancel callback not found")


def message_record(record: dict | None) -> dict:
    record = record or {}
    text = str(record.get("text") or "")
    markup = record.get("reply_markup")
    return {
        "text": text,
        "plain_text": plain(text),
        "rows": rows_of(markup),
        "labels": flat_labels(markup),
    }


def order_facts(stack) -> list[dict]:
    out = []
    for order in stack.store.list_by_user(BUYER):
        out.append({
            "order_id": str(order.order_id),
            "product_key": getattr(order.product_key, "value",
                                   str(order.product_key)),
            "status": str(order.status.value),
            "financial_state": str(order.financial_state.value),
            "actual_price_xtr": (
                int(order.quote.actual_price_xtr)
                if order.quote is not None else None),
            "tier_id": (
                order.quote.terms.get("tier_id")
                if order.quote is not None and
                isinstance(order.quote.terms, dict) else None),
            "payment_present": order.payment is not None,
            "status_text": panel.status_text(order),
        })
    return out


def invoice_facts(stack) -> list[dict]:
    out = []
    for item in stack.bot.invoices:
        prices = item.get("prices") or []
        amount = None
        if prices:
            amount = sum(int(getattr(p, "amount", 0) or 0) for p in prices)
        out.append({
            "chat_id": item.get("chat_id"),
            "title": item.get("title"),
            "description": item.get("description"),
            "amount": amount,
            "currency": item.get("currency"),
        })
    return out


def avatar_values(*, price: int = 15, tiers: list[dict] | None = None) -> dict:
    values = settings_values()
    values["shop.products.avatar.enabled"] = True
    values["shop.products.avatar.pricing_mode"] = "tiers"
    values["shop.products.avatar.tiers"] = tiers or [
        {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
        {"duration_seconds": 86400, "price_xtr": price, "label": "24 часа"},
    ]
    return values


def task_values(*, price: int = 50) -> dict:
    return {
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": int(price),
    }


async def _start_avatar(stack, user_id: int = BUYER) -> None:
    start = FakeCallback("sp:start:avatar:86400", user_id=user_id,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    if not stack.bot.sent:
        raise AssertionError("avatar start produced no prompt")
    photo = FakeMessage(
        None, user_id=user_id, bot=stack.bot,
        photo=[SimpleNamespace(file_id="avatar-file-visual-1",
                               file_unique_id="uniq-avatar-visual-1",
                               width=64, height=64)])
    await panel_handler.shop_panel_pending_input(photo)


async def _start_task(stack, user_id: int = BUYER) -> None:
    start = FakeCallback("sp:start:task:0", user_id=user_id, bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    answer = pending_answer(
        "Напоминай каждые 2 минуты, 3 раза", bot=stack.bot,
        user_id=user_id)
    await panel_handler.shop_panel_pending_input(answer)


def _task_plan(base: int) -> dict:
    return {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": 120,
                    "until": base + 360, "misfire": "merge"},
        "limits": {"max_runs": 3},
        "starts_at": base + 120,
        "expires_at": base + 360,
        "preview": {"what": "напоминание"},
    }


def _card(card_id: str, scenario: str, stage: str, *, product: str,
          role: str, message: dict, note: str | None = None,
          expected_contains: list[str], expected_buttons: list[str],
          facts: dict) -> dict:
    return {
        "id": card_id,
        "scenario": scenario,
        "stage": stage,
        "product": product,
        "role": role,
        "surface": "Telegram panel (local reconstruction, not official client)",
        "not_official_client": True,
        "virtual_transport": ("tests/test_shop_panel.py FakeBot/FakeCallback/"
                              "FakeMessage; real handlers, service, SQLite store"),
        "note": note,
        "message": message,
        "expected_contains": expected_contains,
        "expected_buttons": expected_buttons,
        "facts": facts,
    }


async def scenario_avatar(*, member: bool, action: str) -> tuple[dict, dict]:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    stack = setup(make_stack(
        effects=effects, values=avatar_values(price=15),
        access=FakeAccess(admin=(not member))))
    role = "member" if member else "owner"
    try:
        await _start_avatar(stack)
        preview = message_record(stack.bot.edited[-1] if stack.bot.edited
                                 else stack.bot.sent[-1])
        session = panel_handler._sessions.get(CHAT, BUYER)
        if session is None:
            raise AssertionError("avatar preview session missing")
        markup = stack.bot.edited[-1].get("reply_markup")
        state_after_preview = {
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "session_stage": session.stage,
            "session_duration_seconds": session.duration_seconds,
            "session_tier_id_present": bool(session.tier_id),
        }
        if action == "confirm":
            cbdata = confirm_data(markup)
            cb = FakeCallback(cbdata, user_id=BUYER, bot=stack.bot)
            await panel_handler.shop_panel_callback(cb)
            result = message_record(stack.bot.edited[-1])
            ans = cb.answers[-1] if cb.answers else None
            facts = {
                "preview_state": state_after_preview,
                "action": "first_real_confirm_click",
                "confirm_callback_shape": [
                    "sp", "c", "token", "price", "fingerprint"],
                "confirm_callback_has_price_and_fingerprint": (
                    len(cbdata.split(":")) == 5),
                "confirm_callback_price_field": cbdata.split(":")[3],
                "confirm_callback_fingerprint_present": len(
                    cbdata.split(":")[-1]) >= 8,
                "callback_answer": ans,
                "result_message": result,
                "orders": order_facts(stack),
                "invoices": invoice_facts(stack),
                "queue": list(stack.queue.orders),
                "deleted": [list(x) for x in stack.bot.deleted],
                "session_after": panel_handler._sessions.get(
                    CHAT, BUYER) is not None,
            }
            scenario = f"avatar-{role}-tiered-confirm"
            expected = ["Аватар", "Изображение: выбрано",
                        "Область действия: во всех чатах",
                        "Срок: 24 часа",
                        "Изменение затронет все чаты"]
            if member:
                expected += ["Стоимость: 15", "Подтвердить и оплатить"]
                result_expected = [
                    "Ожидаю оплату.", "Счёт отправлен в этот чат",
                    "оплатите его звёздами Telegram"]
                confirm_label = "Подтвердить и оплатить"
            else:
                expected += ["Стоимость: Бесплатно", "Получить бесплатно"]
                result_expected = ["Аватар", "Запущено"]
                confirm_label = "Получить бесплатно"
            cards = [
                _card(f"{scenario}-preview", scenario, "confirm-card",
                      product="avatar", role=role, message=preview,
                      expected_contains=expected,
                      expected_buttons=[confirm_label, "← Назад",
                                        "Изменить", "Отмена"],
                      facts={"state_after_preview": state_after_preview}),
                _card(f"{scenario}-result", scenario, "result-card",
                      product="avatar", role=role, message=result,
                      expected_contains=result_expected,
                      expected_buttons=["Обновить", "Мои покупки", "Закрыть"],
                      facts=facts),
            ]
            return {"cards": cards, "facts": facts}
        # cancel path
        cbdata = cancel_data(markup)
        cb = FakeCallback(cbdata, user_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_callback(cb)
        result = message_record(stack.bot.edited[-1])
        ans = cb.answers[-1] if cb.answers else None
        facts = {
            "preview_state": state_after_preview,
            "action": "cancel",
            "callback_answer": ans,
            "result_message": result,
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "deleted": [list(x) for x in stack.bot.deleted],
            "session_after": panel_handler._sessions.get(CHAT, BUYER) is not None,
        }
        scenario = f"avatar-{role}-tiered-cancel"
        note = ("Продукт отредактировал окно оформления в «Оформление отменено.» "
                "и удалил временное окно; заказ и счёт не созданы.")
        card = _card(scenario, scenario, "cancel-result",
                     product="avatar", role=role, message=result, note=note,
                     expected_contains=["Оформление отменено."],
                     expected_buttons=[], facts=facts)
        return {"cards": [card], "facts": facts}
    finally:
        stack.store.close()
        panel_handler.reset_shop_panel_state()


async def scenario_stale_price() -> dict:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    values = avatar_values(price=15)
    stack = setup(make_stack(
        effects=effects, values=values, access=FakeAccess(admin=False)))
    scenario = "avatar-member-tiered-stale-price"
    try:
        await _start_avatar(stack)
        preview = message_record(stack.bot.edited[-1])
        old_data = confirm_data(stack.bot.edited[-1].get("reply_markup"))
        values["shop.products.avatar.tiers"][1]["price_xtr"] = 16
        cb = FakeCallback(old_data, user_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_callback(cb)
        refreshed = message_record(stack.bot.edited[-1])
        new_data = confirm_data(stack.bot.edited[-1].get("reply_markup"))
        ans = cb.answers[-1] if cb.answers else None
        facts = {
            "preview_message": preview,
            "action": "stale_confirm_after_price_change",
            "callback_answer": ans,
            "refreshed_message": refreshed,
            "callback_changed": new_data != old_data,
            "new_callback_price_field": new_data.split(":")[3],
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
        }
        note = (
            "Кнопка со старой карточки после изменения цены отклонена; "
            "показана обновлённая карточка. Фактическое предупреждение: "
            + str((ans or {}).get("text") or "")
        )
        card = _card(
            f"{scenario}-refreshed", scenario, "stale-alert-refreshed-card",
            product="avatar", role="member", message=refreshed, note=note,
            expected_contains=["Аватар", "Срок: 24 часа",
                               "Стоимость: 16", "Подтвердить и оплатить"],
            expected_buttons=["Подтвердить и оплатить", "← Назад",
                              "Изменить", "Отмена"],
            facts=facts)
        return {"cards": [card], "facts": facts}
    finally:
        stack.store.close()
        panel_handler.reset_shop_panel_state()


async def scenario_stale_tier_or_term(*, kind: str) -> dict:
    """Changed tier id / changed tier term: stale confirm rejected."""
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    base_tiers = [
        {"tier_id": "avatar-hour", "duration_seconds": 3600,
         "price_xtr": 5, "label": "1 час"},
        {"tier_id": "avatar-day", "duration_seconds": 86400,
         "price_xtr": 15, "label": "24 часа"},
    ]
    values = avatar_values(tiers=base_tiers)
    stack = setup(make_stack(
        effects=effects, values=values, access=FakeAccess(admin=False)))
    try:
        await _start_avatar(stack)
        old_data = confirm_data(stack.bot.edited[-1].get("reply_markup"))
        if kind == "tier":
            # The resolved tier id is no longer offered.
            values["shop.products.avatar.tiers"][1]["tier_id"] = "avatar-day-v2"
            scenario = "avatar-member-tiered-stale-tier"
            action = "stale_confirm_after_tier_removed"
        elif kind == "term":
            # Same tier id now denotes a different term.
            values["shop.products.avatar.tiers"][1]["duration_seconds"] = 7200
            scenario = "avatar-member-tiered-stale-term"
            action = "stale_confirm_after_term_change"
        else:
            raise AssertionError(kind)
        cb = FakeCallback(old_data, user_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_callback(cb)
        ans = cb.answers[-1] if cb.answers else None
        facts = {
            "action": action,
            "callback_answer": ans,
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
        }
        return {"cards": [], "facts": facts}
    finally:
        stack.store.close()
        panel_handler.reset_shop_panel_state()


async def scenario_task(*, member: bool, action: str) -> dict:
    clock = {"now": datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)}
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = setup(make_stack(
        effects=effects, values=task_values(price=50),
        now_fn=lambda: clock["now"], access=FakeAccess(admin=(not member))))
    old_now = panel._now
    panel._now = lambda: clock["now"]
    base = int(clock["now"].timestamp())
    plan = _task_plan(base)

    async def planner(*, order, text):
        return plan

    stack.service.set_task_planner(planner)
    try:
        await _start_task(stack)
        preview = message_record(stack.bot.edited[-1] if stack.bot.edited
                                 else stack.bot.sent[-1])
        session = panel_handler._sessions.get(CHAT, BUYER)
        if session is None:
            raise AssertionError("task preview session missing")
        role = "member" if member else "owner"
        state_after_preview = {
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "session_stage": session.stage,
        }
        markup = stack.bot.edited[-1].get("reply_markup")
        if action == "confirm":
            data = confirm_data(markup)
        else:
            data = cancel_data(markup)
        cb = FakeCallback(data, user_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_callback(cb)
        result = message_record(stack.bot.edited[-1])
        ans = cb.answers[-1] if cb.answers else None
        facts = {
            "preview_state": state_after_preview,
            "action": action,
            "callback_answer": ans,
            "result_message": result,
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "deleted": [list(x) for x in stack.bot.deleted],
            "session_after": panel_handler._sessions.get(CHAT, BUYER) is not None,
        }
        scenario = f"task-{role}-{action}"
        base_expected = [
            "Поручение", "Поручение: Напоминай каждые 2 минуты, 3 раза",
            "Область действия: эта беседа",
            "Срок: каждые 2 минуты, 3 раза, последний запуск по расписанию",
            "Масштаб: ≈ 3 запуска по расписанию",
            "точное число зависит от момента запуска",
        ]
        if member:
            base_expected += [
                "Стоимость: 50", "Оплата звёздами Telegram",
                "Звёзды спишутся при оплате счёта",
                "отмените оформление до неё", "/paysupport",
            ]
            confirm_label = "Подтвердить и оплатить"
        else:
            base_expected += [
                "Стоимость: Бесплатно",
                "Поручение запустится сразу после подтверждения",
                "Подтвердите запуск: оценка масштаба выше относится к этому плану",
            ]
            confirm_label = "Запустить поручение"
            for word in ("оплат", "звёзд", "списыва", "/paysupport", "возврат"):
                if word in preview["plain_text"].lower():
                    raise AssertionError(
                        f"free task preview contains paid wording {word!r}")
        if action == "cancel":
            note = ("Продукт отредактировал окно оформления в «Оформление "
                    "отменено.» и удалил временное окно; заказ и счёт не созданы.")
            card = _card(scenario, scenario, "cancel-result",
                         product="task", role=role, message=result, note=note,
                         expected_contains=["Оформление отменено."],
                         expected_buttons=[], facts=facts)
            return {"cards": [card], "facts": facts}
        result_expected = (["Ожидаю оплату.", "Счёт отправлен в этот чат",
                            "оплатите его звёздами Telegram"] if member else
                           ["Поручение принято.", "Запущено"])
        cards = [
            _card(f"{scenario}-preview", scenario, "confirm-card",
                  product="task", role=role, message=preview,
                  expected_contains=base_expected,
                  expected_buttons=[confirm_label, "← Назад", "Изменить",
                                    "Отмена"],
                  facts={"state_after_preview": state_after_preview}),
            _card(f"{scenario}-result", scenario, "result-card",
                  product="task", role=role, message=result,
                  expected_contains=result_expected,
                  expected_buttons=["Обновить", "Мои покупки", "Закрыть"],
                  facts=facts),
        ]
        return {"cards": cards, "facts": facts}
    finally:
        panel._now = old_now
        stack.store.close()
        panel_handler.reset_shop_panel_state()


def page_html(card: dict) -> str:
    raw_text = card["message"]["plain_text"]
    display_text = raw_text.replace("⭐", "★")
    bubble_body = html.escape(display_text)
    buttons_html = ""
    if card["message"]["rows"]:
        buttons_html = '<div class="keyboard">' + "".join(
            '<div class="kbd-row">' + "".join(
                '<button type="button" class="inline-btn" '
                f'data-action="product-button" '
                f'data-callback="{html.escape(cell["callback_data"])}">'
                f'{html.escape(cell["text"].replace("⭐", "★"))}</button>'
                for cell in row) + '</div>'
            for row in card["message"]["rows"]) + '</div>'
    note_html = ""
    if card.get("note"):
        note_html = (f'<p class="evidence-note">{html.escape(card["note"])}</p>')
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telegram panel — {html.escape(card['id'])} — {EXPECTED_VERSION}</title>
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #0e1621; }}
body {{
  color: #e9eef5; font: 15px/1.45 -apple-system, "Segoe UI", Roboto,
  "DejaVu Sans", sans-serif; min-height: 100vh; overflow-x: visible;
}}
.evidence-banner {{
  background: #102235; color: #bfd3e8; border-bottom: 1px solid #24405c;
  padding: 8px 12px; font-size: 12px; line-height: 1.35;
  display: flex; flex-wrap: wrap; gap: 4px 10px; justify-content: center;
  text-align: center;
}}
.chat {{
  width: 100%; max-width: 680px; margin: 0 auto; padding: 16px 12px 24px;
  display: flex; flex-direction: column; gap: 10px;
}}
.bubble {{
  width: fit-content; max-width: min(560px, 100%); min-width: 0;
  background: #182533; border-radius: 14px; padding: 10px 12px;
  overflow-wrap: anywhere; word-break: break-word;
}}
.bubble-body {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.keyboard {{
  display: grid; gap: 6px; margin-top: 9px; width: 100%;
}}
.kbd-row {{
  display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 6px;
  min-width: 0;
}}
.inline-btn {{
  appearance: none; -webkit-appearance: none; border: 0; margin: 0;
  font: inherit; color: #e9eef5; background: #22344a; border-radius: 9px;
  min-width: 0; max-width: 100%; overflow-wrap: anywhere;
  cursor: pointer; text-align: center; padding: 9px 10px;
}}
.evidence-note {{
  color: #9fb3c8; font-size: 13px; line-height: 1.4; margin: 4px 2px 0;
  max-width: min(560px, 100%);
}}
.evidence-footer {{
  color: #7f94aa; font-size: 12px; margin: 0 2px; max-width: 100%;
}}
.inline-btn:hover {{ background: #2a405a; }}
.inline-btn:focus-visible {{ outline: 2px solid #6ab3f3; outline-offset: 2px; }}
</style></head><body
 data-card="{html.escape(card['id'])}"
 data-scenario="{html.escape(card['scenario'])}"
 data-stage="{html.escape(card['stage'])}"
 data-candidate="{EXPECTED_HEAD}">
<header class="evidence-banner">
  <span>Локальная реконструкция Telegram-чата</span>
  <span>виртуальный транспорт</span>
  <span>не официальный клиент Telegram</span>
</header>
<main class="chat" role="log" aria-label="Сообщение панели магазина">
  <div class="bubble">
    <div class="bubble-body">{bubble_body}</div>
    {buttons_html}
  </div>
  {note_html}
  <p class="evidence-footer">Текст и кнопки получены из реального кода панели
  продукта; ⭐ в локальном HTML показан как ★ из-за отсутствия emoji-шрифта.</p>
</main>
<script>
(function () {{
  window.__clicks = [];
  document.addEventListener('click', function (event) {{
    var button = event.target.closest('button[data-action]');
    if (!button) return;
    window.__clicks.push({{
      action: button.getAttribute('data-action'),
      callback: button.getAttribute('data-callback') || null,
      label: (button.innerText || '').trim()
    }});
  }});
}})();
</script>
</body></html>"""


def main() -> int:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    if head != EXPECTED_HEAD:
        raise SystemExit(f"unexpected HEAD {head}")
    dirty_before = product_dirty()
    if dirty_before:
        raise SystemExit(f"worktree not clean before run: {dirty_before[:300]}")

    async def run() -> tuple[list[dict], dict]:
        cards: list[dict] = []
        checks: dict = {}
        for member, action, tag in (
                (True, "confirm", "avatar-member-tiered-confirm"),
                (False, "confirm", "avatar-owner-tiered-confirm"),
                (True, "cancel", "avatar-member-tiered-cancel"),
                (False, "cancel", "avatar-owner-tiered-cancel")):
            res = await scenario_avatar(member=member, action=action)
            checks[tag] = res["facts"]
            cards.extend(res["cards"])
        stale_price = await scenario_stale_price()
        checks["avatar-member-tiered-stale-price"] = stale_price["facts"]
        cards.extend(stale_price["cards"])
        for kind, tag in (("tier", "avatar-member-tiered-stale-tier"),
                          ("term", "avatar-member-tiered-stale-term")):
            res = await scenario_stale_tier_or_term(kind=kind)
            checks[tag] = res["facts"]
            cards.extend(res["cards"])
        for member, action, tag in (
                (True, "confirm", "task-member-confirm"),
                (True, "cancel", "task-member-cancel"),
                (False, "confirm", "task-owner-confirm"),
                (False, "cancel", "task-owner-cancel")):
            res = await scenario_task(member=member, action=action)
            checks[tag] = res["facts"]
            cards.extend(res["cards"])
        return cards, checks

    cards, checks = asyncio.run(run())
    assertions: list[dict] = []

    def check(name: str, ok: bool, detail=None) -> None:
        assertions.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise AssertionError(f"{name}: {detail}")

    av_member_cancel = checks["avatar-member-tiered-cancel"]
    check("avatar member cancel creates no order",
          av_member_cancel["orders"] == [], av_member_cancel["orders"])
    check("avatar member cancel sends no invoice",
          av_member_cancel["invoices"] == [], av_member_cancel["invoices"])
    check("avatar member cancel session closed",
          av_member_cancel["session_after"] is False)
    check("avatar member cancel terminal text",
          av_member_cancel["result_message"]["plain_text"]
          == "Оформление отменено.")
    av_owner_cancel = checks["avatar-owner-tiered-cancel"]
    check("avatar owner cancel creates no order/invoice",
          av_owner_cancel["orders"] == [] and
          av_owner_cancel["invoices"] == [],
          av_owner_cancel)

    av_member = checks["avatar-member-tiered-confirm"]
    check("avatar member confirm callback has real 5-part shape",
          av_member["confirm_callback_has_price_and_fingerprint"] is True
          and av_member["confirm_callback_price_field"] == "15"
          and av_member["confirm_callback_fingerprint_present"] is True,
          av_member["confirm_callback_shape"])
    check("avatar member preview: zero orders/invoices before click",
          av_member["preview_state"]["orders"] == []
          and av_member["preview_state"]["invoices"] == [],
          av_member["preview_state"])
    check("avatar member preview saved resolved tier",
          av_member["preview_state"]["session_tier_id_present"] is True
          and av_member["preview_state"]["session_duration_seconds"] == 86400,
          av_member["preview_state"])
    check("avatar member first click has no stale/warning alert",
          not (av_member["callback_answer"] or {}).get("show_alert")
          and "Условия изменились" not in str(
              (av_member["callback_answer"] or {}).get("text") or ""),
          av_member["callback_answer"])
    check("avatar member first click creates one 15 XTR invoice",
          len(av_member["invoices"]) == 1 and
          av_member["invoices"][0]["amount"] == 15,
          av_member["invoices"])
    check("avatar member first click creates awaiting_payment order 15",
          len(av_member["orders"]) == 1 and
          av_member["orders"][0]["status"] == "awaiting_payment" and
          av_member["orders"][0]["actual_price_xtr"] == 15,
          av_member["orders"])
    check("avatar member order keeps resolved tier id",
          bool(av_member["orders"][0]["tier_id"]),
          av_member["orders"][0])
    check("avatar member result copy states waiting for payment",
          "Ожидаю оплату." in av_member["result_message"]["plain_text"])
    av_owner = checks["avatar-owner-tiered-confirm"]
    check("avatar owner first click has no stale/warning alert",
          not (av_owner["callback_answer"] or {}).get("show_alert")
          and "Условия изменились" not in str(
              (av_owner["callback_answer"] or {}).get("text") or ""),
          av_owner["callback_answer"])
    check("avatar owner confirm creates no invoice",
          av_owner["invoices"] == [], av_owner["invoices"])
    check("avatar owner confirm order authorized_unpaid/admin_bypass",
          len(av_owner["orders"]) == 1 and
          av_owner["orders"][0]["status"] == "authorized_unpaid" and
          av_owner["orders"][0]["financial_state"] == "admin_bypass",
          av_owner["orders"])
    check("avatar owner confirm queued",
          len(av_owner["queue"]) == 1, av_owner["queue"])
    check("avatar owner result says launched",
          "Запущено" in av_owner["result_message"]["plain_text"])

    stale_price = checks["avatar-member-tiered-stale-price"]
    check("stale price click shows honest changed-conditions alert",
          (stale_price["callback_answer"] or {}).get("show_alert") is True and
          "Условия изменились" in str(
              (stale_price["callback_answer"] or {}).get("text") or ""),
          stale_price["callback_answer"])
    check("stale price click creates zero orders/invoices",
          stale_price["orders"] == [] and stale_price["invoices"] == [],
          {"orders": stale_price["orders"],
           "invoices": stale_price["invoices"]})
    check("stale price click refreshes card with new price and callback",
          stale_price["callback_changed"] is True and
          stale_price["new_callback_price_field"] == "16",
          {"changed": stale_price["callback_changed"],
           "price_field": stale_price["new_callback_price_field"]})
    stale_tier = checks["avatar-member-tiered-stale-tier"]
    check("stale tier click shows honest unavailable-tier alert",
          (stale_tier["callback_answer"] or {}).get("show_alert") is True and
          "тариф больше недоступен" in str(
              (stale_tier["callback_answer"] or {}).get("text") or ""),
          stale_tier["callback_answer"])
    check("stale tier click creates zero orders/invoices",
          stale_tier["orders"] == [] and stale_tier["invoices"] == [],
          {"orders": stale_tier["orders"],
           "invoices": stale_tier["invoices"]})
    stale_term = checks["avatar-member-tiered-stale-term"]
    check("stale term click shows honest changed-conditions alert",
          (stale_term["callback_answer"] or {}).get("show_alert") is True and
          "Условия изменились" in str(
              (stale_term["callback_answer"] or {}).get("text") or ""),
          stale_term["callback_answer"])
    check("stale term click creates zero orders/invoices",
          stale_term["orders"] == [] and stale_term["invoices"] == [],
          {"orders": stale_term["orders"],
           "invoices": stale_term["invoices"]})

    task_cancel = checks["task-member-cancel"]
    check("task cancel creates no order", task_cancel["orders"] == [],
          task_cancel["orders"])
    check("task cancel sends no invoice", task_cancel["invoices"] == [],
          task_cancel["invoices"])
    check("task cancel terminal text",
          task_cancel["result_message"]["plain_text"]
          == "Оформление отменено.")
    task_owner_cancel = checks["task-owner-cancel"]
    check("task owner cancel no order/invoice",
          task_owner_cancel["orders"] == [] and
          task_owner_cancel["invoices"] == [],
          task_owner_cancel)
    task_member = checks["task-member-confirm"]
    check("task paid confirm one invoice 50",
          len(task_member["invoices"]) == 1 and
          task_member["invoices"][0]["amount"] == 50,
          task_member["invoices"])
    check("task paid confirm order awaiting_payment",
          len(task_member["orders"]) == 1 and
          task_member["orders"][0]["status"] == "awaiting_payment",
          task_member["orders"])
    task_owner = checks["task-owner-confirm"]
    check("task owner confirm no invoice",
          task_owner["invoices"] == [], task_owner["invoices"])
    check("task owner confirm order authorized_unpaid/admin_bypass",
          len(task_owner["orders"]) == 1 and
          task_owner["orders"][0]["status"] == "authorized_unpaid" and
          task_owner["orders"][0]["financial_state"] == "admin_bypass",
          task_owner["orders"])
    check("task owner confirm queued for execution",
          len(task_owner["queue"]) == 1, task_owner["queue"])
    check("task owner result truthful",
          "Поручение принято." in task_owner["result_message"]["plain_text"]
          and "Запущено" in task_owner["result_message"]["plain_text"])

    html_dir = OUT / "panel" / "html"
    json_dir = OUT / "panel" / "json"
    html_dir.mkdir(parents=True, exist_ok=True)
    json_dir.mkdir(parents=True, exist_ok=True)
    for card in cards:
        (html_dir / f"{card['id']}.html").write_text(
            page_html(card), encoding="utf-8")
        (json_dir / f"{card['id']}.json").write_text(
            json.dumps(card, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    payload = {
        "schema": "moderation-release-integration-349/panel/v1",
        "candidate": head,
        "candidate_tree": tree,
        "version": EXPECTED_VERSION,
        "glyph_substitution": "⭐ → ★ only in local HTML; captured product text keeps ⭐",
        "not_official_client": True,
        "surface": "Telegram panel: tier-priced avatar and task confirm/cancel/result",
        "virtual_transport": ("tests/test_shop_panel.py FakeBot/FakeCallback/"
                              "FakeMessage + real handlers/ShopPaymentService/"
                              "OrderService/SQLiteShopStore"),
        "cards": cards,
        "scenarios": checks,
        "state_assertions": assertions,
    }
    (OUT / "panel" / "cards.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    dirty_after = product_dirty()
    if dirty_after:
        raise SystemExit(f"product worktree became dirty: {dirty_after[:300]}")
    print(json.dumps({
        "candidate": head,
        "cards": [c["id"] for c in cards],
        "assertions": len(assertions),
        "all_assertions_ok": all(a["ok"] for a in assertions),
        "stale_alerts": {
            "price": (checks["avatar-member-tiered-stale-price"]
                      ["callback_answer"]),
            "tier": (checks["avatar-member-tiered-stale-tier"]
                     ["callback_answer"]),
            "term": (checks["avatar-member-tiered-stale-term"]
                     ["callback_answer"]),
        },
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
