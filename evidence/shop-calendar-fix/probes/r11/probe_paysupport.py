"""Drive the real /paysupport handler after an accepted-but-unexecuted payment."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(os.environ["SHOP_R11_REPO"])
sys.path.insert(0, str(REPO))

from handlers import shop as shop_handler  # noqa: E402
from services import action_grants  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from tests.support.vote_simulation import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_CHAT,
)
from tests.test_shop_acceptance_virtual_e2e import make_stack  # noqa: E402


class Msg:
    def __init__(self, text, user_id):
        self.text = text
        self.from_user = SimpleNamespace(id=int(user_id))
        self.chat = SimpleNamespace(id=int(DEFAULT_CHAT))
        self.replies = []

    async def answer(self, text, **_kwargs):
        self.replies.append(text)


async def main():
    root = Path(tempfile.mkdtemp(prefix="shop-r11-support-",
                                 dir="/tmp/opencode/shop-r11-exec"))
    stack = await make_stack(root)
    try:
        paid = await stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=DEFAULT_BUYER,
            chat_id=DEFAULT_CHAT, now=stack.now)
        scope = f"chat:{DEFAULT_CHAT}"
        stop = await action_grants.engage_emergency_stop(
            stack.db, scope_key=scope, admin_verified=True,
            reason="r11-paysupport-probe", now=stack.now.timestamp())
        try:
            result = await stack.service.handle_successful_payment(
                payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
                currency="XTR", total_amount=int(paid.invoice.amount_xtr),
                invoice_payload=paid.invoice.payload,
                charge_id="charge:probe-support", paid_at=stack.now,
                now=stack.now)
            assert result.enqueued is False, result
        finally:
            await action_grants.clear_emergency_stop(
                stack.db, scope_key=scope, admin_verified=True,
                expected_generation=stop.generation, now=stack.now.timestamp())

        shop_handler.setup_shop(stack.service)
        buyer = Msg(f"/paysupport {paid.order.order_id}", DEFAULT_BUYER)
        await shop_handler.shop_paysupport(buyer)
        stranger = Msg(f"/paysupport {paid.order.order_id}", 7999)
        await shop_handler.shop_paysupport(stranger)
        unknown = Msg("/paysupport", DEFAULT_BUYER)
        await shop_handler.shop_paysupport(unknown)
        print(json.dumps({
            "buyer_reply": buyer.replies,
            "stranger_reply": stranger.replies,
            "no_order_reply": unknown.replies,
            "pass": (
                len(buyer.replies) == 1
                and "Заказ " in buyer.replies[0]
                and "Подтверждено Stars: 20" in buyer.replies[0]
                and stranger.replies
                and "Заказ не найден" in stranger.replies[0]
                and unknown.replies
                and "Поддержка магазина" in unknown.replies[0]),
        }, ensure_ascii=False, indent=2))
    finally:
        await stack.close()


if __name__ == "__main__":
    asyncio.run(main())
