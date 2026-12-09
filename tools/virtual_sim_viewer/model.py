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
import re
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
    # vote / poll
    "chat_size": "Размер чата",
    "tally_yes": "Голосов «За»",
    "tally_no": "Голосов «Против»",
    "approved": "Решение: одобрено",
    "not_approved": "Решение: отклонено",
    "bot_result_approved": "Бот сообщил: одобрено",
    "bot_result_consistent": "Ответ бота совпадает с итогом",
    "virtual_target_status": "Состояние участника в чате",
    "order_status": "Статус заказа",
    "vote_executed": "Голосование исполнено",
    "closed_source": "Источник закрытия голосования",
    "tally_after_restart": "Подсчёт после перезапуска",
    # ballots / change / retract
    "ballot_before_restart": "Голос до перезапуска",
    "ballot_persists_after_restart": "Голос сохраняется после перезапуска",
    "changed_yes": "Изменённый голос «За»",
    "changed_no": "Изменённый голос «Против»",
    "changed_approved": "После изменения голоса — одобрено",
    "changed_order_delivered": "Заказ доставлен после изменения голоса",
    "retracted_yes": "Отозванный голос «За»",
    "retracted_no": "Отозванный голос «Против»",
    "retracted_order_cancelled": "Заказ отменён после отзыва голоса",
    "retracted_rejected_reason": "Причина отклонения при отзыве",
    "late_excluded_reported": "Поздние голоса исключены и отражены",
    "late_yes_not_counted": "Поздний голос «За» не учтён",
    "real_no_counted": "Реальный голос «Против» учтён",
    # participants / roles
    "owner_is_creator": "Владелец — создатель чата",
    "admin_preserved": "Полномочия администратора сохранены",
    "admin_role": "Роль администратора",
    "member_count": "Число участников",
    "missing_username_stays_missing": "Отсутствующий username не выдуман",
    "same_name_is_not_identity": "Одинаковое имя — не идентичность",
    "same_name_different_id": "Одинаковое имя, разные участники",
    "username_change_visible": "Смена username видна",
    "leave_visible": "Выход из чата виден",
    "return_visible": "Возврат в чат виден",
    "seeded_composition_repeatable": "Состав по seed воспроизводим",
    "seeded_composition_count": "Число участников по seed",
    "configured_restricted_role": "Настроенная роль — ограничен",
    "configured_banned_role": "Настроенная роль — заблокирован",
    "configured_left_role": "Настроенная роль — вышел",
    "target_untouched": "Цель не затронута",
    # restriction / ban
    "restricted_status": "Статус ограничения",
    "restricted_is_member": "Участник остаётся в чате",
    "restricted_until": "Срок ограничения",
    "restricted_send_denied": "Отправка сообщений запрещена",
    "still_restricted_before_expiry": "До срока ещё ограничен",
    "expired_to_member": "Ограничение снято по сроку",
    "expired_until_cleared": "Срок очищен после истечения",
    "applied_status": "Применённый статус",
    "applied_is_member": "Ограниченный остаётся в чате",
    "applied_send_denied": "Отправка запрещена после применения",
    "applied_until_is_clock_plus_term": "Срок = время + длительность",
    "applied_until_matches_state": "Срок совпадает с состоянием",
    "applied_before_restart": "Ограничение применено до перезапуска",
    "banned_status": "Статус блокировки",
    "banned_not_member": "Заблокированный вне чата",
    "ban_status": "Статус бана",
    "ban_not_member": "После бана участник вне чата",
    "ban_vote_executed": "Бан исполнен голосованием",
    "unbanned_status": "Статус после разблокировки",
    "unbanned_is_member": "Участник вернулся в чат",
    "unban_status": "Статус после снятия бана",
    "unban_is_member": "Участник в чате после снятия бана",
    "unban_vote_executed": "Снятие бана исполнено голосованием",
    "unban_order_delivered": "Заказ доставлен после снятия бана",
    "second_mute_restricted": "Повторный мут применён",
    "unmute_restored": "Мут снят",
    "unmute_send_allowed": "Отправка разрешена после снятия мута",
    "unmute_order_delivered": "Заказ доставлен после снятия мута",
    "unmute_vote_executed": "Снятие мута исполнено голосованием",
    # persistence / restart
    "effect_after_restart": "Эффект после перезапуска",
    "effect_applied": "Эффект применён",
    "effect_logged_once_before": "Эффект записан один раз до перезапуска",
    "no_duplicate_effect_after_restart":
        "Нет повторного эффекта после перезапуска",
    "single_effect_after_restart": "Один эффект после перезапуска",
    "mid_vote_restart_executed": "Голосование исполнено после перезапуска",
    "executed_from_durable_ballots": "Исполнено из сохранённых голосов",
    "vote_stays_executed_after_restart": "Голосование остаётся исполненным",
    "state_persists_after_restart": "Состояние сохраняется после перезапуска",
    "poll_state_persists_after_restart":
        "Состояние голосования сохраняется",
    "poll_still_open_after_restart": "Голосование остаётся открытым",
    "until_persists_after_restart": "Срок сохраняется после перезапуска",
    "order_stays_delivered_after_restart": "Заказ остаётся доставленным",
    "clock_expiry_order_delivered":
        "Заказ доставлен после истечения по часам",
    "clock_expiry_restored": "Ограничение снято по часам",
    "clock_expiry_until_cleared": "Срок очищен по часам",
    "clock_expiry_vote_stays_executed":
        "Голосование остаётся исполненным после истечения",
    "scheduler_clock_aligned": "Часы планировщика согласованы",
    # timers
    "poll_open_before_deadline": "Голосование открыто до срока",
    "poll_closed_by_timer": "Голосование закрыто по таймеру",
    "poll_total_is_real": "Число голосов реально",
    "virtual_poll_self_closed": "Голосование закрылось само",
    "virtual_closed_at_matches_timer": "Время закрытия совпадает с таймером",
    "poll_closed_before_late_update":
        "Голосование закрыто до позднего голоса",
    "stop_poll_returns_closed": "Ручное закрытие сработало",
    "stopped_is_false": "Опрос не остановлен",
    # messages / pins
    "message_created": "Сообщение создано",
    "message_deleted_from_state": "Сообщение удалено из чата",
    "pin_present": "Закрепление установлено",
    "pin_removed": "Закрепление снято",
    # orders
    "order_delivered": "Заказ доставлен",
    "order_cancelled": "Заказ отменён",
    # mode / loader
    "lenient_acknowledges": "Нестрогий режим подтверждает операцию",
    "strict_raises": "Строгий режим отклоняет неизвестную операцию",
    "example": "Пример проверки",
}

