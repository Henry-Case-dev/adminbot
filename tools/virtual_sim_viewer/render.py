"""Server-rendered HTML for the local simulation viewer.

Everything is HTML-escaped; the page loads no external resources and talks
only to its own loopback server.  Text is written in user-facing Russian by
function (Law 11); raw identifiers stay inside the technical details block.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Iterable, Mapping

from .model import (
    _fmt_utc_epoch,
    effect_state_label,
    order_status_label,
    role_label,
    status_label,
    TRANSCRIPT_CATEGORIES,
)

_TAG = re.compile(r"<[^>]+>")
_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]+")
_ROLE_EMOJI = {"owner": "👑", "administrator": "🛡️", "member": "👤",
               "bot": "🤖"}


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def _attr(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _safe_id(value: Any) -> str:
    return _SAFE_ID.sub("-", str(value or "")).strip("-") or "x"


def _chat_text(value: Any) -> str:
    raw = _TAG.sub("", str(value or ""))
    return _esc(raw).replace("\n", "<br>")


CHECK_VALUE_LABELS = {
    "restricted": "ограничен",
    "member": "в чате",
    "creator": "владелец",
    "administrator": "администратор",
    "kicked": "заблокирован",
    "left": "вышел",
    "approved": "одобрено",
    "rejected": "отклонено",
    "delivered": "доставлено",
    "executed": "исполнено",
    "completed": "подготовлено",
    "authorized_unpaid": "ожидает оплату",
}


def _value_label(value: Any) -> str:
    if value is True:
        return "да"
    if value is False:
        return "нет"
    if value is None:
        return "—"
    text = str(value)
    return CHECK_VALUE_LABELS.get(text, text)


def _price_label(price: Any) -> str:
    try:
        amount = int(price)
    except (TypeError, ValueError):
        return _esc(price)
    return "бесплатно" if amount == 0 else f"{amount} ⭐"


def _votes(count: Any) -> str:
    try:
        number = int(count)
    except (TypeError, ValueError):
        number = 0
    if number % 10 == 1 and number % 100 != 11:
        word = "голос"
    elif 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        word = "голоса"
    else:
        word = "голосов"
    return f"{number} {word}"


def _person_chips(person: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Role/status chips without repeating the same word twice."""
    role = str(person.get("role") or "member")
    status = str(person.get("status") or "member")
    until = person.get("until_label") or ""
    abnormal = status in ("restricted", "kicked", "left")
    chips: list[tuple[str, str]] = []
    if abnormal:
        label = person.get("status_label") or status_label(status)
        if status == "restricted" and until:
            label += f" · до {until}"
        chips.append(("status", label))
        if role in ("owner", "creator", "administrator", "bot"):
            chips.append(("role", person.get("role_label") or role_label(role)))
    else:
        chips.append(("role", person.get("role_label") or role_label(role)))
    return chips


def _short(text: Any, limit: int = 18) -> str:
    value = str(text or "")
    return value if len(value) <= limit else value[: limit - 1] + "…"


