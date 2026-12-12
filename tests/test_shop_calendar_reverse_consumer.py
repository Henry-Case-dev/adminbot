"""C3 reverse-moderation consumer fix: real provider pre-checkout and
post-pre-checkout material-price freshness.

These tests exercise the *actual* consumer path on the exact calendar
candidate:

* ``ShopModerationIntake.describe`` -> ``confirm`` -> real
  ``ShopPaymentService`` invoice -> real ``handle_pre_checkout`` with
  ``context=None`` so the service resolves its own ``ShopContextProvider``
  (``services/shop_context.py`` -> ``services/stars_payments.validate_pre_checkout``).
* Two settled protected shop contributions (75/50), factor 2000; the reverse
  quote freezes 250 for base 30 and 300 for base 300.
* SC-R5-02 mutates exactly one material commercial input (action base price or
  auction factor) *after* pre-checkout and before ``successful_payment``.

The reverse agreement, claim rows, catalog, orders, store, validator and
refund outbox are real production objects. Only the typed ``unmute`` LLM
payload and the controlled native moderation state are deterministic
prerequisites (formal contract, no natural-language claim).
"""
from __future__ import annotations

import json

import pytest

import tests.test_shop_moderation_intake as ti
from services import shop_claims as claims
from services import shop_moderation_intent as mi
from services import moderation_interaction as interaction
from services.shop_catalog import (
    AuthorizationSource,
    ProductKey,
    ViewerContext,
)
from services.shop_context import (
    AccessSnapshot,
    ClaimContextPort,
    ShopContextProvider,
)
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async

UNMUTE_JSON = json.dumps({
    "capability": "unmute",
    "duration_seconds": 600,
    "target_ref": "reply",
    "target_mention": "Лёху",
    "needs_clarification": False,
})
REVERSE_BUYER = 7009
CONTRIBUTIONS = (
    ("contrib-order-75", ti.BUYER, 75),
    ("contrib-order-50", ti.OTHER, 50),
)


def _catalog_values(stack, *, action_price: int, factor: int = 2000,
                    moderation_price: int = 75):
    values = stack.catalog._settings.values
    values["shop.products.moderation.price_xtr"] = moderation_price
    values["shop.moderation.actions.unmute.enabled"] = True
    values["shop.moderation.actions.unmute.price_xtr"] = action_price
    values["shop.auction.factor_millis"] = factor


def _install_claim_provider(stack, *, access_port=None):
    port = ClaimContextPort(
        stack.shop_store, legacy=None, allow_replacement=True,
        catalog=stack.catalog, now_fn=lambda: ti.NOW)
    provider = ShopContextProvider(
        catalog=stack.catalog,
        access_port=access_port or ti.FakeAccess(),
        slot_port=port, vote_port=ti.FakeVote(),
        effects=stack.service.context_provider._effects,
        claim_port=port, now_fn=lambda: ti.NOW)
    stack.service.context_provider = provider
    return provider


def _seed_contributions(stack, contributions=CONTRIBUTIONS):
    conn = stack.shop_store._conn
    conn.executescript(claims.SHOP_SERVICE_CLAIMS_DDL)
    for ddl in claims.SHOP_CLAIMS_INDEX_DDL:
        conn.execute(ddl)
    conn.commit()
    moment = int(ti.NOW.timestamp())
    resource = claims.moderation_key(ti.CHAT, ti.TARGET)
    existing = {
        claim.holder_order_id for claim in stack.shop_store.live_claims(
            (resource,), now=moment)}
    for order_id, user_id, bid in contributions:
        if order_id in existing:
            continue
        stack.shop_store.insert_claim(claims.Claim(
            resource_key=resource, holder_order_id=order_id,
            holder_user_id=int(user_id),
            mode=claims.ClaimMode.SHARED,
            state=claims.ClaimState.HELD,
            protected=True, holder_ref="controlled-prerequisite",
            value={"kind": "moderation_contribution",
                   "capability": "mute", "vote_id": f"vote:{order_id}"},
            bid_xtr=int(bid), bid_source="stars", revision=1,
            active_until=moment + 3600,
            created_at=moment, updated_at=moment))


