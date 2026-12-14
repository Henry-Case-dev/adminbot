"""Shared harness for the independent shop-journey acceptance run.

Product code, tests, queue and production are NOT modified.  Everything here
is test-side wiring/observation: the real product dispatcher, direct L1/Writer,
shop panel/service/orders/ledger/directives and the real configured model are
used; only Telegram transport/state and XTR money are virtual, as in
``tests.support.virtual_telegram_sim``.
"""
from __future__ import annotations

import hashlib
import json
import os
import time as _time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

CANDIDATE = Path(os.environ["SJ_CANDIDATE"]).resolve()
EVIDENCE = Path(os.environ["SJ_EVIDENCE"]).resolve()
EXPECTED_VERSION = "2.58.346"
EXPECTED_COMMIT = "255a8d143cc13b577590b9c6b2e68048c35c23a0"
EXPECTED_TREE = "9cbfeee4714e0618afab65b8c645c86826d53c1a"

CHAT = -1005778012842
BUYER = 7001
BUYER2 = 7002
FOREIGN = 5005
OTHER = 8101
OWNER = 9001
BOT_USERNAME = "adminbot"

TEXT_TASK_3RUNS = (
    "Через две минуты напиши «Сверь показания», повторяй каждые две минуты "
    "до шестой минуты включительно — всего три раза."
)
TEXT_TASK_ONESHOT = "Через десять минут напиши «Проверка связи»."
TEXT_TASK_FULL = TEXT_TASK_3RUNS


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def moment(epoch: int) -> datetime:
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(json_safe(value), ensure_ascii=False, indent=2,
                   sort_keys=True) + "\n",
        encoding="utf-8")


def expect(checks: list[dict[str, Any]], name: str, *, expected: Any,
           actual: Any) -> bool:
    ok = expected == actual
    checks.append({"name": name, "expected": json_safe(expected),
                   "actual": json_safe(actual), "ok": bool(ok)})
    return ok


def contains(checks: list[dict[str, Any]], name: str, needle: str,
             text: Any) -> bool:
    ok = str(needle) in str(text or "")
    checks.append({"name": name, "expected": f"contains:{needle}",
                   "actual": str(text or "")[:500], "ok": bool(ok)})
    return ok


def missing(checks: list[dict[str, Any]], name: str, needle: str,
            text: Any) -> bool:
    ok = str(needle) not in str(text or "")
    checks.append({"name": name, "expected": f"not_contains:{needle}",
                   "actual": str(text or "")[:500], "ok": bool(ok)})
    return ok


def guard() -> dict[str, Any]:
    """Identity gate: product root, version, commit/tree and file hashes."""
    import config.settings as settings
    import services.shop_panel as shop_panel_service
    import handlers.shop_panel as shop_panel_handler

    root = Path(settings.__file__).resolve().parents[1]
    if root != CANDIDATE:
        raise RuntimeError(f"product guard: unexpected root {root}")
    if str(settings.APP_VERSION) != EXPECTED_VERSION:
        raise RuntimeError(
            f"product guard: version {settings.APP_VERSION!r}")
    expected = json.loads(
        (Path(__file__).with_name("identity_expected.json")).read_text(
            encoding="utf-8"))
    actual_files: dict[str, str] = {}
    for rel, sha in expected["files"].items():
        path = CANDIDATE / rel
        actual = sha256_file(path)
        actual_files[rel] = actual
        if actual != sha:
            raise RuntimeError(
                f"product guard: {rel} sha {actual} != {sha}")
    return {
        "product_root": str(root),
        "version": str(settings.APP_VERSION),
        "commit": EXPECTED_COMMIT,
        "tree": EXPECTED_TREE,
        "archive_sha256": expected.get("archive_sha256", ""),
        "files": actual_files,
        "panel_module": str(Path(shop_panel_handler.__file__).resolve()),
        "service_module": str(Path(shop_panel_service.__file__).resolve()),
    }


def executed_module_hashes() -> dict[str, str]:
    """SHA-256 of every imported file that lives in the candidate tree."""
    result: dict[str, str] = {}
    import sys
    root = str(CANDIDATE)
    for name, module in sorted(sys.modules.items()):
        path = getattr(module, "__file__", None)
        if not path:
            continue
        try:
            full = Path(path).resolve()
        except (OSError, RuntimeError):
            continue
        if str(full).startswith(root + os.sep) and full.is_file():
            result[str(full.relative_to(CANDIDATE))] = sha256_file(full)
    return result


