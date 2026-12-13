"""F6 admin orders/actions executor stack.

Reuses the committed real-backend harness (``rendered/_exec/server_stack.py``)
for the real app/routers/services/SQLite setup, then wires the *real*
``ActionGrantsPort`` + action-control DB and seeds durable orders/actions
through the real services.  Only Telegram/Stars/refund API, the effect queue
and the task planner are external boundaries.
"""
from __future__ import annotations

import json
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RENDERED_EXEC = ROOT / "evidence/epic-lp-final-release/rendered/_exec"
for path in (str(ROOT), str(RENDERED_EXEC)):
    if path not in sys.path:
        sys.path.insert(0, path)

import server_stack as ss  # noqa: E402
from services import action_grants  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services.shop_grants import ActionGrantsPort  # noqa: E402
from services.shop_vote_lifecycle import ShopVoteLifecycle  # noqa: E402
from handlers import shop_votes as handlers_votes  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_orders import OrderStatus  # noqa: E402
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async  # noqa: E402

CHAT_ID = ss.CHAT_ID
OWNER_ID = ss.OWNER_ID
MEMBER_ID = ss.MEMBER_ID
TARGET_ID = ss.TARGET_ID
NOW = datetime.now(timezone.utc)


async def build_admin_app(run_root: Path):
    app, ex = await ss.build_app(run_root)
    database = ex["database"]
    await action_grants.init_schema(database)
    await md.init_schema(database)
    action_grants.set_control_db(database)
    real_grants = ActionGrantsPort(database)
    ex["service"].grants = real_grants
    ex["grants"] = real_grants
    ex["database"] = database
    ex["run_root"] = str(run_root)
    from services import lore_runtime
    lore_runtime.set_lore_components(db=database)
    lifecycle = ShopVoteLifecycle(
        store=ex["vote_store"], orders=ex["service"].orders,
        bot=ex["bot"], grants=real_grants, db=database,
        now_fn=lambda: int(datetime.now(timezone.utc).timestamp()),
    )
    ex["lifecycle"] = lifecycle
    handlers_votes.setup_shop_votes(intake=ex["intake"], lifecycle=lifecycle)
    return app, ex


def _add_refund_method(bot) -> None:
    async def refund_star_payment(*, user_id, telegram_payment_charge_id,
                                  request_timeout=None):
        bot.refunds = getattr(bot, "refunds", [])
        bot.refunds.append({
            "user_id": int(user_id),
            "charge_id": str(telegram_payment_charge_id),
        })
        return True

    bot.refund_star_payment = refund_star_payment


async def _pay(service, order_id, *, amount, payload, payer, tag):
    return await service.handle_successful_payment(
        payer_user_id=int(payer), chat_id=CHAT_ID, currency="XTR",
        total_amount=int(amount), invoice_payload=str(payload),
        charge_id=f"f6-charge-{tag}", paid_at=NOW, now=NOW)


async def _start(orders, order_id):
    order = orders.store.get(order_id)
    return orders.start_execution(
        order_id, expected_version=order.version,
        idempotency_key=f"f6-start:{order_id}", now=NOW)


async def _deliver(orders, order_id):
    order = orders.store.get(order_id)
    return orders.mark_delivered(
        order_id, expected_version=order.version,
        idempotency_key=f"f6-deliver:{order_id}",
        execution_ref=str(order.execution_ref or f"f6-exec:{order_id}"),
        now=NOW)


async def _purchase(service, product, *, user, duration=None, target=None):
    return await service.start_purchase(
        product, user_id=int(user), chat_id=CHAT_ID,
        duration_seconds=duration, target=target, now=NOW)


async def _issue_moderation_grant(db, capability: str, *, tag: str):
    return await action_grants.issue_grant(
        db, kind=action_grants.KIND_MODERATION,
        owner_user_id=MEMBER_ID, chat_id=CHAT_ID,
        capabilities=("shop_moderation_action",),
        scope={"params": {"capability": capability,
                          "target_user_id": TARGET_ID,
                          "duration_seconds": 3600}},
        source_kind=action_grants.SOURCE_MANUAL_ADMIN,
        idempotency_key=f"f6-mod-{tag}",
        ttl_seconds=3600, admin_verified=True,
        now=int(NOW.timestamp()))


async def _issue_directive(db, *, source_kind: str, text: str, tag: str,
                           order_id: str):
    """Create a real directive bound to the buyer's order grant.

    Real shop directives carry ``order_id``; leaving it null in the seed made
    the same logical work appear as a grant plus a directive.
    """
    # A directive carries its own managed-directive authority for the order;
    # the admin read path collapses every grant with this order_id into the
    # directive, so the same logical work is never shown twice.
    grant = await action_grants.issue_grant(
        db, kind=action_grants.KIND_PAID_DIRECTIVE,
        owner_user_id=OWNER_ID, chat_id=CHAT_ID,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=action_grants.SOURCE_MANUAL_ADMIN,
        order_id=order_id,
        idempotency_key=f"f6-directive-grant-{tag}",
        ttl_seconds=86400, admin_verified=True,
        now=int(NOW.timestamp()))
    if not grant.issued or grant.grant is None:
        return None
    return await md.create_directive(
        db, owner_user_id=OWNER_ID, chat_id=CHAT_ID,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": int(NOW.timestamp()) - 10},
        grant_id=grant.grant.grant_id,
        grant_generation=grant.grant.generation,
        source_kind=md.SOURCE_SHOP_ORDER, source_text=text,
        order_id=order_id,
        targets={"kind": source_kind},
        expires_at=int((NOW + timedelta(days=1)).timestamp()),
        idempotency_key=f"f6-directive-{tag}",
        admin_verified=False, now=int(NOW.timestamp()))