class _Patches:
    def __enter__(self):
        self._orig = {
            "read": mi.read_moderation_state,
            "origin": mi.reverse_has_shop_origin,
        }

        async def _read_state(*_args, **_kwargs):
            return interaction.ModerationState(
                member=True, muted=True,
                mute_until=int(ti.NOW.timestamp()) + 600,
                mute_indefinite=False,
                banned=False, ban_until=None, ban_indefinite=False,
                deleted_message_ids=(),
                send_permissions={"can_send_messages": False},
                restricted=True,
                restriction_until=int(ti.NOW.timestamp()) + 600,
                restriction_indefinite=False)

        async def _origin(*_args, **_kwargs):
            return True

        mi.read_moderation_state = _read_state
        mi.reverse_has_shop_origin = _origin
        return self

    def __exit__(self, *exc):
        mi.read_moderation_state = self._orig["read"]
        mi.reverse_has_shop_origin = self._orig["origin"]
        return False


async def _confirmed_reverse(tmp_path, *, action_price: int, factor: int = 2000,
                             contributions=CONTRIBUTIONS):
    stack = ti._stack(
        tmp_path, price=75, llm_payload=UNMUTE_JSON,
        bot=ti.FakeBot(statuses={ti.TARGET: "restricted"}))
    _catalog_values(stack, action_price=action_price, factor=factor)
    _seed_contributions(stack, contributions)
    _install_claim_provider(stack)
    preview = await stack.intake.describe(
        user_id=REVERSE_BUYER, chat_id=ti.CHAT, product_key="moderation",
        text="Снять мут с Лёхи", reply=ti._reply(), duration_seconds=600)
    assert preview.status == ti.STATUS_PREVIEW, preview
    fingerprint = str(preview.preview.get("fingerprint") or "")
    assert fingerprint
    confirmed = await stack.intake.confirm(
        user_id=REVERSE_BUYER, chat_id=ti.CHAT,
        session_id=preview.session_id, expected_fingerprint=fingerprint)
    assert confirmed.status == ti.STATUS_PURCHASED, confirmed
    return stack


async def _pre_checkout(stack, amount, *, context=None, qid="pc",
                        payer=REVERSE_BUYER):
    payload = stack.bot.invoices[-1]["payload"]
    return await stack.service.handle_pre_checkout(
        query_id=qid, payer_user_id=int(payer),
        currency="XTR", total_amount=int(amount),
        invoice_payload=payload, context=context)


async def _adjusted_context(stack, order):
    raw = await stack.service.context_provider(order)
    return stack.service.reverse_adjusted_context(
        raw, product_key=order.product_key,
        user_id=REVERSE_BUYER,
        target=(order.quote.terms or {}).get("params"),
        catalog=stack.catalog)


def _set_action_price(stack, value: int):
    stack.catalog._settings.values[
        "shop.moderation.actions.unmute.price_xtr"] = int(value)


def _set_factor(stack, value: int):
    stack.catalog._settings.values["shop.auction.factor_millis"] = int(value)


async def _approved_order(stack, *, qid: str = "pc"):
    order = stack.orders.store.get(
        stack.orders.store.list_by_user(REVERSE_BUYER)[-1].order_id)
    adjusted = await _adjusted_context(stack, order)
    result = await _pre_checkout(
        stack, order.quote.actual_price_xtr, context=adjusted, qid=qid)
    assert result.approved, result.reason
    return order


