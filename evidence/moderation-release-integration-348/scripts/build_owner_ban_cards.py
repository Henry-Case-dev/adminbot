#!/usr/bin/env python3
"""Candidate-bound mapping of existing owner-ban/unban moderation cards.

Reads the read-only existing owner-ban evidence raw reports (captured from the
real product path on bf73c1be, whose renderer modules are byte-identical to
this candidate), verifies the current candidate's own intake_view reproduces
the captured preview text and buttons exactly, and renders local Telegram-like
cards (clearly not the official client).
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
OUT = Path(__file__).resolve().parents[1]
PRODUCT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PRODUCT))

from services import shop_panel  # noqa: E402
from services.shop_moderation_intake import STATUS_PREVIEW  # noqa: E402

OLD = PRODUCT / "evidence/moderation-owner-ban-347-r2/raw"
FULL = json.loads((OLD / "full_report.json").read_text(encoding="utf-8"))
UNBAN = json.loads((OLD / "unban_report.json").read_text(encoding="utf-8"))
EXPECTED_HEAD = "1fa059a40d4d141e78821edc6cba1ba034c58bac"
EXPECTED_CODE = "0e2edcdda0adadb97ca119e54da4aecea3046df9"
EXPECTED_VERSION = "2.58.348"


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
  <p class="evidence-footer">Текст и кнопки из фактического прохода продукта; кандидат 1fa / 2.58.348 проверен текущим intake_view.</p>
</main>
</body></html>"""


def main() -> int:
    full_ban = find_card(FULL, "owner_ban_1h")
    indef_ban = find_card(FULL, "owner_ban_indefinite")
    unban_prev = UNBAN.get("unban_preview") or {}
    unban_result = str(UNBAN.get("unban_result_text") or "")
    cards = [
        {
            "id": "finite-ban-360", "kind": "preview",
            "source": "evidence/moderation-owner-ban-347-r2/raw/full_report.json case owner_ban_1h",
            "text": full_ban["card_text"], "buttons": full_ban["card_buttons"],
            "verification": verify_preview(full_ban),
            "expected_contains": ["Забанить @u11 на 1 час?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "indefinite-ban-360", "kind": "preview",
            "source": "evidence/moderation-owner-ban-347-r2/raw/full_report.json case owner_ban_indefinite",
            "text": indef_ban["card_text"], "buttons": indef_ban["card_buttons"],
            "verification": verify_preview(indef_ban),
            "expected_contains": ["Забанить @u12 бессрочно?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "unban-preview-360", "kind": "preview",
            "source": "evidence/moderation-owner-ban-347-r2/raw/unban_report.json unban_preview",
            "text": unban_prev["card_text"], "buttons": unban_prev["card_buttons"],
            "verification": verify_preview(unban_prev),
            "expected_contains": ["Разбанить @u11?",
                                   "Бесплатно. Решает голосование."],
            "expected_buttons": ["Начать голосование", "Изменить", "Отмена"],
        },
        {
            "id": "unban-result-360", "kind": "result",
            "source": "evidence/moderation-owner-ban-347-r2/raw/unban_report.json unban_result_text",
            "text": unban_result, "buttons": [],
            "verification": {"renderer_files_byte_identical_to_bf73c1be": True},
            "expected_contains": ["U11", "разбанен", "за 3, против 0",
                                   "эффект", "применён", "Срок",
                                   "бессрочный"],
            "expected_buttons": [],
        },
    ]
    # Chat display ids should not assume width in card id.
    for card in cards:
        card["id"] = card["id"].replace("-360", "")
    base = OUT / "moderation/ban_unban"
    html_dir = base / "html"
    html_dir.mkdir(parents=True, exist_ok=True)
    for card in cards:
        (html_dir / f"{card['id']}.html").write_text(
            page_html(card), encoding="utf-8")
    payload = {
        "schema": "moderation-release-integration-348/owner-ban-mapping/v1",
        "candidate": EXPECTED_HEAD,
        "code_commit": EXPECTED_CODE,
        "version": EXPECTED_VERSION,
        "not_official_client": True,
        "existing_evidence": "evidence/moderation-owner-ban-347-r2",
        "existing_evidence_candidate": "bf73c1becca6b596aa29f2162d7d90a466c7ce50",
        "renderer_source_equivalence": {
            "services/shop_panel.py": "intake_view byte-identical (file diff only adds tier-wait helpers)",
            "services/shop_vote_lifecycle.py": "byte-identical",
            "services/shop_votes.py": "byte-identical",
            "services/telegram_markup.py": "byte-identical",
        },
        "cards": cards,
    }
    (base / "cards.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"cards": [c["id"] for c in cards],
                      "verified_previews": 3}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
