"""EPIC-LIVING-PERSONALITY §5/§6 — real personality/task shop effects.

The tests use the real durable directive/grant/shop stacks (SQLite temp files)
and only replace Telegram/LLM edges.  They are contract tests:

* personality purchase -> durable session -> effective Core -> expiry restore
  -> admin cancel -> restart idempotency;
* task plan -> durable directive -> one-off/delayed/periodic/event/multi-tool/
  addressed/artifact execution -> cancel -> grant revocation -> emergency stop;
* free/paid/admin authorization and per-user isolation.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from services import managed_directives, prompt_composer, shop_panel
from services.action_grants import (
    SCOPE_GLOBAL,
    engage_emergency_stop,
    clear_emergency_stop,
    revoke_grant,
    scope_key_for,
)
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_grants import ActionGrantsPort
from services.shop_orders import (
    ACTIVE_SESSION_CANCELLED_REASON,
    OrderService,
    OrderStatus,
    active_session_cancelled,
)
from services.shop_personality_effect import (
    ChatParamsPersonalityStore,
    PersonalityEffect,
    build_personality_effect,
)
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_task_effect import TaskEffect, build_task_effect

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
CHAT2 = -1005778012843
BUYER = 7001
BUYER2 = 7002
SECRET = b"personality-task-effect-secret-0123456789"


def settings_values(*, personality=0, task=0) -> dict:
    return {
        "shop.products.personality.price_xtr": personality,
        "shop.products.personality.enabled": True,
        "shop.products.task.price_xtr": task,
        "shop.products.task.enabled": True,
        "shop.products.moderation.price_xtr": 75,
        "shop.products.moderation.enabled": True,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.personality_vote.enabled": True,
        "shop.products.avatar.price_xtr": 80,
        "shop.products.avatar.enabled": True,
    }


class FakeBot:
    async def create_invoice_link(self, **kwargs):
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        return {"invoice_id": "fake"}

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        return None

    async def refund_star_payment(self, **kwargs):
        return True

    async def get_star_transactions(self, offset=0, limit=100,
                                    request_timeout=None):
        from types import SimpleNamespace
        return SimpleNamespace(transactions=[])


class FakeQueue:
    def __init__(self):
        self.orders = []

    async def enqueue(self, order, grant_id):
        job_id = f"job:{order.order_id}"
        self.orders.append((order.order_id, grant_id, job_id))
        return job_id


class MemoryOverrides:
    """In-memory stand-in for chat_params.overrides in focused tests."""

    def __init__(self):
        self.docs: dict[int, dict] = {}

    async def get(self, chat_id: int):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id: int, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = ""):
        current = self.docs.get(int(chat_id))
        if current is None:
            return True
        if order_id and str(current.get("order_id") or "") != str(order_id):
            return True
        if directive_id and current.get("directive_id") \
                and str(current.get("directive_id")) != str(directive_id):
            return True
        self.docs.pop(int(chat_id), None)
        return True


class Stack:
    def __init__(self, tmp_path, *, values=None):
        self.db = DatabaseService(str(tmp_path / "db.sqlite"))
        self.store = SQLiteShopStore(str(tmp_path / "shop.db"))
        self.catalog = ShopCatalog(settings=MappingSettings(
            values if values is not None else settings_values()))
        self.orders = OrderService(
            self.store, self.catalog, reservation_ttl=timedelta(minutes=15))
        self.queue = FakeQueue()
        self.grants = ActionGrantsPort(self.db)
        self.bot = FakeBot()
        self.service = ShopPaymentService(
            order_service=self.orders, catalog=self.catalog,
            ledger=self.store, bot=self.bot, execution_queue=self.queue,
            grant_port=self.grants, secret=SECRET,
            now_fn=lambda: NOW)
        self.overrides = MemoryOverrides()

    async def init(self):
        await self.db.initialize()
        return self

    async def order(self, product=ProductKey.PERSONALITY, *, target,
                    buyer=BUYER, chat=CHAT, duration=3600, admin=False,
                    tier_id=None):
        draft = self.orders.create_draft(
            buyer_user_id=buyer, product_key=product, chat_id=chat, now=NOW)
        viewer = (ViewerContext(user_id=buyer, is_global_admin=True,
                                global_admin_acl=True) if admin else None)
        quoted = self.orders.freeze_quote(
            draft.order_id,
            context=OfferContext(chat_id=chat, viewer=viewer, target=target),
            expected_version=draft.version, idempotency_key="quote",
            duration_seconds=duration, tier_id=tier_id, now=NOW)
        awaiting = self.orders.begin_checkout(
            quoted.order_id, expected_version=quoted.version,
            idempotency_key="checkout", now=NOW)
        if admin or quoted.quote.authorization_source.value == "zero_price":
            if admin:
                async def _admin(*_args, **_kwargs):
                    return True
                self.grants.is_global_admin = _admin
            result = await self.service.authorize_free(
                awaiting.order_id, user_id=buyer,
                expected_version=awaiting.version,
                idempotency_key="free", admin_mode=admin, now=NOW)
            assert result.durable
        else:
            from services.stars_payments import encode_invoice_payload
            payload = encode_invoice_payload(
                order_id=awaiting.order_id, nonce=quoted.quote.nonce,
                amount_xtr=quoted.quote.actual_price_xtr, secret=SECRET)
            result = await self.service.handle_successful_payment(
                payer_user_id=buyer, chat_id=chat,
                currency="XTR", total_amount=quoted.quote.actual_price_xtr,
                invoice_payload=payload, charge_id=f"charge:{draft.order_id}",
                paid_at=NOW + timedelta(minutes=1),
                now=NOW + timedelta(minutes=1))
            assert result.durable
        current = self.store.get(draft.order_id)
        grant_id = await self.grants.issue_for_order(current)
        assert grant_id
        executing = self.orders.start_execution(
            current.order_id, expected_version=current.version,
            idempotency_key="exec", now=NOW + timedelta(minutes=2))
        return executing, grant_id


def _indefinite_values() -> dict:
    values = settings_values(personality=0, task=0)
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [
        {"tier_id": "hour", "name": "Час", "duration_seconds": 3600,
         "price_xtr": 10, "order": 0},
        {"tier_id": "forever", "name": "Навсегда", "indefinite": True,
         "price_xtr": 100, "order": 1},
    ]
    return values


def _ensure_claim_schema(path) -> None:
    """Create the v59 claims tables on the focused shop-store SQLite file."""
    import sqlite3

    from services import shop_claims as claims

    conn = sqlite3.connect(str(path))
    try:
        for statement in claims.SHOP_CLAIMS_DDL:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()


async def _count_directives(db) -> int:
    cursor = await db.db.execute(
        "SELECT COUNT(*) AS c FROM action_directives")
    row = await cursor.fetchone()
    return int(row["c"] if row is not None else 0)


async def _seed_historical_directives(
        stack, count: int = 205, *, chat: int = CHAT,
        state: str = managed_directives.STATE_COMPLETED):
    """Fill the chat scope with older directives before the real one exists.

    The r4 regression: >200 older rows in the chat scope make a bounded
    oldest-first lookup miss the just-created directive during a cancel race.
    """
    old_ts = int(NOW.timestamp()) - 100_000
    conn = stack.db.db
    for index in range(count):
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, chat_id, scope_key, state, targets_json, "
            " created_at, updated_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (f"history-{index}", chat, scope_key_for(chat), state,
             '{"kind":"shop_personality"}', old_ts + index, old_ts + index,
             f"history-{index}"))
    await conn.commit()


def _on_core_override(monkeypatch, overrides: MemoryOverrides):
    async def _override(chat_id, key):
        if key == "shop.personality":
            return await overrides.get(int(chat_id))
        return None
    monkeypatch.setattr(prompt_composer, "_chat_override", _override)


# ---------------------------------------------------------------------------
# Personality
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_personality_purchase_applies_effective_core_and_restores(
        tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    text = "Ты чопорный ведущий музыкального радио. Спорь о музыке."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    assert ref.startswith("directive:")
    directive_id = ref.split(":", 1)[1]

    # The real reply path sees the purchased Core, not only a DB row.
    from services import prompt_registry as pr
    core = await prompt_composer.resolve_core_ref(CHAT)
    assert core.source == "temporary"
    assert core.origin == "shop_purchase"
    assert core.text == text
    assert core.enabled is True
    assert core.revision.startswith("shop:")
    assert core.detail_reason in pr.CORE_DETAIL_REASONS

    # Expiry is enforced by the reader even before cleanup runs.
    stack.overrides.docs[CHAT]["expires_at"] = 1
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"
    assert text not in restored.text


@pytest.mark.asyncio
async def test_personality_admin_cancel_restores_and_restart_is_idempotent(
        tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    text = "Говори как строгий librarian."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = build_personality_effect(
        db=stack.db, pg=None, now_fn=lambda: NOW)
    effect._overrides = stack.overrides
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    assert await _count_directives(stack.db) == 1

    # Retry after a restart: same directive, same overlay.
    restarted = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    again = await restarted.handler(
        order, grant_id=grant, job_id="job2", action_key="act2")
    assert again == ref
    assert await _count_directives(stack.db) == 1
    assert (await stack.overrides.get(CHAT))["core_text"] == text

    order = stack.store.get(order.order_id)
    # The durable execution_ref is the ordinary place admin control reads.
    from dataclasses import replace
    order = replace(order, execution_ref=ref)
    assert await restarted.cancel(order, actor_user_id=1)
    assert await stack.overrides.get(CHAT) is None
    directive = await managed_directives.get_directive(
        stack.db, ref.split(":", 1)[1])
    assert directive is not None and directive.state == \
        managed_directives.STATE_CANCELLED
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"


@pytest.mark.asyncio
async def test_personality_rejects_targetless_or_unpaid_order(tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "x"}, duration=3600)
    # A direct caller cannot execute before the real worker state.
    from dataclasses import replace
    pending = replace(order, status=OrderStatus.AUTHORIZED_UNPAID)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(pending, grant_id=grant, job_id="j",
                             action_key="a")
    assert err.value.reason_code == "order_not_executing"
    assert await _count_directives(stack.db) == 0


@pytest.mark.asyncio
async def test_personality_term_starts_at_activation_not_quote_freeze(
        tmp_path, monkeypatch):
    """v0.6 §2.2/§4.1 п.7: paid term starts at confirmed activation.

    Quote frozen at 12:00, effect runs at 12:10 with a 3600 s term → the
    session must end at 13:10 (+3600 s from activation), not at 13:00.
    """
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    text = "Ты строгий редактор."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    activation = NOW + timedelta(minutes=10)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: activation)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    expected = int(activation.timestamp()) + 3600
    directive = await managed_directives.get_directive(
        stack.db, ref.split(":", 1)[1])
    assert directive is not None and int(directive.expires_at) == expected
    overlay = await stack.overrides.get(CHAT)
    assert overlay is not None and int(overlay["expires_at"]) == expected
    # Probe: activation delay adds exactly the elapsed 600 s.
    assert expected - int(NOW.timestamp()) == 3600 + 600
    # And the previous (quote-anchored) value would have been 600 s short.
    assert expected != int(NOW.timestamp()) + 3600


@pytest.mark.asyncio
async def test_absurd_duration_is_rejected_before_any_payment(tmp_path):
    """A 10**19-second term must fail at quote, never reach SQLite grants."""
    stack = await Stack(tmp_path).init()
    with pytest.raises(OfferUnavailable) as exc:
        await stack.order(ProductKey.PERSONALITY, target={"text": "x"},
                          duration=10 ** 19)
    assert UnavailableReason.INVALID_DURATION in exc.value.reasons
    # No directive/order execution was queued; the failure happened before it.
    assert stack.queue.orders == []

    # Control: a real long term still passes the same real order path.
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "x"}, duration=45 * 86400)
    assert order.quote is not None
    assert order.quote.duration_seconds == 45 * 86400
    assert grant


@pytest.mark.asyncio
async def test_personality_accepts_a_forty_five_day_term(tmp_path, monkeypatch):
    """A user-chosen 45-day term is executed, not cut to the old 30-day cap."""
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    duration = 45 * 86400
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Ты архивариус."},
        duration=duration)
    activation = NOW + timedelta(minutes=10)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: activation)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    expected = int(activation.timestamp()) + duration
    directive = await managed_directives.get_directive(
        stack.db, ref.split(":", 1)[1])
    assert directive is not None and int(directive.expires_at) == expected
    overlay = await stack.overrides.get(CHAT)
    assert overlay is not None and int(overlay["expires_at"]) == expected
    assert expected - int(NOW.timestamp()) == duration + 600


@pytest.mark.asyncio
async def test_personality_slot_covers_activation_term(tmp_path, monkeypatch):
    """The chat slot must cover the activation-anchored paid term."""
    from dataclasses import replace

    from services.shop_context import StoreSlotPort

    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "x"}, duration=3600)
    delivered_at = NOW + timedelta(minutes=10)
    delivered = replace(order, status=OrderStatus.DELIVERED,
                        updated_at=delivered_at)
    monkeypatch.setattr(stack.store, "active_slot_orders",
                        lambda: [delivered])
    state = await StoreSlotPort(stack.store).slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT,
        now=delivered_at + timedelta(minutes=1))
    assert state.available is False and state.reason == "slot_occupied"
    assert state.free_at == delivered_at + timedelta(hours=1)


@pytest.mark.asyncio
async def test_personality_without_description_fails_before_side_effects(
        tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(order, grant_id=grant, job_id="j",
                             action_key="a")
    assert err.value.reason_code == "target_missing"
    assert await _count_directives(stack.db) == 0
    assert await stack.overrides.get(CHAT) is None


@pytest.mark.asyncio
async def test_personality_maintenance_clears_on_expiry_and_stop(
        tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "temp"}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    await effect.handler(order, grant_id=grant, job_id="j", action_key="a")
    assert (await stack.overrides.get(CHAT)) is not None
    # A chat-scoped emergency stop restores the ordinary Core on the next
    # existing maintenance cycle.
    await engage_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT), reason="stop",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())
    cleaned = await effect.maintain()
    assert cleaned
    assert (await stack.overrides.get(CHAT)) is None
    cleared = await clear_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT), actor_user_id=1,
        admin_verified=True, expected_generation=1, now=NOW.timestamp())
    assert cleared and not cleared.stopped

    # Expired sessions disappear without relying on a reader.
    order2, grant2 = await stack.order(
        ProductKey.PERSONALITY, target={"text": "temp2"}, duration=3600)
    ref2 = await effect.handler(
        order2, grant_id=grant2, job_id="j2", action_key="a2")
    assert (await stack.overrides.get(CHAT)) is not None
    directive = await managed_directives.get_directive(
        stack.db, ref2.split(":", 1)[1])
    assert directive is not None
    future = NOW + timedelta(hours=2)
    later = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: future)
    assert await later.maintain()
    assert (await stack.overrides.get(CHAT)) is None


@pytest.mark.asyncio
async def test_maintenance_cleans_overlay_of_completed_session(tmp_path):
    """A runner-completed `at` session must not leave its overlay row behind."""
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "temp"}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    assert (await stack.overrides.get(CHAT)) is not None
    directive_id = ref.split(":", 1)[1]
    cursor = await stack.db.db.execute(
        "UPDATE action_directives SET state=? WHERE directive_id=?",
        (managed_directives.STATE_COMPLETED, directive_id))
    await stack.db.db.commit()
    assert cursor is not None
    assert await effect.maintain()
    assert (await stack.overrides.get(CHAT)) is None


@pytest.mark.asyncio
async def test_maintenance_active_not_starved_by_completed_backlog(
        tmp_path, monkeypatch):
    """R2-F1: an old COMPLETED backlog must not hide an active session.

    50 completed personality directives sort before the active one; a shared
    ACTIVE+COMPLETED query would see only the backlog. The active query must
    still clear the overlay on emergency stop / expiry.
    """
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "temp"}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    active_id = ref.split(":", 1)[1]
    assert (await stack.overrides.get(CHAT)) is not None

    old_ts = int(NOW.timestamp()) - 10_000
    conn = stack.db.db
    for index in range(50):
        await conn.execute(
            "INSERT INTO action_directives "
            "(directive_id, scope_key, state, targets_json, created_at, "
            " updated_at, idempotency_key) VALUES (?,?,?,?,?,?,?)",
            (f"completed-{index}", f"chat:{CHAT}",
             managed_directives.STATE_COMPLETED,
             '{"kind":"shop_personality"}', old_ts + index, old_ts + index,
             f"completed-{index}"))
    await conn.commit()

    await engage_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT), reason="stop",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())
    cleaned = await effect.maintain(limit=50)
    assert active_id in cleaned
    assert await stack.overrides.get(CHAT) is None
    assert (await prompt_composer.resolve_core_ref(CHAT)).source \
        != "temporary"
    directive = await managed_directives.get_directive(stack.db, active_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED


@pytest.mark.asyncio
async def test_personality_global_emergency_stop_restores_core(
        tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "глобальный стоп"},
        duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    await effect.handler(order, grant_id=grant, job_id="j", action_key="a")
    assert (await stack.overrides.get(CHAT)) is not None
    await engage_emergency_stop(
        stack.db, scope_key=SCOPE_GLOBAL, reason="stop",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())
    assert await effect.maintain()
    assert (await stack.overrides.get(CHAT)) is None
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"
    cleared = await clear_emergency_stop(
        stack.db, scope_key=SCOPE_GLOBAL, actor_user_id=1,
        admin_verified=True, expected_generation=1, now=NOW.timestamp())
    assert cleared and not cleared.stopped


@pytest.mark.asyncio
async def test_personality_users_are_isolated(tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    one, grant1 = await stack.order(
        ProductKey.PERSONALITY, target={"text": "first"}, buyer=BUYER,
        chat=CHAT, duration=3600)
    two, grant2 = await stack.order(
        ProductKey.PERSONALITY, target={"text": "second"}, buyer=BUYER2,
        chat=CHAT2, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    await effect.handler(one, grant_id=grant1, job_id="j1", action_key="a1")
    await effect.handler(two, grant_id=grant2, job_id="j2", action_key="a2")
    listed = await managed_directives.list_directives(
        stack.db, states={managed_directives.STATE_ACTIVE})
    by_order = {d.order_id: d for d in listed}
    assert by_order[one.order_id].owner_user_id == BUYER
    assert by_order[two.order_id].owner_user_id == BUYER2
    assert (await stack.overrides.get(CHAT))["core_text"] == "first"
    assert (await stack.overrides.get(CHAT2))["core_text"] == "second"


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------

def _task_plan(*, steps, trigger, limits=None, targets=None,
               expires_at=None, preview=None):
    plan = {"steps": steps, "trigger": trigger, "limits": limits or {},
            "targets": targets or {}}
    if expires_at is not None:
        plan["expires_at"] = expires_at
    if preview is not None:
        plan["preview"] = preview
    return plan


def _directive_id(ref: str) -> str:
    """Directive id from a materialized task ref (``pending:directive:<id>``)."""
    value = str(ref)
    if value.startswith("pending:"):
        value = value[len("pending:"):]
    assert value.startswith("directive:"), value
    return value.split(":", 1)[1]


class RecordingExecutor:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append((dict(step), ctx))
        action = step.get("action")
        if action == "tool":
            return {"ok": True,
                    "result": {"tool": step.get("tool"),
                               "artifact": f"artifact:{len(self.calls)}"}}
        if action == "deliver":
            return {"ok": True, "delivered": True,
                    "result": {"delivered": True}}
        return {"ok": True, "result": {"noop": True}}


async def _make_task(stack, plan, *, buyer=BUYER, chat=CHAT):
    target = {"text": plan.get("preview", {}).get("what", "task"), "plan": plan}
    order, grant = await stack.order(
        ProductKey.TASK, target=target, buyer=buyer, chat=chat, duration=0)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    from dataclasses import replace
    return replace(order, execution_ref=ref), grant, ref


@pytest.mark.asyncio
async def test_task_one_off_multi_step_delayed_and_addressed_execute(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}},
               {"action": "tool", "tool": "fact_check",
                "arguments": {"query": "cat facts"}},
               {"action": "deliver", "text": "готово", "reply_to": 55}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        targets={"addressed_user_id": 4242},
        preview={"what": "Сделать картинку", "who": "Лёха",
                 "when": "через минуту", "end": "после доставки"})
    order, grant, ref = await _make_task(stack, plan)
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref))
    assert directive is not None and directive.state == "active"
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="t1")
    # Not due yet.
    assert (await runner.run_due(now=NOW.timestamp() + 30)) == []
    due = await runner.run_due(now=NOW.timestamp() + 61)
    assert due and due[0].steps_run == 3
    assert [c[0]["action"] for c in executor.calls] == [
        "tool", "tool", "deliver"]
    assert executor.calls[0][1].targets["addressed_user_id"] == 4242
    assert executor.calls[2][1].chat_id == CHAT


@pytest.mark.asyncio
async def test_ten_step_sequence_is_generic_sender_receipts(tmp_path):
    """A01 in-process: a ten-message plan is data, not a count handler.

    The same real order/store/directive chain runs ten ``deliver`` steps; the
    server never recognizes numerals or a scenario, it only iterates the
    frozen plan. Each send returns a real receipt the later steps could ref.
    """
    stack = await Stack(tmp_path).init()
    steps = [{"action": "deliver", "text": str(number)}
             for number in range(1, 11)]
    plan = _task_plan(
        steps=steps, trigger={"kind": "at",
                              "at": int(NOW.timestamp()) + 60})
    order, grant, ref = await _make_task(stack, plan)
    sent: list[tuple] = []

    async def sender(chat_id, text, reply_to):
        sent.append((int(chat_id), text, reply_to))
        return 10_000 + len(sent)

    executor = managed_directives.build_tool_executor(
        None, None, sender=sender)
    result = await managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="ten").run_due(
        now=NOW.timestamp() + 61)
    assert result and result[0].steps_run == 10
    assert [text for _chat, text, _reply in sent] == [
        str(number) for number in range(1, 11)]
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref))
    assert directive is not None and directive.state == "completed"


@pytest.mark.asyncio
async def test_task_periodic_and_event_triggers_execute(tmp_path):
    stack = await Stack(tmp_path).init()
    periodic = _task_plan(
        steps=[{"action": "deliver", "text": "тик"}],
        trigger={"kind": "interval", "every": 60,
                 "until": int(NOW.timestamp()) + 200},
        limits={"max_runs": 2})
    order1, grant1, ref1 = await _make_task(stack, periodic)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="t2")
    await runner.run_due(now=NOW.timestamp() + 61)
    await runner.run_due(now=NOW.timestamp() + 122)
    assert len(executor.calls) == 2
    assert (await managed_directives.get_directive(
        stack.db, _directive_id(ref1))).run_count == 2

    event_plan = _task_plan(
        steps=[{"action": "deliver", "text": "событие"}],
        trigger={"kind": "event", "event": "message", "user_id": 777,
                 "text_contains": "слово"},
        limits={"max_runs": 1},
        expires_at=int(NOW.timestamp()) + 3600)
    order2, grant2, ref2 = await _make_task(stack, event_plan, buyer=BUYER2,
                                            chat=CHAT2)
    notified = await managed_directives.notify_event(
        stack.db, {"event_key": "e1", "chat_id": CHAT2, "user_id": 777,
                   "message_id": 9, "text": "нужное слово"},
        now=NOW.timestamp() + 10)
    assert notified.scheduled
    await runner.run_due(now=NOW.timestamp() + 11)
    assert executor.calls[-1][0]["text"] == "событие"


@pytest.mark.asyncio
async def test_deliver_uses_confirmed_reply_target(tmp_path):
    """A confirmed reply target is not dropped by the delivery step."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        targets={"reply_to_message_id": 77})
    _order, _grant, _ref = await _make_task(stack, plan)
    sent: list[tuple] = []

    async def sender(chat_id, text, reply_to):
        sent.append((int(chat_id), text, reply_to))
        return True

    executor = managed_directives.build_tool_executor(
        None, None, sender=sender)
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="deliver")
    await runner.run_due(now=NOW.timestamp() + 61)
    assert sent == [(CHAT, "готово", 77)]