CHECK_LABEL_FALLBACK = "Проверка сценария"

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


MODE_LABELS = {
    "deterministic": "Детерминированный (без вызовов моделей)",
    "semantic": "Семантический (реальные модели)",
    "combined": "Комбинированный",
    "unknown": "Режим не указан однозначно",
}
MODE_SHORT = {
    "deterministic": "детерминированный",
    "semantic": "семантический",
    "combined": "комбинированный",
    "unknown": "режим неизвестен",
}
# Telemetry keys a semantic run may add to run.json / summary.json.
_TELEMETRY_META_KEYS = (
    "telemetry", "semantic_telemetry", "model_calls", "llm_calls",
    "tool_calls", "agent_stages", "semantic_stages",
)
# Event types/sources that carry real semantic-stage telemetry.
_TELEMETRY_EVENT_MARKERS = (
    "llm_call", "model_call", "l1_", "planner", "writer", "tool_call",
    "tool_result", "semantic_stage", "agent_stage", "observer",
    "action_router", "telemetry",
)
_SECRET_KEY = re.compile(
    r"(api[_-]?key|secret|passwd|password|authorization|cookie|session|"
    r"bearer|private[_-]?key|(?<![A-Za-z])token(?![A-Za-z]))", re.I)
_PRIVATE_KEY = re.compile(
    r"(prompt|instructions|messages|system|content|input|request|raw|"
    r"completion|result|output|answer|response|"
    r"(?<![A-Za-z])text(?![A-Za-z])|(?<![A-Za-z])message(?![A-Za-z]))", re.I)
