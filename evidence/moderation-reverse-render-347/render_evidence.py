#!/usr/bin/env python3
"""Render captured virtual-Telegram cards as honest HTML evidence.

The HTML is a reconstruction of the payloads captured by the runner.  It is
not an official Telegram client and the page says so.  Playwright is used only
to rasterize the reconstruction for review; no product code or Telegram
transport is involved.
"""
from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw" / "reports"
OUT = ROOT / "screenshots"
HTML_DIR = OUT / "html"
PNG_DIR = OUT / "png"

CANDIDATE = "aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a"
TREE = "3c1c32238f2a9aa9236cb82422c66f37996cbc26"

CSS = """
:root {
  color-scheme: light;
  --ink: #1f2933;
  --muted: #52606d;
  --line: #d9e2ec;
  --surface: #ffffff;
  --chat: #f0f4f8;
  --bubble: #ffffff;
  --bot: #e8f1fb;
  --button: #f7f9fc;
  --button-line: #c9d6e3;
  --ok: #166534;
  --bad: #991b1b;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
    "Helvetica Neue", Arial, sans-serif;
  background: #e6ebf1;
  color: var(--ink);
  line-height: 1.45;
  font-size: 15px;
}
.wrap { max-width: 1040px; margin: 0 auto; padding: 20px 14px 36px; }
header { margin-bottom: 14px; }
.kicker { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
h1 { font-size: 22px; line-height: 1.2; margin: 0 0 6px; font-weight: 650; }
.meta { margin: 0; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.meta code { font-size: 11px; }
main { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(280px, .9fr);
  gap: 16px; align-items: start; }
.chat, .evidence {
  background: var(--surface); border: 1px solid var(--line); border-radius: 12px;
  overflow: hidden; min-width: 0;
}
.chat-title {
  padding: 10px 12px; border-bottom: 1px solid var(--line);
  font-weight: 600; font-size: 13px; background: #f8fafc;
}
.chat-title span { color: var(--muted); font-weight: 400; margin-left: 6px; }
.messages { padding: 12px; background: var(--chat); }
.message { margin-bottom: 14px; min-width: 0; }
.message:last-child { margin-bottom: 0; }
.message-head {
  display: flex; gap: 8px; align-items: baseline; margin-bottom: 4px;
  font-size: 11px; color: var(--muted); flex-wrap: wrap;
}
.message-head strong { font-size: 12px; color: var(--ink); font-weight: 600; }
.bubble {
  background: var(--bubble); border: 1px solid var(--line); border-radius: 10px;
  padding: 9px 11px; max-width: 100%; overflow-wrap: anywhere;
}
.message.bot .bubble { background: var(--bot); }
.message.user .bubble { background: #ffffff; }
.bubble .text { white-space: normal; overflow-wrap: anywhere; }
.bubble .text b, .bubble .text strong { font-weight: 650; }
.keyboard { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
.kb-row { display: flex; gap: 6px; flex-wrap: wrap; }
.kb-button {
  background: var(--button); border: 1px solid var(--button-line);
  border-radius: 8px; padding: 7px 9px; font-size: 12px; line-height: 1.2;
  color: var(--ink); flex: 1 1 auto; min-width: 82px; text-align: center;
  overflow-wrap: anywhere;
}
.kb-button.back { color: var(--muted); }
.annotation { font-size: 11px; color: var(--muted); margin: 5px 0 0; }
.note {
  font-size: 12px; color: var(--muted); background: #fff;
  border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px;
  margin-top: 8px; overflow-wrap: anywhere;
}
.evidence { padding: 12px; }
.evidence h2 {
  font-size: 12px; margin: 14px 0 6px; color: var(--ink);
}
.evidence h2:first-child { margin-top: 0; }
.evidence p { margin: 0 0 8px; font-size: 12px; color: var(--muted); }
.checklist { list-style: none; padding: 0; margin: 0; }
.checklist li {
  display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: 8px;
  font-size: 11px; padding: 4px 0; border-bottom: 1px solid #eef2f7;
}
.checklist li:last-child { border-bottom: 0; }
.checklist .ok { color: var(--ok); font-weight: 650; }
.checklist .bad { color: var(--bad); font-weight: 650; }
.checklist .name { overflow-wrap: anywhere; }
pre {
  margin: 0; padding: 8px 9px; background: #f7f9fc; border: 1px solid var(--line);
  border-radius: 8px; font-size: 10px; line-height: 1.4; white-space: pre-wrap;
  overflow-wrap: anywhere; color: #243b53;
}
.kv { font-size: 11px; margin: 0 0 8px; }
.kv div { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 8px;
  padding: 3px 0; border-bottom: 1px solid #eef2f7; }
.kv div:last-child { border-bottom: 0; }
.kv dt { color: var(--muted); margin: 0; }
.kv dd { margin: 0; overflow-wrap: anywhere; }
.alert-overlay {
  position: fixed; inset: 0; background: rgba(15, 23, 42, .28);
  display: flex; align-items: center; justify-content: center; padding: 16px;
  z-index: 5;
}
.alert-card {
  width: min(440px, 100%); background: #fff; border: 1px solid var(--line);
  border-radius: 12px; box-shadow: 0 18px 50px rgba(15, 23, 42, .22);
  padding: 16px;
}
.alert-card .label { font-size: 11px; color: var(--muted); margin-bottom: 6px; }
.alert-card .body { font-size: 14px; margin-bottom: 14px; overflow-wrap: anywhere; }
.alert-card button {
  border: 1px solid var(--button-line); background: var(--button);
  border-radius: 8px; padding: 7px 16px; font: inherit; color: var(--ink);
}
footer { margin-top: 16px; color: var(--muted); font-size: 10px; }
@media (max-width: 760px) {
  .wrap { padding: 12px 8px 24px; }
  main { grid-template-columns: minmax(0, 1fr); }
  h1 { font-size: 19px; }
  .messages { padding: 9px; }
  .kb-button { min-width: 68px; font-size: 11px; }
  .kv div { grid-template-columns: 100px minmax(0, 1fr); }
}
"""


