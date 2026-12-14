#!/usr/bin/env python3
"""Checkout-boundary probe (D1) for SHOP-EXEC-AVATAR-01.

The same script runs against the corrective worktree and against the exact
base ``70a34a62`` (``--worktree``). Only Telegram (invoice transport,
download) and the profile port are faked; orders, quotes, invoices, avatar
sessions/assets and the web app are the real code of the worktree under test.

Cases
  W1  web paid checkout, ``create_invoice_link`` returns None
  W2  web paid checkout, ``create_invoice_link`` returns ""
  W3  immediate web retry after W1 (slot must be free)
  W4  web free/admin checkout, authorization write fails after preflight
  W5  candidate-only negative control: sent invoice survives abandon
  C1  chat confirm, ``send_invoice`` returns None
  C2  chat confirm (0 Stars), ``authorize_free`` fails
  C3  candidate-only negative control: sent invoice survives abandon

Usage:
  python evidence/shop-avatar-fix-r3/scripts/api_probe.py \
      --worktree <path> --out <json>
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import importlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

RESULT: dict = {}


def _store_files(assets, session) -> list[str]:
    files: list[str] = []
    for asset_id in (session.source_asset_id, session.baseline_asset_id):
        if asset_id:
            files.extend(p.name for p in assets.directory.glob(f"{asset_id}.*"))
    return sorted(files)


def _expectations_pass(case: dict) -> bool:
    return all(bool(e["got"] == e["want"]) for e in case["expectations"])


def _record(cases: list[dict], name: str, observed: dict,
            expectations: list[tuple[str, object, object]]) -> None:
    case = {
        "name": name,
        "observed": observed,
        "expectations": [
            {"property": prop, "want": want, "got": got}
            for prop, want, got in expectations
        ],
    }
    case["pass"] = _expectations_pass(case)
    cases.append(case)


# ---------------------------------------------------------------------------
# web boundary
# ---------------------------------------------------------------------------


class _Profile:
    def __init__(self, content: bytes) -> None:
        self.content = content

    async def current_photo(self, *, with_bytes: bool = True):
        from services.shop_avatar import ProfilePhoto

        return ProfilePhoto(
            file_unique_id="probe-base", file_id="fid:probe-base",
            content=(self.content if with_bytes else b""), mime="image/png")


class _WebStand:
    """Real web app + real shop/avatar stores, fake Telegram boundaries."""

    def __init__(self, root: Path) -> None:
        t = importlib.import_module("tests.test_shop_web")
        from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore
        from services.shop_avatar_effect import AvatarPurchaseService

        self.t = t
        self.root = root
        self.h = t._Harness()
        self.png = base64.b64decode(t._TINY_PNG_B64)
        self.avatar_store = SQLiteAvatarStore(str(root / "avatar.db"))
        self.avatar_store.ensure_schema()
        self.assets = AvatarAssetStore(directory=root / "assets")
        self.purchase = AvatarPurchaseService(
            shop=self.h.service, store=self.avatar_store,
            assets=self.assets, profile=_Profile(self.png))
        self.h.service.set_checkout_preflight(self.purchase.preflight_order)
        self.wiring = {"preflight": "installed"}
        validator = getattr(self.h.service, "set_checkout_target_validator",
                            None)
        if callable(validator) and hasattr(self.purchase, "validate_target"):
            validator(self.purchase.validate_target)
            self.wiring["target_validator"] = "installed"
        else:
            self.wiring["target_validator"] = "absent (base)"
        abort = getattr(self.h.service, "set_checkout_abort", None)
        if callable(abort) and hasattr(self.purchase, "abandon_checkout"):
            abort(self.purchase.abandon_checkout)
            self.wiring["checkout_abort"] = "installed"
        else:
            self.wiring["checkout_abort"] = "absent (base)"

        async def _download(file_id):
            if str(file_id) == "fid-valid":
                return io.BytesIO(self.png)
            raise RuntimeError("unknown file_id")

        self.h.bot.download = _download
        self.settings_patch = patch.object(
            t.deps_mod, "settings",
            SimpleNamespace(API_TOKEN=t.TEST_TOKEN))
        self.handler_patch = patch.object(
            t.handlers_shop, "_shop_service", self.h.service)

    def __enter__(self):
        self.settings_patch.start()
        self.handler_patch.start()
        return self

    def __exit__(self, *exc) -> None:
        self.handler_patch.stop()
        self.settings_patch.stop()
        self.avatar_store.close()

    def post(self, client, user_id: int, target: dict, *, kind=None) -> dict:
        body = {"product_key": "avatar", "duration_seconds": 3600,
                "target": target}
        if kind:
            body["kind"] = kind
        resp = client.post("/api/shop/checkout",
                           headers=self.t.headers(user_id), json=body)
        try:
            payload = resp.json()
        except Exception:      # noqa: BLE001
            payload = {"raw": resp.text[:400]}
        return {"http": resp.status_code, "body": payload}

    def snapshot(self, order_id: str | None) -> dict:
        if not order_id:
            return {"order": None, "session": None, "asset_files": []}
        try:
            order = self.h.store.get(order_id)
        except Exception:      # noqa: BLE001
            order = None
        try:
            session = asyncio.run(self.avatar_store.get(str(order_id)))
        except Exception:      # noqa: BLE001
            session = None
        return {
            "order": None if order is None else {
                "status": getattr(order.status, "value", str(order.status)),
                "financial_state": getattr(
                    order.financial_state, "value", str(order.financial_state)),
                "payment": order.payment is not None,
            },
            "session": None if session is None else {
                "status": session.status,
                "source_asset_id": session.source_asset_id,
                "baseline_asset_id": session.baseline_asset_id,
            },
            "asset_files": _store_files(self.assets, session)
            if session is not None else [],
        }


def _web_cases(cases: list[dict]) -> None:
    from fastapi.testclient import TestClient

    # Stand A: W1 (None return) followed by W3 (immediate retry).
    tmp = Path(tempfile.mkdtemp(prefix="avatar-r3-web-a-"))
    try:
        with _WebStand(tmp) as s, TestClient(s.h.app()) as client:
            RESULT["web_wiring"] = dict(s.wiring)
            t = s.t
            user = t.USER_ID

            async def _none(**kwargs):
                return None

            asset = asyncio.run(s.assets.save(
                None, chat_id=t.CHAT_ID, content=s.png, mime="image/png",
                kind="source", key="r3-web-a"))
            s.h.bot.create_invoice_link = _none
            w1 = s.post(client, user, {"asset_id": asset.asset_id})
            snap1 = s.snapshot(w1["body"].get("order_id"))
            _record(cases, "W1 web link None", {
                "response": w1, "state": snap1,
            }, [
                ("web status", "offer_unavailable", w1["body"].get("status")),
                ("web has no invoice link",
                 False, "invoice_link" in w1["body"]),
                ("order cancelled", "cancelled",
                 (snap1["order"] or {}).get("status")),
                ("order financial none", "none",
                 (snap1["order"] or {}).get("financial_state")),
                ("no payment", False, (snap1["order"] or {}).get("payment")),
                ("session cancelled", "cancelled",
                 (snap1["session"] or {}).get("status")),
                ("source/baseline files deleted", [], snap1["asset_files"]),
            ])

            del s.h.bot.create_invoice_link
            w3 = s.post(client, user,
                        {"file_id": "fid-valid", "origin": "sent"})
            snap3 = s.snapshot(w3["body"].get("order_id"))
            _record(cases, "W3 web retry after W1", {
                "response": w3, "state": snap3,
            }, [
                ("retry status", "invoice_created",
                 w3["body"].get("status")),
                ("retry link is a non-empty string", True,
                 isinstance(w3["body"].get("invoice_link"), str)
                 and bool((w3["body"].get("invoice_link") or "").strip())),
                ("retry order awaits payment", "awaiting_payment",
                 (snap3["order"] or {}).get("status")),
                ("retry slot held by an open session", True,
                 (snap3["session"] or {}).get("status")
                 in ("previewed", "checkout")),
            ])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Stand B: W2 (empty string link).
    tmp = Path(tempfile.mkdtemp(prefix="avatar-r3-web-b-"))
    try:
        with _WebStand(tmp) as s, TestClient(s.h.app()) as client:
            t = s.t

            async def _empty(**kwargs):
                return ""

            asset2 = asyncio.run(s.assets.save(
                None, chat_id=t.CHAT_ID, content=s.png, mime="image/png",
                kind="source", key="r3-web-b"))
            s.h.bot.create_invoice_link = _empty
            w2 = s.post(client, t.USER_ID, {"asset_id": asset2.asset_id})
            snap2 = s.snapshot(w2["body"].get("order_id"))
            _record(cases, "W2 web link empty string", {
                "response": w2, "state": snap2,
            }, [
                ("web status", "offer_unavailable", w2["body"].get("status")),
                ("web has no invoice link",
                 False, "invoice_link" in w2["body"]),
                ("order cancelled", "cancelled",
                 (snap2["order"] or {}).get("status")),
                ("session cancelled", "cancelled",
                 (snap2["session"] or {}).get("status")),
                ("source/baseline files deleted", [], snap2["asset_files"]),
            ])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Stand C: W4 free/admin authorization failure + immediate retry.
    tmp = Path(tempfile.mkdtemp(prefix="avatar-r3-web-c-"))
    try:
        with _WebStand(tmp) as s, TestClient(s.h.app()) as client:
            t = s.t
            admin = t.ADMIN_ID

            def _boom(*args, **kwargs):
                raise RuntimeError("authorize down")

            asset = asyncio.run(s.assets.save(
                None, chat_id=t.CHAT_ID, content=s.png, mime="image/png",
                kind="source", key="r3-web-c"))
            s.h.service.orders.authorize_free = _boom
            w4 = s.post(client, admin,
                        {"asset_id": asset.asset_id, "description": "a.png"},
                        kind="admin")
            snap4 = s.snapshot(w4["body"].get("order_id"))
            _record(cases, "W4 web free authorization failure", {
                "response": w4, "state": snap4,
            }, [
                ("web status", "offer_unavailable", w4["body"].get("status")),
                ("order cancelled", "cancelled",
                 (snap4["order"] or {}).get("status")),
                ("session cancelled", "cancelled",
                 (snap4["session"] or {}).get("status")),
                ("source/baseline files deleted", [], snap4["asset_files"]),
            ])
            del s.h.service.orders.authorize_free
            w4b = s.post(client, admin,
                         {"file_id": "fid-valid", "origin": "sent"},
                         kind="admin")
            _record(cases, "W4 retry after free failure", {
                "response": w4b,
            }, [
                ("retry status", "authorized_unpaid",
                 w4b["body"].get("status")),
                ("retry authorization source", "admin_bypass",
                 w4b["body"].get("authorization_source")),
            ])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Stand D: W5 candidate-only negative control.
    tmp = Path(tempfile.mkdtemp(prefix="avatar-r3-web-d-"))
    try:
        with _WebStand(tmp) as s, TestClient(s.h.app()) as client:
            t = s.t
            abandon = getattr(s.h.service, "abandon_checkout", None)
            if not callable(abandon):
                RESULT["skipped"].append(
                    "W5 (base has no checkout abort seam)")
                return
            from services.shop_orders import invoice_sent

            asset5 = asyncio.run(s.assets.save(
                None, chat_id=t.CHAT_ID, content=s.png, mime="image/png",
                kind="source", key="r3-web-d"))
            w5 = s.post(client, t.USER_ID, {"asset_id": asset5.asset_id})
            order_id = w5["body"].get("order_id")
            asyncio.run(abandon(order_id, reason="probe"))
            snap5 = s.snapshot(order_id)
            order5 = s.h.store.get(order_id)
            _record(cases, "W5 sent invoice survives abandon "
                           "(candidate only)", {
                "invoice_response": w5, "state": snap5,
            }, [
                ("invoice link present", True,
                 bool(w5["body"].get("invoice_link"))),
                ("invoice_sent marker kept", True,
                 bool(invoice_sent(order5))),
                ("order still awaits payment", "awaiting_payment",
                 (snap5["order"] or {}).get("status")),
                ("session not cancelled", True,
                 (snap5["session"] or {}).get("status") != "cancelled"),
                ("assets kept", True, bool(snap5["asset_files"])),
            ])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# chat boundary
# ---------------------------------------------------------------------------


def _chat_paid_case() -> dict:
    a = importlib.import_module("tests.test_shop_avatar_effect")
    from services.shop_avatar_effect import AvatarPurchaseError, AvatarSource

    async def scenario() -> dict:
        root = Path(tempfile.mkdtemp(prefix="avatar-r3-chat-"))
        stack = await a.make_stack(root, price=15)
        try:
            preview = await stack.avatar.prepare(
                source=AvatarSource(a.PNG, "image/png", "sent"),
                user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)

            async def _none(**kwargs):
                return None

            stack.bot.send_invoice = _none
            error = None
            result = None
            try:
                result = await stack.avatar.confirm(
                    preview.order_id, user_id=a.BUYER, chat_id=a.CHAT)
            except AvatarPurchaseError as exc:
                error = exc.reason
            order = stack.store.get(preview.order_id)
            session = await stack.avatar_store.get(preview.order_id)
            state1 = {
                "error": error,
                "result_kind": getattr(result, "kind", None),
                "text": getattr(result, "text", None),
                "order_status": getattr(order.status, "value",
                                        str(order.status)),
                "financial_state": getattr(order.financial_state, "value",
                                           str(order.financial_state)),
                "payment": order.payment is not None,
                "session_status": session.status,
                "asset_files": _store_files(stack.assets, session),
                "invoices": len(stack.bot.invoices),
            }
            del stack.bot.send_invoice
            retry_error = None
            retry_kind = None
            try:
                retry = await stack.avatar.prepare(
                    source=AvatarSource(a.OTHER_IMAGE, "image/png", "sent"),
                    user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)
                confirmed = await stack.avatar.confirm(
                    retry.order_id, user_id=a.BUYER, chat_id=a.CHAT)
                retry_kind = confirmed.kind
            except AvatarPurchaseError as exc:
                retry_error = exc.reason
            return {"first": state1, "retry_error": retry_error,
                    "retry_kind": retry_kind}
        finally:
            await a.close_stack(stack)
            shutil.rmtree(root, ignore_errors=True)

    return asyncio.run(scenario())


def _chat_sent_case() -> dict:
    a = importlib.import_module("tests.test_shop_avatar_effect")
    from services.shop_avatar_effect import AvatarSource

    async def scenario() -> dict:
        root = Path(tempfile.mkdtemp(prefix="avatar-r3-chat-sent-"))
        stack = await a.make_stack(root, price=15)
        try:
            preview = await stack.avatar.prepare(
                source=AvatarSource(a.PNG, "image/png", "sent"),
                user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)
            result = await stack.avatar.confirm(
                preview.order_id, user_id=a.BUYER, chat_id=a.CHAT)
            from services.shop_orders import invoice_sent
            before = stack.store.get(preview.order_id)
            abandon = getattr(stack.avatar, "abandon_checkout", None)
            if not callable(abandon):
                return {"skipped": "no abandon_checkout seam"}
            await abandon(preview.order_id, reason="probe")
            after = stack.store.get(preview.order_id)
            session = await stack.avatar_store.get(preview.order_id)
            return {
                "kind": result.kind,
                "invoice_present": getattr(result.invoice, "invoice", None)
                is not None,
                "marker_before": bool(invoice_sent(before)),
                "marker_after": bool(invoice_sent(after)),
                "order_status_after": getattr(after.status, "value",
                                              str(after.status)),
                "session_status": session.status,
                "asset_files": _store_files(stack.assets, session),
            }
        finally:
            await a.close_stack(stack)
            shutil.rmtree(root, ignore_errors=True)

    return asyncio.run(scenario())


def _chat_free_case() -> dict:
    a = importlib.import_module("tests.test_shop_avatar_effect")
    from services.shop_avatar_effect import AvatarPurchaseError, AvatarSource
    from services.shop_orders import OrderStatus

    async def scenario() -> dict:
        root = Path(tempfile.mkdtemp(prefix="avatar-r3-chat-free-"))
        stack = await a.make_stack(root, price=0)
        try:
            preview = await stack.avatar.prepare(
                source=AvatarSource(a.PNG, "image/png", "sent"),
                user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)

            async def _boom(*args, **kwargs):
                raise RuntimeError("authorize down")

            stack.service.authorize_free = _boom
            error = None
            try:
                await stack.avatar.confirm(
                    preview.order_id, user_id=a.BUYER, chat_id=a.CHAT)
            except AvatarPurchaseError as exc:
                error = exc.reason
            order = stack.store.get(preview.order_id)
            session = await stack.avatar_store.get(preview.order_id)
            state = {
                "error": error,
                "order_status": getattr(order.status, "value",
                                        str(order.status)),
                "payment": order.payment is not None,
                "session_status": session.status,
                "asset_files": _store_files(stack.assets, session),
            }
            del stack.service.authorize_free
            retry_error = None
            retry_kind = None
            try:
                retry = await stack.avatar.prepare(
                    source=AvatarSource(a.OTHER_IMAGE, "image/png", "sent"),
                    user_id=a.BUYER, chat_id=a.CHAT, duration_seconds=3600)
                confirmed = await stack.avatar.confirm(
                    retry.order_id, user_id=a.BUYER, chat_id=a.CHAT)
                retry_kind = confirmed.kind
            except AvatarPurchaseError as exc:
                retry_error = exc.reason
            return {"first": state, "retry_error": retry_error,
                    "retry_kind": retry_kind,
                    "retry_order_status": getattr(
                        stack.store.get(retry.order_id).status, "value",
                        str(stack.store.get(retry.order_id).status))
                    if retry_error is None else None}
        finally:
            await a.close_stack(stack)
            shutil.rmtree(root, ignore_errors=True)

    return asyncio.run(scenario())


def _chat_cases(cases: list[dict]) -> None:
    paid = _chat_paid_case()
    first = paid["first"]
    _record(cases, "C1 chat send_invoice None", paid, [
        ("confirm refuses", "invoice_failed", first["error"]),
        ("no invoice result", None, first["result_kind"]),
        ("no «Ожидаю оплату» text", False,
         bool(first["text"] and "Ожидаю оплату" in first["text"])),
        ("order cancelled", "cancelled", first["order_status"]),
        ("no payment", False, first["payment"]),
        ("session cancelled", "cancelled", first["session_status"]),
        ("source/baseline files deleted", [], first["asset_files"]),
        ("immediate retry works", "invoice", paid["retry_kind"]),
        ("retry not slot_occupied", None, paid["retry_error"]),
    ])

    sent = _chat_sent_case()
    if sent.get("skipped"):
        RESULT["skipped"].append("C3 (base has no checkout abort seam)")
    elif sent["kind"] == "invoice" and sent["marker_before"]:
        _record(cases, "C3 sent invoice survives abandon (candidate only)",
                sent, [
                    ("marker kept", True, sent["marker_after"]),
                    ("order still awaits payment", "awaiting_payment",
                     sent["order_status_after"]),
                    ("session not cancelled", True,
                     sent["session_status"] != "cancelled"),
                    ("assets kept", True, bool(sent["asset_files"])),
                ])
    else:
        RESULT["skipped"].append("C3 (no abandon seam / invoice not sent)")

    free = _chat_free_case()
    free_first = free["first"]
    _record(cases, "C2 chat free authorization failure", free, [
        ("confirm refuses", "free_authorization_failed", free_first["error"]),
        ("order cancelled", "cancelled", free_first["order_status"]),
        ("no payment", False, free_first["payment"]),
        ("session cancelled", "cancelled", free_first["session_status"]),
        ("source/baseline files deleted", [], free_first["asset_files"]),
        ("immediate retry works", "free", free["retry_kind"]),
        ("retry not slot_occupied", None, free["retry_error"]),
    ])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--out", required=True)
    # ``git archive`` sources (the exact base commit) have no .git of their
    # own; the caller then states the identity the archive was made from.
    ap.add_argument("--identity", default="")
    ap.add_argument("--tree", default="")
    args = ap.parse_args()
    worktree = Path(args.worktree).resolve()
    sys.path.insert(0, str(worktree))
    def _git(*args: str) -> str:
        try:
            return subprocess.run(
                ["git", "-C", str(worktree), *args],
                capture_output=True, text=True).stdout.strip()
        except Exception:      # noqa: BLE001 - identity is optional
            return ""

    result: dict = {
        "worktree": str(worktree),
        "head": args.identity or _git("rev-parse", "HEAD"),
        "tree": args.tree or _git("rev-parse", "HEAD^{tree}"),
        "cases": [],
        "skipped": [],
    }
    global RESULT
    RESULT = result
    _web_cases(result["cases"])
    _chat_cases(result["cases"])
    result["verdict"] = ("PASS" if all(
        case["pass"] for case in result["cases"]) else "FAIL")
    result["failed"] = [case["name"] for case in result["cases"]
                        if not case["pass"]]
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(json.dumps({
        "head": result["head"], "verdict": result["verdict"],
        "failed": result["failed"],
        "cases": [{"name": c["name"], "pass": c["pass"]}
                  for c in result["cases"]],
    }, ensure_ascii=False, indent=2))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
