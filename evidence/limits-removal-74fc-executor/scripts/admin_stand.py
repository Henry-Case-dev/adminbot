#!/usr/bin/env python3
"""Isolated admin stand for OWNER-LIMITS-REMOVAL-01 rendered evidence.

Evidence tooling only (non-authoring).  The candidate worktree is mounted
read-only from the product's point of view: the real ``web.app.create_app``,
the real ``/api/config`` handler, the real catalog (``services/param_catalog``)
and the real admin HTML/JS are served exactly as checked out.

Only external infrastructure boundaries are simulated:
  * the PostgreSQL settings/roles store is replaced by an in-memory
    ``ConfigCache`` subclass (same catalog defaults / effective-source logic,
    no production DB);
  * Telegram initData is signed with a throw-away isolated bot token;
  * the Telegram chat directory (``/api/access/me|chats``) is answered by a
    labelled stand shim (external chat fact, as in the committed
    ``evidence/epic-lp-final-release/rendered/_exec/server_stack.py`` stand).

Product files are never modified.  All state lives under ``--root``.

Usage:
  python admin_stand.py --worktree <candidate> --root <dir> --port 47841
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import types
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

TEST_BOT_TOKEN = "limits-visual-isolated-local-token"
CHAT_ID = -1005778012842
OWNER_ID_ENV = None

# Provenance of the independent non-authoring executor that re-ran this stand.
EXECUTOR_SESSION = "ses_d8b2e2959ffe1D9OWqbZ6k7g9c"
EXECUTOR_ROLE = ("independent non-authoring test executor "
                 "(OWNER-LIMITS-REMOVAL-01)")
CANDIDATE_CODE_COMMIT = "1cd61431c689cf4898e33f87d428f72f04c12b70"
BASE_COMMIT = "74fcbadcfcdce7e44f12365b5391d519288b764e"


def _git(worktree: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(worktree), *args], text=True).strip()
    except Exception:  # noqa: BLE001 - evidence only
        return ""


def _sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def make_init_data(user_id: int, *, token: str = TEST_BOT_TOKEN,
                   auth_date: int | None = None) -> str:
    """Signed Telegram WebApp initData for the isolated stand."""
    ts = int(auth_date if auth_date is not None else time.time())
    fields = {
        "auth_date": str(ts),
        "query_id": "AALimitsVisual",
        "user": json.dumps({"id": int(user_id), "first_name": f"U{user_id}",
                            "username": f"u{user_id}"},
                           separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


async def main_async(args) -> None:
    worktree = Path(args.worktree).resolve()
    os.chdir(worktree)
    sys.path.insert(0, str(worktree))
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    # Never reach a production PostgreSQL from this stand.
    os.environ.pop("POSTGRES_DSN", None)

    from config.settings import settings

    from services.config_cache import ConfigCache, normalize_value
    from services.permissions import Permissions
    from services import hot_config as hot

    owner_id = int(settings.ADMIN_USER_ID)
    global OWNER_ID_ENV
    OWNER_ID_ENV = owner_id

    class StandConfigCache(ConfigCache):
        """In-memory external settings store for the isolated stand.

        The real ``ConfigCache.get_all`` catalog-synthesis and the real
        ``/api/config`` handler stay product code; only PG persistence is
        replaced by this process-local store.
        """

        def __init__(self) -> None:
            super().__init__(dsn=None)
            self._initialized = True
            self._pg_available = True
            self._roles = {
                "admin": {
                    "permissions": Permissions(wildcard=True).to_dict(),
                    "is_custom": False,
                    "role_type": "global_admin",
                },
                "user": {
                    "permissions": {},
                    "is_custom": False,
                    "role_type": "user",
                },
            }
            self._permissions = {
                "admin": Permissions(wildcard=True),
                "user": Permissions(),
            }
            self._admins = {owner_id: "admin"}
            self._admins_full = {owner_id: {
                "telegram_id": owner_id, "role_name": "admin",
                "added_by": owner_id, "created_at": None,
            }}
            self._settings = {
                # Realistic global model values (same keys the bot seeds).
                "models.llm_model_name": getattr(
                    settings, "LLM_MODEL_NAME", "") or "",
                "models.llm_base_url": getattr(
                    settings, "LLM_BASE_URL", "") or "",
            }
            self._settings_updated_at = {}
            self.writes: list[dict] = []

        async def init(self) -> None:
            return

        async def set(self, key, value, category) -> None:
            value = normalize_value(key, value)
            stamp = datetime.now(timezone.utc).isoformat()
            self._settings[key] = value
            self._settings_updated_at[key] = stamp
            self.writes.append({"key": key, "value": value,
                                "category": category})

        async def set_many(self, items, **_kwargs) -> None:
            normalized = [(k, normalize_value(k, v), c) for k, v, c in items]
            stamp = datetime.now(timezone.utc).isoformat()
            for key, value, category in normalized:
                self._settings[key] = value
                self._settings_updated_at[key] = stamp
                self.writes.append({"key": key, "value": value,
                                    "category": category})

    cache = StandConfigCache()
    hot.set_config_cache(cache)

    # The real get_tma_user validates initData against settings.API_TOKEN; an
    # isolated fake token is installed only in this throw-away process.
    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    from web.app import create_app
    app = create_app(cache)

    # ── External Telegram chat-directory shim (labelled) ─────────────────
    from fastapi.responses import JSONResponse
    from starlette.requests import Request as StarletteRequest

    async def _stand_directory(request: StarletteRequest, call_next):
        path = request.url.path
        if path == "/__stand__/health":
            return JSONResponse({
                "ok": True,
                "worktree": str(worktree),
                "head": _git(worktree, "rev-parse", "HEAD"),
                "tree": _git(worktree, "rev-parse", "HEAD^{tree}"),
                "owner_id": owner_id,
            })
        if path == "/__stand__/state":
            # Read-only independent oracle: persisted settings + served items.
            items = {}
            try:
                from web.api.routes import get_config as _get_config  # noqa
            except Exception:  # noqa: BLE001
                pass
            for key in (
                "limits.direct_l1_timeout_seconds",
                "limits.direct_l1_max_output_tokens",
                "limits.direct_l1_context_tokens",
                "limits.direct_l1_temperature",
            ):
                items[key] = cache.get_all().get(key)
            return JSONResponse({
                "ok": True,
                "values": items,
                "writes": list(cache.writes),
                "source": "in-memory isolated settings store (stand)",
            })
        if path in ("/api/access/me", "/api/access/chats"):
            init_data = request.headers.get("x-telegram-init-data") or ""
            user_id = 0
            try:
                from aiogram.utils.web_app import safe_parse_webapp_init_data
                parsed = safe_parse_webapp_init_data(
                    token=TEST_BOT_TOKEN, init_data=init_data)
                user_id = int(parsed.user.id) if parsed.user else 0
            except Exception:  # noqa: BLE001 - unauthenticated boot
                user_id = 0
            is_admin = bool(user_id == owner_id)
            body = ({
                "role_global": "global_admin" if is_admin else "user",
                "role_chat": None,
                "is_global_admin": is_admin,
                "is_local_admin": False,
                "rank": 4 if is_admin else 1,
                "chats": [
                    {"chat_id": CHAT_ID,
                     "role": "global_admin" if is_admin else "member"},
                    {"chat_id": user_id, "role": "dm"},
                ],
            } if path == "/api/access/me" else [{
                "chat_id": CHAT_ID,
                "title": "Тестовая (isolated limits visual stand)",
                "photo_file_id": None,
                "is_active": True,
                "access": "global_admin" if is_admin else "member",
            }, {
                "chat_id": user_id,
                "title": "Личные сообщения",
                "photo_file_id": None,
                "is_active": True,
                "access": "dm",
                "is_dm": True,
            }])
            response = JSONResponse(body)
            response.headers["X-Stand-Shim"] = "telegram-chat-directory"
            return response
        return await call_next(request)

    app.middleware("http")(_stand_directory)

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "executor_session": EXECUTOR_SESSION,
        "executor_role": EXECUTOR_ROLE,
        "worktree": str(worktree),
        "head": _git(worktree, "rev-parse", "HEAD"),
        "tree": _git(worktree, "rev-parse", "HEAD^{tree}"),
        "subject": _git(worktree, "log", "-1", "--format=%s"),
        "dirty": _git(worktree, "status", "--porcelain"),
        "candidate_code_commit": CANDIDATE_CODE_COMMIT,
        "candidate_code_tree": _git(
            worktree, "rev-parse", CANDIDATE_CODE_COMMIT + "^{tree}"),
        "base_commit": BASE_COMMIT,
        "owner_id": owner_id,
        "chat_id": CHAT_ID,
        "init_data_owner": make_init_data(owner_id),
        "port": int(args.port),
        "config_store": "in-memory ConfigCache subclass (stand)",
        "telegram_directory": "labelled stand shim",
        "stand_script_sha256": _sha256(Path(__file__)),
        "python_version": sys.version.split()[0],
        "argv": sys.argv,
        "note": "initData and stand token are throw-away local values; "
                "no production DB, network, Telegram or Stars is used",
    }
    (root / "executor_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ADMIN_STAND_READY http://127.0.0.1:{args.port}", flush=True)

    import uvicorn
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", type=int, required=True)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
