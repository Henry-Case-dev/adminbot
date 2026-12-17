#!/usr/bin/env python3
"""Isolated local real-app stand for LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01.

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
from datetime import datetime, timedelta, timezone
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

TEST_BOT_TOKEN = "123456:COMBINED-VISUAL-STAND-LOCAL-TOKEN-NOT-A-SECRET"
OWNER_ID = 700000001
BUYER_ID = 7001
OTHER_ID = 7002
TARGET_ID = 5005
BOT_ID = 40000
CHAT_A = -1005778012842
CHAT_B = -1005778012843
CHAT_C = -1005778012844
CHAT_P1 = -1005778012851
CHAT_P2 = -1005778012852
CHAT_P3 = -1005778012853
CHAT_P4 = -1005778012854
CHAT_P5 = -1005778012855
CHAT_P6 = -1005778012856
CHAT_LONG = -1005778012861
CHATS = [
    {"chat_id": CHAT_A, "title": "Тестовая (локальный стенд)", "type": "supergroup"},
    {"chat_id": CHAT_B, "title": "Семейный чат", "type": "supergroup"},
    {"chat_id": CHAT_C, "title": "Рабочая группа", "type": "supergroup"},
    {"chat_id": CHAT_P1, "title": "Учебный чат 1", "type": "supergroup"},
    {"chat_id": CHAT_P2, "title": "Учебный чат 2", "type": "supergroup"},
    {"chat_id": CHAT_P3, "title": "Учебный чат 3", "type": "supergroup"},
    {"chat_id": CHAT_P4, "title": "Учебный чат 4", "type": "supergroup"},
    {"chat_id": CHAT_P5, "title": "Учебный чат 5", "type": "supergroup"},
    {"chat_id": CHAT_P6, "title": "Учебный чат 6", "type": "supergroup"},
    {"chat_id": CHAT_LONG, "title": (
        "Очень длинное название чата для проверки шапки истории версий "
        "и кнопки Закрыть без сжатия — локальный стенд"), "type": "supergroup"},
]
TITLES = {c["chat_id"]: c["title"] for c in CHATS}
def _git_value(ref: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", ref], text=True,
            cwd=str(Path(__file__).resolve().parents[3])).strip()
    except Exception:
        return ""


CANDIDATE = _git_value("HEAD")
CANDIDATE_TREE = _git_value("HEAD^{tree}")


def make_init_data(user_id: int = OWNER_ID, *, token: str = TEST_BOT_TOKEN,
                   first_name: str | None = None,
                   username: str | None = None) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AACombinedVisualStand",
        "user": json.dumps({
            "id": int(user_id),
            "first_name": first_name or ("Owner" if int(user_id) == OWNER_ID else f"U{user_id}"),
            "username": username or ("stand_owner" if int(user_id) == OWNER_ID else f"u{user_id}"),
        }, separators=(",", ":")),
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
        self._persist_path = None
        self.reset()

    def persist(self) -> None:
        path = getattr(self, "_persist_path", None)
        if not path:
            return
        try:
            Path(path).write_text(
                json.dumps(self.snapshot(), ensure_ascii=False),
                encoding="utf-8")
        except Exception:
            pass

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
        for cid in TITLES:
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
        self.persist()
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
            "manual_lore": "",
            "auto_lore": "",
            "auto_enabled": False,
            "auto_period_hours": 24,
            "auto_window_hours": 24,
            "is_active": bool(prof.get("is_active", True)),
            "last_auto_at": None,
            "relations": None,
            "relations_enabled": False,
        }
        if with_gates:
            row["gates_opt_in"] = bool(prof.get("gates_opt_in", False))
        return row

    def snapshot(self) -> dict:
        return copy.deepcopy({
            "seq": self._seq,
            "bot_settings": self.bot_settings,
            "bot_roles": self.bot_roles,
            "bot_admins": self.bot_admins,
            "chat_profiles": self.chat_profiles,
            "chat_admins": {f"{k[0]}:{k[1]}": v
                            for k, v in self.chat_admins.items()},
            "param_permissions": self.param_permissions,
        })

    def restore(self, snap: dict) -> None:
        self._seq = snap["seq"]
        self.bot_settings = snap["bot_settings"]
        self.bot_roles = snap["bot_roles"]
        self.bot_admins = {int(k): v
                           for k, v in (snap.get("bot_admins") or {}).items()}
        self.chat_profiles = {int(k): v
                              for k, v in (
                                  snap.get("chat_profiles") or {}).items()}
        admins = {}
        for k, v in (snap.get("chat_admins") or {}).items():
            if isinstance(k, (list, tuple)) and len(k) == 2:
                admins[(int(k[0]), int(k[1]))] = v
            elif isinstance(k, str) and ":" in k:
                cid, tid = k.split(":", 1)
                admins[(int(cid), int(tid))] = v
        self.chat_admins = admins
        self.param_permissions = snap.get("param_permissions") or {}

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
            self.persist()

        if "delete from bot_settings" in low:
            key = str(args[0])
            self.bot_settings.pop(key, None)
            self.persist()
            return "DELETE 1"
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


class CacheAccessPort:
    async def snapshot(self, user_id: int, chat_id) -> AccessSnapshot:
        return AccessSnapshot(
            True,
            ViewerContext(
                user_id=int(user_id),
                is_global_admin=False,
                global_admin_acl=False,
                is_chat_admin=False,
            ),
        )


class FakeSlot:
    async def slot_state(self, **_kwargs) -> SlotState:
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id) -> bool:
        return True


class FreshRestrictionPort:
    async def remaining(self, **_kwargs):
        return RestrictionState(indefinite=False, remaining_seconds=0,
                                revision=0)


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[dict] = []

    async def enqueue(self, order, grant_id):
        self.jobs.append({"order_id": order.order_id, "grant_id": grant_id})
        return f"job:{order.order_id}"


class FakeGrants:
    available = True

    def __init__(self) -> None:
        self.issued: list[str] = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False


class FakeBot:
    """Telegram external boundary: invoices/members/messages only."""

    id = BOT_ID

    def __init__(self) -> None:
        self.invoices: list[dict] = []
        self.messages: list[dict] = []
        self.polls: list[dict] = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$isolated-visual-test-invoice"

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return types.SimpleNamespace(message_id=100 + len(self.invoices))

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True

    async def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return types.SimpleNamespace(message_id=500 + len(self.messages))

    async def send_poll(self, **kwargs):
        self.polls.append(kwargs)
        pid = f"poll{len(self.polls)}"
        return types.SimpleNamespace(
            message_id=600 + len(self.polls),
            poll=types.SimpleNamespace(id=pid))

    async def stop_poll(self, chat_id, message_id):
        return types.SimpleNamespace(is_closed=True, total_voter_count=0)

    async def get_chat(self, chat_id=None, **kwargs):
        titles = {int(c["chat_id"]): c["title"] for c in CHATS}
        cid = int(chat_id)
        return types.SimpleNamespace(
            id=cid, type="supergroup",
            title=titles.get(cid, f"Чат {cid}"))

    async def get_chat_member(self, chat_id=None, user_id=None, **kwargs):
        uid = int(user_id)
        if uid == BOT_ID:
            return types.SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_send_polls=True)
        if uid == TARGET_ID:
            return types.SimpleNamespace(
                status="member", is_member=True,
                user=types.SimpleNamespace(
                    id=uid, username="u5005", first_name="Лёха",
                    last_name="", is_bot=False))
        return types.SimpleNamespace(
            status="member", is_member=True,
            user=types.SimpleNamespace(
                id=uid, username=f"u{uid}", first_name=f"U{uid}",
                last_name="", is_bot=False))

    async def get_chat_member_count(self, chat_id=None, **kwargs):
        return 5

    async def get_chat_administrators(self, chat_id=None, return_bots=False,
                                      **kwargs):
        return [types.SimpleNamespace(
            status="creator",
            user=types.SimpleNamespace(id=1, username="owner",
                                       first_name="Owner", last_name="",
                                       is_bot=False))]


class SwitchableIntentLLM:
    """External semantic-model boundary only (no model key in this process)."""

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls: list[list[dict]] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


class TaskPlannerStub:
    """External task-plan compiler boundary (real planner is an LLM)."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def __call__(self, *, order, text):
        self.calls.append({"text": str(text or "")})
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


