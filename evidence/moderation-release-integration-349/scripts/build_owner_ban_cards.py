#!/usr/bin/env python3
"""Candidate-bound moderation ban/unban cards on exact 574df719d.

- finite ban (1 hour, owner-free) and indefinite ban (owner-free): freshly
  rendered through the real panel handler execute_service_request + durable
  ShopModerationIntake preview + services.shop_panel.intake_view.
- unban preview/result: existing captured product cards from
  evidence/moderation-owner-ban-347-r2 (read-only), with current candidate
  intake_view reproducing the captured preview text/buttons exactly and current
  renderer file hashes recorded.

The local HTML is a clearly labelled Telegram-like reconstruction, not the
official client. Writes only below this evidence directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
OUT = Path(__file__).resolve().parents[1]
PRODUCT = Path(__file__).resolve().parents[3]
OWN_EVIDENCE = "evidence/moderation-release-integration-349/"
sys.path.insert(0, str(PRODUCT))

from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as shop_votes_handler  # noqa: E402
from services import shop_panel  # noqa: E402
from services.direct_l1 import parse_l1_plan  # noqa: E402
from services.shop_moderation_intake import STATUS_PREVIEW  # noqa: E402
from tests.test_shop_natural_purchase import _effects  # noqa: E402
from tests.test_shop_panel import (  # noqa: E402
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeAccess,
    FakeMessage,
    make_intake,
    make_stack,
)

OLD = PRODUCT / "evidence/moderation-owner-ban-347-r2/raw"
FULL = json.loads((OLD / "full_report.json").read_text(encoding="utf-8"))
UNBAN = json.loads((OLD / "unban_report.json").read_text(encoding="utf-8"))
EXPECTED_HEAD = "574df719dcb18626f828e258c708552105e5e026"
EXPECTED_VERSION = "2.58.348"
OLD_CAPTURE_COMMIT = "bf73c1becca6b596aa29f2162d7d90a466c7ce50"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT), *args], text=True).strip()


def git_blob(rev: str, path: str) -> str:
    return git("rev-parse", f"{rev}:{path}")


def find_card(report: dict, case_id: str) -> dict:
    for case in report.get("cases", []):
        for value in case.values():
            if isinstance(value, dict) and value.get("case_id") == case_id \
                    and value.get("card_text"):
                return value
    raise SystemExit(f"case {case_id} not found")


def verify_preview(card: dict) -> dict:
    buttons = card["card_buttons"]
    confirm = next(b for b in buttons if b["data"].startswith("sp:ic:"))
    parts = confirm["data"].split(":")
    token = parts[2]
    fingerprint = parts[3]
    outcome = SimpleNamespace(
        status=STATUS_PREVIEW, text=card["card_text"], question="",
        preview={"price_xtr": 0, "free": True, "fingerprint": fingerprint})
    view = shop_panel.intake_view(
        SimpleNamespace(token=token, tariff_deadline_epoch=None), outcome)
    got_buttons = [{"text": b.text, "data": b.data}
                   for row in view.rows for b in row]
    if view.text != card["card_text"]:
        raise SystemExit("current intake_view text differs from captured card")
    if got_buttons != buttons:
        raise SystemExit(
            f"current intake_view buttons differ: {got_buttons} != {buttons}")
    return {"token": token, "fingerprint": fingerprint,
            "current_intake_view_text_matches": True,
            "current_intake_view_buttons_match": True}


def fresh_ban_preview(*, indefinite: bool) -> dict:
    """Render ban preview through real current panel/intake code paths."""
    values = {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
            {"indefinite": True, "price_xtr": 75, "label": "Навсегда"},
        ],
    }
    payload = json.dumps({
        "capability": "ban",
        "duration_seconds": None if indefinite else 3600,
        "indefinite": bool(indefinite),
        "target_username": "u6003",
        "target_ref": None,
        "needs_clarification": False,
    })
    stack = make_stack(effects=_effects(), values=values,
                       access=FakeAccess(admin=True),
                       usernames={6003: "u6003"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=payload)
    try:
        plan_data = {
            "action": "reply",
            "request_kind": "managed_service",
            "service_id": "moderation",
            "service_params": {
                "description": ("забанить @u6003 навсегда" if indefinite
                                else "забанить @u6003 на час"),
                "duration_seconds": None if indefinite else 3600,
                "action": "ban",
                "target_username": "u6003",
                "target_label": None,
                "target_ref": None,
                "relation": "new",
                "indefinite": bool(indefinite),
                "schedule": None,
                "match_media": None,
                "effect_duration_seconds": None,
            },
        }
        plan = parse_l1_plan(json.dumps(plan_data))
        if plan is None:
            raise SystemExit("parse_l1_plan rejected ban fixture")
        reply = FakeMessage("сообщение цели", user_id=6003, message_id=301,
                            chat_id=CHAT)
        reply.from_user.first_name = "Сергей"
        reply.from_user.username = "u6003"
        msg = FakeMessage(
            "Забань @u6003 навсегда" if indefinite else "Забань @u6003 на час",
            bot=stack.bot, message_id=1008, reply_to_message=reply)
        handled = asyncio.run(
            panel_handler.execute_service_request(plan, msg))
        if handled is not True:
            raise SystemExit(f"execute_service_request returned {handled!r}")
        session = panel_handler._sessions.get(CHAT, BUYER)
        if session is None or session.stage != "intake_preview":
            raise SystemExit("panel session not at intake_preview")
        stored = stack.intake_store.session(session.intake_session_id)
        if stored is None or stored.state != "preview":
            raise SystemExit("durable intake session not in preview")
        view = None
        for batch in (stack.bot.edited, stack.bot.sent):
            for item in reversed(batch):
                if item.get("text"):
                    view = dict(item)
                    break
            if view is not None:
                break
        if view is None:
            raise SystemExit("no rendered ban preview message")
        text = str(view["text"])
        markup = view.get("reply_markup")
        buttons = [{
            "text": str(b.text),
            "data": str(getattr(b, "callback_data", "") or ""),
        } for row in getattr(markup, "inline_keyboard", []) for b in row]
        preview = dict(stored.preview or {})
        if preview.get("action") != "забанить":
            raise SystemExit(f"unexpected preview action: {preview.get('action')!r}")
        want = ("Забанить @u6003 бессрочно?" if indefinite
                else "Забанить @u6003 на 1 час?")
        if want not in text:
            raise SystemExit(f"ban preview lost expected title: {text!r}")
        if "Бесплатно. Решает голосование." not in text:
            raise SystemExit(f"owner-free ban preview lost price: {text!r}")
        return {
            "text": text,
            "buttons": buttons,
            "verification": {
                "source": "fresh candidate panel handler + durable intake preview",
                "preview_action": preview.get("action"),
                "intake_state": stored.state,
                "current_panel_preview_matches": True,
            },
        }
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def safe_telegram_html(text: str) -> str:
    escaped = html.escape(str(text or ""))
    for tag in ("b", "strong", "i", "em", "u", "s", "code", "pre"):
        escaped = escaped.replace(f"&lt;{tag}&gt;", f"<{tag}>")
        escaped = escaped.replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    return escaped.replace("\n", "<br>")


def page_html(card: dict) -> str:
    body = safe_telegram_html(card["text"])
    buttons = ""
    if card.get("buttons"):
        buttons = '<div class="keyboard">' + "".join(
            '<button type="button" class="inline-btn" data-action="product-button" '
            f'data-callback="{html.escape(str(b.get("data") or ""))}">'
            f'{html.escape(str(b.get("text") or ""))}</button>'
            for b in card["buttons"]) + '</div>'
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Модерация — {html.escape(card['id'])} — {EXPECTED_VERSION}</title>
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #0e1621; }}
body {{ color: #e9eef5; font: 15px/1.45 -apple-system, "Segoe UI", Roboto, "DejaVu Sans", sans-serif; min-height: 100vh; }}
.evidence-banner {{ background: #102235; color: #bfd3e8; border-bottom: 1px solid #24405c; padding: 8px 12px; font-size: 12px; line-height: 1.35; display: flex; flex-wrap: wrap; gap: 4px 10px; justify-content: center; text-align: center; }}
.chat {{ width: 100%; max-width: 680px; margin: 0 auto; padding: 16px 12px 24px; display: flex; flex-direction: column; gap: 10px; }}
.bubble {{ width: fit-content; max-width: min(560px, 100%); min-width: 0; background: #182533; border-radius: 14px; padding: 10px 12px; overflow-wrap: anywhere; word-break: break-word; }}
.bubble-body {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.keyboard {{ display: grid; gap: 6px; margin-top: 9px; width: 100%; }}
.inline-btn {{ appearance: none; border: 0; margin: 0; font: inherit; color: #e9eef5; background: #22344a; border-radius: 9px; min-width: 0; max-width: 100%; overflow-wrap: anywhere; cursor: pointer; text-align: center; padding: 9px 10px; }}
.evidence-footer {{ color: #7f94aa; font-size: 12px; margin: 0 2px; }}
</style></head><body
 data-card="{html.escape(card['id'])}"
 data-candidate="{EXPECTED_HEAD}"
 data-version="{EXPECTED_VERSION}">
<header class="evidence-banner">
  <span>Локальная реконструкция Telegram-чата</span>
  <span>виртуальный транспорт</span>
  <span>не официальный клиент Telegram</span>
</header>
<main class="chat" role="log" aria-label="Карточка модерации">
  <div class="bubble"><div class="bubble-body">{body}</div>{buttons}</div>
  <p class="evidence-footer">Текст и кнопки из фактического прохода продукта; кандидат 574df719d / 2.58.348.</p>
</main>
</body></html>"""