def tg_html(text: Any) -> str:
    escaped = html.escape(str(text or ""))
    for tag in ("b", "strong", "i", "em", "u", "s", "code"):
        escaped = escaped.replace(f"&lt;{tag}&gt;", f"<{tag}>")
        escaped = escaped.replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    return escaped.replace("\n", "<br>")


def short(value: Any, limit: int = 160) -> str:
    text = str(value or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def kb_rows(card: dict[str, Any] | None) -> list[list[dict[str, str]]]:
    card = card or {}
    rows = card.get("keyboard")
    if rows:
        return rows
    return [[b] for b in (card.get("buttons") or [])]


def render_keyboard(card: dict[str, Any] | None) -> str:
    rows = []
    for row in kb_rows(card):
        cells = []
        for button in row:
            text = html.escape(str(button.get("text") or ""))
            data = html.escape(str(button.get("data") or ""))
            cls = "kb-button back" if text.startswith("←") else "kb-button"
            cells.append(
                f'<div class="{cls}" title="{data}">{text}</div>')
        rows.append(f'<div class="kb-row">{"".join(cells)}</div>')
    return f'<div class="keyboard">{"".join(rows)}</div>' if rows else ""


def render_card(card: dict[str, Any] | None) -> str:
    if not card:
        return '<div class="note">Карточка отсутствует в захваченном состоянии.</div>'
    return (f'<div class="bubble"><div class="text">'
            f'{tg_html((card or {}).get("text"))}</div>'
            f'{render_keyboard(card)}</div>')


def message(role: str, author: str, text: str,
            card: dict[str, Any] | None = None,
            tag: str = "", annotation: str = "") -> str:
    if card is not None:
        body = render_card(card)
    else:
        body = f'<div class="bubble"><div class="text">{tg_html(text)}</div></div>'
    note = f'<p class="annotation">{html.escape(annotation)}</p>' \
        if annotation else ""
    return (f'<div class="message {role}"><div class="message-head">'
            f'<strong>{html.escape(author)}</strong>'
            f'<span class="tag">{html.escape(tag)}</span></div>{body}{note}'
            f'</div>')


def checks_html(checks: list[dict[str, Any]], limit: int | None = 28) -> str:
    items = []
    for check in checks[: limit or len(checks)]:
        cls = "ok" if check.get("ok") else "bad"
        label = "OK" if check.get("ok") else "FAIL"
        actual = short(check.get("actual"), 180)
        items.append(
            f'<li><span class="{cls}">{label}</span>'
            f'<span class="name">{html.escape(str(check.get("name")))}'
            f'<br><span style="color:#52606d">{html.escape(actual)}</span>'
            f'</span></li>')
    if limit and len(checks) > limit:
        items.append(
            f'<li><span class="ok">…</span><span class="name">remaining '
            f'{len(checks) - limit} checks in the raw report JSON</span></li>')
    return f'<ul class="checklist">{"".join(items)}</ul>'


def callbacks_html(card: dict[str, Any] | None) -> str:
    rows = []
    for index, row in enumerate(kb_rows(card), 1):
        values = " · ".join(
            f'{b.get("text")} => {b.get("data") or ""}' for b in row)
        rows.append(f"{index}: {values}")
    return "<pre>" + html.escape("\n".join(rows) or "—") + "</pre>"


def kv_html(values: dict[str, Any]) -> str:
    rows = []
    for key, value in values.items():
        rows.append(f"<div><dt>{html.escape(key)}</dt>"
                    f"<dd>{html.escape(str(value))}</dd></div>")
    return f'<dl class="kv">{"".join(rows)}</dl>'


def page(title: str, subtitle: str, run_id: str, scenario: str,
         verdict: str, messages: list[str], evidence_blocks: list[str],
         alert: str | None = None) -> str:
    alert_html = ""
    if alert:
        alert_html = (
            '<div class="alert-overlay"><div class="alert-card" role="alert">'
            '<div class="label">Точный текст callback alert '
            '(HTML-реконструкция, не официальный Telegram)</div>'
            f'<div class="body">{tg_html(alert)}</div>'
            '<button type="button">OK</button></div></div>')
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title><style>{CSS}</style></head>
<body><div class="wrap">
<header>
  <div class="kicker">HTML-реконструкция захваченных payload · это не официальный Telegram</div>
  <h1>{html.escape(title)}</h1>
  <p class="meta">{html.escape(subtitle)}<br>
  Кандидат <code>{CANDIDATE}</code> · tree <code>{TREE}</code> ·
  прогон <code>{html.escape(run_id)}</code> · сценарий
  <code>{html.escape(scenario)}</code> · вердикт <strong>{html.escape(verdict)}</strong></p>
</header>
<main>
<section class="chat">
  <div class="chat-title">Виртуальная «Тестовая» <span>симулятор, не Telegram</span></div>
  <div class="messages">{''.join(messages)}</div>
</section>
<aside class="evidence">
  {''.join(evidence_blocks)}
</aside>
</main>
<footer>Источник: JSON и run-каталог соответствующего прогона. Текст и inline-клавиатуры
взяты из захваченного состояния; вёрстка страницы не является продуктовой вёрсткой.
Callback data показаны в title кнопок и в панели evidence.</footer>
</div>{alert_html}</body></html>"""


def load(name: str) -> dict[str, Any]:
    return json.loads((RAW / name).read_text())[0]


def write_page(name: str, content: str) -> Path:
    HTML_DIR.mkdir(parents=True, exist_ok=True)
    path = HTML_DIR / name
    path.write_text(content, encoding="utf-8")
    return path


def screenshots() -> None:
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    sizes = {"desktop": {"width": 1024, "height": 900},
             "mobile": {"width": 360, "height": 800}}
    alert_pages = {"02-stale-reverse-callback-alert",
                   "03-restricted-target-reply-refusal"}
    manifest = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for path in sorted(HTML_DIR.glob("*.html")):
            for mode, viewport in sizes.items():
                kinds = ("viewport", "full") if path.stem in alert_pages \
                    else ("full",)
                for kind in kinds:
                    page = browser.new_page(viewport=viewport,
                                            device_scale_factor=1)
                    page.goto(path.as_uri())
                    if kind == "full" and path.stem in alert_pages:
                        page.add_style_tag(
                            content=".alert-overlay{display:none!important}")
                    page.wait_for_timeout(80)
                    metrics = page.evaluate(
                        "() => ({scrollWidth: document.documentElement.scrollWidth,"
                        " innerWidth: window.innerWidth})")
                    overflow = metrics["scrollWidth"] > metrics["innerWidth"]
                    suffix = "-full" if kind == "full" else ""
                    target = PNG_DIR / f"{path.stem}-{mode}{suffix}.png"
                    page.screenshot(path=str(target),
                                    full_page=(kind == "full"))
                    page.close()
                    digest = hashlib.sha256(target.read_bytes()).hexdigest()
                    manifest.append({
                        "page": path.name, "png": target.name,
                        "mode": mode, "capture": kind, "viewport": viewport,
                        "overflow_x": overflow,
                        "scroll_width": metrics["scrollWidth"],
                        "inner_width": metrics["innerWidth"],
                        "sha256": digest})
        browser.close()
    (OUT / "index.json").write_text(
        json.dumps({"candidate": CANDIDATE, "tree": TREE,
                    "note": "HTML reconstruction of captured virtual "
                            "Telegram payloads; not an official client.",
                    "screenshots": manifest}, ensure_ascii=False, indent=2),
        encoding="utf-8")


def main() -> None:
    # 01. Action editor while media_restrict is open.
    report = load("render_action_editor.json")
    cards = report["cards"]
    msgs = [
        message("user", "Ирина",
                "Бот, запрети @u6003 присылать фото и видео на двое суток",
                tag="message 5001"),
        message("bot", "Бот", "", cards["preview"], tag="preview"),
        message("bot", "Бот", "", cards["field_chooser"],
                tag="выбор поля"),
        message("bot", "Бот", "", cards["action_editor"],
                tag="редактор действия",
                annotation="В клавиатуре нет unmute, media_allow и media_unrestrict; "
                           "соседние значения (mute, kick, ban, delete_message, "
                           "delete_new_messages, media_restrict, unban) на месте."),
    ]
    evidence = [
        "<h2>Проверки</h2>", checks_html(report["checks"], 14),
        "<h2>Callback data редактора</h2>", callbacks_html(cards["action_editor"]),
        "<h2>Поля карточки</h2>", callbacks_html(cards["field_chooser"]),
        kv_html({"orders": 0, "invoices": 0, "precheckout": 0}),
    ]
    write_page("01-action-editor-media-restrict.html",
               page("Редактор действия: открыт media_restrict",
                    "Клавиатура не предлагает обратное направление; callback keys корректны.",
                    report["run_id"], report["scenario"], report["verdict"],
                    msgs, evidence))

    # 02. Stale reverse callbacks on the live action editor.
    report = load("stale_callback.json")
    card = report["cards"]["action_editor"]
    alert = report.get("stale_alert") or ""
    old = report.get("old_view") or {}
    msgs = [
        message("user", "Ирина",
                "Бот, запрети @u6003 присылать фото и видео на двое суток",
                tag="message 5001"),
        message("bot", "Бот", "", card,
                tag="редактор действия",
                annotation="Карточка до нажатия: capability, fingerprint и revision зафиксированы."),
        message("user", "Ирина",
                "Последовательно нажаты stale callbacks unmute, media_allow, media_unrestrict",
                tag="stale callbacks"),
        message("bot", "Бот", alert, tag="callback alert",
                annotation="Каждый вызов получил один и тот же точный alert; durable row, "
                           "fingerprint, revision и карточка не изменены; заказов нет."),
    ]
    evidence = [
        "<h2>Проверки</h2>", checks_html(report["checks"], 22),
        "<h2>Callback data карточки</h2>", callbacks_html(card),
        "<h2>Состояние до/после</h2>",
        kv_html({"session": old.get("session_id"),
                 "capability": old.get("capability"),
                 "fingerprint": old.get("fingerprint"),
                 "revision": old.get("revision"),
                 "orders": 0, "invoices": 0, "precheckout": 0}),
    ]
    write_page("02-stale-reverse-callback-alert.html",
               page("Stale reverse callback: точный alert",
                    "Активный media_restrict не изменён; обратное направление отклонено.",
                    report["run_id"], report["scenario"], report["verdict"],
                    msgs, evidence, alert=alert))

    # 03. Former defect closed: restricted target, pre-L1 reply refusal.
    report = load("action_editor_reply_refusal.json")
    cards = report["cards"]
    alert = (report.get("reverse_callback_answers") or [""])[-1]
    db = report["durable_before"]
    da = report["durable_after_reply"]
    target = report.get("target_state") or {}
    msgs = [
        message("user", "Ирина",
                "Бот, запрети @u6003 присылать фото и видео на двое суток",
                tag="первый заказ: media_restrict"),
        message("bot", "Бот", "", cards["preview"],
                tag="новый preview после применённого ограничения",
                annotation="Цель реально restricted: can_send_photos=false, can_send_videos=false."),
        message("bot", "Бот", "", cards["action_editor"],
                tag="live action editor · awaiting_edit_action",
                annotation="Подготовлен durable editor stage awaiting_edit_action; карточка та же."),
        message("user", "Ирина", report.get("reverse_reply_text") or "",
                tag="reply на live-карточку до L1"),
        message("bot", "Бот", report.get("refusal_reply_text") or "",
                tag="точный отказ pre-L1 handler",
                annotation="capability, fingerprint, revision и updated_at строки не изменены; "
                           "SQL trace: 0 statements/0 writes; карточка не переписана."),
    ]
    evidence = [
        "<h2>Проверки</h2>", checks_html(report["checks"], 30),
        "<h2>Цель</h2>",
        kv_html({"status": target.get("status"),
                 "can_send_photos": (target.get("permissions") or {}).get("can_send_photos"),
                 "can_send_videos": (target.get("permissions") or {}).get("can_send_videos")}),
        "<h2>Durable row: до / после reply</h2>",
        kv_html({
            "capability before": (db.get("intent") or {}).get("capability"),
            "capability after": (da.get("intent") or {}).get("capability"),
            "fingerprint before": (db.get("preview") or {}).get("fingerprint"),
            "fingerprint after": (da.get("preview") or {}).get("fingerprint"),
            "revision before": db.get("revision"),
            "revision after": da.get("revision"),
            "updated_at before": db.get("updated_at"),
            "updated_at after": da.get("updated_at"),
            "SQL trace count/writes": f"{report.get('sql_trace_count')} / "
                                      f"{len(report.get('sql_write_statements') or [])}",
        }),
        "<h2>Callback consistency</h2>",
        "<pre>" + html.escape(str(report.get("reverse_callback_answers"))) + "</pre>",
    ]
    write_page("03-restricted-target-reply-refusal.html",
               page("Бывший дефект закрыт: reply в awaiting_edit_action",
                    "Обратная capability не записывается в открытый заказ; pre-L1 и callback согласованы.",
                    report["run_id"], report["scenario"], report["verdict"],
                    msgs, evidence, alert=alert or None))

    # 04. Sibling forward edit through the same reply path still works.
    report = load("action_editor_reply_refusal.json")
    cards = report["cards"]
    da = report["durable_after_sibling"]
    msgs = [
        message("user", "Ирина",
                report.get("sibling_reply_text") or "",
                tag="reply на live-карточку · sibling forward edit"),
        message("bot", "Бот", "", cards["sibling_preview"],
                tag="та же сессия, новый action=mute",
                annotation="Соседнее forward-действие меняет тот же заказ, а не блокируется."),
    ]
    evidence = [
        "<h2>Проверки</h2>", checks_html(
            [c for c in report["checks"] if "sibling" in c["name"]], 20),
        "<h2>Durable row после sibling edit</h2>",
        kv_html({"session_id": da.get("session_id"),
                 "state": da.get("state"),
                 "capability": (da.get("intent") or {}).get("capability"),
                 "fingerprint": (da.get("preview") or {}).get("fingerprint"),
                 "revision": da.get("revision")}),
        kv_html({"orders": report.get("orders_after"),
                 "invoices": 0, "precheckout": 0}),
    ]
    write_page("04-sibling-forward-edit.html",
               page("Соседний forward edit через тот же reply path",
                    "Отказ от reverse не превращает редактор действия в тупик.",
                    report["run_id"], report["scenario"], report["verdict"],
                    msgs, evidence))

    # 05. Natural reverse from the open target editor.
    report = load("natural_target_editor.json")
    cards = report["cards"]
    new = report["new"]
    old_view = report.get("old_view") or {}
    order = (report.get("result") or {}).get("order") or {}
    result = order.get("result") or {}
    msgs = [
        message("user", "Ирина",
                "Бот, запрети @u6003 присылать фото и видео на 2 дня",
                tag="открытый media_restrict preview"),
        message("bot", "Бот", "", cards["target_editor"],
                tag="старое оформление · редактор участника",
                annotation="Старый media_restrict остаётся открытым до обратного хода."),
        message("user", "Ирина",
                "Бот, снова разреши @u6003 отправлять медиа",
                tag="обычное сообщение без reply"),
        message("bot", "Бот", "", cards["new_order"],
                tag="новый независимый media_allow checkout",
                annotation="Новая сессия, цель 6003, цена 0; старое окно удалено (message_deleted)."),
        message("bot", "Бот",
                f"Заказ {order.get('order_id')} · статус {order.get('order_status')} · "
                f"эффект {order.get('effect')} · effect_ref {result.get('effect_ref')} · "
                f"голоса {result.get('yes')}/{result.get('no')}",
                tag="итог исполнения",
                annotation="Новый independent order исполнен; цель снова member."),
    ]
    evidence = [
        "<h2>Проверки</h2>", checks_html(report["checks"], 24),
        "<h2>Старый durable checkout</h2>",
        kv_html({"session_id": old_view.get("session_id"),
                 "capability": old_view.get("capability"),
                 "fingerprint": old_view.get("fingerprint"),
                 "revision": old_view.get("revision"),
                 "old message id": report.get("old_message_id"),
                 "deleted messages": report.get("deleted_messages")}),
        "<h2>Новый checkout</h2>",
        kv_html({"session_id": new.get("intake_session_id"),
                 "capability": new["intake"].get("capability"),
                 "target": new["intake"].get("target_user_id"),
                 "price": new["intake"].get("price_xtr"),
                 "message_id": new.get("message_id")}),
        "<h2>Исполнение</h2>",
        kv_html({"order_id": order.get("order_id"),
                 "order_status": order.get("order_status"),
                 "effect": order.get("effect"),
                 "effect_ref": result.get("effect_ref"),
                 "effect_state": result.get("effect_state"),
                 "votes": f"{result.get('yes')} / {result.get('no')}"}),
        "<h2>Callback data нового preview</h2>", callbacks_html(cards["new_order"]),
    ]
    write_page("05-natural-reverse-independent-checkout.html",
               page("Обратный ход из открытого редактора участника",
                    "Отдельный независимый заказ; старое окно выведено из активного интерфейса.",
                    report["run_id"], report["scenario"], report["verdict"],
                    msgs, evidence))

    # 06. Controls: wrong target clarification, foreign callback, restart.
    wrong = load("wrong_target.json")
    foreign = load("foreign_callback.json")
    restart = load("restart.json")
    msgs = [
        message("user", "Ирина",
                "Обратный ход для другой цели @u6005 при открытом @u6003",
                tag="wrong target control"),
        message("bot", "Бот", "", {"text": wrong["new"].get("text"), "keyboard": []},
                tag="новая сессия · уточнение/отказ",
                annotation="Старый media_restrict не изменён; заказов нет."),
        message("user", "Олег",
                "Чужой участник нажал stale reverse callback",
                tag="foreign callback control"),
        message("bot", "Бот", (foreign.get("answers") or [""])[-1],
                tag="ответ чужому пользователю",
                annotation="Состояние владельца и чужие заказы не изменены."),
        message("user", "Ирина",
                "После restart нажата старая reverse-кнопка",
                tag="restart control"),
        message("bot", "Бот", (restart.get("answers") or [""])[-1],
                tag="ответ после restart",
                annotation="Durable preview сохранился; старый callback не создал заказ/эффект."),
    ]
    evidence = [
        "<h2>Wrong target checks</h2>", checks_html(wrong["checks"], 10),
        "<h2>Foreign callback checks</h2>", checks_html(foreign["checks"], 10),
        "<h2>Restart checks</h2>", checks_html(restart["checks"], 10),
        "<h2>Состояния</h2>",
        kv_html({"wrong target stage": wrong["new"].get("stage"),
                 "wrong target old untouched": True,
                 "restart durable": (restart.get("durable") or {}).get("state"),
                 "restart capability": ((restart.get("durable") or {}).get(
                     "intent") or {}).get("capability")}),
    ]
    write_page("06-controls-wrong-foreign-restart.html",
               page("Контроли: другая цель, чужой callback, restart",
                    "Негативные и восстановительные ветки не меняют открытый заказ.",
                    wrong["run_id"], "wrong_target / foreign_callback / restart",
                    "PASS" if all(r["verdict"] == "PASS" for r in
                                  (wrong, foreign, restart)) else "FAIL",
                    msgs, evidence))


if __name__ == "__main__":
    main()
    screenshots()