@pytest.mark.asyncio
async def test_delivered_zero_duration_task_is_live_until_directive_cancel(
        tmp_path):
    """F1 durable probe: срок 0, но живая directive делает задачу stoppable."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово завтра"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 86400},
        limits={"max_runs": 1})
    order, _grant, ref = await _make_task(stack, plan)
    delivered = stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key="deliver-live", execution_ref=ref, now=NOW)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)

    assert delivered.quote.duration_seconds == 0
    assert await effect.session_live(delivered) is True
    # Старая эвристика по сроку заказа задачу не видит.
    assert shop_panel.active_orders([delivered]) == []
    assert shop_panel.stoppable_session(delivered) is False

    assert await effect.cancel(
        delivered, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON)
    assert await effect.session_live(delivered) is False
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref))
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED

    closed = stack.orders.cancel_active_session(
        delivered.order_id, expected_version=delivered.version,
        idempotency_key="panel-stop")
    assert active_session_cancelled(closed) is True
    assert shop_panel.status_text(closed) == "Отменено"
    # Идемпотентный повтор со старым expected_version не мутирует заказ.
    again = stack.orders.cancel_active_session(
        delivered.order_id, expected_version=delivered.version,
        idempotency_key="panel-stop-2")
    assert again.version == closed.version


@pytest.mark.asyncio
async def test_executing_task_without_live_directive_allows_generic_cancel(
        tmp_path):
    """F2 durable probe: окно до directive не блокирует отмену заказа."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60})
    target = {"text": "delay", "plan": plan}
    order, _grant = await stack.order(
        ProductKey.TASK, target=target, duration=0)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    assert await effect.session_live(order) is False
    cancelled = stack.orders.cancel(
        order.order_id, expected_version=order.version,
        idempotency_key="no-directive-cancel",
        reason="buyer_cancelled_from_panel", now=NOW)
    assert cancelled.status is OrderStatus.CANCELLED