_REDACTED = "«скрыто»"
# Credential-shaped values are redacted wherever they appear, not only under an
# obviously secret key: real secrets have recognisable formats.
_SECRET_VALUE_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{6,}"),                    # OpenAI-style
    re.compile(r"\bghp_[A-Za-z0-9]{10,}"),                   # GitHub
    re.compile(r"\bAKIA[0-9A-Z]{12,}"),                      # AWS
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),           # Slack
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_\-]{25,}"),           # Bot token
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"
               r"\.[A-Za-z0-9_\-]{8,}"),                     # JWT
    re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd|bearer|"
               r"authorization|cookie|session[_-]?id|private[_-]?key)\b"
               r"\s*[:=]\s*\S+"),
)
# A bare token that itself names a credential (e.g. "MY_SECRET_TOKEN") is also
# treated as sensitive even without a recognised value shape.
_SECRET_WORD = re.compile(
    r"(?i)(secret|passwd|password|apikey|api[_-]?key|(?<![A-Za-z])token"
    r"(?![A-Za-z])|bearer|private[_-]?key)")


def _scrub_secret(text: Any) -> str:
    """Replace credential-looking substrings in a free-text value."""
    result = str(text if text is not None else "")
    for pattern in _SECRET_VALUE_PATTERNS:
        result = pattern.sub(_REDACTED, result)
    if _SECRET_WORD.search(result):
        tokens = result.split(" ")
        result = " ".join(
            _REDACTED if _SECRET_WORD.search(token) else token
            for token in tokens)
    return result


def _safe_text(value: Any, limit: int = 160) -> str:
    """Whitespace-collapsed, secret-scrubbed, length-capped text."""
    if value is None:
        return ""
    text = _scrub_secret(" ".join(str(value).split()))
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def normalize_mode(raw: Any) -> str:
    key = str(raw or "").strip().lower()
    if not key:
        return "deterministic"       # explicit owner default when absent
    if key in ("deterministic", "det", "deterministic_test",
               "deterministic-only", "deterministic_only"):
        return "deterministic"
    if key in ("semantic", "semantic_real", "semantic-real", "llm", "live",
               "live-llm", "live_llm"):
        return "semantic"
    if key in ("combined", "mixed", "semantic+deterministic", "hybrid"):
        return "combined"
    return "unknown"


def _pick(data: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, "", [], {}):
            return data[key]
    return None


def _stage_label(stage: Any, tool: Any, model: Any) -> str:
    text = str(stage or "").lower()
    if "l1" in text or "planner" in text:
        return "Планировщик L1"
    if "writer" in text:
        return "Писатель (Writer)"
    if "observ" in text:
        return "Наблюдатель"
    if "tool" in text:
        return f"Инструмент {tool}" if tool else "Вызов инструмента"
    if "model" in text or "llm" in text:
        return "Вызов модели"
    if "action" in text or "router" in text:
        return "Маршрутизация действия"
    if tool:
        return f"Инструмент {tool}"
    if model:
        return "Вызов модели"
    return "Этап семантического прогона"


def _status_key(value: Any) -> str:
    if value is True:
        return "ok"
    if value is False:
        return "bad"
    text = str(value or "").lower()
    if text in ("ok", "success", "done", "completed", "executed"):
        return "ok"
    if text in ("error", "failed", "fail", "exception"):
        return "bad"
    return ""


def _sanitize_meta(data: Mapping[str, Any]) -> dict[str, Any]:
    """Only short scalar metadata; never prompts, content or secret values.

    Every scalar string is scrubbed for credential shapes as well, so a secret
    hidden under an innocuous key (``note``, ``value`` …) does not leak.
    """
    result: dict[str, Any] = {}
    for key, value in data.items():
        name = str(key)
        if _SECRET_KEY.search(name):
            result[name] = _REDACTED
            continue
        if _PRIVATE_KEY.search(name):
            continue
        if isinstance(value, bool) or value is None:
            result[name] = value
        elif isinstance(value, (int, float)):
            result[name] = value
        elif isinstance(value, str):
            result[name] = _safe_text(value, 160)
    return result