class RecordingLLM:
    """Transparent recorder around the real product LLMClient.

    It changes no call parameters and never prints secrets; raw model output is
    kept only in the local evidence JSON for independent inspection.
    """

    def __init__(self, client: Any) -> None:
        self.client = client
        self.calls: list[dict[str, Any]] = []
        self.turn = ""
        self._inside = 0

    @staticmethod
    def _last_user(messages: Any) -> str:
        for item in reversed(list(messages or [])):
            if isinstance(item, Mapping) and item.get("role") == "user":
                return str(item.get("content") or "")[:1200]
        return ""

    def _record(self, *, method: str, started: float, raw: Any,
                messages: Any, kwargs: Mapping[str, Any],
                **extra: Any) -> None:
        self.calls.append({
            "turn": self.turn,
            "method": method,
            "step": str(kwargs.get("step") or ""),
            "module": str(kwargs.get("module") or ""),
            "purpose": str(kwargs.get("purpose") or ""),
            "duration_ms": int((_time.monotonic() - started) * 1000),
            "out_chars": len(str(raw or "")),
            "raw": str(raw or ""),
            "last_user_content": self._last_user(messages),
            **extra,
        })

    async def generate(self, messages, *args, **kwargs):
        started = _time.monotonic()
        self._inside += 1
        try:
            raw = await self.client.generate(messages, *args, **kwargs)
        finally:
            self._inside -= 1
        self._record(method="generate", started=started, raw=raw,
                     messages=messages, kwargs=kwargs)
        return raw

    async def generate_with_metadata(self, messages, *args, **kwargs):
        started = _time.monotonic()
        self._inside += 1
        try:
            completion = await self.client.generate_with_metadata(
                messages, *args, **kwargs)
        finally:
            self._inside -= 1
        self._record(method="generate_with_metadata", started=started,
                     raw=getattr(completion, "text", ""),
                     messages=messages, kwargs=kwargs,
                     finish_reason=getattr(completion, "finish_reason", ""),
                     provider=getattr(completion, "provider", ""),
                     model=getattr(completion, "model", ""))
        return completion

    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None, **kwargs):
        started = _time.monotonic()
        self._inside += 1
        try:
            raw = await self.client.generate_background(
                messages, purpose=purpose, deadline=deadline,
                max_attempts=max_attempts, **kwargs)
        finally:
            self._inside -= 1
        self._record(method="generate_background", started=started, raw=raw,
                     messages=messages,
                     kwargs={"purpose": purpose, **kwargs})
        return raw

    async def _post(self, path, payload, *args, **kwargs):
        started = _time.monotonic()
        response = await self.client._post(path, payload, *args, **kwargs)
        if self._inside or not str(path).endswith("/chat/completions"):
            return response
        raw = ""
        extra: dict[str, Any] = {
            "model": str((payload or {}).get("model") or "")}
        try:
            data = response.json()
            choices = data.get("choices") or []
            message = (choices[0].get("message") or {}) if choices else {}
            raw = str(message.get("content") or "")
            extra["finish_reason"] = str(
                (choices[0].get("finish_reason") or "") if choices else "")
        except Exception:      # noqa: BLE001 - evidence must not break the call
            pass
        self._record(method="_post_dedicated_l1", started=started, raw=raw,
                     messages=(payload or {}).get("messages") or [],
                     kwargs={"step": "l1_planner"}, **extra)
        return response

    async def close(self) -> None:
        close = getattr(self.client, "close", None)
        if close is not None:
            await close()

    def __getattr__(self, name):
        return getattr(self.client, name)


def parse_json_plan(raw: str) -> dict[str, Any] | None:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(text)
    except Exception:      # noqa: BLE001 - raw is kept in evidence
        return None
    return value if isinstance(value, dict) else None


def plan_from_calls(calls: Sequence[Mapping[str, Any]], *,
                    start: int = 0, end: int | None = None) -> dict[str, Any]:
    """Last structured L1 plan in the selected call slice."""
    for call in reversed(list(calls[start:end])):
        step = str(call.get("step") or "")
        purpose = str(call.get("purpose") or "")
        if step != "l1_planner" and purpose != "l1_planner":
            continue
        plan = parse_json_plan(str(call.get("raw") or ""))
        if plan is not None and plan.get("action"):
            return plan
    return {}


def writer_calls(calls: Sequence[Mapping[str, Any]], *,
                 start: int = 0, end: int | None = None) -> list[dict[str, Any]]:
    return [dict(item) for item in calls[start:end]
            if str(item.get("step") or "") == "l2_writer"]