class _FlakyClearOverrides(MemoryOverrides):
    def __init__(self):
        super().__init__()
        self.fail_clear = True

    async def clear(self, chat_id, **kwargs):
        if self.fail_clear:
            return False
        return await super().clear(chat_id, **kwargs)


@pytest.mark.asyncio
async def test_personality_cancel_reports_failure_while_overlay_survives(
        tmp_path):
    """F3 durable probe: сбой clear() не считается успешной остановкой."""
    stack = await Stack(tmp_path).init()
    overrides = _FlakyClearOverrides()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    order = replace(order, execution_ref=ref)

    assert await effect.session_live(order) is True
    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is False
    assert await overrides.get(CHAT) is not None
    directive = await managed_directives.get_directive(
        stack.db, ref.split(":", 1)[1])
    assert directive.state == managed_directives.STATE_CANCELLED
    # Directive терминальна, но overlay жив → повторная отмена разрешена.
    assert await effect.session_live(order) is True

    overrides.fail_clear = False
    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is True
    assert await overrides.get(CHAT) is None
    assert await effect.session_live(order) is False


@pytest.mark.asyncio
async def test_task_cancel_during_compilation_creates_no_directive(tmp_path):
    """F2 race: cancel while the compiler is held → no live directive."""
    import asyncio

    from services.shop_execution import ShopEffectFailed

    stack = await Stack(tmp_path).init()

    class GateCompiler:
        def __init__(self):
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def __call__(self, *, order, text):
            self.entered.set()
            await self.release.wait()
            return _task_plan(
                steps=[{"action": "deliver", "text": "поздно"}],
                trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
                limits={"max_runs": 1})

    compiler = GateCompiler()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "поздно"}, duration=0)
    effect = TaskEffect(
        db=stack.db, compiler=compiler, now_fn=lambda: NOW,
        order_reader=stack.store.get)
    running = asyncio.create_task(effect.handler(
        order, grant_id=grant, job_id="job", action_key="act"))
    await asyncio.wait_for(compiler.entered.wait(), timeout=2)
    cancelled = stack.orders.cancel(
        order.order_id, expected_version=order.version,
        idempotency_key="race-cancel", reason="buyer_cancelled", now=NOW)
    assert cancelled.status is OrderStatus.CANCELLED
    compiler.release.set()
    with pytest.raises(ShopEffectFailed) as err:
        await asyncio.wait_for(running, timeout=5)
    assert err.value.reason_code == "order_not_executing"
    assert await _count_directives(stack.db) == 0