async def _pay_and_reconcile(stack, order, *, charge: str):
    refund_calls = []

    async def _refund(**kwargs):
        refund_calls.append(kwargs)
        return True

    stack.bot.refund_star_payment = _refund
    payload = stack.bot.invoices[-1]["payload"]
    payment = await stack.service.handle_successful_payment(
        payer_user_id=REVERSE_BUYER, chat_id=ti.CHAT,
        currency="XTR", total_amount=int(order.quote.actual_price_xtr),
        invoice_payload=payload, charge_id=charge,
        paid_at=ti.NOW, now=ti.NOW)
    api = TelegramRefundAPI(stack.bot, stack.shop_store)
    first = await reconcile_refunds_async(
        stack.shop_store, stack.orders, api, now=ti.NOW)
    calls_after_first = len(refund_calls)
    second = await reconcile_refunds_async(
        stack.shop_store, stack.orders, api, now=ti.NOW)
    return {
        "payment": payment,
        "refund_calls": refund_calls,
        "calls_after_first": calls_after_first,
        "first": first,
        "second": second,
        "order": stack.orders.store.get(order.order_id),
        "outbox": list(stack.shop_store.outbox_entries()),
        "jobs": len(getattr(stack.service.execution_queue, "jobs", [])),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("action_price,expected", [(30, 250), (300, 300)])
async def test_reverse_precheckout_uses_real_provider_agreement(
        tmp_path, action_price, expected):
    """SC-R5-01: ``context=None`` must still approve the frozen reverse quote."""
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=action_price)
        try:
            order = stack.orders.store.get(
                stack.orders.store.list_by_user(REVERSE_BUYER)[-1].order_id)
            assert int(order.quote.actual_price_xtr) == expected
            result = await _pre_checkout(
                stack, expected, context=None, qid="pc-provider")
            assert result.approved, result.reason
            assert stack.orders.store.get(
                order.order_id).status.value == "awaiting_payment"
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_free_zero_precheckout_without_invoice(tmp_path):
    """A product action price of 0 stays free; no invoice/pre-checkout exists.

    Ordinary moderation control (no reverse agreement): the free checkout
    path must not produce an invoice or a paid pre-checkout.
    """
    stack = ti._stack(
        tmp_path, price=75, llm_payload=ti.MUTE_JSON,
        bot=ti.FakeBot(statuses={ti.TARGET: "member"}))
    values = stack.catalog._settings.values
    values["shop.products.moderation.price_xtr"] = 0
    values["shop.moderation.actions.mute.enabled"] = True
    _install_claim_provider(stack)
    try:
        preview = await stack.intake.describe(
            user_id=ti.BUYER, chat_id=ti.CHAT, product_key="moderation",
            text="Заткнуть Лёху", reply=ti._reply(), duration_seconds=600)
        assert int(preview.preview.get("price_xtr") or 0) == 0
        fingerprint = str(preview.preview.get("fingerprint") or "")
        assert fingerprint
        confirmed = await stack.intake.confirm(
            user_id=ti.BUYER, chat_id=ti.CHAT,
            session_id=preview.session_id, expected_fingerprint=fingerprint)
        assert confirmed.status == ti.STATUS_PURCHASED
        assert stack.bot.invoices == []
    finally:
        ti._close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("mutate,label", [
    (lambda s: _set_action_price(s, 30), "base_down"),
    (lambda s: _set_factor(s, 1001), "factor_down"),
])
async def test_reverse_material_price_decrease_after_precheckout_refunds(
        tmp_path, mutate, label):
    """SC-R5-02: a material price decrease must not credit the stale price.

    The buyer confirmed 300 (base) / 250 (factor) and the current canonical
    reverse price is lower. The confirmed money is retained as a credible
    payment credit and refunded exactly once; no stale price effect job runs.
    """
    with _Patches():
        stack = await _confirmed_reverse(
            tmp_path, action_price=300 if label == "base_down" else 30)
        try:
            order = await _approved_order(stack, qid=f"pc-{label}")
            frozen = int(order.quote.actual_price_xtr)
            mutate(stack)
            result = await _pay_and_reconcile(
                stack, order, charge=f"charge-{label}")
            payment = result["payment"]
            assert payment.outcome != "credited", payment
            assert len(result["refund_calls"]) == 1, result
            assert result["calls_after_first"] == 1
            assert result["outbox"] == []
            assert result["jobs"] == 0
            assert result["order"].status.value == "awaiting_payment"
            ledger = [
                [e.kind.value, e.amount_xtr, bool(e.requires_refund)]
                for e in stack.shop_store.entries_for_order(order.order_id)]
            assert ["late_payment_credit", frozen, True] in ledger, ledger
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_unchanged_price_after_precheckout_credits(tmp_path):
    """The unchanged frozen reverse price still activates the effect."""
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        try:
            order = await _approved_order(stack)
            result = await _pay_and_reconcile(
                stack, order, charge="charge-unchanged")
            payment = result["payment"]
            assert payment.outcome == "credited", payment
            assert result["refund_calls"] == []
            assert result["order"].status.value == "paid"
            assert result["jobs"] == 1
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_material_change_after_precheckout_survives_restart(
        tmp_path):
    """A real store re-open between pre-checkout and payment keeps the guard.

    The order/quote/replace agreement is durable; a new service instance must
    still refuse the stale material price and refund the confirmed money once.
    """
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=300)
        order_id = stack.orders.store.list_by_user(REVERSE_BUYER)[-1].order_id
        order = stack.orders.store.get(order_id)
        await _approved_order(stack, qid="pc-restart")
        payload = stack.bot.invoices[-1]["payload"]
        frozen = int(order.quote.actual_price_xtr)
        ti._close(stack)

        reopened = ti._stack(
            tmp_path, price=75, llm_payload=UNMUTE_JSON,
            bot=ti.FakeBot(statuses={ti.TARGET: "restricted"}))
        try:
            _catalog_values(reopened, action_price=30)
            _seed_contributions(reopened)
            _install_claim_provider(reopened)
            fresh = reopened.orders.store.get(order_id)
            assert fresh is not None and fresh.quote is not None
            refund_calls = []

            async def _refund(**kwargs):
                refund_calls.append(kwargs)
                return True

            reopened.bot.refund_star_payment = _refund
            payment = await reopened.service.handle_successful_payment(
                payer_user_id=REVERSE_BUYER, chat_id=ti.CHAT,
                currency="XTR", total_amount=frozen,
                invoice_payload=payload, charge_id="charge-restart",
                paid_at=ti.NOW, now=ti.NOW)
            api = TelegramRefundAPI(reopened.bot, reopened.shop_store)
            await reconcile_refunds_async(
                reopened.shop_store, reopened.orders, api, now=ti.NOW)
            assert payment.outcome != "credited", payment
            assert len(refund_calls) == 1
            assert reopened.orders.store.get(order_id).status.value \
                == "awaiting_payment"
            assert reopened.service.execution_queue.jobs == []
        finally:
            ti._close(reopened)