def _normalize_telemetry(entry: Any, origin: str,
                         at: Any = None) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        # A bare scalar/list carries no field name we can vouch for, so it is
        # shown as an unattributed stage without echoing its value.
        return {
            "label": "Этап семантического прогона",
            "model": "", "tool": "", "status": "", "status_key": "",
            "summary": "", "usage": "", "origin": origin,
            "virtual_time": at, "detail": {},
        }
    data = dict(entry)
    stage = _pick(data, "stage", "kind", "type", "role", "phase")
    model = _safe_text(_pick(data, "model", "model_id", "model_name",
                             "provider", "model_provider"), 120)
    tool = _safe_text(_pick(data, "tool", "tool_name", "tool_id", "function"),
                      120)
    status_raw = _pick(data, "status", "ok", "state")
    if status_raw is True:
        status = "успешно"
    elif status_raw is False:
        status = "ошибка"
    else:
        status = _safe_text(status_raw, 40)
    # Only an explicitly named "summary" is shown as free text.  Content
    # fields (text/message/result/output/…) are never echoed: they may hold
    # prompts, model output or secrets.
    summary = _safe_text(_pick(data, "summary"), 160)
    usage_raw = _pick(data, "usage", "tokens")
    if isinstance(usage_raw, bool) or usage_raw is None:
        usage: Any = ""
    elif isinstance(usage_raw, (int, float)):
        usage = usage_raw
    else:
        usage = _safe_text(usage_raw, 40)
    return {
        "label": _stage_label(stage, tool, model),
        "model": model,
        "tool": tool,
        "status": status,
        "status_key": _status_key(status_raw),
        "summary": summary,
        "usage": usage,
        "origin": origin,
        "virtual_time": at,
        "detail": _sanitize_meta(data),
    }


