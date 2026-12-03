"""EPIC-LIVING-PERSONALITY §6 — free-text → durable directive plan compiler.

A purchased task can carry only the user's natural language.  This module
turns that text into the typed plan the reviewed directive engine already
accepts.  It is deliberately *not* a second executor, scheduler or scenario
table:

* the plan schema, trigger kinds and step kinds are exactly the v54
  ``services.managed_directives`` contract; validation goes through the same
  private validators the engine uses, so a plan accepted here is accepted by
  ``create_directive`` (single source of truth, no duplicated grammar);
* the model call is the existing ``LLMClient`` with the existing tool
  catalogue (``services.tool_schemas``); only tool names that are actually
  announced for the chat can appear in a plan;
* no phrase matching, keyword tables or canned task examples exist here.  The
  only inputs are the user's text, the current time/chat and the tool
  contract.  A model failure or an unplannable request fails honestly with
  ``None`` (the caller reports ``task_compiler_failed`` / ``task_plan_required``
  before any side effect);
* the plan is data.  It never selects a grant, chat scope, price or payment
  path; ``managed_directives.create_directive`` still validates the grant,
  chat ownership, bounds and emergency stop at materialization time.

Execution stays in ``DirectiveRunner`` (at/interval/event triggers, multi-step
tool/delivery steps, cancellation, grant revocation, emergency stop).  This
module only supplies the plan.
"""
from __future__ import annotations

import json
import logging
import zoneinfo
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Iterable, Mapping

from services import managed_directives
from services import schedule_calendar

logger = logging.getLogger(__name__)

#: Reason returned when the model/tool catalogue cannot produce a valid plan.
COMPILER_UNAVAILABLE = "task_compiler_unavailable"

#: Only these keys are copied from a model plan into directive targets.  A
#: model can never widen the chat scope or select a grant/payment field.
_TARGET_KEYS = ("addressed_user_id", "reply_to_message_id", "user_id")
_PREVIEW_KEYS = ("what", "who", "when", "end")

