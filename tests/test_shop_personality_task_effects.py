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

import json
import subprocess
import sys
import textwrap
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import pytest_asyncio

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
from tests.support.grant_clock import grant_clock

NOW = datetime.now(timezone.utc).replace(microsecond=0)
CHAT = -1005778012842
CHAT2 = -1005778012843
BUYER = 7001
BUYER2 = 7002
SECRET = b"personality-task-effect-secret-0123456789"


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the calendar ``NOW`` used above.

    Order/quote/grant timestamps are fixed at ``NOW``, while
    ``action_grants._now`` otherwise reads the real wall clock; once the real
    date moved past ``NOW + duration`` every grant was already expired before
    it could be issued/consumed.  This only moves the time source, matching
    the same helper used by the union/durable grant tests.
    """
    with grant_clock(NOW):
        yield


@pytest_asyncio.fixture(autouse=True)
async def _close_stacks_after_test():
    """Release every ``Stack`` DB/store even when a test has no ``finally``.

    Without this, aiosqlite connections from untracked stacks leaked one per
    test (``closed N leaked aiosqlite connection(s)`` at session end).
    """
    yield
    while _OPEN_STACKS:
        await _OPEN_STACKS.pop().aclose()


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
    id = 42

    def __init__(self):
        self.sent = []
        self.next_message_id = 9000

    async def send_message(self, **kwargs):
        from types import SimpleNamespace
        self.sent.append(dict(kwargs))
        self.next_message_id += 1
        return SimpleNamespace(message_id=self.next_message_id)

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


_OPEN_STACKS: list["Stack"] = []


class RefusingClearOverrides(MemoryOverrides):
    """Overlay whose single-writer removal can be forced to fail."""

    def __init__(self):
        super().__init__()
        self.refuse_clear = True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = ""):
        if self.refuse_clear:
            return False
        return await super().clear(
            chat_id, order_id=order_id, directive_id=directive_id)


class CasConflictOverrides(RefusingClearOverrides):
    """Overlay store that loses one ownership CAS race before retrying.

    A concurrent writer owns a newer overlay B; the first A-compensation
    clear observes the conflict, and the retry must see B and leave it.
    """

    def __init__(self):
        super().__init__()
        self.conflict_once = False
        self.conflicts = 0

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = ""):
        current = self.docs.get(int(chat_id))
        if self.conflict_once and current is not None and order_id \
                and str(current.get("order_id") or "") != str(order_id):
            self.conflict_once = False
            self.conflicts += 1
            raise RuntimeError("chat_params CAS conflict")
        return await super().clear(
            chat_id, order_id=order_id, directive_id=directive_id)


class FileOverrides:
    """Durable stand-in for the chat_params single writer.

    The real overlay lives in Postgres/``chat_params``; this file-backed
    double keeps the same contract and survives a product restart, so a test
    can prove the compensation intent outlives the process rather than an
    in-memory object.  ``refuse_clear`` models the external writer being
    unavailable; a new instance is the post-restart writer.
    """

    def __init__(self, path, *, refuse_clear: bool = False):
        self.path = path
        self.refuse_clear = refuse_clear

    def _load(self) -> dict:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        return json.loads(raw) if raw else {}

    def _store(self, data: dict) -> None:
        self.path.write_text(json.dumps(data), encoding="utf-8")

    async def get(self, chat_id: int):
        return self._load().get(str(int(chat_id)))

    async def apply(self, chat_id: int, document):
        data = self._load()
        data[str(int(chat_id))] = dict(document)
        self._store(data)
        return True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = ""):
        if self.refuse_clear:
            return False
        data = self._load()
        key = str(int(chat_id))
        current = data.get(key)
        if current is None:
            return True
        if order_id and str(current.get("order_id") or "") != str(order_id):
            return True
        if directive_id and current.get("directive_id") \
                and str(current.get("directive_id")) != str(directive_id):
            return True
        data.pop(key, None)
        self._store(data)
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
        _OPEN_STACKS.append(self)

    async def init(self):
        await self.db.initialize()
        return self

    async def aclose(self):
        """Idempotent teardown; tests often close manually in ``finally``."""
        try:
            await self.db.close()
        except Exception:      # noqa: BLE001 — already closed
            pass
        try:
            self.store.close()
        except Exception:      # noqa: BLE001 — already closed
            pass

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


def _compensating_effect(stack, overrides, *, now_fn=None):
    """Effect with the production durable order-lookup port bound.

    ``build_personality_effect`` wires it from the shop store in ``bot.py``;
    the tests bind the same callable directly so the maintenance contract is
    exercised without a live bot process.
    """
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=now_fn or (lambda: NOW))
    effect.order_lookup = stack.store.get
    return effect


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
async def test_purchased_core_reaches_writer_payload_with_lineage(
        tmp_path, monkeypatch):
    """The real Writer assembly gets the purchased Core with exact lineage.

    ``resolve_core_ref`` alone is not the product outcome: the composer is the
    owner of the final system payload.  This proves the paid text reaches that
    payload exactly once, the base ``character.core`` cannot conflict with it,
    and the payload manifest carries chat/order/directive/expiry/revision
    provenance.  The machine profile is checked in the same test so the
    temporary Core cannot leak into authorization/semantic stages.
    """
    stack = await Stack(tmp_path).init()
    text = "Говори как чопорный библиотекарь и спорь о каталогах."
    base_core = "БАЗОВЫЙ CORE НЕ ДОЛЖЕН ПОПАСТЬ В ОПЛАЧЕННЫЙ ОТВЕТ"
    async def _override(chat_id, key):
        if key == "shop.personality":
            return await stack.overrides.get(int(chat_id))
        if key == "character.core":
            return {"enabled": True, "detail_level": "full",
                    "full_text": base_core, "compact_text": base_core}
        return None
    monkeypatch.setattr(prompt_composer, "_chat_override", _override)

    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    directive_id = ref.split(":", 1)[1]
    overlay = await stack.overrides.get(CHAT)
    assert overlay is not None
    expires_at = int(overlay["expires_at"])

    gates = prompt_composer.GateState(
        unified_composer_enabled=True,
        character_core_enabled=True,
        speech_style_policy_enabled=False,
        persona_enabled=True,
        character_layers_enabled=True,
        humor_library_enabled=False,
        humor_feedback_enabled=False,
        humor_craft_enabled=False,
        expression_examples_enabled=False,
        smart_verbalizer_modes_enabled=True,
        response_plan_enabled=True,
    )
    system, manifest = await prompt_composer.compose_speech_system(
        chat_id=CHAT, writer="direct_answer", run_id="payload-lineage",
        base_prompt="CHANNEL CONTRACT", gates=gates,
        identity_text="<Persona>identity</Persona>",
        user_parts=("привет",))
    assert manifest is not None
    assert text in system
    assert system.count(text) == 1
    assert base_core not in system
    core_layers = [t for t in manifest.layers if t.layer == "core"]
    assert len(core_layers) == 1 and core_layers[0].rendered
    layer = core_layers[0]
    assert layer.source == "temporary"
    assert layer.revision.startswith("shop:")
    assert manifest.core_lineage == {
        "chat_id": CHAT,
        "order_id": order.order_id,
        "directive_id": directive_id,
        "expires_at": float(expires_at),
        "revision": overlay["revision"],
        "source": "temporary",
        "origin": "shop_purchase",
    }

    # The machine stages never receive the purchased persona or its lineage.
    machine_manifest = prompt_composer.compose_machine_system(
        "MACHINE STAGE", writer="l1_plan", chat_id=CHAT,
        run_id="machine-lineage")
    assert text not in machine_manifest.system
    assert base_core not in machine_manifest.system
    assert dict(machine_manifest.core_lineage) == {}

    # Expiry is a payload fact, not only a DB cleanup: an expired overlay
    # restores the base Core in the same Writer assembly.
    stack.overrides.docs[CHAT]["expires_at"] = 1
    base_ref = await prompt_composer.resolve_core_ref(CHAT)
    assert base_ref.text == base_core, (base_ref, stack.overrides.docs)
    restored_system, restored_manifest = \
        await prompt_composer.compose_speech_system(
            chat_id=CHAT, writer="direct_answer", run_id="payload-expired",
            base_prompt="CHANNEL CONTRACT", gates=gates,
            identity_text="<Persona>identity</Persona>",
            user_parts=("привет",))
    assert text not in restored_system
    assert base_core in restored_system, (
        restored_manifest.layers if restored_manifest else None,
        restored_manifest.versions if restored_manifest else None)
    assert restored_manifest is not None
    assert dict(restored_manifest.core_lineage) == {}


@pytest.mark.asyncio
async def test_real_l2_writer_messages_carry_purchased_core(tmp_path,
                                                            monkeypatch):
    """The actual L2 Writer call receives the purchased Core in `messages`.

    The composer test above proves the assembly owner.  This crosses the real
    ``DirectChatService._l2_write_answer`` seam and inspects the messages the
    configured Writer client is called with, so the paid text is not merely a
    resolver result.
    """
    from services import direct_chat_service as dcs
    from services.shop_personality_session import build_override
    from tests.test_direct_chat import FakeLLM, _make_service

    text = "Отвечай как невозмутимый смотритель архива."
    base_core = "БАЗОВЫЙ CORE ДОЛЖЕН БЫТЬ ЗАМЕНЁН ОПЛАЧЕННЫМ"
    doc = build_override(
        order_id="order-writer", directive_id="directive-writer",
        core_text=text, expires_at=NOW.timestamp() + 3600, revision=7,
        chat_id=CHAT)

    async def _override(chat_id, key):
        if key == "shop.personality":
            return doc if int(chat_id) == CHAT else None
        if key == "character.core":
            return {"enabled": True, "detail_level": "full",
                    "full_text": base_core, "compact_text": base_core}
        return None
    monkeypatch.setattr(prompt_composer, "_chat_override", _override)

    gates = prompt_composer.GateState(
        unified_composer_enabled=True, character_core_enabled=True,
        speech_style_policy_enabled=False, persona_enabled=True,
        character_layers_enabled=True, humor_library_enabled=False,
        humor_feedback_enabled=False, humor_craft_enabled=False,
        expression_examples_enabled=False,
        smart_verbalizer_modes_enabled=True, response_plan_enabled=True)

    async def _gates(_chat_id):
        return gates
    monkeypatch.setattr(dcs, "_composer_resolve_gates", _gates)

    llm = FakeLLM(text="ok")
    svc = _make_service(llm=llm)
    result = await svc._l2_write_answer(
        CHAT, "привет", temperature=0.5,
        user_blocks=["<Global_Context>\nфон\n</Global_Context>"])
    assert result is not None
    assert llm.messages, "Writer client received no messages"
    system = next(str(m.get("content") or "") for m in llm.messages
                  if isinstance(m, dict) and m.get("role") == "system")
    assert text in system and system.count(text) == 1
    assert base_core not in system
    # The same exact real payload is also visible as the turn manifest.
    manifest = prompt_composer.get_manifest(CHAT, writer="l2_writer")
    assert manifest is not None
    assert manifest.core_lineage["order_id"] == "order-writer"
    assert manifest.core_lineage["directive_id"] == "directive-writer"
    assert manifest.core_lineage["revision"] == 7
    assert manifest.core_lineage["source"] == "temporary"
    assert manifest.core_lineage["origin"] == "shop_purchase"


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
async def test_personality_cancel_failed_clear_is_truthful_and_keeps_session(
        tmp_path, monkeypatch):
    """F1: a refused overlay removal must not report success.

    Cancelling the directive first would leave a terminal session over a live
    paid Core (readers apply the overlay until its expiry).  The cancel must
    fail honestly and leave the session active so a retry can converge.
    """
    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий librarian и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="job", action_key="act")
    directive_id = ref.split(":", 1)[1]

    assert await effect.cancel(order, actor_user_id=1) is False
    # No false success: the directive is still active and the purchased Core
    # is still applied, i.e. nothing was stranded in a terminal-but-live state.
    directive = await managed_directives.get_directive(stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_ACTIVE
    assert (await overrides.get(CHAT))["core_text"] == text
    still_paid = await prompt_composer.resolve_core_ref(CHAT)
    assert still_paid.source == "temporary"

    # Once the writer accepts the removal the same cancel converges.
    overrides.refuse_clear = False
    assert await effect.cancel(order, actor_user_id=1) is True
    assert await overrides.get(CHAT) is None
    directive = await managed_directives.get_directive(stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"


@pytest.mark.asyncio
async def test_personality_checkpoint_rollback_keeps_session_until_clear(
        tmp_path, monkeypatch):
    """F1 (compensation): an unwritable checkpoint must not terminalize while
    the live paid Core is still applied.

    The compensation used to cancel the directive first and ignore a refused
    overlay removal, leaving a terminal session above an overlay that readers
    keep applying until expiry.  It must clear first and keep the session
    ACTIVE when the writer refuses, so a retry converges.
    """
    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий библиотекарь и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)

    async def unwritable(_cursor):
        return False

    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(
            order, grant_id=grant, job_id="j", action_key="a",
            checkpoint=unwritable)
    assert err.value.reason_code == "checkpoint_unwritable"
    rows = await managed_directives.list_for_chat(stack.db, CHAT)
    assert len(rows) == 1
    directive_id = rows[0].directive_id
    assert rows[0].state == managed_directives.STATE_ACTIVE
    assert (await overrides.get(CHAT))["core_text"] == text
    assert (await prompt_composer.resolve_core_ref(CHAT)).source \
        == "temporary"

    # Writer recovers: the retry removes the overlay, then cancels.
    overrides.refuse_clear = False
    with pytest.raises(ShopEffectFailed):
        await effect.handler(
            order, grant_id=grant, job_id="j2", action_key="a2",
            checkpoint=unwritable)
    directive = await managed_directives.get_directive(stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    assert await overrides.get(CHAT) is None
    assert (await prompt_composer.resolve_core_ref(CHAT)).source \
        != "temporary"


@pytest.mark.asyncio
async def test_checkpoint_rollback_failure_records_durable_compensation_intent(
        tmp_path):
    """F1 (r7): the failed checkpoint rollback must leave a durable intent.

    Keeping the session ACTIVE is only safe if the retry survives a restart.
    The compensation marker lives on the existing directive (no second queue)
    so ``maintain`` on the ordinary worker cycle can finish the rollback even
    when the HTTP/worker process is replaced.
    """
    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    text = "Говори как строгий библиотекарь и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)

    async def unwritable(_cursor):
        return False

    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(
            order, grant_id=grant, job_id="j", action_key="a",
            checkpoint=unwritable)
    assert err.value.reason_code == "checkpoint_unwritable"

    rows = await managed_directives.list_for_chat(stack.db, CHAT)
    assert len(rows) == 1
    directive = rows[0]
    assert directive.state == managed_directives.STATE_ACTIVE
    # The intent is part of the existing directive, not a parallel store.
    assert directive.last_error == "compensation:checkpoint_unwritable"
    assert (await overrides.get(CHAT))["core_text"] == text

    # A repeated failed maintenance pass must keep the intent, not lose it.
    assert await effect.maintain() == []
    directive = await managed_directives.get_directive(
        stack.db, directive.directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_ACTIVE
    assert directive.last_error == "compensation:checkpoint_unwritable"
    assert (await overrides.get(CHAT))["core_text"] == text


@pytest.mark.asyncio
async def test_checkpoint_compensation_completes_on_worker_maintenance(
        tmp_path, monkeypatch):
    """F1 (r7a): the ordinary worker maintenance finishes a failed rollback.

    The checkpoint fails inside the real ``ShopOrderExecuteWorker`` path, the
    overlay writer refuses the removal, and then no handler is called by hand.
    The registered extra maintainer must retry and, once the writer recovers,
    clear the overlay and terminalize the session.
    """
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий архивариус и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)
    real_save = worker._save_checkpoint

    async def unwritable_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX):
            return False
        return await real_save(job_id, cursor, fencing_token)

    monkeypatch.setattr(worker, "_save_checkpoint", unwritable_produced)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        assert "checkpoint_unwritable" in results[0].reason

        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_id = rows[0].directive_id
        assert rows[0].state == managed_directives.STATE_ACTIVE
        assert (await overrides.get(CHAT))["core_text"] == text
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"

        # Writer still down: maintenance must keep the session and the intent.
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert (await overrides.get(CHAT))["core_text"] == text

        # Writer recovered: the very same maintenance cycle converges.
        overrides.refuse_clear = False
        outcome = await worker.maintain()
        assert directive_id in outcome["extra_0"]
        assert await overrides.get(CHAT) is None
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.source != "temporary"
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_checkpoint_compensation_survives_worker_and_store_restart(
        tmp_path, monkeypatch):
    """F1 (r7b): the durable intent drives a post-restart worker.

    The failed rollback is recorded on the directive, then the directive DB
    connection, the overlay store and the worker are replaced.  While the
    writer is still unavailable the intent is kept; after recovery the new
    worker's maintenance completes the compensation without any handler call.
    """
    from services.shop_execution import (
        ShopEffectRegistry, ShopOrderExecuteWorker, ShopEffectFailed,
    )

    stack = await Stack(tmp_path).init()
    db_path = tmp_path / "db.sqlite"
    overlay_path = tmp_path / "overrides.json"
    overrides = FileOverrides(overlay_path, refuse_clear=True)
    _on_core_override(monkeypatch, overrides)
    text = "Говори как невозмутимый смотритель архива."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)

    async def unwritable(_cursor):
        return False

    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(
            order, grant_id=grant, job_id="j", action_key="a",
            checkpoint=unwritable)
    assert err.value.reason_code == "checkpoint_unwritable"
    rows = await managed_directives.list_for_chat(stack.db, CHAT)
    assert len(rows) == 1
    directive_id = rows[0].directive_id
    assert rows[0].state == managed_directives.STATE_ACTIVE
    assert (await overrides.get(CHAT))["core_text"] == text

    # Restart: close the directive DB and replace the overlay store + worker.
    await stack.db.close()
    db2 = DatabaseService(str(db_path))
    await db2.initialize()
    store2 = FileOverrides(overlay_path, refuse_clear=True)
    _on_core_override(monkeypatch, store2)
    effect2 = PersonalityEffect(db=db2, overrides=store2, now_fn=lambda: NOW)
    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=ShopEffectRegistry(), db=db2, now_fn=lambda: NOW)
    worker._extra_maintainers = (effect2.maintain,)
    try:
        # Writer still unavailable after restart: keep intent + live session.
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        directive = await managed_directives.get_directive(db2, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert (await store2.get(CHAT))["core_text"] == text

        # Writer recovers; the restarted worker finishes the compensation.
        store3 = FileOverrides(overlay_path)
        _on_core_override(monkeypatch, store3)
        effect3 = PersonalityEffect(
            db=db2, overrides=store3, now_fn=lambda: NOW)
        worker._extra_maintainers = (effect3.maintain,)
        outcome = await worker.maintain()
        assert directive_id in outcome["extra_0"]
        assert await store3.get(CHAT) is None
        directive = await managed_directives.get_directive(db2, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.source != "temporary"
    finally:
        worker.close()
        await db2.close()
        stack.store.close()


def test_build_personality_effect_binds_order_lookup():
    """The production builder must carry the durable order port."""
    effect = build_personality_effect(
        db=object(), order_lookup=lambda _order_id: None)
    assert effect.order_lookup is not None


@pytest.mark.asyncio
async def test_compensation_survives_marker_write_failure_via_terminal_order(
        tmp_path, monkeypatch):
    """F1 (r8): recovery must not depend on the last marker write.

    Checkpoint failure + refused overlay clear + refused marker write leaves
    no marker.  The worker still marks the order failed/cancelled (durable
    order state), so the ordinary maintenance pass must select the ACTIVE
    session from that signal and finish the compensation once the overlay
    writer recovers.
    """
    from services import shop_personality_effect as spe
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий архивариус и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)

    real_save = worker._save_checkpoint

    async def unwritable_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX):
            return False
        return await real_save(job_id, cursor, fencing_token)

    async def marker_unavailable(*_args, **_kwargs):
        return False

    monkeypatch.setattr(worker, "_save_checkpoint", unwritable_produced)
    monkeypatch.setattr(
        spe.managed_directives, "set_retry_marker", marker_unavailable)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        assert "checkpoint_unwritable" in results[0].reason

        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_id = rows[0].directive_id
        assert rows[0].state == managed_directives.STATE_ACTIVE
        # The marker write failed: no durable marker exists.
        assert rows[0].last_error == ""
        assert (await overrides.get(CHAT))["core_text"] == text
        # The independent durable signal is the terminal order state.
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"

        overrides.refuse_clear = False
        outcome = await worker.maintain()
        assert directive_id in outcome["extra_0"]
        assert await overrides.get(CHAT) is None
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
        restored = await prompt_composer.resolve_core_ref(CHAT)
        assert restored.source != "temporary"
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_successful_checkpoint_with_old_marker_keeps_healthy_session(
        tmp_path, monkeypatch):
    """F1 (r8): a healed retry and a delivered order must never be cancelled.

    Part 1: a delivered session with a stale marker is left alone (maintenance
    re-reads the live row and treats DELIVERED as healthy, dropping only the
    stale marker).  Part 2: a retried execution that now writes its checkpoint
    removes the old marker, and subsequent maintenance does not cancel the
    healthy session.
    """
    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как радиоведущий и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
        directive_id = str(
            stack.store.get(order.order_id).execution_ref).split(":", 1)[1]
        assert (await overrides.get(CHAT))["core_text"] == text
        overrides.refuse_clear = False

        # A stale marker above a delivered session is not a rollback intent.
        await managed_directives.set_retry_marker(
            stack.db, directive_id, "compensation:checkpoint_unwritable")
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert directive.last_error == ""
        assert (await overrides.get(CHAT))["core_text"] == text
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"
    finally:
        worker.close()

    # Part 2: a retried execution with a working checkpoint removes the old
    # marker even while an old maintenance snapshot still carries it.
    text2 = "Говори как невозмутимый смотритель архива."
    order2, grant2 = await stack.order(
        ProductKey.PERSONALITY, target={"text": text2}, buyer=BUYER2,
        chat=CHAT2, duration=3600)
    effect2 = _compensating_effect(stack, overrides)

    async def unwritable(_cursor):
        return False

    async def writable(_cursor):
        return True

    from services.shop_execution import ShopEffectFailed
    # The first attempt fails both the checkpoint and the overlay clear, so a
    # real marker exists; the retry below then heals it.
    overrides.refuse_clear = True
    with pytest.raises(ShopEffectFailed):
        await effect2.handler(
            order2, grant_id=grant2, job_id="j1", action_key="a1",
            checkpoint=unwritable)
    overrides.refuse_clear = False
    rows = await managed_directives.list_for_chat(stack.db, CHAT2)
    assert len(rows) == 1
    directive2_id = rows[0].directive_id
    stale = rows[0]
    assert stale.last_error == "compensation:checkpoint_unwritable"

    ref2 = await effect2.handler(
        order2, grant_id=grant2, job_id="j2", action_key="a2",
        checkpoint=writable)
    assert ref2 == f"directive:{directive2_id}"
    directive2 = await managed_directives.get_directive(
        stack.db, directive2_id)
    assert directive2 is not None
    assert directive2.state == managed_directives.STATE_ACTIVE
    assert directive2.last_error == ""
    assert (await overrides.get(CHAT2))["core_text"] == text2

    # A maintenance pass holding the pre-retry marker snapshot re-reads the
    # live row and must not cancel the now-healthy session.
    real_list = managed_directives.list_directives

    async def stale_active_list(db, *, states=None, limit=200, **kwargs):
        if states == {managed_directives.STATE_ACTIVE}:
            return [stale]
        return await real_list(db, states=states, limit=limit, **kwargs)

    monkeypatch.setattr(
        managed_directives, "list_directives", stale_active_list)
    assert await effect2.maintain() == []
    directive2 = await managed_directives.get_directive(
        stack.db, directive2_id)
    assert directive2 is not None
    assert directive2.state == managed_directives.STATE_ACTIVE
    assert (await overrides.get(CHAT2))["core_text"] == text2
    assert (await prompt_composer.resolve_core_ref(CHAT2)).source \
        == "temporary"


@pytest.mark.asyncio
async def test_compensation_completes_after_full_process_restart(tmp_path,
                                                                 monkeypatch):
    """F1 (r8): a real new process finishes the compensation from durable state.

    The failure is produced in this process; a separate ``python`` process
    opens the same directive DB, shop store and overlay file and runs the
    ordinary maintenance pass.  No handler is invoked by hand.
    """
    from services import shop_personality_effect as spe
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(tmp_path).init()
    db_path = tmp_path / "db.sqlite"
    shop_path = tmp_path / "shop.db"
    overlay_path = tmp_path / "overrides.json"
    overrides = FileOverrides(overlay_path, refuse_clear=True)
    _on_core_override(monkeypatch, overrides)
    text = "Говори как хранитель тишины."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    real_save = worker._save_checkpoint

    async def unwritable_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX):
            return False
        return await real_save(job_id, cursor, fencing_token)

    async def marker_unavailable(*_args, **_kwargs):
        return False

    monkeypatch.setattr(worker, "_save_checkpoint", unwritable_produced)
    monkeypatch.setattr(
        spe.managed_directives, "set_retry_marker", marker_unavailable)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_id = rows[0].directive_id
        assert rows[0].state == managed_directives.STATE_ACTIVE
        # No marker at all: the full-restart process must recover from the
        # durable terminal order state instead.
        assert rows[0].last_error == ""
        assert (await overrides.get(CHAT))["core_text"] == text
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
    finally:
        worker.close()

    repo = str(Path(__file__).resolve().parents[1])
    script = tmp_path / "restart_worker.py"
    script.write_text(textwrap.dedent(
        """
        import asyncio
        import json
        import sys

        sys.path.insert(0, {repo!r})

        from services.database import DatabaseService
        from services.shop_catalog import MappingSettings, ShopCatalog
        from services.shop_execution import (
            ShopEffectRegistry, ShopOrderExecuteWorker,
        )
        from services.shop_grants import ActionGrantsPort
        from services.shop_orders import OrderService
        from services.shop_personality_effect import PersonalityEffect
        from services.shop_store import SQLiteShopStore


        class Overrides:
            def __init__(self, path):
                self.path = path

            def _load(self):
                try:
                    with open(self.path, encoding="utf-8") as handle:
                        return json.load(handle)
                except FileNotFoundError:
                    return {{}}

            async def get(self, chat_id):
                return self._load().get(str(int(chat_id)))

            async def apply(self, chat_id, document):
                raise AssertionError("maintenance must not re-apply")

            async def clear(self, chat_id, *, order_id="", directive_id=""):
                data = self._load()
                key = str(int(chat_id))
                current = data.get(key)
                if current is None:
                    return True
                if order_id and str(current.get("order_id") or "") != str(order_id):
                    return True
                if directive_id and current.get("directive_id") \\
                        and str(current.get("directive_id")) != str(directive_id):
                    return True
                data.pop(key, None)
                with open(self.path, "w", encoding="utf-8") as handle:
                    json.dump(data, handle)
                return True


        async def main():
            db = DatabaseService({db_path!r})
            await db.initialize()
            store = SQLiteShopStore({shop_path!r})
            effect = PersonalityEffect(
                db=db, overrides=Overrides({overlay_path!r}))
            # The port is bound explicitly because this test process is a
            # minimal worker, not the bot bootstrap.
            effect.order_lookup = store.get
            worker = ShopOrderExecuteWorker(
                store=store,
                orders=OrderService(
                    store, ShopCatalog(settings=MappingSettings({{}}))),
                grants=ActionGrantsPort(db),
                effects=ShopEffectRegistry(),
                db=db,
            )
            worker._extra_maintainers = (effect.maintain,)
            outcome = await worker.maintain()
            print(json.dumps({{"extra": outcome.get("extra_0") or []}}))
            worker.close()
            await db.close()
            store.close()


        asyncio.run(main())
        """
    ).format(repo=repo, db_path=str(db_path), shop_path=str(shop_path),
             overlay_path=str(overlay_path)), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(script)], cwd=repo, capture_output=True,
        text=True, timeout=120)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert directive_id in payload["extra"]

    assert await overrides.get(CHAT) is None
    directive = await managed_directives.get_directive(
        stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"


@pytest.mark.asyncio
async def test_compensation_retries_after_terminal_transition_failure(
        tmp_path, monkeypatch):
    """F1 (r8): a refused terminal transition keeps the durable intent.

    The overlay clear succeeds but ``cancel_directive`` fails.  The marker must
    be persisted and the ordinary maintenance pass must retry the transition.
    """
    stack = await Stack(tmp_path).init()
    overrides = MemoryOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий librarian."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = _compensating_effect(stack, overrides)
    real_cancel = managed_directives.cancel_directive
    calls = {"count": 0}

    async def flaky_cancel(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("directive store unavailable")
        return await real_cancel(*args, **kwargs)

    async def unwritable(_cursor):
        return False

    monkeypatch.setattr(
        managed_directives, "cancel_directive", flaky_cancel)
    from services.shop_execution import ShopEffectFailed
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(
            order, grant_id=grant, job_id="j", action_key="a",
            checkpoint=unwritable)
    assert err.value.reason_code == "checkpoint_unwritable"
    rows = await managed_directives.list_for_chat(stack.db, CHAT)
    assert len(rows) == 1
    directive_id = rows[0].directive_id
    assert rows[0].state == managed_directives.STATE_ACTIVE
    assert rows[0].last_error == "compensation:checkpoint_unwritable"
    assert await overrides.get(CHAT) is None

    # The next maintenance pass retries the terminal transition.
    cleaned = await effect.maintain()
    assert directive_id in cleaned
    directive = await managed_directives.get_directive(
        stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    assert (await prompt_composer.resolve_core_ref(CHAT)).source \
        != "temporary"


@pytest.mark.asyncio
async def test_compensation_preserves_newer_overlay_and_financial_outcome(
        tmp_path, monkeypatch):
    """F1 (r8): compensating old A must preserve new B and money facts.

    A paid session A fails (refund pending).  A newer paid session B is
    delivered and owns the overlay.  Compensating A must clear only A's own
    overlay (the ownership filter leaves B), cancel only A's directive, and
    leave B delivered with no refund.
    """
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(
        tmp_path, values=settings_values(personality=50, task=0)).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text_a = "Говори как капитан старого корабля."
    text_b = "Говори как капитан нового корабля."
    order_a, grant_a = await stack.order(
        ProductKey.PERSONALITY, target={"text": text_a}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)

    real_save = worker._save_checkpoint
    state = {"failed": False}

    async def flaky_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX) \
                and not state["failed"]:
            state["failed"] = True
            return False
        return await real_save(job_id, cursor, fencing_token)

    monkeypatch.setattr(worker, "_save_checkpoint", flaky_produced)
    try:
        await queue.enqueue(stack.store.get(order_a.order_id), grant_a)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        failed_a = stack.store.get(order_a.order_id)
        assert failed_a.status is OrderStatus.FAILED
        assert failed_a.refund is not None
        assert failed_a.refund.status == "pending"
        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_a_id = rows[0].directive_id

        order_b, grant_b = await stack.order(
            ProductKey.PERSONALITY, target={"text": text_b}, duration=3600)
        await queue.enqueue(stack.store.get(order_b.order_id), grant_b)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        delivered_b = stack.store.get(order_b.order_id)
        assert delivered_b.status is OrderStatus.DELIVERED
        assert delivered_b.refund is None
        overlay = await overrides.get(CHAT)
        assert overlay is not None
        assert overlay["order_id"] == order_b.order_id
        assert overlay["core_text"] == text_b

        overrides.refuse_clear = False
        cleaned = await effect.maintain()
        assert directive_a_id in cleaned

        directive_a = await managed_directives.get_directive(
            stack.db, directive_a_id)
        assert directive_a is not None
        assert directive_a.state == managed_directives.STATE_CANCELLED
        directive_b_id = str(delivered_b.execution_ref).split(":", 1)[1]
        directive_b = await managed_directives.get_directive(
            stack.db, directive_b_id)
        assert directive_b is not None
        assert directive_b.state == managed_directives.STATE_ACTIVE
        overlay = await overrides.get(CHAT)
        assert overlay is not None
        assert overlay["order_id"] == order_b.order_id
        assert overlay["core_text"] == text_b
        current = await prompt_composer.resolve_core_ref(CHAT)
        assert current.source == "temporary"
        assert current.text == text_b
        assert stack.store.get(order_a.order_id).refund.status == "pending"
        assert stack.store.get(order_b.order_id).refund is None
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_order_lookup_unavailable_defers_stale_marker_on_delivered_session(
        tmp_path, monkeypatch):
    """F2 (r9): an unreadable order must not cancel a healthy DELIVERED session.

    A configured lookup that raises is different from a missing order/port:
    with the order state unknown, an old marker is not enough evidence to
    clear the overlay.  Overlay, ACTIVE session, marker and money facts stay;
    the ordinary worker retries, and once the lookup recovers the stale marker
    is dropped without cancelling anything.
    """
    stack = await Stack(
        tmp_path, values=settings_values(personality=50, task=0)).init()
    overrides = MemoryOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как капитан дальнего плавания."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.refund is None
        directive_id = str(delivered.execution_ref).split(":", 1)[1]
        await managed_directives.set_retry_marker(
            stack.db, directive_id, "compensation:checkpoint_unwritable")

        calls = {"count": 0}

        def failing_lookup(_order_id):
            calls["count"] += 1
            raise RuntimeError("order store unavailable")

        effect.order_lookup = failing_lookup
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        # Both the snapshot decision and the pre-overlay re-read were tried.
        assert calls["count"] >= 2
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert directive.last_error == "compensation:checkpoint_unwritable"
        assert (await overrides.get(CHAT))["core_text"] == text
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"
        assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
        assert stack.store.get(order.order_id).refund is None

        # Still unavailable: the intent is retained and no cancellation occurs.
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        assert calls["count"] >= 4
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert directive.last_error == "compensation:checkpoint_unwritable"
        assert (await overrides.get(CHAT))["core_text"] == text

        # Lookup recovers: DELIVERED is healthy, the stale marker is dropped
        # and the overlay/session/finances stay untouched.
        effect.order_lookup = stack.store.get
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_ACTIVE
        assert directive.last_error == ""
        assert (await overrides.get(CHAT))["core_text"] == text
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            == "temporary"
        delivered = stack.store.get(order.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.refund is None
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_expired_marker_with_unavailable_lookup_defers_then_serves_actual_order_state(
        tmp_path, monkeypatch):
    """E2: expired session + old marker + order lookup UNAVAILABLE.

    While the lookup is unreadable, maintenance defers: ACTIVE, marker and
    overlay stay in place (the effective Core is already ordinary because the
    paid term ended).  After recovery it serves the actual order state:
    DELIVERED only loses the stale marker, and the pre-existing expiry branch
    then expires/cleans the inert overlay (never CANCELLED); FAILED is
    compensated/cancelled and keeps its pending refund.
    """
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(
        tmp_path, values=settings_values(personality=50, task=0)).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    past = NOW - timedelta(hours=2)
    text_d = "Говори как капитан старого корабля."
    text_f = "Говори как капитан нового корабля."
    effect = _compensating_effect(stack, overrides, now_fn=lambda: past)
    queue, effects, worker = await _worker_stack(stack)
    effects.register(ProductKey.PERSONALITY, effect.handler)

    real_save = worker._save_checkpoint
    fail_next = {"value": False}

    async def flaky_produced(job_id, cursor, fencing_token):
        if fail_next["value"] and str(cursor).startswith(
                CHECKPOINT_EFFECT_PRODUCED_PREFIX):
            fail_next["value"] = False
            return False
        return await real_save(job_id, cursor, fencing_token)

    monkeypatch.setattr(worker, "_save_checkpoint", flaky_produced)
    try:
        # D: paid order delivered; activation two hours ago means the session
        # is already expired when maintenance runs.
        order_d, grant_d = await stack.order(
            ProductKey.PERSONALITY, target={"text": text_d}, buyer=BUYER,
            chat=CHAT, duration=3600)
        await queue.enqueue(stack.store.get(order_d.order_id), grant_d)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        delivered = stack.store.get(order_d.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.refund is None
        directive_d_id = str(delivered.execution_ref).split(":", 1)[1]
        await managed_directives.set_retry_marker(
            stack.db, directive_d_id, "compensation:checkpoint_unwritable")

        # F: paid order fails checkpoint+clear; its marker is durable too.
        order_f, grant_f = await stack.order(
            ProductKey.PERSONALITY, target={"text": text_f}, buyer=BUYER2,
            chat=CHAT2, duration=3600)
        fail_next["value"] = True
        await queue.enqueue(stack.store.get(order_f.order_id), grant_f)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        failed = stack.store.get(order_f.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.refund is not None
        assert failed.refund.status == "pending"
        rows_f = await managed_directives.list_for_chat(stack.db, CHAT2)
        assert len(rows_f) == 1
        directive_f_id = rows_f[0].directive_id
        assert rows_f[0].last_error == "compensation:checkpoint_unwritable"

        for chat_id, text, directive_id in (
                (CHAT, text_d, directive_d_id),
                (CHAT2, text_f, directive_f_id)):
            directive = await managed_directives.get_directive(
                stack.db, directive_id)
            assert directive is not None
            assert directive.state == managed_directives.STATE_ACTIVE
            assert int(directive.expires_at) < NOW.timestamp()
            assert (await overrides.get(chat_id))["core_text"] == text
            # The term is over, so the effective Core is already ordinary.
            assert (await prompt_composer.resolve_core_ref(
                chat_id)).source != "temporary"

        # Lookup configured but failing on both decisions per directive:
        # maintenance must defer, not compensate on the stale marker.
        overrides.refuse_clear = False
        maintain = _compensating_effect(stack, overrides, now_fn=lambda: NOW)
        calls = {"count": 0}

        def failing_lookup(_order_id):
            calls["count"] += 1
            raise RuntimeError("order store unavailable")

        maintain.order_lookup = failing_lookup
        worker._extra_maintainers = (maintain.maintain,)
        outcome = await worker.maintain()
        assert outcome["extra_0"] == []
        assert calls["count"] >= 4
        for chat_id, text, directive_id in (
                (CHAT, text_d, directive_d_id),
                (CHAT2, text_f, directive_f_id)):
            directive = await managed_directives.get_directive(
                stack.db, directive_id)
            assert directive is not None
            assert directive.state == managed_directives.STATE_ACTIVE
            assert directive.last_error == "compensation:checkpoint_unwritable"
            assert (await overrides.get(chat_id))["core_text"] == text
            assert (await prompt_composer.resolve_core_ref(
                chat_id)).source != "temporary"

        # Recovery.  The delivered session's stale marker must be gone before
        # expiry; the marker branch itself must not clear the overlay or
        # cancel.  The pre-existing expiry branch then performs normal
        # cleanup, so the final state is EXPIRED, never CANCELLED.
        maintain.order_lookup = stack.store.get
        real_expire = managed_directives.expire_directive
        seen = {}

        async def recording_expire(db, directive_id, **kwargs):
            if directive_id == directive_d_id:
                current = await managed_directives.get_directive(
                    db, directive_id)
                seen["last_error"] = current.last_error if current else None
                seen["overlay"] = await overrides.get(CHAT)
            return await real_expire(db, directive_id, **kwargs)

        monkeypatch.setattr(
            managed_directives, "expire_directive", recording_expire)
        outcome = await worker.maintain()
        assert directive_d_id in outcome["extra_0"]
        assert directive_f_id in outcome["extra_0"]

        assert seen["last_error"] == ""
        assert seen["overlay"] is not None
        directive_d = await managed_directives.get_directive(
            stack.db, directive_d_id)
        assert directive_d is not None
        assert directive_d.state == managed_directives.STATE_EXPIRED
        assert directive_d.reason == "expired"
        assert directive_d.last_error == ""
        assert await overrides.get(CHAT) is None
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            != "temporary"
        delivered = stack.store.get(order_d.order_id)
        assert delivered.status is OrderStatus.DELIVERED
        assert delivered.refund is None

        directive_f = await managed_directives.get_directive(
            stack.db, directive_f_id)
        assert directive_f is not None
        assert directive_f.state == managed_directives.STATE_CANCELLED
        assert directive_f.reason == "checkpoint_unwritable"
        assert await overrides.get(CHAT2) is None
        assert (await prompt_composer.resolve_core_ref(CHAT2)).source \
            != "temporary"
        failed = stack.store.get(order_f.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.refund is not None
        assert failed.refund.status == "pending"
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_emergency_stop_applies_while_order_lookup_unavailable(
        tmp_path, monkeypatch):
    """An explicit stop is independent evidence and must not be deferred."""
    stack = await Stack(tmp_path).init()
    overrides = MemoryOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий архивариус."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = _compensating_effect(stack, overrides)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    directive_id = ref.split(":", 1)[1]
    await managed_directives.set_retry_marker(
        stack.db, directive_id, "compensation:checkpoint_unwritable")

    def failing_lookup(_order_id):
        raise RuntimeError("order store unavailable")

    effect.order_lookup = failing_lookup
    await engage_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT), reason="stop",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())
    cleaned = await effect.maintain()
    assert directive_id in cleaned
    assert await overrides.get(CHAT) is None
    directive = await managed_directives.get_directive(
        stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    assert (await prompt_composer.resolve_core_ref(CHAT)).source \
        != "temporary"


@pytest.mark.asyncio
async def test_simultaneous_failures_recovered_by_fresh_worker_maintenance(
        tmp_path, monkeypatch):
    """F1/F2 (r9): a fresh standard worker recovers from durable order state.

    Checkpoint, overlay clear and marker write all fail.  A new worker object
    (same durable stores) must complete the compensation through its ordinary
    maintenance hook, not a direct ``effect.maintain()`` call.
    """
    from services import shop_personality_effect as spe
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий архивариус."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)
    real_save = worker._save_checkpoint

    async def unwritable_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX):
            return False
        return await real_save(job_id, cursor, fencing_token)

    async def marker_unavailable(*_args, **_kwargs):
        return False

    monkeypatch.setattr(worker, "_save_checkpoint", unwritable_produced)
    monkeypatch.setattr(
        spe.managed_directives, "set_retry_marker", marker_unavailable)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_id = rows[0].directive_id
        assert rows[0].state == managed_directives.STATE_ACTIVE
        assert rows[0].last_error == ""
        assert (await overrides.get(CHAT))["core_text"] == text
        assert stack.store.get(order.order_id).status is OrderStatus.CANCELLED
    finally:
        worker.close()

    overrides.refuse_clear = False
    _queue2, _effects2, worker2 = await _worker_stack(stack)
    effect2 = _compensating_effect(stack, overrides)
    worker2._extra_maintainers = (effect2.maintain,)
    try:
        outcome = await worker2.maintain()
        assert directive_id in outcome["extra_0"]
        assert await overrides.get(CHAT) is None
        directive = await managed_directives.get_directive(
            stack.db, directive_id)
        assert directive is not None
        assert directive.state == managed_directives.STATE_CANCELLED
        assert (await prompt_composer.resolve_core_ref(CHAT)).source \
            != "temporary"
    finally:
        worker2.close()


@pytest.mark.asyncio
async def test_compensation_preserves_overlay_b_after_cas_conflict(
        tmp_path, monkeypatch):
    """F1 (r9): a CAS race on A's clear must keep B and retry safely.

    Paid A fails with a pending refund; paid B is delivered and owns the
    overlay.  A's first compensation clear loses an ownership CAS race and is
    retried on the next pass; B and both financial records must be unchanged.
    """
    from services.shop_execution import CHECKPOINT_EFFECT_PRODUCED_PREFIX

    stack = await Stack(
        tmp_path, values=settings_values(personality=50, task=0)).init()
    overrides = CasConflictOverrides()
    _on_core_override(monkeypatch, overrides)
    text_a = "Говори как капитан старого корабля."
    text_b = "Говори как капитан нового корабля."
    order_a, grant_a = await stack.order(
        ProductKey.PERSONALITY, target={"text": text_a}, duration=3600)
    queue, effects, worker = await _worker_stack(stack)
    effect = _compensating_effect(stack, overrides)
    effects.register(ProductKey.PERSONALITY, effect.handler)
    worker._extra_maintainers = (effect.maintain,)

    real_save = worker._save_checkpoint
    state = {"failed": False}

    async def flaky_produced(job_id, cursor, fencing_token):
        if str(cursor).startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX) \
                and not state["failed"]:
            state["failed"] = True
            return False
        return await real_save(job_id, cursor, fencing_token)

    monkeypatch.setattr(worker, "_save_checkpoint", flaky_produced)
    try:
        await queue.enqueue(stack.store.get(order_a.order_id), grant_a)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        failed_a = stack.store.get(order_a.order_id)
        assert failed_a.status is OrderStatus.FAILED
        assert failed_a.refund is not None
        assert failed_a.refund.status == "pending"
        rows = await managed_directives.list_for_chat(stack.db, CHAT)
        assert len(rows) == 1
        directive_a_id = rows[0].directive_id

        order_b, grant_b = await stack.order(
            ProductKey.PERSONALITY, target={"text": text_b}, duration=3600)
        await queue.enqueue(stack.store.get(order_b.order_id), grant_b)
        results = await worker.tick()
        assert results and results[0].status == "completed"
        delivered_b = stack.store.get(order_b.order_id)
        assert delivered_b.status is OrderStatus.DELIVERED
        assert delivered_b.refund is None
        overlay = await overrides.get(CHAT)
        assert overlay is not None
        assert overlay["order_id"] == order_b.order_id
        assert overlay["core_text"] == text_b

        overrides.refuse_clear = False
        overrides.conflict_once = True
        cleaned = await effect.maintain()
        assert cleaned == []
        assert overrides.conflicts == 1
        directive_a = await managed_directives.get_directive(
            stack.db, directive_a_id)
        assert directive_a is not None
        assert directive_a.state == managed_directives.STATE_ACTIVE
        overlay = await overrides.get(CHAT)
        assert overlay is not None and overlay["order_id"] == order_b.order_id

        cleaned = await effect.maintain()
        assert directive_a_id in cleaned
        directive_a = await managed_directives.get_directive(
            stack.db, directive_a_id)
        assert directive_a is not None
        assert directive_a.state == managed_directives.STATE_CANCELLED
        directive_b_id = str(delivered_b.execution_ref).split(":", 1)[1]
        directive_b = await managed_directives.get_directive(
            stack.db, directive_b_id)
        assert directive_b is not None
        assert directive_b.state == managed_directives.STATE_ACTIVE
        overlay = await overrides.get(CHAT)
        assert overlay is not None
        assert overlay["order_id"] == order_b.order_id
        assert overlay["core_text"] == text_b
        current = await prompt_composer.resolve_core_ref(CHAT)
        assert current.source == "temporary"
        assert current.text == text_b
        assert stack.store.get(order_a.order_id).refund.status == "pending"
        assert stack.store.get(order_b.order_id).refund is None
    finally:
        worker.close()


@pytest.mark.asyncio
async def test_personality_store_cas_conflict_preserves_newer_owner(
        monkeypatch):
    """The production CAS retry rechecks ownership against the SAME read.

    The first read sees A, the CAS write loses to a concurrent B, and the
    retry must see B and skip the removal instead of erasing it.
    """
    from types import SimpleNamespace

    from services import chat_params
    from services.shop_personality_session import build_override

    doc_a = build_override(
        order_id="order-a", directive_id="directive-a", core_text="A",
        expires_at=NOW.timestamp() + 3600, revision=1, chat_id=CHAT)
    doc_b = build_override(
        order_id="order-b", directive_id="directive-b", core_text="B",
        expires_at=NOW.timestamp() + 3600, revision=2, chat_id=CHAT)

    class Cache:
        def __init__(self):
            self.reads = 0
            self.current = doc_a

        async def get_chat_params_fresh(self, chat_id):
            self.reads += 1
            if self.reads == 1:
                return {"overrides": {"shop.personality": doc_a}}, "1", True
            return {"overrides": {"shop.personality": doc_b}}, "2", True

        async def get_chat_params(self, chat_id):
            return {"overrides": {"shop.personality": self.current}}

    cache = Cache()
    write_calls = []

    async def fake_set(chat_id, patch, *, pg=None, expected_updated_at=None,
                       **kwargs):
        write_calls.append(expected_updated_at)
        # The concurrent writer wins between read and CAS; the retry read
        # must see its B document.
        cache.current = doc_b
        raise chat_params.ChatParamsConflict(chat_id, "2")

    monkeypatch.setattr(
        chat_params, "get_chat_params_cache", lambda: cache)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set)
    store = ChatParamsPersonalityStore(pg=SimpleNamespace(pool=object()))
    assert await store.clear(
        CHAT, order_id="order-a", directive_id="directive-a") is True
    assert cache.reads == 2
    assert write_calls == ["1"]
    assert (await cache.get_chat_params(CHAT))["overrides"][
        "shop.personality"]["order_id"] == "order-b"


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
async def test_maintenance_failed_clear_keeps_live_session_active(
        tmp_path, monkeypatch):
    """F1 (maintain): a refused overlay removal must not terminalize a live
    emergency-stopped session.

    Readers apply the overlay until expiry and never consult directive state,
    so a CANCELLED/EXPIRED directive above a still-live paid Core would leave
    the purchased personality in effect with no sweep left to retry.  The
    session must stay ACTIVE and converge on the next pass.
    """
    stack = await Stack(tmp_path).init()
    overrides = RefusingClearOverrides()
    _on_core_override(monkeypatch, overrides)
    text = "Говори как строгий архивариус и не меняй тему."
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: NOW)
    ref = await effect.handler(
        order, grant_id=grant, job_id="j", action_key="a")
    directive_id = ref.split(":", 1)[1]
    await engage_emergency_stop(
        stack.db, scope_key=scope_key_for(CHAT), reason="stop",
        actor_user_id=1, admin_verified=True, now=NOW.timestamp())

    # The writer refuses removal: the session stays active, the Core stays
    # applied, and maintenance does not pretend it cleaned anything.
    assert await effect.maintain() == []
    directive = await managed_directives.get_directive(stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_ACTIVE
    assert (await overrides.get(CHAT))["core_text"] == text
    still_paid = await prompt_composer.resolve_core_ref(CHAT)
    assert still_paid.source == "temporary"

    # Writer recovers: the very next pass cancels and restores the Core.
    overrides.refuse_clear = False
    cleaned = await effect.maintain()
    assert directive_id in cleaned
    assert await overrides.get(CHAT) is None
    directive = await managed_directives.get_directive(stack.db, directive_id)
    assert directive is not None
    assert directive.state == managed_directives.STATE_CANCELLED
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"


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
    # The overlay is cleared BEFORE the durable transition, so a refused
    # removal leaves the session ACTIVE with its Core still applied; a retry
    # then converges (no terminal directive above a live overlay).
    assert directive.state == managed_directives.STATE_ACTIVE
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
async def test_indefinite_personality_is_refused_and_executor_fails_closed(
        tmp_path):
    """A temporary personality always has a finite term.

    The configured indefinite tier is not purchasable/quoted, no no-expiry
    grant is minted, and a crafted indefinite quote is rejected by the real
    executor before any directive or overlay exists.
    """
    from services.shop_execution import ShopEffectFailed

    stack = await Stack(tmp_path, values=_indefinite_values()).init()
    text = "Ты вечный архивариус."
    with pytest.raises(OfferUnavailable) as exc:
        await stack.order(
            ProductKey.PERSONALITY, target={"text": text}, duration=None,
            tier_id="forever")
    assert UnavailableReason.INDEFINITE_UNSUPPORTED in exc.value.reasons
    assert stack.queue.orders == []

    # The fixed 2026-12-04 clock predates the real grant window; grant
    # issuance is not the subject here, so only its failure point is faked.
    async def _fake_issue(_order):
        return "grant-test"

    stack.grants.issue_for_order = _fake_issue
    order, grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": text}, duration=3600)
    effect = PersonalityEffect(
        db=stack.db, overrides=stack.overrides, now_fn=lambda: NOW)
    crafted_quote = replace(
        order.quote, duration_seconds=0,
        terms={**dict(order.quote.terms), "indefinite": True})
    crafted = replace(order, quote=crafted_quote)
    # Defense in depth: even a crafted indefinite order cannot mint a
    # no-expiry grant or create a durable session.
    assert await ActionGrantsPort(stack.db).issue_for_order(crafted) is None
    with pytest.raises(ShopEffectFailed) as err:
        await effect.handler(
            crafted, grant_id=grant, job_id="j", action_key="a")
    assert err.value.reason_code == "invalid_term"
    assert await _count_directives(stack.db) == 0
    assert await stack.overrides.get(CHAT) is None


@pytest.mark.asyncio
async def test_cancelled_and_expired_finite_personality_free_the_chat_slot(
        tmp_path):
    """SDC-R3-01 slot release also holds for a finite personality session.

    A buyer stop releases the live claim and the stopped order no longer
    occupies the legacy slot; a naturally expired finite term frees both paths
    as well.
    """
    from services import shop_claims
    from services.shop_context import ClaimContextPort, StoreSlotPort

    stack = await Stack(tmp_path).init()
    _ensure_claim_schema(tmp_path / "shop.db")

    # The fixed 2026-12-04 clock predates the real grant window; grant
    # issuance is not the subject here, so only its failure point is faked.
    async def _fake_issue(_order):
        return "grant-test"

    stack.grants.issue_for_order = _fake_issue
    order, _grant = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Ты архивариус."},
        duration=3600)
    current = stack.store.get(order.order_id)
    delivered = stack.orders.mark_delivered(
        current.order_id, expected_version=current.version,
        idempotency_key="deliver-finite-slot",
        execution_ref="directive:test-slot", now=NOW)

    legacy = StoreSlotPort(stack.store)
    claim_slot = ClaimContextPort(stack.store, legacy=legacy,
                                  now_fn=lambda: NOW + timedelta(minutes=5))
    inside = NOW + timedelta(minutes=5)
    assert (await legacy.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT,
        now=inside)).available is False
    assert (await claim_slot.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT,
        now=inside)).available is False
    claim = next(c for c in stack.store.claims_for_order(order.order_id)
                 if c.resource_key == shop_claims.personality_key(CHAT))
    assert claim.state is shop_claims.ClaimState.HELD

    stopped = stack.orders.cancel_active_session(
        delivered.order_id, expected_version=delivered.version,
        idempotency_key="stop-finite", now=NOW + timedelta(minutes=6))
    assert active_session_cancelled(stopped) is True
    claim = next(c for c in stack.store.claims_for_order(order.order_id)
                 if c.resource_key == shop_claims.personality_key(CHAT))
    assert claim.state is shop_claims.ClaimState.RELEASED

    after_cancel = NOW + timedelta(minutes=7)
    legacy_after = await legacy.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=after_cancel)
    claim_after = await claim_slot.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=after_cancel)
    assert legacy_after.available is True and legacy_after.free_at is None
    assert claim_after.available is True and claim_after.free_at is None

    # A fresh finite purchase is now possible; its natural end also frees the
    # slot without any stop marker.
    order2, _grant2 = await stack.order(
        ProductKey.PERSONALITY, target={"text": "Ты второй архивариус."},
        duration=3600)
    current2 = stack.store.get(order2.order_id)
    delivered2 = stack.orders.mark_delivered(
        current2.order_id, expected_version=current2.version,
        idempotency_key="deliver-finite-expiry",
        execution_ref="directive:test-expiry",
        now=NOW + timedelta(minutes=10))
    assert (await legacy.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT,
        now=NOW + timedelta(minutes=11))).available is False
    expired = NOW + timedelta(hours=3)
    legacy_expired = await legacy.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=expired)
    claim_expired = await claim_slot.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=expired)
    assert legacy_expired.available is True and legacy_expired.free_at is None
    assert claim_expired.available is True and claim_expired.free_at is None
    assert delivered2.status is OrderStatus.DELIVERED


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


def test_personality_overlay_requires_a_finite_term():
    """No-expiry personality overlays are invalid state, not eternal sessions."""
    from services.shop_personality_session import (
        active_personality, build_override)

    with pytest.raises(ValueError):
        build_override(order_id="o1", directive_id="d1", core_text="характер",
                       expires_at=None)
    with pytest.raises(ValueError):
        build_override(order_id="o1", directive_id="d1", core_text="характер",
                       expires_at=0)
    assert active_personality({
        "status": "active", "enabled": True, "core_text": "характер",
        "expires_at": None,
    }) is None
    document = build_override(
        order_id="o1", directive_id="d1", core_text="характер",
        expires_at=int(NOW.timestamp()) + 3600)
    assert active_personality(
        document, now=NOW.timestamp() + 60) is not None
    assert active_personality(
        document, now=NOW.timestamp() + 3601) is None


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

    async def get_chat_params_fresh(self, chat_id):
        return dict(self.root), self.updated_at, True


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
                                   pg=None, expected_updated_at=None, removed=()):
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
async def test_overlay_clear_keeps_other_compatible_holder(
        tmp_path, monkeypatch):
    """One holder's cancel must not erase another purchase's shared effect."""
    from services import chat_params
    from services.shop_personality_effect import ChatParamsPersonalityStore
    from services.shop_personality_session import compose_overlay

    stack = await Stack(tmp_path).init()
    cache = FakeChatParamsCache({"overrides": {}})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None, removed=()):
        root = dict(cache.root)
        for key, value in (patch or {}).items():
            root[key] = value
        cache.root = root

    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        document = compose_overlay([
            {"order_id": "o1", "directive_id": "d1", "core_text": "latin A",
             "expires_at": 2 ** 40, "revision": 1, "source":
             "managed_directive_behavior"},
            {"order_id": "o2", "directive_id": "d2", "core_text": "latin B",
             "expires_at": 2 ** 40, "revision": 1, "source":
             "managed_directive_behavior"},
        ], chat_id=CHAT, source="managed_directive_behavior")
        assert await store.apply(CHAT, document)
        assert await store.clear(CHAT, order_id="o1", directive_id="d1")
        remaining = await store.get(CHAT)
        assert remaining is not None
        assert [h["order_id"] for h in remaining["holders"]] == ["o2"]
        assert remaining["core_text"] == "latin B"
        assert await store.clear(CHAT, order_id="o2", directive_id="d2")
        assert await store.get(CHAT) is None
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


@pytest.mark.asyncio
async def test_personality_stale_clear_preserves_newer_order_after_conflict(
        tmp_path, monkeypatch):
    """F2: ownership is re-checked on every CAS attempt.

    Order A passes its owner pre-check, then order B replaces the overlay
    before A's write.  The conflict retry must see B on the fresh read and
    refuse to remove it; a stale cleanup may never delete another order's
    Core.
    """
    from services import chat_params
    from services.shop_personality_effect import (
        ChatParamsPersonalityStore, build_override,
    )

    await Stack(tmp_path).init()
    doc_a = build_override(order_id="order-A", directive_id="dir-A",
                           core_text="характер A", expires_at=2 ** 40,
                           revision=1, chat_id=CHAT)
    doc_b = build_override(order_id="order-B", directive_id="dir-B",
                           core_text="характер B", expires_at=2 ** 40,
                           revision=1, chat_id=CHAT)
    cache = FakeChatParamsCache({"overrides": {"shop.personality": doc_a}})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    attempts = []

    async def racing_set_chat_params(chat_id, patch, *, changed_by=None,
                                     pg=None, expected_updated_at=None, removed=()):
        attempts.append((dict(patch), expected_updated_at))
        if len(attempts) == 1:
            # Order B replaces order A between A's ownership read and the
            # CAS write: A's stale token now conflicts with B's profile.
            cache.root = {"overrides": {"shop.personality": dict(doc_b)}}
            cache.updated_at = "2026-12-04T12:00:05+00:00"
            raise chat_params.ChatParamsConflict(
                int(chat_id), cache.updated_at)
        # A retry would really apply the patch against the current root.
        root = dict(cache.root)
        for key, value in (patch or {}).items():
            root[key] = value
        cache.root = root
        cache.updated_at = "2026-12-04T12:00:06+00:00"

    monkeypatch.setattr(chat_params, "set_chat_params", racing_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        assert await store.clear(
            CHAT, order_id="order-A", directive_id="dir-A") is True
        stored = await store.get(CHAT)
        assert stored is not None
        assert stored["order_id"] == "order-B"
        assert stored["directive_id"] == "dir-B"
        assert stored["core_text"] == "характер B"
        # The stale cleanup stopped at the fresh ownership check: no second
        # write ever tried to delete order B's live Core.
        assert len(attempts) == 1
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


def test_personality_overlay_without_expiry_is_never_active():
    """A temporary overlay is bounded by definition.

    A stale/crafted document with no ``expires_at`` must not become an
    eternal personality; the reader treats it as invalid state.
    """
    from services.shop_personality_session import active_personality

    assert active_personality({
        "status": "active", "core_text": "Говори как пират."}) is None
    assert active_personality({
        "status": "active", "core_text": "Говори как пират.",
        "expires_at": "not-a-number"}) is None
    assert active_personality({
        "status": "active", "core_text": "Говори как пират.",
        "expires_at": 1}) is None
    assert active_personality({
        "status": "active", "core_text": "Говори как пират.",
        "expires_at": 4102444800}) is not None


@pytest.mark.parametrize("bad_expiry", [
    float("nan"), float("inf"), float("-inf"),
    "nan", "inf", "-inf",
    "", "  ", [], {}, object(),
])
def test_personality_overlay_rejects_non_finite_or_malformed_expiry(
        bad_expiry):
    """NaN/±Infinity/malformed expiry must never count as an active window.

    ``now >= nan`` and ``now >= inf`` are both False in Python, so without an
    explicit finiteness check a crafted overlay would stay active forever.
    """
    from services.shop_personality_session import active_personality

    assert active_personality({
        "status": "active", "core_text": "Говори как пират.",
        "expires_at": bad_expiry}, now=1_000_000_000) is None


@pytest.mark.parametrize("bad_expiry", [0, -1, -0.5, 0.0])
def test_personality_overlay_rejects_zero_and_negative_expiry(bad_expiry):
    from services.shop_personality_session import active_personality

    assert active_personality({
        "status": "active", "core_text": "Говори как пират.",
        "expires_at": bad_expiry}, now=0) is None


def test_personality_overlay_expiry_boundary_restores_base():
    """The window is half-open: ``now == expires_at`` is already expired."""
    from services.shop_personality_session import active_personality

    doc = {"status": "active", "core_text": "Говори как пират.",
           "expires_at": 1_700_000_000}
    # Last active instant is strictly before the boundary.
    assert active_personality(doc, now=1_699_999_999.999) is not None
    # Equality is the first expired instant -> restore base.
    assert active_personality(doc, now=1_700_000_000) is None
    assert active_personality(doc, now=1_700_000_001) is None


def test_personality_overlay_valid_active_case():
    from services.shop_personality_session import active_personality

    doc = {"status": "active", "enabled": True, "core_text": "Держи тон.",
           "expires_at": 4_102_444_800, "order_id": "o1",
           "directive_id": "d1", "revision": 3}
    active = active_personality(doc, now=4_102_444_799)
    assert active is not None
    assert active["core_text"] == "Держи тон."
    assert active["revision"] == 3


def test_personality_override_requires_a_finite_positive_expiry():
    from services.shop_personality_session import build_override

    for value in (None, 0, -1, float("nan"), float("inf"),
                  float("-inf"), "nan", "inf", "not-a-number", ""):
        with pytest.raises(ValueError):
            build_override(order_id="o1", directive_id="d1",
                           core_text="x", expires_at=value)
    doc = build_override(order_id="o1", directive_id="d1", core_text="x",
                         expires_at=4102444800, revision=2, chat_id=CHAT)
    assert doc["expires_at"] == 4102444800.0
    assert doc["chat_id"] == CHAT
    assert doc["source"] == "temporary"
    assert doc["origin"] == "shop_purchase"


@pytest.mark.asyncio
async def test_composer_restores_base_core_at_expiry_equality(
        monkeypatch):
    """Read-time restore at exact equality, through the real composer."""
    from services import shop_personality_session
    from services.shop_personality_session import build_override

    boundary = 1_700_000_000
    doc = build_override(
        order_id="order-edge", directive_id="directive-edge",
        core_text="ОПЛАЧЕННЫЙ ХАРАКТЕР НА ГРАНИЦЕ", expires_at=boundary,
        revision=1, chat_id=CHAT)

    async def _override(chat_id, key):
        if key == "shop.personality":
            return doc if int(chat_id) == CHAT else None
        return None
    monkeypatch.setattr(prompt_composer, "_chat_override", _override)

    # One second before the boundary the paid Core is authoritative.
    monkeypatch.setattr(shop_personality_session.time, "time",
                        lambda: boundary - 1)
    active = await prompt_composer.resolve_core_ref(CHAT)
    assert active.source == "temporary"
    assert active.text == "ОПЛАЧЕННЫЙ ХАРАКТЕР НА ГРАНИЦЕ"

    # Exactly at the boundary the overlay is expired and the base is used.
    monkeypatch.setattr(shop_personality_session.time, "time",
                        lambda: boundary)
    restored = await prompt_composer.resolve_core_ref(CHAT)
    assert restored.source != "temporary"
    assert "ОПЛАЧЕННЫЙ ХАРАКТЕР НА ГРАНИЦЕ" not in restored.text
