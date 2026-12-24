"""OBLIGATIONS-ADMIN-UI-01 — read model and actions for active obligations.

This module is **not** a scheduler, registry, queue or second editor.  It is a
thin read/action projection over the existing durable ``action_directives``
rows and the already-approved cancel/pause/resume/emergency-stop operations:

* :func:`list_obligations` reads live directives for one chat (and optionally
  one owner) through ``managed_directives.list_live_for_chat``;
* :func:`cancel_obligation` reuses exactly the approved cancel path
  (``managed_directives.cancel_directive`` with generation CAS, a single retry
  on a concurrent generation move, then the existing shop-order finalizer);
* :func:`pause_obligation` / :func:`resume_obligation` reuse the existing
  transitions;
* the emergency stop is *not* reimplemented here; callers use
  ``action_grants.engage_emergency_stop`` directly.

Human labels are derived from the formal state/trigger/source enums and the
stored structured values.  No natural-language phrase table, synonym list or
per-product list is used.  ``expires_at is None`` is the durable representation
of "no end"; it is rendered as «До отмены» for every obligation type instead of
inventing a far-future date.

The read model can optionally attach the evidence an administrator needs for
one card: the stored plan/trigger/conditions, per-occurrence step results,
audit/event history, the linked order/ledger payment facts and the linked vote
with its rules and result.  It still reads the same durable rows — there is no
second registry, scheduler or editor here.
"""
from __future__ import annotations

import dataclasses
import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Mapping

from services import action_grants as grants
from services import managed_directives as md

logger = logging.getLogger(__name__)

#: Human labels for the closed live-state enum.
STATE_LABELS = {
    md.STATE_ACTIVE: "активно",
    md.STATE_PAUSED: "приостановлено",
    md.STATE_STOPPED: "остановлено",
    md.STATE_CANCELLED: "отменено",
    md.STATE_EXPIRED: "истекло",
    md.STATE_COMPLETED: "завершено",
    md.STATE_FAILED: "ошибка",
}

#: Human labels for the closed source-kind enum.  This is a formal enum, not a
#: product list: a new product that stores ``source_kind='shop_order'`` gets the
#: same label without a code change.
SOURCE_LABELS = {
    md.SOURCE_FREE: "Бесплатное поручение",
    md.SOURCE_SHOP_ORDER: "Поручение магазина",
    md.SOURCE_OWNER: "Поручение владельца",
    md.SOURCE_ADMIN: "Административное поручение",
    md.SOURCE_SESSION: "Сессия",
    md.SOURCE_INTENT: "Поручение",
    md.SOURCE_SYSTEM: "Системное поручение",
}

#: "No scheduled next run" is not the same as "indefinite": an event trigger
#: has no clock next-run.  These labels are UI text only.
TRIGGER_LABELS = {
    md.TRIGGER_AT: "однократно",
    md.TRIGGER_INTERVAL: "периодически",
    md.TRIGGER_EVENT: "по событию",
    md.TRIGGER_CALENDAR: "по календарю",
}

INDEFINITE_LABEL = "До отмены"
NO_TARGET_LABEL = "—"

#: The admin "recently finished" summary is a display window over already
#: terminal durable rows.  It never deletes or hides rows from the full
#: history/list; the window only decides which finished cards receive the
#: "недавние" emphasis on the overview.
RECENT_WINDOW_SECONDS = 24 * 60 * 60


def _int_ts(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def format_ts(ts: int | None) -> str:
    """Stable UTC label for a durable unix second (no fake local guessing)."""
    value = _int_ts(ts)
    if value is None:
        return ""
    try:
        moment = datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return ""
    return moment.strftime("%d.%m.%Y %H:%M UTC")


def _row_get(row: Any, key: str, index: int) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        try:
            return row[index]
        except (IndexError, TypeError):
            return None


def _json_load(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list, tuple)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return default
    return value


def _conn_of(db: Any) -> Any:
    conn = getattr(db, "db", db)
    return conn if hasattr(conn, "execute") else None


async def _fetch_rows(db: Any, sql: str, params: tuple) -> list[Any]:
    """Read-only evidence query; a missing optional table is honest empty."""
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        cursor = await conn.execute(sql, params)
        return list(await cursor.fetchall())
    except Exception:      # noqa: BLE001 — optional evidence table absent
        return []


def _scope_label(chat_id: int | None) -> str:
    return "Весь бот" if chat_id is None else f"чат {int(chat_id)}"


def human_duration(seconds: Any) -> str:
    """Compact human duration for a trigger period (data, not interpretation)."""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} д")
    if hours:
        parts.append(f"{hours} ч")
    if minutes:
        parts.append(f"{minutes} мин")
    if secs and not parts:
        parts.append(f"{secs} с")
    return " ".join(parts)


def recurrence_label(directive) -> str:
    """Human recurrence from the formal trigger document."""
    trigger = directive.trigger if isinstance(
        getattr(directive, "trigger", None), Mapping) else {}
    if _condition_present(trigger):
        return "по условию"
    kind = str(trigger.get("kind") or "")
    base = TRIGGER_LABELS.get(kind, "—")
    if kind == md.TRIGGER_INTERVAL:
        every = human_duration(trigger.get("every"))
        if every:
            base = f"каждые {every}"
        weekdays = trigger.get("weekdays")
        if isinstance(weekdays, (list, tuple)) and weekdays:
            base += " (по выбранным дням)"
    return base


def _condition_present(trigger: Any) -> bool:
    return isinstance(trigger, Mapping) and isinstance(
        trigger.get("condition"), Mapping)


def parameter_title(key: str = "", module_id: str = "") -> str:
    """Canonical human title for a parameter/module target (no raw key)."""
    title = ""
    if key:
        try:
            from services import param_catalog as pc
            spec = pc.get_by_pg_key(str(key).strip())
            if spec is not None:
                title = str(spec.title_ru or "").strip()
        except Exception:      # noqa: BLE001 — label only, never fails read
            title = ""
    if not title and module_id:
        try:
            from services import module_registry as mr
            spec = mr.MODULE_REGISTRY.get(str(module_id).strip())
            if spec is not None:
                title = str(spec.title or "").strip()
        except Exception:      # noqa: BLE001
            title = ""
    return title