SHOP_TASK_PLAN_SYSTEM_PROMPT = """Ты — планировщик поручений, купленных в магазине Adminbot.
Преобразуй текст поручения пользователя в ОДИН JSON-план для уже существующего
исполнителя директив. Не выполняй поручение и не пиши пояснений — только JSON.

Формат ответа:
{{
  "steps": [
    {{"action": "tool", "tool": "<имя инструмента>", "arguments": {{...}}}},
    {{"action": "deliver", "text": "<что написать в чат>", "reply_to": <id, необязательно>}},
    {{"action": "behavior", "mode": "set", "text": "<характер>", "expires_at": <unix-время>, "target_user_id": <id, необязательно>}},
    {{"action": "behavior", "mode": "clear"}},
    {{"action": "loop", "goal": "<чего добиться>", "tools": ["<имя инструмента>"]}}
  ],
  "trigger": {{"kind": "at", "at": <unix-время>}}
             | {{"kind": "interval", "every": <секунды>, "until": <unix-время>,
                 "weekdays": [0..6], "misfire": "run_late|merge|skip|catch_up"}}
             | {{"kind": "calendar", "freq": "daily|weekly|monthly|yearly",
                 "tz": "<IANA-зона чата из контекста>", "at": "HH:MM",
                 "weekday": <0..6, для weekly>, "monthday": <1..31, для monthly>,
                 "anchor_date": "YYYY-MM-DD", "until": <unix-время>,
                 "misfire": "run_late|merge|skip|catch_up"}}
             | {{"kind": "event", "event": "<вид события>"}},
  "limits": {{"max_runs": <целое>}},
  "starts_at": <unix-время, необязательно>,
  "expires_at": <unix-время, необязательно>,
  "targets": {{"addressed_user_id": <telegram user id, необязательно>,
               "reply_to_message_id": <id, необязательно>}},
  "preview": {{"what": "<что будет сделано>", "who": "<для кого/кого касается>",
               "when": "<когда>", "end": "<когда прекратится>"}}
}}

Правила:
1. Используй ТОЛЬКО инструменты из списка ниже; имя вне списка запрещено.
2. action: "tool" — один вызов инструмента; "deliver" — готовый текст в чат;
   "behavior" — временная смена характера; "loop" — исследование с инструментами
   до финального ответа (сам доставляет текст один раз).
   Явное требование «каждый пункт/факт отдельным сообщением» выражай
   структурно: "deliver" с массивом text (по одному элементу на сообщение)
   либо "loop" с "separate": true (финальный текст делится по пустым строкам).
   Не склеивай несколько отдельных сообщений в один текст.
3. trigger.kind ровно из: at, interval, calendar, event.
   • at: один запуск в at.
   • interval: обязательны every и until (или max_runs). weekdays — необязательный
     список локальных дней недели (0=понедельник … 6=воскресенье) для «по будням»;
     вместе с weekdays указывай tz — зону чата из контекста.
   • calendar: календарное расписание по локальным настенным часам.
     daily — каждый день в at; weekly — weekday+at; monthly — monthday+at
     (день сверх длины месяца подтягивается к последнему дню); yearly — месяц и
     день берутся из anchor_date, время из at. anchor_date — локальная дата
     первого возможного запуска. tz — ТОЛЬКО зона чата из контекста. Нужен until
     (или expires_at/max_runs).
   • event: обязательны event и граница (expires_at или max_runs).
     event — один вид из: message, photo, video, animation, voice,
     video_note, document, sticker.
     Дополнительные условия события (все необязательные): user_id, chat_id,
     message_id, reply_to_bot (true/false), has_media (true/false),
     media_kind ("photo"/"video"/"animation"/"voice"/"video_note"/
     "document"/"sticker"), text_contains (подстрока), every_n
     (каждое N-е подходящее событие).
4. Любой периодический или событийный план обязан быть ограничен: expires_at,
   until или limits.max_runs. behavior.set обязан иметь expires_at.
   behavior.target_user_id задавай, когда стиль адресован одному участнику;
   без него стиль действует на весь чат. Для адресного стиля укажи
   targets.addressed_user_id и target_user_id: {{"$ref": "targets.addressed_user_id"}}.
5. Время — unix-секунды UTC, настенное время calendar — в зоне чата.
   Не ставь момент в прошлом. Текущее время/дату НЕ ищи веб-поиском и не бери
   из внешних источников: для «пришли текущее время» используй deliver с
   {{"$ref": "clock.local"}} (настенное время чата) или
   {{"$ref": "clock.utc"}}. Часовой пояс всегда зона чата из контекста; не
   подставляй свой пояс.
6. misfire — что делать, если бот был недоступен и слот пропущен:
   run_late — один запуск после восстановления (важный разовый результат);
   merge — один запуск с числом пропусков (лента курсов/погоды);
   skip — не запускать пропущенный слот (будильник, оповещение);
   catch_up — обработать каждый пропущенный слот по одному. Если не указано,
   для at используется run_late, для interval — merge, для calendar — skip.
7. targets.addressed_user_id — только если поручение адресовано конкретному
   участнику; chat_id, grant, оплату и scope не указывай.
8. Для курсов, погоды, новостей, цен и поиска на каждом запуске получай
   свежие данные инструментом или loop; не вставляй однажды полученное
   значение в deliver. Если источник недоступен — честно сообщи об ошибке,
   не выдумывай значение.
9. preview заполняй по-русски кратко, без выдуманных условий.
10. Если поручение нельзя выразить этим планом — верни {{"refuse": "<причина>"}}.

Ссылки на значение ($ref, только целым значением, без склейки строк):
{{"$ref": "<источник>"}}. Разрешённые источники:
- event.chat_id | event.user_id | event.message_id (только event-триггер);
- directive.id | directive.chat_id | directive.order_id | directive.expires_at;
- targets.reply_to_message_id | targets.addressed_user_id;
- clock.local | clock.utc (серверное время запуска: время чата / UTC);
- steps.<номер>.message_id | steps.<номер>.text | steps.<номер>.tool |
  steps.<номер>.ok (только предыдущий шаг и только то, что он реально даёт:
  deliver/loop — message_id, text; tool — message_id, tool; поведение — ok).
Неизвестный источник, ссылка вперёд и чужой чат запрещены. Не встраивай $ref в
строку и не используй JSONPath.

Доступные инструменты (имя: параметры):
{tools}
"""