def extract_telemetry(metadata: Mapping[str, Any],
                      events: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Actual semantic telemetry recorded in the run, if any.

    Nothing is synthesised: only recognised metadata/event fields are shown,
    and a run without them yields an empty list.
    """
    entries: list[dict[str, Any]] = []
    for key in _TELEMETRY_META_KEYS:
        value = metadata.get(key)
        if isinstance(value, Mapping):
            nested = _pick(value, "entries", "steps", "stages")
            value = nested if isinstance(nested, list) else [value]
        if isinstance(value, list):
            for entry in value:
                entries.append(_normalize_telemetry(entry, key))
    for event in events:
        kind = str(event.get("type") or "").lower()
        source = str(event.get("source") or "").lower()
        if any(marker in kind or marker in source
               for marker in _TELEMETRY_EVENT_MARKERS):
            entries.append(_normalize_telemetry(
                event.get("data") or {}, kind or source,
                at=event.get("virtual_time")))
    return entries

CATEGORY_BY_TYPE = {
    "user_message": "incoming",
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
    "invoice_created": "stars",
    "precheckout_opened": "stars",
    "precheckout_answered": "stars",
    "payment_succeeded": "stars",
    "payment_failed": "stars",
    "refund_succeeded": "stars",
    "refund_failed": "stars",
    "stars_balance": "stars",
    "reconcile": "stars",
    "vote_result": "vote",
    "process_restart": "restart",
    "check": "check",
    "error": "error",
    "verdict": "verdict",
}

TRANSCRIPT_CATEGORIES = (
    "incoming",
    "message",
    "poll",
    "ballot",
    "effect",
    "chat",
    "shop",
    "order",
    "stars",
    "vote",
    "restart",
    "error",
)


# -- formatting helpers -----------------------------------------------------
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
    return CHECK_LABELS.get(key, CHECK_LABEL_FALLBACK)


def check_label_known(name: Any) -> bool:
    return str(name or "") in CHECK_LABELS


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
        "semantic-control-moderation": "Семантический прогон: модерация",
        "semantic-moderation": "Семантический прогон: модерация",
        "semantic-direct-chat": "Семантический прогон: личный чат",
        "semantic-shop": "Семантический прогон: магазин",
        "semantic-voting": "Семантический прогон: голосование",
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


def _person_label(user_id: Any, people: Mapping[int, Mapping[str, Any]],
                  fallback: str = "участник") -> str:
    """Human name for a participant; never leak a raw numeric id."""
    try:
        key = int(user_id)
    except (TypeError, ValueError):
        return fallback
    person = people.get(key)
    if person and person.get("display_name"):
        return str(person["display_name"])
    if person and person.get("username"):
        return f"@{person['username']}"
    return fallback


# Bot-authored text sometimes names participants by raw Telegram id
# ("участник #7001", "У5005 (#5005)").  The main feed shows human names; the
# untouched raw text stays available in the message's technical details.
#
# Redaction must never corrupt unrelated numbers.  A bare "#1234" may be a
# message or poll reference, and "У1234" is only a participant when 1234 is
# actually in this run's roster.  Therefore:
#   * the two explicit participant forms below are always treated as a person
#     reference (known id -> name, unknown id -> neutral word);
#   * a bare "#<id>" / "У<id>" is rewritten only when the id belongs to a real
#     participant; every other reference stays exactly as written.
_EXPLICIT_PARTICIPANT_ID = re.compile(r"участник\s*#(\d{3,})", re.I)
_EXPLICIT_UID_PAIR = re.compile(r"У(\d{3,})\s*\(#\d{3,}\)")
_BARE_UID = re.compile(r"(?<![A-Za-zА-Яа-я0-9])У(\d{3,})")
_BARE_HASH_ID = re.compile(r"#(\d{3,})")


def _known_person_label(user_id: Any,
                        people: Mapping[int, Mapping[str, Any]]) -> str:
    """Human label for a known participant, or "" when the id is not one."""
    try:
        key = int(user_id)
    except (TypeError, ValueError):
        return ""
    person = people.get(key)
    if person and person.get("display_name"):
        return str(person["display_name"])
    if person and person.get("username"):
        return f"@{person['username']}"
    return ""


def redact_user_ids(text: Any,
                    people: Mapping[int, Mapping[str, Any]]) -> tuple[str, bool]:
    """Replace real participant ids in bot text with human names.

    Returns the cleaned text and whether anything was replaced.  An explicit
    "участник #<id>" with an unknown id becomes the neutral word «участник»;
    an unrelated "#1234"/"У1234" that is not a participant stays untouched, so
    message and poll references are not corrupted.  The raw string is kept
    separately so it can live only inside the technical details.
    """
    if not text:
        return "", False
    changed = False

    def _explicit(match: "re.Match[str]") -> str:
        nonlocal changed
        label = _known_person_label(match.group(1), people)
        changed = True
        return label or "участник"

    def _bare(match: "re.Match[str]") -> str:
        nonlocal changed
        label = _known_person_label(match.group(1), people)
        if not label:
            return match.group(0)      # not this run's participant: keep it
        changed = True
        return label

    result = str(text)
    result = _EXPLICIT_PARTICIPANT_ID.sub(_explicit, result)
    result = _EXPLICIT_UID_PAIR.sub(_explicit, result)
    result = _BARE_UID.sub(_bare, result)
    result = _BARE_HASH_ID.sub(_bare, result)
    return result, changed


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
    raw_mode = metadata.get("mode")
    mode_key = normalize_mode(raw_mode)
    if not str(raw_mode or "").strip() and any(
            key in metadata for key in _TELEMETRY_META_KEYS):
        mode_key = "unknown"
    return {
        "run_id": str(metadata.get("run_id") or directory.name),
        "scenario": str(metadata.get("scenario") or ""),
        "title": scenario_title(metadata.get("scenario")),
        "running": not completed,
        "completed": completed,
        "verdict": verdict,
        "verdict_label": verdict_label(verdict) if verdict else "Идёт сейчас",
        "verdict_key": verdict.lower() if verdict else "running",
        "mode": mode_key,
        "mode_short": MODE_SHORT.get(mode_key, MODE_SHORT["unknown"]),
        "mode_label": MODE_LABELS.get(mode_key, MODE_LABELS["unknown"]),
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
    if kind == "user_message":
        # Real semantic ingress: a named virtual participant spoke.  The raw
        # text is shown as-is (it is the participant's own words, not bot
        # output that might embed internal ids).
        item.update({
            "author": str(data.get("name") or data.get("author") or "Участник"),
            "author_role": "member",
            "user_id": data.get("user_id"),
            "text": str(data.get("text") or ""),
        })
    elif kind == "message_sent":
        reply = data.get("reply_to_message_id")
        raw_text = str(data.get("text") or "")
        clean_text, ids_redacted = redact_user_ids(raw_text, people)
        item.update({
            "author": "Бот",
            "author_role": "bot",
            "text": clean_text,
            "text_raw": raw_text if ids_redacted else "",
            "ids_redacted": ids_redacted,
            "message_id": data.get("message_id"),
            "reply_to": reply,
            "deleted": False,
        })
    elif kind == "poll_created":
        raw_question = str(data.get("question") or "")
        clean_question, question_redacted = redact_user_ids(
            raw_question, people)
        item.update({
            "poll_id": str(data.get("poll_id") or ""),
            "question": clean_question,
            "question_raw": raw_question if question_redacted else "",
            "question_ids_redacted": question_redacted,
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
            "buyer_label": _person_label(data.get("buyer"), people,
                                         fallback=""),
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
    elif kind == "invoice_created":
        item.update({
            "stars_kind": "invoice",
            "invoice_id": str(data.get("invoice_id") or ""),
            "title": str(data.get("title") or ""),
            "description": str(data.get("description") or ""),
            "payload": str(data.get("payload") or ""),
            "amount": data.get("amount"),
            "currency": str(data.get("currency") or "XTR"),
        })
    elif kind == "precheckout_opened":
        item.update({
            "stars_kind": "open",
            "query_id": str(data.get("query_id") or ""),
            "payer_id": data.get("payer"),
            "payer_label": _person_label(data.get("payer"), people,
                                         fallback=""),
            "amount": data.get("amount"),
        })
    elif kind == "precheckout_answered":
        item.update({
            "stars_kind": "confirm" if data.get("ok") else "decline",
            "query_id": str(data.get("query_id") or ""),
            "ok": bool(data.get("ok")),
        })
    elif kind == "payment_succeeded":
        item.update({
            "stars_kind": "success",
            "charge_id": str(data.get("charge_id") or ""),
            "payer_id": data.get("payer"),
            "payer_label": _person_label(data.get("payer"), people,
                                         fallback=""),
            "amount": data.get("amount"),
            "payer_balance": data.get("payer_balance"),
            "bot_balance": data.get("bot_balance"),
        })
    elif kind == "payment_failed":
        item.update({
            "stars_kind": "error",
            "reason": str(data.get("reason") or ""),
            "amount": data.get("amount"),
        })
    elif kind == "refund_succeeded":
        item.update({
            "stars_kind": "refund",
            "charge_id": str(data.get("charge_id") or ""),
            "payer_id": data.get("payer"),
            "payer_label": _person_label(data.get("payer"), people,
                                         fallback=""),
            "amount": data.get("amount"),
            "payer_balance": data.get("payer_balance"),
            "bot_balance": data.get("bot_balance"),
        })
    elif kind == "refund_failed":
        item.update({
            "stars_kind": "error",
            "charge_id": str(data.get("charge_id") or ""),
            "reason": str(data.get("reason") or ""),
        })
    elif kind == "refund_response_lost":
        item.update({
            "stars_kind": "lost",
            "charge_id": str(data.get("charge_id") or ""),
            "payer_id": data.get("payer"),
            "payer_label": _person_label(data.get("payer"), people,
                                         fallback=""),
            "amount": data.get("amount"),
        })
    elif kind == "stars_balance":
        item.update({
            "stars_kind": "balance",
            "payer_id": data.get("payer"),
            "payer_label": _person_label(data.get("payer"), people,
                                         fallback=""),
            "payer_balance": data.get("payer_balance"),
            "bot_balance": data.get("bot_balance"),
            "label": str(data.get("label") or ""),
        })
    elif kind == "reconcile":
        item.update({
            "stars_kind": "reconcile",
            "checked": data.get("checked"),
            "matched_credits": data.get("matched_credits"),
            "matched_refunds": data.get("matched_refunds"),
            "unrecorded": data.get("unrecorded_credits") or [],
            "unmatched": data.get("unmatched_refunds") or [],
            "missing": data.get("missing_refunds") or [],
            "truncated": bool(data.get("truncated")),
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
            "name_known": check_label_known(data.get("name")),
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


def _participant_view(user_id: int, state: Mapping[str, Any],
                      people: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    person = people.get(user_id, {})
    status = state["status"][user_id]
    until = int(state["until"].get(user_id) or 0)
    return {
        "user_id": user_id,
        "label": _person_label(user_id, people),
        "role": person.get("role", "member"),
        "role_label": role_label(person.get("role", "member")),
        "is_bot": bool(person.get("is_bot")),
        "status": status,
        "status_label": status_label(status),
        "until_date": until,
        "until_label": _fmt_utc_epoch(until),
    }


def _prev_state(state: Mapping[str, Any]) -> tuple[
        dict[int, str], dict[int, int], dict[str, dict[str, Any]]]:
    return (
        dict(state["status"]),
        dict(state["until"]),
        {pid: _poll_view(poll) for pid, poll in state["polls"].items()},
    )


def _stage_delta(state: Mapping[str, Any], item: Mapping[str, Any],
                 people: Mapping[int, Mapping[str, Any]],
                 prev_status: Mapping[int, str],
                 prev_until: Mapping[int, int],
                 prev_polls: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """One replay step as a delta.

    Only participants/polls that actually changed at this step are embedded;
    the full roster is sent once as ``base_participants``.  This keeps a
    populated run (100 participants, many events) from multiplying the roster
    by every event.
    """
    changed_participants = []
    for user_id in sorted(state["status"]):
        if (prev_status.get(user_id) != state["status"][user_id]
                or prev_until.get(user_id) != state["until"].get(user_id)):
            changed_participants.append(
                _participant_view(user_id, state, people))
    changed_polls = []
    for poll_id, poll in state["polls"].items():
        view = _poll_view(poll)
        if prev_polls.get(poll_id) != view:
            changed_polls.append(view)
    return {
        "seq": item.get("seq"),
        "virtual_time": item.get("virtual_time"),
        "virtual_time_label": _fmt_utc_epoch(item.get("virtual_time")),
        "recorded_at": item.get("recorded_at"),
        "recorded_at_label": _fmt_iso(item.get("recorded_at")),
        "participants_changed": changed_participants,
        "polls_changed": changed_polls,
        "checks_ok": state["checks_ok"],
        "checks_fail": state["checks_fail"],
        "messages": state["messages"],
    }


def _project(metadata: Mapping[str, Any], events: Iterable[Mapping[str, Any]],
             final_state: Mapping[str, Any], summary: Mapping[str, Any],
             completed: bool) -> dict[str, Any]:
    events = list(events)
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

    # The full roster is sent once; each replay step only carries changes.
    base_participants = [
        _participant_view(user_id, state, people)
        for user_id in sorted(state["status"])]
    base_polls: list[dict[str, Any]] = []
    prev_status, prev_until, prev_polls = _prev_state(state)

    first_virtual: int | None = None
    last_virtual: int | None = None
    last_recorded: str = ""

    for event in events:
        item = _event_item(event, people)
        _apply_event(state, item)
        items.append(item)
        stages.append(_stage_delta(
            state, item, people, prev_status, prev_until, prev_polls))
        prev_status, prev_until, prev_polls = _prev_state(state)
        if item.get("virtual_time") is not None:
            value = int(item["virtual_time"])
            if first_virtual is None:
                first_virtual = value
            last_virtual = value
        if item.get("recorded_at"):
            last_recorded = str(item["recorded_at"])

    # Cross-references that need the whole run: when a message was deleted
    # (so the UI can reveal the marker at that step) and the option text
    # behind a ballot's index.
    deleted_seq_by_message: dict[int, int] = {}
    for item in items:
        if item.get("type") == "message_deleted":
            try:
                message_id = int(item.get("message_id"))
            except (TypeError, ValueError):
                continue
            deleted_seq_by_message.setdefault(
                message_id, int(item.get("seq") or 0))
    poll_options = {
        poll["poll_id"]: list(poll.get("options") or [])
        for poll in state["polls"].values()
    }
    free_orders: set[str] = set()
    for item in items:
        if item.get("type") == "shop_order_created":
            try:
                if int(item.get("price")) == 0:
                    free_orders.add(str(item.get("order_id") or ""))
            except (TypeError, ValueError):
                pass
    for item in items:
        if item.get("type") == "message_sent":
            try:
                message_id = int(item.get("message_id"))
            except (TypeError, ValueError):
                message_id = None
            deleted_seq = deleted_seq_by_message.get(message_id, 0) \
                if message_id is not None else 0
            item["deleted"] = bool(deleted_seq)
            item["deleted_seq"] = deleted_seq
        if item.get("type") == "ballot":
            options = poll_options.get(item.get("poll_id"), [])
            texts = []
            for index in item.get("option_indices") or []:
                if 0 <= int(index) < len(options):
                    texts.append(str(options[int(index)]))
                else:
                    texts.append(f"Вариант {int(index) + 1}")
            item["option_texts"] = texts
        if item.get("type") == "order_state" and \
                str(item.get("order_id") or "") in free_orders:
            item["free_order"] = True

    # Scenario-side membership changes that emit no Telegram event: fold the
    # recorded final state into the last replay step only, so earlier steps
    # never show a state that had not happened yet.
    if completed and stages:
        changed: dict[int, dict[str, Any]] = {}
        for user_id, person in people.items():
            final_status = person.get("final_status")
            if not final_status or user_id in state["touched"]:
                continue
            if user_id in state["status"] and \
                    state["status"][user_id] != str(final_status):
                state["status"][user_id] = str(final_status)
                state["until"][user_id] = int(person.get("final_until") or 0)
                changed[user_id] = _participant_view(user_id, state, people)
        if changed:
            merged = {view["user_id"]: view
                      for view in stages[-1].get("participants_changed", [])}
            merged.update(changed)
            stages[-1]["participants_changed"] = list(merged.values())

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

    recipients = [_participant_view(uid, state, people)
                  for uid in sorted(state["status"])]
    final_polls = [_poll_view(poll) for poll in state["polls"].values()]

    version = metadata.get("version") or {}
    raw_mode = metadata.get("mode")
    mode_declared = bool(str(raw_mode or "").strip())
    mode_key = normalize_mode(raw_mode)
    telemetry = extract_telemetry(metadata, events)
    if not mode_declared and telemetry:
        # Actual model telemetry exists but no mode was declared: do not claim
        # a deterministic run without model calls.
        mode_key = "unknown"
    return {
        "run_id": str(metadata.get("run_id") or (items and items[0].get("run_id")) or ""),
        "scenario": str(metadata.get("scenario") or ""),
        "title": scenario_title(metadata.get("scenario")),
        "expected": str(metadata.get("expected") or ""),
        "expected_label": expected_label(metadata.get("expected")),
        "mode": mode_key,
        "mode_label": MODE_LABELS.get(mode_key, MODE_LABELS["unknown"]),
        "mode_short": MODE_SHORT.get(mode_key, MODE_SHORT["unknown"]),
        "mode_declared": bool(str(raw_mode or "").strip()),
        "mode_raw": str(raw_mode or ""),
        "telemetry": telemetry,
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
        "base_participants": base_participants,
        "base_polls": base_polls,
        "transcript_types": list(TRANSCRIPT_CATEGORIES),
        "participants": recipients,
        "polls": final_polls,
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
    "MODE_LABELS",
    "MODE_SHORT",
    "available_run_ids",
    "build_model",
    "check_label",
    "check_label_known",
    "effect_state_label",
    "expected_label",
    "extract_telemetry",
    "load_run_summary",
    "load_view",
    "normalize_mode",
    "order_status_label",
    "product_label",
    "redact_user_ids",
    "role_label",
    "scenario_title",
    "status_label",
    "verdict_label",
]
