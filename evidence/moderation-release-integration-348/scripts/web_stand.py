#!/usr/bin/env python3
"""Isolated rendered web/Mini App stand for the exact 2.58.348 candidate.

Evidence-only tooling. It reuses the committed project stand
``evidence/epic-lp-final-release/rendered/_exec/server_stack.py`` of the exact
product worktree: real ``web.app.create_app``, real shop routers, real
``ShopPaymentService`` / ``OrderService`` / ``SQLiteShopStore`` / catalog / ACL,
and the real web frontend. Only external Telegram/Stars/settings-storage
boundaries and the task-plan compiler (LLM) are simulated.

For this visual evidence the task product is configured at a paid 7 XTR price
for the member so the paid web refusal path displays the canonical
``checkout_error_text`` (a free/owner checkout intentionally uses its neutral
"Покупка не начата" wording). The task planner fixture returns a consistent
periodic plan whose promised three runs no longer fit at checkout time
(starts_at=now-140s, interval 120s, until=now+100s, max_runs=3), which is the
same shape used by tests/test_shop_web.py::_unreachable_task_plan.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
BASELINE = OUT / "fixtures/avatar.png"
CODE_COMMIT = "0e2edcdda0adadb97ca119e54da4aecea3046df9"
EXPECTED_HEAD = "1fa059a40d4d141e78821edc6cba1ba034c58bac"
EXPECTED_VERSION = "2.58.348"


class _StaticProfile:
    """Telegram profile boundary: fixed baseline, no real setMyProfilePhoto."""

    def __init__(self, content: bytes) -> None:
        self.content = content

    async def current_photo(self, *, with_bytes: bool = True):
        from services.shop_avatar import ProfilePhoto

        return ProfilePhoto(
            file_unique_id="exec-stand-base", file_id="fid:exec-stand-base",
            content=(self.content if with_bytes else b""), mime="image/png")

    async def set_photo(self, content, mime):      # pragma: no cover - effect
        return True

    async def remove_photo(self):                  # pragma: no cover - effect
        return True


class _UnreachableTaskPlanner:
    """External task-plan compiler (LLM) fixture: 1 of 3 runs remains."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def __call__(self, *, order, text):
        now = int(time.time())
        base = now - 260
        plan = {
            "steps": [{"action": "deliver", "text": "напоминание"}],
            "trigger": {"kind": "interval", "every": 120,
                        "until": base + 360, "misfire": "merge"},
            "limits": {"max_runs": 3},
            "starts_at": base + 120,
            "expires_at": base + 360,
            "preview": {"what": "напоминание"},
        }
        self.calls.append({
            "text": str(text or ""),
            "at_unix": now,
            "starts_at": plan["starts_at"],
            "until": plan["trigger"]["until"],
            "max_runs": 3,
        })
        return plan


def _git(worktree: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(worktree), *args], text=True).strip()
    except Exception:      # noqa: BLE001
        return ""


def _product_dirty(worktree: Path) -> list[str]:
    raw = _git(worktree, "status", "--porcelain", "--untracked-files=all")
    own = "evidence/moderation-release-integration-348/"
    return [line for line in raw.splitlines()
            if not line[3:].strip().startswith(own)]


