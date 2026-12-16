#!/usr/bin/env python3
"""Independent deterministic combined-seam acceptance for SHOP-UNIVERSAL-ACCEPT-F01-RECHECK.

Runs against the exact product tree under test with isolated temporary
SQLite/PG-boundary/config boundaries and simulated external Telegram/Stars/HTTP
boundaries.  No production data is read or written and no real model call is
made here (the real-model journeys are in ``run_model_acceptance.py``).

Sections
--------
A. Canonical identity/alias mechanism (real ConfigCache/chat_params/directory,
   admin-configured global+chat aliases, rename, ambiguity, cross-chat
   isolation, nickname/username/numeric-id resolution via canonical tools).
B. Natural parameter/module override contract executed through the canonical
   ToolRouter: temporary with term and condition, overlapping holders, admin
   change supersedes, condition completion/dedupe, cancel, restart persistence,
   scope revocation, forbidden/critical/global-only denial, real runtime gates.
C. Durable directives/scheduler/executor: multi-step sequential chain with
   prior-result refs, delayed/finite/indefinite runs without artificial caps,
   durable media reference across restart/prune/cancel, event content with
   media, anti-self-trigger/dedupe, honest partial failure and recovery.
D. Commerce/price truthfulness and permissions: owner-free vs public price,
   explicit zero vs missing price, disabled products, scope gate and
   cross-chat isolation.

Every check records expected/actual from an independent oracle.  Output JSON is
candidate-bound (commit/tree/file SHA-256).
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import traceback
import uuid
import zlib
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

def _find_repo_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "bot.py").exists() and (candidate / "services").is_dir():
            return candidate
    raise RuntimeError("cannot locate product repository root")


_REPO_ROOT = _find_repo_root(Path(__file__).resolve().parent)
if not str(_REPO_ROOT) in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

ARGS = argparse.Namespace()


def _parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", default="")
    p.add_argument("--work-root", default="")
    p.add_argument("--commit", default="")
    p.add_argument("--base-commit", default="")
    p.add_argument("--tree", default="")
    return p.parse_args()


ARGS = _parse_args()
_OUTPUT_PATH = (Path(ARGS.output).expanduser().resolve()
                if ARGS.output else None)
if ARGS.work_root:
    _WORK_ROOT = Path(ARGS.work_root).expanduser().resolve()
    _WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _OWNS_ROOT = False
else:
    _WORK_ROOT = Path(tempfile.mkdtemp(prefix="sua-deterministic-"))
    _OWNS_ROOT = True
os.environ["DB_PATH"] = str(_WORK_ROOT / "local_database.db")
os.environ["IMAGE_ARTIFACT_DIR"] = str(_WORK_ROOT / "artifacts")
Path(os.environ["IMAGE_ARTIFACT_DIR"]).mkdir(parents=True, exist_ok=True)
os.environ["TELEGRAM_LOCAL"] = "0"
os.environ.pop("SUMMARY_EMERGENCY_DISABLE", None)
os.chdir(_WORK_ROOT)

from aiogram import Bot  # noqa: E402
from aiogram.types import Chat, Message, PhotoSize, User  # noqa: E402

from config.settings import settings  # noqa: E402
import config.settings as _settings_module  # noqa: E402
from services import (  # noqa: E402
    addressee_resolution,
    capability_catalog,
    capability_registry as caps,
    chat_params,
    free_tasks,
    hot_config as hot,
    managed_directives as md,
    media_artifacts as ma,
    media_references as mr,
    param_catalog as pc,
    param_overrides as po,
    summary_aliases,
    task_scope,
    universal_capabilities,
)
from services.config_cache import ConfigCache, normalize_value  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.tool_router import ToolContext, ToolDeps, ToolRouter  # noqa: E402
from services import action_grants as grants  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402

CHAT = int(vts.DEFAULT_CHAT)
CHAT2 = -1007777777777
OWNER = 9001
ADMIN_CHAT = 9002
MEMBER = 7001
MEMBER2 = 7002
ALEX1 = 5005
ALEX2 = 6003
SLAVIK = 55001
KOSTIK = 55002
OLYA = 55003
NOW = int(time.time())

PNG = (b"\x89PNG\r\n\x1a\n" +
       b"SHOP-UNIVERSAL-ACCEPT-01-DETERMINISTIC-PNG" * 8)
MEDIA_URL = "https://media.example.test/accept/deterministic.png"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check(checks: list[dict[str, Any]], name: str, *, expected: Any,
           actual: Any, detail: Any = None) -> bool:
    ok = expected == actual
    item = {"name": name, "expected": expected, "actual": actual, "ok": bool(ok)}
    if detail is not None:
        item["detail"] = detail
    checks.append(item)
    return ok


class _FakeConn:
    def __init__(self, pg: "_FakePg") -> None:
        self.pg = pg

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetch(self, sql: str, *args):
        return []

    async def fetchrow(self, sql: str, *args):
        st = str(sql)
        if "FROM chat_admin_roles" in st or "chat_admins" in st:
            return None
        if "FROM chat_profiles" in st and "chat_id = $1" in st:
            return self.pg.profile_row(int(args[0]))
        if "UPDATE chat_profiles SET chat_params" in st:
            cid = int(args[0])
            root = json.loads(str(args[1]))
            expected = args[2] if len(args) > 2 else None
            current = self.pg.profiles.get(cid)
            if current is not None and expected is not None:
                expected_iso = (expected.isoformat()
                                if hasattr(expected, "isoformat")
                                else str(expected))
                if str(current["updated_at"]) != expected_iso:
                    return None
            return self.pg.update_profile(cid, root)
        return None

    async def execute(self, sql: str, *args):
        st = str(sql)
        if "INSERT INTO chat_lore_history" in st:
            return "INSERT 0 1"
        if "pg_notify" in st or "pg_advisory_xact_lock" in st:
            return "SELECT 1"
        if "INSERT INTO chat_profiles" in st:
            cid = int(args[0])
            if cid not in self.pg.profiles:
                root = {}
                if len(args) >= 4:
                    raw = args[3]
                    if isinstance(raw, str):
                        try:
                            root = json.loads(raw)
                        except ValueError:
                            root = {}
                    elif isinstance(raw, dict):
                        root = dict(raw)
                self.pg.update_profile(cid, root)
                return "INSERT 0 1"
            return "INSERT 0 0"
        if "UPDATE chat_profiles SET gates_opt_in" in st:
            cid = int(args[0])
            current = self.pg.profiles.get(cid)
            if current is not None:
                current["gates_opt_in"] = True
            return "UPDATE 1"
        return "OK"


class _FakePool:
    def __init__(self, pg: "_FakePg") -> None:
        self.pg = pg

    @asynccontextmanager
    async def acquire(self):
        yield _FakeConn(self.pg)


class _FakePg:
    def __init__(self, chat_ids=(CHAT, CHAT2)) -> None:
        self.profiles: dict[int, dict[str, Any]] = {}
        self._seq = 0
        self.pool = _FakePool(self)
        for chat_id in chat_ids:
            self.update_profile(int(chat_id), self._default_root())

    @staticmethod
    def _default_root() -> dict[str, Any]:
        return {
            "v": 1,
            "overrides": {
                "flags.download_enabled": True,
                "flags.summary_enabled": True,
            },
            "gates": {},
            "keys": {},
            "perm_overrides": {},
            "meta": {},
        }

    def update_profile(self, chat_id: int, root: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        ts = datetime.fromtimestamp(
            1734000000 + self._seq, tz=timezone.utc).isoformat()
        row = {
            "chat_id": int(chat_id),
            "updated_at": ts,
            "chat_params": json.dumps(root, ensure_ascii=False),
            "gates_opt_in": False,
        }
        self.profiles[int(chat_id)] = row
        return dict(row)

    def profile_row(self, chat_id: int):
        row = self.profiles.get(int(chat_id))
        return dict(row) if row is not None else None

    def root(self, chat_id: int) -> dict:
        row = self.profiles.get(int(chat_id))
        if row is None:
            return {}
        try:
            return json.loads(row["chat_params"])
        except Exception:
            return {}


class _IsolatedConfigCache(ConfigCache):
    def __init__(self, pg: _FakePg, *, admin_id: int,
                 values: dict[str, Any] | None = None) -> None:
        self._pg = pg
        self._retry_attempts = 1
        self._retry_delay = 0.0
        self._lock = asyncio.Lock()
        self._settings = {
            "flags.download_enabled": True,
            "flags.summary_enabled": True,
            "flags.initiative_enabled": True,
            "flags.slavik_catchall_enabled": True,
            "flags.slavik_enabled": True,
            "flags.kostik_enabled": True,
            "flags.vision_enabled": True,
            "flags.chat_decision_image_reactions_enabled": False,
            "flags.vision_media_photo_docs": False,
            "reactions.slavik_user_id": SLAVIK,
            "reactions.kostik_user_id": KOSTIK,
            "limits.summary_aliases": "{}",
            "keys.llm_api_key": "",
            "models.llm_model_name": "deepseek-v4-flash",
        }
        self._settings.update(copy.deepcopy(values or {}))
        self._settings_updated_at = {}
        self._loaded_at = datetime.now(timezone.utc).isoformat()
        self._roles = {
            "global_admin": {
                "permissions": {"wildcard": True},
                "is_custom": False, "role_type": "global_admin"},
            "user": {"permissions": {}, "is_custom": False,
                     "role_type": "user"},
        }
        from services.permissions import Permissions
        self._permissions = {
            "global_admin": Permissions.from_dict({"wildcard": True}),
            "user": Permissions.from_dict({}),
        }
        self._admins = {int(admin_id): "global_admin"}
        self._admins_full = {int(admin_id): {
            "telegram_id": int(admin_id), "role_name": "global_admin",
            "added_by": None,
            "created_at": datetime.now(timezone.utc).isoformat()}}
        self._pg_available = True
        self._initialized = True

    async def set(self, key: str, value: Any, category: str) -> None:
        normalized = normalize_value(key, value)
        async with self._lock:
            self._settings[key] = normalized
            self._settings_updated_at.pop(key, None)

    async def set_many(self, items, **kwargs) -> None:
        for key, value, _category in items:
            await self.set(key, value, _category)

    async def reload(self) -> None:
        return None


class _RecordingRouter(ToolRouter):
    def __init__(self, deps: ToolDeps) -> None:
        super().__init__(deps)
        self.calls: list[dict[str, Any]] = []

    async def dispatch(self, name: str, arguments: dict, ctx) -> str:
        result = await super().dispatch(name, arguments, ctx)
        text = result if isinstance(result, str) else str(result)
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = None
        self.calls.append({
            "tool": name, "arguments": arguments,
            "parsed": parsed if isinstance(parsed, dict) else None,
            "result": text[:12000],
        })
        return result


def _install_env(cache: _IsolatedConfigCache, fake_pg: _FakePg) -> None:
    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(fake_pg))
    caps.reset_cache()
    from services import web_runtime
    web_runtime.reset_web_runtime()


async def _seed_directory(db: DatabaseService, chat_id: int,
                          people: list[tuple[int, str, str, str]]) -> None:
    for uid, first, last, username in people:
        await db.upsert_tg_identity(
            uid, username=username, first_name=first, last_name=last,
            is_bot=False, source="virtual_sim", now=NOW)
        await db.upsert_tg_membership(
            chat_id, uid, status="member", is_member=True,
            authority=100, source="virtual_sim", now=NOW)


async def section_identity_aliases() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg()
    global_aliases = {
        str(ALEX1): "Лёха",
        str(ALEX2): "Лёха",
        str(SLAVIK): "Славик",
        str(KOSTIK): "Костик",
        str(OLYA): "Оля",
    }
    cache = _IsolatedConfigCache(
        fake_pg, admin_id=OWNER,
        values={"limits.summary_aliases": json.dumps(
            global_aliases, ensure_ascii=False)})
    _install_env(cache, fake_pg)
    db = DatabaseService(str(_WORK_ROOT / "identity.sqlite"))
    await db.initialize()
    try:
        people = [
            (OWNER, "Владелец", "", "owner_test"),
            (MEMBER, "Ирина", "", "irina_test"),
            (ALEX1, "Алексей", "Петров", "alex_old"),
            (ALEX2, "Алексей", "Петров", "alex_sidorov"),
            (SLAVIK, "Вячеслав", "Славянов", "slav_old"),
            (KOSTIK, "Константин", "", "kost_test"),
            (OLYA, "Ольга", "", "olya_test"),
        ]
        await _seed_directory(db, CHAT, people)
        # Second chat: smaller/renamed membership and chat-specific aliases.
        await _seed_directory(db, CHAT2, [
            (OWNER, "Владелец", "", "owner_test"),
            (MEMBER, "Ирина", "", "irina_test"),
            (ALEX1, "Алексей", "Петров", "alex_petrov"),
            (ALEX2, "Алексей", "Петров", "alex_sidorov"),
            (SLAVIK, "Вячеслав", "Славянов", "slav_renamed"),
        ])
        # Real mechanism for username rename: old username was present, the
        # same identity row is updated by a later Telegram observation.
        await db.upsert_tg_identity(
            SLAVIK, username="slav_renamed", first_name="Вячеслав",
            last_name="Славянов", is_bot=False, source="virtual_sim",
            now=NOW + 10)
        await db.upsert_tg_identity(
            ALEX1, username="alex_petrov", first_name="Алексей",
            last_name="Петров", is_bot=False, source="virtual_sim",
            now=NOW + 10)
        # Admin edits chat-specific aliases via the canonical chat_params writer.
        chat1_root = fake_pg.root(CHAT)
        overrides1 = dict(chat1_root.get("overrides") or {})
        overrides1["limits.summary_aliases"] = json.dumps({
            str(ALEX1): "Лёш",
            str(SLAVIK): "Слава",
            str(OLYA): "Оленька",
        }, ensure_ascii=False)
        await chat_params.set_chat_params(
            CHAT, {"overrides": overrides1}, pg=fake_pg,
            explicit_keys={"limits.summary_aliases"})
        chat2_root = fake_pg.root(CHAT2)
        overrides2 = dict(chat2_root.get("overrides") or {})
        overrides2["limits.summary_aliases"] = json.dumps({
            str(MEMBER): "Ирочка",
        }, ensure_ascii=False)
        await chat_params.set_chat_params(
            CHAT2, {"overrides": overrides2}, pg=fake_pg,
            explicit_keys={"limits.summary_aliases"})
        chat_params.get_chat_params_cache().invalidate_all() if hasattr(
            chat_params.get_chat_params_cache(), "invalidate_all") else None

        resolver1 = await summary_aliases.build_alias_resolver(CHAT)
        resolver2 = await summary_aliases.build_alias_resolver(CHAT2)
        aliases1 = resolver1.aliases
        aliases2 = resolver2.aliases
        _check(checks, "chat1_alias_overrides_inherit_global",
               expected={"5005": "Лёш", "6003": "Лёха",
                         "55001": "Слава", "55002": "Костик",
                         "55003": "Оленька"},
               actual=aliases1)
        _check(checks, "chat2_alias_isolated_from_chat1",
               expected={"5005": "Лёха", "6003": "Лёха",
                         "55001": "Славик", "55002": "Костик",
                         "55003": "Оля", "7001": "Ирочка"},
               actual=aliases2)
        _check(checks, "resolver_scope_report_merged",
               expected="merged", actual=resolver1.scope_report.get("scope"))

        roster1 = await addressee_resolution.build_roster(
            chat_id=CHAT, db=db, aliases=aliases1, now_ts=NOW + 20)
        exact_lesh = roster1.find_exact("Лёш")
        _check(checks, "alias_lesh_unique_5005",
               expected=[ALEX1],
               actual=[c.user_id for c in exact_lesh])
        exact_lyoha1 = roster1.find_exact("Лёха")
        _check(checks, "chat1_chat_alias_shadows_global_for_5005",
               expected=[ALEX2],
               actual=[c.user_id for c in exact_lyoha1])
        exact_alexey = roster1.find_exact("Алексей Петров")
        _check(checks, "duplicate_display_name_ambiguous_two",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(c.user_id for c in exact_alexey))
        exact_username = roster1.find_exact("@alex_petrov")
        _check(checks, "username_lookup_exact", expected=[ALEX1],
               actual=[c.user_id for c in exact_username])
        renamed = roster1.find_exact("@slav_renamed")
        _check(checks, "renamed_username_resolves_55001",
               expected=[SLAVIK], actual=[c.user_id for c in renamed])
        _check(checks, "old_username_not_current_identity",
               expected=[], actual=[c.user_id for c in
                                    roster1.find_exact("@slav_old")])
        prompt = roster1.prompt_block("task_plan")
        _check(checks, "roster_prompt_contains_aliases_and_usernames",
               expected=True,
               actual=("алиас: Лёш" in prompt
                       and "@alex_petrov" in prompt
                       and "@slav_renamed" in prompt
                       and "алиас: Слава" in prompt),
               detail=prompt[:1200])

        roster2 = await addressee_resolution.build_roster(
            chat_id=CHAT2, db=db, aliases=aliases2, now_ts=NOW + 20)
        exact_lyoha2 = roster2.find_exact("Лёха")
        _check(checks, "chat2_ambiguous_alias_two_candidates",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(c.user_id for c in exact_lyoha2))
        _check(checks, "chat2_has_no_chat1_alias",
               expected=[], actual=[c.user_id for c in
                                    roster2.find_exact("Лёш")])
        _check(checks, "chat2_inherits_global_slavik_alias",
               expected=[SLAVIK],
               actual=[c.user_id for c in roster2.find_exact("Славик")])

        # Canonical tool consumers: resolve by alias, username, numeric id and
        # ambiguity through real ToolRouter dispatch.
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        ctx1 = ToolContext(CHAT, "кто Лёш", user_id=MEMBER, bot=None)
        r_lesh = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Лёш"}, ctx1))
        _check(checks, "tool_alias_resolves_5005",
               expected=ALEX1,
               actual=(r_lesh.get("candidate") or {}).get("user_id"))
        r_user = json.loads(await router.dispatch(
            "resolve_participants", {"query": "@alex_sidorov"}, ctx1))
        _check(checks, "tool_username_resolves_6003",
               expected=ALEX2,
               actual=(r_user.get("candidate") or {}).get("user_id"))
        r_uid = json.loads(await router.dispatch(
            "resolve_participants", {"query": str(SLAVIK)}, ctx1))
        _check(checks, "tool_numeric_id_resolves_55001",
               expected=SLAVIK,
               actual=(r_uid.get("candidate") or {}).get("user_id"))
        _check(checks, "tool_numeric_id_uses_renamed_name",
               expected=True,
               actual=("Вячеслав" in str(
                   (r_uid.get("candidate") or {}).get("name"))
                   and "slav_renamed" == str(
                       (r_uid.get("candidate") or {}).get("username"))))
        r_amb = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Алексей Петров"}, ctx1))
        _check(checks, "tool_ambiguous_display_name_reports_ambiguous",
               expected="ambiguous", actual=r_amb.get("status"))
        _check(checks, "tool_ambiguous_lists_both_real_ids",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(int(c.get("user_id"))
                             for c in (r_amb.get("candidates") or [])))
        ctx2 = ToolContext(CHAT2, "кто Лёха", user_id=MEMBER, bot=None)
        r_amb2 = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Лёха"}, ctx2))
        _check(checks, "tool_chat2_ambiguous_alias_status",
               expected="ambiguous", actual=r_amb2.get("status"))
        _check(checks, "tool_chat2_ambiguous_alias_lists_two",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(int(c.get("user_id"))
                             for c in (r_amb2.get("candidates") or [])))
        r_iso = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Лёш"}, ctx2))
        _check(checks, "tool_chat2_does_not_see_chat1_alias",
               expected=False,
               actual=(r_iso.get("status") == "resolved"))

    finally:
        await db.close()
    return {"section": "identity_aliases", "checks": checks}


async def _close_if(objs: list[Any]) -> None:
    for obj in reversed(objs):
        try:
            if obj is None:
                continue
            close = getattr(obj, "close", None)
            if callable(close):
                value = close()
                if hasattr(value, "__await__"):
                    await value
            elif hasattr(obj, "close"):
                obj.close()
        except Exception:
            pass


async def _set_param(router, args, ctx):
    import json as _json
    out = await router.dispatch("set_parameter", args, ctx)
    return _json.loads(out)


async def _set_module(router, args, ctx):
    import json as _json
    out = await router.dispatch("set_behavior_module", args, ctx)
    return _json.loads(out)


def _task_ctx(*, user_id: int = MEMBER, chat_id: int = CHAT,
              query: str = "выполни поручение") -> ToolContext:
    ctx = ToolContext(chat_id, query, bot=None, user_id=int(user_id))
    directive_ctx = SimpleNamespace(
        directive_id="md_parent", order_id="order_parent",
        owner_user_id=int(user_id), chat_id=int(chat_id), grant_id="",
        free_task=True, targets={"kind": "free_task"})
    assert task_scope.attach_directive_context(ctx, directive_ctx)
    return ctx


def _direct_ctx(*, user_id: int = OWNER, chat_id: int = CHAT) -> ToolContext:
    return ToolContext(chat_id, "настройка", bot=None, user_id=int(user_id))


async def _expire_directive(db: DatabaseService, router: ToolRouter,
                            expires_at: int, measure) -> Any:
    future = float(int(expires_at) + 1)
    original = po._now
    po._now = lambda now=None: future if now is None else float(now)
    try:
        executor = md.build_tool_executor(router, None, db=db)
        runner = md.DirectiveRunner(db, executor=executor,
                                    worker_id="det-expiry")
        await runner.run_due(now=int(expires_at) + 1)
        return await measure()
    finally:
        po._now = original


async def _effective_bool(root: Mapping[str, Any], key: str,
                          at: int | None = None) -> bool | None:
    from services import param_catalog as _pc
    from services.config_cache import normalize_value as _norm
    original = po._now
    if at is not None:
        po._now = lambda now=None: float(at) if now is None else float(now)
    try:
        spec = _pc.get_by_pg_key(key)
        default = universal_capabilities._catalog_default(spec) if spec else None
        value = chat_params._resolve_from_root(dict(root or {}), key, default)
        if isinstance(value, bool):
            return value
        return None
    finally:
        po._now = original


async def section_params_seams() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg(chat_ids=(CHAT,))
    cache = _IsolatedConfigCache(fake_pg, admin_id=OWNER)
    _install_env(cache, fake_pg)
    chat_root = fake_pg.root(CHAT)
    overrides = dict(chat_root.get("overrides") or {})
    overrides["limits.summary_aliases"] = json.dumps(
        {str(SLAVIK): "Слава"}, ensure_ascii=False)
    await chat_params.set_chat_params(
        CHAT, {"overrides": overrides}, pg=fake_pg,
        explicit_keys={"limits.summary_aliases"})
    db_path = _WORK_ROOT / "params.sqlite"
    db = DatabaseService(str(db_path))
    await db.initialize()
    await _seed_directory(db, CHAT, [
        (OWNER, "Владелец", "", "owner_test"),
        (MEMBER, "Ирина", "", "irina_test"),
        (SLAVIK, "Вячеслав", "Славянов", "slav_renamed"),
        (OLYA, "Ольга", "", "olya_test"),
    ])
    router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
    clock = {"now": int(time.time())}
    _real_time = time.time
    time.time = lambda: clock["now"]
    now = clock["now"]
    try:
        from services import summary_scheduler, initiative_observer
        from services.direct_chat_service import DirectChatService
        from services import mca_vision
        # ── A. owner temporary summary 7d applies/restores ───────────────
        out = await _set_param(router, {
            "key": "flags.summary_enabled", "value": False,
            "scope": "chat", "expires_at": clock["now"] + 7 * 86400,
        }, _task_ctx(user_id=OWNER))
        _check(checks, "temp_write_success",
               expected="success", actual=out.get("status"))
        _check(checks, "temp_write_temporary",
               expected=True, actual=out.get("temporary"))
        conf = out.get("confirmation") or {}
        _check(checks, "temp_confirmation_human_target",
               expected="Модуль саммари включён",
               actual=conf.get("target_title"))
        _check(checks, "temp_confirmation_restore_on",
               expected=True,
               actual=("снова включится" in str(
                   conf.get("restore_label") or "")
                   or "снова включится" in str(
                       conf.get("human_message") or "")),
               detail=conf)
        live = await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None)
        _check(checks, "temp_directive_live", expected=1, actual=len(live))
        did = live[0].directive_id if live else ""
        _check(checks, "temp_holder_present", expected=True,
               actual=po.holder_by_id(fake_pg.root(CHAT), did) is not None)
        eff = await summary_scheduler.summary_effective_enabled(CHAT)
        _check(checks, "temp_effect_disabled", expected=False, actual=eff[0])
        restored = await _expire_directive(
            db, router, int(live[0].expires_at),
            lambda: summary_scheduler.summary_effective_enabled(CHAT))
        _check(checks, "temp_effect_restored_after_expiry",
               expected=True, actual=restored[0])
        _check(checks, "temp_holder_removed_after_expiry", expected=True,
               actual=po.holder_by_id(fake_pg.root(CHAT), did) is None)
        _check(checks, "temp_base_override_not_rewritten", expected=True,
               actual=((fake_pg.root(CHAT).get("overrides") or {}).get(
                   "flags.summary_enabled") is True))

        # ── B. overlapping temporary holders + admin change ──────────────
        clock["now"] += 10
        out_a = await _set_param(router, {
            "key": "flags.summary_enabled", "value": False,
            "scope": "chat", "expires_at": clock["now"] + 2 * 86400,
        }, _task_ctx(user_id=MEMBER))
        _check(checks, "overlap_a_success", expected="success",
               actual=out_a.get("status"))
        clock["now"] += 10
        out_b = await _set_param(router, {
            "key": "flags.summary_enabled", "value": True,
            "scope": "chat", "expires_at": clock["now"] + 3600,
        }, _task_ctx(user_id=OWNER))
        _check(checks, "overlap_b_success", expected="success",
               actual=out_b.get("status"))
        live = await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None)
        _check(checks, "overlap_two_live_holders", expected=2,
               actual=len(live))
        by_owner = {row.owner_user_id: row for row in live}
        doc_a = by_owner.get(MEMBER)
        doc_b = by_owner.get(OWNER)
        _check(checks, "overlap_newest_wins_effective_true", expected=True,
               actual=(await _effective_bool(fake_pg.root(CHAT),
                                             "flags.summary_enabled")))
        if doc_a is not None and doc_b is not None:
            oracle_after_b = await _effective_bool(
                fake_pg.root(CHAT), "flags.summary_enabled",
                int(doc_b.expires_at) + 1)
            oracle_after_a = await _effective_bool(
                fake_pg.root(CHAT), "flags.summary_enabled",
                int(doc_a.expires_at) + 1)
            _check(checks, "overlap_oracle_after_short_expiry_false",
                   expected=False, actual=oracle_after_b)
            _check(checks, "overlap_oracle_after_long_expiry_true",
                   expected=True, actual=oracle_after_a)
            conf_b = out_b.get("confirmation") or {}
            restore_b = str(conf_b.get("restore_label") or "") + " " + str(
                conf_b.get("human_message") or "")
            _check(checks, "overlap_short_confirmation_truthful",
                   expected=True,
                   actual=("снова выключится" in restore_b
                           and "снова включится" not in restore_b))
        # Admin permanent re-enable supersedes both holders.
        out_c = await _set_param(router, {
            "key": "flags.summary_enabled", "value": True,
            "scope": "chat",
        }, _task_ctx(user_id=OWNER))
        _check(checks, "admin_permanent_success", expected="success",
               actual=out_c.get("status"))
        conf_c = out_c.get("confirmation") or {}
        _check(checks, "admin_permanent_no_restore_promise", expected=True,
               actual=("снова" not in str(
                   conf_c.get("human_message") or "").lower()))
        _check(checks, "admin_base_saved_true", expected=True,
               actual=((fake_pg.root(CHAT).get("overrides") or {}).get(
                   "flags.summary_enabled") is True))
        _check(checks, "admin_supersedes_holders", expected=True,
               actual=(doc_a is not None and doc_b is not None
                       and po.holder_by_id(fake_pg.root(CHAT),
                                           doc_a.directive_id) is None
                       and po.holder_by_id(fake_pg.root(CHAT),
                                           doc_b.directive_id) is None))
        for doc in (doc_a, doc_b):
            if doc is not None and doc.expires_at is not None:
                await _expire_directive(
                    db, router, int(doc.expires_at),
                    lambda: summary_scheduler.summary_effective_enabled(CHAT))
        still = await summary_scheduler.summary_effective_enabled(CHAT)
        _check(checks, "admin_value_survives_old_expiry", expected=True,
               actual=still[0])

        # ── C. condition-bound temp + media/event directive combined ─────
        now = clock["now"]
        from tests.support import virtual_telegram_sim as _vts
        session = _vts.VirtualTelegramSession(
            chat_id=CHAT, owner_id=OWNER, member_count=4,
            participants=(
                _vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                        username="owner_test"),
                _vts.VirtualParticipant(MEMBER, "member", first_name="Ирина",
                                        username="irina_test"),
                _vts.VirtualParticipant(SLAVIK, "member", first_name="Вячеслав",
                                        username="slav_renamed"),
            ),
            strict=True, clock={"now": now})
        bot = Bot("42:SUA-DET-SIMULATED", session=session)
        event_file_id = "fid-det-media-event"
        session.register_file(event_file_id, PNG,
                              file_path="photos/accept_event.png",
                              mime="image/png")
        cond = await _set_param(router, {
            "key": "flags.summary_enabled", "value": False,
            "scope": "chat",
            "ends_when": {"participant": "Слава", "has_media": True,
                          "media_kind": "photo"},
        }, _task_ctx(user_id=OWNER))
        _check(checks, "condition_temp_success", expected="success",
               actual=cond.get("status"))
        _check(checks, "condition_temp_temporary", expected=True,
               actual=cond.get("temporary"))
        cond_conf = cond.get("confirmation") or {}
        _check(checks, "condition_label_names_alias_no_id", expected=True,
               actual=("Слава" in str(cond_conf.get("condition_label") or "")
                       and str(SLAVIK) not in str(
                           cond_conf.get("condition_label") or "")))
        live = await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None)
        cond_doc = live[-1] if live else None
        _check(checks, "condition_directive_has_no_fake_expiry",
               expected=True,
               actual=(cond_doc is not None
                       and cond_doc.expires_at is None))
        _check(checks, "condition_resolved_alias_to_uid", expected=SLAVIK,
               actual=(((cond_doc.trigger or {}).get("condition") or {})
                       .get("user_id") if cond_doc else None))
        _check(checks, "condition_effect_active", expected=False,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
        # Separate media-event directive coexists on the same event stream.
        grant = await grants.issue_grant(
            db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=OWNER,
            chat_id=CHAT,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_MANUAL_ADMIN,
            order_id="det-event-order-" + uuid.uuid4().hex,
            ttl_seconds=86400, now=now)
        assert grant.issued and grant.grant is not None
        created = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Фото события",
                    "media": {"source": "event"},
                    "reply_to": {"$ref": "event.message_id"}}],
            trigger={"kind": "event", "event": "photo",
                     "has_media": True, "media_kind": "photo"},
            grant_id=grant.grant.grant_id,
            grant_generation=grant.grant.generation,
            limits={"max_runs": 10}, expires_at=now + 7200,
            source_text="Отвечай фото на фото", now=now)
        _check(checks, "media_event_directive_created", expected=True,
               actual=bool(created.ok))
        media_did = created.directive.directive_id if created.directive else ""

        def _media_event(uid: int, mid: int, *, has_media=True,
                         kind="photo", text="") -> dict[str, Any]:
            media = ({
                "kind": kind, "file_id": event_file_id,
                "file_unique_id": "uniq-det-event",
                "mime": "image/png", "filename": "accept_event.png",
                "message_id": mid,
            } if has_media else None)
            return {
                "event_key": f"msg:{CHAT}:{mid}:{kind if has_media else 'message'}",
                "kind": kind if has_media else "message",
                "kinds": ["message", kind if has_media else "message"],
                "chat_id": CHAT, "user_id": uid, "message_id": mid,
                "has_media": has_media,
                "media_kind": kind if has_media else "",
                "reply_to_bot": False, "text": text,
                **({"media": media} if media else {}),
            }
        notify_other = await md.notify_event(
            db, _media_event(MEMBER, 7001, text="чужое фото"), now=now + 1)
        _check(checks, "event_other_photo_schedules_media_directive",
               expected=True,
               actual=(media_did in notify_other.scheduled))
        _check(checks, "event_other_photo_does_not_complete_condition",
               expected=False,
               actual=(cond_doc.directive_id in notify_other.completed))
        _check(checks, "condition_still_active_after_other_photo",
               expected=False,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
        notify_text = await md.notify_event(
            db, _media_event(SLAVIK, 7002, has_media=False, kind="message",
                             text="без фото"), now=now + 2)
        _check(checks, "event_slava_text_does_not_complete_condition",
               expected=False,
               actual=(cond_doc.directive_id in notify_text.completed))
        notify_match = await md.notify_event(
            db, _media_event(SLAVIK, 7003, text="вот фото"), now=now + 3)
        _check(checks, "event_slava_photo_completes_condition",
               expected=True,
               actual=(cond_doc.directive_id in notify_match.completed))
        _check(checks, "event_slava_photo_schedules_media_directive",
               expected=True,
               actual=(media_did in notify_match.scheduled))
        _check(checks, "condition_restored_after_condition_event",
               expected=True,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
        _check(checks, "condition_holder_removed_after_completion",
               expected=True,
               actual=po.holder_by_id(
                   fake_pg.root(CHAT), cond_doc.directive_id) is None)
        replay = await md.notify_event(
            db, _media_event(SLAVIK, 7003, text="вот фото"), now=now + 4)
        _check(checks, "event_replay_deduplicated", expected=True,
               actual=(media_did not in replay.scheduled
                       and cond_doc.directive_id not in replay.completed))
        # Execute the scheduled event directive: actual PNG bytes in reply.
        ex = md.build_tool_executor(
            router, bot, db=db, now_fn=lambda: now + 5)
        runner = md.DirectiveRunner(
            db, executor=ex, worker_id="det-media-runner",
            clock=lambda: now + 5)
        before_media = len(session.media_sent)
        run = await runner.run_once(now=now + 5)
        sent = session.media_sent[before_media:]
        _check(checks, "media_event_directive_first_occurrence_ok",
               expected=True, actual=bool(run.ok))
        _check(checks, "media_event_sent_actual_bytes_in_reply",
               expected=True,
               actual=(len(sent) == 1
                       and sent[0].get("data") == PNG
                       and sent[0].get("reply_to_message_id") == 7001))
        # Second distinct event occurrence (Slava's photo) executes once too;
        # replay/runner passes never duplicate an occurrence.
        await md.DirectiveRunner(
            db, executor=ex, worker_id="det-media-runner-2",
            clock=lambda: now + 6).run_once(now=now + 6)
        sent_all = session.media_sent[before_media:]
        _check(checks, "media_event_second_distinct_occurrence_sent",
               expected=True,
               actual=(len(sent_all) == 2
                       and sent_all[1].get("data") == PNG
                       and sent_all[1].get("reply_to_message_id") == 7003))
        await md.DirectiveRunner(
            db, executor=ex, worker_id="det-media-runner-3",
            clock=lambda: now + 7).run_once(now=now + 7)
        _check(checks, "media_event_no_duplicate_send", expected=2,
               actual=len(session.media_sent) - before_media)

        # ── D. restart + scope revocation on a live temp obligation ──────
        rev = await _set_param(router, {
            "key": "flags.summary_enabled", "value": False,
            "scope": "chat", "expires_at": clock["now"] + 2 * 86400,
        }, _task_ctx(user_id=MEMBER))
        _check(checks, "revocation_temp_created", expected="success",
               actual=rev.get("status"))
        live = [row for row in await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None) if row.owner_user_id == MEMBER]
        rev_doc = live[-1] if live else None
        # Process-like restart: close DB and reopen the same durable files.
        await db.close()
        db = DatabaseService(str(db_path))
        await db.initialize()
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        _check(checks, "revocation_temp_survives_restart", expected=True,
               actual=(rev_doc is not None and po.holder_by_id(
                   fake_pg.root(CHAT), rev_doc.directive_id) is not None))
        _check(checks, "revocation_effect_survives_restart", expected=False,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
        # Revoke parameter write for summary via canonical chat params write.
        root = fake_pg.root(CHAT)
        overrides2 = dict(root.get("overrides") or {})
        overrides2["shop.task_scope.policy"] = {
            "params_write": {"flags.summary_enabled": "deny"}}
        await chat_params.set_chat_params(
            CHAT, {"overrides": overrides2}, pg=fake_pg,
            explicit_keys={"shop.task_scope.policy"})
        fresh_executor = md.build_tool_executor(router, None, db=db)
        await md.DirectiveRunner(
            db, executor=fresh_executor, worker_id="det-revoked",
            clock=lambda: clock["now"] + 1).run_due(
                now=clock["now"] + 1)
        final_rev = await md.get_directive(db, rev_doc.directive_id)
        _check(checks, "revoked_scope_stops_active_obligation",
               expected=True,
               actual=bool(final_rev and final_rev.state in md.TERMINAL_STATES))
        _check(checks, "revoked_scope_restores_setting", expected=True,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
        _check(checks, "revoked_scope_removes_holder", expected=True,
               actual=po.holder_by_id(
                   fake_pg.root(CHAT), rev_doc.directive_id) is None)
        denied_after = await _set_param(router, {
            "key": "flags.summary_enabled", "value": False,
            "scope": "chat", "expires_at": clock["now"] + 3600,
        }, _task_ctx(user_id=MEMBER))
        _check(checks, "revoked_scope_blocks_new_temp_write",
               expected=True,
               actual=denied_after.get("status") != "success")
        # Restore normal scope for later checks.
        overrides3 = dict(fake_pg.root(CHAT).get("overrides") or {})
        overrides3.pop("shop.task_scope.policy", None)
        await chat_params.set_chat_params(
            CHAT, {"overrides": overrides3}, pg=fake_pg,
            explicit_keys={"shop.task_scope.policy"})

        # ── E. critical/forbidden/global-only denial + runtime gates ─────
        before_root = fake_pg.root(CHAT)
        before_dirs = len(await md.list_directives(
            db, step_action="parameter", limit=None))
        forbidden_results = []
        for key, value, scope in (
            ("billing.image_pack_price_xtr", 0, "chat"),
            ("shop.products.image_generation.price_xtr", 0, "chat"),
            ("keys.llm_api_key", "x", "chat"),
            ("reactions.admin_user_id", MEMBER, "chat"),
            ("flags.summary_enabled", False, "global"),
        ):
            res = await _set_param(router, {
                "key": key, "value": value, "scope": scope,
            }, _task_ctx(user_id=MEMBER))
            forbidden_results.append((key, scope, res.get("status"),
                                      res.get("reason")))
        _check(checks, "member_critical_and_global_writes_denied", expected=True,
               actual=all(status in ("error", "denied")
                          for _k, _s, status, _r in forbidden_results),
               detail=forbidden_results)
        after_root = fake_pg.root(CHAT)
        _check(checks, "critical_denial_no_override_mutation", expected=True,
               actual=(after_root.get("overrides") ==
                       before_root.get("overrides")))
        _check(checks, "critical_denial_no_obligation", expected=0,
               actual=(len(await md.list_directives(
                   db, step_action="parameter", limit=None)) - before_dirs))
        # Owner direct permanent phrase toggle for Slava fallback.
        toggle = await _set_param(router, {
            "key": "flags.slavik_catchall_enabled", "value": False,
            "scope": "chat",
        }, _direct_ctx(user_id=OWNER))
        _check(checks, "owner_phrase_toggle_success", expected="success",
               actual=toggle.get("status"))
        _check(checks, "phrase_toggle_saved_false", expected=False,
               actual=((fake_pg.root(CHAT).get("overrides") or {}).get(
                   "flags.slavik_catchall_enabled")))
        _check(checks, "phrase_toggle_preserves_persona",
               expected=True,
               actual=(await chat_params.get_chat_param(
                   CHAT, "flags.slavik_enabled", True) is True))
        # Temporary initiative 2d affects the real gate and restores.
        init_out = await _set_param(router, {
            "key": "flags.initiative_enabled", "value": False,
            "scope": "chat", "expires_at": clock["now"] + 2 * 86400,
        }, _task_ctx(user_id=OWNER))
        _check(checks, "initiative_temp_success", expected="success",
               actual=init_out.get("status"))
        _check(checks, "initiative_gate_off",
               expected=False,
               actual=await initiative_observer.initiative_chat_enabled(CHAT))
        init_live = [row for row in await md.list_directives(
            db, states=tuple(md.LIVE_STATES), step_action="parameter",
            limit=None) if row.owner_user_id == OWNER]
        init_doc = init_live[-1] if init_live else None
        if init_doc is not None and init_doc.expires_at is not None:
            await _expire_directive(
                db, router, int(init_doc.expires_at),
                lambda: initiative_observer.initiative_chat_enabled(CHAT))
        _check(checks, "initiative_gate_restored",
               expected=True,
               actual=await initiative_observer.initiative_chat_enabled(CHAT))
        # Temporary behavior module gate (summary) and restore.
        mod_out = await _set_module(router, {
            "module_id": "summary", "state": "off",
            "expires_at": clock["now"] + 3600,
        }, _task_ctx(user_id=OWNER))
        _check(checks, "module_temp_success", expected="success",
               actual=mod_out.get("status"))
        _check(checks, "module_temp_disables_summary", expected=False,
               actual=(await summary_scheduler.summary_effective_enabled(
                   CHAT))[0])
    finally:
        time.time = _real_time
        await db.close()
    return {"section": "params_seams", "checks": checks}


async def _issue_grant(db: DatabaseService, *, owner: int = OWNER,
                       chat: int = CHAT, now: int) -> Any:
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="det-order-" + uuid.uuid4().hex,
        ttl_seconds=10 * 86400, now=now)
    assert result.issued and result.grant is not None, result
    return result.grant


def _sender_for(session: Any, bot: Any, sent: list[dict[str, Any]]):
    async def _send(chat_id, text, reply_to=None):
        kwargs = {}
        if reply_to is not None:
            kwargs["reply_to_message_id"] = int(reply_to)
        await bot.send_message(int(chat_id), str(text), **kwargs)
        sent.append({"chat_id": int(chat_id), "text": str(text),
                     "reply_to": reply_to})
        return True
    return _send


async def section_directives_media_events() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg(chat_ids=(CHAT,))
    cache = _IsolatedConfigCache(fake_pg, admin_id=OWNER)
    _install_env(cache, fake_pg)
    from services import safe_fetch
    original_stream = safe_fetch.SafeFetcher.stream_to_file

    async def _fake_stream(self, url, dest_path, *, profile="image", **kwargs):
        if "vsim-fail" in str(url):
            raise safe_fetch.SafeFetchError("client_error", "stream",
                                            "simulated HTTP 404")
        if not str(url).startswith("https://media.example.test/"):
            raise safe_fetch.SafeFetchError("client_error", "stream",
                                            "unexpected simulated URL")
        Path(dest_path).write_bytes(PNG)
        return len(PNG)
    safe_fetch.SafeFetcher.stream_to_file = _fake_stream

    media_root = _WORK_ROOT / "directive_artifacts"
    media_root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(media_root)
    # media_artifacts may cache root; reset if an attribute exists.
    for attr in ("_ARTIFACT_ROOT", "_DEFAULT_ROOT"):
        if hasattr(ma, attr):
            try:
                setattr(ma, attr, media_root)
            except Exception:
                pass
    db_path = _WORK_ROOT / "directives.sqlite"
    db = DatabaseService(str(db_path))
    await db.initialize()
    now = int(time.time())
    session = vts.VirtualTelegramSession(
        chat_id=CHAT, owner_id=OWNER, member_count=3,
        participants=(
            vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                    username="owner_test"),
            vts.VirtualParticipant(SLAVIK, "member", first_name="Вячеслав",
                                    username="slav_renamed"),
            vts.VirtualParticipant(MEMBER, "member", first_name="Ирина",
                                    username="irina_test"),
        ),
        strict=True, clock={"now": now})
    bot = Bot("42:SUA-DET-DIRECTIVES", session=session)
    router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
    sent: list[dict[str, Any]] = []
    sender = _sender_for(session, bot, sent)
    executor = md.build_tool_executor(router, bot, sender=sender, db=db,
                                      now_fn=lambda: now)
    try:
        # ── 1. multi-step sequential chain with prior-result ref ─────────
        grant = await _issue_grant(db, now=now)
        created = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[
                {"action": "tool", "tool": "fetch_media",
                 "arguments": {"url": MEDIA_URL}},
                {"action": "deliver", "text": "Фото по ссылке",
                 "media": {"$ref": "steps.0.artifact"}, "reply_to": 111},
                {"action": "deliver", "text": "Финальный текст цепочки"},
            ],
            trigger={"kind": "at", "at": now + 1},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            limits={"max_runs": 1}, expires_at=now + 3600,
            source_text="скачай и отправь", now=now)
        _check(checks, "chain_directive_created", expected=True,
               actual=bool(created.ok))
        before_media = len(session.media_sent)
        sent_n = len(sent)
        run = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-chain").run_once(now=now + 5)
        _check(checks, "chain_directive_completed", expected=True,
               actual=bool(run.ok and run.state == md.STATE_COMPLETED))
        media = session.media_sent[before_media:]
        _check(checks, "chain_fetch_to_deliver_actual_photo_bytes",
               expected=True,
               actual=(len(media) == 1 and media[0].get("data") == PNG
                       and media[0].get("reply_to_message_id") == 111))
        _check(checks, "chain_prior_result_and_final_text_delivered",
               expected=True,
               actual=(len(sent) - sent_n == 1
                       and len(media) == 1
                       and "Фото по ссылке" in str(media[0].get("caption") or "")
                       and any("Финальный текст цепочки" in x["text"]
                               for x in sent[sent_n:])),
               detail={"sent": sent[sent_n:],
                       "media": [{"caption": m.get("caption"),
                                  "kind": m.get("kind")} for m in media]})
        # Persisted step results survive as durable intermediate state.
        rows = await (await db.db.execute(
            "SELECT step_index, state, result_json FROM %s "
            "WHERE directive_id=? ORDER BY step_index" %
            md.ACTION_DIRECTIVE_STEPS_TABLE,
            (created.directive.directive_id,))).fetchall()
        _check(checks, "chain_intermediate_step_rows_persisted",
               expected=3, actual=len(rows))

        # ── 2. delayed at: no early effect, once at due ─────────────────
        g2 = await _issue_grant(db, now=now)
        at_doc = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Отложенное сообщение"}],
            trigger={"kind": "at", "at": now + 100},
            grant_id=g2.grant_id, grant_generation=g2.generation,
            limits={"max_runs": 1}, expires_at=now + 3600,
            source_text="отложенное", now=now)
        _check(checks, "delayed_directive_created", expected=True,
               actual=bool(at_doc.ok))
        before = len(sent)
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-at-early").run_due(
                now=now + 50)
        _check(checks, "delayed_no_effect_before_due", expected=0,
               actual=len(sent) - before)
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-at-due").run_due(
                now=now + 101)
        _check(checks, "delayed_effect_once_at_due", expected=1,
               actual=len(sent) - before)
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-at-late").run_due(
                now=now + 500)
        _check(checks, "delayed_not_repeated", expected=1,
               actual=len(sent) - before)

        # ── 3. finite interval runs exactly N, indefinite runs > N ──────
        g3 = await _issue_grant(db, now=now)
        fin = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Конечный повтор"}],
            trigger={"kind": "interval", "every": 60},
            grant_id=g3.grant_id, grant_generation=g3.generation,
            limits={"max_runs": 3}, expires_at=now + 1000,
            source_text="три раза", now=now)
        _check(checks, "finite_interval_created", expected=True,
               actual=bool(fin.ok))
        before = len(sent)
        for i in range(1, 8):
            await md.DirectiveRunner(
                db, executor=executor, worker_id=f"det-fin-{i}").run_due(
                    now=now + 1 + i * 60)
        fin_sent = [x for x in sent[before:]
                    if x["text"] == "Конечный повтор"]
        _check(checks, "finite_interval_exact_three_runs", expected=3,
               actual=len(fin_sent))
        fin_final = await md.get_directive(db, fin.directive.directive_id)
        _check(checks, "finite_interval_terminal_after_three",
               expected=True,
               actual=bool(fin_final and fin_final.state in md.TERMINAL_STATES))

        g4 = await _issue_grant(db, now=now)
        indef = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Бессрочный повтор"}],
            trigger={"kind": "interval", "every": 60},
            grant_id=g4.grant_id, grant_generation=g4.generation,
            limits={}, expires_at=None, indefinite=True,
            source_text="бессрочно", now=now)
        _check(checks, "indefinite_interval_created", expected=True,
               actual=bool(indef.ok))
        before = len(sent)
        for i in range(1, 13):
            await md.DirectiveRunner(
                db, executor=executor, worker_id=f"det-ind-{i}").run_due(
                    now=now + 1 + i * 60)
        indef_sent = [x for x in sent[before:]
                      if x["text"] == "Бессрочный повтор"]
        _check(checks, "indefinite_interval_runs_beyond_small_caps",
               expected=12, actual=len(indef_sent))
        indef_doc = await md.get_directive(db, indef.directive.directive_id)
        _check(checks, "indefinite_interval_still_active",
               expected=md.STATE_ACTIVE,
               actual=indef_doc.state if indef_doc else None)
        # Cancel stops further runs.
        await md.cancel_directive(
            db, indef.directive.directive_id, actor_source="owner",
            actor_user_id=OWNER, reason="det_cancel", now=now + 800)
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-ind-after-cancel").run_due(
                now=now + 14 * 60)
        _check(checks, "cancelled_indefinite_no_more_sends", expected=12,
               actual=len([x for x in sent if x["text"] == "Бессрочный повтор"]))
        cancelled_doc = await md.get_directive(
            db, indef.directive.directive_id)
        _check(checks, "cancelled_state_durable", expected=md.STATE_CANCELLED,
               actual=cancelled_doc.state if cancelled_doc else None)

        # ── 4. event directive: anti-self-trigger, dedupe, restart, content
        g5 = await _issue_grant(db, now=now)
        ev = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Ответ участнику"}],
            trigger={"kind": "event", "event": "message",
                     "user_id": SLAVIK, "has_media": False},
            grant_id=g5.grant_id, grant_generation=g5.generation,
            limits={"max_runs": 5}, expires_at=now + 3600,
            source_text="ответь Славику", now=now)
        _check(checks, "event_directive_created", expected=True,
               actual=bool(ev.ok))
        bot_event = {
            "event_key": f"msg:{CHAT}:9001:message", "kind": "message",
            "kinds": ["message"], "chat_id": CHAT, "user_id": SLAVIK,
            "message_id": 9001, "has_media": False, "media_kind": "",
            "text": "бот написал сам", "from_bot": True,
        }
        res_bot = await md.notify_event(db, bot_event, now=now + 10,
                                        bot_user_id=bot.id)
        _check(checks, "self_trigger_bot_event_ignored",
               expected=True,
               actual=(ev.directive.directive_id not in res_bot.scheduled
                       and ev.directive.directive_id not in res_bot.completed))
        human_event = {
            "event_key": f"msg:{CHAT}:9002:message", "kind": "message",
            "kinds": ["message"], "chat_id": CHAT, "user_id": SLAVIK,
            "message_id": 9002, "has_media": False, "media_kind": "",
            "text": "Привет от Славика",
        }
        res_human = await md.notify_event(db, human_event, now=now + 11)
        _check(checks, "human_event_schedules_once", expected=True,
               actual=(ev.directive.directive_id in res_human.scheduled))
        res_dup = await md.notify_event(db, human_event, now=now + 12)
        _check(checks, "duplicate_event_update_deduped", expected=True,
               actual=(ev.directive.directive_id not in res_dup.scheduled
                       and ev.directive.directive_id in res_dup.duplicates))
        # Restart durable DB; pending event survives and executes once.
        await db.close()
        db = DatabaseService(str(db_path))
        await db.initialize()
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        executor = md.build_tool_executor(
            router, bot, sender=sender, db=db, now_fn=lambda: now)
        before = len(sent)
        run_ev = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-event-restart").run_once(
                now=now + 13)
        _check(checks, "event_pending_executes_after_restart",
               expected=True,
               actual=(bool(run_ev.ok)
                       and len(sent) - before == 1
                       and sent[-1]["text"] == "Ответ участнику"))
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-event-dup").run_once(
                now=now + 14)
        _check(checks, "event_no_duplicate_execution", expected=1,
               actual=len(sent) - before)
        event_rows = await (await db.db.execute(
            "SELECT content_json FROM %s WHERE directive_id=?" %
            md.ACTION_DIRECTIVE_EVENTS_TABLE,
            (ev.directive.directive_id,))).fetchall()
        content = json.loads(event_rows[0]["content_json"]) if event_rows else {}
        _check(checks, "event_content_persisted_with_text",
               expected="Привет от Славика", actual=content.get("text"))

        # Event content with text + media survives restart and delivers bytes.
        g6 = await _issue_grant(db, now=now)
        event_file_id = "fid-det-directive-photo"
        session.register_file(event_file_id, PNG,
                              file_path="photos/det_directive.png",
                              mime="image/png")
        ev_media = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Вот твоё фото",
                    "media": {"source": "event"},
                    "reply_to": {"$ref": "event.message_id"}}],
            trigger={"kind": "event", "event": "photo",
                     "has_media": True, "media_kind": "photo",
                     "user_id": SLAVIK},
            grant_id=g6.grant_id, grant_generation=g6.generation,
            limits={"max_runs": 3}, expires_at=now + 3600,
            source_text="ответь фото", now=now)
        _check(checks, "event_media_directive_created", expected=True,
               actual=bool(ev_media.ok))
        media_event = {
            "event_key": f"msg:{CHAT}:9003:photo", "kind": "photo",
            "kinds": ["message", "photo"], "chat_id": CHAT,
            "user_id": SLAVIK, "message_id": 9003, "has_media": True,
            "media_kind": "photo", "reply_to_bot": False,
            "text": "подпись к фото",
            "media": {"kind": "photo", "file_id": event_file_id,
                      "file_unique_id": "uniq-det-directive",
                      "mime": "image/png", "filename": "det_directive.png",
                      "message_id": 9003},
        }
        res_media = await md.notify_event(db, media_event, now=now + 20)
        _check(checks, "event_media_scheduled", expected=True,
               actual=(ev_media.directive.directive_id in res_media.scheduled))
        rows_m = await (await db.db.execute(
            "SELECT content_json FROM %s WHERE directive_id=?" %
            md.ACTION_DIRECTIVE_EVENTS_TABLE,
            (ev_media.directive.directive_id,))).fetchall()
        content_m = json.loads(rows_m[0]["content_json"]) if rows_m else {}
        _check(checks, "event_content_has_text_and_durable_media",
               expected=True,
               actual=(content_m.get("text") == "подпись к фото"
                       and bool((content_m.get("media") or {}).get("asset_id"))
                       and (content_m.get("media") or {}).get("kind")
                       == "photo"))
        await db.close()
        db = DatabaseService(str(db_path))
        await db.initialize()
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        executor = md.build_tool_executor(
            router, bot, sender=sender, db=db, now_fn=lambda: now)
        before_media = len(session.media_sent)
        run_m = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-event-media").run_once(
                now=now + 21)
        sent_m = session.media_sent[before_media:]
        _check(checks, "event_media_executes_after_restart_actual_bytes",
               expected=True,
               actual=(bool(run_m.ok) and len(sent_m) == 1
                       and sent_m[0].get("data") == PNG
                       and sent_m[0].get("reply_to_message_id") == 9003),
               detail={"ok": run_m.ok, "state": run_m.state,
                       "reason": run_m.reason_code,
                       "run_directive": run_m.directive_id,
                       "ev_id": ev.directive.directive_id,
                       "ev_media_id": ev_media.directive.directive_id,
                       "sqlite": [m.get("text") for m in session.messages[-10:]],
                       "media_sent": [{"kind": m.get("kind"),
                                       "size": m.get("size"),
                                       "reply": m.get("reply_to_message_id")}
                                      for m in sent_m]})

        # ── 5. durable media ref across prune/restart/cancel cleanup ─────
        artifact = await ma.store_telegram_bytes_async(
            CHAT, PNG, kind="photo", mime="image/png",
            filename="durable.png", db=db)
        g7 = await _issue_grant(db, now=now)
        mdoc = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Сохранилось",
                    "media": {"asset_id": artifact.asset_id},
                    "reply_to": 77}],
            trigger={"kind": "at", "at": now + 30},
            grant_id=g7.grant_id, grant_generation=g7.generation,
            limits={"max_runs": 1}, expires_at=now + 3600,
            source_text="сохрани фото", now=now)
        _check(checks, "durable_media_directive_created", expected=True,
               actual=bool(mdoc.ok))
        removed = await ma.prune_artifacts(db=db, keep=0)
        _check(checks, "active_directive_protects_media_from_prune",
               expected=True,
               actual=(artifact.asset_id not in removed
                       and ma.load_artifact(artifact.asset_id,
                                            chat_id=CHAT) is not None))
        # Reopen DB after restart; bytes still send successfully.
        await db.close()
        db = DatabaseService(str(db_path))
        await db.initialize()
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        executor = md.build_tool_executor(
            router, bot, sender=sender, db=db, now_fn=lambda: now)
        before_media = len(session.media_sent)
        runs_m2 = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-durable-media").run_due(
                now=now + 31)
        run_m2 = next((r for r in runs_m2 if r.directive_id
                       == mdoc.directive.directive_id), None)
        sent_m2 = [m for m in session.media_sent[before_media:]
                   if m.get("reply_to_message_id") == 77]
        _check(checks, "durable_media_sent_after_restart_prune",
               expected=True,
               actual=(bool(run_m2 and run_m2.ok) and len(sent_m2) == 1
                       and sent_m2[0].get("data") == PNG
                       and sent_m2[0].get("reply_to_message_id") == 77),
               detail={"runs": [(r.directive_id, r.ok, r.state,
                                 r.reason_code) for r in runs_m2],
                       "mdoc": mdoc.directive.directive_id,
                       "sent": len(sent_m2)})
        removed2 = await ma.prune_artifacts(db=db, keep=0)
        _check(checks, "terminal_directive_releases_media_for_cleanup",
               expected=True,
               actual=(artifact.asset_id in removed2
                       and ma.load_artifact(artifact.asset_id,
                                            chat_id=CHAT) is None))

        # ── 6. honest partial failure: first step once, no fake success ──
        g8 = await _issue_grant(db, now=now)
        part = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[
                {"action": "deliver", "text": "Первая часть"},
                {"action": "deliver", "text": "Вторая часть"},
            ],
            trigger={"kind": "at", "at": now + 40},
            grant_id=g8.grant_id, grant_generation=g8.generation,
            limits={"max_runs": 1}, expires_at=now + 3600,
            source_text="две части", now=now)
        _check(checks, "partial_steps_directive_created", expected=True,
               actual=bool(part.ok))
        # Make the second physical send fail at the simulated Telegram API.
        orig_virtual_send = session._virtual_SendMessage
        count = {"n": 0}

        async def _flaky_send(bot_obj, method):
            count["n"] += 1
            if count["n"] >= 2:
                raise RuntimeError("simulated telegram outage")
            return await orig_virtual_send(bot_obj, method)
        session._virtual_SendMessage = _flaky_send  # type: ignore[method-assign]
        before = len(sent)
        runs_p = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-partial").run_due(
                now=now + 2000)
        run_p = next((r for r in runs_p if r.directive_id
                      == part.directive.directive_id),
                     md.DirectiveRunResult(False, reason_code="not_claimed"))
        session._virtual_SendMessage = orig_virtual_send  # type: ignore[method-assign]
        part_msgs = [m for m in session.messages[-4:]
                     if "Первая часть" in str(m.get("text") or "")]
        _check(checks, "partial_failure_not_reported_as_success",
               expected=False, actual=bool(run_p.ok)
               if run_p.state == md.STATE_COMPLETED else False,
               detail={"ok": run_p.ok, "state": run_p.state,
                       "reason": run_p.reason_code,
                       "all_messages": [m.get("text") for m in session.messages[-6:]]})
        _check(checks, "partial_first_delivery_actually_sent_once",
               expected=1, actual=len(part_msgs))
        # Next runner pass must not duplicate the already delivered part.
        await md.DirectiveRunner(
            db, executor=executor, worker_id="det-partial-2").run_due(
                now=now + 2001)
        part_msgs2 = [m for m in session.messages
                      if "Первая часть" in str(m.get("text") or "")]
        _check(checks, "partial_failure_no_duplicate_first_part",
               expected=1, actual=len(part_msgs2))

        # ── 7. many distinct useful steps are not truncated by a cap ─────
        g9 = await _issue_grant(db, now=now)
        many_steps = [
            {"action": "deliver", "text": f"Пункт цепочки номер {i}"}
            for i in range(1, 13)
        ]
        many = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT, steps=many_steps,
            trigger={"kind": "at", "at": now + 2100},
            grant_id=g9.grant_id, grant_generation=g9.generation,
            limits={"max_runs": 1}, expires_at=now + 3600,
            source_text="двенадцать пунктов", now=now)
        _check(checks, "long_chain_created", expected=True,
               actual=bool(many.ok))
        before = len(sent)
        runs_many = await md.DirectiveRunner(
            db, executor=executor, worker_id="det-many").run_due(
                now=now + 2101)
        run_many = next((r for r in runs_many if r.directive_id
                         == many.directive.directive_id),
                        md.DirectiveRunResult(False, reason_code="not_claimed"))
        many_sent = [x for x in sent[before:] if "Пункт цепочки" in x["text"]]
        _check(checks, "long_chain_all_distinct_parts_delivered",
               expected=12, actual=len(many_sent))
        _check(checks, "long_chain_completed",
               expected=True,
               actual=bool(run_many.ok
                           and run_many.state == md.STATE_COMPLETED))
    finally:
        safe_fetch.SafeFetcher.stream_to_file = original_stream
        await db.close()
    return {"section": "directives_media_events", "checks": checks}


async def section_scope_pricing() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg(chat_ids=(CHAT, CHAT2))
    cache = _IsolatedConfigCache(fake_pg, admin_id=OWNER)
    _install_env(cache, fake_pg)
    db = DatabaseService(str(_WORK_ROOT / "scope.sqlite"))
    await db.initialize()
    try:
        # ── A. dynamic scope catalog and enforcement ─────────────────────
        payload = await task_scope.admin_payload(CHAT)
        cat = payload.get("catalog") or {}
        tool_names = {t["name"] for t in cat.get("tools") or []}
        expected_tools = {
            "send_message", "send_media", "fetch_media",
            "resolve_participants", "get_parameters", "set_parameter",
            "get_behavior_modules", "set_behavior_module",
            "get_chat_analytics", "summarize_chat",
            "shop_service_request",
        }
        _check(checks, "scope_catalog_lists_canonical_universal_tools",
               expected=True,
               actual=expected_tools <= tool_names)
        params = {p["key"]: p for p in cat.get("params") or []}
        _check(checks, "scope_catalog_reads_current_param_catalog",
               expected=True,
               actual=("flags.slavik_catchall_enabled" in params
                       and params["flags.slavik_catchall_enabled"]
                       .get("available_write") is True))
        _check(checks, "scope_catalog_marks_price_critical_forbidden",
               expected=True,
               actual=(params.get("billing.image_pack_price_xtr", {})
                       .get("default_write") == "deny"
                       and params.get("billing.image_pack_price_xtr", {})
                       .get("task_delegation") == "forbidden"))
        modules = {m["id"] for m in cat.get("modules") or []}
        _check(checks, "scope_catalog_lists_canonical_modules",
               expected=True, actual={"summary", "media_download"} <= modules)

        # Dynamic registration appears automatically in the admin catalog and
        # dispatch stays server-authoritative; cleanup restores the registry.
        from services import capability_catalog as _catalog
        from services import tool_schemas as _ts
        async def _probe_handler(router, arguments, ctx):
            return json.dumps({"status": "ok", "echo": arguments.get("q")})
        decl = _catalog.CapabilityDeclaration(
            capability_id="accept_probe_cap", tool_name="accept_probe_tool",
            title="Acceptance probe", label="проба",
            schema={
                "type": "function",
                "function": {
                    "name": "accept_probe_tool",
                    "description": "Acceptance probe tool.",
                    "parameters": {
                        "type": "object",
                        "properties": {"q": {"type": "string"}},
                        "required": ["q"], "additionalProperties": False,
                    },
                },
            },
            auth_class="external_read", effect="read",
            output_types=("text",), idempotent=True, retryable=True,
            category="external_read", handler=_probe_handler)
        _catalog.register_capability(decl)
        try:
            dynamic_cat = task_scope.build_catalog()
            _check(checks, "scope_catalog_dynamic_new_declaration_appears",
                   expected=True,
                   actual=any(t["name"] == "accept_probe_tool"
                              for t in dynamic_cat.get("tools") or []))
            _check(checks, "tool_schema_dynamic_new_declaration_appears",
                   expected=True,
                   actual=any(t["function"]["name"] == "accept_probe_tool"
                              for t in _ts.TOOL_CALLING_TOOLS))
            rt = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
            out = json.loads(await rt.dispatch(
                "accept_probe_tool", {"q": "ping"},
                _task_ctx(user_id=OWNER)))
            _check(checks, "dynamic_declaration_dispatch_works",
                   expected="ok", actual=out.get("status"))
        finally:
            _catalog.unregister_capability("accept_probe_cap")
        _check(checks, "dynamic_declaration_unregistered_cleanly",
               expected=False,
               actual=any(t["name"] == "accept_probe_tool"
                          for t in task_scope.build_catalog().get("tools") or []))

        # Chat policy override denies one tool for task execution only.
        root = fake_pg.root(CHAT)
        ov = dict(root.get("overrides") or {})
        ov[task_scope.SETTING_KEY] = {
            "tools": {"send_message": "deny"}}
        await chat_params.set_chat_params(
            CHAT, {"overrides": ov}, pg=fake_pg,
            explicit_keys={task_scope.SETTING_KEY})
        res_chat = await task_scope.resolve(CHAT)
        res_other = await task_scope.resolve(CHAT2)
        _check(checks, "scope_chat_override_denies_send_message",
               expected=False,
               actual=res_chat.tool_decision("send_message").allowed)
        _check(checks, "scope_other_chat_unaffected",
               expected=True,
               actual=res_other.tool_decision("send_message").allowed)
        session = vts.VirtualTelegramSession(
            chat_id=CHAT, owner_id=OWNER, member_count=2,
            participants=(
                vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                        username="owner_test"),
                vts.VirtualParticipant(MEMBER, "member", first_name="Ирина",
                                        username="irina_test"),
            ), strict=True, clock={"now": NOW})
        bot = Bot("42:SUA-DET-SCOPE", session=session)
        rt = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        denied = await rt.dispatch(
            "send_message", {"text": "нельзя"}, ToolContext(
                CHAT, "q", bot=bot, user_id=MEMBER))
        # Direct ToolContext has no task marker and is not subject to task scope.
        _check(checks, "scope_only_applies_to_task_context",
               expected=True,
               actual=(json.loads(denied).get("status") == "success"))
        task_ctx = _task_ctx(user_id=MEMBER, chat_id=CHAT)
        task_ctx.bot = bot
        before_denied = len(session.messages)
        denied_task = await rt.dispatch(
            "send_message", {"text": "нельзя"}, task_ctx)
        _check(checks, "scope_task_context_denies_at_execution",
               expected=True,
               actual=("отклонено" in denied_task
                       or "denied" in denied_task))
        _check(checks, "scope_denied_tool_no_external_message",
               expected=0, actual=len(session.messages) - before_denied)
        # Stored policy cannot grant critical/forbidden params or tools.
        ov2 = dict(fake_pg.root(CHAT).get("overrides") or {})
        ov2[task_scope.SETTING_KEY] = {
            "params_write": {"billing.image_pack_price_xtr": "allow"},
            "tools": {"get_bot_health": "allow"},
        }
        await chat_params.set_chat_params(
            CHAT, {"overrides": ov2}, pg=fake_pg,
            explicit_keys={task_scope.SETTING_KEY})
        res_crit = await task_scope.resolve(CHAT)
        _check(checks, "stored_scope_cannot_allow_critical_param",
               expected=False,
               actual=res_crit.param_decision(
                   pc.get_by_pg_key("billing.image_pack_price_xtr"),
                   "write").allowed)
        _check(checks, "default_scope_denies_admin_health_tool",
               expected="tool_not_delegable",
               actual=res_other.tool_decision("get_bot_health").reason_code)
        crit_schema = {
            "type": "function",
            "function": {
                "name": "accept_probe_critical",
                "description": "Critical declaration probe.",
                "parameters": {"type": "object", "properties": {},
                               "additionalProperties": False},
            },
        }
        crit_decl = _catalog.CapabilityDeclaration(
            capability_id="accept_probe_critical",
            tool_name="accept_probe_critical", title="Critical probe",
            schema=crit_schema, auth_class="external_read", effect="read",
            category="external_read", critical=True, handler=_probe_handler)
        _catalog.register_capability(crit_decl)
        try:
            crit_res = await task_scope.resolve(CHAT)
            _check(checks, "stored_scope_cannot_allow_critical_capability",
                   expected=("capability_forbidden", False),
                   actual=(crit_res.tool_decision(
                       "accept_probe_critical").reason_code,
                       crit_res.tool_decision(
                           "accept_probe_critical").allowed))
        finally:
            _catalog.unregister_capability("accept_probe_critical")
        ov3 = dict(fake_pg.root(CHAT).get("overrides") or {})
        ov3.pop(task_scope.SETTING_KEY, None)
        await chat_params.set_chat_params(
            CHAT, {"overrides": ov3}, pg=fake_pg,
            explicit_keys={task_scope.SETTING_KEY})
        _check(checks, "scope_reset_restores_inherit",
               expected=True,
               actual=(await task_scope.resolve(CHAT))
               .tool_decision("send_message").allowed)

        # ── B. emergency stop blocks durable tool/delivery ───────────────
        from services.action_grants import engage_emergency_stop, scope_key_for
        grant = await _issue_grant(db, now=NOW)
        created = await md.create_directive(
            db, owner_user_id=OWNER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "Не должно уйти"}],
            trigger={"kind": "at", "at": NOW + 1},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            limits={"max_runs": 1}, expires_at=NOW + 3600,
            source_text="стоп-тест", now=NOW)
        _check(checks, "emergency_test_directive_created", expected=True,
               actual=bool(created.ok))
        await engage_emergency_stop(
            db, scope_key=scope_key_for(CHAT), reason="acceptance_stop",
            admin_verified=True, now=NOW)
        before_estop = len(session.messages)
        await md.DirectiveRunner(
            db, executor=md.build_tool_executor(
                rt, bot, db=db, now_fn=lambda: NOW + 1),
            worker_id="det-estop").run_due(now=NOW + 1)
        _check(checks, "emergency_stop_prevents_delivery", expected=0,
               actual=len(session.messages) - before_estop)
        final_estop = await md.get_directive(
            db, created.directive.directive_id)
        _check(checks, "emergency_stop_stops_directive", expected=True,
               actual=bool(final_estop and final_estop.state in (
                   md.STATE_STOPPED, md.STATE_CANCELLED)))
        # Release emergency stop so later scenarios/tests are unaffected.
        from services import action_grants as _ag
        release = getattr(_ag, "clear_emergency_stop", None)
        if callable(release):
            try:
                res_rel = release(
                    db, scope_key=scope_key_for(CHAT),
                    admin_verified=True, actor_source="accept",
                    expected_generation=(await _ag.control_generation(
                        db, scope_key_for(CHAT)) if hasattr(
                            _ag, "control_generation") else None))
                if hasattr(res_rel, "__await__"):
                    await res_rel
            except Exception:
                pass
    finally:
        await db.close()

    # ── C. canonical commercial price truthfulness ──────────────────────
    from services.shop_catalog import (
        OfferContext, ProductKey, ViewerContext)
    from services.shop_commercial_display import (
        FOR_YOU_FREE, offer_price_display)
    prices = {
        ProductKey.PERSONALITY: 40,
        ProductKey.TASK: 500,
        ProductKey.MODERATION: 200,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 750,
    }
    values: dict[str, Any] = {}
    for key in ProductKey:
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.enabled"] = True
        values[f"shop.products.{key.value}.price_xtr"] = int(prices[key])
    values["shop.products.image_generation.pack_size"] = 3
    catalog = test_catalog(values, chat_id=CHAT, migration_state="applied")

    def _offer(product: ProductKey, viewer: ViewerContext):
        target = None
        duration = None
        if product is ProductKey.MODERATION:
            target = {"capability": "kick", "needs_clarification": False,
                      "target_username": str(ALEX1)}
            duration = 3600
        elif product is ProductKey.PERSONALITY_VOTE:
            target = {"proposal": "новая личность"}
            duration = 3600
        elif product in (ProductKey.PERSONALITY, ProductKey.AVATAR):
            duration = 3600
        ctx = OfferContext(chat_id=CHAT, viewer=viewer, target=target)
        return catalog.evaluate(product, ctx, duration_seconds=duration)
    member_offer = _offer(ProductKey.TASK, ViewerContext(user_id=MEMBER))
    member_disp = offer_price_display(member_offer)
    _check(checks, "member_sees_real_configured_price",
           expected=(500, "paid", "500 ⭐", "500 ⭐", ""),
           actual=(member_offer.effective_price_xtr, member_disp.state,
                   member_disp.public_label, member_disp.payable_label,
                   member_disp.privilege_label))
    owner_offer = _offer(ProductKey.TASK, ViewerContext(
        user_id=OWNER, is_global_admin=True, global_admin_acl=True))
    owner_disp = offer_price_display(owner_offer)
    _check(checks, "owner_public_price_not_hidden_by_privilege",
           expected=(500, 0, "500 ⭐", "0 ⭐", FOR_YOU_FREE,
                     "privilege_free"),
           actual=(owner_offer.effective_price_xtr, owner_offer.price_xtr,
                   owner_disp.public_label, owner_disp.payable_label,
                   owner_disp.privilege_label, owner_disp.state))
    chat_admin_offer = _offer(ProductKey.TASK, ViewerContext(
        user_id=ADMIN_CHAT, is_chat_admin=True))
    _check(checks, "telegram_chat_admin_is_not_owner_free",
           expected=(500, 500, "500 ⭐", "500 ⭐", ""),
           actual=(chat_admin_offer.effective_price_xtr,
                   chat_admin_offer.price_xtr,
                   offer_price_display(chat_admin_offer).public_label,
                   offer_price_display(chat_admin_offer).payable_label,
                   offer_price_display(chat_admin_offer).privilege_label))
    # Owner quote does not mutate stored tariff / member quote.
    member_offer2 = _offer(ProductKey.TASK, ViewerContext(user_id=MEMBER))
    _check(checks, "owner_quote_does_not_change_member_price",
           expected=(500, 500),
           actual=(member_offer2.effective_price_xtr,
                   catalog.effective(ProductKey.TASK).price_xtr))

    # Explicit zero is truly free for all; no fake discount for owner.
    zero_values = dict(values)
    zero_values["shop.products.personality.price_xtr"] = 0
    zero_cat = test_catalog(zero_values, chat_id=CHAT,
                            migration_state="applied")
    zero_offer = zero_cat.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(
            user_id=OWNER, is_global_admin=True, global_admin_acl=True)),
        duration_seconds=3600)
    zero_disp = offer_price_display(zero_offer)
    _check(checks, "explicit_zero_is_free_owner_no_privilege_label",
           expected=("free", "Бесплатно", "Бесплатно", ""),
           actual=(zero_disp.state, zero_disp.public_label,
                   zero_disp.payable_label, zero_disp.privilege_label))
    # Missing price is unavailable, never implicit free.
    missing_values = {
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
    }
    missing_cat = test_catalog(missing_values, chat_id=CHAT,
                               migration_state="applied")
    missing_eff = missing_cat.effective(ProductKey.TASK)
    missing_offer = missing_cat.evaluate(
        ProductKey.TASK,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER)),
        duration_seconds=0)
    missing_disp = offer_price_display(missing_offer)
    _check(checks, "missing_price_is_not_free",
           expected=(True, False, "unavailable"),
           actual=(missing_eff.price_state.value in ("missing", "invalid"),
                   missing_offer.can_purchase, missing_disp.state))
    # Disabled product cannot be purchased (hidden from storefront surfaces).
    disabled_values = dict(values)
    disabled_values["shop.products.personality_vote.enabled"] = False
    disabled_cat = test_catalog(disabled_values, chat_id=CHAT,
                                migration_state="applied")
    disabled_offer = _offer(ProductKey.PERSONALITY_VOTE,
                            ViewerContext(user_id=MEMBER))
    # Evaluate against the disabled catalog explicitly.
    disabled_offer = disabled_cat.evaluate(
        ProductKey.PERSONALITY_VOTE,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
                     target={"proposal": "новая личность"}),
        duration_seconds=3600)
    _check(checks, "disabled_product_not_purchasable",
           expected=(False, False),
           actual=(disabled_cat.effective(
               ProductKey.PERSONALITY_VOTE).enabled,
               disabled_offer.can_purchase))
    # Moderation one-shot action has its own real price, not product default.
    mod_values = dict(values)
    mod_values["shop.products.moderation.pricing_mode"] = "fixed"
    mod_values["shop.products.moderation.price_xtr"] = 200
    mod_values["shop.moderation.actions.unmute.price_xtr"] = 123
    mod_cat = test_catalog(mod_values, chat_id=CHAT,
                           migration_state="applied")
    unmute_offer = mod_cat.evaluate(
        ProductKey.MODERATION,
        OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=MEMBER),
                     target={"action": "unmute", "target_user_id": ALEX1}),
        duration_seconds=0)
    _check(checks, "moderation_oneshot_uses_action_price",
           expected=123, actual=unmute_offer.effective_price_xtr)
    _check(checks, "moderation_oneshot_member_pays_action_price",
           expected=(123, 123, "123 ⭐"),
           actual=(unmute_offer.price_xtr,
                   offer_price_display(unmute_offer).public_price_xtr,
                   offer_price_display(unmute_offer).public_label))
    return {"section": "scope_pricing", "checks": checks}


async def main() -> int:
    started = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "task": "SHOP-UNIVERSAL-ACCEPT-F01-RECHECK",
        "kind": "independent-deterministic-combined-seams",
        "started_at": started,
        "candidate": {
            "commit": ARGS.commit,
            "base_commit": ARGS.base_commit,
            "tree": ARGS.tree,
            "product_code_version": str(getattr(
                _settings_module, "APP_VERSION",
                getattr(settings, "APP_VERSION", ""))),
        },
        "sections": [],
        "gaps": [],
    }
    try:
        sections = []
        for name, fn in (
            ("identity_aliases", section_identity_aliases),
            ("params_seams", section_params_seams),
            ("directives_media_events", section_directives_media_events),
            ("scope_pricing", section_scope_pricing),
        ):
            print(f"[section] {name}", flush=True)
            try:
                sections.append(await fn())
            except Exception as exc:
                sections.append({
                    "section": name,
                    "checks": [{
                        "name": "section_execution",
                        "expected": "ok", "actual": f"{type(exc).__name__}: {exc}",
                        "ok": False,
                        "traceback": traceback.format_exc(limit=12),
                    }],
                })
        result["sections"] = sections
        all_checks = [c for s in sections for c in s.get("checks", [])]
        result["summary"] = {
            "sections": len(sections),
            "checks_total": len(all_checks),
            "checks_passed": sum(1 for c in all_checks if c.get("ok")),
            "checks_failed": sum(1 for c in all_checks if not c.get("ok")),
            "failed_checks": [c.get("name") for c in all_checks
                              if not c.get("ok")],
        }
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
        if _OUTPUT_PATH is not None:
            out = _OUTPUT_PATH
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text + "\n", encoding="utf-8")
        else:
            print(text)
        print(json.dumps(result["summary"], ensure_ascii=False), flush=True)
        return 0 if result["summary"]["checks_failed"] == 0 else 1
    finally:
        if _OWNS_ROOT:
            os.chdir(_REPO_ROOT)
            shutil.rmtree(_WORK_ROOT, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