# --- SHOP-SCHEDULE-CALENDAR-01 r7: unresolved current price -------------
def _invalidate_action_price(stack):
    stack.catalog._settings.values[
        "shop.moderation.actions.unmute.price_xtr"] = "not-a-price"


def _remove_action_price(stack):
    values = stack.catalog._settings.values
    values.pop("shop.moderation.actions.unmute.price_xtr", None)
    values.pop("shop.products.moderation.price_xtr", None)


def _ledger_rows(stack, order_id: str):
    return [
        [entry.kind.value, int(entry.amount_xtr), bool(entry.requires_refund)]
        for entry in stack.shop_store.entries_for_order(order_id)
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("invalidate,label", [
    (_invalidate_action_price, "invalid"),
    (_remove_action_price, "missing"),
])
async def test_reverse_unresolved_current_price_is_refunded(
        tmp_path, invalidate, label):
    """SC-R7-01: an unresolved current price is not coerced to 0.

    Contributions 75+50, base 30, factor 2000 freeze 250.  The bid alone also
    yields ``max(0, ceil(125*2)) == 250``, so a ``None`` current tariff used to
    reproduce the frozen quote and silently credit the stale price.
    """
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        try:
            order = await _approved_order(stack, qid=f"pc-{label}")
            frozen = int(order.quote.actual_price_xtr)
            assert frozen == 250, frozen
            invalidate(stack)
            effective = stack.catalog.effective(
                ProductKey.MODERATION, action_key="unmute")
            assert effective.price_state.value in ("invalid", "missing")
            result = await _pay_and_reconcile(
                stack, order, charge=f"charge-{label}")
            assert result["payment"].outcome != "credited", result["payment"]
            assert len(result["refund_calls"]) == 1, result
            assert result["jobs"] == 0
            assert result["order"].status.value == "awaiting_payment"
            assert ["late_payment_credit", frozen, True] in _ledger_rows(
                stack, order.order_id)
        finally:
            ti._close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("action_price", [0, None])
async def test_reverse_explicit_free_base_price_stays_valid(
        tmp_path, action_price):
    """Explicit 0/NULL one-shot price is CONFIGURED free, never unresolved."""
    with _Patches():
        stack = await _confirmed_reverse(
            tmp_path, action_price=action_price)
        try:
            assert stack.catalog.effective(
                ProductKey.MODERATION, action_key="unmute").price_state.value \
                == "configured"
            order = await _approved_order(stack, qid="pc-free-base")
            frozen = int(order.quote.actual_price_xtr)
            # The active bid still dominates the explicit free base price.
            assert frozen == 250, frozen
            result = await _pay_and_reconcile(
                stack, order, charge="charge-free-base")
            assert result["payment"].outcome == "credited", result["payment"]
            assert result["refund_calls"] == []
            assert result["order"].status.value == "paid"
            assert result["jobs"] == 1
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_explicit_zero_bid_free_checkout(tmp_path):
    """A genuinely free reverse (no bid, explicit 0 base) authorizes free."""
    with _Patches():
        stack = await _confirmed_reverse(
            tmp_path, action_price=0,
            contributions=(("contrib-zero", ti.BUYER, 0),))
        try:
            order = stack.orders.store.list_by_user(REVERSE_BUYER)[-1]
            assert int(order.quote.actual_price_xtr) == 0
            assert order.quote.authorization_source is (
                AuthorizationSource.ZERO_PRICE)
            assert stack.bot.invoices == []
            assert order.status.value in ("authorized_unpaid", "paid")
            assert len(stack.service.execution_queue.jobs) == 1
        finally:
            ti._close(stack)


class _BypassAccess:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, ViewerContext(
            user_id=user_id, is_global_admin=True, global_admin_acl=True))