def parameter_target_label(targets: Mapping) -> str:
    """Human target label for a temporary parameter/module override."""
    targets = targets if isinstance(targets, Mapping) else {}
    domain = str(targets.get("parameter_domain") or "").strip()
    key = str(targets.get("parameter_key") or "").strip()
    module_id = str(targets.get("module_id") or "").strip()
    title = parameter_title(key if domain == "override" else "", module_id)
    if title:
        return f"настройка «{title}»"
    if domain == "gate":
        return "настройка модуля"
    return "настройка бота"


def _parameter_target_label(targets: Mapping) -> str:
    return parameter_target_label(targets)


def value_state_word(value, *, feminine: bool = False) -> str:
    """Plain human state of a boolean/implicit value (no true/false jargon)."""
    if value is True:
        return "включена" if feminine else "включено"
    if value is False:
        return "выключена" if feminine else "выключено"
    if value is None:
        return "сброшена на общее значение" if feminine else "сброшено"
    return "изменена" if feminine else "изменено"


def duration_words(seconds: Any) -> str:
    """Human duration with Russian plural forms (no raw seconds in replies)."""
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError, OverflowError):
        return ""
    if total <= 0:
        return ""
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    def plural(n: int, one: str, few: str, many: str) -> str:
        n = abs(int(n))
        if n % 10 == 1 and n % 100 != 11:
            return one
        if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
            return few
        return many
    parts: list[str] = []
    if days:
        parts.append(f"{days} {plural(days, 'день', 'дня', 'дней')}")
    if hours:
        parts.append(f"{hours} {plural(hours, 'час', 'часа', 'часов')}")
    if minutes:
        parts.append(f"{minutes} {plural(minutes, 'минута', 'минуты', 'минут')}")
    if not parts and secs:
        # Whole-minute durations are the normal contract (days/hours/minutes);
        # sub-minute durations are described honestly as less than a minute.
        return "менее минуты"
    return " ".join(parts)


_CONDITION_EVENT_GENITIVE = {
    "message": "сообщения",
    "photo": "фото",
    "video": "видео",
    "animation": "анимации",
    "voice": "голосового сообщения",
    "video_note": "видеокружка",
    "document": "документа",
    "sticker": "стикера",
    "*": "события",
}


def condition_label(condition: Mapping | None, *, participant_label: str = ""
                    ) -> str:
    """Human completion-condition label from the formal event fields."""
    if not isinstance(condition, Mapping):
        return ""
    event = str(condition.get("event") or "message").strip().lower()
    noun = _CONDITION_EVENT_GENITIVE.get(event, "события")
    author = str(participant_label or "").strip()
    label = f"до первого {noun}"
    if author == "me":
        label = f"до вашего первого {noun}"
    elif author and author not in ("any", "*"):
        label += f" от участника «{author}»"
    semantic = str(condition.get("semantic") or "").strip()
    if semantic:
        label += f" по смыслу: «{semantic}»"
    literal = str(condition.get("text_contains") or "").strip()
    if literal:
        label += f" с текстом «{literal}»"
    return label


def target_label(directive) -> str:
    """Structured target from the directive's ``targets`` document.

    Only formal keys are read; the stored natural-language description is not
    parsed.  When no structured target exists the label is an honest dash.
    """
    targets = directive.targets if isinstance(
        getattr(directive, "targets", None), Mapping) else {}
    parts: list[str] = []
    user_id = _int_ts(targets.get("addressed_user_id"))
    if user_id is None:
        user_id = _int_ts(targets.get("user_id"))
    if user_id is None:
        user_id = _int_ts(targets.get("target_user_id"))
    if user_id is not None:
        parts.append(f"участник {user_id}")
    message_id = _int_ts(targets.get("reply_to_message_id"))
    if message_id is None:
        message_id = _int_ts(targets.get("message_id"))
    if message_id is not None:
        parts.append(f"сообщение {message_id}")
    if not parts:
        kind = str(targets.get("kind") or "").strip()
        if kind == "parameter_override":
            parts.append(_parameter_target_label(targets))
        elif kind:
            parts.append(kind)
    return ", ".join(parts) if parts else NO_TARGET_LABEL


def source_label(directive) -> str:
    kind = str(getattr(directive, "source_kind", "") or "")
    return SOURCE_LABELS.get(kind, "Поручение")


def state_label(directive) -> str:
    state = str(getattr(directive, "state", "") or "")
    return STATE_LABELS.get(state, state or "неизвестно")


_MODERATION_CAPABILITY_LABELS = {
    "mute": "мут участника",
    "ban": "бан участника",
    "media_restrict": "запрет медиа участнику",
    "media_allow": "снятие запрета медиа",
    "unmute": "снятие мута",
    "unban": "разбан участника",
    "kick": "исключение участника",
}


def _description(directive) -> str:
    text = str(getattr(directive, "source_text", "") or "").strip()
    if text:
        return text
    targets = directive.targets if isinstance(
        getattr(directive, "targets", None), Mapping) else {}
    for key in ("source_text", "request", "core_text", "preview"):
        value = targets.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    kind = str(targets.get("kind") or "")
    capability = str(targets.get("capability") or "")
    if kind.startswith("moderation_") and capability:
        label = _MODERATION_CAPABILITY_LABELS.get(
            capability, "ограничение участника")
        return label.capitalize()
    return ""