async def main_async(args) -> None:
    worktree = Path(args.worktree).resolve()
    stand = worktree / "evidence/epic-lp-final-release/rendered/_exec"
    for path in (str(stand), str(worktree)):
        if path not in sys.path:
            sys.path.insert(0, path)

    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(root / "image_artifacts")

    import server_stack  # noqa: E402

    import uvicorn  # noqa: E402
    from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore  # noqa: E402
    from services.shop_avatar_effect import AvatarPurchaseService  # noqa: E402

    # Isolated catalog: task is paid 7 XTR for the member, so the paid web
    # path returns and renders the canonical schedule refusal message.
    _orig_catalog_values = server_stack.catalog_values

    def _catalog_values():
        values = _orig_catalog_values()
        values.update({
            "shop.products.task.enabled": True,
            "shop.products.task.pricing_mode": "fixed",
            "shop.products.task.price_xtr": 7,
        })
        return values

    server_stack.catalog_values = _catalog_values

    app, exec_state = await server_stack.build_app(root)
    service = exec_state["service"]
    database = exec_state["database"]
    planner = _UnreachableTaskPlanner()
    service.set_task_planner(planner)

    # ── External settings-store boundary (isolated, in-memory) ───────────
    cache = exec_state["cache"]
    cache.get_all = lambda: dict(cache.values)
    store: dict[int, dict] = {}

    async def _chat_params_reader(chat_id: int):
        row = store.get(int(chat_id))
        if row is None:
            return {"overrides": {}}, None, True
        return {"overrides": dict(row["overrides"])}, row["updated_at"], True

    resolver = exec_state.get("resolver")
    if resolver is not None:
        resolver._reader = _chat_params_reader

    import services.chat_params as _chat_params  # noqa: E402

    async def _isolated_set_chat_params(chat_id, params, *,
                                        changed_by=None, pg=None,
                                        expected_updated_at=None,
                                        ensure_profile=False, dm=False):
        key = int(chat_id)
        row = store.get(key)
        if expected_updated_at is not None:
            current = row["updated_at"] if row else None
            if current != expected_updated_at:
                raise _chat_params.ChatParamsConflict(key, current)
        overrides = dict((row or {}).get("overrides") or {})
        incoming = dict((params or {}).get("overrides") or {})
        overrides.update(incoming)
        store[key] = {
            "overrides": overrides,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return {"overrides": overrides, "updated_at": store[key]["updated_at"]}

    _chat_params.set_chat_params = _isolated_set_chat_params

    avatar_store = SQLiteAvatarStore(str(root / "avatar-web.db"))
    avatar_store.ensure_schema()
    import services.image_generation as _image_generation  # noqa: E402

    asset_dir = _image_generation.artifact_dir() / "avatars"
    purchase = AvatarPurchaseService(
        shop=service, store=avatar_store, assets=AvatarAssetStore(),
        profile=_StaticProfile(BASELINE.read_bytes()))
    service.set_checkout_preflight(purchase.preflight_order)
    if hasattr(service, "set_checkout_target_validator"):
        service.set_checkout_target_validator(purchase.validate_target)
    if hasattr(service, "set_checkout_abort"):
        service.set_checkout_abort(purchase.abandon_checkout)

    from fastapi.responses import JSONResponse

    @app.get("/__executor__/planner")
    async def executor_planner():
        return JSONResponse({"calls": planner.calls})

    membership = {}
    for uid in (server_stack.OWNER_ID, server_stack.MEMBER_ID,
                server_stack.TARGET_ID, server_stack.OTHER_MEMBER):
        row = None
        try:
            cur = await database.db.execute(
                "SELECT chat_id, user_id, status, is_member "
                "FROM tg_chat_membership WHERE chat_id=? AND user_id=?",
                (server_stack.CHAT_ID, int(uid)))
            row = await cur.fetchone()
            await cur.close()
        except Exception as exc:      # noqa: BLE001
            row = ("error", type(exc).__name__)
        membership[str(uid)] = None if row is None else list(row)

    meta = {
        "candidate": _git(worktree, "rev-parse", "HEAD"),
        "candidate_tree": _git(worktree, "rev-parse", "HEAD^{tree}"),
        "code_commit": CODE_COMMIT,
        "code_tree": _git(worktree, "rev-parse", f"{CODE_COMMIT}^{{tree}}"),
        "subject": _git(worktree, "log", "-1", "--format=%s"),
        "dirty_product_files": _product_dirty(worktree),
        "app_version": __import__(
            "config.settings", fromlist=["APP_VERSION"]).APP_VERSION,
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "member_identity": server_stack.OTHER_MEMBER,
        "member2_identity": server_stack.TARGET_ID,
        "init_data_owner": server_stack.make_init_data(server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.OTHER_MEMBER),
        "init_data_member2": server_stack.make_init_data(
            server_stack.TARGET_ID),
        "membership": membership,
        "avatar_asset_dir": str(asset_dir),
        "catalog_task_for_member": {
            "pricing_mode": "fixed", "price_xtr": 7,
            "enabled": True,
        },
        "task_planner_fixture": {
            "mode": "unreachable schedule at checkout",
            "every_seconds": 120, "max_runs": 3,
            "starts_at_offset_seconds": -140,
            "until_offset_seconds": 100,
            "expected_available_runs": 1,
            "expected_promised_runs": 3,
        },
        "port": int(args.port),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "code_commit_expected": CODE_COMMIT,
    }
    (root / "executor_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EXECUTOR_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", default=48348, type=int)
    args = ap.parse_args()
    if _git(Path(args.worktree).resolve(), "rev-parse", "HEAD") != EXPECTED_HEAD:
        raise SystemExit("unexpected candidate HEAD")
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