def install_time_shift() -> dict[str, float]:
    """Shift only ``services.direct_chat_service``'s monotonic view.

    Direct chat has a burst/cooldown limiter (an external rate limit, not the
    property under test).  Advancing only the monotonic clock models elapsed
    time between natural turns; wall-clock timestamps stay real.
    """
    import services.direct_chat_service as dcs

    shift = {"delta": 0.0, "real": _time.monotonic()}
    real = _time

    class ShiftedTime:
        def __getattr__(self, name):
            return getattr(real, name)

        @staticmethod
        def monotonic() -> float:
            return real.monotonic() + shift["delta"]

        @staticmethod
        def time() -> float:
            return real.time()

    dcs.time = ShiftedTime()   # type: ignore[assignment]
    return shift


def advance_direct_clock(shift: Mapping[str, float], seconds: float = 301.0
                         ) -> None:
    if isinstance(shift, dict):
        shift["delta"] = float(shift.get("delta") or 0.0) + float(seconds)


async def build_live_stack(work: Path | str, *, participants, llm, now,
                           prices: Mapping[Any, int] | None = None,
                           enable_free_tasks: bool = False,
                           service_plan_sink: list | None = None):
    """Real product graph + virtual Telegram + semantic Direct/panel wiring."""
    from services import shop_panel as panel
    from services.shop_catalog import ProductKey
    from services.shop_moderation_intake import ShopModerationIntake
    from services.shop_task_effect import TaskEffect, set_default_effect
    from handlers import shop as shop_handler
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services.direct_chat_service import (
        DirectChatService,
        DirectChatThrottle,
    )
    from services.summary_aliases import AliasResolver
    from tests.support.shop_catalog_factory import test_catalog
    from tests.support.virtual_semantic import EmptyMemorySeam
    from tests.support.virtual_telegram_sim import build_stack

    all_prices = {
        ProductKey.PERSONALITY: 40,
        ProductKey.TASK: 50,
        ProductKey.MODERATION: 200,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 20,
    }
    all_prices.update(dict(prices or {}))
    values: dict[str, Any] = {}
    for key in ProductKey:
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.price_xtr"] = int(
            all_prices.get(key, 0))
        values[f"shop.products.{key.value}.enabled"] = True
    values["shop.products.image_generation.pack_size"] = 3
    catalog = test_catalog(values, chat_id=CHAT, migration_state="applied")

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    stack = await build_stack(
        work, price=0, member_count=len(participants),
        participants=tuple(participants), catalog=catalog, now=now,
        strict=False)
    # Real task effect (the base stand registers moderation/personality-vote).
    effect = TaskEffect(db=stack.db, now_fn=lambda: stack.now)
    stack.effects.register(ProductKey.TASK, effect.handler)
    set_default_effect(effect)
    stack.task_effect = effect

    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm,
        db=stack.db, now_fn=lambda: int(stack.clock["now"]))
    votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)

    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    panel_handler._sessions = panel.SessionStore(
        now_fn=lambda: moment(int(stack.clock["now"])))

    async def service_request(plan, message):
        if service_plan_sink is not None:
            service_plan_sink.append(plan)
        return await execute_service_request(plan, message)

    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    stack.direct = direct
    stack.intake = intake
    stack.service_plans = service_plan_sink if service_plan_sink is not None \
        else []

    if enable_free_tasks:
        from services import free_tasks
        direct.free_task = free_tasks.submit_plan

    shop_handler.setup_shop(stack.service, llm=llm)
    if getattr(shop_handler.shop_router, "parent_router", None) is None:
        stack.dispatcher.include_router(shop_handler.shop_router)
    return stack


def participants():
    from tests.support.virtual_telegram_sim import VirtualParticipant
    return [
        VirtualParticipant(OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(BUYER, "member", first_name="Ирина",
                           username=f"u{BUYER}"),
        VirtualParticipant(BUYER2, "member", first_name="Олег",
                           username=f"u{BUYER2}"),
        VirtualParticipant(FOREIGN, "member", first_name="Лёха",
                           last_name="Петров", username=f"u{FOREIGN}"),
        VirtualParticipant(OTHER, "member", first_name="Марина",
                           username=f"u{OTHER}"),
        VirtualParticipant(30000, "bot", first_name="Бот",
                           username=BOT_USERNAME),
    ]


_msg_seq = iter(range(6000, 9000))


def user_message(stack, user_id: int, text: str, *, message_id: int | None = None,
                 reply_to=None, thread_id: int | None = None):
    from aiogram.types import Chat, Message, User
    mid = int(message_id) if message_id is not None else next(_msg_seq)
    return Message(
        message_id=mid, date=moment(int(stack.clock["now"])),
        chat=Chat(id=int(CHAT), type="supergroup", title="Виртуальная тестовая"),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{int(user_id)}",
                       username=f"u{int(user_id)}"),
        text=str(text), reply_to_message=reply_to,
        message_thread_id=thread_id)