@dataclasses.dataclass(frozen=True)
class ObligationEntry:
    """One live obligation as the admin/UI surfaces need it."""

    directive_id: str
    obligation_id: str
    source_kind: str
    kind_label: str
    owner_user_id: int | None
    chat_id: int | None
    scope_key: str
    state: str
    state_label: str
    generation: int
    target_label: str
    description: str
    created_ts: int | None
    created_label: str
    end_ts: int | None
    end_label: str
    indefinite: bool
    next_run_ts: int | None
    next_run_label: str
    recurrence_label: str
    run_count: int
    cancellable: bool
    can_pause: bool
    can_resume: bool
    # ── evidence stored on the same durable row ──────────────────────────
    live: bool = True
    source_text: str = ""
    trigger: dict[str, Any] = dataclasses.field(default_factory=dict)
    steps: tuple[dict[str, Any], ...] = ()
    limits: dict[str, Any] = dataclasses.field(default_factory=dict)
    targets: dict[str, Any] = dataclasses.field(default_factory=dict)
    order_id: str = ""
    session_id: str = ""
    intent_id: str = ""
    grant_id: str = ""
    revision: int = 1
    terms_version: int = 0
    plan_hash: str = ""
    updated_ts: int | None = None
    updated_label: str = ""
    last_error: str = ""
    effect_state: str = "none"
    reconcile_state: str = "none"
    last_reconciled_ts: int | None = None
    last_reconciled_label: str = ""
    checked_at: int | None = None
    executions: tuple[dict[str, Any], ...] = ()
    events: tuple[dict[str, Any], ...] = ()
    interventions: tuple[dict[str, Any], ...] = ()
    payment: dict[str, Any] = dataclasses.field(default_factory=dict)
    refund: dict[str, Any] = dataclasses.field(default_factory=dict)
    vote: dict[str, Any] | None = None

    @property
    def attention(self) -> bool:
        """A real recorded problem, never a guessed tone."""
        if self.last_error:
            return True
        if self.reconcile_state not in ("", "none", "ok", "matched"):
            return True
        return self.effect_state in ("failed", "error", "unknown")

    def managed_operations(self) -> list[dict[str, Any]]:
        return [
            {"key": "cancel", "label": "Отменить",
             "enabled": bool(self.cancellable)},
            {"key": "pause", "label": "Пауза", "enabled": bool(self.can_pause)},
            {"key": "resume", "label": "Продолжить",
             "enabled": bool(self.can_resume)},
        ]

    def as_payload(self) -> dict[str, Any]:
        """JSON-safe admin payload; the UI never has to re-derive the truth."""
        plan = [dict(step) for step in self.steps if isinstance(step, Mapping)]
        technical = {
            "directive_id": self.directive_id,
            "obligation_id": self.obligation_id,
            "generation": self.generation,
            "revision": self.revision,
            "terms_version": self.terms_version,
            "plan_hash": self.plan_hash,
            "order_id": self.order_id,
            "session_id": self.session_id,
            "intent_id": self.intent_id,
            "grant_id": self.grant_id,
            "scope_key": self.scope_key,
            "trigger": dict(self.trigger),
            "steps": plan,
            "limits": dict(self.limits),
            "targets": dict(self.targets),
            "effect_state": self.effect_state,
            "reconcile_state": self.reconcile_state,
            "last_reconciled_at": self.last_reconciled_ts,
        }
        return {
            "directive_id": self.directive_id,
            "id": self.directive_id,
            "obligation_id": self.obligation_id,
            "source_kind": self.source_kind,
            "kind": "obligation",
            "kind_label": self.kind_label,
            "title": self.kind_label,
            "owner_user_id": self.owner_user_id,
            "buyer_user_id": self.owner_user_id,
            "chat_id": self.chat_id,
            "scope_key": self.scope_key,
            "scope_label": _scope_label(self.chat_id
                                        if self.scope_key != "global"
                                        else None),
            "state": self.state,
            "state_label": self.state_label,
            "live": self.live,
            "attention": self.attention,
            "generation": self.generation,
            "revision": self.revision,
            "terms_version": self.terms_version,
            "plan_hash": self.plan_hash,
            "target_label": self.target_label,
            "description": self.description,
            "summary": self.description,
            "source_text": self.source_text,
            "original_request": self.source_text,
            "created_ts": self.created_ts,
            "created_at": self.created_ts,
            "created_label": self.created_label,
            "updated_ts": self.updated_ts,
            "updated_label": self.updated_label,
            "end_ts": self.end_ts,
            "end_label": self.end_label,
            "indefinite": self.indefinite,
            "next_run_ts": self.next_run_ts,
            "next_run_at": self.next_run_ts,
            "next_run_label": self.next_run_label,
            "recurrence_label": self.recurrence_label,
            "run_count": self.run_count,
            "can_cancel": self.cancellable,
            "cancellable": self.cancellable,
            "cancel_kind": "directive",
            "can_pause": self.can_pause,
            "can_resume": self.can_resume,
            "actions": self.managed_operations(),
            "schedule": {
                "trigger": dict(self.trigger),
                "recurrence_label": self.recurrence_label,
                "next_run_ts": self.next_run_ts,
                "next_run_label": self.next_run_label,
                "starts_at": self.trigger.get("starts_at")
                if isinstance(self.trigger, Mapping) else None,
            },
            "plan": plan,
            "steps": plan,
            "conditions": dict(self.limits),
            "limits": dict(self.limits),
            "targets": dict(self.targets),
            "order_id": self.order_id,
            "session_id": self.session_id,
            "intent_id": self.intent_id,
            "grant_id": self.grant_id,
            "last_error": self.last_error,
            "effect_state": self.effect_state,
            "reconcile_state": self.reconcile_state,
            "last_reconciled_ts": self.last_reconciled_ts,
            "last_reconciled_label": self.last_reconciled_label,
            "executions": [dict(item) for item in self.executions],
            "events": [dict(item) for item in self.events],
            "interventions": [dict(item) for item in self.interventions],
            "payment": dict(self.payment),
            "refund": dict(self.refund),
            "vote": self.vote,
            "checked_at": self.checked_at,
            "checked_label": format_ts(self.checked_at),
            "technical": technical,
        }