def tool_catalog(schemas: Iterable[Mapping] | None) -> dict[str, tuple[str, ...]]:
    """``{tool_name: (declared argument names, ...)}`` from existing schemas."""
    catalog: dict[str, tuple[str, ...]] = {}
    for entry in schemas or ():
        if not isinstance(entry, Mapping):
            continue
        function = entry.get("function")
        if not isinstance(function, Mapping):
            continue
        name = str(function.get("name") or "").strip()
        if not name:
            continue
        params = function.get("parameters")
        properties = params.get("properties") if isinstance(
            params, Mapping) else None
        keys = tuple(sorted(str(key) for key in (properties or {})
                            if isinstance(properties, Mapping)))
        catalog[name] = keys
    return catalog


def _catalog_text(catalog: Mapping[str, tuple[str, ...]]) -> str:
    if not catalog:
        return "(нет доступных инструментов — используй только deliver)"
    return "\n".join(
        f"- {name}: {', '.join(keys) if keys else 'без параметров'}"
        for name, keys in sorted(catalog.items()))


def _to_epoch(value: Any) -> int | None:
    """Unix seconds from int/float/datetime/ISO text; ``None`` if unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(moment.timestamp())
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            pass
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    return None


def _extract_json(raw: Any) -> Mapping | None:
    """First JSON object in a model answer (fences/prose tolerated)."""
    if isinstance(raw, Mapping):
        return dict(raw)
    text = str(raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _clean_targets(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        return {}
    targets: dict[str, Any] = {}
    for key in _TARGET_KEYS:
        value = raw.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number == 0:
            continue
        targets[key] = number
    return targets


def _clean_preview(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        return {}
    preview: dict[str, str] = {}
    for key in _PREVIEW_KEYS:
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            preview[key] = value.strip()[:400]
    return preview


def _plan_expiry(order, expires_at: int | None, now: int) -> int | None:
    """Plan bound when the model did not supply one.

    v0.6 §2.2/§4.1 п.7: the paid term starts at confirmed activation (the
    moment the effect materializes), not at the frozen quote.  The quote term
    is used as the duration only.
    """
    quote = getattr(order, "quote", None)
    if quote is None or not getattr(quote, "duration_seconds", None):
        return expires_at
    if expires_at is not None:
        return expires_at
    try:
        return int(now) + int(quote.duration_seconds)
    except (TypeError, ValueError):
        return expires_at


def parse_plan(raw: Any, *, allowed_tools: Iterable[str] | set[str] | None,
               now: int, default_expires_at: int | None = None,
               timezone: str = ""
               ) -> dict | None:
    """Validate a model plan against the v54 contract.  Never throws.

    ``timezone`` is the *resolved chat zone* supplied by server code. The
    model may never choose a timezone (§8): for a calendar trigger (or an
    interval with ``weekdays``) the trigger's ``tz`` is overwritten with this
    value, and a missing/invalid chat zone refuses the plan instead of
    guessing.
    """
    payload = _extract_json(raw)
    if payload is None:
        return None
    if isinstance(payload.get("plan"), Mapping):
        payload = dict(payload["plan"])
    if payload.get("refuse"):
        return None
    trigger = payload.get("trigger")
    if isinstance(trigger, Mapping):
        kind = str(trigger.get("kind") or "")
        needs_zone = kind == managed_directives.TRIGGER_CALENDAR \
            or (kind == managed_directives.TRIGGER_INTERVAL
                and trigger.get("weekdays") is not None)
        if needs_zone:
            if not schedule_calendar.valid_timezone(timezone):
                logger.info("[shop-task-plan] calendar plan without a chat "
                            "timezone")
                return None
            trigger = dict(trigger)
            if kind == managed_directives.TRIGGER_CALENDAR \
                    and trigger.get("anchor_date") is None \
                    and str(trigger.get("freq") or "") != "yearly":
                # The server knows the chat-local date; the model cannot
                # choose a zone. A missing anchor means "start from today".
                zone = zoneinfo.ZoneInfo(timezone)
                trigger["anchor_date"] = datetime.fromtimestamp(
                    int(now), tz=zone).date().isoformat()
            trigger["tz"] = str(timezone).strip()
        elif kind == managed_directives.TRIGGER_INTERVAL:
            # A plain interval grid is anchored on the server clock; a zone is
            # not used and must never be adopted from model/web-search output
            # (live defect P3: a fabricated ``Asia/Yekaterinburg``).
            trigger = dict(trigger)
            trigger.pop("tz", None)
    allowed = {str(name) for name in (allowed_tools or ()) if str(name)}
    allowed = {name for name in allowed
               if managed_directives.is_safe_loop_tool(name)}
    steps = payload.get("steps")
    limits = payload.get("limits")
    clean_trigger, reason = managed_directives._validate_trigger(trigger)
    if clean_trigger is None:
        logger.info("[shop-task-plan] trigger rejected | reason=%s", reason)
        return None
    clean_steps, reason = managed_directives._validate_steps(
        steps, trigger=clean_trigger)
    if clean_steps is None:
        logger.info("[shop-task-plan] steps rejected | reason=%s", reason)
        return None
    for step in clean_steps:
        if step.get("action") == "tool" \
                and str(step.get("tool")) not in allowed:
            logger.info("[shop-task-plan] tool not announced | tool=%s",
                        step.get("tool"))
            return None
        if step.get("action") == "loop":
            if any(str(name) not in allowed
                   for name in step.get("tools") or ()):
                logger.info("[shop-task-plan] loop tool not announced")
                return None
    clean_limits, reason = managed_directives._validate_limits(limits)
    if clean_limits is None:
        logger.info("[shop-task-plan] limits rejected | reason=%s", reason)
        return None
    expires_at = _to_epoch(payload.get("expires_at"))
    if payload.get("expires_at") is not None and expires_at is None:
        return None
    starts_at = _to_epoch(payload.get("starts_at"))
    if payload.get("starts_at") is not None and starts_at is None:
        return None
    expires_at = _plan_expiry_from_values(
        expires_at, default_expires_at, now)
    if clean_trigger.get("kind") == managed_directives.TRIGGER_AT:
        at = int(clean_trigger["at"])
        if at <= int(now):
            return None
        if expires_at is not None and int(expires_at) <= at:
            # A one-off task bound that ends at/before its only occurrence
            # would expire the directive at the exact instant it becomes due,
            # so it could never run (live defect P2: "через 1-2 минуты" was
            # silently cancelled). Keep a real bound after the occurrence
            # instead of cancelling the accepted order.
            logger.info("[shop-task-plan] at-plan bound collides with due "
                        "time; extending it past the occurrence")
            expires_at = at + int(
                managed_directives.AT_TRIGGER_GRACE_SECONDS)
    if expires_at is not None and expires_at <= int(now):
        return None
    if starts_at is not None and expires_at is not None and starts_at >= expires_at:
        return None
    if not managed_directives._bounded(clean_trigger, clean_limits,
                                       expires_at):
        logger.info("[shop-task-plan] plan is unbounded")
        return None
    if not managed_directives._behavior_has_bound(clean_steps, expires_at):
        logger.info("[shop-task-plan] behavior has no end")
        return None
    # Freeze the misfire policy into the plan (per-plan semantics, §9). The
    # runtime also defaults for older rows that predate the field.
    if clean_trigger.get("kind") in (managed_directives.TRIGGER_INTERVAL,
                                     managed_directives.TRIGGER_CALENDAR):
        clean_trigger.setdefault(
            "misfire",
            schedule_calendar.DEFAULT_MISFIRE[clean_trigger["kind"]])
    return {
        "steps": clean_steps,
        "trigger": clean_trigger,
        "limits": clean_limits,
        "expires_at": expires_at,
        "starts_at": starts_at,
        "targets": _clean_targets(payload.get("targets")),
        "preview": _clean_preview(payload.get("preview")),
    }


def _plan_expiry_from_values(expires_at: int | None,
                             default_expires_at: int | None,
                             now: int) -> int | None:
    if expires_at is not None:
        return expires_at
    if default_expires_at is not None and int(default_expires_at) > int(now):
        return int(default_expires_at)
    return None


async def compile_plan(*, llm, order, text: str, tools: Iterable[Mapping] | None,
                       now: int, timezone: str = "") -> dict | None:
    """One bounded model call → validated plan, or ``None``.

    The caller must treat ``None`` as an honest pre-execution failure.  No
    retries, no hidden fallback scenarios: a second attempt would only fake
    determinism the model does not have.

    ``timezone`` is the resolved chat zone, injected into the prompt as the
    only allowed calendar zone (§8). Without a valid zone a calendar plan is
    refused rather than guessed.
    """
    if llm is None:
        return None
    catalog = tool_catalog(tools)
    safe = set(managed_directives.safe_loop_tool_names(tools))
    catalog = {name: keys for name, keys in catalog.items() if name in safe}
    allowed = set(catalog)
    system = SHOP_TASK_PLAN_SYSTEM_PROMPT.format(
        tools=_catalog_text(catalog))
    local_line = _local_time_line(int(now), timezone)
    user = (
        f"Сейчас (unix): {int(now)}\n"
        f"{local_line}"
        f"Чат: {getattr(order, 'chat_id', None)}\n"
        f"Покупатель: {getattr(order, 'buyer_user_id', None)}\n"
        f"Поручение: {text}"
    )
    try:
        raw = await llm.generate(
            [{"role": "system", "content": system},
             {"role": "user", "content": user}],
            temperature=0,
            chat_id=getattr(order, "chat_id", None),
            module="shop_task",
            step="plan",
        )
    except Exception:      # noqa: BLE001 — compiler failure is honest
        logger.warning("[shop-task-plan] model call failed | order=%s",
                       getattr(order, "order_id", "-"), exc_info=True)
        return None
    default_expires = _plan_expiry(order, None, int(now))
    return parse_plan(raw, allowed_tools=allowed, now=int(now),
                      default_expires_at=default_expires, timezone=timezone)


def _local_time_line(now: int, timezone: str) -> str:
    """Server-supplied chat wall clock (never a model-chosen zone)."""
    if not schedule_calendar.valid_timezone(timezone):
        return "Локальное время чата: неизвестно; календарные планы запрещены.\n"
    zone = zoneinfo.ZoneInfo(timezone)
    local = datetime.fromtimestamp(int(now), tz=zone)
    return (f"Локальное время чата: {local:%Y-%m-%d %H:%M} ({timezone}), "
            f"день недели {local.weekday()} (0=понедельник).\n")


Compiler = Callable[..., Awaitable[Mapping | None]]


def build_llm_compiler(llm, *, tools_provider=None) -> Compiler:
    """Compiler for ``TaskEffect`` backed by the existing LLM/tool runtime.

    ``tools_provider(chat_id)`` returns the same tool schemas the direct-chat
    runtime announces for that chat; when it is absent the plan is refused
    rather than guessed.
    """

    async def _compile(*, order, text: str) -> Mapping | None:
        now = int(datetime.now(timezone.utc).timestamp())
        tools = None
        if tools_provider is not None:
            try:
                tools = await tools_provider(getattr(order, "chat_id", None))
            except Exception:      # noqa: BLE001 — no catalogue, no plan
                logger.warning("[shop-task-plan] tool catalogue failed | "
                               "order=%s", getattr(order, "order_id", "-"),
                               exc_info=True)
                return None
        chat_id = getattr(order, "chat_id", None)
        chat_zone = ""
        try:
            from services import chat_clock
            if chat_id is not None:
                chat_zone, _source, _cv = await chat_clock.resolve_chat_timezone(
                    chat_id)
        except Exception:      # noqa: BLE001 — no zone, no calendar plan
            logger.warning("[shop-task-plan] chat timezone failed | order=%s",
                           getattr(order, "order_id", "-"), exc_info=True)
            chat_zone = ""
        plan = await compile_plan(llm=llm, order=order, text=text,
                                  tools=tools, now=now, timezone=chat_zone)
        return plan

    return _compile


__all__ = [
    "COMPILER_UNAVAILABLE",
    "Compiler",
    "build_llm_compiler",
    "compile_plan",
    "parse_plan",
    "tool_catalog",
]