class LiveEffectMap:
    """External Telegram effect-liveness boundary (controllable per order).

    This models only whether the external applied Telegram directive/overlay
    is still live; order lifecycle, store, API and UI remain real.
    """

    def __init__(self, live: dict[str, bool] | None = None) -> None:
        self.live: dict[str, bool] = dict(live or {})
        self.calls: list[dict] = []

    async def session_live(self, order, **kwargs) -> bool:
        return bool(self.live.get(str(order.order_id), False))

    async def cancel(self, order, *, actor_user_id=None, reason="",
                     actor_source=""):
        self.calls.append({
            "order_id": str(order.order_id),
            "actor_user_id": actor_user_id,
            "reason": reason,
            "actor_source": actor_source,
        })
        self.live[str(order.order_id)] = False
        return True


def touch_ts() -> datetime:
    return datetime.now(timezone.utc)



def finalize_order(orders, order, *, now):
    if order.status is OrderStatus.AWAITING_PAYMENT and order.quote is not None:
        quote = order.quote
        if int(quote.actual_price_xtr or 0) > 0:
            payment = PaymentRecord(
                charge_id=f"isolated-charge-{order.order_id}",
                amount_xtr=int(quote.actual_price_xtr), currency="XTR",
                payer_user_id=BUYER_ID, payload_nonce=quote.nonce,
                paid_at=now)
            order = orders.mark_paid(order.order_id, payment, now=now)
        else:
            order = orders.authorize_free(
                order.order_id, expected_version=order.version,
                idempotency_key=f"isolated-free-{order.order_id}", now=now)
    if order.status is OrderStatus.PAID:
        order = orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-exec-{order.order_id}", now=now)
    elif order.status is OrderStatus.AUTHORIZED_UNPAID:
        order = orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-exec-{order.order_id}", now=now)
    if order.status is OrderStatus.EXECUTING:
        order = orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-deliver-{order.order_id}",
            execution_ref=f"isolated-directive:{order.order_id}", now=now)
    return order


async def create_delivered(service, orders, *, key, chat_id, duration,
                           target, now, price_paid=True, direct=False,
                           start_only=False):
    result = await service.start_purchase(
        key, user_id=BUYER_ID, chat_id=chat_id, duration_seconds=duration,
        target=target, now=now)
    order = result.order
    if start_only:
        if order.status is OrderStatus.AWAITING_PAYMENT and order.quote is not None:
            if int(order.quote.actual_price_xtr or 0) > 0:
                payment = PaymentRecord(
                    charge_id=f"isolated-charge-{order.order_id}",
                    amount_xtr=int(order.quote.actual_price_xtr),
                    currency="XTR", payer_user_id=BUYER_ID,
                    payload_nonce=order.quote.nonce, paid_at=now)
                order = orders.mark_paid(order.order_id, payment, now=now)
            else:
                order = orders.authorize_free(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"isolated-free-{order.order_id}", now=now)
        if order.status is OrderStatus.PAID or order.status is OrderStatus.AUTHORIZED_UNPAID:
            order = orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"isolated-judge-{order.order_id}", now=now)
        return order
    return finalize_order(orders, order, now=now)