def main() -> int:
    head = git("rev-parse", "HEAD")
    if head != EXPECTED_HEAD:
        raise SystemExit(f"unexpected HEAD {head}")
    finite = fresh_ban_preview(indefinite=False)
    indefinite = fresh_ban_preview(indefinite=True)
    unban_prev = UNBAN.get("unban_preview") or {}
    unban_result = str(UNBAN.get("unban_result_text") or "")
    cards = [
        {
            "id": "finite-ban",
            "kind": "preview",
            "source": "fresh candidate panel handler execute_service_request + "
                      "durable intake preview (owner-free ban, 1 hour)",
            "text": finite["text"],
            "buttons": finite["buttons"],
            "verification": finite["verification"],
            "expected_contains": ["Забанить @u6003 на 1 час?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "indefinite-ban",
            "kind": "preview",
            "source": "fresh candidate panel handler execute_service_request + "
                      "durable intake preview (owner-free indefinite ban)",
            "text": indefinite["text"],
            "buttons": indefinite["buttons"],
            "verification": indefinite["verification"],
            "expected_contains": ["Забанить @u6003 бессрочно?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "unban-preview",
            "kind": "preview",
            "source": "evidence/moderation-owner-ban-347-r2/raw/unban_report.json "
                      "unban_preview (existing captured product card) + current "
                      "intake_view verification",
            "text": unban_prev["card_text"],
            "buttons": unban_prev["card_buttons"],
            "verification": verify_preview(unban_prev),
            "expected_contains": ["Разбанить @u11?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "unban-result",
            "kind": "result",
            "source": "evidence/moderation-owner-ban-347-r2/raw/unban_report.json "
                      "unban_result_text (existing captured product result); "
                      "current renderer files recorded",
            "text": unban_result,
            "buttons": [],
            "verification": {
                "renderer_blobs_at_candidate_vs_old_capture": {
                    "services/shop_vote_lifecycle.py": {
                        "old": git_blob(OLD_CAPTURE_COMMIT,
                                        "services/shop_vote_lifecycle.py"),
                        "current": git_blob(EXPECTED_HEAD,
                                            "services/shop_vote_lifecycle.py"),
                        "equal": git_blob(
                            OLD_CAPTURE_COMMIT,
                            "services/shop_vote_lifecycle.py") == git_blob(
                            EXPECTED_HEAD,
                            "services/shop_vote_lifecycle.py"),
                    },
                    "services/telegram_markup.py": {
                        "old": git_blob(OLD_CAPTURE_COMMIT,
                                        "services/telegram_markup.py"),
                        "current": git_blob(EXPECTED_HEAD,
                                            "services/telegram_markup.py"),
                        "equal": git_blob(
                            OLD_CAPTURE_COMMIT,
                            "services/telegram_markup.py") == git_blob(
                            EXPECTED_HEAD,
                            "services/telegram_markup.py"),
                    },
                },
                "note": ("Existing real-product captured result text is retained; "
                         "media-scope candidate changes affect only scoped media "
                         "action labels, not the unban result path."),
            },
            "expected_contains": ["U11", "разбанен", "за 3, против 0",
                                   "эффект", "применён", "Срок",
                                   "бессрочный"],
            "expected_buttons": [],
        },
    ]
    base = OUT / "moderation/ban_unban"
    html_dir = base / "html"
    html_dir.mkdir(parents=True, exist_ok=True)
    for card in cards:
        (html_dir / f"{card['id']}.html").write_text(
            page_html(card), encoding="utf-8")
    payload = {
        "schema": "moderation-release-integration-349/owner-ban-cards/v1",
        "candidate": EXPECTED_HEAD,
        "candidate_tree": git("rev-parse", f"{EXPECTED_HEAD}^{{tree}}"),
        "version": EXPECTED_VERSION,
        "not_official_client": True,
        "existing_evidence": "evidence/moderation-owner-ban-347-r2",
        "existing_evidence_candidate": OLD_CAPTURE_COMMIT,
        "cards": cards,
    }
    (base / "cards.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"cards": [c["id"] for c in cards],
                      "fresh_ban_previews": 2,
                      "verified_unban_preview": True},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