async def send_user(stack, user_id: int, text: str, *, run_log=None,
                    message_id: int | None = None, reply_to=None,
                    thread_id: int | None = None):
    message = user_message(stack, user_id, text, message_id=message_id,
                           reply_to=reply_to, thread_id=thread_id)
    if run_log is not None:
        run_log.event("user_message", source="virtual_participant",
                      user_id=int(user_id), message_id=int(message.message_id),
                      text=str(text),
                      reply_to=getattr(getattr(reply_to, "from_user", None),
                                       "id", None))
    await stack.feed(message=message)
    return message


def callback_query(stack, user_id: int, data: str, *, message_id: int):
    from aiogram.types import CallbackQuery, Chat, Message, User
    message = Message(
        message_id=int(message_id), date=moment(int(stack.clock["now"])),
        chat=Chat(id=int(CHAT), type="supergroup", title="Виртуальная тестовая"),
        from_user=User(id=int(stack.bot.id), is_bot=True,
                       first_name="Бот", username=BOT_USERNAME),
        text="")
    return CallbackQuery(
        id=f"cb-{int(message_id)}-{str(data)[:24]}",
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{int(user_id)}",
                       username=f"u{int(user_id)}"),
        chat_instance="shop-journeys", data=str(data), message=message)


async def click(stack, user_id: int, data: str, *, message_id: int,
                run_log=None):
    query = callback_query(stack, user_id, data, message_id=message_id)
    if run_log is not None:
        run_log.event("button_pressed", source="virtual_participant",
                      user_id=int(user_id), data=str(data),
                      message_id=int(message_id))
    await stack.feed(callback_query=query)


def _markup(item: Mapping[str, Any]) -> Any:
    return getattr(item.get("reply_markup"), "inline_keyboard", None) or ()


def button_entries(stack) -> list[dict[str, Any]]:
    """All known bot cards with callback buttons, newest message first."""
    result: list[dict[str, Any]] = []
    for source in (stack.session.messages, stack.session.edited_messages):
        for item in source:
            if int(item.get("chat_id") or CHAT) != CHAT:
                continue
            data = []
            for row in _markup(item):
                for button in row:
                    callback = str(getattr(button, "callback_data", "") or "")
                    if callback:
                        data.append({"text": str(getattr(button, "text", "")),
                                     "data": callback})
            if data:
                result.append({"message_id": int(item.get("message_id") or 0),
                               "text": str(item.get("text") or ""),
                               "buttons": data})
    result.sort(key=lambda entry: entry["message_id"])
    return result


def find_button(stack, prefix: str) -> tuple[int, str] | None:
    for entry in reversed(button_entries(stack)):
        for button in entry["buttons"]:
            if button["data"].startswith(prefix):
                return entry["message_id"], button["data"]
    return None


def buttons_by_prefix(stack, prefix: str) -> list[tuple[int, str]]:
    found = []
    for entry in button_entries(stack):
        for button in entry["buttons"]:
            if button["data"].startswith(prefix):
                found.append((entry["message_id"], button["data"]))
    return found


def panel_session(user_id: int = BUYER):
    from handlers import shop_panel as panel_handler
    return panel_handler._sessions.get(CHAT, int(user_id))


def session_state(session) -> tuple:
    if session is None:
        return (None, None, None, None, None)
    return (str(getattr(session, "token", "") or ""),
            str(getattr(session, "stage", "") or ""),
            int(getattr(session, "revision", 0) or 0),
            str(getattr(session, "description", "") or ""),
            bool(getattr(session, "superseded", False)))


def entry_by_message_id(stack, message_id: int) -> dict[str, Any] | None:
    for source in (stack.session.messages, stack.session.edited_messages,
                   stack.session.rich_messages):
        for item in reversed(source):
            if int(item.get("message_id") or 0) == int(message_id):
                return dict(item)
    return None