# -- transcript -------------------------------------------------------------
def render_item(item: Mapping[str, Any],
                polls_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    seq = int(item.get("seq") or 0)
    category = str(item.get("category") or "")
    kind = str(item.get("type") or "")
    vt = _esc(item.get("virtual_time_label") or "")
    head = (f'<span class="vt" title="Виртуальное время">'
            f'{vt}</span>' if vt else "")
    base = (f'data-seq="{seq}" data-cat="{_attr(category)}" '
            f'data-type="{_attr(kind)}"')

    if kind == "message_sent":
        message_id = item.get("message_id")
        deleted = ('<span class="tag danger">удалено</span>'
                   if item.get("deleted") else "")
        reply = ""
        if item.get("reply_to"):
            reply = (f'<a class="reply" href="#msg-{_safe_id(item["reply_to"])}">'
                     f'↪ ответ на сообщение #{_esc(item["reply_to"])}</a>')
        return (
            f'<div class="item msg bot" {base} id="msg-{_safe_id(message_id)}">'
            f'<div class="msg-head"><span class="who">🤖 Бот</span>{head}'
            f'{deleted}</div>{reply}'
            f'<div class="msg-body">{_chat_text(item.get("text"))}</div></div>')

    if kind == "poll_created":
        pid = item.get("poll_id")
        poll = polls_by_id.get(str(pid))
        if poll:
            rows = poll.get("options") or []
            counts = [int(option.get("count") or 0) for option in rows]
            closed = bool(poll.get("closed"))
            status = "Закрыто" if closed else "Открыто"
            total = int(poll.get("total") or 0)
        else:
            rows = [{"text": option} for option in (item.get("options") or [])]
            counts = [0] * len(rows)
            status = "Открыто"
            total = 0
        options_html = "".join(
            f'<li><span class="opt-text">{_esc(row.get("text"))}</span>'
            f'<span class="opt-count" data-opt="{index}">{counts[index] if index < len(counts) else 0}</span></li>'
            for index, row in enumerate(rows))
        return (
            f'<div class="item poll" {base} data-poll-id="{_attr(pid)}" '
            f'id="poll-{_safe_id(pid)}">'
            f'<div class="poll-head">🗳️ Голосование</div>'
            f'<div class="poll-q">{_esc(item.get("question"))}</div>'
            f'<ul class="poll-opts">{options_html}</ul>'
            f'<div class="poll-foot" data-role="poll-status">{status} · '
            f'{_votes(total)}</div></div>')

    if kind in ("poll_closed_by_timer", "poll_stopped"):
        if kind == "poll_closed_by_timer":
            text = (f'Голосование закрыто по таймеру · '
                    f'{int(item.get("total") or 0)} голосов')
        else:
            text = (f'Голосование закрыто вручную · '
                    f'{int(item.get("total") or 0)} голосов')
        return (f'<div class="item system" {base}><span class="sys-text">'
                f'{text}</span></div>')

    if kind == "ballot":
        who = _esc(item.get("user_label"))
        if item.get("retracted"):
            text = f"Голос отозван: {who}"
        else:
            choices = ", ".join(item.get("option_texts") or [])
            text = f"Голос: {who} — «{_esc(choices)}»"
        return (f'<div class="item system ballot" {base}>'
                f'<span class="sys-text">{text}</span></div>')

    if category == "effect":
        effect_kind = item.get("effect_kind")
        who = _esc(item.get("user_label"))
        until = int(item.get("until_date") or 0)
        until_text = _fmt_utc_epoch(until)
        if effect_kind == "restrict":
            suffix = " · мут" if item.get("muted") else ""
            expiry = f" · до {until_text}" if until_text else " · бессрочно"
            text = f"Ограничение: {who}{suffix}{expiry}"
        elif effect_kind == "expire":
            text = f"Ограничение снято по сроку: {who}"
        elif effect_kind == "ban":
            expiry = f" · до {until_text}" if until_text else ""
            text = f"Заблокирован: {who}{expiry}"
        else:
            text = f"Разблокирован: {who}"
        return (f'<div class="item system effect" {base}>'
                f'<span class="sys-text">{text}</span></div>')

    if category == "chat":
        chat_kind = item.get("chat_kind")
        message_id = _esc(item.get("message_id"))
        labels = {"pin": f"Закреплено сообщение #{message_id}",
                  "unpin": f"Снято закрепление · сообщение #{message_id}",
                  "delete": f"Удалено сообщение #{message_id}"}
        return (f'<div class="item system" {base}><span class="sys-text">'
                f'{labels.get(chat_kind, "Изменение в чате")}</span></div>')

    if category == "shop":
        if item.get("shop_kind") == "order":
            text = (f'Магазин: {_esc(item.get("product_label"))} · '
                    f'покупатель {_esc(item.get("buyer_label"))} · '
                    f'{_price_label(item.get("price"))} · '
                    f'{_esc(order_status_label(item.get("status")))}')
        else:
            text = (f'Заказ исполнен: {_esc(_short(item.get("order_id")))} · '
                    f'{_esc(order_status_label(item.get("status")))}')
        return (f'<div class="item system shop" {base}>'
                f'<span class="sys-text">{text}</span></div>')

    if category == "order":
        return (f'<div class="item system" {base}><span class="sys-text">'
                f'Статус заказа: {_esc(order_status_label(item.get("status")))}'
                f'</span></div>')

    if category == "vote":
        decision = "одобрено" if item.get("approved") else "отклонено"
        until = int(item.get("effect_until") or 0)
        until_text = _fmt_utc_epoch(until)
        text = (f'Итог голосования: «За» {_esc(item.get("yes"))} · '
                f'«Против» {_esc(item.get("no"))} → {decision}; '
                f'эффект {_esc(effect_state_label(item.get("effect_state")))}')
        if until_text:
            text += f" · до {_esc(until_text)}"
        return (f'<div class="item system vote-result" {base}>'
                f'<span class="sys-text">{text}</span></div>')

    if category == "restart":
        return (f'<div class="item system restart" {base}>'
                f'<span class="sys-text">♻️ {_esc(item.get("text"))}</span></div>')

    if category == "error":
        return (f'<div class="item system error-item" {base} '
                f'id="err-{seq}"><span class="sys-text">⚠️ Ошибка: '
                f'{_esc(item.get("message"))}</span></div>')

    # Unknown event: keep it visible but compact.
    return (f'<div class="item system" {base}><span class="sys-text">'
            f'{_esc(kind)}</span></div>')


def render_check_row(item: Mapping[str, Any]) -> str:
    seq = int(item.get("seq") or 0)
    ok = bool(item.get("ok"))
    css = "ok" if ok else "bad"
    mark = "✓" if ok else "✗"
    return (
        f'<li class="check {css}" data-seq="{seq}">'
        f'<div class="check-name"><span class="mark">{mark}</span> '
        f'{_esc(item.get("name"))}</div>'
        f'<div class="check-detail">Ожидалось: '
        f'<code>{_esc(_value_label(item.get("expected")))}</code> · '
        f'Получено: <code>{_esc(_value_label(item.get("actual")))}</code></div>'
        f'</li>')


# -- state panels -----------------------------------------------------------
def render_participants(participants: Iterable[Mapping[str, Any]]) -> str:
    rows = list(participants)
    if not rows:
        return '<p class="muted">Нет данных об участниках.</p>'
    items = []
    for person in rows:
        role = person.get("role_label") or role_label(person.get("role"))
        emoji = _ROLE_EMOJI.get(str(person.get("role") or ""), "👤")
        chips = _person_chips(person)
        chips_html = "".join(
            f'<span class="{cls}">{_esc(text)}</span>'
            for cls, text in chips)
        items.append(
            f'<li class="person" data-status="{_attr(person.get("status"))}">'
            f'<span class="pname">{emoji} {_esc(person.get("label"))}</span>'
            f'{chips_html}</li>')
    return f'<ul class="people">{"".join(items)}</ul>'


def render_polls(polls: Iterable[Mapping[str, Any]]) -> str:
    rows = list(polls)
    if not rows:
        return '<p class="muted">Голосований пока нет.</p>'
    cards = []
    for poll in rows:
        options = "".join(
            f'<li><span class="opt-text">{_esc(option.get("text"))}</span>'
            f'<span class="opt-count">{int(option.get("count") or 0)}</span></li>'
            for option in (poll.get("options") or []))
        status = poll.get("status_label") or (
            "Закрыто" if poll.get("closed") else "Открыто")
        cards.append(
            f'<div class="poll-card">'
            f'<div class="poll-q">{_esc(poll.get("question"))}</div>'
            f'<ul class="poll-opts">{options}</ul>'
            f'<div class="poll-foot">{_esc(status)} · '
            f'{_votes(int(poll.get("total") or 0))}</div></div>')
    return "".join(cards)


def render_time(stage: Mapping[str, Any] | None) -> str:
    if not stage:
        return '<p class="muted">Время ещё не зафиксировано.</p>'
    virtual = stage.get("virtual_time_label") or "—"
    real = stage.get("recorded_at_label") or "—"
    return (
        '<div class="clock">'
        '<div class="clock-row"><span class="clock-tag sim">виртуальное</span>'
        f'<span class="clock-value">{_esc(virtual)}</span></div>'
        '<div class="clock-row"><span class="clock-tag real">реальное</span>'
        f'<span class="clock-value muted">{_esc(real)}</span></div></div>')


# -- pages ------------------------------------------------------------------
_STYLE = """
:root{
  --bg:#eef1f8; --card:#ffffff; --ink:#16202e; --muted:#67758a;
  --line:#dbe2ef; --accent:#3b5bdb; --accent-weak:#e8edfd;
  --ok:#1f8a4c; --ok-bg:#e6f6ec; --bad:#c0392b; --bad-bg:#fdecea;
  --warn:#a86400; --warn-bg:#fdf1dc; --sim:#6d28d9; --sim-bg:#f1eafe;
  --real:#4b5563;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--bg);color:var(--ink);
  font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;
  overflow-x:hidden}
a{color:var(--accent)}
.wrap{max-width:1180px;margin:0 auto;padding:18px 16px 90px}
header.top{padding:8px 2px 16px}
h1{font-size:22px;margin:6px 0 4px;overflow-wrap:anywhere}
h2{font-size:15px;margin:0 0 10px;color:var(--muted);
  text-transform:uppercase;letter-spacing:.04em}
.sub{color:var(--muted);margin:0 0 10px;overflow-wrap:anywhere}
.badges{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
.badge{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;
  border-radius:999px;font-size:12.5px;font-weight:600;border:1px solid transparent}
.badge.sim{background:var(--sim-bg);color:var(--sim);border-color:#d9c9fb}
.badge.scope{background:#eef2f7;color:#4b5563;border-color:#d7dee9}
.badge.pass{background:var(--ok-bg);color:var(--ok)}
.badge.fail{background:var(--bad-bg);color:var(--bad)}
.badge.partial{background:var(--warn-bg);color:var(--warn)}
.badge.running{background:var(--accent-weak);color:var(--accent)}
.sim-banner{border:1px dashed #c9b6f4;background:linear-gradient(180deg,#faf7ff,#f3edff);
  color:#4c1d95;border-radius:12px;padding:10px 14px;margin:10px 0;font-size:13.5px}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:16px;align-items:start}
@media(max-width:900px){.layout{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:14px 16px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.chat-card{min-height:320px}
.transcript{display:flex;flex-direction:column;gap:10px}
.item{max-width:100%;overflow-wrap:anywhere}
.item.msg{max-width:min(720px,100%)}
.item.msg .msg-head{display:flex;gap:8px;align-items:center;font-size:12.5px;
  color:var(--muted);margin-bottom:4px}
.item.msg .who{font-weight:600;color:#2b3a55}
.msg-body{background:#f6f8fc;border:1px solid var(--line);border-radius:12px;
  padding:9px 12px;white-space:normal}
.reply{display:inline-block;font-size:12px;color:var(--accent);
  margin:0 0 4px 4px}
.vt{font-size:11.5px;color:#8a94a6;background:#f2f5fa;border-radius:6px;
  padding:1px 6px;white-space:nowrap}
.tag.danger{background:var(--bad-bg);color:var(--bad);font-size:11px;
  border-radius:6px;padding:1px 6px;margin-left:6px}
.item.system{align-self:center;text-align:center;color:var(--muted);font-size:13px;
  background:#f3f5fa;border:1px solid var(--line);border-radius:999px;
  padding:4px 12px;max-width:100%}
.item.system .sys-text{overflow-wrap:anywhere}
.item.effect{background:#f5f0ff;border-color:#e2d4ff;color:#4c1d95}
.item.vote-result{background:#eef8f1;border-color:#cfe9d8;color:#186b3c;font-weight:600}
.item.error-item{background:var(--bad-bg);border-color:#f6c9c2;color:var(--bad);font-weight:600}
.item.restart{background:#eef2ff;border-color:#d6dcfb;color:#3730a3}
.item.poll{align-self:flex-start;background:#fff;border:1px solid var(--line);
  border-radius:12px;padding:10px 12px;min-width:240px}
.poll-head{font-size:12.5px;color:var(--muted);margin-bottom:2px}
.poll-q{font-weight:600;margin-bottom:6px;overflow-wrap:anywhere}
.poll-opts{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:3px}
.poll-opts li{display:flex;justify-content:space-between;gap:12px;
  background:#f7f9fc;border-radius:8px;padding:3px 9px}
.poll-foot{font-size:12.5px;color:var(--muted);margin-top:6px}
.side{display:flex;flex-direction:column;gap:14px;position:sticky;top:12px}
.side .card{padding:12px 14px}
.people{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:7px}
.person{display:flex;flex-wrap:wrap;gap:4px 8px;align-items:center;
  border-left:3px solid var(--line);padding-left:8px}
.person[data-status="creator"],.person[data-status="administrator"]{border-left-color:#b9a4ff}
.person[data-status="restricted"]{border-left-color:var(--warn)}
.person[data-status="kicked"]{border-left-color:var(--bad)}
.pname{font-weight:600}
.prole{font-size:12px;color:var(--muted);background:#f1f4fa;border-radius:6px;padding:0 6px}
.pstatus{font-size:12px;color:#8a5a00}
.poll-card{border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin-bottom:8px}
.poll-card .poll-q{font-size:13.5px}
.poll-card .poll-opts li{font-size:13px}
.clock-row{display:flex;justify-content:space-between;gap:10px;align-items:center;
  padding:4px 0}
.clock-tag{font-size:11.5px;border-radius:999px;padding:1px 8px;font-weight:600}
.clock-tag.sim{background:var(--sim-bg);color:var(--sim)}
.clock-tag.real{background:#eef1f6;color:var(--real)}
.clock-value{font-variant-numeric:tabular-nums}
.muted{color:var(--muted)}
.checks{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:7px}
.check{border:1px solid var(--line);border-radius:10px;padding:7px 10px}
.check.ok{background:var(--ok-bg);border-color:#cfe9d8}
.check.bad{background:var(--bad-bg);border-color:#f6c9c2}
.check-name{font-weight:600;font-size:13.5px}
.check .mark{font-weight:700}
.check.ok .mark{color:var(--ok)}
.check.bad .mark{color:var(--bad)}
.check-detail{font-size:12.5px;color:#465267;margin-top:2px;overflow-wrap:anywhere}
code{background:#eef1f7;border-radius:5px;padding:0 5px;font-size:12.5px}
.errors-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px}
.errors-list a{overflow-wrap:anywhere}
details.tech{margin-top:4px}
details.tech summary{cursor:pointer;color:var(--muted);font-size:13px}
.tech-grid{display:grid;grid-template-columns:1fr;gap:3px;font-size:12.5px;
  margin-top:8px;overflow-wrap:anywhere}
.tech-grid code{font-size:12px}
.replay{position:fixed;left:0;right:0;bottom:0;background:rgba(255,255,255,.97);
  border-top:1px solid var(--line);padding:8px 14px;z-index:20;
  display:flex;flex-wrap:wrap;gap:10px;align-items:center;
  backdrop-filter:blur(6px)}
.replay button{border:1px solid var(--line);background:#fff;border-radius:9px;
  padding:5px 12px;font:inherit;cursor:pointer;font-weight:600;color:var(--ink)}
.replay button:hover{background:#f3f6fc}
.replay input[type=range]{flex:1 1 240px;min-width:140px;accent-color:var(--accent)}
.replay select{font:inherit;border:1px solid var(--line);border-radius:8px;padding:3px 6px}
.replay .rp-label{font-variant-numeric:tabular-nums;color:var(--muted);font-size:13px}
.is-hidden{display:none !important}
.run-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
.run-row{display:flex;gap:12px;align-items:center;justify-content:space-between;
  border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--card)}
.run-row:hover{border-color:#c3cff0}
.run-main{min-width:0}
.run-title{font-weight:600;font-size:15.5px;text-decoration:none;color:var(--ink);
  overflow-wrap:anywhere}
.run-sub{color:var(--muted);font-size:12.5px;margin-top:3px;overflow-wrap:anywhere}
.empty{color:var(--muted);padding:20px 0}
.foot{color:var(--muted);font-size:12.5px;margin-top:18px}
"""

_RUN_JS = r"""
(function(){
  const dataEl = document.getElementById('vtsim-data');
  if(!dataEl){return;}
  const data = JSON.parse(dataEl.textContent);
  const transcript = document.getElementById('transcript');
  const checksBody = document.getElementById('checks-body');
  const errorsBody = document.getElementById('errors-body');
  const participantsBody = document.getElementById('participants-body');
  const pollsBody = document.getElementById('polls-body');
  const timeBody = document.getElementById('time-body');
  const verdictBadge = document.getElementById('verdict-badge');
  const range = document.getElementById('rp-range');
  const toggle = document.getElementById('rp-toggle');
  const label = document.getElementById('rp-label');
  const speedSel = document.getElementById('rp-speed');
  let cursor = data.last_seq || 0;
  let playing = false;
  let timer = null;
  let speed = 1;

  function el(tag, cls, text){
    const node = document.createElement(tag);
    if(cls){ node.className = cls; }
    if(text !== undefined && text !== null){ node.textContent = text; }
    return node;
  }
  function votes(n){
    n = parseInt(n, 10) || 0;
    let word = 'голосов';
    if(n % 10 === 1 && n % 100 !== 11){ word = 'голос'; }
    else if(n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14)){ word = 'голоса'; }
    return n + ' ' + word;
  }
  function stageAt(seq){
    let found = null;
    for(const stage of data.stages){
      if(stage.seq <= seq){ found = stage; } else { break; }
    }
    return found || (data.stages.length ? data.stages[0] : null);
  }
  function renderState(stage){
    participantsBody.textContent = '';
    timeBody.textContent = '';
    pollsBody.textContent = '';
    if(!stage){
      participantsBody.appendChild(el('p','muted','Нет данных об участниках.'));
      timeBody.appendChild(el('p','muted','Время ещё не зафиксировано.'));
      pollsBody.appendChild(el('p','muted','Голосований пока нет.'));
      return;
    }
    if(!stage.participants.length){
      participantsBody.appendChild(el('p','muted','Нет данных об участниках.'));
    } else {
      const ul = el('ul','people');
      for(const p of stage.participants){
        const li = el('li','person');
        li.dataset.status = p.status || '';
        li.appendChild(el('span','pname',p.label));
        const abnormal = ['restricted','kicked','left'].indexOf(p.status) >= 0;
        if(abnormal){
          let status = p.status_label || p.status || '';
          if(p.status === 'restricted' && p.until_label){
            status += ' · до ' + p.until_label;
          }
          li.appendChild(el('span','pstatus',status));
          if(['owner','creator','administrator','bot'].indexOf(p.role) >= 0){
            li.appendChild(el('span','prole',p.role_label || p.role));
          }
        } else {
          li.appendChild(el('span','prole',p.role_label || p.role || ''));
        }
        ul.appendChild(li);
      }
      participantsBody.appendChild(ul);
    }
    const clock = el('div','clock');
    const vr = el('div','clock-row');
    vr.appendChild(el('span','clock-tag sim','виртуальное'));
    vr.appendChild(el('span','clock-value',stage.virtual_time_label || '—'));
    clock.appendChild(vr);
    const rr = el('div','clock-row');
    rr.appendChild(el('span','clock-tag real','реальное'));
    rr.appendChild(el('span','clock-value muted',stage.recorded_at_label || '—'));
    clock.appendChild(rr);
    timeBody.appendChild(clock);

    if(!stage.polls.length){
      pollsBody.appendChild(el('p','muted','Голосований пока нет.'));
    } else {
      for(const poll of stage.polls){
        const card = el('div','poll-card');
        card.appendChild(el('div','poll-q',poll.question));
        const ul = el('ul','poll-opts');
        for(const option of poll.options){
          const li = el('li');
          li.appendChild(el('span','opt-text',option.text));
          li.appendChild(el('span','opt-count',String(option.count)));
          ul.appendChild(li);
        }
        card.appendChild(ul);
        const status = (poll.status_label || '') + ' · ' + votes(poll.total);
        card.appendChild(el('div','poll-foot',status));
        pollsBody.appendChild(card);
      }
    }
  }
  function updatePollBubbles(stage){
    if(!stage){return;}
    const byId = {};
    for(const poll of stage.polls){ byId[poll.poll_id] = poll; }
    document.querySelectorAll('.item.poll[data-poll-id]').forEach(function(node){
      const poll = byId[node.dataset.pollId];
      if(!poll){return;}
      poll.options.forEach(function(option, index){
        const count = node.querySelector('[data-opt="'+index+'"]');
        if(count){ count.textContent = String(option.count); }
      });
      const status = node.querySelector('[data-role="poll-status"]');
      if(status){
        status.textContent = (poll.status_label || '') + ' · ' + votes(poll.total);
      }
    });
  }
  function applyCursor(seq){
    cursor = seq;
    document.querySelectorAll('#transcript .item[data-seq]').forEach(function(node){
      const own = parseInt(node.getAttribute('data-seq'),10);
      if(!isNaN(own)){
        node.classList.toggle('is-hidden', own > seq);
      }
    });
    const stage = stageAt(seq);
    renderState(stage);
    updatePollBubbles(stage);
    if(range){ range.value = String(seq); }
    if(label){
      label.textContent = 'Шаг ' + seq + ' из ' + (data.last_seq || seq);
    }
  }
  function stop(){
    playing = false;
    if(timer){ clearInterval(timer); timer = null; }
    if(toggle){ toggle.textContent = '▶ Воспроизвести'; }
  }
  function tick(){
    if(cursor >= (data.last_seq || 0)){ stop(); return; }
    applyCursor(Math.min(cursor + 1, data.last_seq));
  }
  if(toggle){
    toggle.addEventListener('click', function(){
      if(playing){ stop(); return; }
      if(cursor >= (data.last_seq || 0)){ applyCursor(data.first_seq || 1); }
      playing = true;
      toggle.textContent = '⏸ Пауза';
      timer = setInterval(tick, Math.max(120, 700 / speed));
    });
  }
  if(range){
    range.addEventListener('input', function(){
      stop();
      applyCursor(parseInt(range.value,10) || 0);
    });
  }
  if(speedSel){
    speedSel.addEventListener('change', function(){
      speed = parseFloat(speedSel.value) || 1;
      if(playing){ stop(); }
    });
  }

  function fragFromHtml(markup){
    const holder = document.createElement('div');
    holder.innerHTML = markup;
    return holder.firstElementChild;
  }
  function appendLive(payload){
    if(!payload || !payload.items){ return; }
    const wasAtEnd = cursor >= (data.last_seq || 0);
    for(const item of payload.items){
      const node = item.html ? fragFromHtml(item.html) : null;
      data.items.push({seq:item.seq, category:item.category, type:item.type});
      if(!node){ continue; }
      if(item.category === 'check'){
        if(checksBody){
          const placeholder = checksBody.querySelector('.muted');
          if(placeholder){ placeholder.remove(); }
          checksBody.appendChild(node);
        }
      } else if(item.category === 'error'){
        if(transcript){ transcript.appendChild(node); }
        if(errorsBody){
          const placeholder = errorsBody.querySelector('.muted');
          if(placeholder){ placeholder.remove(); }
          const li = document.createElement('li');
          const link = document.createElement('a');
          link.href = '#err-' + item.seq;
          link.textContent = 'Ошибка на шаге ' + item.seq;
          li.appendChild(link);
          errorsBody.appendChild(li);
        }
      } else if(data.transcript_types.indexOf(item.category) >= 0){
        if(transcript){ transcript.appendChild(node); }
      }
    }
    if(payload.stages && payload.stages.length){
      data.stages = data.stages.concat(payload.stages);
    }
    data.last_seq = payload.last_seq;
    if(range){ range.max = String(data.last_seq); }
    if(wasAtEnd){ cursor = data.last_seq; }
    applyCursor(cursor);
    if(!payload.running){
      data.running = false;
      if(verdictBadge){
        verdictBadge.textContent = payload.verdict_label || 'Завершено';
        verdictBadge.className = 'badge ' + (payload.verdict_key || 'partial');
      }
      const live = document.getElementById('live-note');
      if(live){ live.textContent = 'Прогон завершён.'; }
    }
  }
  function poll(){
    if(!data.running){ return; }
    fetch('events.json?after=' + encodeURIComponent(data.last_seq),
          {cache:'no-store'})
      .then(function(response){ return response.json(); })
      .then(function(payload){
        appendLive(payload);
        if(payload.running){ setTimeout(poll, 1000); }
      })
      .catch(function(){ setTimeout(poll, 2500); });
  }

  applyCursor(cursor);
  if(range){
    range.min = String(data.first_seq || 0);
    range.max = String(data.last_seq || 0);
    range.value = String(cursor);
  }
  if(data.running){ setTimeout(poll, 800); }
})();
"""


def render_index(rows: Iterable[Mapping[str, Any]], viewer_base: str) -> str:
    rows = list(rows)
    if not rows:
        body = ('<p class="empty">Прогонов пока нет. Запустите симуляцию — '
                'она появится здесь автоматически.</p>')
    else:
        cards = []
        for row in rows:
            verdict_key = _attr(row.get("verdict_key") or "partial")
            badge = _esc(row.get("verdict_label") or "Завершено")
            started = _esc(row.get("started_at") or row.get("started_at_raw")
                           or "—")
            sub = (f'{started} · участников: {int(row.get("participants") or 0)}'
                   f' · проверки {int(row.get("checks_ok") or 0)}/'
                   f'{int(row.get("checks_total") or 0)}'
                   f' · виртуально {_esc(row.get("virtual_elapsed_label"))}')
            cards.append(
                f'<li class="run-row"><div class="run-main">'
                f'<a class="run-title" href="/runs/{_attr(row.get("run_id"))}/">'
                f'{_esc(row.get("title"))}</a>'
                f'<div class="run-sub">{sub}</div></div>'
                f'<span class="badge {verdict_key}">{badge}</span></li>')
        body = f'<ul class="run-list">{"".join(cards)}</ul>'
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Прогоны — виртуальный чат</title>'
        f'<style>{_STYLE}</style></head><body><div class="wrap">'
        '<header class="top"><h1>Виртуальный чат: прогоны</h1>'
        '<p class="sub">Наблюдение за симуляцией населённого Telegram-чата. '
        'Это не реальный Telegram.</p>'
        '<div class="badges"><span class="badge sim">СИМУЛЯЦИЯ</span>'
        '<span class="badge scope">Только эта машина</span></div></header>'
        '<div class="sim-banner">Адрес открывается только на этой машине '
        f'(<code>{_esc(viewer_base)}</code>) и не доступен из интернета. '
        'Завершённые прогоны хранятся, пока вы сами их не удалите.</div>'
        f'<section>{body}</section>'
        f'<p class="foot">Локальный просмотр · {_esc(viewer_base)}</p>'
        '</div></body></html>')