async def seed_admin_state(ex):
    """Seed real orders and active actions; returns a labelled summary."""
    service = ex["service"]
    orders = service.orders
    store = ex["shop_store"]
    db = ex["database"]
    bot = ex["bot"]
    _add_refund_method(bot)
    seeded: dict = {"orders": {}, "actions": [], "refunds": []}

    async def paid_order(tag, product, *, user=MEMBER_ID, duration=21600,
                         target=None):
        if target is None and product == ProductKey.PERSONALITY:
            target = {"core_text": f"Личность {tag}"}
        result = await _purchase(service, product, user=user,
                                 duration=duration, target=target)
        if result.invoice is None:
            raise RuntimeError(f"{tag}: no invoice for paid order")
        await _pay(service, result.order.order_id,
                   amount=result.invoice.amount_xtr,
                   payload=result.invoice.payload, payer=user, tag=tag)
        return orders.store.get(result.order.order_id)

    async def free_order(tag, product, *, user=OWNER_ID, duration=None,
                         target=None):
        result = await _purchase(service, product, user=user,
                                 duration=duration, target=target)
        return orders.store.get(result.order.order_id)

    long_text = ("Очень длинная личность: " + "спокойный характер, "
                 "короткие ответы, сухой юмор, без лишних пояснений. " * 8)
    paid = await paid_order("paid", ProductKey.PERSONALITY,
                            target={"core_text": long_text[:900]})
    seeded["orders"]["paid"] = paid.order_id

    executing = await paid_order("executing", ProductKey.PERSONALITY)
    await _start(orders, executing.order_id)
    seeded["orders"]["executing"] = executing.order_id

    delivered = await paid_order("delivered", ProductKey.PERSONALITY)
    await _start(orders, delivered.order_id)
    await _deliver(orders, delivered.order_id)
    seeded["orders"]["delivered"] = delivered.order_id

    try:
        task = await free_order("free-task", ProductKey.TASK,
                                target={"text": "Напомни полить цветы"})
        seeded["orders"]["free_task"] = task.order_id
    except Exception as exc:        # noqa: BLE001
        seeded.setdefault("errors", []).append(
            f"free_task: {exc.__class__.__name__}: {exc}")

    awaiting = await _purchase(service, ProductKey.PERSONALITY,
                               user=MEMBER_ID, duration=21600,
                               target={"core_text": "Ожидание оплаты"})
    seeded["orders"]["awaiting"] = awaiting.order.order_id

    refunded = await paid_order("refund", ProductKey.PERSONALITY)
    refund_order = await service.request_refund(
        refunded.order_id, actor_user_id=OWNER_ID, reason="f6_refund")
    seeded["orders"]["refund_pending"] = refund_order.order_id
    api = TelegramRefundAPI(bot, store)
    seeded["refunds"] = await reconcile_refunds_async(
        store, orders, api, now=NOW)
    seeded["orders"]["refund_confirmed"] = refund_order.order_id

    try:
        avatar = await free_order("avatar", ProductKey.AVATAR,
                                  target={"file_id": "f6-avatar"})
        await _start(orders, avatar.order_id)
        seeded["orders"]["avatar_executing"] = avatar.order_id
    except Exception as exc:        # noqa: BLE001
        seeded.setdefault("errors", []).append(
            f"avatar: {exc.__class__.__name__}: {exc}")

    try:
        cancelled = await _purchase(service, ProductKey.PERSONALITY,
                                    user=MEMBER_ID, duration=21600,
                                    target={"core_text": "Отмена"})
        current = orders.store.get(cancelled.order.order_id)
        orders.cancel(current.order_id, expected_version=current.version,
                      idempotency_key=f"f6-cancel:{current.order_id}",
                      reason="f6_cancelled", now=NOW)
        seeded["orders"]["cancelled"] = current.order_id
    except Exception as exc:        # noqa: BLE001
        seeded.setdefault("errors", []).append(
            f"cancelled: {exc.__class__.__name__}: {exc}")

    for cap, tag in (("mute", "mute"), ("ban", "ban"),
                     ("media_restrict", "media")):
        result = await _issue_moderation_grant(db, cap, tag=tag)
        seeded["actions"].append({
            "kind": "moderation", "capability": cap,
            "ok": bool(result.issued), "reason": result.reason_code,
            "grant_id": (result.grant.grant_id
                         if result.grant is not None else None),
        })

    directive_orders = {
        "personality": seeded["orders"].get("paid"),
        "task": seeded["orders"].get("free_task"),
        "avatar": seeded["orders"].get("avatar_executing"),
    }
    for source_kind, text, tag in (
            ("personality", "Характер: краткая речь и сухой юмор",
             "personality"),
            ("task", "Поручение: напоминать о поливке цветов", "task"),
            ("avatar", "Аватар: новый снимок на сутки", "avatar")):
        created = await _issue_directive(
            db, source_kind=source_kind, text=text, tag=tag,
            order_id=directive_orders[source_kind])
        seeded["actions"].append({
            "kind": "directive", "source_kind": source_kind,
            "ok": bool(created is not None and created.ok),
            "reason": (None if created is None else created.reason_code),
            "directive_id": (created.directive.directive_id
                             if created is not None and created.directive
                             is not None else None),
        })

    seeded["order_states"] = {
        order_id: {
            "order_id": order_id,
            "status": store.get(order_id).status.value,
            "financial_state": store.get(order_id).financial_state.value,
            "amount": (store.get(order_id).payment.amount_xtr
                       if store.get(order_id).payment is not None else None),
        }
        for order_id in seeded["orders"].values()
        if store.get(order_id) is not None
    }
    (Path(ex["run_root"]) / "seeded-state.json").write_text(
        json.dumps(seeded, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    return seeded