@pytest.mark.asyncio
async def test_task_cancel_between_create_and_delivery_stops_directive(tmp_path):
    """F2 narrow window: cancel after create → directive is cancelled."""
    from services.shop_execution import ShopEffectFailed

    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "поздно"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "поздно", "plan": plan}, duration=0)

    class SequenceReader:
        def __init__(self):
            self.calls = 0

        def __call__(self, order_id):
            self.calls += 1
            base = stack.store.get(order_id)
            status = (OrderStatus.CANCELLED if self.calls >= 3
                      else OrderStatus.EXECUTING)
            return replace(base, status=status)

    reader = SequenceReader()
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW, order_reader=reader)
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(order, grant_id=grant, job_id="job",
                             action_key="act")
    assert err.value.reason_code == "order_not_executing"
    rows = await managed_directives.list_directives(stack.db)
    assert rows and rows[0].state == managed_directives.STATE_CANCELLED


@pytest.mark.asyncio
async def test_personality_cancel_between_apply_and_delivery_clears_overlay(
        tmp_path):
    """F2 narrow window for personality: directive cancelled + overlay gone."""
    from services.shop_execution import ShopEffectFailed

    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)

    class SequenceReader:
        def __init__(self):
            self.calls = 0

        def __call__(self, order_id):
            self.calls += 1
            base = stack.store.get(order_id)
            status = (OrderStatus.CANCELLED if self.calls >= 3
                      else OrderStatus.EXECUTING)
            return replace(base, status=status)

    reader = SequenceReader()
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW,
        order_reader=reader)
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(order, grant_id=grant, job_id="job",
                             action_key="act")
    assert err.value.reason_code == "order_not_executing"
    assert await stack.overrides.get(CHAT) is None
    rows = await managed_directives.list_directives(stack.db)
    assert rows and rows[0].state == managed_directives.STATE_CANCELLED


@pytest.mark.asyncio
async def test_task_cancel_revocation_and_emergency_stop_stop_execution(
        tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "fact_check",
                "arguments": {"query": "x"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant, ref = await _make_task(stack, plan)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    assert await effect.cancel(order, actor_user_id=1)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="t3")
    await runner.run_due(now=NOW.timestamp() + 61)
    assert executor.calls == []

    order2, grant2, ref2 = await _make_task(stack, plan, buyer=BUYER2,
                                            chat=CHAT2)
    assert await revoke_grant(stack.db, grant2, reason="test")
    await runner.run_due(now=NOW.timestamp() + 61)
    assert executor.calls == []
    directive2 = await managed_directives.get_directive(
        stack.db, _directive_id(ref2))
    assert directive2.state in ("failed", "active", "stopped")

    order3, grant3, ref3 = await _make_task(
        stack, plan, buyer=BUYER, chat=CHAT2)
    await engage_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT2), reason="test",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())
    await runner.run_due(now=NOW.timestamp() + 61)
    assert executor.calls == []
    cleared = await clear_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT2), actor_user_id=1,
        admin_verified=True, expected_generation=1, now=NOW.timestamp())
    assert cleared and not cleared.stopped


@pytest.mark.asyncio
async def test_task_restart_does_not_double_execute(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "один раз"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant, ref = await _make_task(stack, plan)
    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="t4")
    await runner.run_due(now=NOW.timestamp() + 61)
    assert len(executor.calls) == 1
    # A restarted runner sees the same durable state; nothing is due.
    restarted = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="t4-restart")
    assert await restarted.run_due(now=NOW.timestamp() + 62) == []
    assert len(executor.calls) == 1


@pytest.mark.asyncio
async def test_task_free_paid_admin_and_plan_required(tmp_path):
    # Free and admin are authorization variants of the same durable effect.
    for admin, price in ((False, 0), (True, 500)):
        case = tmp_path / f"{'admin' if admin else 'free'}_{price}"
        case.mkdir()
        stack = await Stack(
            case,
            values=settings_values(personality=0, task=price)).init()
        plan = _task_plan(
            steps=[{"action": "deliver", "text": "ok"}],
            trigger={"kind": "at", "at": int(NOW.timestamp()) + 60})
        target = {"text": "task", "plan": plan}
        order, grant = await stack.order(
            ProductKey.TASK, target=target, admin=admin, duration=0)
        assert order.quote.authorization_source.value in (
            "admin_bypass" if admin else ("zero_price" if price == 0
                                          else "stars"))
        effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
        ref = await effect.handler(
            order, grant_id=grant, job_id="j", action_key="a")
        assert ref.startswith("pending:directive:")

    case = tmp_path / "missing"
    case.mkdir()
    stack = await Stack(case).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "no plan"}, duration=0)
    effect = TaskEffect(db=stack.db, now_fn=lambda: NOW)
    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(order, grant_id=grant, job_id="j",
                             action_key="a")
    assert err.value.reason_code == "task_plan_required"


@pytest.mark.asyncio
async def test_task_compiler_seam_uses_semantic_result(tmp_path):
    stack = await Stack(tmp_path).init()

    async def compiler(*, order, text):
        assert text == "напомни через час"
        return _task_plan(
            steps=[{"action": "deliver", "text": "напоминание"}],
            trigger={"kind": "at", "at": int(NOW.timestamp()) + 3600})

    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "напомни через час"}, duration=0)
    effect = TaskEffect(db=stack.db, compiler=compiler, now_fn=lambda: NOW)
    ref = await effect.handler(order, grant_id=grant, job_id="j",
                               action_key="a")
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref))
    assert directive is not None and len(directive.steps) == 1


@pytest.mark.asyncio
async def test_grant_term_anchored_at_confirmed_payment_not_quote(tmp_path):
    """The paid grant must not expire from the frozen quote time."""
    stack = await Stack(
        tmp_path, values=settings_values(task=100)).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "напомни"}, duration=3600)
    assert order.quote.authorization_source.value == "stars"
    from services import action_grants
    stored = await action_grants.get_grant(stack.db, grant)
    assert stored is not None and stored.expires_at is not None
    # Payment is confirmed at NOW+1min (see Stack.order).  A quote-anchored
    # grant would be 60 s shorter than the confirmed activation term.
    assert int(stored.expires_at) == int(
        (NOW + timedelta(minutes=1)).timestamp()) + 3600
    assert int(stored.expires_at) != int(NOW.timestamp()) + 3600


@pytest.mark.asyncio
async def test_grants_include_managed_directive_capability(tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "x"}, duration=3600)
    from services import action_grants
    stored = await action_grants.get_grant(stack.db, grant)
    assert stored is not None
    assert "managed_directive" in stored.capabilities
    assert "shop_core_override" in stored.capabilities


# ---------------------------------------------------------------------------
# Real worker/registry path (the only scheduler: task_jobs + shop worker)
# ---------------------------------------------------------------------------

async def _worker_stack(stack):
    from services.shop_execution import (
        ShopEffectRegistry, ShopOrderExecuteWorker,
    )
    from services.shop_runtime import TaskJobExecutionQueue

    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: NOW)
    return queue, effects, worker