def entry_from_directive(directive) -> ObligationEntry:
    state = str(getattr(directive, "state", "") or "")
    live = state in md.LIVE_STATES
    end_ts = _int_ts(getattr(directive, "expires_at", None))
    trigger = getattr(directive, "trigger", {})
    has_condition = _condition_present(trigger)
    # The durable representation of "no end" is a NULL ``expires_at``.  It is
    # rendered as «До отмены» for every type; a bare NULL is never turned into
    # a fabricated far-future date.  A condition-terminated obligation has a
    # real completion condition instead, so it is not indefinite.
    indefinite = end_ts is None and not has_condition
    if has_condition:
        end_label = ("до выполнения условия" if end_ts is None else
                     f"до выполнения условия или {format_ts(end_ts)}")
    else:
        end_label = INDEFINITE_LABEL if indefinite else format_ts(end_ts)
    next_run = _int_ts(getattr(directive, "next_due_at", None))
    created_ts = _int_ts(getattr(directive, "created_at", None))
    updated_ts = _int_ts(getattr(directive, "updated_at", None))
    reconciled_ts = _int_ts(getattr(directive, "last_reconciled_at", None))
    limits = getattr(directive, "limits", {})
    targets = getattr(directive, "targets", {})
    steps = getattr(directive, "steps", ())
    return ObligationEntry(
        directive_id=str(getattr(directive, "directive_id", "") or ""),
        obligation_id=str(getattr(directive, "obligation_id", "") or ""),
        source_kind=str(getattr(directive, "source_kind", "") or ""),
        kind_label=source_label(directive),
        owner_user_id=_int_ts(getattr(directive, "owner_user_id", None)),
        chat_id=_int_ts(getattr(directive, "chat_id", None)),
        scope_key=str(getattr(directive, "scope_key", "") or ""),
        state=state,
        state_label=state_label(directive),
        generation=int(getattr(directive, "generation", 0) or 0),
        target_label=target_label(directive),
        description=_description(directive),
        created_ts=created_ts,
        created_label=format_ts(created_ts),
        end_ts=end_ts,
        end_label=end_label,
        indefinite=indefinite,
        next_run_ts=next_run,
        next_run_label=format_ts(next_run),
        recurrence_label=recurrence_label(directive),
        run_count=int(getattr(directive, "run_count", 0) or 0),
        cancellable=live,
        can_pause=state == md.STATE_ACTIVE,
        can_resume=state == md.STATE_PAUSED,
        live=live,
        source_text=str(getattr(directive, "source_text", "") or ""),
        trigger=dict(trigger) if isinstance(trigger, Mapping) else {},
        steps=tuple(dict(step) for step in steps
                    if isinstance(step, Mapping)),
        limits=dict(limits) if isinstance(limits, Mapping) else {},
        targets=dict(targets) if isinstance(targets, Mapping) else {},
        order_id=str(getattr(directive, "order_id", "") or ""),
        session_id=str(getattr(directive, "session_id", "") or ""),
        intent_id=str(getattr(directive, "intent_id", "") or ""),
        grant_id=str(getattr(directive, "grant_id", "") or ""),
        revision=int(getattr(directive, "revision", 1) or 1),
        terms_version=int(getattr(directive, "terms_version", 0) or 0),
        plan_hash=str(getattr(directive, "plan_hash", "") or ""),
        updated_ts=updated_ts,
        updated_label=format_ts(updated_ts),
        last_error=str(getattr(directive, "last_error", "") or ""),
        effect_state=str(getattr(directive, "effect_state", "") or "none"),
        reconcile_state=str(getattr(directive, "reconcile_state", "") or "none"),
        last_reconciled_ts=reconciled_ts,
        last_reconciled_label=format_ts(reconciled_ts)
        if reconciled_ts is not None else "",
        checked_at=int(datetime.now(tz=timezone.utc).timestamp()),
    )


def _execution_groups(rows: list[Any]) -> tuple[dict[str, Any], ...]:
    """Per-occurrence step results from ``action_directive_steps``."""
    groups: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        occurrence = int(_row_get(row, "occurrence", 0) or 0)
        updated = _int_ts(_row_get(row, "updated_at", 6))
        groups.setdefault(occurrence, []).append({
            "step_index": int(_row_get(row, "step_index", 1) or 0),
            "action_key": str(_row_get(row, "action_key", 2) or ""),
            "state": str(_row_get(row, "state", 3) or ""),
            "reason": str(_row_get(row, "reason", 4) or ""),
            "result": _json_load(_row_get(row, "result_json", 5), {}),
            "updated_at": updated,
            "updated_label": format_ts(updated),
        })
    executions: list[dict[str, Any]] = []
    for occurrence in sorted(groups, reverse=True):
        steps = sorted(groups[occurrence],
                       key=lambda item: item["step_index"])
        executions.append({
            "occurrence": occurrence,
            "steps": steps,
            "failed": any(step["state"] == md.STEP_FAILED for step in steps),
            "running": any(step["state"] == md.STEP_RUNNING for step in steps),
        })
    return tuple(executions)


def _payment_facts(order_row: Any, ledger_rows: list[Any]) -> tuple[
        dict[str, Any], dict[str, Any]]:
    """Payment and refund facts from the existing order/ledger rows."""
    if order_row is None:
        return {}, {}
    ledger: list[dict[str, Any]] = []
    paid_amount = 0
    refund_amount = 0
    refund_state = ""
    for row in ledger_rows:
        kind = str(_row_get(row, "kind", 0) or "")
        amount = int(_row_get(row, "amount_xtr", 2) or 0)
        state = str(_row_get(row, "refund_state", 3) or "")
        at = _int_ts(_row_get(row, "created_at", 5))
        ledger.append({
            "kind": kind,
            "amount_xtr": amount,
            "refund_state": state,
            "requires_refund": bool(_row_get(row, "requires_refund", 4)),
            "created_at": at,
            "created_label": format_ts(at),
        })
        if kind == "payment_credit":
            paid_amount += amount
        if "refund" in kind:
            refund_amount += amount
            refund_state = refund_state or state
    payment = {
        "available": True,
        "order_status": str(_row_get(order_row, "status", 3) or ""),
        "financial_state": str(_row_get(order_row, "financial_state", 4) or ""),
        "amount_xtr": paid_amount,
        "charge_id": str(_row_get(order_row, "payment_charge_id", 5) or ""),
        "entered_at": _int_ts(_row_get(order_row, "created_at", 7)),
        "entered_label": format_ts(_int_ts(_row_get(order_row, "created_at", 7))),
        "ledger": ledger,
    }
    refund_record = _json_load(_row_get(order_row, "refund_json", 6), {})
    refund = {
        "state": refund_state,
        "amount_xtr": refund_amount,
        "record": refund_record if isinstance(refund_record, Mapping) else {},
    }
    return payment, refund