def render_run(model: Mapping[str, Any], viewer_base: str) -> str:
    items = list(model.get("items") or [])
    polls_by_id = {str(poll.get("poll_id")): poll
                   for poll in (model.get("polls") or [])}
    transcript = "".join(
        render_item(item, polls_by_id)
        for item in items
        if item.get("category") in TRANSCRIPT_CATEGORIES)
    if not transcript:
        transcript = '<p class="empty">События ещё не поступили.</p>'
    checks = [item for item in items if item.get("category") == "check"]
    errors = [item for item in items if item.get("category") == "error"]
    checks_html = ("".join(render_check_row(item) for item in checks)
                   or '<li class="muted">Проверок пока нет.</li>')
    if errors:
        errors_html = "".join(
            f'<li><a href="#err-{int(item.get("seq") or 0)}">Ошибка на шаге '
            f'{int(item.get("seq") or 0)}: {_esc(item.get("message"))}</a></li>'
            for item in errors)
    else:
        errors_html = '<li class="muted">Ошибок нет.</li>'

    stages = list(model.get("stages") or [])
    last_stage = stages[-1] if stages else None
    # Replay starts from the recorded step 1, not the synthetic 0.
    trans_types = list(model.get("transcript_types") or TRANSCRIPT_CATEGORIES)
    embedded = {
        "run_id": model.get("run_id"),
        "title": model.get("title"),
        "running": bool(model.get("running")),
        "verdict_key": model.get("verdict_key"),
        "verdict_label": model.get("verdict_label"),
        "first_seq": items[0]["seq"] if items else 0,
        "last_seq": items[-1]["seq"] if items else 0,
        "virtual_start_label": model.get("virtual_start_label"),
        "virtual_end_label": model.get("virtual_end_label"),
        "virtual_elapsed_label": model.get("virtual_elapsed_label"),
        "transcript_types": trans_types,
        "items": [{"seq": item.get("seq"), "category": item.get("category"),
                   "type": item.get("type")} for item in items],
        "stages": stages,
    }
    embedded_json = json.dumps(embedded, ensure_ascii=False).replace(
        "</", "<\\/")
    verdict_key = _attr(model.get("verdict_key") or "partial")
    verdict_text = _esc(model.get("verdict_label") or "Завершено")
    running_note = ("Прогон выполняется; события появляются автоматически."
                    if model.get("running") else "Прогон завершён.")
    expected = model.get("expected")
    expected_human = model.get("expected_label") or ""
    expected_html = (f'<p class="sub">Ожидаемый результат: '
                     f'{_esc(expected_human)}</p>' if expected_human else "")
    raw_expected_html = ""
    if expected and str(expected) != expected_human:
        raw_expected_html = (f'<div>Ожидание сценария: '
                             f'<code>{_esc(expected)}</code></div>')
    version = model.get("version") or {}
    commit = str(version.get("commit") or "")
    dirty = version.get("dirty")
    commit_label = (commit[:12] + (" (есть изменения)" if dirty else "")
                    if commit else "—")
    poll_url = f"{viewer_base.rstrip('/')}/runs/{model.get('run_id')}/"
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{_esc(model.get("title"))} — виртуальный чат</title>'
        f'<style>{_STYLE}</style></head><body><div class="wrap">'
        '<header class="top"><a href="/">← Все прогоны</a>'
        f'<h1>{_esc(model.get("title"))}</h1>{expected_html}'
        '<div class="badges">'
        '<span class="badge sim">СИМУЛЯЦИЯ · не реальный Telegram</span>'
        f'<span class="badge {verdict_key}" id="verdict-badge">{verdict_text}</span>'
        '<span class="badge scope">Только эта машина</span></div>'
        f'<p class="sub" id="live-note">{_esc(running_note)}</p></header>'
        '<div class="sim-banner">Это виртуальный чат: участники, сообщения и '
        'голосования существуют только в симуляции. Виртуальное время идёт '
        'отдельно от реального и показано разными метками.</div>'
        '<main class="layout"><section class="card chat-card">'
        '<h2>Переписка</h2>'
        f'<div class="transcript" id="transcript">{transcript}</div></section>'
        '<aside class="side">'
        '<section class="card"><h2>Виртуальное время</h2>'
        f'<div id="time-body">{render_time(last_stage)}</div>'
        f'<p class="muted" style="margin:6px 0 0;font-size:12.5px">'
        f'Длительность прогона: {_esc(model.get("virtual_elapsed_label"))}</p>'
        '</section>'
        '<section class="card"><h2>Участники</h2>'
        f'<div id="participants-body">{render_participants(last_stage.get("participants") if last_stage else [])}</div>'
        '</section>'
        '<section class="card"><h2>Голосования</h2>'
        f'<div id="polls-body">{render_polls(last_stage.get("polls") if last_stage else [])}</div>'
        '</section>'
        '<section class="card"><h2>Проверки</h2>'
        f'<ul class="checks" id="checks-body">{checks_html}</ul></section>'
        '<section class="card"><h2>Ошибки</h2>'
        f'<ul class="errors-list" id="errors-body">{errors_html}</ul></section>'
        '<section class="card"><details class="tech"><summary>Технические '
        'подробности прогона</summary><div class="tech-grid">'
        f'<div>Идентификатор: <code>{_esc(model.get("run_id"))}</code></div>'
        f'<div>Сценарий: <code>{_esc(model.get("scenario"))}</code></div>'
        f'<div>Сид: <code>{_esc(model.get("seed"))}</code></div>'
        f'<div>Версия кода: <code>{_esc(commit_label)}</code></div>'
        f'<div>Начало (реальное): <code>{_esc(model.get("started_at"))}</code></div>'
        f'<div>Конец (реальное): <code>{_esc(model.get("finished_at"))}</code></div>'
        f'{raw_expected_html}'
        f'<div>Ссылка: <code>{_esc(poll_url)}</code></div>'
        '</div></details></section>'
        '</aside></main>'
        '<footer class="foot">Локальный просмотр · '
        f'{_esc(viewer_base)} · адрес доступен только на этой машине.</footer>'
        '</div>'
        '<div class="replay" id="replay">'
        '<button type="button" id="rp-toggle">▶ Воспроизвести</button>'
        '<input type="range" id="rp-range" min="0" max="0" value="0" '
        'aria-label="Ход прогона">'
        '<span class="rp-label" id="rp-label">Шаг 0</span>'
        '<label class="rp-label">Скорость '
        '<select id="rp-speed"><option value="0.5">0.5×</option>'
        '<option value="1" selected>1×</option>'
        '<option value="2">2×</option><option value="4">4×</option></select>'
        '</label></div>'
        f'<script id="vtsim-data" type="application/json">{embedded_json}</script>'
        f'<script>{_RUN_JS}</script></body></html>')


def render_events_payload(items: Iterable[Mapping[str, Any]],
                          stages: Iterable[Mapping[str, Any]],
                          model: Mapping[str, Any]) -> dict[str, Any]:
    polls_by_id = {str(poll.get("poll_id")): poll
                   for poll in (model.get("polls") or [])}
    rendered = []
    for item in items:
        if item.get("category") == "check":
            markup = render_check_row(item)
        else:
            markup = render_item(item, polls_by_id)
        rendered.append({
            "seq": item.get("seq"),
            "category": item.get("category"),
            "type": item.get("type"),
            "html": markup,
        })
    return {
        "items": rendered,
        "stages": list(stages),
        "last_seq": int(model.get("_last_seq") or 0),
        "running": bool(model.get("running")),
        "verdict_key": model.get("verdict_key"),
        "verdict_label": model.get("verdict_label"),
    }


__all__ = [
    "render_events_payload",
    "render_index",
    "render_item",
    "render_run",
]