def card_snapshot(entry: Mapping[str, Any] | None) -> dict[str, Any]:
    if entry is None:
        return {}
    keyboard = []
    for row in _markup(entry):
        cells = []
        for button in row:
            cells.append({"text": str(getattr(button, "text", "")),
                          "data": str(getattr(button, "callback_data", "") or "")})
        if cells:
            keyboard.append(cells)
    return {"message_id": int(entry.get("message_id") or 0),
            "text": str(entry.get("text") or ""),
            "keyboard": keyboard}


def last_bot_text(stack, since: int = 0) -> str:
    for item in reversed(stack.session.messages[since:]):
        if str(item.get("text") or "").strip():
            return str(item.get("text") or "")
    return ""


def last_callback_answer(stack) -> dict[str, Any]:
    return dict(stack.session.callback_answers[-1]) if \
        stack.session.callback_answers else {}


def order_snapshot(stack, order_id: str) -> dict[str, Any]:
    order = stack.orders.store.get(order_id)
    if order is None:
        return {}
    refund = getattr(order, "refund", None)
    payment = getattr(order, "payment", None)
    return {
        "order_id": order.order_id,
        "product": getattr(order.product_key, "value", str(order.product_key)),
        "buyer_user_id": int(order.buyer_user_id),
        "chat_id": order.chat_id,
        "status": getattr(order.status, "value", str(order.status)),
        "financial_state": getattr(
            getattr(order, "financial_state", None), "value",
            str(getattr(order, "financial_state", ""))),
        "execution_ref": str(getattr(order, "execution_ref", "") or ""),
        "has_payment_fact": bool(getattr(order, "has_payment_fact", False)),
        "payment": ({
            "charge_id": getattr(payment, "charge_id", ""),
            "amount_xtr": int(getattr(payment, "amount_xtr", 0)),
            "payer_user_id": getattr(payment, "payer_user_id", None),
        } if payment is not None else None),
        "refund": ({
            "status": getattr(refund, "status", ""),
            "amount_xtr": int(getattr(refund, "amount_xtr", 0)),
            "reason_code": getattr(refund, "reason_code", ""),
            "confirmed_at": getattr(refund, "confirmed_at", None),
        } if refund is not None else None),
        "cancelled_reason": str(getattr(order, "cancelled_reason", "") or ""),
    }


def ledger_snapshot(stack, order_id: str) -> dict[str, Any]:
    entries = list(stack.shop_store.entries_for_order(order_id))
    rows = []
    for entry in entries:
        rows.append({
            "kind": getattr(getattr(entry, "kind", None), "value",
                            str(getattr(entry, "kind", ""))),
            "amount_xtr": int(getattr(entry, "amount_xtr", 0)),
            "balance_effect_xtr": int(
                getattr(entry, "balance_effect_xtr", 0)),
            "requires_refund": bool(getattr(entry, "requires_refund", False)),
            "refund_state": getattr(entry, "refund_state", None),
            "charge_id": getattr(entry, "charge_id", None),
        })
    outbox = []
    for entry in stack.shop_store.outbox_entries():
        if str(getattr(entry, "order_id", "")) == str(order_id):
            outbox.append({
                "kind": getattr(getattr(entry, "kind", None), "value",
                                str(getattr(entry, "kind", ""))),
                "amount_xtr": int(getattr(entry, "amount_xtr", 0)),
                "requires_refund": bool(
                    getattr(entry, "requires_refund", False)),
                "refund_state": getattr(entry, "refund_state", None),
                "idempotency_key": getattr(entry, "idempotency_key", None),
            })
    return {"entries": rows, "outbox_for_order": outbox,
            "balance_xtr": int(stack.shop_store.balance_xtr())}


async def directive_snapshot(stack, order_id: str) -> dict[str, Any]:
    from services import managed_directives as md
    directives = await md.list_by_order(stack.db, order_id)
    if not directives:
        return {}
    directive = directives[-1]
    return {
        "directive_id": directive.directive_id,
        "state": directive.state,
        "source_kind": directive.source_kind,
        "scope_key": directive.scope_key,
        "owner_user_id": directive.owner_user_id,
        "order_id": directive.order_id,
        "trigger": json_safe(directive.trigger),
        "starts_at": directive.starts_at,
        "expires_at": directive.expires_at,
        "next_due_at": directive.next_due_at,
        "run_count": int(getattr(directive, "run_count", 0) or 0),
        "completed_run_count": (
            int(md.completed_run_count(directive))
            if md.completed_run_count(directive) is not None else None),
        "promised_run_count": (
            int(md.promised_run_count(directive))
            if md.promised_run_count(directive) is not None else None),
        "requested_run_shortfall": bool(
            md.requested_run_shortfall(directive)),
        "last_error": str(getattr(directive, "last_error", "") or ""),
        "targets": json_safe(getattr(directive, "targets", {}) or {}),
    }


