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
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Iterable, Mapping

from services import managed_directives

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
             | {{"kind": "interval", "every": <секунды>, "until": <unix-время>}}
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
3. trigger.kind ровно из: at, interval, event.
   • at: один запуск в at.
   • interval: обязательны every и until (или max_runs).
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
5. Время — unix-секунды UTC. Не ставь момент в прошлом.
6. targets.addressed_user_id — только если поручение адресовано конкретному
   участнику; chat_id, grant, оплату и scope не указывай.
7. preview заполняй по-русски кратко, без выдуманных условий.
8. Если поручение нельзя выразить этим планом — верни {{"refuse": "<причина>"}}.

Ссылки на значение ($ref, только целым значением, без склейки строк):
{{"$ref": "<источник>"}}. Разрешённые источники:
- event.chat_id | event.user_id | event.message_id (только event-триггер);
- directive.id | directive.chat_id | directive.order_id | directive.expires_at;
- targets.reply_to_message_id | targets.addressed_user_id;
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
               now: int, default_expires_at: int | None = None
               ) -> dict | None:
    """Validate a model plan against the v54 contract.  Never throws."""
    payload = _extract_json(raw)
    if payload is None:
        return None
    if isinstance(payload.get("plan"), Mapping):
        payload = dict(payload["plan"])
    if payload.get("refuse"):
        return None
    allowed = {str(name) for name in (allowed_tools or ()) if str(name)}
    allowed = {name for name in allowed
               if managed_directives.is_safe_loop_tool(name)}
    steps = payload.get("steps")
    trigger = payload.get("trigger")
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
                       now: int) -> dict | None:
    """One bounded model call → validated plan, or ``None``.

    The caller must treat ``None`` as an honest pre-execution failure.  No
    retries, no hidden fallback scenarios: a second attempt would only fake
    determinism the model does not have.
    """
    if llm is None:
        return None
    catalog = tool_catalog(tools)
    safe = set(managed_directives.safe_loop_tool_names(tools))
    catalog = {name: keys for name, keys in catalog.items() if name in safe}
    allowed = set(catalog)
    system = SHOP_TASK_PLAN_SYSTEM_PROMPT.format(
        tools=_catalog_text(catalog))
    user = (
        f"Сейчас (unix): {int(now)}\n"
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
                      default_expires_at=default_expires)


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
        plan = await compile_plan(llm=llm, order=order, text=text,
                                  tools=tools, now=now)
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
