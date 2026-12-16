#!/usr/bin/env python3
"""Isolated local real-app stand for PROMPT-LIBRARY-INHERITANCE-CHECKUP-VISUAL-F1.

Evidence tooling only (non-authoring; no product/test edits).

Runs the real candidate `web.app.create_app` FastAPI server, real `/api/*`
routes, real ConfigCache, real chat_params, real prompt_registry/prompt_release
policy service code and real `web/index.html` + `web/app.js` + static assets.

Only external infrastructure boundaries are simulated:
  * PostgreSQL persistence is an in-memory store implementing the exact SQL
    contract used by the prompt/config/chat_params/access paths;
  * the prompt journal is the product's own MemoryPromptJournal subclass bound
    to that same isolated store (optimistic CAS / chat profile persisted in
    the store) through the existing service injection point;
  * Telegram initData is signed with an isolated throw-away bot token;
  * Telegram Bot API chat titles are supplied by a labelled chat-directory
    shim (no real Bot API calls).

Nothing external is contacted; no production credentials or state are read.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import subprocess
import sys
import time
import types
import urllib.parse
from pathlib import Path

TEST_BOT_TOKEN = "123456:VISUAL-STAND-LOCAL-TOKEN-NOT-A-SECRET"
OWNER_ID = 700000001
CHAT_A = -100500101
CHAT_B = -100500202
CHAT_C = -100500303
TITLES = {
    CHAT_A: "Тестовая (локальный стенд, чат A)",
    CHAT_B: "Тестовая (локальный стенд, чат B)",
    CHAT_C: "Тестовая (локальный стенд, чат без переопределения)",
}


def make_init_data(user_id: int = OWNER_ID, *, token: str = TEST_BOT_TOKEN) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAVisualStand",
        "user": json.dumps({"id": int(user_id), "first_name": "Owner",
                            "username": "stand_owner"},
                           separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def _now_iso(seq: list[int]) -> str:
    seq[0] += 1
    base = dt.datetime(2026, 12, 15, 10, 0, 0, tzinfo=dt.timezone.utc)
    return (base + dt.timedelta(seconds=seq[0])).isoformat()


def _norm_ts(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


class StandConn:
    """In-memory external PostgreSQL boundary for the stand."""

    def __init__(self) -> None:
        self._seq = [0]
        self.reset()

    def reset(self) -> None:
        self._seq = [0]
        self.bot_settings: dict[str, dict] = {}
        self.bot_roles: dict[str, dict] = {}
        self.bot_admins: dict[int, dict] = {}
        self.chat_profiles: dict[int, dict] = {}
        self.chat_admins: dict[tuple[int, int], str] = {}
        self.param_permissions: dict[str, dict] = {}
        self.queries: list[tuple[str, tuple]] = []
        self.seed_roles_and_admin()

    def seed_roles_and_admin(self) -> None:
        self.bot_roles = {
            "admin": {"role_name": "admin",
                      "permissions": {"wildcard": True},
                      "is_custom": False, "role_type": "global_admin"},
            "user": {"role_name": "user", "permissions": {},
                     "is_custom": False, "role_type": "user"},
        }
        self.bot_admins = {
            OWNER_ID: {"telegram_id": OWNER_ID, "role_name": "admin",
                       "added_by": None,
                       "created_at": "2026-12-15T09:00:00+00:00"},
        }
        for cid in (CHAT_A, CHAT_B, CHAT_C):
            self.ensure_profile(cid)

    def ensure_profile(self, chat_id: int) -> dict:
        cid = int(chat_id)
        prof = self.chat_profiles.get(cid)
        if prof is None:
            prof = {
                "chat_id": cid,
                "updated_at": _now_iso(self._seq),
                "chat_params": {"v": 1, "overrides": {}, "gates": {},
                                "keys": {}, "perm_overrides": {}, "meta": {}},
                "gates_opt_in": False,
                "is_active": True,
            }
            self.chat_profiles[cid] = prof
        return prof

    def bump_profile(self, chat_id: int) -> str:
        prof = self.ensure_profile(chat_id)
        prof["updated_at"] = _now_iso(self._seq)
        return prof["updated_at"]

    def _profile_row(self, chat_id: int, *, with_gates: bool = True) -> dict | None:
        prof = self.chat_profiles.get(int(chat_id))
        if prof is None:
            return None
        row = {
            "chat_id": int(chat_id),
            "updated_at": prof["updated_at"],
            "chat_params": json.dumps(prof.get("chat_params") or {},
                                      ensure_ascii=False),
        }
        if with_gates:
            row["gates_opt_in"] = bool(prof.get("gates_opt_in", False))
            row["is_active"] = bool(prof.get("is_active", True))
        return row

    def snapshot(self) -> dict:
        return copy.deepcopy({
            "seq": self._seq,
            "bot_settings": self.bot_settings,
            "bot_roles": self.bot_roles,
            "bot_admins": self.bot_admins,
            "chat_profiles": self.chat_profiles,
            "chat_admins": self.chat_admins,
            "param_permissions": self.param_permissions,
        })

    def restore(self, snap: dict) -> None:
        self._seq = snap["seq"]
        self.bot_settings = snap["bot_settings"]
        self.bot_roles = snap["bot_roles"]
        self.bot_admins = snap["bot_admins"]
        self.chat_profiles = snap["chat_profiles"]
        self.chat_admins = snap["chat_admins"]
        self.param_permissions = snap["param_permissions"]

    # ── asyncpg-compatible surface ────────────────────────────────────────
    def transaction(self):
        conn = self

        class _Tx:
            async def __aenter__(self):
                self.snap = conn.snapshot()
                return conn

            async def __aexit__(self, exc_type, exc, tb):
                if exc_type is not None:
                    conn.restore(self.snap)
                return False

        return _Tx()

    async def execute(self, sql: str, *args):
        self.queries.append((sql, tuple(args)))
        low = " ".join(sql.lower().split())

        def _bump_setting(key: str, value, category: str):
            self.bot_settings[key] = {
                "key": key, "value": value, "category": category,
                "updated_at": _now_iso(self._seq),
            }

        if "insert into bot_settings" in low:
            key = str(args[0])
            raw = args[1]
            try:
                value = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                value = raw
            _bump_setting(key, value, str(args[2] if len(args) > 2 else ""))
            return "INSERT 0 1"
        if "insert into chat_profiles" in low:
            cid = int(args[0])
            prof = self.ensure_profile(cid)
            if len(args) >= 5 and args[3]:
                try:
                    prof["chat_params"] = json.loads(args[3])
                except Exception:
                    pass
            if len(args) >= 5:
                prof["gates_opt_in"] = bool(args[4])
            return "INSERT 0 1"
        if "update chat_profiles" in low:
            if "jsonb_set" in low and "chat_params" in low:
                cid = int(args[0])
                prof = self.ensure_profile(cid)
                overrides = dict((prof.get("chat_params") or {}).get("overrides") or {})
                if "jsonb_build_object" in low:
                    key, raw_val = str(args[1]), args[2]
                    try:
                        val = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
                    except Exception:
                        val = raw_val
                    overrides[key] = val
                else:
                    key = str(args[1])
                    overrides.pop(key, None)
                prof.setdefault("chat_params", {})["overrides"] = overrides
                self.bump_profile(cid)
                return "UPDATE 1"
            if "chat_params" in low and "returning" not in low:
                cid = int(args[0])
                prof = self.ensure_profile(cid)
                if "chat_params = $2" in low:
                    try:
                        prof["chat_params"] = json.loads(args[1])
                    except Exception:
                        pass
                if "gates_opt_in" in low:
                    prof["gates_opt_in"] = True
                if "is_active" in low:
                    prof["is_active"] = bool(args[1])
                self.bump_profile(cid)
                return "UPDATE 1"
        if "insert into param_permissions" in low:
            key = str(args[0])
            raw = args[1]
            try:
                val = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                val = raw
            self.param_permissions[key] = {
                "key": key, "value": val, "updated_at": _now_iso(self._seq)}
            return "INSERT 0 1"
        # history/audit/notify/advisory/lock are no-op for the isolated stand
        return "OK"

    async def fetchrow(self, sql: str, *args):
        self.queries.append((sql, tuple(args)))
        low = " ".join(sql.lower().split())
        if args and any(a is None for a in args[:1]):
            # Some generic chat_params lookups call with chat_id=None; the
            # real PG SELECT returns no row rather than raising on int().
            if "from chat_profiles" in low:
                return None
        if "from chat_profiles" in low and low.startswith("select"):
            if "select 1" in low:
                prof = self.chat_profiles.get(int(args[0]))
                return {"?column?": 1} if prof is not None else None
            return self._profile_row(int(args[0]),
                                     with_gates="gates_opt_in" in low)
        if ("update chat_profiles" in low and "returning" in low
                and "chat_params" in low):
            cid = int(args[0])
            prof = self.ensure_profile(cid)
            if "updated_at = $" in low:
                expected = _norm_ts(args[2])
                if _norm_ts(prof["updated_at"]) != expected:
                    return None
                if len(args) > 2:
                    try:
                        prof["chat_params"] = json.loads(args[1])
                    except Exception:
                        pass
            else:
                try:
                    prof["chat_params"] = json.loads(args[1])
                except Exception:
                    pass
              # noqa
            self.bump_profile(cid)
            return self._profile_row(cid)
        if "from chat_admins" in low and low.startswith("select"):
            cid, tid = int(args[0]), int(args[1])
            role = self.chat_admins.get((cid, tid))
            return {"role_name": role} if role else None
        if "from param_permissions" in low:
            key = str(args[0])
            row = self.param_permissions.get(key)
            return dict(row) if row else None
        if "insert into param_permissions" in low:
            key = str(args[0])
            raw = args[1]
            try:
                val = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                val = raw
            row = {"key": key, "value": val, "updated_at": _now_iso(self._seq)}
            self.param_permissions[key] = row
            return dict(row)
        if "update param_permissions" in low:
            key = str(args[0])
            row = self.param_permissions.get(key)
            if row is None:
                return None
            if "updated_at = " in low and str(row["updated_at"]) != _norm_ts(args[2]):
                return None
            try:
                row["value"] = json.loads(args[1]) if isinstance(args[1], str) else args[1]
            except Exception:
                row["value"] = args[1]
            row["updated_at"] = _now_iso(self._seq)
            return dict(row)
        if "from llm_usage_events" in low:
            if "sum(" in low:
                return {"cost_usd": 0, "input_tokens": 0, "output_tokens": 0,
                        "calls": 0, "price_known": True}
            return None
        if "from bot_settings" in low:
            key = str(args[0])
            row = self.bot_settings.get(key)
            return dict(row) if row else None
        if "from bot_roles" in low:
            row = self.bot_roles.get(str(args[0]))
            return dict(row) if row else None
        if "from bot_admins" in low:
            row = self.bot_admins.get(int(args[0]))
            return dict(row) if row else None
        return None

    async def fetch(self, sql: str, *args):
        self.queries.append((sql, tuple(args)))
        low = " ".join(sql.lower().split())
        if "from bot_settings" in low:
            return [dict(v) for v in self.bot_settings.values()]
        if "from bot_roles" in low:
            return [dict(v) for v in self.bot_roles.values()]
        if "from bot_admins" in low:
            return [dict(v) for v in self.bot_admins.values()]
        if "from param_permissions" in low:
            return [dict(v) for v in self.param_permissions.values()]
        if "from llm_usage_events" in low:
            if "as price_known" in low or "sum(" in low:
                return []
            return []
        if "from chat_profiles" in low and "overrides" in low and "as overrides" in low:
            rows = []
            for cid, prof in sorted(self.chat_profiles.items()):
                if cid >= 0:
                    continue
                tid = int(args[0]) if args else 0
                rows.append({
                    "chat_id": cid,
                    "is_active": bool(prof.get("is_active", True)),
                    "overrides": dict((prof.get("chat_params") or {}).get(
                        "overrides") or {}),
                    "chat_role": self.chat_admins.get((cid, tid)),
                })
            return rows
        if "from chat_profiles" in low and "left join chat_admins" in low:
            out = []
            for cid, prof in sorted(self.chat_profiles.items()):
                if cid >= 0:
                    continue
                tid = int(args[0]) if args else 0
                out.append({
                    "chat_id": cid,
                    "is_active": bool(prof.get("is_active", True)),
                    "chat_role": self.chat_admins.get((cid, tid)),
                })
            return out
        if "from chat_profiles" in low:
            return [self._profile_row(cid) for cid in sorted(self.chat_profiles)]
        if "from chat_admins" in low:
            return []
        return []

    async def fetchval(self, sql: str, *args):
        row = await self.fetchrow(sql, *args)
        if row is None:
            return None
        if isinstance(row, dict):
            return next(iter(row.values()), None)
        return row[0] if row else None


class StandPool:
    def __init__(self, conn: StandConn) -> None:
        self.conn = conn

    def acquire(self):
        pool = self

        class _CM:
            async def __aenter__(self):
                return pool.conn

            async def __aexit__(self, *exc):
                return False

        return _CM()

    async def close(self):
        pass


class StandPg:
    def __init__(self, conn: StandConn) -> None:
        self.pool = StandPool(conn)

    async def connect(self):
        pass

    async def init(self, seed_settings: bool = True):
        pass

    async def close(self):
        pass


class StandPromptJournal:
    """Product MemoryPromptJournal bound to the isolated stand store.

    Reuses the product journal semantics (revisions/activations/history pages/
    transaction clone) and only re-implements the storage-backed global/chat
    accessors over the stand PostgreSQL boundary.
    """

    def __new__(cls, prp, conn):
        base = prp.MemoryPromptJournal

        class _Journal(base):
            def __init__(self):
                super().__init__()
                self._conn = conn

            def reset_state(self):
                self._committed = prp._JournalState()
                self._live = self._committed
                self._tx_conn = None

            class _Tx:
                def __init__(self, store):
                    self.store = store
                    self.conn_snap = None

                async def __aenter__(self):
                    store = self.store
                    store._tx_conn = object()
                    store._live = store._committed.clone()
                    self.conn_snap = store._conn.snapshot()
                    return store

                async def __aexit__(self, exc_type, exc, tb):
                    store = self.store
                    try:
                        if exc_type is not None:
                            store._conn.restore(self.conn_snap)
                            return False
                        store._committed = store._live
                    finally:
                        store._live = store._committed
                        store._tx_conn = None
                    return False

            def transaction(self):
                return _Journal._Tx(self)

            async def read_global(self, pg_key):
                row = self._conn.bot_settings.get(str(pg_key))
                if row is None:
                    return None
                val = row.get("value")
                if isinstance(val, str):
                    return val
                return json.dumps(val, ensure_ascii=False)

            async def write_global(self, pg_key, value):
                self._conn.bot_settings[str(pg_key)] = {
                    "key": str(pg_key), "value": value, "category": "prompts",
                    "updated_at": _now_iso(self._conn._seq)}

            async def iter_chat_overrides(self, pg_key):
                out = []
                for cid, prof in sorted(self._conn.chat_profiles.items()):
                    overrides = (prof.get("chat_params") or {}).get("overrides") or {}
                    if str(pg_key) in overrides:
                        out.append((int(cid), str(overrides[str(pg_key)])))
                return out

            async def set_chat_override(self, chat_id, pg_key, value):
                prof = self._conn.ensure_profile(int(chat_id))
                params = prof.setdefault("chat_params", {})
                params.setdefault("v", 1)
                params.setdefault("overrides", {})[str(pg_key)] = value
                self._conn.bump_profile(int(chat_id))
                return True

            async def remove_chat_override(self, chat_id, pg_key):
                prof = self._conn.ensure_profile(int(chat_id))
                overrides = (prof.get("chat_params") or {}).get("overrides") or {}
                if str(pg_key) not in overrides:
                    return False
                overrides.pop(str(pg_key), None)
                self._conn.bump_profile(int(chat_id))
                return True

            async def notify_chat(self, chat_id):
                self._live.notified_chats.append(int(chat_id))

            async def read_chat_state(self, chat_id, *, pg=None):
                prof = self._conn.chat_profiles.get(int(chat_id))
                if prof is None:
                    return None
                params = prof.get("chat_params") or {}
                return {
                    "overrides": dict(params.get("overrides") or {}),
                    "meta": dict(params.get("meta") or {}),
                    "updated_at": prof.get("updated_at"),
                }

            async def write_chat_state(self, chat_id, overrides, meta, *,
                                       expected_updated_at=None,
                                       changed_by=None, pg=None):
                from services import chat_params
                result = await chat_params.set_chat_params(
                    int(chat_id),
                    {"overrides": dict(overrides), "meta": dict(meta or {})},
                    changed_by=changed_by,
                    expected_updated_at=expected_updated_at,
                    pg=self._pg_obj)
                return getattr(result, "updated_at", None)

        j = base.__new__(_Journal)
        _Journal.__init__(j)
        return j


def build_stand(worktree: Path, args):
    os.chdir(worktree)
    sys.path.insert(0, str(worktree))
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    os.environ.pop("POSTGRES_DSN", None)

    from config.settings import settings

    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    from services.config_cache import ConfigCache
    from services import hot_config as hot
    from services import chat_params
    from services import prompt_release_policy as prp
    from web.api import routes as routes_mod
    from web.app import create_app
    from web.api import avatars as avatars_mod

    conn = StandConn()
    pg = StandPg(conn)
    cache = ConfigCache(pg=pg, retry_attempts=1, retry_delay=0)
    journal = StandPromptJournal(prp, conn)
    journal._pg_obj = pg

    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))

    # Existing documented injection point: journal backend for all service
    # callers (default_journal is used by routes._prompt_journal and service).
    prp.default_journal = lambda cache_: journal

    # External Telegram Bot API directory boundary: labelled chat titles only.
    async def _chat_display_info(chat_id, *a, **kw):
        return {"title": TITLES.get(int(chat_id)), "photo_file_id": None}

    avatars_mod.chat_display_info = _chat_display_info

    from services import prompt_registry as pr
    from services import checkup_prompts as cp

    async def _seed_initial():
        """Apply the real release wiring once, then save the active global
        checkup prompt bytes through the real service path."""
        spec = pr.by_pg_key("prompts.checkup_system_prompt")
        if not pr.release_policy_active():
            await prp.apply_release(
                cache, release_id="stand-cutover", store=journal,
                blocks=["checkup.base.system"])
        await prp.write_prompt_values(
            [prp.PromptWriteItem(block_id=spec.block_id,
                                 text=cp.CHECKUP_SYSTEM_PROMPT)],
            scope="global", chat_id=None, cache=cache, store=journal,
            actor=str(OWNER_ID), reason="stand_seed_owner_prompt",
            kind="manual_edit")

    async def _reset_state():
        conn.reset()
        journal.reset_state()
        cache._initialized = False
        cache._settings = {}
        cache._settings_updated_at = {}
        cache._roles = {}
        cache._permissions = {}
        cache._admins = {}
        cache._admins_full = {}
        cache._pg_available = False
        await cache.init()
        cpc = chat_params.get_chat_params_cache()
        if cpc is not None:
            cpc._items.clear()
        if hasattr(routes_mod, "_PROMPT_OP_RESULTS"):
            routes_mod._PROMPT_OP_RESULTS.clear()
        pr.reset_cache()
        pr.set_release_policy_active(False)
        await _seed_initial()

    app = create_app(cache)
    app.state.stand_conn = conn
    app.state.stand_journal = journal
    app.state.stand_cache = cache
    app.state.stand_reset = _reset_state

    from fastapi.responses import JSONResponse

    @app.middleware("http")
    async def _stand_control(request, call_next):
        path = request.url.path
        if path == "/__stand__/reset":
            try:
                await _reset_state()
                return JSONResponse({"ok": True})
            except Exception as exc:  # noqa: BLE001
                logging.exception("[stand] reset failed")
                return JSONResponse({"ok": False, "error": repr(exc)},
                                    status_code=500)
        if path == "/__stand__/health":
            return JSONResponse({
                "ok": True,
                "worktree": str(worktree),
                "head": subprocess.check_output(
                    ["git", "-C", str(worktree), "rev-parse", "HEAD"],
                    text=True).strip(),
                "tree": subprocess.check_output(
                    ["git", "-C", str(worktree), "rev-parse", "HEAD^{tree}"],
                    text=True).strip(),
                "owner_id": OWNER_ID,
                "chats": list(TITLES),
            })
        if path == "/__stand__/state":
            body = {
                "ok": True,
                "chat_profiles": {
                    str(cid): {
                        "updated_at": prof.get("updated_at"),
                        "overrides_keys": sorted(
                            (prof.get("chat_params") or {}).get("overrides", {}).keys()),
                    } for cid, prof in sorted(conn.chat_profiles.items())
                },
                "bot_settings_keys": sorted(conn.bot_settings.keys()),
                "revisions": len(journal.revisions),
                "activations": len(journal.activations),
                "init_data_owner": make_init_data(OWNER_ID),
            }
            return JSONResponse(body)
        return await call_next(request)

    return app, cache, conn, journal, _reset_state, prp


async def main_async(args):
    worktree = Path(args.worktree).resolve()
    app, cache, conn, journal, reset, prp = build_stand(worktree, args)
    async with app.router.lifespan_context(app):
        root = Path(args.root)
        root.mkdir(parents=True, exist_ok=True)
        from services.database import DatabaseService
        from services import lore_runtime
        from services.chat_lore_store import ChatLoreStore
        db_svc = DatabaseService(str(root / "stand_memory.db"))
        await db_svc.initialize()
        lore_runtime.set_lore_components(
            store=ChatLoreStore(cache.pg), db=db_svc)
        await cache.init()
        await app.state.stand_reset()
        meta = {
            "worktree": str(worktree),
            "head": subprocess.check_output(
                ["git", "-C", str(worktree), "rev-parse", "HEAD"],
                text=True).strip(),
            "tree": subprocess.check_output(
                ["git", "-C", str(worktree), "rev-parse", "HEAD^{tree}"],
                text=True).strip(),
            "dirty": subprocess.check_output(
                ["git", "-C", str(worktree), "status", "--porcelain"],
                text=True).strip(),
            "owner_id": OWNER_ID,
            "chats": TITLES,
            "init_data_owner": make_init_data(OWNER_ID),
            "token_isolated": True,
            "config_store": "in-memory StandConn (isolated external PG boundary)",
            "journal": "product MemoryPromptJournal bound to StandConn",
            "telegram_directory": "labelled chat_display_info shim",
        }
        root = Path(args.root)
        root.mkdir(parents=True, exist_ok=True)
        (root / "stand_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"STAND_READY http://127.0.0.1:{args.port}", flush=True)
        import uvicorn
        config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                                log_level="warning", access_log=False)
        await uvicorn.Server(config).serve()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--seed-factory-prompt", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