@pytest.mark.asyncio
async def test_reverse_admin_bypass_survives_unresolved_public_price(tmp_path):
    """An authorized admin reverse stays valid without a configured price.

    The admin reverse is explicitly not tariff-priced (frozen quote 0); a
    later invalid public action price must not block the canonical bypass.
    """
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        try:
            normal = stack.orders.store.list_by_user(REVERSE_BUYER)[-1]
            params = (normal.quote.terms or {}).get("params")
            _install_claim_provider(stack, access_port=_BypassAccess())
            admin_uid = 8801
            draft = stack.orders.create_draft(
                buyer_user_id=admin_uid, product_key=ProductKey.MODERATION,
                chat_id=ti.CHAT)
            raw = await stack.service.context_provider.context_for_offer(
                ProductKey.MODERATION, user_id=admin_uid, chat_id=ti.CHAT,
                duration_seconds=600, target=params)
            adjusted = stack.service.reverse_adjusted_context(
                raw, product_key=ProductKey.MODERATION, user_id=admin_uid,
                target=params, catalog=stack.catalog)
            quoted = stack.orders.freeze_quote(
                draft.order_id, context=adjusted,
                expected_version=draft.version, idempotency_key="q-admin",
                duration_seconds=600, catalog=stack.catalog)
            assert quoted.quote.authorization_source is (
                AuthorizationSource.ADMIN_BYPASS)
            assert int(quoted.quote.actual_price_xtr) == 0
            assert quoted.quote.terms["replace"]["admin"] is True
            awaiting = stack.orders.begin_checkout(
                quoted.order_id, expected_version=quoted.version,
                idempotency_key="bc-admin")
            _invalidate_action_price(stack)

            async def _is_admin(user_id, chat_id=None):
                return True

            stack.grants.is_global_admin = _is_admin
            result = await stack.service.authorize_free(
                awaiting.order_id, user_id=admin_uid,
                expected_version=awaiting.version,
                idempotency_key="free-admin", admin_mode=True,
                now=ti.NOW)
            assert result.outcome == "authorized_unpaid", result
            assert stack.orders.store.get(
                awaiting.order_id).status.value == "authorized_unpaid"
            assert len(stack.service.execution_queue.jobs) == 1
        finally:
            ti._close(stack)


