#!/usr/bin/env python3
"""Candidate-bound panel states for tier-priced avatar first-click confirm.

Evidence-only tooling: imports the exact product worktree read-only, drives the
real handlers/shop_panel.py + services/shop_panel.py + ShopPaymentService +
SQLite order store through the project's virtual Telegram test transport
(tests/test_shop_panel.py), and writes only below this evidence directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import os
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
    setup,
    settings_values,
)

EXPECTED_HEAD = "19aa819fbb8a5c4c1ce1c1407b312105b28f368a"
EXPECTED_TREE = "18945c974b83b28d890554a65fe2ab736158d6dc"


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT_ROOT), *args], text=True).strip()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def product_dirty() -> list[str]:
    raw = subprocess.check_output(
        ["git", "-C", str(PRODUCT_ROOT), "status", "--porcelain",
         "--untracked-files=all"], text=True)
    own = "evidence/shop-avatar-tier-confirm-01/"
    out = []
    for line in raw.splitlines():
        path = line[3:].strip()
        if path.startswith(own) or path == own.rstrip("/"):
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


def avatar_values(price: int = 15) -> dict:
    values = settings_values()
    values["shop.products.avatar.pricing_mode"] = "tiers"
    values["shop.products.avatar.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
        {"duration_seconds": 86400, "price_xtr": price, "label": "24 часа"},
    ]
    return values


async def _start_avatar(stack, user_id: int = BUYER) -> None:
    start = FakeCallback("sp:start:avatar:86400", user_id=user_id,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    if not stack.bot.sent:
        raise AssertionError("avatar start produced no prompt")
    photo = FakeMessage(
        None, user_id=user_id, bot=stack.bot,
        photo=[SimpleNamespace(file_id="avatar-file-tier-visual-1",
                               file_unique_id="uniq-avatar-tier-visual-1",
                               width=64, height=64)])
    await panel_handler.shop_panel_pending_input(photo)


def _card(card_id: str, scenario: str, stage: str, *, role: str,
          message: dict, note: str | None = None,
          expected_contains: list[str], expected_buttons: list[str],
          facts: dict) -> dict:
    return {
        "id": card_id,
        "scenario": scenario,
        "stage": stage,
        "product": "avatar",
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


async def scenario_tiered_avatar(*, member: bool) -> dict:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    stack = setup(make_stack(
        effects=effects, values=avatar_values(price=15),
        access=FakeAccess(admin=(not member))))
    role = "member" if member else "owner"
    scenario = f"avatar-{role}-tiered-first-click"
    try:
        await _start_avatar(stack)
        preview = message_record(stack.bot.edited[-1])
        markup = stack.bot.edited[-1].get("reply_markup")
        cbdata = confirm_data(markup)
        session = panel_handler._sessions.get(CHAT, BUYER)
        if session is None:
            raise AssertionError("avatar preview session missing")
        state_after_preview = {
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "session_stage": session.stage,
            "session_duration_seconds": session.duration_seconds,
            "session_tier_id_present": bool(session.tier_id),
        }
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
            "callback_answer": ans,
            "result_message": result,
            "orders": order_facts(stack),
            "invoices": invoice_facts(stack),
            "queue": list(stack.queue.orders),
            "deleted": [list(x) for x in stack.bot.deleted],
            "session_after": panel_handler._sessions.get(CHAT, BUYER) is not None,
        }
        expected_preview = [
            "Аватар", "Изображение: выбрано",
            "Область действия: во всех чатах", "Срок: 24 часа",
            "Изменение затронет все чаты",
        ]
        if member:
            expected_preview += ["Стоимость: 15", "Подтвердить и оплатить"]
            result_expected = ["Ожидаю оплату.", "Счёт отправлен в этот чат",
                               "оплатите его звёздами Telegram"]
            confirm_label = "Подтвердить и оплатить"
        else:
            expected_preview += ["Стоимость: Бесплатно", "Получить бесплатно"]
            result_expected = ["Аватар", "Запущено"]
            confirm_label = "Получить бесплатно"
        cards = [
            _card(f"{scenario}-preview", scenario, "confirm-card",
                  role=role, message=preview,
                  expected_contains=expected_preview,
                  expected_buttons=[confirm_label, "← Назад", "Изменить",
                                    "Отмена"],
                  facts={"state_after_preview": state_after_preview}),
            _card(f"{scenario}-result", scenario, "result-card",
                  role=role, message=result,
                  expected_contains=result_expected,
                  expected_buttons=["Обновить", "Мои покупки", "Закрыть"],
                  facts=facts),
        ]
        return {"cards": cards, "facts": facts}
    finally:
        stack.store.close()
        panel_handler.reset_shop_panel_state()


async def scenario_stale_price() -> dict:
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    values = avatar_values(price=15)
    stack = setup(make_stack(
        effects=effects, values=values, access=FakeAccess(admin=False)))
    scenario = "avatar-member-tiered-stale-negative"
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
            role="member", message=refreshed, note=note,
            expected_contains=["Аватар", "Срок: 24 часа",
                               "Стоимость: 16", "Подтвердить и оплатить"],
            expected_buttons=["Подтвердить и оплатить", "← Назад",
                              "Изменить", "Отмена"],
            facts=facts)
        return {"cards": [card], "facts": facts}
    finally:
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
<title>Telegram panel — {html.escape(card['id'])} — shop-avatar-tier-confirm-01</title>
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
    if tree != EXPECTED_TREE:
        raise SystemExit(f"unexpected tree {tree}")
    dirty_before = product_dirty()
    if dirty_before:
        raise SystemExit(f"worktree not clean before run: {dirty_before[:300]}")

    async def run() -> tuple[list[dict], dict]:
        cards: list[dict] = []
        checks: dict = {}
        member = await scenario_tiered_avatar(member=True)
        checks["avatar-member-tiered-first-click"] = member["facts"]
        cards.extend(member["cards"])
        owner = await scenario_tiered_avatar(member=False)
        checks["avatar-owner-tiered-first-click"] = owner["facts"]
        cards.extend(owner["cards"])
        stale = await scenario_stale_price()
        checks["avatar-member-tiered-stale-negative"] = stale["facts"]
        cards.extend(stale["cards"])
        return cards, checks

    cards, checks = asyncio.run(run())
    assertions: list[dict] = []

    def check(name: str, ok: bool, detail=None) -> None:
        assertions.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise AssertionError(f"{name}: {detail}")

    member = checks["avatar-member-tiered-first-click"]
    check("member preview: zero orders/invoices before click",
          member["preview_state"]["orders"] == [] and
          member["preview_state"]["invoices"] == [],
          member["preview_state"])
    check("member confirm callback has real 5-part shape",
          member["confirm_callback_has_price_and_fingerprint"] is True)
    check("member first click has no stale/warning alert",
          not (member["callback_answer"] or {}).get("show_alert") and
          "Условия изменились" not in str(
              (member["callback_answer"] or {}).get("text") or ""),
          member["callback_answer"])
    check("member first click creates one 15 XTR invoice",
          len(member["invoices"]) == 1 and
          member["invoices"][0]["amount"] == 15, member["invoices"])
    check("member first click creates awaiting_payment order",
          len(member["orders"]) == 1 and
          member["orders"][0]["status"] == "awaiting_payment" and
          member["orders"][0]["actual_price_xtr"] == 15,
          member["orders"])
    check("member order keeps resolved tier id from preview",
          bool(member["preview_state"]["session_tier_id_present"]) and
          bool(member["orders"][0]["tier_id"]),
          {"preview": member["preview_state"],
           "order": member["orders"][0]})
    check("member result copy states waiting for payment",
          "Ожидаю оплату." in member["result_message"]["plain_text"])

    owner = checks["avatar-owner-tiered-first-click"]
    check("owner first click has no stale/warning alert",
          not (owner["callback_answer"] or {}).get("show_alert") and
          "Условия изменились" not in str(
              (owner["callback_answer"] or {}).get("text") or ""),
          owner["callback_answer"])
    check("owner first click sends no invoice",
          owner["invoices"] == [], owner["invoices"])
    check("owner first click creates authorized_unpaid/admin_bypass order",
          len(owner["orders"]) == 1 and
          owner["orders"][0]["status"] == "authorized_unpaid" and
          owner["orders"][0]["financial_state"] == "admin_bypass" and
          owner["orders"][0]["actual_price_xtr"] == 0,
          owner["orders"])
    check("owner first click queues execution",
          len(owner["queue"]) == 1, owner["queue"])
    check("owner result says launched",
          "Запущено" in owner["result_message"]["plain_text"])

    stale = checks["avatar-member-tiered-stale-negative"]
    check("stale click shows honest changed-conditions alert",
          (stale["callback_answer"] or {}).get("show_alert") is True and
          "Условия изменились" in str(
              (stale["callback_answer"] or {}).get("text") or ""),
          stale["callback_answer"])
    check("stale click creates zero orders/invoices",
          stale["orders"] == [] and stale["invoices"] == [],
          {"orders": stale["orders"], "invoices": stale["invoices"]})
    check("stale click refreshes card with new price and callback",
          stale["callback_changed"] is True and
          stale["new_callback_price_field"] == "16",
          {"changed": stale["callback_changed"],
           "price_field": stale["new_callback_price_field"]})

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
        "schema": "shop-avatar-tier-confirm-01/panel/v1",
        "candidate": head,
        "candidate_tree": tree,
        "base_commit": "817b4d8bf",
        "deployed_product": "1fa059a40 / 2.58.348",
        "glyph_substitution": "⭐ → ★ only in local HTML; captured product text keeps ⭐",
        "not_official_client": True,
        "surface": "Telegram panel: tier-priced avatar preview / first confirm / result / stale negative",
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
    (OUT / "checks.json").write_text(
        json.dumps({
            "schema": "shop-avatar-tier-confirm-01/checks/v1",
            "candidate": head,
            "candidate_tree": tree,
            "panel_assertions": assertions,
            "scenarios": checks,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    dirty_after = product_dirty()
    if dirty_after:
        raise SystemExit(f"product worktree became dirty: {dirty_after[:300]}")
    print(json.dumps({
        "candidate": head,
        "cards": [c["id"] for c in cards],
        "assertions": len(assertions),
        "all_assertions_ok": all(a["ok"] for a in assertions),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