@pytest.mark.asyncio
async def test_personality_effect_runs_through_real_worker(tmp_path, monkeypatch):
    stack = await Stack(tmp_path).init()
    _on_core_override(monkeypatch, stack.overrides)
    text = "Ты бодрый радиоведущий, споришь о музыке."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    later = PersonalityEffect(
        db=stack.db, overrides=stack.overrides,
        now_fn=lambda: NOW + timedelta(hours=2))
    worker._extra_maintainers = (later.maintain,)
    try:
        job_id = await queue.enqueue(stack.store.get(order.order_id), grant)
        assert job_id
        results = await worker.tick()
        assert results and results[0].status == "completed"
        assert results[0].executed is True
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.execution_ref.startswith("directive:")
        core = await prompt_composer.resolve_core_ref(CHAT)
        assert core.source == "temporary" and core.text == text
        # A second tick/restart must not apply or execute anything twice.
        assert await worker.tick() == []
        assert await _count_directives(stack.db) == 1
        # The worker's maintenance hook restores the ordinary Core on expiry.
        outcome = await worker.maintain()
        assert outcome["extra_0"]
        assert await stack.overrides.get(CHAT) is None
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            != "temporary"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_indefinite_personality_tariff_executes_survives_and_cancels(
        tmp_path, monkeypatch):
    """SDC-R2-01: a sold indefinite personality is a real durable obligation.

    Through the real order/Stars/grant/queue/worker/effect path: the quote
    carries ``indefinite`` (duration 0), the grant has no expiry, the managed
    directive is a manual session with ``expires_at=None``, the overlay has no
    expiry, a far-future maintenance cycle leaves it running, and an explicit
    cancel ends it. No 366-day/far-future stand-in is used anywhere.
    """
    stack = await Stack(tmp_path, values=_indefinite_values()).init()
    _ensure_claim_schema(tmp_path / "shop.db")
    _on_core_override(monkeypatch, stack.overrides)
    text = "Ты вечный архивариус."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=None,
        tier_id="forever")
    quote = order.quote
    assert quote is not None
    assert quote.duration_seconds == 0
    assert quote.terms["indefinite"] is True
    assert quote.terms["tier_id"] == "forever"

    from services import action_grants, shop_claims
    stored = await action_grants.get_grant(stack.db, grant)
    assert stored is not None and stored.expires_at is None
    claim = next(c for c in stack.store.claims_for_order(order.order_id)
                 if c.resource_key == shop_claims.personality_key(CHAT))
    assert claim.active_until == shop_claims.CLAIM_NO_EXPIRY

    # Safety gate: the manual (no-expiry) trigger cannot be created by an
    # ordinary caller; only the gated indefinite executor path may request it.
    gated = await managed_directives.create_directive(
        stack.db, owner_user_id=BUYER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": managed_directives.TRIGGER_MANUAL},
        grant_id=grant, source_text=text,
        source_kind=managed_directives.SOURCE_SHOP_ORDER,
        order_id=order.order_id, now=NOW)
    assert gated.ok is False
    assert gated.reason_code == managed_directives.REASON_DIRECTIVE_UNBOUNDED
    assert await _count_directives(stack.db) == 0

    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        assert results[0].executed is True
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.execution_ref.startswith("directive:")
        directive = await managed_directives.get_directive(
            stack.db, delivered.execution_ref.split(":", 1)[1])
        assert directive is not None
        assert directive.expires_at is None
        assert directive.trigger == {"kind": managed_directives.TRIGGER_MANUAL}
        overlay = await stack.overrides.get(CHAT)
        assert overlay is not None and overlay["expires_at"] is None
        core = await prompt_composer.resolve_core_ref(CHAT)
        assert core.source == "temporary" and core.text == text
        assert await effect.session_live(delivered) is True

        # Restart + far-future maintenance: the indefinite session must not
        # expire or be cleared (there is no fabricated end date).
        later = PersonalityEffect(
            db=stack.db, overrides=stack.overrides,
            now_fn=lambda: NOW + timedelta(days=3650))
        assert await later.maintain() == []
        assert (await stack.overrides.get(CHAT))["core_text"] == text
        assert await later.session_live(delivered) is True
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"
        assert await worker.tick() == []
        assert await _count_directives(stack.db) == 1

        # Explicit cancel removes the live effect and the durable session.
        assert await later.cancel(delivered, actor_user_id=BUYER)
        assert await stack.overrides.get(CHAT) is None
        cancelled = await managed_directives.get_directive(
            stack.db, directive.directive_id)
        assert cancelled is not None
        assert cancelled.state == managed_directives.STATE_CANCELLED
        assert await later.session_live(stack.store.get(order.order_id)) \
            is False
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            != "temporary"

        # The normal buyer-stop record also releases the no-expiry claim, so a
        # cancelled indefinite session cannot keep occupying the chat slot.
        fresh = stack.store.get(order.order_id)
        stack.orders.cancel_active_session(
            fresh.order_id, expected_version=fresh.version,
            idempotency_key="stop-indefinite",
            reason=ACTIVE_SESSION_CANCELLED_REASON,
            now=NOW + timedelta(minutes=5))
        released = next(
            c for c in stack.store.claims_for_order(order.order_id)
            if c.resource_key == shop_claims.personality_key(CHAT))
        assert released.state is shop_claims.ClaimState.RELEASED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_cancelled_indefinite_session_frees_slot_and_allows_rebuy(
        tmp_path, monkeypatch):
    """SDC-R3-01: stopping an indefinite personality releases the chat slot.

    Through the real durable order/claim/store path: before the buyer stop both
    the legacy slot reader and the claim-port fallback report the chat occupied,
    and ``forever`` is not purchasable; after ``cancel_active_session`` the
    released no-expiry claim plus the skipped stopped order make the slot
    available with ``free_at=None``, ``evaluate(tier_id="forever")`` sells, and
    a second indefinite order is genuinely quoted.
    """
    from services.shop_context import (
        AccessSnapshot,
        ClaimContextPort,
        ShopContextProvider,
        StoreSlotPort,
    )

    stack = await Stack(tmp_path, values=_indefinite_values()).init()
    _ensure_claim_schema(tmp_path / "shop.db")
    _on_core_override(monkeypatch, stack.overrides)
    text = "Ты вечный архивариус."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=None,
        tier_id="forever")
    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    far_future = NOW + timedelta(days=3650)
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED

        class _Access:
            async def snapshot(self, user_id, chat_id):
                return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))

        class _Vote:
            async def available(self, chat_id):
                return True

        class _Effects:
            def available(self, product_key):
                return True

        legacy = StoreSlotPort(stack.store)
        claim_slot = ClaimContextPort(
            stack.store, legacy=legacy, now_fn=lambda: far_future)
        provider = ShopContextProvider(
            catalog=stack.catalog, access_port=_Access(),
            slot_port=claim_slot, vote_port=_Vote(), effects=_Effects(),
            now_fn=lambda: far_future)

        # Before the stop the live indefinite session owns the chat slot.
        before_legacy = await legacy.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=far_future)
        before_claim = await claim_slot.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=far_future)
        before_offer = await provider.context_for_offer(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            target={"text": text}, now=far_future)
        assert before_legacy.available is False
        assert before_legacy.reason == "slot_occupied"
        assert before_claim.available is False
        # personality and personality_vote share the chat slot key.
        before_vote = await claim_slot.slot_state(
            product_key=ProductKey.PERSONALITY_VOTE, chat_id=CHAT,
            now=far_future)
        assert before_vote.available is False
        assert before_offer.slot_available is False
        before_offer_eval = stack.catalog.evaluate(
            ProductKey.PERSONALITY, before_offer, tier_id="forever")
        assert before_offer_eval.can_purchase is False
        assert UnavailableReason.SLOT_OCCUPIED in before_offer_eval.reasons

        fresh = stack.store.get(order.order_id)
        stack.orders.cancel_active_session(
            fresh.order_id, expected_version=fresh.version,
            idempotency_key="stop-indefinite-slot",
            reason=ACTIVE_SESSION_CANCELLED_REASON,
            now=NOW + timedelta(minutes=5))
        stopped = stack.store.get(order.order_id)
        assert active_session_cancelled(stopped) is True

        after_legacy = await legacy.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=far_future)
        after_claim = await claim_slot.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=far_future)
        after_offer = await provider.context_for_offer(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            target={"text": text}, now=far_future)
        assert after_legacy.available is True
        assert after_legacy.free_at is None
        assert after_legacy.reason != "slot_occupied"
        assert after_claim.available is True
        assert after_claim.free_at is None
        after_vote = await claim_slot.slot_state(
            product_key=ProductKey.PERSONALITY_VOTE, chat_id=CHAT,
            now=far_future)
        assert after_vote.available is True
        assert after_vote.free_at is None
        assert after_offer.slot_available is True
        after_offer_eval = stack.catalog.evaluate(
            ProductKey.PERSONALITY, after_offer, tier_id="forever")
        assert after_offer_eval.can_purchase is True
        assert UnavailableReason.SLOT_OCCUPIED not in after_offer_eval.reasons

        # A real second purchase can now be quoted on the freed slot.
        draft = stack.orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.PERSONALITY,
            chat_id=CHAT, now=far_future)
        quoted = stack.orders.freeze_quote(
            draft.order_id, context=after_offer,
            expected_version=draft.version, idempotency_key="rebuy-quote",
            duration_seconds=None, tier_id="forever", now=far_future)
        assert quoted.quote is not None
        assert quoted.quote.terms["indefinite"] is True
        assert quoted.quote.terms["tier_id"] == "forever"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_indefinite_quote_passes_invoice_and_precheckout_validation(
        tmp_path):
    """The frozen tier id selects the indefinite tariff, not duration 0.

    Both the service invoice re-validation and the Stars pre-checkout used to
    re-evaluate with ``duration_seconds=0`` only and reject a sold indefinite
    order with ``invalid_tier``. The quote's stable tier id must be carried.
    """
    from services.stars_payments import (
        PreCheckoutRequest,
        encode_invoice_payload,
        validate_pre_checkout,
    )

    stack = await Stack(tmp_path, values=_indefinite_values()).init()
    try:
        draft = stack.orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.PERSONALITY,
            chat_id=CHAT, now=NOW)
        context = OfferContext(
            chat_id=CHAT, target={"text": "Ты вечный архивариус."})
        quoted = stack.orders.freeze_quote(
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key="quote", duration_seconds=None,
            tier_id="forever", now=NOW)
        awaiting = stack.orders.begin_checkout(
            quoted.order_id, expected_version=quoted.version,
            idempotency_key="checkout", now=NOW)
        assert awaiting.quote is not None
        assert awaiting.quote.duration_seconds == 0

        # Control: duration alone cannot select an indefinite tariff (there is
        # no finite tier with duration 0). The frozen tier id is required, so
        # this test fails if the validation seam drops it again.
        duration_only = stack.catalog.evaluate(
            ProductKey.PERSONALITY, context, duration_seconds=0)
        assert duration_only.can_purchase is False
        assert UnavailableReason.INVALID_TIER in duration_only.reasons

        # Invoice re-validation uses the same real offer path.
        stack.service._validate_offer_context(quoted, context)

        payload = encode_invoice_payload(
            order_id=awaiting.order_id, nonce=awaiting.quote.nonce,
            amount_xtr=awaiting.quote.actual_price_xtr, secret=SECRET)
        approval = validate_pre_checkout(
            PreCheckoutRequest(
                pre_checkout_query_id="pc", payer_user_id=BUYER,
                currency="XTR", total_amount=awaiting.quote.actual_price_xtr,
                invoice_payload=payload),
            order=awaiting, catalog=stack.catalog, secret=SECRET,
            context=context, now=NOW)
        assert approval.order_id == awaiting.order_id
        assert approval.amount_xtr == 100
    finally:
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_worker_cancels_personality_when_cancel_lands_in_checkpoint(
        tmp_path):
    """Cancel during the worker checkpoints still clears the live overlay."""
    from services.shop_execution import CHECKPOINT_EFFECT_DONE

    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW,
        order_reader=stack.store.get)
    effects.register(ProductKey.PERSONALITY, effect.handler,
                     cancel=effect.cancel)
    original = worker._save_checkpoint
    state = {"cancelled": False}

    async def cancel_in_checkpoint(job_id, cursor, fencing_token):
        if cursor == CHECKPOINT_EFFECT_DONE and not state["cancelled"]:
            fresh = stack.store.get(order.order_id)
            stack.orders.cancel(
                fresh.order_id, expected_version=fresh.version,
                idempotency_key="race-checkpoint", reason="buyer_cancelled",
                now=NOW)
            state["cancelled"] = True
        return await original(job_id, cursor, fencing_token)

    worker._save_checkpoint = cancel_in_checkpoint
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert state["cancelled"] is True
        assert results and results[0].status == "failed"
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        rows = await managed_directives.list_directives(stack.db)
        assert rows and rows[0].state == managed_directives.STATE_CANCELLED
        assert await stack.overrides.get(CHAT) is None
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_worker_cancels_task_when_cancel_lands_in_checkpoint(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "поздно"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "поздно", "plan": plan}, duration=0)
    queue, effects, worker = await _worker_stack(stack)
    effect = TaskEffect(
        db=stack.db, now_fn=lambda: NOW, order_reader=stack.store.get)
    effects.register(ProductKey.TASK, effect.handler, cancel=effect.cancel)
    original = worker._save_checkpoint
    state = {"cancelled": False}

    async def cancel_in_checkpoint(job_id, cursor, fencing_token):
        if cursor.startswith("effect_pending:") and not state["cancelled"]:
            fresh = stack.store.get(order.order_id)
            stack.orders.cancel(
                fresh.order_id, expected_version=fresh.version,
                idempotency_key="race-checkpoint", reason="buyer_cancelled",
                now=NOW)
            state["cancelled"] = True
        return await original(job_id, cursor, fencing_token)

    worker._save_checkpoint = cancel_in_checkpoint
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert state["cancelled"] is True
        assert results and results[0].status == "failed"
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        rows = await managed_directives.list_directives(stack.db)
        assert rows and rows[0].state == managed_directives.STATE_CANCELLED
        executor = RecordingExecutor()
        runner = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="race")
        await runner.run_due(now=NOW.timestamp() + 3600)
        assert executor.calls == []
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_worker_cancels_task_cancelled_inside_handler_checkpoint(
        tmp_path):
    """Cancel during the handler's own produced-checkpoint is fenced there."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "поздно"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "поздно", "plan": plan}, duration=0)
    queue, effects, worker = await _worker_stack(stack)
    effect = TaskEffect(
        db=stack.db, now_fn=lambda: NOW, order_reader=stack.store.get)
    effects.register(ProductKey.TASK, effect.handler, cancel=effect.cancel)
    original = worker._save_checkpoint
    state = {"cancelled": False}

    async def cancel_in_checkpoint(job_id, cursor, fencing_token):
        if cursor.startswith("effect_produced:") and not state["cancelled"]:
            fresh = stack.store.get(order.order_id)
            stack.orders.cancel(
                fresh.order_id, expected_version=fresh.version,
                idempotency_key="race-produced", reason="buyer_cancelled",
                now=NOW)
            state["cancelled"] = True
        return await original(job_id, cursor, fencing_token)

    worker._save_checkpoint = cancel_in_checkpoint
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert state["cancelled"] is True
        assert results and results[0].status == "failed"
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        rows = await managed_directives.list_directives(stack.db)
        assert rows and rows[0].state == managed_directives.STATE_CANCELLED
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_worker_cancels_personality_with_205_historical_directives(
        tmp_path):
    """BLK-R4-01: a 200-oldest chat window must not hide the new directive."""
    from services.shop_execution import CHECKPOINT_EFFECT_DONE

    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)
    await _seed_historical_directives(stack, 205)
    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW,
        order_reader=stack.store.get)
    effects.register(ProductKey.PERSONALITY, effect.handler,
                     cancel=effect.cancel)
    original = worker._save_checkpoint
    state = {"cancelled": False}

    async def cancel_in_checkpoint(job_id, cursor, fencing_token):
        if cursor == CHECKPOINT_EFFECT_DONE and not state["cancelled"]:
            fresh = stack.store.get(order.order_id)
            stack.orders.cancel(
                fresh.order_id, expected_version=fresh.version,
                idempotency_key="race-205-personality",
                reason="buyer_cancelled", now=NOW)
            state["cancelled"] = True
        return await original(job_id, cursor, fencing_token)

    worker._save_checkpoint = cancel_in_checkpoint
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert state["cancelled"] is True
        assert results and results[0].status == "failed"
        assert "effect_live" not in results[0].reason
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        assert await stack.overrides.get(CHAT) is None
        assert await effect.session_live(stack.store.get(order.order_id)) \
            is False
        directives = await managed_directives.list_by_order(
            stack.db, order.order_id)
        assert len(directives) == 1
        assert directives[0].state == managed_directives.STATE_CANCELLED
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_worker_cancels_task_with_205_historical_directives(tmp_path):
    """BLK-R4-01: the task directive is found by order id, not a chat window."""
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "поздно"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "поздно", "plan": plan}, duration=0)
    await _seed_historical_directives(stack, 205)
    queue, effects, worker = await _worker_stack(stack)
    effect = TaskEffect(
        db=stack.db, now_fn=lambda: NOW, order_reader=stack.store.get)
    effects.register(ProductKey.TASK, effect.handler, cancel=effect.cancel)
    original = worker._save_checkpoint
    state = {"cancelled": False}

    async def cancel_in_checkpoint(job_id, cursor, fencing_token):
        if cursor.startswith("effect_pending:") and not state["cancelled"]:
            fresh = stack.store.get(order.order_id)
            stack.orders.cancel(
                fresh.order_id, expected_version=fresh.version,
                idempotency_key="race-205-task",
                reason="buyer_cancelled", now=NOW)
            state["cancelled"] = True
        return await original(job_id, cursor, fencing_token)

    worker._save_checkpoint = cancel_in_checkpoint
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert state["cancelled"] is True
        assert results and results[0].status == "failed"
        assert "effect_live" not in results[0].reason
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        executor = RecordingExecutor()
        runner = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="race-205")
        await runner.run_due(now=NOW.timestamp() + 3600)
        assert executor.calls == []
        directives = await managed_directives.list_by_order(
            stack.db, order.order_id)
        assert len(directives) == 1
        assert directives[0].state == managed_directives.STATE_CANCELLED
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_personality_cancel_clears_overlay_without_directive_row(
        tmp_path):
    """BLK-R4-01: the overlay is cleared by order id even with no directive."""
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)
    document = {
        "order_id": order.order_id,
        "directive_id": "md1_missing",
        "core_text": "Говори как пират",
        "expires_at": int(NOW.timestamp()) + 3600,
    }
    await stack.overrides.apply(CHAT, document)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)

    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is True
    assert await stack.overrides.get(CHAT) is None
    # Idempotent: nothing durable and no overlay is still a clean cancel.
    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is True


@pytest.mark.asyncio
async def test_personality_cancel_without_directive_never_claims_failed_clear(
        tmp_path):
    """A missing directive must not turn a failed overlay write into success."""
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Говори как пират"},
        duration=3600)
    overrides = _FlakyClearOverrides()
    await overrides.apply(CHAT, {
        "order_id": order.order_id, "directive_id": "md1_missing",
        "core_text": "Говори как пират",
        "expires_at": int(NOW.timestamp()) + 3600,
    })
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)

    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is False
    assert await overrides.get(CHAT) is not None
    overrides.fail_clear = False
    assert await effect.cancel(
        order, actor_user_id=BUYER, actor_source="shop_panel",
        reason=ACTIVE_SESSION_CANCELLED_REASON) is True
    assert await overrides.get(CHAT) is None


@pytest.mark.asyncio
async def test_task_effect_runs_through_real_worker(tmp_path):
    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово", "reply_to": 55}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        limits={"max_runs": 1},
        targets={"addressed_user_id": 4242})
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "напомни", "plan": plan}, duration=0)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.TASK, TaskEffect(
        db=stack.db, now_fn=lambda: NOW).handler)
    try:
        job_id = await queue.enqueue(stack.store.get(order.order_id), grant)
        assert job_id
        results = await worker.tick()
        assert results and results[0].status == "completed"
        # Plan creation is not delivery: the order is honestly scheduled.
        scheduled = stack.store.get(order.order_id)
        assert scheduled.status is OrderStatus.EXECUTING
        assert scheduled.execution_ref.startswith("pending:directive:")
        directive = await managed_directives.get_directive(
            stack.db, _directive_id(scheduled.execution_ref))
        assert directive is not None and directive.state == "active"
        executor = RecordingExecutor()
        runner = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="worker-task",
            settlement=worker.settle_directive)
        assert await runner.run_due(now=NOW.timestamp() + 30) == []
        await runner.run_due(now=NOW.timestamp() + 61)
        assert [c[0]["action"] for c in executor.calls] == ["deliver"]
        assert executor.calls[0][1].targets["addressed_user_id"] == 4242
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.execution_ref.startswith("directive:")
        # A restarted runner sees nothing due and executes nothing twice.
        restarted = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="worker-task-restart",
            settlement=worker.settle_directive)
        assert await restarted.run_due(now=NOW.timestamp() + 62) == []
        assert len(executor.calls) == 1
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# Human previews
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_personality_preview_is_human_readable(tmp_path):
    from services.shop_personality_effect import preview as personality_preview

    stack = await Stack(tmp_path).init()
    text = "Ты строгий редактор, говоришь коротко и по делу."
    order, _grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    view = personality_preview(order)
    assert view["product"] == "personality"
    assert view["character"] == text
    assert "чате" in view["scope"]
    assert view["term_seconds"] == 3600
    assert view["term_label"]
    assert view["price_xtr"] == 0
    assert "срок" in view["conditions"].lower()


@pytest.mark.asyncio
async def test_personality_saved_price_is_used_and_applied(tmp_path):
    from services.shop_personality_effect import preview as personality_preview

    stack = await Stack(
        tmp_path,
        values=settings_values(personality=50, task=0)).init()
    text = "Говори как капитан дальнего плавания."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    assert order.quote.authorization_source.value == "stars"
    assert order.quote.actual_price_xtr == 50
    assert personality_preview(order)["price_xtr"] == 50
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    assert ref.startswith("directive:")


@pytest.mark.asyncio
async def test_task_preview_reports_what_who_when_end_price(tmp_path):
    from services.shop_task_effect import preview as task_preview

    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "готово"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        targets={"addressed_user_id": 4242},
        preview={"what": "Напомнить о встрече", "who": "Лёха",
                 "when": "через минуту", "end": "после доставки"})
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "напомни", "plan": plan},
        duration=0)
    view = task_preview(order, plan)
    assert view["what"] == "Напомнить о встрече"
    assert view["who"] == "Лёха"
    assert view["when"] == "через минуту"
    assert view["end_condition"] == "после доставки"
    assert view["price_xtr"] == 0
    assert view["conditions"]

    # No technical numeric id is shown when the plan has no human "who".
    anonymized = task_preview(order, {**plan, "preview": {"what": "x"}})
    assert anonymized["who"] == "Участник"
    assert "4242" not in str(anonymized.values())


# ---------------------------------------------------------------------------
# Free-text task compiler (existing LLM/action runtime, no phrase tables)
# ---------------------------------------------------------------------------

TOOLS = [
    {"type": "function", "function": {
        "name": "execute_web_search",
        "parameters": {"properties": {"query": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "generate_image",
        "parameters": {"properties": {"prompt": {"type": "string"}}}}},
]

FAR_FUTURE = 4102444800  # 2100-01-01, safely after the test process clock


class ScriptedLLM:
    def __init__(self, payload):
        import json
        self.raw = payload if isinstance(payload, str) else json.dumps(
            payload, ensure_ascii=False)
        self.calls = []

    async def generate(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return self.raw


async def _tools_provider(_chat_id):
    return TOOLS


@pytest.mark.asyncio
async def test_task_free_text_compiles_and_executes(tmp_path):
    import json
    from services.shop_task_plan import build_llm_compiler

    stack = await Stack(tmp_path).init()
    payload = {
        "steps": [
            {"action": "tool", "tool": "generate_image",
             "arguments": {"prompt": "кот в шляпе"}},
            {"action": "deliver", "text": "Готово, держи кота.",
             "reply_to": 77},
        ],
        "trigger": {"kind": "at", "at": FAR_FUTURE},
        "limits": {"max_runs": 1},
        "targets": {"addressed_user_id": 4242},
        "preview": {"what": "Сделать картинку", "who": "Лёха",
                    "when": "в назначенный срок", "end": "после доставки"},
    }
    llm = ScriptedLLM(json.dumps(payload, ensure_ascii=False))
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай картинку кота"},
        duration=0)
    effect = TaskEffect(
        db=stack.db,
        compiler=build_llm_compiler(llm, tools_provider=_tools_provider))
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    assert llm.calls, "the existing LLM runtime must be used for free text"
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref))
    assert directive is not None and directive.state == "active"
    assert [s["action"] for s in directive.steps] == ["tool", "deliver"]
    assert directive.steps[0]["tool"] == "generate_image"
    assert directive.steps[1]["reply_to"] == 77
    assert directive.targets["addressed_user_id"] == 4242
    assert directive.targets["preview"]["what"] == "Сделать картинку"

    executor = RecordingExecutor()
    runner = managed_directives.DirectiveRunner(
        stack.db, executor=executor, worker_id="compiled")
    await runner.run_due(now=FAR_FUTURE + 1)
    assert [c[0]["action"] for c in executor.calls] == ["tool", "deliver"]
    assert executor.calls[0][1].source_text == "сделай картинку кота"


@pytest.mark.asyncio
async def test_task_plan_default_expiry_starts_at_activation(tmp_path):
    """A compiler-produced bound uses activation, not quote freeze."""
    from services.shop_task_plan import compile_plan

    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "тик"}, duration=3600)
    activation_ts = int((NOW + timedelta(minutes=10)).timestamp())
    payload = {
        "steps": [{"action": "deliver", "text": "тик"}],
        "trigger": {"kind": "interval", "every": 60},
        "limits": {"max_runs": 2},
    }
    plan = await compile_plan(
        llm=ScriptedLLM(payload), order=order, text="тик", tools=TOOLS,
        now=activation_ts)
    assert plan is not None
    assert plan["expires_at"] == activation_ts + 3600
    assert plan["expires_at"] != int(NOW.timestamp()) + 3600


@pytest.mark.asyncio
async def test_task_compiler_retry_keeps_one_directive(tmp_path):
    """A non-deterministic compiler must not create a second plan on retry."""
    import json
    from services.shop_task_plan import build_llm_compiler

    stack = await Stack(tmp_path).init()
    first = {
        "steps": [{"action": "deliver", "text": "первый план"}],
        "trigger": {"kind": "at", "at": FAR_FUTURE},
    }
    second = {
        "steps": [{"action": "deliver", "text": "другой план"}],
        "trigger": {"kind": "at", "at": FAR_FUTURE + 10},
    }
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай что-то"}, duration=0)
    effect1 = TaskEffect(
        db=stack.db,
        compiler=build_llm_compiler(
            ScriptedLLM(json.dumps(first, ensure_ascii=False)),
            tools_provider=_tools_provider))
    ref1 = await effect1.handler(
        order, grant_id=grant, job_id="j1", action_key="a1")
    effect2 = TaskEffect(
        db=stack.db,
        compiler=build_llm_compiler(
            ScriptedLLM(json.dumps(second, ensure_ascii=False)),
            tools_provider=_tools_provider))
    ref2 = await effect2.handler(
        order, grant_id=grant, job_id="j2", action_key="a2")
    assert ref1 == ref2
    assert await _count_directives(stack.db) == 1
    directive = await managed_directives.get_directive(
        stack.db, _directive_id(ref1))
    assert directive.steps[0]["text"] == "первый план"


@pytest.mark.asyncio
async def test_task_compiler_invalid_plans_fail_before_side_effects(tmp_path):
    import json
    from services.shop_execution import ShopEffectFailed
    from services.shop_task_plan import build_llm_compiler

    stack = await Stack(tmp_path).init()
    cases = {
        "unknown_tool": {
            "steps": [{"action": "tool", "tool": "delete_everything",
                       "arguments": {}}],
            "trigger": {"kind": "at", "at": FAR_FUTURE}},
        "unbounded_interval": {
            "steps": [{"action": "deliver", "text": "тик"}],
            "trigger": {"kind": "interval", "every": 60}},
        "past_at": {
            "steps": [{"action": "deliver", "text": "поздно"}],
            "trigger": {"kind": "at", "at": 1}},
        "malformed": "{not json",
    }
    for name, payload in cases.items():
        order, grant = await stack.order(
            ProductKey.TASK, target={"text": f"задача {name}"}, duration=0)
        llm = ScriptedLLM(payload if isinstance(payload, str)
                          else json.dumps(payload, ensure_ascii=False))
        effect = TaskEffect(
            db=stack.db,
            compiler=build_llm_compiler(
                llm, tools_provider=_tools_provider))
        with pytest.raises(ShopEffectFailed) as err:
            await effect.handler(order, grant_id=grant, job_id="j",
                                 action_key="a")
        assert err.value.reason_code == "task_compiler_failed"
        assert await _count_directives(stack.db) == 0


def test_task_plan_accepts_periodic_and_event_with_real_bounds():
    from services.shop_task_plan import parse_plan

    allowed = {"execute_web_search", "generate_image"}
    periodic = parse_plan(
        {"steps": [{"action": "deliver", "text": "тик"}],
         "trigger": {"kind": "interval", "every": 60,
                     "until": int(NOW.timestamp()) + 600},
         "limits": {"max_runs": 3}},
        allowed_tools=allowed, now=int(NOW.timestamp()))
    assert periodic is not None
    assert periodic["trigger"]["kind"] == "interval"
    assert periodic["limits"]["max_runs"] == 3

    event = parse_plan(
        {"steps": [{"action": "tool", "tool": "execute_web_search",
                    "arguments": {"query": "x"}}],
         "trigger": {"kind": "event", "event": "message",
                     "text_contains": "слово"},
         "expires_at": int(NOW.timestamp()) + 3600},
        allowed_tools=allowed, now=int(NOW.timestamp()))
    assert event is not None
    assert event["trigger"]["kind"] == "event"
    assert event["expires_at"] == int(NOW.timestamp()) + 3600


# ---------------------------------------------------------------------------
# Production chat_params overlay store (single writer, CAS, ownership)
# ---------------------------------------------------------------------------

class FakeChatParamsCache:
    def __init__(self, root=None):
        self.root = dict(root or {})
        self.updated_at = "2026-12-04T12:00:00+00:00"

    async def get_chat_params(self, chat_id):
        return dict(self.root)

    async def get_chat_params_full(self, chat_id):
        return dict(self.root), self.updated_at


class FakePG:
    def __init__(self):
        self.pool = object()


@pytest.mark.asyncio
async def test_personality_overlay_uses_chat_params_single_writer(
        tmp_path, monkeypatch):
    from services import chat_params
    from services.shop_personality_effect import (
        ChatParamsPersonalityStore, build_override,
    )

    stack = await Stack(tmp_path).init()
    cache = FakeChatParamsCache({"overrides": {"other.key": {"x": 1}}})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    writes = []

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None):
        writes.append((chat_id, dict(patch), expected_updated_at))
        root = dict(cache.root)
        for key, value in (patch or {}).items():
            root[key] = value
        cache.root = root

    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        doc = build_override(order_id="o1", directive_id="d1",
                             core_text="характер", expires_at=2 ** 40,
                             revision=1, chat_id=CHAT)
        assert await store.apply(CHAT, doc)
        assert writes and writes[0][0] == CHAT
        assert writes[0][2] == "2026-12-04T12:00:00+00:00"
        stored = await store.get(CHAT)
        assert stored["core_text"] == "характер"
        # The unrelated override survives the single-writer patch.
        assert "other.key" in cache.root["overrides"]
        # A different order's session is not ours to clear.
        assert await store.clear(CHAT, order_id="o2", directive_id="d1")
        assert await store.get(CHAT) is not None
        assert await store.clear(CHAT, order_id="o1", directive_id="d1")
        assert await store.get(CHAT) is None
        assert "other.key" in cache.root["overrides"]
    finally:
        chat_params.set_chat_params_cache(prev)


@pytest.mark.asyncio
async def test_personality_overlay_creates_missing_profile_once(
        tmp_path, monkeypatch):
    """A chat without a profile row is provisioned via the canonical helper."""
    from services import chat_params
    from services.shop_personality_effect import (
        ChatParamsPersonalityStore, build_override,
    )

    stack = await Stack(tmp_path).init()
    cache = FakeChatParamsCache({})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    ensured: list[tuple[int, bool]] = []
    calls = {"n": 0}

    async def fake_ensure(chat_id, *, dm, pg=None):
        ensured.append((int(chat_id), bool(dm)))
        cache.updated_at = "2026-12-04T12:00:01+00:00"
        return True

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise chat_params.ChatParamsConflict(int(chat_id), None)
        cache.root = dict(patch)
        cache.updated_at = "2026-12-04T12:00:02+00:00"

    monkeypatch.setattr(chat_params, "ensure_scope_profile", fake_ensure)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        doc = build_override(order_id="o1", directive_id="d1",
                             core_text="характер", expires_at=2 ** 40,
                             revision=1, chat_id=CHAT)
        assert await store.apply(CHAT, doc)
        assert ensured == [(CHAT, False)]
        assert (await store.get(CHAT))["core_text"] == "характер"
    finally:
        chat_params.set_chat_params_cache(prev)


def test_task_plan_prompt_is_registered_and_audit_visible():
    """EVOL-016/§5: the compiler system prompt is a declared/versioned block."""
    import pathlib

    from services import prompt_registry as pr

    pr.reset_cache()
    spec = pr.block("shop.task_plan")
    assert spec is not None
    assert spec.code_source == \
        "services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT"
    assert spec.scope == "code" and spec.pg_key is None
    text = pr.factory_text("shop.task_plan")
    assert text and len(text) == pr.factory_chars("shop.task_plan")
    label, seal = pr.FACTORY_REVISION_SEALS["shop.task_plan"]
    assert pr.FACTORY_REVISION_LABELS["shop.task_plan"] == label
    assert seal == pr.sha12(text)

    root = pathlib.Path(__file__).resolve().parent.parent
    # The audit heuristic must actually SEE the constant (this is the exact
    # gap R1-F2 found: a SYSTEM value whose first line was short).
    every = pr.audit_unregistered_prompt_constants(
        root, blocks=[], allowlist={})
    assert any(p["attr"] == "SHOP_TASK_PLAN_SYSTEM_PROMPT"
               for p in every), every
    outside = pr.audit_unregistered_prompt_constants(root)
    assert not any(p["attr"] == "SHOP_TASK_PLAN_SYSTEM_PROMPT"
                   for p in outside), outside


def test_shop_worker_timeout_hint_extends_for_task_compiler():
    from services.shop_execution import ShopEffectRegistry
    from services.shop_task_effect import TASK_EFFECT_TIMEOUT_SECONDS

    async def handler(*args, **kwargs):      # pragma: no cover — identity only
        return None

    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK, handler,
                     timeout_seconds=TASK_EFFECT_TIMEOUT_SECONDS)
    assert effects.timeout_for(ProductKey.TASK) == \
        TASK_EFFECT_TIMEOUT_SECONDS > 30.0


@pytest.mark.asyncio
async def test_directive_executor_exposes_user_instruction_as_turn(tmp_path):
    """Tool steps are the user's instruction, not an autonomous turn.

    Paid/user-turn-gated tools (e.g. image generation) must see the trusted
    source text so the existing action policy can authorize the step.
    """
    from services import managed_directives as md

    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "tool", "tool": "generate_image",
                "arguments": {"prompt": "cat"}}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) + 60},
        preview={"what": "Сделай картинку кота"})
    order, grant, ref = await _make_task(stack, plan)
    seen = []

    class Router:
        async def dispatch(self, name, arguments, ctx):
            seen.append((name, arguments, ctx))
            return "OK"

    executor = md.build_tool_executor(Router(), None)
    runner = md.DirectiveRunner(stack.db, executor=executor, worker_id="q")
    await runner.run_due(now=NOW.timestamp() + 61)
    assert seen
    _, _, ctx = seen[0]
    assert ctx.query == "Сделай картинку кота"