# --- SHOP-SCHEDULE-CALENDAR-01 r7: accepted-charge replay ----------------
@pytest.mark.asyncio
async def test_reverse_accepted_charge_replay_after_material_change_is_idempotent(
        tmp_path):
    """SC-R7-02: replay preserves the original accepted decision.

    After the charge was credited and a job queued, a later material price
    change must not turn the duplicate update into a late_payment credit and
    refund while the original job is retained.
    """
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        try:
            order = await _approved_order(stack)
            frozen = int(order.quote.actual_price_xtr)
            first = await _pay_and_reconcile(
                stack, order, charge="charge-replay")
            assert first["payment"].outcome == "credited"
            assert first["jobs"] == 1
            assert _ledger_rows(stack, order.order_id) == [
                ["payment_credit", frozen, False]]

            _set_action_price(stack, 300)
            refund_calls = []

            async def _refund(**kwargs):
                refund_calls.append(kwargs)
                return True

            stack.bot.refund_star_payment = _refund
            payload = stack.bot.invoices[-1]["payload"]
            replay = await stack.service.handle_successful_payment(
                payer_user_id=REVERSE_BUYER, chat_id=ti.CHAT,
                currency="XTR", total_amount=frozen,
                invoice_payload=payload, charge_id="charge-replay",
                paid_at=ti.NOW, now=ti.NOW)
            api = TelegramRefundAPI(stack.bot, stack.shop_store)
            await reconcile_refunds_async(
                stack.shop_store, stack.orders, api, now=ti.NOW)
            assert replay.outcome == "replayed", replay
            assert replay.refund_pending is False
            assert refund_calls == []
            assert _ledger_rows(stack, order.order_id) == [
                ["payment_credit", frozen, False]]
            assert len(stack.service.execution_queue.jobs) == 1
            assert stack.orders.store.get(
                order.order_id).status.value == "paid"
            assert list(stack.shop_store.outbox_entries()) == []
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_accepted_charge_foreign_payer_is_not_replayed(tmp_path):
    """The replay shortcut must not swallow a foreign-payer duplicate."""
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        try:
            order = await _approved_order(stack)
            frozen = int(order.quote.actual_price_xtr)
            first = await _pay_and_reconcile(
                stack, order, charge="charge-foreign-payer")
            assert first["payment"].outcome == "credited"
            assert first["jobs"] == 1
            payload = stack.bot.invoices[-1]["payload"]
            replay = await stack.service.handle_successful_payment(
                payer_user_id=ti.OTHER, chat_id=ti.CHAT,
                currency="XTR", total_amount=frozen,
                invoice_payload=payload, charge_id="charge-foreign-payer",
                paid_at=ti.NOW, now=ti.NOW)
            assert replay.outcome != "replayed", replay
            credits = [row for row in _ledger_rows(stack, order.order_id)
                       if row[0] == "payment_credit"]
            assert credits == [["payment_credit", frozen, False]]
            assert len(stack.service.execution_queue.jobs) == 1
        finally:
            ti._close(stack)


@pytest.mark.asyncio
async def test_reverse_accepted_charge_replay_survives_restart(tmp_path):
    """SC-R7-02 durability: a reopened store keeps the accepted replay."""
    with _Patches():
        stack = await _confirmed_reverse(tmp_path, action_price=30)
        order_id = stack.orders.store.list_by_user(REVERSE_BUYER)[-1].order_id
        order = stack.orders.store.get(order_id)
        frozen = int(order.quote.actual_price_xtr)
        result = await _pay_and_reconcile(
            stack, order, charge="charge-replay-restart")
        assert result["payment"].outcome == "credited"
        assert result["jobs"] == 1
        payload = stack.bot.invoices[-1]["payload"]
        job_ref = stack.orders.store.get(order_id).execution_ref
        assert job_ref
        ti._close(stack)

        reopened = ti._stack(
            tmp_path, price=75, llm_payload=UNMUTE_JSON,
            bot=ti.FakeBot(statuses={ti.TARGET: "restricted"}))
        try:
            _catalog_values(reopened, action_price=300)
            _seed_contributions(reopened)
            _install_claim_provider(reopened)
            refund_calls = []

            async def _refund(**kwargs):
                refund_calls.append(kwargs)
                return True

            reopened.bot.refund_star_payment = _refund
            replay = await reopened.service.handle_successful_payment(
                payer_user_id=REVERSE_BUYER, chat_id=ti.CHAT,
                currency="XTR", total_amount=frozen,
                invoice_payload=payload, charge_id="charge-replay-restart",
                paid_at=ti.NOW, now=ti.NOW)
            api = TelegramRefundAPI(reopened.bot, reopened.shop_store)
            await reconcile_refunds_async(
                reopened.shop_store, reopened.orders, api, now=ti.NOW)
            assert replay.outcome == "replayed", replay
            assert refund_calls == []
            assert _ledger_rows(reopened, order_id) == [
                ["payment_credit", frozen, False]]
            assert reopened.service.execution_queue.jobs == []
            current = reopened.orders.store.get(order_id)
            assert current.status.value == "paid"
            assert current.execution_ref == job_ref
            assert list(reopened.shop_store.outbox_entries()) == []
        finally:
            ti._close(reopened)