# ── Combined runtime: real shop + config/prompt/memory surfaces ─────────────

def catalog_values() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 10},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 25},
            {"tier_id": "p3", "name": "7 дней", "duration_seconds": 604800,
             "price_xtr": 50},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 100,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 25},
            {"tier_id": "m2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 100},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.media_allow.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 5},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 15},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 40,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 40,
        "limits.image_free_per_user_per_chat_daily": 2,
        "shop.votes.poll_seconds": 600,
        "limits.chat_timezone": "Asia/Yekaterinburg",
        "flags.deep_sleep_enabled": True,
        "flags.graph_rag_enabled": True,
        "memory.dream_enabled": True,
        "flags.budgets_enabled": False,
    }


def build_stand(worktree: Path, args):
    os.chdir(worktree)
    if str(worktree) not in sys.path:
        sys.path.insert(0, str(worktree))
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    os.environ.pop("POSTGRES_DSN", None)

    from config.settings import settings, APP_VERSION

    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    from services.config_cache import ConfigCache
    from services import hot_config as hot
    from services import chat_params
    from services import prompt_release_policy as prp
    from services import prompt_registry as pr
    from services import checkup_prompts as cp
    from services import shop_config as shop_config_mod
    from services.shop_config import ShopConfigResolver
    from services.param_catalog import REGISTRY
    from services.pg_db import (SEED_CATEGORIES, coerce_catalog_value,
                                resolve_code_source)
    from web.app import create_app
    from web.api import routes as routes_mod
    from web.api import avatars as avatars_mod
    from services.shop_context import (AccessSnapshot, RestrictionState,
                                       SlotState, ViewerContext)
    from services.shop_orders import OrderStatus, PaymentRecord
    globals().update({
        "AccessSnapshot": AccessSnapshot,
        "RestrictionState": RestrictionState,
        "SlotState": SlotState,
        "ViewerContext": ViewerContext,
        "OrderStatus": OrderStatus,
        "PaymentRecord": PaymentRecord,
    })

    conn = StandConn()
    pg = StandPg(conn)
    cache = ConfigCache(pg=pg, retry_attempts=1, retry_delay=0)
    journal = StandPromptJournal(prp, conn)
    journal._pg_obj = pg

    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(pg))
    prp.default_journal = lambda cache_: journal

    async def _chat_display_info(chat_id, *a, **kw):
        return {"title": TITLES.get(int(chat_id)), "photo_file_id": None}

    avatars_mod.chat_display_info = _chat_display_info

    resolver = ShopConfigResolver(
        settings=cache,
        chat_params_reader=lambda cid: chat_params.get_chat_params_cache(
        ).get_chat_params_full_checked(int(cid)))
    shop_config_mod.set_shop_config_resolver(resolver)

    def build_settings_snapshot() -> dict:
        values = dict(catalog_values())
        for spec in REGISTRY.values():
            if spec.pg_key in values:
                continue
            if spec.category is None or spec.category not in SEED_CATEGORIES:
                continue
            if spec.code_source is not None:
                try:
                    values[spec.pg_key] = resolve_code_source(spec.code_source)
                except Exception:
                    pass
                continue
            if spec.settings_field is not None and not spec.secret:
                try:
                    values[spec.pg_key] = coerce_catalog_value(
                        spec, getattr(settings, spec.settings_field))
                except Exception:
                    pass
        return values

    async def _seed_initial():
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
        persist_path = getattr(conn, "_persist_path", None)
        restored = False
        if persist_path:
            try:
                stored = json.loads(Path(persist_path).read_text(
                    encoding="utf-8"))
                if isinstance(stored, dict) and stored.get("bot_settings"):
                    conn.restore(stored)
                    restored = True
            except Exception:
                restored = False
        if not restored:
            snap = build_settings_snapshot()
            for key, value in snap.items():
                if str(key).startswith("prompts."):
                    continue
                conn.bot_settings[str(key)] = {
                    "key": str(key), "value": value,
                    "category": str(key).split(".")[0],
                    "updated_at": _now_iso(conn._seq)}
        await cache.init()
        cpc = chat_params.get_chat_params_cache()
        if cpc is not None:
            cpc._items.clear()
        if hasattr(routes_mod, "_PROMPT_OP_RESULTS"):
            routes_mod._PROMPT_OP_RESULTS.clear()
        pr.reset_cache()
        pr.set_release_policy_active(False)
        await _seed_initial()
        try:
            await resolver.invalidate(None)
        except Exception:
            pass

    app = create_app(cache)
    app.state.stand_conn = conn
    app.state.stand_journal = journal
    app.state.stand_cache = cache
    app.state.stand_reset = _reset_state
    runtime = {
        "controls": {
            "delay_ms": int(getattr(args, "delay_ms", 0) or 0),
            "delay_cancel_ms": 0,
            "fail_catalog": False,
            "fail_orders": False,
            "fail_balance": False,
            "fail_shop": False,
            "fail_cancel": False,
        },
        "executor": {},
        "db": None,
    }
    app.state.runtime = runtime

    from fastapi.responses import JSONResponse
    from starlette.requests import Request as StarletteRequest

    async def _stand_control(request: StarletteRequest, call_next):
        path = request.url.path
        controls = runtime["controls"]
        if path in ("/api/access/me", "/api/access/chats"):
            init_data = request.headers.get("x-telegram-init-data") or ""
            uid = 0
            try:
                from aiogram.utils.web_app import safe_parse_webapp_init_data
                parsed = safe_parse_webapp_init_data(
                    token=TEST_BOT_TOKEN, init_data=init_data)
                uid = int(parsed.user.id) if parsed.user else 0
            except Exception:
                uid = 0
            if uid in (BUYER_ID, OTHER_ID):
                if path == "/api/access/me":
                    payload = {
                        "role_global": "user", "role_chat": None,
                        "is_global_admin": False, "is_local_admin": False,
                        "rank": 1,
                        "chats": [
                            {"chat_id": c["chat_id"], "role": "member"}
                            for c in CHATS
                        ] + [{"chat_id": uid, "role": "dm"}],
                    }
                else:
                    payload = [
                        {"chat_id": c["chat_id"], "title": c["title"],
                         "photo_file_id": None, "is_active": True,
                         "access": "member"} for c in CHATS
                    ] + [{
                        "chat_id": uid, "title": "Личные сообщения",
                        "photo_file_id": None, "is_active": True,
                        "access": "dm", "is_dm": True,
                    }]
                resp = JSONResponse(payload)
                resp.headers["X-Stand-Shim"] = "access-directory-member"
                return resp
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
                "surface": ("local isolated real candidate app stand; "
                            "external PG/Telegram/Stars/LLM boundaries simulated; "
                            "NOT official Telegram / NOT production"),
                "candidate": CANDIDATE,
                "candidate_tree": CANDIDATE_TREE,
                "version": APP_VERSION,
                "worktree": str(worktree),
                "head": subprocess.check_output(
                    ["git", "-C", str(worktree), "rev-parse", "HEAD"],
                    text=True).strip(),
                "tree": subprocess.check_output(
                    ["git", "-C", str(worktree), "rev-parse", "HEAD^{tree}"],
                    text=True).strip(),
                "owner_id": OWNER_ID,
                "buyer_id": BUYER_ID,
                "other_id": OTHER_ID,
                "chats": CHATS,
                "titles": TITLES,
                "init_data_owner": make_init_data(OWNER_ID),
                "init_data_buyer": make_init_data(BUYER_ID),
                "init_data_other": make_init_data(OTHER_ID),
            })
        if path == "/__stand__/state":
            ex = runtime.get("executor") or {}
            shop_store = ex.get("shop_store")
            all_orders = shop_store.list_all(limit=500) if shop_store else []
            def _order_summary(order):
                return {
                    "order_id": order.order_id,
                    "product_key": order.product_key.value,
                    "status": order.status.value,
                    "financial_state": order.financial_state.value,
                    "scope": (order.quote.scope.value if order.quote else None),
                    "chat_id": order.chat_id,
                    "created_at": order.created_at.isoformat(),
                    "failure_reason": order.failure_reason,
                    "quote_terms": (copy.deepcopy(order.quote.terms)
                                    if order.quote is not None else None),
                    "quote_duration_seconds": (order.quote.duration_seconds
                                               if order.quote is not None else None),
                }
            votes = []
            if ex.get("vote_store"):
                for _o in all_orders:
                    try:
                        for v in ex["vote_store"].list_for_order(str(_o.order_id)):
                            votes.append({
                                "vote_id": v.vote_id,
                                "order_id": str(v.order_id),
                                "state": v.state,
                                "closes_at": int(v.closes_at),
                                "created_at": int(v.created_at),
                                "scope_key": v.scope_key})
                    except Exception:
                        pass
            return JSONResponse({
                "ok": True,
                "candidate": CANDIDATE,
                "candidate_tree": CANDIDATE_TREE,
                "version": APP_VERSION,
                "values": copy.deepcopy(cache._settings),
                "chat_profiles": {
                    str(cid): {
                        "updated_at": prof.get("updated_at"),
                        "overrides": copy.deepcopy(
                            (prof.get("chat_params") or {}).get("overrides") or {}),
                        "gates": copy.deepcopy(
                            (prof.get("chat_params") or {}).get("gates") or {}),
                    } for cid, prof in sorted(conn.chat_profiles.items())
                },
                "bot_settings_keys": sorted(conn.bot_settings.keys()),
                "revisions": len(journal.revisions),
                "activations": len(journal.activations),
                "prompt_operation_ids": [
                    [str(k[0]), str(k[1]),
                     (int(k[2]) if k[2] is not None else None)]
                    for k in sorted(
                        getattr(routes_mod, "_PROMPT_OP_RESULTS", {}).keys(),
                        key=lambda x: (str(x[0]), str(x[1]), str(x[2])))],
                "seeded": ex.get("seeded") or {},
                "orders": [_order_summary(o) for o in all_orders],
                "votes": votes,
                "controls": dict(controls),
                "invoices_count": len(getattr(ex.get("bot"), "invoices", []) or []),
                "live_effects": dict(
                    getattr(ex.get("live_effects"), "live", {}) or {}),
                "effect_cancel_calls": list(
                    getattr(ex.get("live_effects"), "calls", []) or []),
                "init_data_owner": make_init_data(OWNER_ID),
                "init_data_buyer": make_init_data(BUYER_ID),
                "init_data_other": make_init_data(OTHER_ID),
            })
        if path == "/__stand__/config" and request.method == "POST":
            body = await request.json()
            for key in body.get("delete") or []:
                conn.bot_settings.pop(str(key), None)
                cache._settings.pop(str(key), None)
                cache._settings_updated_at.pop(str(key), None)
            for key, value in (body.get("set") or {}).items():
                conn.bot_settings[str(key)] = {
                    "key": str(key), "value": value,
                    "category": str(key).split(".")[0],
                    "updated_at": _now_iso(conn._seq)}
                cache._settings[str(key)] = value
                cache._settings_updated_at[str(key)] = _now_iso(conn._seq)
            try:
                await resolver.invalidate(None)
            except Exception:
                pass
            return JSONResponse({"ok": True,
                                 "values": copy.deepcopy(cache._settings)})
        if path == "/__stand__/chat_config" and request.method == "POST":
            body = await request.json()
            cid = int(body.get("chat_id"))
            prof = conn.ensure_profile(cid)
            params = prof.setdefault("chat_params", {})
            overrides = params.setdefault("overrides", {})
            for key, value in (body.get("overrides") or {}).items():
                overrides[str(key)] = value
            for key in body.get("remove") or []:
                overrides.pop(str(key), None)
            conn.bump_profile(cid)
            cpc = chat_params.get_chat_params_cache()
            if cpc is not None:
                await cpc.invalidate_chat(cid)
            try:
                await resolver.invalidate(cid)
            except Exception:
                pass
            return JSONResponse({"ok": True, "updated_at": prof["updated_at"],
                                 "overrides": copy.deepcopy(overrides)})
        if path == "/__stand__/effect" and request.method == "POST":
            body = await request.json()
            ex = runtime.get("executor") or {}
            live = ex.get("live_effects")
            oid = str(body.get("order_id") or "")
            if live is None or not oid:
                return JSONResponse({"ok": False}, status_code=400)
            live.live[oid] = bool(body.get("live", True))
            return JSONResponse({"ok": True, "order_id": oid,
                                 "live": live.live[oid]})
        if path == "/__stand__/controls" and request.method == "POST":
            body = await request.json()
            for key in ("delay_ms", "delay_cancel_ms", "fail_catalog",
                        "fail_orders", "fail_balance", "fail_shop",
                        "fail_cancel"):
                if key in body:
                    controls[key] = (int(body[key]) if key in (
                        "delay_ms", "delay_cancel_ms") else bool(body[key]))
            if body.get("reset"):
                controls.clear()
                controls.update({"delay_ms": 0, "delay_cancel_ms": 0,
                                 "fail_catalog": False, "fail_orders": False,
                                 "fail_balance": False, "fail_shop": False,
                                 "fail_cancel": False})
            return JSONResponse({"ok": True, "controls": dict(controls)})
        if path == "/__stand__/memory_fixture" and request.method == "POST":
            body = await request.json()
            db = runtime.get("db")
            if db is None:
                return JSONResponse({"ok": False, "error": "no_db"},
                                    status_code=503)
            now = int(time.time())
            await db.db.execute("DELETE FROM memory_dream_log")
            await db.db.execute("DELETE FROM dream_state")
            for row in body.get("log") or []:
                await db.db.execute(
                    "INSERT INTO memory_dream_log (chat_id, run_at, kind, "
                    "cluster_id, source_ids, belief_id, tokens, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (int(row.get("chat_id") or CHAT_A),
                     int(row.get("run_at") or now),
                     str(row.get("kind") or "run"),
                     row.get("cluster_id"),
                     json.dumps(row.get("source_ids") or []),
                     row.get("belief_id"),
                     int(row.get("tokens") or 0),
                     row.get("status")))
            if "nostalgia" in body:
                await db.db.execute("DELETE FROM nostalgia_log")
                for row in body.get("nostalgia") or []:
                    ts = int(row.get("ts") or now)
                    await db.db.execute(
                        "INSERT INTO nostalgia_log (chat_id, ts, kind, "
                        "fact_id, status, meta, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (int(row.get("chat_id") or CHAT_A), ts,
                         str(row.get("kind") or "none"),
                         row.get("fact_id"), str(row.get("status") or "sent"),
                         json.dumps(row.get("meta") or {},
                                    ensure_ascii=False), ts))
            await db.db.commit()
            try:
                from web.api import memory_agi as _magi
                if hasattr(_magi, "_health_count_cache"):
                    _magi._health_count_cache.clear()
            except Exception:
                pass
            return JSONResponse({"ok": True, "now": now})
        if path == "/__stand__/blank":
            from fastapi.responses import HTMLResponse
            return HTMLResponse("<!doctype html><title>stand blank</title>ok")
        if (request.method == "POST" and path.startswith("/api/shop/orders/")
                and path.endswith("/cancel")):
            if controls["delay_cancel_ms"]:
                await asyncio.sleep(controls["delay_cancel_ms"] / 1000.0)
            if controls["fail_cancel"]:
                return JSONResponse(
                    {"detail": "Не удалось изменить заказ. Попробуйте позже."},
                    status_code=503)
        if controls["delay_ms"] and path in (
                "/api/shop/catalog", "/api/shop/orders", "/api/shop/balance"):
            await asyncio.sleep(controls["delay_ms"] / 1000.0)
        if controls["fail_catalog"] and path == "/api/shop/catalog":
            return JSONResponse(
                {"detail": "Магазин временно недоступен. Повторите попытку позже."},
                status_code=503)
        if controls["fail_orders"] and path == "/api/shop/orders":
            return JSONResponse(
                {"detail": "Не удалось прочитать ваши покупки — статус покупок "
                           "неизвестен. Повторите позже."}, status_code=503)
        if controls["fail_balance"] and path == "/api/shop/balance":
            return JSONResponse(
                {"detail": "Баланс генераций временно недоступен. Повторите позже."},
                status_code=503)
        if controls["fail_shop"] and path.startswith("/api/shop/"):
            return JSONResponse(
                {"detail": "Магазин временно недоступен. Повторите попытку позже."},
                status_code=503)
        return await call_next(request)

    app.middleware("http")(_stand_control)
    return (app, cache, conn, journal, _reset_state, prp, resolver,
            runtime)