async def directive_by_id(stack, directive_id: str) -> dict[str, Any]:
    from services import managed_directives as md
    directive = await md.get_directive(stack.db, directive_id)
    if directive is None:
        return {}
    return {
        "directive_id": directive.directive_id,
        "state": directive.state,
        "order_id": directive.order_id,
        "next_due_at": directive.next_due_at,
        "completed_run_count": (
            int(md.completed_run_count(directive))
            if md.completed_run_count(directive) is not None else None),
        "promised_run_count": (
            int(md.promised_run_count(directive))
            if md.promised_run_count(directive) is not None else None),
        "requested_run_shortfall": bool(
            md.requested_run_shortfall(directive)),
        "last_error": str(getattr(directive, "last_error", "") or ""),
    }


def sends(stack, text: str) -> list[dict[str, Any]]:
    return [dict(item) for item in stack.session.messages
            if str(item.get("text") or "") == str(text)]


def install_task_notifier(stack) -> list[dict[str, Any]]:
    """Production-shaped buyer notice (real product text, real bot send)."""
    notices: list[dict[str, Any]] = []

    async def notifier(order, *, reason: str, attention: bool) -> None:
        from services.shop_panel import task_failure_notice_text
        paid = getattr(order, "payment", None) is not None
        partial = str(reason or "") == "task_runs_incomplete"
        text = task_failure_notice_text(
            paid=paid, attention=bool(attention), partial=partial)
        sent = await stack.bot.send_message(int(order.chat_id), text)
        notices.append({"order_id": order.order_id, "reason": str(reason),
                        "attention": bool(attention), "paid": bool(paid),
                        "partial": bool(partial), "text": text,
                        "message_id": getattr(sent, "message_id", None)})

    stack.worker._notifier = notifier
    return notices


async def create_paid_task(stack, plan: dict, text: str, *,
                           buyer: int = BUYER, charge_id: str):
    """Real paid checkout + payment + worker for a task with a frozen plan."""
    from services.shop_catalog import ProductKey
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=int(buyer), chat_id=CHAT,
        duration_seconds=0, target={"text": text}, task_plan=plan,
        now=stack.now)
    order = result.order
    invoice = result.invoice
    assert invoice is not None and invoice.payload, "no invoice for paid task"
    paid = await stack.service.handle_successful_payment(
        payer_user_id=int(buyer), chat_id=CHAT, currency="XTR",
        total_amount=int(invoice.amount_xtr),
        invoice_payload=str(invoice.payload), charge_id=charge_id,
        paid_at=stack.now, now=stack.now)
    assert paid.enqueued is True, paid.reason
    await stack.run_shop_worker()
    return order, invoice, paid


async def run_slots(stack, directive_id: str, slots: Sequence[int],
                    executor, sends_text: str, *, worker_id: str = "sj") -> list[dict]:
    from services import managed_directives as md
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id=worker_id,
        settlement=stack.worker.settle_directive)
    rows = []
    for slot in slots:
        stack.clock["now"] = int(slot)
        stack.now = moment(int(slot))
        result = await runner.run_due(now=int(slot))
        rows.append({
            "slot": int(slot),
            "results": [
                {"ok": bool(getattr(item, "ok", False)),
                 "reason": str(getattr(item, "reason_code", "")),
                 "directive": str(getattr(item, "directive_id", ""))}
                for item in result],
            "sends": len(sends(stack, sends_text)),
            "directive": await directive_by_id(stack, directive_id),
        })
    return rows


def task_executor(stack):
    from services import managed_directives as md

    async def sender(chat_id, body, reply_to=None):
        return await stack.bot.send_message(int(chat_id), str(body))

    return md.build_tool_executor(
        None, stack.bot, sender=sender, db=stack.db,
        now_fn=lambda: stack.clock["now"])


async def close_stack(stack) -> None:
    try:
        await stack.close()
    except Exception:      # noqa: BLE001 - teardown must not mask evidence
        pass


def run_metadata(extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    meta = {
        "commit": EXPECTED_COMMIT,
        "tree": EXPECTED_TREE,
        "version": EXPECTED_VERSION,
        "product_root": str(CANDIDATE),
        "telegram": "virtual (tests.support.virtual_telegram_sim)",
        "stars": "virtual XTR; no real Stars",
    }
    meta.update(dict(extra or {}))
    return meta