def _vote_facts(vote_row: Any) -> dict[str, Any] | None:
    if vote_row is None:
        return None
    closes_at = _int_ts(_row_get(vote_row, "closes_at", 16))
    return {
        "vote_id": str(_row_get(vote_row, "vote_id", 0) or ""),
        "kind": str(_row_get(vote_row, "kind", 1) or ""),
        "state": str(_row_get(vote_row, "state", 8) or ""),
        "question": str(_row_get(vote_row, "question", 10) or ""),
        "description": str(_row_get(vote_row, "description", 11) or ""),
        "proposal": str(_row_get(vote_row, "proposal_text", 12) or ""),
        "closes_at": closes_at,
        "closes_label": format_ts(closes_at),
        "rules": _json_load(_row_get(vote_row, "policy_json", 28), {}),
        "result": _json_load(_row_get(vote_row, "result_json", 19), {}),
        "baseline": _json_load(_row_get(vote_row, "baseline_json", 22), {}),
    }


async def _with_evidence(db: Any, entry: ObligationEntry) -> ObligationEntry:
    """Attach plan/execution/audit/order/vote evidence from the same DB."""
    if db is None or not entry.directive_id:
        return entry
    directive_id = entry.directive_id
    step_rows = await _fetch_rows(
        db,
        "SELECT occurrence, step_index, action_key, state, reason, "
        "result_json, updated_at FROM action_directive_steps "
        "WHERE directive_id=? ORDER BY occurrence DESC, step_index ASC",
        (directive_id,))
    event_rows = await _fetch_rows(
        db,
        "SELECT event_key, chat_id, user_id, message_id, state, created_at "
        "FROM action_directive_events WHERE directive_id=? "
        "ORDER BY created_at DESC",
        (directive_id,))
    audit_rows = await _fetch_rows(
        db,
        "SELECT action, state, reason, actor_user_id, actor_source, created_at "
        "FROM action_directive_audit WHERE directive_id=? "
        "ORDER BY audit_id DESC",
        (directive_id,))
    events = tuple({
        "event_key": str(_row_get(row, "event_key", 0) or ""),
        "chat_id": _int_ts(_row_get(row, "chat_id", 1)),
        "user_id": _int_ts(_row_get(row, "user_id", 2)),
        "message_id": _int_ts(_row_get(row, "message_id", 3)),
        "state": str(_row_get(row, "state", 4) or ""),
        "created_at": _int_ts(_row_get(row, "created_at", 5)),
        "created_label": format_ts(_int_ts(_row_get(row, "created_at", 5))),
    } for row in event_rows)
    interventions = tuple({
        "action": str(_row_get(row, "action", 0) or ""),
        "state": str(_row_get(row, "state", 1) or ""),
        "reason": str(_row_get(row, "reason", 2) or ""),
        "actor_user_id": _int_ts(_row_get(row, "actor_user_id", 3)),
        "actor_source": str(_row_get(row, "actor_source", 4) or ""),
        "created_at": _int_ts(_row_get(row, "created_at", 5)),
        "created_label": format_ts(_int_ts(_row_get(row, "created_at", 5))),
    } for row in audit_rows)
    payment: dict[str, Any] = {}
    refund: dict[str, Any] = {}
    vote: dict[str, Any] | None = None
    if entry.order_id:
        order_rows = await _fetch_rows(
            db,
            "SELECT order_id, product_key, buyer_user_id, status, "
            "financial_state, payment_charge_id, refund_json, created_at "
            "FROM shop_orders WHERE order_id=?",
            (entry.order_id,))
        ledger_rows = await _fetch_rows(
            db,
            "SELECT kind, order_id, amount_xtr, refund_state, requires_refund, "
            "created_at FROM shop_ledger WHERE order_id=? "
            "ORDER BY created_at ASC",
            (entry.order_id,))
        payment, refund = _payment_facts(
            order_rows[0] if order_rows else None, ledger_rows)
        vote_rows = await _fetch_rows(
            db,
            "SELECT * FROM shop_votes WHERE order_id=? "
            "ORDER BY created_at DESC",
            (entry.order_id,))
        vote = _vote_facts(vote_rows[0]) if vote_rows else None
    return dataclasses.replace(
        entry,
        executions=_execution_groups(step_rows),
        events=events,
        interventions=interventions,
        payment=payment,
        refund=refund,
        vote=vote,
    )


async def _rule_obligation_entries(db, *, chat_id: int | None,
                                  owner_user_id: int | None) -> list[ObligationEntry]:
    rows = await _fetch_rows(
        db,
        "SELECT r.*, v.buyer_user_id AS owner_user_id FROM "
        "shop_moderation_rules r LEFT JOIN shop_votes v ON v.vote_id=r.vote_id "
        "WHERE r.state='active' ORDER BY r.activated_at DESC", ())
    out: list[ObligationEntry] = []
    for row in rows:
        cid = _int_ts(_row_get(row, "chat_id", 0))
        if chat_id is not None and cid != int(chat_id):
            continue
        owner = _int_ts(_row_get(row, "owner_user_id", 16))
        if owner_user_id is not None and owner != int(owner_user_id):
            continue
        rule_id = str(_row_get(row, "rule_id", 1) or "")
        target = _int_ts(_row_get(row, "target_user_id", 2))
        cadence = int(_row_get(row, "cadence", 3) or 1)
        expires = _int_ts(_row_get(row, "expires_at", 4)) or 0
        media = str(_row_get(row, "match_media", 5) or "")
        seen = int(_row_get(row, "seen_count", 6) or 0)
        matched = int(_row_get(row, "matched_count", 7) or 0)
        activated = _int_ts(_row_get(row, "activated_at", 8)) or 0
        end_ts = None if expires <= 0 else expires
        out.append(ObligationEntry(
            directive_id=f"rule:{rule_id}",
            obligation_id=f"rule:{rule_id}",
            source_kind=md.SOURCE_SHOP_ORDER,
            kind_label="Правило удаления сообщений",
            owner_user_id=owner,
            chat_id=cid,
            scope_key=grants.scope_key_for(cid) if cid is not None else "",
            state=md.STATE_ACTIVE,
            state_label=state_label(SimpleNamespace(state=md.STATE_ACTIVE)),
            generation=1,
            target_label=f"участник {target}" if target else "—",
            description=(f"Удалять {'каждое ' + str(cadence) + '-е ' if cadence > 1 else ''}"
                         f"новое сообщение" + (f" · {media}" if media else "")),
            created_ts=activated, created_label=format_ts(activated),
            end_ts=end_ts,
            end_label=INDEFINITE_LABEL if end_ts is None else format_ts(end_ts),
            indefinite=end_ts is None,
            next_run_ts=None, next_run_label="",
            recurrence_label="по событию",
            run_count=seen,
            cancellable=True, can_pause=True, can_resume=False,
            live=True, order_id=str(_row_get(row, "order_id", 9) or ""),
            grant_id=str(_row_get(row, "grant_id", 10) or ""),
            targets={"target_user_id": target, "rule_id": rule_id,
                     "seen_count": seen, "matched_count": matched,
                     "match_media": media},
            updated_ts=activated, updated_label=format_ts(activated),
            checked_at=int(datetime.now(tz=timezone.utc).timestamp()),
        ))
    return out


