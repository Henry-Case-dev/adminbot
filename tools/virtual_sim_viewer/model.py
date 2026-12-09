"""Human-readable projection of one durable virtual Telegram run.

Input: the run directory written by ``tests/support/virtual_telegram_log.py``
(``run.json``, ``events.jsonl``, ``final_state.json``, ``summary.json``).

Output: a JSON-serialisable model with the conversation transcript, poll and
participant state, checks, errors and a per-step state snapshot used for
replay.  This module only reads recorded events.  It deliberately imports
nothing from the bot runtime, so opening history cannot execute a handler or
spend tokens.

The vocabulary here is user-facing (Russian, by function) rather than the
internal event/enum names; raw names stay available in the technical details.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from tests.support.virtual_telegram_log import (
    evidence_root,
    list_runs,
    load_run,
)

# -- user-facing vocabulary -------------------------------------------------
ROLE_LABELS = {
    "owner": "Владелец",
    "creator": "Владелец",
    "administrator": "Администратор",
    "admin": "Администратор",
    "member": "Участник",
    "restricted": "Ограничен",
    "muted": "Ограничен",
    "kicked": "Заблокирован",
    "banned": "Заблокирован",
    "left": "Вышел",
    "bot": "Бот",
}

STATUS_HINTS = {
    "creator": "владелец чата",
    "administrator": "администратор",
    "member": "в чате",
    "restricted": "ограничен",
    "kicked": "заблокирован",
    "left": "вышел",
}

PRODUCT_LABELS = {
    "moderation": "Модерация",
    "mute": "Мут",
    "ban": "Блокировка",
    "vote": "Голосование",
    "personality": "Личность",
    "image": "Изображение",
}

CHECK_LABELS = {
    "chat_size": "Размер чата",
    "tally_yes": "Голосов «За»",
    "tally_no": "Голосов «Против»",
    "approved": "Решение по голосованию",
    "virtual_target_status": "Состояние участника",
    "order_status": "Статус заказа",
    "bot_result_consistent": "Ответ бота совпадает с итогом",
    "restricted_status": "Статус ограничения",
    "restricted_is_member": "Участник остаётся в чате",
    "restricted_until": "Срок ограничения",
    "restricted_send_denied": "Отправка сообщений запрещена",
    "expired_to_member": "Ограничение снято по сроку",
    "expired_until_cleared": "Срок очищен после истечения",
    "banned_status": "Статус блокировки",
    "banned_not_member": "Заблокированный вне чата",
    "unbanned_status": "Статус после разблокировки",
    "unbanned_is_member": "Участник вернулся в чат",
    "message_created": "Сообщение создано",
    "message_deleted_from_state": "Сообщение удалено из чата",
    "pin_present": "Закрепление установлено",
    "pin_removed": "Закрепление снято",
    "poll_open_before_deadline": "Голосование открыто до срока",
    "poll_closed_by_timer": "Голосование закрыто по таймеру",
    "poll_total_is_real": "Число голосов реально",
    "stop_poll_returns_closed": "Ручное закрытие сработало",
}

VERDICT_LABELS = {
    "PASS": "Пройдено",
    "FAIL": "Не пройдено",
    "PARTIAL": "Частично пройдено",
}

# The scenario's free-text expectation is often an English technical phrase.
# Show a human line for known cases and keep the raw text in details.
EXPECTED_LABELS = {
    "approved": "Голосование одобряет действие",
    "rejected": "Голосование отклоняет действие",
    "mutation is visible through GetChatMember":
        "Изменение состояния участника видно через Telegram",
    "delete/pin/poll change the virtual chat":
        "Удаление, закрепление и голосование меняют чат",
    "names/usernames/roles/join-leave are real":
        "Имена, роли и вход/выход отражаются в чате",
    "an unmapped Telegram call is visible":
        "Неизвестная операция видна как ошибка",
    "durable files": "Журнал прогона сохраняется на диске",
    "real run is visible in the viewer":
        "Реальный прогон отображается в просмотрщике",
    "live viewer": "События появляются по мере выполнения",
}


def expected_label(expected: Any) -> str:
    text = str(expected or "").strip()
    if not text:
        return ""
    if text in EXPECTED_LABELS:
        return EXPECTED_LABELS[text]
    # Keep a genuinely human (Cyrillic) expectation; hide a raw technical one.
    return text if any("а" <= ch.lower() <= "я" or ch.lower() == "ё"
                       for ch in text) else ""

CATEGORY_BY_TYPE = {
    "message_sent": "message",
    "poll_created": "poll",
    "poll_closed_by_timer": "poll",
    "poll_stopped": "poll",
    "ballot": "ballot",
    "restriction_applied": "effect",
    "restriction_expired": "effect",
    "ban_applied": "effect",
    "unban_applied": "effect",
    "message_pinned": "chat",
    "message_unpinned": "chat",
    "message_deleted": "chat",
    "shop_order_created": "shop",
    "shop_execution": "shop",
    "order_state": "order",
    "vote_result": "vote",
    "process_restart": "restart",
    "check": "check",
    "error": "error",
    "verdict": "verdict",
}

TRANSCRIPT_CATEGORIES = (
    "message",
    "poll",
    "ballot",
    "effect",
    "chat",
    "shop",
    "order",
    "vote",
    "restart",
    "error",
)


# -- formatting helpers -----------------------------------------------------
def _short(text: Any, limit: int = 120) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def _fmt_utc_epoch(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    if number <= 0:
        return ""
    moment = datetime.fromtimestamp(number, tz=timezone.utc)
    return moment.strftime("%Y-%m-%d %H:%M:%S UTC")


def _fmt_iso(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _plural(number: int, one: str, few: str, many: str) -> str:
    number = int(number)
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def _elapsed_label(seconds: Any) -> str:
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 0:
        total = abs(total)
    if total == 0:
        return "0 секунд"
    if total < 60:
        return f"{total} {_plural(total, 'секунда', 'секунды', 'секунд')}"
    minutes = total // 60
    if minutes < 60:
        return f"{minutes} {_plural(minutes, 'минута', 'минуты', 'минут')}"
    hours, rest_min = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ч {rest_min} мин" if rest_min else f"{hours} ч"
    days, rest_hours = divmod(hours, 24)
    return f"{days} д {rest_hours} ч" if rest_hours else f"{days} д"


def _pretty_identifier(text: str) -> str:
    """Fallback label for an unmapped technical identifier."""
    cleaned = str(text or "").replace("_", " ").replace("-", " ").strip()
    return cleaned[:1].upper() + cleaned[1:] if cleaned else ""


def role_label(role: Any) -> str:
    key = str(role or "").lower()
    return ROLE_LABELS.get(key, _pretty_identifier(key) or "Участник")


def status_label(status: Any) -> str:
    key = str(status or "").lower()
    return ROLE_LABELS.get(key, STATUS_HINTS.get(key, _pretty_identifier(key)))


def product_label(product: Any) -> str:
    key = str(product or "").lower()
    return PRODUCT_LABELS.get(key, _pretty_identifier(key) or "Товар")


def check_label(name: Any) -> str:
    key = str(name or "")
    return CHECK_LABELS.get(key, _pretty_identifier(key) or "Проверка")


def verdict_label(verdict: Any) -> str:
    key = str(verdict or "").upper()
    return VERDICT_LABELS.get(key, "Без итога")


ORDER_STATUS_LABELS = {
    "authorized_unpaid": "Ожидает оплату",
    "pending": "В ожидании",
    "completed": "Подготовлено",
    "executed": "Исполнено",
    "delivered": "Доставлено",
    "sent": "Отправлено",
    "failed": "Ошибка",
    "cancelled": "Отменено",
    "refunded": "Возврат",
}


def order_status_label(status: Any) -> str:
    key = str(status or "").lower()
    return ORDER_STATUS_LABELS.get(key, _pretty_identifier(key) or "—")


def effect_state_label(state: Any) -> str:
    key = str(state or "").lower()
    return {"applied": "применён", "failed": "не применён",
            "pending": "в ожидании"}.get(key, _pretty_identifier(key) or "—")


def scenario_title(scenario: Any) -> str:
    """Readable scenario heading; raw id stays in technical details."""
    raw = str(scenario or "").strip()
    if not raw:
        return "Прогон без названия"
    if raw.startswith("single-rule-size-"):
        body = raw[len("single-rule-size-"):]
        parts = body.split("-")
        if (len(parts) >= 3 and parts[1].endswith("for")
                and parts[2].endswith("against")):
            size = parts[0]
            yes = parts[1][: -len("for")]
            no = parts[2][: -len("against")]
            return (f"Правило одного голоса · {size} участников · "
                    f"«За» {yes} / «Против» {no}")
    known = {
        "virtual-state-members": "Ограничения и состояние участников",
        "virtual-state-messages-polls": "Сообщения, закрепления и голосования",
        "virtual-state-participants": "Участники и состав чата",
        "virtual-state-strict": "Строгий режим: неизвестная операция",
        "virtual-state-log": "Проверка сохранности журнала",
        "late-vote-after-close": "Поздний голос после закрытия",
        "moderation-apply-unmute-expiry": "Модерация: мут, снятие и истечение",
        "moderation-ban-unban": "Модерация: блокировка и разблокировка",
        "poll-timer-close": "Закрытие голосования по таймеру",
        "restart-mid-vote": "Перезапуск посреди голосования",
        "restart-persists-applied-effect": "Перезапуск сохраняет эффект",
        "vote-change-retract": "Изменение и отзыв голоса",
    }
    if raw in known:
        return known[raw]
    return _pretty_identifier(raw)


# -- people / state ---------------------------------------------------------
def _person_from_config(entry: Mapping[str, Any]) -> dict[str, Any]:
    first = str(entry.get("first_name") or "").strip()
    last = str(entry.get("last_name") or "").strip()
    nickname = str(entry.get("nickname") or "").strip()
    username = entry.get("username")
    display = " ".join(part for part in (first, last) if part).strip()
    if not display:
        display = nickname or (f"@{username}" if username else "")
    return {
        "user_id": int(entry.get("user_id", 0)),
        "display_name": display,
        "username": username,
        "role": str(entry.get("role") or "member"),
        "is_bot": bool(entry.get("is_bot", False)),
        "until_date": int(entry.get("until_date") or 0),
    }


def _people_map(metadata: Mapping[str, Any],
                final_state: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    people: dict[int, dict[str, Any]] = {}
    config = metadata.get("config") or {}
    participants = config.get("participants")
    if isinstance(participants, list):
        for entry in participants:
            if isinstance(entry, Mapping) and entry.get("user_id") is not None:
                person = _person_from_config(entry)
                people[person["user_id"]] = person
    for entry in final_state.get("users") or []:
        if not isinstance(entry, Mapping):
            continue
        try:
            user_id = int(entry.get("user_id"))
        except (TypeError, ValueError):
            continue
        existing = people.get(user_id, {})
        first = str(entry.get("first_name") or "").strip()
        last = str(entry.get("last_name") or "").strip()
        nickname = str(entry.get("nickname") or "").strip()
        display = " ".join(part for part in (first, last) if part).strip()
        if not display:
            display = nickname or (
                f"@{entry.get('username')}" if entry.get("username") else "")
        people[user_id] = {
            "user_id": user_id,
            "display_name": display or existing.get("display_name", ""),
            "username": entry.get("username", existing.get("username")),
            "role": str(entry.get("role") or existing.get("role") or "member"),
            "is_bot": bool(entry.get("is_bot", existing.get("is_bot", False))),
            "final_status": entry.get("status"),
            "final_until": int(entry.get("until_date") or 0),
        }
    return people


def _person_label(user_id: Any, people: Mapping[int, Mapping[str, Any]]) -> str:
    try:
        key = int(user_id)
    except (TypeError, ValueError):
        return f"Участник {user_id}"
    person = people.get(key)
    if person and person.get("display_name"):
        return str(person["display_name"])
    if person and person.get("username"):
        return f"@{person['username']}"
    return f"Участник #{key}"


def _base_status(role: str) -> str:
    key = str(role or "member").lower()
    if key in ("owner", "creator"):
        return "creator"
    if key in ("admin", "administrator"):
        return "administrator"
    if key in ("restricted", "muted"):
        return "restricted"
    if key in ("kicked", "banned"):
        return "kicked"
    if key == "left":
        return "left"
    if key == "bot":
        return "bot"
    return "member"


# -- loading ----------------------------------------------------------------
def _run_directory(run_ref: Any, root: Any = None) -> Path:
    candidate = Path(str(run_ref))
    if candidate.is_dir() and (candidate / "events.jsonl").exists():
        return candidate
    base = Path(root) if root is not None else evidence_root()
    return base / str(run_ref)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _read_events_lenient(path: Path) -> list[dict[str, Any]]:
    """Read complete JSON lines, tolerating a half-written trailing line."""
    events: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    # A live run can be mid-write; retry that line next poll.
                    continue
    except OSError:
        return events
    return events


def _load_raw(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]],
                                       dict[str, Any], dict[str, Any]]:
    metadata = _read_json(directory / "run.json")
    events = _read_events_lenient(directory / "events.jsonl")
    final_state = _read_json(directory / "final_state.json")
    summary = _read_json(directory / "summary.json")
    return metadata, events, final_state, summary


def available_run_ids(root: Any = None) -> list[str]:
    base = Path(root) if root is not None else evidence_root()
    return list_runs(base)


def load_run_summary(run_ref: Any, root: Any = None) -> dict[str, Any]:
    """Lightweight listing row (no transcript/stage projection)."""
    directory = _run_directory(run_ref, root)
    metadata, events, final_state, summary = _load_raw(directory)
    checks = [event for event in events if event.get("type") == "check"]
    ok = sum(1 for event in checks
             if bool((event.get("data") or {}).get("ok")))
    virtual = [int(event["virtual_time"]) for event in events
               if event.get("virtual_time") is not None]
    config = metadata.get("config") or {}
    participants = config.get("participants")
    if isinstance(participants, list):
        participant_count = len(participants)
    else:
        participant_count = len(final_state.get("users") or [])
    verdict = str(summary.get("verdict") or "").upper()
    completed = bool(summary)
    return {
        "run_id": str(metadata.get("run_id") or directory.name),
        "scenario": str(metadata.get("scenario") or ""),
        "title": scenario_title(metadata.get("scenario")),
        "running": not completed,
        "completed": completed,
        "verdict": verdict,
        "verdict_label": verdict_label(verdict) if verdict else "Идёт сейчас",
        "verdict_key": verdict.lower() if verdict else "running",
        "started_at": _fmt_iso(metadata.get("started_at")),
        "started_at_raw": str(metadata.get("started_at") or ""),
        "finished_at": _fmt_iso(summary.get("finished_at")),
        "participants": participant_count,
        "checks_total": len(checks),
        "checks_ok": ok,
        "checks_failed": len(checks) - ok,
        "virtual_elapsed_label": (
            _elapsed_label(virtual[-1] - virtual[0]) if len(virtual) >= 2
            else "0 секунд"),
        "virtual_end_label": _fmt_utc_epoch(virtual[-1]) if virtual else "",
    }


# -- projection -------------------------------------------------------------
def _new_poll(data: Mapping[str, Any]) -> dict[str, Any]:
    options = [str(item) for item in (data.get("options") or [])]
    return {
        "poll_id": str(data.get("poll_id") or ""),
        "question": str(data.get("question") or ""),
        "options": options,
        "ballots": {},          # user_id -> tuple(indices)
        "closed": False,
        "closes_at": int(data.get("closes_at") or 0),
        "closed_at": 0,
        "message_id": data.get("message_id"),
    }


def _poll_counts(poll: Mapping[str, Any]) -> list[int]:
    counts = [0] * len(poll.get("options") or [])
    for indices in (poll.get("ballots") or {}).values():
        if indices:
            idx = int(indices[0])
            if 0 <= idx < len(counts):
                counts[idx] += 1
    return counts


def _poll_view(poll: Mapping[str, Any]) -> dict[str, Any]:
    options = poll.get("options") or []
    counts = _poll_counts(poll)
    rows = [{"text": options[i] if i < len(options) else f"Вариант {i + 1}",
             "count": counts[i]} for i in range(len(options))]
    ballots = poll.get("ballots") or {}
    closed = bool(poll.get("closed"))
    return {
        "poll_id": poll.get("poll_id"),
        "question": poll.get("question"),
        "options": rows,
        "total": len(ballots),
        "closed": closed,
        "status_label": "Закрыто" if closed else "Открыто",
        "closes_at": int(poll.get("closes_at") or 0),
        "closed_at": int(poll.get("closed_at") or 0),
        "message_id": poll.get("message_id"),
    }


def _event_item(event: Mapping[str, Any],
                people: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    kind = str(event.get("type") or "")
    data = event.get("data") or {}
    category = CATEGORY_BY_TYPE.get(kind, "other")
    item: dict[str, Any] = {
        "seq": int(event.get("seq") or 0),
        "type": kind,
        "category": category,
        "virtual_time": event.get("virtual_time"),
        "virtual_time_label": _fmt_utc_epoch(event.get("virtual_time")),
        "recorded_at": event.get("recorded_at"),
        "recorded_at_label": _fmt_iso(event.get("recorded_at")),
        "source": event.get("source"),
        "data": data,
    }
    if kind == "message_sent":
        reply = data.get("reply_to_message_id")
        item.update({
            "author": "Бот",
            "author_role": "bot",
            "text": str(data.get("text") or ""),
            "message_id": data.get("message_id"),
            "reply_to": reply,
            "deleted": False,
        })
    elif kind == "poll_created":
        item.update({
            "poll_id": str(data.get("poll_id") or ""),
            "question": str(data.get("question") or ""),
            "options": [str(o) for o in (data.get("options") or [])],
            "closes_at": int(data.get("closes_at") or 0),
            "message_id": data.get("message_id"),
        })
    elif kind == "poll_closed_by_timer":
        item.update({"poll_id": str(data.get("poll_id") or ""),
                     "closed_at": int(data.get("closed_at") or 0),
                     "total": int(data.get("total") or 0),
                     "by_timer": True})
    elif kind == "poll_stopped":
        item.update({"poll_id": str(data.get("poll_id") or ""),
                     "closed_at": int(data.get("closed_at") or 0),
                     "total": int(data.get("total") or 0),
                     "by_timer": False})
    elif kind == "ballot":
        option_indices = [int(o) for o in (data.get("options") or [])]
        item.update({
            "poll_id": str(data.get("poll_id") or ""),
            "user_id": data.get("user_id"),
            "user_label": _person_label(data.get("user_id"), people),
            "option_indices": option_indices,
            "retracted": bool(data.get("retracted")),
        })
    elif kind == "restriction_applied":
        item.update({
            "effect_kind": "restrict",
            "user_id": data.get("user_id"),
            "user_label": _person_label(data.get("user_id"), people),
            "status": data.get("status"),
            "until_date": int(data.get("until_date") or 0),
            "muted": bool(data.get("muted")),
            "is_member": bool(data.get("is_member", True)),
        })
    elif kind == "restriction_expired":
        item.update({
            "effect_kind": "expire",
            "user_id": data.get("user_id"),
            "user_label": _person_label(data.get("user_id"), people),
            "until_date": int(data.get("until_date") or 0),
        })
    elif kind == "ban_applied":
        item.update({
            "effect_kind": "ban",
            "user_id": data.get("user_id"),
            "user_label": _person_label(data.get("user_id"), people),
            "until_date": int(data.get("until_date") or 0),
        })
    elif kind == "unban_applied":
        item.update({
            "effect_kind": "unban",
            "user_id": data.get("user_id"),
            "user_label": _person_label(data.get("user_id"), people),
            "status": data.get("status"),
        })
    elif kind == "message_pinned":
        item.update({"chat_kind": "pin", "message_id": data.get("message_id")})
    elif kind == "message_unpinned":
        item.update({"chat_kind": "unpin", "message_id": data.get("message_id")})
    elif kind == "message_deleted":
        item.update({"chat_kind": "delete", "message_id": data.get("message_id")})
    elif kind == "shop_order_created":
        item.update({
            "shop_kind": "order",
            "order_id": str(data.get("order_id") or ""),
            "product": str(data.get("product") or ""),
            "product_label": product_label(data.get("product")),
            "buyer_id": data.get("buyer"),
            "buyer_label": _person_label(data.get("buyer"), people),
            "price": data.get("price"),
            "status": str(data.get("status") or ""),
            "duration_seconds": data.get("duration_seconds"),
        })
    elif kind == "shop_execution":
        item.update({
            "shop_kind": "execution",
            "order_id": str(data.get("order_id") or ""),
            "status": str(data.get("status") or ""),
            "ref": str(data.get("ref") or ""),
        })
    elif kind == "order_state":
        item.update({
            "order_id": str(data.get("order_id") or ""),
            "status": str(data.get("status") or ""),
        })
    elif kind == "vote_result":
        result = data.get("result") or {}
        item.update({
            "vote_id": str(data.get("vote_id") or ""),
            "yes": result.get("yes"),
            "no": result.get("no"),
            "approved": result.get("approved"),
            "eligible": result.get("eligible"),
            "effect_state": result.get("effect_state"),
            "effect_capability": result.get("effect_capability"),
            "effect_until": int(result.get("effect_until") or 0),
            "reason": result.get("reason"),
        })
    elif kind == "process_restart":
        item.update({"text": "Процесс перезапущен; устойчивое состояние сохранено."})
    elif kind == "check":
        item.update({
            "name_raw": str(data.get("name") or ""),
            "name": check_label(data.get("name")),
            "expected": data.get("expected"),
            "actual": data.get("actual"),
            "ok": bool(data.get("ok")),
        })
    elif kind == "error":
        item.update({"message": str(data.get("message") or "")})
    elif kind == "verdict":
        item.update({
            "verdict": str(data.get("verdict") or ""),
            "checks": data.get("checks"),
            "failed_checks": data.get("failed_checks") or [],
            "notes": str(data.get("notes") or ""),
        })
    return item


def _apply_event(state: dict[str, Any], item: Mapping[str, Any]) -> None:
    category = item.get("category")
    kind = item.get("type")
    if kind in ("restriction_applied", "restriction_expired",
                "ban_applied", "unban_applied"):
        user_id = item.get("user_id")
        try:
            key = int(user_id)
        except (TypeError, ValueError):
            return
        state["touched"].add(key)
        if kind == "restriction_applied":
            state["status"][key] = "restricted" if (
                item.get("muted") or int(item.get("until_date") or 0) > 0
            ) else "member"
            state["until"][key] = int(item.get("until_date") or 0)
        elif kind == "restriction_expired":
            state["status"][key] = "member"
            state["until"][key] = 0
        elif kind == "ban_applied":
            state["status"][key] = "kicked"
            state["until"][key] = int(item.get("until_date") or 0)
        elif kind == "unban_applied":
            state["status"][key] = str(item.get("status") or "member")
            state["until"][key] = 0
    elif kind == "poll_created":
        poll_id = str(item.get("poll_id") or "")
        state["polls"][poll_id] = {
            "poll_id": poll_id,
            "question": item.get("question"),
            "options": list(item.get("options") or []),
            "ballots": {},
            "closed": False,
            "closes_at": int(item.get("closes_at") or 0),
            "closed_at": 0,
            "message_id": item.get("message_id"),
        }
    elif kind == "ballot":
        poll = state["polls"].get(str(item.get("poll_id") or ""))
        if poll is not None:
            uid = item.get("user_id")
            indices = item.get("option_indices") or []
            if item.get("retracted") or not indices:
                poll["ballots"].pop(uid, None)
            else:
                poll["ballots"][uid] = tuple(indices)
    elif kind in ("poll_closed_by_timer", "poll_stopped"):
        poll = state["polls"].get(str(item.get("poll_id") or ""))
        if poll is not None:
            poll["closed"] = True
            poll["closed_at"] = int(item.get("closed_at") or 0)
    elif kind == "message_sent":
        state["messages"] += 1
    elif kind == "check":
        if item.get("ok"):
            state["checks_ok"] += 1
        else:
            state["checks_fail"] += 1
    elif kind == "message_deleted":
        try:
            state["deleted"].add(int(item.get("message_id")))
        except (TypeError, ValueError):
            pass


def _snapshot(state: Mapping[str, Any], item: Mapping[str, Any],
              people: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    participants = []
    for user_id in sorted(state["status"]):
        person = people.get(user_id, {})
        status = state["status"][user_id]
        until = int(state["until"].get(user_id) or 0)
        participants.append({
            "user_id": user_id,
            "label": _person_label(user_id, people),
            "role": person.get("role", "member"),
            "role_label": role_label(person.get("role", "member")),
            "is_bot": bool(person.get("is_bot")),
            "status": status,
            "status_label": status_label(status),
            "until_date": until,
            "until_label": _fmt_utc_epoch(until),
        })
    polls = [_poll_view(poll) for poll in state["polls"].values()]
    return {
        "seq": item.get("seq"),
        "virtual_time": item.get("virtual_time"),
        "virtual_time_label": _fmt_utc_epoch(item.get("virtual_time")),
        "recorded_at": item.get("recorded_at"),
        "recorded_at_label": _fmt_iso(item.get("recorded_at")),
        "participants": participants,
        "polls": polls,
        "checks_ok": state["checks_ok"],
        "checks_fail": state["checks_fail"],
        "messages": state["messages"],
        "deleted": sorted(state["deleted"]),
    }


def _project(metadata: Mapping[str, Any], events: Iterable[Mapping[str, Any]],
             final_state: Mapping[str, Any], summary: Mapping[str, Any],
             completed: bool) -> dict[str, Any]:
    people = _people_map(metadata, final_state)
    items: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []

    state: dict[str, Any] = {
        "status": {},
        "until": {},
        "polls": {},
        "messages": 0,
        "checks_ok": 0,
        "checks_fail": 0,
        "deleted": set(),
        "touched": set(),
    }
    for user_id, person in people.items():
        state["status"][user_id] = _base_status(person.get("role", "member"))
        state["until"][user_id] = int(person.get("until_date") or 0)

    first_virtual: int | None = None
    last_virtual: int | None = None
    last_recorded: str = ""

    for event in events:
        item = _event_item(event, people)
        _apply_event(state, item)
        items.append(item)
        stages.append(_snapshot(state, item, people))
        if item.get("virtual_time") is not None:
            value = int(item["virtual_time"])
            if first_virtual is None:
                first_virtual = value
            last_virtual = value
        if item.get("recorded_at"):
            last_recorded = str(item["recorded_at"])

    # Cross-references that need the whole run: deleted messages and the
    # option text behind a ballot's index.
    deleted_message_ids: set[int] = set()
    for item in items:
        if item.get("type") == "message_deleted":
            try:
                deleted_message_ids.add(int(item.get("message_id")))
            except (TypeError, ValueError):
                pass
    poll_options = {
        poll["poll_id"]: list(poll.get("options") or [])
        for poll in state["polls"].values()
    }
    for item in items:
        if item.get("type") == "message_sent" and \
                item.get("message_id") in deleted_message_ids:
            item["deleted"] = True
        if item.get("type") == "ballot":
            options = poll_options.get(item.get("poll_id"), [])
            texts = []
            for index in item.get("option_indices") or []:
                if 0 <= int(index) < len(options):
                    texts.append(str(options[int(index)]))
                else:
                    texts.append(f"Вариант {int(index) + 1}")
            item["option_texts"] = texts

    # Scenario-side membership changes that emit no Telegram event: apply the
    # recorded final state to the last snapshot only, so replay stays truthful.
    if completed and stages:
        for user_id, person in people.items():
            final_status = person.get("final_status")
            if not final_status or user_id in state["touched"]:
                continue
            if user_id in state["status"] and \
                    state["status"][user_id] != str(final_status):
                state["status"][user_id] = str(final_status)
        stages[-1] = _snapshot(state, items[-1], people)

    checks = [item for item in items if item.get("category") == "check"]
    errors = [item for item in items if item.get("category") == "error"]
    failed_checks = [item for item in checks if not item.get("ok")]

    verdict = str(summary.get("verdict") or "").upper()
    if not verdict and completed:
        verdict = "PARTIAL"
    running = not completed

    virtual_start = first_virtual
    virtual_end = last_virtual
    virtual_elapsed = (
        virtual_end - virtual_start
        if virtual_start is not None and virtual_end is not None else 0)

    recipients = [
        {"user_id": uid, "label": _person_label(uid, people),
         "role": person.get("role", "member"),
         "is_bot": bool(person.get("is_bot")),
         "status": state["status"].get(uid, _base_status(person.get("role", ""))),
         "until_date": int(state["until"].get(uid) or 0)}
        for uid, person in sorted(people.items())
    ]

    version = metadata.get("version") or {}
    return {
        "run_id": str(metadata.get("run_id") or (items and items[0].get("run_id")) or ""),
        "scenario": str(metadata.get("scenario") or ""),
        "title": scenario_title(metadata.get("scenario")),
        "expected": str(metadata.get("expected") or ""),
        "expected_label": expected_label(metadata.get("expected")),
        "seed": metadata.get("seed"),
        "config": metadata.get("config") or {},
        "version": {
            "commit": str(version.get("commit") or ""),
            "dirty": version.get("dirty"),
            "repo": str(version.get("repo") or ""),
        },
        "started_at": _fmt_iso(metadata.get("started_at")),
        "finished_at": _fmt_iso(summary.get("finished_at")),
        "running": running,
        "completed": completed,
        "verdict": verdict,
        "verdict_label": verdict_label(verdict) if verdict else "Идёт сейчас",
        "verdict_key": verdict.lower() if verdict else "running",
        "checks_total": len(checks),
        "checks_ok": len(checks) - len(failed_checks),
        "checks_failed": len(failed_checks),
        "failed_checks": [item.get("name_raw") for item in failed_checks],
        "errors": errors,
        "notes": str(summary.get("notes") or ""),
        "items": items,
        "stages": stages,
        "transcript_types": list(TRANSCRIPT_CATEGORIES),
        "participants": recipients,
        "polls": [_poll_view(poll) for poll in state["polls"].values()],
        "virtual_start": virtual_start,
        "virtual_end": virtual_end,
        "virtual_start_label": _fmt_utc_epoch(virtual_start),
        "virtual_end_label": _fmt_utc_epoch(virtual_end),
        "virtual_elapsed_label": _elapsed_label(virtual_elapsed or 0),
        "real_last_recorded": _fmt_iso(last_recorded),
        "real_last_recorded_raw": last_recorded,
        "local_scope_note": (
            "Локальный просмотр на этой машине; адрес не доступен из интернета."),
    }


def build_model(metadata: Mapping[str, Any], events: Iterable[Mapping[str, Any]],
                final_state: Mapping[str, Any] | None = None,
                summary: Mapping[str, Any] | None = None,
                completed: bool | None = None) -> dict[str, Any]:
    """Build the viewer model from already-loaded parts (for tests/tools)."""
    summary = dict(summary or {})
    if completed is None:
        completed = bool(summary)
    return _project(metadata, events, final_state or {}, summary, completed)


def load_view(run_ref: Any, root: Any = None) -> dict[str, Any]:
    """Load one run from disk into the viewer model.

    Completed runs go through ``LoadedRun.replay`` (recorded events only).
    A run that is still executing is read tolerantly so a half-written last
    line does not break the live view.
    """
    directory = _run_directory(run_ref, root)
    try:
        loaded = load_run(directory, root=root)
        events = list(loaded.replay())  # recorded events, never re-executed
        model = _project(loaded.metadata, events, loaded.final_state,
                         loaded.summary, bool(loaded.summary))
    except (json.JSONDecodeError, FileNotFoundError):
        metadata, events, final_state, summary = _load_raw(directory)
        # A run is "running" until its summary appears on disk.
        model = _project(metadata, events, final_state, summary,
                         bool(summary))
    model["run_id"] = str(model.get("run_id") or directory.name)
    return model


__all__ = [
    "available_run_ids",
    "build_model",
    "check_label",
    "effect_state_label",
    "expected_label",
    "load_run_summary",
    "load_view",
    "order_status_label",
    "product_label",
    "role_label",
    "scenario_title",
    "status_label",
    "verdict_label",
]
