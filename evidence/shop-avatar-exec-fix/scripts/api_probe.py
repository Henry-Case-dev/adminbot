#!/usr/bin/env python3
"""API/invariant probe for the SHOP-EXEC-AVATAR-01 corrective candidate.

Covers the executor's D1/D2/D3 findings on the real FastAPI app and the real
``ShopPaymentService`` / ``AvatarPurchaseService``.  Only Telegram
(invoice/download), the profile port and the execution queue/grants are faked
(external boundaries).  Every order, quote, invoice and avatar asset is real.

Run from the candidate worktree:
  /home/node/.venvs/adminbot/bin/python \
      evidence/shop-avatar-exec-fix/scripts/api_probe.py \
      --out evidence/shop-avatar-exec-fix/checks/api-probe.json
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

WORKTREE = Path("/scratch/worktrees/b09e23f3a1543f6e/"
                "EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2")
sys.path.insert(0, str(WORKTREE))

from fastapi.testclient import TestClient  # noqa: E402

import tests.test_shop_web as t  # noqa: E402
from handlers import shop as handlers_shop  # noqa: E402
from services import shop_avatar  # noqa: E402
from services.shop_avatar import (  # noqa: E402
    AvatarAssetStore,
    ProfilePhoto,
    SQLiteAvatarStore,
)
from services.shop_avatar_effect import (  # noqa: E402
    AvatarPurchaseError,
    AvatarPurchaseService,
)
from services.shop_orders import FinancialState, OrderStatus  # noqa: E402


def _png() -> bytes:
    return base64.b64decode(t._TINY_PNG_B64)


class _Profile:
    def __init__(self, content: bytes) -> None:
        self.content = content

    async def current_photo(self, *, with_bytes: bool = True):
        return ProfilePhoto(
            file_unique_id="probe-base", file_id="fid:probe-base",
            content=(self.content if with_bytes else b""), mime="image/png")


class _Stack:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.h = t._Harness()
        self.avatar_store = SQLiteAvatarStore(str(root / "avatar.db"))
        self.avatar_store.ensure_schema()
        self.assets = AvatarAssetStore(directory=root / "assets")
        self.purchase = AvatarPurchaseService(
            shop=self.h.service, store=self.avatar_store,
            assets=self.assets, profile=_Profile(_png()))
        self.h.service.set_checkout_preflight(self.purchase.preflight_order)
        self.h.service.set_checkout_target_validator(
            self.purchase.validate_target)

        async def _download(file_id):
            if str(file_id) == "fid-valid":
                return io.BytesIO(_png())
            raise RuntimeError("unknown file_id")

        self.h.bot.download = _download
        self.settings_patch = patch.object(
            t.deps_mod, "settings",
            types.SimpleNamespace(API_TOKEN=t.TEST_TOKEN))
        self.handler_patch = patch.object(
            handlers_shop, "_shop_service", self.h.service)

    def __enter__(self):
        self.settings_patch.start()
        self.handler_patch.start()
        return self

    def __exit__(self, *exc) -> None:
        self.handler_patch.stop()
        self.settings_patch.stop()
        self.avatar_store.close()

    def rows(self, user_id: int) -> list[dict]:
        return [{
            "order_id": o.order_id,
            "status": getattr(o.status, "value", str(o.status)),
            "financial_state": getattr(o.financial_state, "value",
                                       str(o.financial_state)),
            "payment": None if o.payment is None else "present",
        } for o in self.h.store.list_by_user(user_id)]


def _post(client, user_id: int, target, *, kind=None) -> dict:
    body = {"product_key": "avatar", "duration_seconds": 3600,
            "target": target}
    if kind:
        body["kind"] = kind
    resp = client.post("/api/shop/checkout", headers=t.headers(user_id),
                       json=body)
    return {"status": resp.status_code, "body": resp.json()}


async def _chat_invoice_failure() -> dict:
    import shutil

    import tests.test_shop_avatar_effect as a
    from services.shop_avatar_effect import AvatarSource

    root = Path(tempfile.mkdtemp(prefix="exec-avatar-chat-"))
    stack = await a.make_stack(root, price=15)
    try:
        preview = await stack.avatar.prepare(
            source=AvatarSource(a.PNG, "image/png", "sent"),
            user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)

        async def boom(**kwargs):
            raise RuntimeError("invoice transport down")

        stack.bot.send_invoice = boom
        error = None
        try:
            await stack.avatar.confirm(preview.order_id, user_id=a.BUYER,
                                       chat_id=a.CHAT)
        except Exception as exc:      # noqa: BLE001 - expected refusal
            error = f"{exc.__class__.__name__}: {exc}"
        order = stack.store.get(preview.order_id)
        return {
            "entrypoint": "AvatarPurchaseService.confirm",
            "error": error,
            "order_status": getattr(order.status, "value", str(order.status)),
            "financial_state": getattr(order.financial_state, "value",
                                       str(order.financial_state)),
            "payment": None if order.payment is None else "present",
            "invoices": len(stack.bot.invoices),
        }
    finally:
        await a.close_stack(stack)
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result: dict = {"cases": [], "chat": None}

    with tempfile.TemporaryDirectory(prefix="avatar-api-probe-") as tmp:
        root = Path(tmp)
        with _Stack(root) as stack, TestClient(stack.h.app()) as client, \
                patch.object(shop_avatar, "avatar_asset_dir",
                             lambda: stack.assets.directory):
            stack.h.service.set_checkout_target_validator(None)

            # D2: no validator installed -> no invoice, no order.
            result["cases"].append({
                "name": "arbitrary file_id (no validator)",
                **_post(client, t.USER_ID, {"file_id": "arbitrary-not-resolved"}),
                "orders": stack.rows(t.USER_ID),
                "invoices": len(stack.h.bot.invoices),
            })

            stack.h.service.set_checkout_target_validator(
                stack.purchase.validate_target)

            # D2: arbitrary payloads refused before draft/quote.
            for name, target in [
                ("arbitrary file_id", {"file_id": "arbitrary-not-resolved"}),
                ("arbitrary asset_id", {"asset_id": "avat_missing"}),
                ("arbitrary media_ref", {"media_ref": {"ref_id": "missing"}}),
                ("description+mime", {"description": "x.png",
                                      "mime_type": "image/png"}),
                ("avatar_name", {"avatar_name": "x.png"}),
                ("avatar_name+mime", {"avatar_name": "x.png",
                                      "mime_type": "image/png"}),
            ]:
                result["cases"].append({
                    "name": name,
                    **_post(client, t.USER_ID, target),
                    "orders": stack.rows(t.USER_ID),
                    "invoices": len(stack.h.bot.invoices),
                })

            # Valid chat media (real server download) -> invoice.
            result["cases"].append({
                "name": "valid chat file_id",
                **_post(client, t.USER_ID,
                        {"file_id": "fid-valid", "origin": "sent"}),
                "orders": stack.rows(t.USER_ID),
                "invoices": len(stack.h.bot.invoices),
            })

        # Fresh stack for the valid asset / D1 / D3 states.
        with tempfile.TemporaryDirectory(prefix="avatar-api-probe-2-") as tmp2:
            root2 = Path(tmp2)
            with _Stack(root2) as stack2, \
                    TestClient(stack2.h.app()) as client2, \
                    patch.object(shop_avatar, "avatar_asset_dir",
                                 lambda: stack2.assets.directory):
                asset = asyncio.run(stack2.assets.save(
                    None, chat_id=t.CHAT_ID, content=_png(),
                    mime="image/png", kind="source", key="probe-valid"))
                result["cases"].append({
                    "name": "valid admin/asset asset_id",
                    **_post(client2, t.USER_ID,
                            {"asset_id": asset.asset_id}),
                    "orders": stack2.rows(t.USER_ID),
                    "invoices": len(stack2.h.bot.invoices),
                })

            # D1 web: invoice transport failure after begin_checkout.
            with tempfile.TemporaryDirectory(
                    prefix="avatar-api-probe-3-") as tmp3:
                root3 = Path(tmp3)
                with _Stack(root3) as stack3, \
                        TestClient(stack3.h.app()) as client3, \
                        patch.object(shop_avatar, "avatar_asset_dir",
                                     lambda: stack3.assets.directory):
                    asset = asyncio.run(stack3.assets.save(
                        None, chat_id=t.CHAT_ID, content=_png(),
                        mime="image/png", kind="source", key="probe-d1"))

                    async def invoice_boom(**kwargs):
                        raise RuntimeError("invoice transport down")

                    stack3.h.bot.create_invoice_link = invoice_boom
                    case = _post(client3, t.USER_ID,
                                 {"asset_id": asset.asset_id})
                    rows = client3.get(
                        "/api/shop/orders",
                        headers=t.headers(t.USER_ID)).json()["orders"]
                    result["cases"].append({
                        "name": "paid invoice transport failure",
                        **case,
                        "orders": stack3.rows(t.USER_ID),
                        "orders_api": rows,
                        "invoices": len(stack3.h.bot.invoices),
                    })

                # D3: real AvatarPurchaseError routes to chat-photo instruction.
                with tempfile.TemporaryDirectory(
                        prefix="avatar-api-probe-4-") as tmp4:
                    root4 = Path(tmp4)
                    with _Stack(root4) as stack4, \
                            TestClient(stack4.h.app()) as client4:

                        async def deny(order, context):
                            raise AvatarPurchaseError("source_missing")

                        stack4.h.service.set_checkout_preflight(deny)
                        case = _post(client4, t.USER_ID,
                                     {"file_id": "fid-valid",
                                      "origin": "sent"})
                        result["cases"].append({
                            "name": "real AvatarPurchaseError preflight",
                            **case,
                            "orders": stack4.rows(t.USER_ID),
                            "invoices": len(stack4.h.bot.invoices),
                        })

                # D3: free/admin authorization failure after begin_checkout.
                with tempfile.TemporaryDirectory(
                        prefix="avatar-api-probe-5-") as tmp5:
                    root5 = Path(tmp5)
                    with _Stack(root5) as stack5, \
                            TestClient(stack5.h.app()) as client5:
                        asset = asyncio.run(stack5.assets.save(
                            None, chat_id=t.CHAT_ID, content=_png(),
                            mime="image/png", kind="source",
                            key="probe-free"))

                        async def authorize_boom(*a, **kw):
                            raise RuntimeError("authorize down")

                        stack5.h.service.authorize_free = authorize_boom
                        case = _post(client5, t.ADMIN_ID,
                                     {"asset_id": asset.asset_id},
                                     kind="admin")
                        result["cases"].append({
                            "name": "free/admin authorization failure",
                            **case,
                            "orders": stack5.rows(t.ADMIN_ID),
                            "invoices": len(stack5.h.bot.invoices),
                        })

                # D3: admin upload -> real asset -> admin free run.
                with tempfile.TemporaryDirectory(
                        prefix="avatar-api-probe-6-") as tmp6:
                    root6 = Path(tmp6)
                    with _Stack(root6) as stack6, \
                            TestClient(stack6.h.app()) as client6, \
                            patch.object(shop_avatar, "avatar_asset_dir",
                                         lambda: stack6.assets.directory):
                        up = client6.post(
                            "/api/shop/admin/avatar/upload",
                            headers=t.headers(t.ADMIN_ID),
                            json={"filename": "a.png", "mime": "image/png",
                                  "data_base64": t._TINY_PNG_B64}).json()
                        case = _post(client6, t.ADMIN_ID,
                                     {"asset_id": up["asset_id"],
                                      "description": "a.png"},
                                     kind="admin")
                        result["cases"].append({
                            "name": "admin upload + admin checkout",
                            **case,
                            "upload": up,
                            "orders": stack6.rows(t.ADMIN_ID),
                            "invoices": len(stack6.h.bot.invoices),
                        })

    result["chat"] = asyncio.run(_chat_invoice_failure())

    verdict = {
        "d1_web": all(
            not any(o["status"] == "awaiting_payment"
                    for o in c.get("orders", []))
            for c in result["cases"]
            if c["name"] == "paid invoice transport failure"),
        "d1_chat": (result["chat"]["order_status"] != "awaiting_payment"),
        "d2_no_order_on_refusal": all(
            not c.get("orders")
            for c in result["cases"]
            if c["name"] in {
                "arbitrary file_id (no validator)", "arbitrary file_id",
                "arbitrary asset_id", "arbitrary media_ref",
                "description+mime", "avatar_name", "avatar_name+mime"}
        ),
        "d2_valid_media_invoice": all(
            c["body"].get("status") in ("invoice_created", "authorized_unpaid")
            for c in result["cases"]
            if c["name"] in {"valid chat file_id",
                             "valid admin/asset asset_id",
                             "admin upload + admin checkout"}
        ),
        "d3_human_copy": all(
            (".." not in c["body"].get("message", "")
             and "authorize down" not in c["body"].get("message", ""))
            for c in result["cases"]
            if c["name"] in {"real AvatarPurchaseError preflight",
                             "free/admin authorization failure"}
        ),
    }
    result["verdict"] = ("PASS" if all(verdict.values()) else "FAIL")
    result["checks"] = verdict
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