async def _rule_row(db, rule_id: str, *, owner_user_id=None, chat_id=None):
    rows = await _fetch_rows(
        db,
        "SELECT r.*, v.buyer_user_id AS owner_user_id FROM "
        "shop_moderation_rules r LEFT JOIN shop_votes v ON v.vote_id=r.vote_id "
        "WHERE r.rule_id=?", (str(rule_id),))
    if not rows:
        return None
    row = rows[0]
    owner = _int_ts(_row_get(row, "owner_user_id", 16))
    cid = _int_ts(_row_get(row, "chat_id", 0))
    if owner_user_id is not None and owner != int(owner_user_id):
        return None
    if chat_id is not None and cid != int(chat_id):
        return None
    return row


async def _rule_transition(db, rule_id: str, *, expected: str,
                           target: str, reason: str = "") -> bool:
    writer = getattr(db, "write_transaction", None)
    async def op(conn):
        cursor = await conn.execute(
            "UPDATE shop_moderation_rules SET state=?, failure_reason=? "
            "WHERE rule_id=? AND state=?",
            (str(target), str(reason)[:200], str(rule_id), str(expected)))
        return int(cursor.rowcount or 0) > 0
    try:
        if callable(writer):
            return bool(await writer(op, op_name="rule_admin_transition"))
        conn = _conn_of(db)
        if conn is None:
            return False
        return bool(await op(conn))
    except Exception:
        return False


async def list_obligations(db, *, chat_id: int | None,
                           owner_user_id: int | None = None,
                           include_global: bool = False,
                           include_details: bool = False,
                           include_recent: bool = False,
                           recent_since: int | None = None,
                           now: int | None = None
                           ) -> tuple[list[ObligationEntry], str]:
    """Live obligations for one chat, newest first, with an honest note.

    ``owner_user_id`` is the server-side scope for the Telegram viewer; the web
    admin passes ``None`` (it has already passed the global-admin ACL) and sees
    every owner in the selected chat.  The query itself is unbounded; pagination
    is a transport concern, never a data cap.
    """
    if db is None:
        return [], ("Хранилище поручений не подключено.")
    try:
        rows = await md.list_live_for_chat(
            db, chat_id=chat_id, owner_user_id=owner_user_id,
            include_global=include_global)
    except grants.ControlDatabaseUnavailable:      # pragma: no cover - defensive
        return [], "Хранилище поручений не подключено."
    except Exception:      # noqa: BLE001 — honest unknown, never a fake empty
        return [], "Не удалось прочитать активные поручения."
    all_rows = list(rows)
    if include_recent:
        moment = int(now) if now is not None else int(
            datetime.now(tz=timezone.utc).timestamp())
        since = int(recent_since) if recent_since is not None \
            else moment - RECENT_WINDOW_SECONDS
        try:
            terminal = await md.list_terminal_for_chat(
                db, chat_id=chat_id, since=since,
                owner_user_id=owner_user_id,
                include_global=include_global)
        except Exception:      # noqa: BLE001 — live rows stay authoritative
            terminal = []
        seen = {str(getattr(row, "directive_id", "") or "")
                for row in all_rows}
        for row in terminal:
            directive_id = str(getattr(row, "directive_id", "") or "")
            if directive_id and directive_id not in seen:
                all_rows.append(row)
                seen.add(directive_id)
    entries: list[ObligationEntry] = []
    for row in all_rows:
        entry = entry_from_directive(row)
        if include_details:
            try:
                entry = await _with_evidence(db, entry)
            except Exception:      # noqa: BLE001 — card without evidence
                pass
        entries.append(entry)
    try:
        entries.extend(await _rule_obligation_entries(
            db, chat_id=chat_id, owner_user_id=owner_user_id))
    except Exception:
        pass
    return entries, ""


async def load_owned(db, directive_id: str, *, owner_user_id: int | None = None,
                     chat_id: int | None = None):
    """Re-read one directive and enforce owner/chat scope server-side."""
    if db is None:
        return None
    try:
        directive = await md.get_directive(db, directive_id)
    except Exception:      # noqa: BLE001 — unknown row is not cancellable
        return None
    if directive is None:
        return None
    if owner_user_id is not None \
            and _int_ts(getattr(directive, "owner_user_id", None)) \
            != int(owner_user_id):
        return None
    if chat_id is not None:
        scope = str(getattr(directive, "scope_key", "") or "")
        expected = grants.scope_key_for(chat_id)
        if scope not in (expected, grants.SCOPE_GLOBAL):
            return None
    return directive


@dataclasses.dataclass(frozen=True)
class ObligationActionResult:
    ok: bool
    reason: str
    directive: Any = None

    @property
    def state(self) -> str:
        return str(getattr(self.directive, "state", "") or "")


#: Stable machine reasons shared by the Telegram and web surfaces.
REASON_CANCELLED = "cancelled"
REASON_ALREADY_CANCELLED = "already_cancelled"
REASON_COMPLETED = "completed"
REASON_EXPIRED = "expired"
REASON_NOT_FOUND = "not_found"
REASON_STALE = "stale"
REASON_UNAVAILABLE = "unavailable"
REASON_ALREADY_PAUSED = "already_paused"
REASON_ALREADY_ACTIVE = "already_active"
REASON_STOPPED_SCOPE = "scope_stopped"


def _terminal_reason(previous_state: str) -> str:
    if previous_state == md.STATE_CANCELLED:
        return REASON_ALREADY_CANCELLED
    if previous_state == md.STATE_COMPLETED:
        return REASON_COMPLETED
    return REASON_EXPIRED


