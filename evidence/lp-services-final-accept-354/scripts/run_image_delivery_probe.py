"""Exact-candidate probe: image package purchase -> real worker -> simulated
external image provider -> durable artifact -> real delivery path.

Only the external boundaries are simulated per AGENTS §5.1:
- Telegram transport/Bot API (FakeTelegramSession via tests.support.vote_simulation
  + a recording photo-send function);
- Stars payment boundary (ordinary invoice/successful_payment on the isolated
  test database);
- external image provider response/pixels (services.image_provider_sim with a
  trusted SimulationContext, scoped to the canonical test chat).

Real product paths exercised: ShopCatalog quote/invoice, ShopPaymentService
payment/ledger, ShopOrderExecuteWorker + ShopEffectRegistry, real image package
effect (image_credits grant), image_generation.produce_artifact/deliver_artifact
(reservation/commit, artifact persistence, media delivery receipt).
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from config.settings import Settings, settings  # noqa: E402
from services import image_credits, image_generation, image_provider_sim as sim  # noqa: E402
from services import worker_budget  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_orders import OrderStatus  # noqa: E402
from tests.test_shop_acceptance_virtual_e2e import (  # noqa: E402
    PRICES,
    make_stack,
)
from tests.support.vote_simulation import DEFAULT_BUYER, DEFAULT_CHAT  # noqa: E402


async def main() -> int:
    checks: list[dict] = []

    def check(name: str, expected, actual) -> None:
        ok = expected == actual
        checks.append({"name": name, "expected": expected, "actual": actual,
                       "ok": ok})
        if not ok:
            raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")

    work = Path(tempfile.mkdtemp(prefix="lp-services-354-image-probe-",
                                 dir="/tmp/opencode"))
    artifact_dir = work / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    previous_artifact_dir = os.environ.get("IMAGE_ARTIFACT_DIR")
    os.environ["IMAGE_ARTIFACT_DIR"] = str(artifact_dir)
    orig_enabled = Settings.IMAGE_PROVIDER_SIMULATION_ENABLED
    orig_state = Settings.IMAGE_PROVIDER_SIMULATION_STATE
    try:
        stack = await make_stack(work / "stack")
        try:
            buyer = DEFAULT_BUYER
            chat = DEFAULT_CHAT
            expected_price = PRICES[ProductKey.IMAGE_GENERATION]
            check("server_price_is_20_xtr", 20, expected_price)

            # 1. Paid package purchase through the real checkout/payment path.
            result = await stack.service.start_purchase(
                ProductKey.IMAGE_GENERATION, user_id=buyer, chat_id=chat,
                now=stack.now)
            order = result.order
            invoice = result.invoice
            check("package_checkout_awaits_payment", OrderStatus.AWAITING_PAYMENT,
                  order.status)
            check("invoice_amount_matches_server_price",
                  expected_price, int(invoice.amount_xtr))
            check("no_credit_grant_before_payment", 0,
                  (await image_credits.balance(
                      stack.db, chat_id=chat, user_id=buyer,
                      day=worker_budget.image_day(chat)))["paid_available"])

            payment = await stack.service.handle_successful_payment(
                payer_user_id=buyer, chat_id=chat, currency="XTR",
                total_amount=expected_price,
                invoice_payload=invoice.payload,
                charge_id="probe-image-package-charge",
                paid_at=stack.now, now=stack.now)
            check("virtual_payment_enqueued", True, payment.enqueued)
            worker_results = await stack.run_shop_worker()
            check("worker_completed_package_effect", ["completed"],
                  [r.status for r in worker_results])
            delivered_order = stack.shop_store.get(order.order_id)
            check("paid_package_order_delivered", OrderStatus.DELIVERED,
                  delivered_order.status)
            lot = await image_credits.lot_for_order(stack.db, order.order_id)
            check("one_durable_pack_lot_quantity_3", 3,
                  None if lot is None else int(lot["quantity"]))
            balance_after_purchase = await image_credits.balance(
                stack.db, chat_id=chat, user_id=buyer,
                day=worker_budget.image_day(chat))
            check("paid_balance_after_purchase", 3,
                  balance_after_purchase["paid_available"])

            # Replaying the same paid charge / worker tick must not add a
            # second lot or a second external payment.
            replay = await stack.service.handle_successful_payment(
                payer_user_id=buyer, chat_id=chat, currency="XTR",
                total_amount=expected_price, invoice_payload=invoice.payload,
                charge_id="probe-image-package-charge",
                paid_at=stack.now, now=stack.now)
            check("duplicate_payment_not_enqueued", False, replay.enqueued)
            second_tick = await stack.run_shop_worker()
            check("worker_tick_after_replay_no_jobs", [], second_tick)
            balance_after_replay = await image_credits.balance(
                stack.db, chat_id=chat, user_id=buyer,
                day=worker_budget.image_day(chat))
            check("replay_no_extra_credit", 3,
                  balance_after_replay["paid_available"])

            # 2. Real generation path with ONLY external provider simulated.
            day = worker_budget.image_day(chat)
            await image_credits.reserve_credit(
                stack.db, chat_id=chat, user_id=buyer, idem_key="probe-free",
                day=day, free_limit=1)

            # Deterministic product config resolver (no real provider config
            # or environment secret is read); generation itself runs real.
            orig_resolve_str = image_generation._resolve_str
            orig_resolve_bool = image_generation._resolve_bool
            orig_freq = image_generation.image_freq_state
            orig_mode = image_generation.image_reserve_mode
            orig_async_client = httpx.AsyncClient
            orig_send = None
            from services import telegram_send
            orig_send = telegram_send.send_photo_with_id
            sent: list[dict] = []

            async def _fake_send(bot, chat_id, photo, reply_to_message_id=None):
                data = getattr(photo, "data", photo)
                if not isinstance(data, (bytes, bytearray)):
                    data = bytes(data)
                sent.append({"chat_id": int(chat_id),
                             "reply_to": reply_to_message_id,
                             "bytes": bytes(data),
                             "sha256": hashlib.sha256(bytes(data)).hexdigest()})
                return 9001

            async def _freq(_chat_id, _user_id=None):
                return image_generation.ImageFreqDecision(
                    applied=False, allowed=True, limits=None,
                    remaining_seconds=0)

            async def _mode(_chat_id):
                return "reserve", "ok"

            def _bomb(*_a, **_k):
                raise AssertionError("real network client was constructed")

            try:
                Settings.IMAGE_PROVIDER_SIMULATION_ENABLED = True
                Settings.IMAGE_PROVIDER_SIMULATION_STATE = ""
                image_generation._resolve_str = (
                    lambda key, default: {
                        "models.image_base_url": "https://sim.invalid/v1",
                        "models.image_model": "sim-model",
                        "keys.image_api_key": "",
                    }.get(key, default))
                image_generation._resolve_bool = (
                    lambda key, default: False)
                image_generation.image_freq_state = _freq
                image_generation.image_reserve_mode = _mode
                httpx.AsyncClient = _bomb
                telegram_send.send_photo_with_id = _fake_send
                image_generation.set_entitlement_db(stack.db)

                token = sim.activate(sim.SimulationContext(
                    operation="generate", scenario="success",
                    chat_id=chat, model="sim-model",
                    width=64, height=64, response_form="b64"))
                try:
                    production = await image_generation.produce_artifact(
                        stack.bot, chat, "нарисуй тестового кота",
                        user_id=buyer, db=stack.db,
                        correlation_id="lp-services-final-accept-354-image",
                        source="probe")
                    check("simulated_provider_produced_deliverable", True,
                          bool(production.deliverable))
                    check("provider_sim_called_once", 1, len(sim.calls()))
                    check("provider_sim_marked_test_bytes", True,
                          b"TEST/SIMULATED" in bytes(
                              production.result.content or b""))
                    artifact = production.artifact
                    check("durable_artifact_created", True,
                          artifact is not None)
                    balance_before_delivery = await image_credits.balance(
                        stack.db, chat_id=chat, user_id=buyer,
                        day=worker_budget.image_day(chat))
                    check("credit_reserved_not_consumed_before_delivery", 2,
                          balance_before_delivery["paid_available"])

                    delivery = await image_generation.deliver_artifact(
                        stack.bot, production, db=stack.db)
                    check("delivery_succeeded", True, bool(delivery.ok))
                    check("one_photo_sent", 1, len(sent))
                    check("sent_bytes_are_artifact_bytes", True,
                          sent[0]["bytes"] == bytes(
                              production.result.content or b""))
                    check("delivery_message_id_recorded", 9001,
                          int(delivery.tg_message_id or 0))
                    if artifact is not None:
                        check("artifact_stored_flag", True, bool(artifact.stored))
                        path = image_generation.artifact_dir() / artifact.filename
                        check("artifact_file_exists", True, path.is_file())
                        check("artifact_file_bytes_match", True,
                              path.read_bytes() == sent[0]["bytes"])
                    balance_after_delivery = await image_credits.balance(
                        stack.db, chat_id=chat, user_id=buyer,
                        day=worker_budget.image_day(chat))
                    check("one_paid_credit_consumed_after_delivery", 2,
                          balance_after_delivery["paid_available"])
                    check("no_reservation_left_open", 0,
                          int(balance_after_delivery.get("reserved") or 0))
                finally:
                    sim.deactivate(token)
            finally:
                image_generation._resolve_str = orig_resolve_str
                image_generation._resolve_bool = orig_resolve_bool
                image_generation.image_freq_state = orig_freq
                image_generation.image_reserve_mode = orig_mode
                httpx.AsyncClient = orig_async_client
                telegram_send.send_photo_with_id = orig_send
                image_generation.set_entitlement_db(None)
        finally:
            await stack.close()
    finally:
        if previous_artifact_dir is None:
            os.environ.pop("IMAGE_ARTIFACT_DIR", None)
        else:
            os.environ["IMAGE_ARTIFACT_DIR"] = previous_artifact_dir
        Settings.IMAGE_PROVIDER_SIMULATION_ENABLED = orig_enabled
        Settings.IMAGE_PROVIDER_SIMULATION_STATE = orig_state
        shutil.rmtree(work, ignore_errors=True)

    out = {
        "probe": "lp-services-354-image-delivery",
        "candidate": "c14067c2da9160f0bd863d94dc60af9224dfd406",
        "candidate_tree": "ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "all_passed": all(c["ok"] for c in checks),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks": checks,
    }
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "checks"},
                     ensure_ascii=False))
    for c in checks:
        print(("PASS" if c["ok"] else "FAIL"), c["name"],
              repr(c["expected"]), "==", repr(c["actual"]))
    return 0 if out["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