async def setup_shop(app, cache, conn, journal, resolver, runtime, root):
    from datetime import timedelta, timezone

    from services.database import DatabaseService
    from services import lore_runtime
    from services.chat_lore_store import ChatLoreStore
    from services.shop_catalog import ProductKey
    from services.shop_context import ShopContextProvider
    from services.shop_execution import ShopEffectRegistry
    from services.shop_orders import (OrderService, OrderStatus, PaymentRecord)
    from services.shop_service import ShopPaymentService
    from services.shop_store import SQLiteShopStore
    from services.shop_votes import (KIND_PERSONALITY, VOTE_OPEN,
                                     ShopVoteStore, VoteRecord)
    from services.shop_moderation_intake import ShopModerationIntake
    from services.shop_vote_lifecycle import ShopVoteLifecycle
    from services import shop_personality_effect as personality_effect_mod
    from services import shop_task_effect as task_effect_mod
    from services import shop_moderation_effect as moderation_effect_mod
    from handlers import shop as handlers_shop
    from handlers import shop_votes as handlers_votes
    import sqlite3 as _sqlite3
    from services import shop_claims as _shop_claims
    import json as _json

    database = DatabaseService(str(root / "adminbot.db"))
    await database.initialize()
    runtime["db"] = database
    lore_runtime.set_lore_components(
        store=ChatLoreStore(cache.pg), db=database)

    for uid, username, first_name in (
            (OWNER_ID, "stand_owner", "Owner"),
            (BUYER_ID, "buyer", "Покупатель"),
            (OTHER_ID, "other", "Второй"),
            (TARGET_ID, "u5005", "Лёха"),
            (5006, "u5006", "Петя")):
        await database.upsert_tg_identity(
            uid, username=username, first_name=first_name, last_name="",
            source="bot_get_member", confidence=0.95)
        for chat in CHATS:
            await database.upsert_tg_membership(
                chat["chat_id"], uid, status="member", is_member=True,
                source="bot_get_member", confidence=0.95)

    shop_store = SQLiteShopStore(str(root / "shop.db"))
    _claim_conn = _sqlite3.connect(str(root / "shop.db"))
    try:
        for statement in _shop_claims.SHOP_CLAIMS_DDL:
            _claim_conn.execute(statement)
        _claim_conn.commit()
    finally:
        _claim_conn.close()
    vote_store = ShopVoteStore(str(root / "vote.db"))
    catalog = resolver.catalog_for(resolver.scope_global())
    orders = OrderService(shop_store, catalog)
    bot = FakeBot()
    queue = FakeQueue()
    grants = FakeGrants()
    effects = ShopEffectRegistry()
    for key in ProductKey:
        async def handler(order, *, grant_id, job_id, action_key, _key=key):
            return f"effect:{_key.value}:{order.order_id}"
        effects.register(key, handler)
    provider = ShopContextProvider(
        catalog=catalog, access_port=CacheAccessPort(),
        slot_port=FakeSlot(), vote_port=FakeVote(), effects=effects,
        now_fn=touch_ts)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=b"x" * 32,
        context_provider=provider, task_planner=TaskPlannerStub(),
        resolver=resolver, image_credits_db=database)
    service.context_provider._moderation_state_port = FreshRestrictionPort()
    handlers_shop.setup_shop(service)
    intent_llm = SwitchableIntentLLM(json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_mention": "u5005", "needs_clarification": False,
    }))
    intake = ShopModerationIntake(
        store=vote_store, service=service, llm=intent_llm,
        now_fn=lambda: int(time.time()), db=database)
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot, grants=grants,
        db=database, now_fn=lambda: int(time.time()))
    handlers_votes.setup_shop_votes(intake=intake, lifecycle=lifecycle)

    live_effects = LiveEffectMap()
    personality_effect_mod.set_default_effect(live_effects)
    task_effect_mod.set_default_effect(live_effects)
    moderation_effect_mod.set_default_effect(live_effects)

    now = touch_ts()
    seeded = {}

    seed_marker = root / "stand_seed.json"
    marker_data = None
    try:
        if seed_marker.exists():
            marker_data = json.loads(seed_marker.read_text(encoding="utf-8"))
    except Exception:
        marker_data = None
    if marker_data is None:
        # A root created before the marker existed but already holding
        # durable fixture orders is a restart too: never duplicate them.
        try:
            if orders.store.list_all():
                marker_data = {"seeded": {}, "live_effects": {}}
        except Exception:
            marker_data = None
    if marker_data is not None:
        seeded = dict(marker_data.get("seeded") or {})
        live_effects.live.update({
            str(k): bool(v) for k, v in
            (marker_data.get("live_effects") or {}).items()
        })
    else:
        async def deliver(key, chat, text, duration, target=None, *, at=None,
                          paid=True, now_key=None):
            moment = at or now
            if target is None:
                if key is ProductKey.PERSONALITY:
                    target = {"chat_id": chat, "text": text}
                elif key is ProductKey.TASK:
                    target = {"chat_id": chat, "text": text}
                elif key is ProductKey.AVATAR:
                    target = {"chat_id": chat, "file_id": "isolated-avatar-photo",
                              "description": text}
                else:
                    target = {"chat_id": chat, "text": text}
            order = await create_delivered(
                service, orders, key=key, chat_id=chat, duration=duration,
                target=target, now=moment, price_paid=paid)
            if now_key:
                seeded[now_key] = order.order_id
            return order

        p_a = await deliver(ProductKey.PERSONALITY, CHAT_A,
                            "Доисторический человек", 604800,
                            now_key="personality_chat_a")
        p_b = await deliver(ProductKey.PERSONALITY, CHAT_B,
                            "Космонавт-экскурсовод", 604800,
                            now_key="personality_chat_b")
        task_order = await deliver(ProductKey.TASK, CHAT_A,
                                   "Отвечать Лёхе на латинском", 604800,
                                   now_key="task_active")
        intent_llm.payload = json.dumps({
            "capability": "mute", "duration_seconds": 86400,
            "target_mention": "u5005", "needs_clarification": False,
        })
        mod_out = await intake.describe(
            user_id=BUYER_ID, chat_id=CHAT_A, product_key="moderation",
            text="Замутить Лёху на день")
        if mod_out.status == "preview":
            mod_confirm = await intake.confirm(
                user_id=BUYER_ID, chat_id=CHAT_A, session_id=mod_out.session_id,
                expected_fingerprint=str(mod_out.preview.get("fingerprint") or ""))
            mod_order = orders.store.get(mod_confirm.order_id)
            if mod_order is not None:
                mod_order = finalize_order(orders, mod_order, now=now)
                seeded["moderation_active"] = mod_order.order_id
        avatar_order = await deliver(ProductKey.AVATAR, CHAT_A, "Ночной город",
                                     86400, now_key="avatar_active")
        vote_llm_payload = json.dumps({
            "capability": "personality_vote",
            "proposal_text": "Мудрый библиотекарь",
            "duration_seconds": 86400, "needs_clarification": False,
        })
        old_payload = intent_llm.payload
        intent_llm.payload = vote_llm_payload
        vote_out = await intake.describe(
            user_id=BUYER_ID, chat_id=CHAT_A, product_key="personality_vote",
            text="Предложи новую личность: мудрый библиотекарь")
        intent_llm.payload = old_payload
        if vote_out.status == "preview":
            vote_confirm = await intake.confirm(
                user_id=BUYER_ID, chat_id=CHAT_A, session_id=vote_out.session_id,
                expected_fingerprint=str(vote_out.preview.get("fingerprint") or ""))
            vote_order = orders.store.get(vote_confirm.order_id)
            if vote_order is not None:
                if vote_order.status is OrderStatus.AWAITING_PAYMENT and vote_order.quote is not None:
                    qv = vote_order.quote
                    if int(qv.actual_price_xtr or 0) > 0:
                        payment_v = PaymentRecord(
                            charge_id=f"isolated-charge-{vote_order.order_id}",
                            amount_xtr=int(qv.actual_price_xtr), currency="XTR",
                            payer_user_id=BUYER_ID, payload_nonce=qv.nonce,
                            paid_at=now)
                        vote_order = orders.mark_paid(vote_order.order_id, payment_v, now=now)
                    else:
                        vote_order = orders.authorize_free(
                            vote_order.order_id, expected_version=vote_order.version,
                            idempotency_key=f"isolated-free-{vote_order.order_id}",
                            now=now)
                if vote_order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID):
                    vote_order = orders.start_execution(
                        vote_order.order_id, expected_version=vote_order.version,
                        idempotency_key=f"isolated-exec-{vote_order.order_id}",
                        now=now)
                vote_record = VoteRecord(
                    vote_id=f"isolated-vote-{vote_order.order_id}",
                    kind=KIND_PERSONALITY, order_id=vote_order.order_id,
                    grant_id=f"isolated-grant-{vote_order.order_id}",
                    chat_id=CHAT_A, scope_key=f"chat:{CHAT_A}",
                    buyer_user_id=BUYER_ID, revision=1, state=VOTE_OPEN,
                    intent={"effective_quorum": 2, "eligible_voters": 5,
                            "decision_mode": "poll"},
                    question="Принять предложенную личность на 1 день?",
                    proposal_text="Мудрый библиотекарь",
                    description="Мудрый библиотекарь",
                    closes_at=int(now.timestamp()) + 600,
                    created_at=int(now.timestamp()),
                    updated_at=int(now.timestamp()))
                vote_store.create(vote_record)
                seeded["vote_open"] = vote_order.order_id

        expired = await deliver(ProductKey.PERSONALITY, CHAT_A,
                                "Василиса Премудрая", 3600,
                                at=now - timedelta(hours=3),
                                now_key="personality_expired")
        stopped_initial = await deliver(ProductKey.PERSONALITY, CHAT_B,
                                        "Робот-учитель", 604800,
                                        at=now - timedelta(days=1))
        stopped = orders.cancel_active_session(
            stopped_initial.order_id, expected_version=stopped_initial.version,
            idempotency_key=f"isolated-stop-{stopped_initial.order_id}",
            reason="buyer_cancelled_active_session", now=now)
        seeded["personality_stopped"] = stopped.order_id
        old_replaced = await deliver(ProductKey.PERSONALITY, CHAT_C,
                                     "Старый сторож", 604800,
                                     at=now - timedelta(days=1))
        new_holder = await deliver(ProductKey.PERSONALITY, CHAT_C,
                                   "Новый капитан", 604800,
                                   now_key="personality_chat_c")
        from services import shop_auction
        shop_store.insert_replacement(shop_auction.Replacement(
            replacement_id=f"isolated-repl-{old_replaced.order_id}",
            resource_key=f"personality.core:chat:{CHAT_C}",
            kind=shop_auction.KIND_REPLACE,
            new_order_id=new_holder.order_id, new_user_id=BUYER_ID,
            new_bid_xtr=50, replaced_order_id=old_replaced.order_id,
            replaced_user_id=BUYER_ID, replaced_bid_xtr=10, replaced_revision=1,
            state=shop_auction.STATE_SWAPPED,
            created_at=int(now.timestamp()) - 60,
            updated_at=int(now.timestamp()) - 60,
            reason="isolated_test_replacement"))
        seeded["personality_replaced_old"] = old_replaced.order_id
        seeded["personality_replaced_new"] = new_holder.order_id
        try:
            res = await service.start_purchase(
                ProductKey.IMAGE_GENERATION, user_id=BUYER_ID, chat_id=CHAT_A,
                target=None, now=now)
            img_order = finalize_order(orders, res.order, now=now)
            seeded["image_pack"] = img_order.order_id
        except Exception as exc:
            seeded["image_pack_error"] = f"{type(exc).__name__}: {exc}"

        live_effects.live.update({
            p_a.order_id: True,
            p_b.order_id: True,
            task_order.order_id: True,
            new_holder.order_id: True,
            expired.order_id: False,
            stopped.order_id: False,
            old_replaced.order_id: False,
        })
        if "moderation_active" in seeded:
            live_effects.live[seeded["moderation_active"]] = True

        try:
            seed_marker.write_text(json.dumps({
                "seeded": seeded,
                "live_effects": copy.deepcopy(live_effects.live),
            }, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    runtime["executor"] = {
        "shop_store": shop_store, "vote_store": vote_store,
        "service": service, "orders": orders, "bot": bot, "cache": cache,
        "catalog": catalog, "intake": intake, "lifecycle": lifecycle,
        "database": database, "resolver": resolver,
        "live_effects": live_effects, "seeded": seeded,
    }
    app.state.executor = runtime["executor"]
    return runtime["executor"]


async def main_async(args):
    worktree = Path(args.worktree).resolve()
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(root / "image_artifacts")
    (app, cache, conn, journal, reset, prp, resolver,
     runtime) = build_stand(worktree, args)
    async with app.router.lifespan_context(app):
        await cache.init()
        conn._persist_path = str(root / "settings_state.json")
        await reset()
        state = await setup_shop(app, cache, conn, journal, resolver,
                                 runtime, root)
        # SHOP-CONFIG-SIMPLIFICATION-01 evidence: natural moderation request
        # uses a 15-minute term that is deliberately absent from the saved
        # tariff grid. The semantic LLM boundary is a fixed labelled stub.
        from fastapi.responses import JSONResponse as _JsonResp

        @app.post("/__stand__/intent_payload")
        async def _set_intent_payload(payload: dict):
            intake_i = state.get("intake")
            llm_i = (getattr(intake_i, "_llm", None)
                     or getattr(intake_i, "llm", None))
            if llm_i is None:
                return _JsonResp({"ok": False, "error": "no_intake_llm"},
                                 status_code=503)
            llm_i.payload = json.dumps(payload, ensure_ascii=False)
            return _JsonResp({"ok": True,
                              "capability": payload.get("capability")})

        intake_obj = state.get("intake")
        llm_obj = getattr(intake_obj, "_llm", None) or getattr(
            intake_obj, "llm", None)
        if llm_obj is not None:
            # Use a member without the stand's seeded active moderation order.
            llm_obj.payload = json.dumps({
                "capability": "mute", "duration_seconds": 15 * 60,
                "target_mention": "u5006", "needs_clarification": False,
            })
        meta = {
            "surface": ("local isolated real candidate app stand; external "
                        "PG/Telegram/Stars/LLM boundaries simulated; NOT "
                        "official Telegram client / NOT production"),
            "not_official_client": True,
            "product_candidate": CANDIDATE,
            "product_candidate_tree": CANDIDATE_TREE,
            "worktree": str(worktree),
            "head": subprocess.check_output(
                ["git", "-C", str(worktree), "rev-parse", "HEAD"],
                text=True).strip(),
            "head_tree": subprocess.check_output(
                ["git", "-C", str(worktree), "rev-parse", "HEAD^{tree}"],
                text=True).strip(),
            "owner_id": OWNER_ID,
            "buyer_id": BUYER_ID,
            "other_id": OTHER_ID,
            "chats": CHATS,
            "titles": TITLES,
            "init_data_owner": make_init_data(OWNER_ID),
            "init_data_buyer": make_init_data(BUYER_ID),
            "init_data_other": make_init_data(OTHER_ID),
            "seeded": state.get("seeded") or {},
            "external_boundaries": [
                "PostgreSQL in-memory StandConn (config/chat_params/access/prompt journal)",
                "Telegram initData signed with isolated throw-away token + chat-title shim",
                "Telegram Bot API/Stars/effect queue/grants stubs",
                "semantic intent model fixed JSON boundary; task planner stub",
                "controllable external effect-liveness map; transport fail/delay controls",
                "labelled access-directory shim for non-admin member chat list (display/context only; server RBAC remains real)",
            ],
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        (root / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"COMBINED_VISUAL_STAND_READY http://127.0.0.1:{args.port}",
              flush=True)
        import uvicorn
        config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                                log_level="warning", access_log=False)
        await uvicorn.Server(config).serve()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", required=True, type=int)
    ap.add_argument("--delay-ms", default=0, type=int)
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