async def cancel_obligation(db, *, directive_id: str, actor_user_id: int,
                            actor_source: str,
                            expected_generation: int | None = None,
                            owner_user_id: int | None = None,
                            chat_id: int | None = None,
                            now: int | None = None
                            ) -> ObligationActionResult:
    """Cancel one obligation through the approved cancel path.

    The sequence mirrors ``free_tasks._cancel_free_plan``: a generation CAS, a
    single retry after a concurrent move while the row is still live, and the
    existing shop-order finalizer for an order-backed directive.  A repeat of
    the same request after success is an idempotent "already cancelled", never
    an error.
    """
    if str(directive_id).startswith("rule:"):
        rule_id = str(directive_id).split(":", 1)[1]
        row = await _rule_row(db, rule_id, owner_user_id=owner_user_id,
                              chat_id=chat_id)
        if row is None:
            return ObligationActionResult(False, REASON_NOT_FOUND)
        state = str(_row_get(row, "state", 11) or "")
        if state != "active":
            return ObligationActionResult(False, REASON_ALREADY_CANCELLED)
        ok = await _rule_transition(
            db, rule_id, expected="active", target="cancelled",
            reason=str(actor_source or "admin_stop"))
        synthetic = SimpleNamespace(
            directive_id=directive_id, state="cancelled",
            owner_user_id=_int_ts(_row_get(row, "owner_user_id", 16)),
            chat_id=_int_ts(_row_get(row, "chat_id", 0)),
            scope_key=grants.scope_key_for(
                _int_ts(_row_get(row, "chat_id", 0)) or 0))
        return ObligationActionResult(ok, "" if ok else REASON_STALE,
                                      directive=synthetic if ok else None)
    directive = await load_owned(
        db, directive_id, owner_user_id=owner_user_id, chat_id=chat_id)
    if directive is None:
        return ObligationActionResult(False, REASON_NOT_FOUND)
    state = str(getattr(directive, "state", "") or "")
    if state == md.STATE_CANCELLED:
        return ObligationActionResult(True, REASON_ALREADY_CANCELLED, directive)
    if state not in md.LIVE_STATES:
        return ObligationActionResult(False, _terminal_reason(state), directive)
    generation = int(expected_generation) if expected_generation is not None \
        else int(getattr(directive, "generation", 0) or 0)
    result = await md.cancel_directive(
        db, directive.directive_id, expected_generation=generation,
        actor_user_id=int(actor_user_id), actor_source=actor_source,
        reason="user_cancelled", now=now)
    if result.ok and result.directive is not None \
            and result.directive.state == md.STATE_CANCELLED:
        if result.reason_code == md.REASON_DIRECTIVE_ALREADY_TARGET:
            return ObligationActionResult(
                True, REASON_ALREADY_CANCELLED, result.directive)
        await _finalize_cancelled_order(result.directive,
                                        actor_user_id=actor_user_id,
                                        now=now)
        await _resume_deferred_continuations(
            db, directive_id=str(result.directive.directive_id), now=now)
        return ObligationActionResult(True, REASON_CANCELLED, result.directive)
    # A concurrent tick/claim/cancel moved the generation: retry once while the
    # row is still live, otherwise report the actual terminal state.
    current = await load_owned(
        db, directive.directive_id, owner_user_id=owner_user_id,
        chat_id=chat_id)
    if current is not None and str(current.state) in md.LIVE_STATES:
        retry = await md.cancel_directive(
            db, current.directive_id,
            expected_generation=int(current.generation),
            actor_user_id=int(actor_user_id), actor_source=actor_source,
            reason="user_cancelled", now=now)
        if retry.ok and retry.directive is not None \
                and retry.directive.state == md.STATE_CANCELLED:
            if retry.reason_code == md.REASON_DIRECTIVE_ALREADY_TARGET:
                return ObligationActionResult(
                    True, REASON_ALREADY_CANCELLED, retry.directive)
            await _finalize_cancelled_order(retry.directive,
                                            actor_user_id=actor_user_id,
                                            now=now)
            await _resume_deferred_continuations(
                db, directive_id=str(retry.directive.directive_id), now=now)
            return ObligationActionResult(True, REASON_CANCELLED,
                                          retry.directive)
        current = await load_owned(
            db, directive.directive_id, owner_user_id=owner_user_id,
            chat_id=chat_id)
    if current is None:
        return ObligationActionResult(False, REASON_NOT_FOUND)
    current_state = str(getattr(current, "state", "") or "")
    if current_state == md.STATE_CANCELLED:
        return ObligationActionResult(True, REASON_ALREADY_CANCELLED, current)
    if current_state not in md.LIVE_STATES:
        return ObligationActionResult(False, _terminal_reason(current_state),
                                      current)
    if str(getattr(result, "reason_code", "")
           or "") == md.REASON_DIRECTIVE_STORE_UNAVAILABLE:
        return ObligationActionResult(False, REASON_UNAVAILABLE, current)
    return ObligationActionResult(False, REASON_STALE, current)


async def _resume_deferred_continuations(
        db, *, directive_id: str = "", now: int | None = None) -> None:
    """React to terminal directive cancellation through the lifecycle seam."""
    try:
        from services.shop_vote_lifecycle import (
            resume_deferred_moderation_continuations,
        )
        await resume_deferred_moderation_continuations(
            db, directive_id=directive_id, now=now)
    except Exception:      # noqa: BLE001 — directive is already stopped
        logger.warning("[obligations] deferred continuation resume failed | "
                       "directive=%s", directive_id, exc_info=True)


async def _finalize_cancelled_order(directive, *, actor_user_id: int,
                                    now: int | None) -> None:
    """Reuse the approved shop-order cleanup after the directive CAS.

    The helper resolves the same panel service and is a no-op when the
    directive is not order-backed or the service is absent; the directive is
    already durably stopped either way.
    """
    if str(getattr(directive, "source_kind", "") or "") != md.SOURCE_SHOP_ORDER:
        return
    if not str(getattr(directive, "order_id", "") or ""):
        return
    try:
        from services import free_tasks as _free
    except Exception:      # pragma: no cover - import cycle guard
        return
    try:
        await _free._finalize_shop_order_cancel(
            directive, owner=int(actor_user_id),
            now=int(now) if now is not None else int(
                datetime.now(tz=timezone.utc).timestamp()))
    except Exception:      # noqa: BLE001 — directive is already stopped
        pass


async def pause_obligation(db, *, directive_id: str, actor_user_id: int,
                           actor_source: str,
                           expected_generation: int | None = None,
                           owner_user_id: int | None = None,
                           chat_id: int | None = None,
                           now: int | None = None
                           ) -> ObligationActionResult:
    return await _transition_action(
        db, directive_id=directive_id, actor_user_id=actor_user_id,
        actor_source=actor_source, expected_generation=expected_generation,
        owner_user_id=owner_user_id, chat_id=chat_id, now=now,
        transition=md.pause_directive, already=REASON_ALREADY_PAUSED,
        target_state=md.STATE_PAUSED)


async def resume_obligation(db, *, directive_id: str, actor_user_id: int,
                            actor_source: str,
                            expected_generation: int | None = None,
                            owner_user_id: int | None = None,
                            chat_id: int | None = None,
                            now: int | None = None
                            ) -> ObligationActionResult:
    return await _transition_action(
        db, directive_id=directive_id, actor_user_id=actor_user_id,
        actor_source=actor_source, expected_generation=expected_generation,
        owner_user_id=owner_user_id, chat_id=chat_id, now=now,
        transition=md.resume_directive, already=REASON_ALREADY_ACTIVE,
        target_state=md.STATE_ACTIVE)


async def _transition_action(db, *, directive_id, actor_user_id,
                             actor_source, expected_generation, owner_user_id,
                             chat_id, now, transition, already,
                             target_state) -> ObligationActionResult:
    if str(directive_id).startswith("rule:"):
        rule_id = str(directive_id).split(":", 1)[1]
        row = await _rule_row(db, rule_id, owner_user_id=owner_user_id,
                              chat_id=chat_id)
        if row is None:
            return ObligationActionResult(False, REASON_NOT_FOUND)
        ok = await _rule_transition(
            db, rule_id, expected='active', target='paused',
            reason=str(actor_source or "admin_paused"))
        synthetic = SimpleNamespace(
            directive_id=directive_id, state='paused',
            owner_user_id=_int_ts(_row_get(row, "owner_user_id", 16)),
            chat_id=_int_ts(_row_get(row, "chat_id", 0)),
            scope_key=grants.scope_key_for(
                _int_ts(_row_get(row, "chat_id", 0)) or 0))
        return ObligationActionResult(ok, "" if ok else REASON_STALE,
                                      directive=synthetic if ok else None)
    if str(directive_id).startswith("rule:"):
        rule_id = str(directive_id).split(":", 1)[1]
        row = await _rule_row(db, rule_id, owner_user_id=owner_user_id,
                              chat_id=chat_id)
        if row is None:
            return ObligationActionResult(False, REASON_NOT_FOUND)
        ok = await _rule_transition(
            db, rule_id, expected='paused', target='active',
            reason=str(actor_source or "admin_active"))
        synthetic = SimpleNamespace(
            directive_id=directive_id, state='active',
            owner_user_id=_int_ts(_row_get(row, "owner_user_id", 16)),
            chat_id=_int_ts(_row_get(row, "chat_id", 0)),
            scope_key=grants.scope_key_for(
                _int_ts(_row_get(row, "chat_id", 0)) or 0))
        return ObligationActionResult(ok, "" if ok else REASON_STALE,
                                      directive=synthetic if ok else None)
    directive = await load_owned(
        db, directive_id, owner_user_id=owner_user_id, chat_id=chat_id)
    if directive is None:
        return ObligationActionResult(False, REASON_NOT_FOUND)
    state = str(getattr(directive, "state", "") or "")
    if state == target_state:
        return ObligationActionResult(True, already, directive)
    if state not in md.LIVE_STATES:
        return ObligationActionResult(False, _terminal_reason(state), directive)
    generation = int(expected_generation) if expected_generation is not None \
        else int(getattr(directive, "generation", 0) or 0)
    result = await transition(
        db, directive.directive_id, expected_generation=generation,
        actor_user_id=int(actor_user_id), actor_source=actor_source,
        now=now)
    if result.ok and result.directive is not None:
        if result.reason_code == md.REASON_DIRECTIVE_ALREADY_TARGET:
            return ObligationActionResult(True, already, result.directive)
        return ObligationActionResult(True, target_state, result.directive)
    current = await load_owned(
        db, directive.directive_id, owner_user_id=owner_user_id,
        chat_id=chat_id)
    if current is None:
        return ObligationActionResult(False, REASON_NOT_FOUND)
    current_state = str(getattr(current, "state", "") or "")
    if current_state == target_state:
        return ObligationActionResult(True, already, current)
    if current_state not in md.LIVE_STATES:
        return ObligationActionResult(False, _terminal_reason(current_state),
                                      current)
    code = str(getattr(result, "reason_code", "") or "")
    if code == md.REASON_DIRECTIVE_SCOPE_STOPPED:
        return ObligationActionResult(False, REASON_STOPPED_SCOPE, current)
    if code == md.REASON_DIRECTIVE_STORE_UNAVAILABLE:
        return ObligationActionResult(False, REASON_UNAVAILABLE, current)
    return ObligationActionResult(False, REASON_STALE, current)


__all__ = [
    "INDEFINITE_LABEL",
    "NO_TARGET_LABEL",
    "RECENT_WINDOW_SECONDS",
    "ObligationActionResult",
    "ObligationEntry",
    "REASON_ALREADY_ACTIVE",
    "REASON_ALREADY_CANCELLED",
    "REASON_ALREADY_PAUSED",
    "REASON_CANCELLED",
    "REASON_COMPLETED",
    "REASON_EXPIRED",
    "REASON_NOT_FOUND",
    "REASON_STALE",
    "REASON_STOPPED_SCOPE",
    "REASON_UNAVAILABLE",
    "SOURCE_LABELS",
    "STATE_LABELS",
    "TRIGGER_LABELS",
    "cancel_obligation",
    "entry_from_directive",
    "format_ts",
    "human_duration",
    "list_obligations",
    "load_owned",
    "pause_obligation",
    "recurrence_label", "parameter_title", "parameter_target_label",
    "value_state_word", "duration_words", "condition_label",
    "resume_obligation",
    "source_label",
    "state_label",
    "target_label",
]
