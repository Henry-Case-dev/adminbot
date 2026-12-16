#!/usr/bin/env python3
"""Independent combined-seams acceptance for SHOP-UNIVERSAL-ACCEPT-FINAL-353.

Runs against the exact checked-out candidate tree with isolated temp SQLite,
simulated external Telegram/Stars/HTTP/LLM boundaries where required, and
real product handlers/services/stores.  Every check records expected/actual
from an independent oracle and is candidate-bound via commit/tree/hashes.

No production data, real Telegram, real Stars, or paid provider calls are used.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping


def _find_repo_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "bot.py").exists() and (candidate / "services").is_dir():
            return candidate
    raise RuntimeError("cannot locate product repository root")


_REPO_ROOT = _find_repo_root(Path(__file__).resolve().parent)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

ARGS = argparse.Namespace()


def _parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", default="")
    p.add_argument("--work-root", default="")
    p.add_argument("--commit", default="")
    p.add_argument("--base-commit", default="")
    p.add_argument("--tree", default="")
    p.add_argument("--sections", default="all")
    return p.parse_args()


ARGS = _parse_args()
_OUTPUT_PATH = (Path(ARGS.output).expanduser().resolve()
                if ARGS.output else None)
if ARGS.work_root:
    _WORK_ROOT = Path(ARGS.work_root).expanduser().resolve()
    _WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _OWNS_ROOT = False
else:
    _WORK_ROOT = Path(tempfile.mkdtemp(prefix="sua-combined-"))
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
    action_grants as grants,
    addressee_resolution,
    capability_registry as caps,
    chat_params,
    hot_config as hot,
    managed_directives as md,
    media_artifacts as ma,
    media_references as mr,
    native_media,
    shop_task_plan as stp,
    source_reader as sr,
    summary_aliases,
    task_scope,
)
from services.config_cache import ConfigCache, normalize_value  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.tool_router import ToolContext, ToolDeps, ToolRouter  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402

CHAT = int(vts.DEFAULT_CHAT)
CHAT2 = -1007777777777
CHAT3 = -1008888888888
OWNER = 9001
ADMIN_CHAT = 9002
MEMBER = 7001
MEMBER2 = 7002
ALEX1 = 5005
ALEX2 = 6003
SLAVIK = 55001
KOSTIK = 55002
OLYA = 55003
TARGET_NUMERIC = 5005
NOW = int(datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc).timestamp())
PNG = (b"\x89PNG\r\n\x1a\n" +
       b"SHOP-UNIVERSAL-ACCEPT-FINAL-353-DETERMINISTIC-PNG" * 8)
MEDIA_URL = "https://media.example.test/accept/combined.png"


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


# ── isolated ConfigCache / chat_params / PG boundary ─────────────────────────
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
    def __init__(self, chat_ids=(CHAT, CHAT2, CHAT3)) -> None:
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
            "gates": {}, "keys": {}, "perm_overrides": {}, "meta": {},
        }

    def update_profile(self, chat_id: int, root: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        ts = datetime.fromtimestamp(
            1734000000 + self._seq, tz=timezone.utc).isoformat()
        row = {"chat_id": int(chat_id), "updated_at": ts,
               "chat_params": json.dumps(root, ensure_ascii=False),
               "gates_opt_in": False}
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
            "global_admin": {"permissions": {"wildcard": True},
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
        self.calls.append({"tool": name, "arguments": arguments,
                           "parsed": parsed if isinstance(parsed, dict) else None,
                           "result": text[:12000]})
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


def _task_ctx(*, user_id: int = MEMBER, chat_id: int = CHAT,
              query: str = "выполни поручение") -> ToolContext:
    ctx = ToolContext(chat_id, query, bot=None, user_id=int(user_id))
    directive_ctx = SimpleNamespace(
        directive_id="md_parent", order_id="order_parent",
        owner_user_id=int(user_id), chat_id=int(chat_id), grant_id="",
        free_task=True, targets={"kind": "free_task"})
    assert task_scope.attach_directive_context(ctx, directive_ctx)
    return ctx


# ── Section A: alias config contracts + moderation/task consumers ────────────
# minimal external-boundary doubles for the real moderation intake stack
class _ModBot:
    id = 42
    character_name = "Базовичок"

    def __init__(self, *, usernames=None):
        self.invoices = []
        self.usernames = dict(usernames or {})

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=1)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$invoice"

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup")

    async def get_chat_member_count(self, chat_id):
        return 5

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == self.id:
            return SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_manage_chat=True, is_anonymous=False,
                user=User(id=self.id, is_bot=True, first_name="Adminbot"))
        return SimpleNamespace(
            status="member", is_member=True,
            user=SimpleNamespace(
                id=uid, username=self.usernames.get(uid, f"u{uid}"),
                first_name=f"У{uid}", last_name="", is_bot=False))


class _ModAccess:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot, ViewerContext
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


class _ModSlot:
    async def slot_state(self, **_kwargs):
        from services.shop_context import SlotState
        return SlotState(True)


class _ModVote:
    async def available(self, chat_id):
        return True


class _ModGrants:
    available = True

    def __init__(self):
        self.issued = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        return SimpleNamespace(ok=True, reason_code="")


class _ModQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue(self, order, grant_id):
        self.jobs.append((order.order_id, grant_id))
        return f"job:{order.order_id}"


class _ModLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if callable(self.payload):
            return self.payload(messages)
        return self.payload


class _ModerationStack:
    def __init__(self, path: Path, *, aliases=None, payload="{}", usernames=None):
        # Each intake stack gets an isolated config layer so injected aliases
        # or an empty alias map are the actual product config source.
        _m_pg = _FakePg(chat_ids=(CHAT,))
        _m_cache = _IsolatedConfigCache(_m_pg, admin_id=OWNER)
        _install_env(_m_cache, _m_pg)
        from services import action_grants as _unused  # noqa: F401
        from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
        from services.shop_context import ShopContextProvider
        from services.shop_execution import ShopEffectRegistry
        from services.shop_moderation_intake import ShopModerationIntake
        from services.shop_orders import OrderService
        from services.shop_service import ShopPaymentService
        from services.shop_store import SQLiteShopStore
        from services.shop_votes import ShopVoteStore
        path.parent.mkdir(parents=True, exist_ok=True)
        now_dt = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
        self.now_ts = int(now_dt.timestamp())
        self.shop_store = SQLiteShopStore(str(path))
        self.catalog = ShopCatalog(settings=MappingSettings({
            "shop.products.moderation.price_xtr": 75,
            "shop.products.personality_vote.price_xtr": 150,
        }))
        self.orders = OrderService(self.shop_store, self.catalog,
                                   reservation_ttl=timedelta(minutes=15))
        self.vote_store = ShopVoteStore(str(path),
                                        now_fn=lambda: self.now_ts)
        self.bot = _ModBot(usernames=usernames)
        self.grants = _ModGrants()
        self.effects = ShopEffectRegistry()
        for product in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
            self.effects.register(product, lambda *a, **k: "ok")
        provider = ShopContextProvider(
            catalog=self.catalog, access_port=_ModAccess(),
            slot_port=_ModSlot(), vote_port=_ModVote(),
            effects=self.effects, now_fn=lambda: now_dt)
        self.service = ShopPaymentService(
            order_service=self.orders, catalog=self.catalog,
            ledger=self.shop_store, bot=self.bot,
            execution_queue=_ModQueue(), grant_port=self.grants,
            secret=b"combined-accept-secret-0123456789",
            now_fn=lambda: now_dt, context_provider=provider)
        self.llm = _ModLLM(payload)
        self.intake = ShopModerationIntake(
            store=self.vote_store, service=self.service, llm=self.llm,
            now_fn=lambda: self.now_ts, db=None, aliases=aliases)

    def close(self):
        self.vote_store.close()
        self.shop_store.close()


async def section_alias_consumers() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg()
    global_aliases = {
        str(ALEX1): "Лёха", str(ALEX2): "Лёха",
        str(SLAVIK): "Славик", str(KOSTIK): "Костик",
        str(OLYA): "Оля",
    }
    cache = _IsolatedConfigCache(
        fake_pg, admin_id=OWNER,
        values={"limits.summary_aliases": json.dumps(
            global_aliases, ensure_ascii=False)})
    _install_env(cache, fake_pg)
    db = DatabaseService(str(_WORK_ROOT / "combined_identity.sqlite"))
    await db.initialize()
    try:
        await _seed_directory(db, CHAT, [
            (OWNER, "Владелец", "", "owner_test"),
            (MEMBER, "Ирина", "", "irina_test"),
            (ALEX1, "Алексей", "Петров", "alex_old"),
            (ALEX2, "Алексей", "Петров", "alex_sidorov"),
            (SLAVIK, "Вячеслав", "Славянов", "slav_old"),
            (KOSTIK, "Константин", "", "kost_test"),
            (OLYA, "Ольга", "", "olya_test"),
        ])
        await _seed_directory(db, CHAT2, [
            (OWNER, "Владелец", "", "owner_test"),
            (MEMBER, "Ирина", "", "irina_test"),
            (ALEX1, "Алексей", "Петров", "alex_petrov"),
            (ALEX2, "Алексей", "Петров", "alex_sidorov"),
            (SLAVIK, "Вячеслав", "Славянов", "slav_renamed"),
        ])
        # Real username rename keeps the same identity row.
        await db.upsert_tg_identity(
            SLAVIK, username="slav_renamed", first_name="Вячеслав",
            last_name="Славянов", is_bot=False, source="virtual_sim",
            now=NOW + 10)
        await db.upsert_tg_identity(
            ALEX1, username="alex_petrov", first_name="Алексей",
            last_name="Петров", is_bot=False, source="virtual_sim",
            now=NOW + 10)
        # Chat-specific overrides via canonical chat_params writer.
        for cid, mapping in (
            (CHAT, {str(ALEX1): "Лёш", str(SLAVIK): "Слава",
                    str(OLYA): "Оленька"}),
            (CHAT2, {str(MEMBER): "Ирочка"}),
            (CHAT3, {str(ALEX1): ""}),  # empty value must not suppress global
        ):
            root = fake_pg.root(cid)
            overrides = dict(root.get("overrides") or {})
            overrides["limits.summary_aliases"] = json.dumps(
                mapping, ensure_ascii=False)
            await chat_params.set_chat_params(
                cid, {"overrides": overrides}, pg=fake_pg,
                explicit_keys={"limits.summary_aliases"})
        cp_cache = chat_params.get_chat_params_cache()
        if cp_cache is not None and hasattr(cp_cache, "invalidate_all"):
            cp_cache.invalidate_all()

        r1 = await summary_aliases.build_alias_resolver(CHAT)
        r2 = await summary_aliases.build_alias_resolver(CHAT2)
        r3 = await summary_aliases.build_alias_resolver(CHAT3)
        _check(checks, "alias_global_chat_merge_chat1", expected={
            str(ALEX1): "Лёш", str(ALEX2): "Лёха", str(SLAVIK): "Слава",
            str(KOSTIK): "Костик", str(OLYA): "Оленька"}, actual=r1.aliases)
        _check(checks, "alias_chat2_isolated", expected={
            str(ALEX1): "Лёха", str(ALEX2): "Лёха", str(SLAVIK): "Славик",
            str(KOSTIK): "Костик", str(OLYA): "Оля", str(MEMBER): "Ирочка"},
               actual=r2.aliases)
        _check(checks, "alias_empty_chat_override_inherits_global",
               expected="Лёха", actual=r3.aliases.get(str(ALEX1)))
        _check(checks, "alias_scope_report_merged", expected="merged",
               actual=r1.scope_report.get("scope"))

        # Live alias configuration change is picked up without code changes.
        # (Data-driven aliases, not a phrase-to-action table.)
        dynamic_global = dict(global_aliases)
        dynamic_global[str(MEMBER2)] = "Новичок"
        await cache.set("limits.summary_aliases",
                        json.dumps(dynamic_global, ensure_ascii=False),
                        "limits")
        r_dyn = await summary_aliases.build_alias_resolver(CHAT2)
        _check(checks, "alias_runtime_config_addition_applied",
               expected="Новичок",
               actual=r_dyn.aliases.get(str(MEMBER2)))

        roster1 = await addressee_resolution.build_roster(
            chat_id=CHAT, db=db, aliases=r1.aliases, now_ts=NOW + 20)
        _check(checks, "alias_unique_lesh_5005", expected=[ALEX1],
               actual=[c.user_id for c in roster1.find_exact("Лёш")])
        _check(checks, "alias_chat_shadows_global_lyoha", expected=[ALEX2],
               actual=[c.user_id for c in roster1.find_exact("Лёха")])
        _check(checks, "alias_duplicate_display_name_ambiguous",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(c.user_id for c in
                             roster1.find_exact("Алексей Петров")))
        _check(checks, "alias_username_current", expected=[ALEX1],
               actual=[c.user_id for c in roster1.find_exact("@alex_petrov")])
        _check(checks, "alias_renamed_username_new", expected=[SLAVIK],
               actual=[c.user_id for c in roster1.find_exact("@slav_renamed")])
        _check(checks, "alias_renamed_username_old_gone", expected=[],
               actual=[c.user_id for c in roster1.find_exact("@slav_old")])
        roster2 = await addressee_resolution.build_roster(
            chat_id=CHAT2, db=db, aliases=r2.aliases, now_ts=NOW + 20)
        _check(checks, "alias_chat2_ambiguous_global_alias",
               expected=sorted([ALEX1, ALEX2]),
               actual=sorted(c.user_id for c in roster2.find_exact("Лёха")))
        _check(checks, "alias_chat2_no_chat1_alias", expected=[],
               actual=[c.user_id for c in roster2.find_exact("Лёш")])

        # Canonical tool consumer: ToolRouter.resolve_participants.
        router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
        ctx1 = ToolContext(CHAT, "кто Лёш", user_id=MEMBER, bot=None)
        out_alias = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Лёш"}, ctx1))
        _check(checks, "tool_alias_resolves_uid", expected=ALEX1,
               actual=(out_alias.get("candidate") or {}).get("user_id"))
        out_amb = json.loads(await router.dispatch(
            "resolve_participants", {"query": "Алексей Петров"}, ctx1))
        _check(checks, "tool_duplicate_name_ambiguous", expected="ambiguous",
               actual=out_amb.get("status"))
        out_num = json.loads(await router.dispatch(
            "resolve_participants", {"query": str(SLAVIK)}, ctx1))
        _check(checks, "tool_numeric_id_resolves", expected=SLAVIK,
               actual=(out_num.get("candidate") or {}).get("user_id"))

        # Task planner event-author consumer: alias resolves to uid, ambiguity
        # is refused (repairable), unresolved is refused.
        base_plan = {
            "steps": [{"action": "deliver", "text": "слушаю"}],
            "trigger": {"kind": "event", "event": "message",
                        "author": "Лёха"},
            "limits": {"max_runs": 3}, "expires_at": NOW + 7200,
        }
        val_alias = stp.validate_plan(base_plan, allowed_tools=[], now=NOW,
                                     timezone="Europe/Moscow", roster=roster1,
                                     author_user_id=OWNER)
        _check(checks, "task_plan_event_author_chat_alias_resolves",
               expected=(True, ALEX2),
               actual=(val_alias.ok, (val_alias.plan or {}).get(
                   "trigger", {}).get("user_id")),
               detail={"detail": val_alias.detail})
        amb_plan = copy.deepcopy(base_plan)
        amb_plan["trigger"]["author"] = "Алексей Петров"
        val_amb = stp.validate_plan(amb_plan, allowed_tools=[], now=NOW,
                                    timezone="Europe/Moscow", roster=roster1,
                                    author_user_id=OWNER)
        _check(checks, "task_plan_event_author_ambiguous_refused",
               expected=(False, stp.REASON_TRIGGER_INVALID),
               actual=(val_amb.plan is not None, val_amb.reason))
        missing_plan = copy.deepcopy(base_plan)
        missing_plan["trigger"]["author"] = "Неизвестный"
        val_missing = stp.validate_plan(missing_plan, allowed_tools=[], now=NOW,
                                        timezone="Europe/Moscow", roster=roster1,
                                        author_user_id=OWNER)
        _check(checks, "task_plan_event_author_unresolved_refused",
               expected=(False, stp.REASON_TRIGGER_INVALID),
               actual=(val_missing.plan is not None, val_missing.reason))

        # Moderation consumer: server alias layer resolves the target and
        # ambiguity/unresolved never create an order.
        # Positive alias resolution uses alias-only roster (p1 is the alias
        # uid), proving alias config is the source of identity.
        payload_ref = json.dumps({
            "capability": "mute", "duration_seconds": 86400,
            "target_ref": "p1", "needs_clarification": False})
        stack = _ModerationStack(
            _WORK_ROOT / "mod_alias.db",
            aliases={str(ALEX2): "Лёха"}, payload=payload_ref)
        try:
            out = await stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="Заткнуть Лёху на день", reply=None)
            _check(checks, "moderation_alias_target_confirmed",
                   expected=(smi_status("preview"), ALEX2, 86400),
                   actual=(out.status,
                           (out.preview.get("intent") or {}).get("target_user_id"),
                           (out.preview.get("intent") or {}).get("duration_seconds")),
                   detail={"text": out.text[:200], "reason": out.reason})
            _check(checks, "moderation_alias_no_order_before_confirm",
                   expected=[], actual=stack.orders.store.list_by_user(MEMBER))
        finally:
            stack.close()

        stack_noalias = _ModerationStack(
            _WORK_ROOT / "mod_noalias.db", aliases=None, payload=payload_ref)
        try:
            out_no = await stack_noalias.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="Заткнуть Лёху на день", reply=None)
            _check(checks, "moderation_without_alias_does_not_invent_target",
                   expected=True,
                   actual=(out_no.status != smi_status("preview")
                           and not stack_noalias.orders.store.list_by_user(MEMBER)))
        finally:
            stack_noalias.close()

        # Ambiguous alias: two users share alias -> clarification, no order.
        amb_alias_stack = _ModerationStack(
            _WORK_ROOT / "mod_ambiguous.db",
            aliases={str(ALEX1): "Лёха", str(ALEX2): "Лёха"},
            payload=json.dumps({
                "capability": "mute", "duration_seconds": 3600,
                "target_mention": "Лёха", "needs_clarification": False}))
        try:
            out_amb = await amb_alias_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="Заткнуть Лёху на час", reply=None)
            _check(checks, "moderation_ambiguous_alias_clarifies_no_order",
                   expected=(smi_status("clarification"), []),
                   actual=(out_amb.status,
                           amb_alias_stack.orders.store.list_by_user(MEMBER)),
                   detail={"text": (out_amb.text or out_amb.question or "")[:300],
                           "reason": out_amb.reason})
        finally:
            amb_alias_stack.close()

        # Sequential clarifications preserve agreed target/action.
        def seq_payload(messages):
            req = _request_text(messages)
            if "на час" in req:
                return json.dumps({
                    "capability": None, "duration_seconds": 3600,
                    "needs_clarification": False})
            return json.dumps({
                "capability": "ban", "duration_seconds": None,
                "indefinite": False, "needs_clarification": True,
                "question": "На какой срок?"})

        seq_stack = _ModerationStack(
            _WORK_ROOT / "mod_seq.db", aliases=None, payload=seq_payload)
        try:
            reply = _reply_target(ALEX2, 77, "alex_sidorov", "Алексей")
            first = await seq_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="Забань его навсегда?", reply=reply)
            _check(checks, "moderation_seq_clarification_requested",
                   expected=smi_status("clarification"),
                   actual=first.status,
                   detail={"question": first.question})
            answer = await seq_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="на час", session_id=first.session_id)
            stored = seq_stack.vote_store.session(first.session_id)
            intent = (stored.intent or {}) if stored else {}
            _check(checks, "moderation_seq_answer_keeps_ban_3600_target",
                   expected=(smi_status("preview"), "ban", 3600, ALEX2, []),
                   actual=(answer.status,
                           intent.get("capability"),
                           intent.get("duration_seconds"),
                           intent.get("target_user_id"),
                           seq_stack.orders.store.list_by_user(MEMBER)),
                   detail={"text": (answer.text or "")[:200],
                           "reason": answer.reason})
        finally:
            seq_stack.close()

        # Edit target keeps action and term, no order.
        def edit_payload(messages):
            return json.dumps({
                "capability": "mute", "duration_seconds": 86400,
                "target_ref": "reply", "needs_clarification": False})

        edit_stack = _ModerationStack(
            _WORK_ROOT / "mod_edit.db", aliases=None, payload=edit_payload,
            usernames={ALEX2: "alina"})
        try:
            first = await edit_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="Заткнуть Алексея на день",
                reply=_reply_target(ALEX1, 77, "alex_petrov", "Алексей"))
            edited = await edit_stack.intake.edit_field(
                user_id=MEMBER, chat_id=CHAT, session_id=first.session_id,
                field="target", text="нет, Алину",
                reply=_reply_target(ALEX2, 88, "alina", "Алина"))
            stored = edit_stack.vote_store.session(first.session_id)
            intent = (stored.intent or {}) if stored else {}
            _check(checks, "moderation_edit_target_keeps_action_term_session",
                   expected=(smi_status("preview"), first.session_id,
                             "mute", 86400, ALEX2, []),
                   actual=(edited.status, edited.session_id,
                           intent.get("capability"),
                           intent.get("duration_seconds"),
                           intent.get("target_user_id"),
                           edit_stack.orders.store.list_by_user(MEMBER)),
                   detail={"text": (edited.text or "")[:200],
                           "reason": edited.reason})
        finally:
            edit_stack.close()

        # Unresolved username refuses without asking again for action/term.
        unres_stack = _ModerationStack(
            _WORK_ROOT / "mod_unresolved.db", aliases=None,
            payload=json.dumps({
                "capability": "mute", "duration_seconds": 3600,
                "target_username": "nobody_here",
                "needs_clarification": False}))
        try:
            out_unres = await unres_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text="замьютить @nobody_here на час", reply=None)
            question = str(out_unres.question or out_unres.text or "").lower()
            _check(checks, "moderation_unresolved_username_clarifies",
                   expected=True,
                   actual=(out_unres.status == smi_status("clarification")
                           and "nobody_here" in question
                           and "какое действие" not in question
                           and "на какой срок" not in question
                           and not unres_stack.orders.store.list_by_user(MEMBER)),
                   detail={"question": out_unres.question,
                           "text": (out_unres.text or "")[:200],
                           "reason": out_unres.reason})
        finally:
            unres_stack.close()

        # Numeric Telegram ID is formal identifier, verified by server/bot.
        num_stack = _ModerationStack(
            _WORK_ROOT / "mod_numeric.db", aliases=None,
            payload=json.dumps({
                "capability": "mute", "duration_seconds": 3600,
                "target_username": str(TARGET_NUMERIC),
                "needs_clarification": False}),
            usernames={TARGET_NUMERIC: "alex_petrov"})
        try:
            out_num = await num_stack.intake.describe(
                user_id=MEMBER, chat_id=CHAT, product_key="moderation",
                text=f"замьютить {TARGET_NUMERIC} на час", reply=None)
            _check(checks, "moderation_numeric_id_resolves_target",
                   expected=(smi_status("preview"), TARGET_NUMERIC),
                   actual=(out_num.status,
                           (out_num.preview.get("intent") or {}).get(
                               "target_user_id")),
                   detail={"text": (out_num.text or "")[:200],
                           "reason": out_num.reason})
        finally:
            num_stack.close()
    finally:
        await db.close()
    return {"section": "alias_consumers", "checks": checks}


def smi_status(name: str) -> str:
    from services import shop_moderation_intake as smi
    return getattr(smi, "STATUS_" + name.upper())


def _reply_target(user_id: int, message_id: int, username: str, name: str):
    from services.shop_moderation_intent import ReplyTarget
    return ReplyTarget(user_id=user_id, username=username, name=name,
                       message_id=message_id)


def _request_text(messages) -> str:
    content = ""
    if messages and isinstance(messages[-1], Mapping):
        content = str(messages[-1].get("content") or "")
    marker = "Просьба пользователя:"
    return content.rsplit(marker, 1)[-1].strip() if marker in content else content


# ── Section B: universal repeated-photo task + media kinds ──────────────────
PHOTO_TASK_TEXT = (
    "Бот, теперь ты 7 дней отправляешь эту фотографию в ответ на каждое "
    "сообщение указанного участника")


async def _issue_directive_grant(db: DatabaseService, *, chat: int = CHAT,
                                 owner: int = OWNER, now: int = NOW,
                                 ttl: int = 10 * 86400) -> Any:
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat, capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="combined-order-" + uuid.uuid4().hex,
        ttl_seconds=ttl, now=now)
    assert result.issued and result.grant is not None, result
    return result.grant


async def section_photo_repeat() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    fake_pg = _FakePg()
    cache = _IsolatedConfigCache(
        fake_pg, admin_id=OWNER,
        values={"limits.summary_aliases": json.dumps(
            {str(SLAVIK): "Слава"}, ensure_ascii=False)})
    _install_env(cache, fake_pg)
    db_path = _WORK_ROOT / "photo_repeat.sqlite"
    db = DatabaseService(str(db_path))
    await db.initialize()
    media_root = _WORK_ROOT / "photo_repeat_artifacts"
    media_root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(media_root)
    for attr in ("_ARTIFACT_ROOT", "_DEFAULT_ROOT"):
        if hasattr(ma, attr):
            try:
                setattr(ma, attr, media_root)
            except Exception:
                pass
    session = vts.VirtualTelegramSession(
        chat_id=CHAT, owner_id=OWNER, member_count=3, participants=(
            vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                   username="owner_test"),
            vts.VirtualParticipant(SLAVIK, "member", first_name="Вячеслав",
                                   username="slav_renamed"),
            vts.VirtualParticipant(MEMBER, "member", first_name="Ирина",
                                   username="irina_test"),
        ), strict=True, clock={"now": NOW})
    bot = Bot("42:COMBINED-PHOTO-REPEAT", session=session)
    try:
        await _seed_directory(db, CHAT, [
            (OWNER, "Владелец", "", "owner_test"),
            (SLAVIK, "Вячеслав", "Славянов", "slav_renamed"),
            (MEMBER, "Ирина", "", "irina_test"),
        ])
        resolver = await summary_aliases.build_alias_resolver(CHAT)
        roster = await addressee_resolution.build_roster(
            chat_id=CHAT, db=db, aliases=resolver.aliases, now_ts=NOW)
        # Real attached photo persistence from a synthetic Telegram message.
        session.register_file("fid-combined-photo", PNG,
                              file_path="photos/combined_photo.png",
                              mime="image/png")
        photo_msg = Message(
            message_id=500,
            date=datetime.fromtimestamp(NOW, tz=timezone.utc),
            chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=OWNER, is_bot=False, first_name="Владелец"),
            caption="эта фотография",
            photo=[PhotoSize(file_id="fid-combined-photo",
                             file_unique_id="uniq-combined-photo",
                             width=64, height=64)])
        refs = await mr.persist_message_media_async(
            CHAT, photo_msg, bot=bot, db=db, download=True)
        _check(checks, "attached_photo_persisted_durable_public_ref",
               expected=True,
               actual=(len(refs) == 1 and refs[0]["stored"] is True
                       and refs[0]["kind"] == "photo"
                       and str(refs[0]["asset_id"]).startswith("med_")
                       and "file_id" not in refs[0]),
               detail=refs)
        asset_id = refs[0]["asset_id"] if refs else ""
        artifact = ma.load_artifact(asset_id, chat_id=CHAT)
        _check(checks, "attached_photo_bytes_roundtrip",
               expected=PNG, actual=artifact.path.read_bytes() if artifact else None)

        # Deterministic plan fixture at the LLM boundary (provider unavailable
        # in this container); it exercises the real generic plan validation,
        # durable directive and external delivery code, not a phrase handler.
        plan_raw = {
            "steps": [{
                "action": "deliver",
                "media": {"asset_id": asset_id},
                "reply_to": {"$ref": "event.message_id"},
            }],
            "trigger": {"kind": "event", "event": "message",
                        "author": "Слава"},
            "limits": {},
            "expires_at": NOW + 7 * 86400,
        }
        val = stp.validate_plan(
            plan_raw, allowed_tools=[], now=NOW, timezone="Europe/Moscow",
            roster=roster, author_user_id=OWNER, media_refs=refs)
        _check(checks, "photo_plan_validates_alias_author_and_asset",
               expected=True,
               actual=(val.ok and (val.plan or {}).get("trigger", {}).get(
                   "user_id") == SLAVIK
                   and (val.plan or {}).get("steps", [{}])[0].get("media") ==
                   {"asset_id": asset_id}),
               detail={"reason": val.reason, "detail": val.detail})
        invented = copy.deepcopy(plan_raw)
        invented["steps"][0]["media"] = {"asset_id": "med_" + "f" * 32}
        val_inv = stp.validate_plan(
            invented, allowed_tools=[], now=NOW, timezone="Europe/Moscow",
            roster=roster, author_user_id=OWNER, media_refs=refs)
        _check(checks, "photo_plan_rejects_invented_asset",
               expected=True,
               actual=(val_inv.plan is None and val_inv.repairable
                       and "asset_id" in str(val_inv.detail)))
        class_plan = copy.deepcopy(plan_raw)
        class_plan["trigger"]["author"] = "Лёха"
        val_unknown = stp.validate_plan(
            class_plan, allowed_tools=[], now=NOW, timezone="Europe/Moscow",
            roster=roster, author_user_id=OWNER, media_refs=refs)
        _check(checks, "photo_plan_rejects_unknown_author",
               expected=(None, stp.REASON_TRIGGER_INVALID),
               actual=(val_unknown.plan, val_unknown.reason))

        # No special handler / phrase table for the natural example.
        needle = "7 дней отправляешь"
        hits = []
        for sub in ("services", "handlers", "web", "config", "filters", "tools"):
            base = _REPO_ROOT / sub
            if not base.exists():
                continue
            for path in base.rglob("*.py"):
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                if needle in text or "эту фотографию в ответ на каждое" in text:
                    hits.append(str(path.relative_to(_REPO_ROOT)))
        _check(checks, "no_hardcoded_photo_repeat_phrase_handler",
               expected=[], actual=hits)

        if val.ok:
            grant = await _issue_directive_grant(db)
            created = await md.create_directive(
                db, owner_user_id=OWNER, chat_id=CHAT,
                steps=val.plan["steps"], trigger=val.plan["trigger"],
                grant_id=grant.grant_id,
                grant_generation=grant.generation,
                limits=val.plan.get("limits") or {},
                targets=val.plan.get("targets"),
                expires_at=val.plan.get("expires_at"),
                source_text=PHOTO_TASK_TEXT, now=NOW)
            _check(checks, "photo_repeat_directive_created", expected=True,
                   actual=bool(created.ok),
                   detail={"reason": created.reason_code})
            d_id = created.directive.directive_id if created.directive else ""
            sent: list[dict[str, Any]] = []

            async def _text_sender(chat_id, text, reply_to=None):
                kwargs = {}
                if reply_to is not None:
                    kwargs["reply_to_message_id"] = int(reply_to)
                await bot.send_message(int(chat_id), str(text), **kwargs)
                sent.append({"chat_id": int(chat_id), "text": str(text),
                             "reply_to": reply_to})
                return True

            router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
            executor = md.build_tool_executor(
                router, bot, sender=_text_sender, db=db,
                now_fn=lambda: NOW)
            media_events = [
                (NOW + 10, 2001, SLAVIK, "первое сообщение"),
                (NOW + 20, 2002, MEMBER, "чужое сообщение"),
                (NOW + 30, 2003, SLAVIK, "второе сообщение"),
            ]
            for ts, mid, uid, text in media_events:
                event = {
                    "event_key": f"msg:{CHAT}:{mid}:message",
                    "kind": "message", "kinds": ["message"],
                    "chat_id": CHAT, "user_id": uid, "message_id": mid,
                    "has_media": False, "media_kind": "", "reply_to_bot": False,
                    "text": text,
                }
                await md.notify_event(db, event, now=ts)
                await md.DirectiveRunner(
                    db, executor=executor,
                    worker_id=f"photo-run-{mid}").run_due(now=ts)
            # Duplicate update must not duplicate delivery.
            await md.notify_event(db, {
                "event_key": f"msg:{CHAT}:2001:message",
                "kind": "message", "kinds": ["message"],
                "chat_id": CHAT, "user_id": SLAVIK, "message_id": 2001,
                "has_media": False, "media_kind": "", "reply_to_bot": False,
                "text": "первое сообщение",
            }, now=NOW + 35)
            await md.DirectiveRunner(
                db, executor=executor, worker_id="photo-dup").run_due(
                    now=NOW + 35)
            delivered = list(session.media_sent)
            replies = sorted(int(m.get("reply_to_message_id") or 0)
                             for m in delivered)
            _check(checks, "photo_delivered_only_to_target_messages_once",
                   expected=[2001, 2003], actual=replies,
                   detail=[{"reply": m.get("reply_to_message_id"),
                            "kind": m.get("kind"), "sha": m.get("sha256")}
                           for m in delivered])
            _check(checks, "photo_deliveries_are_exact_attached_bytes",
                   expected=[PNG, PNG], actual=[m.get("data") for m in delivered])
            _check(checks, "other_member_message_no_delivery",
                   expected=False,
                   actual=any(int(m.get("reply_to_message_id") or 0) == 2002
                              for m in delivered))

            # Process-like restart: new DB handle, new executor/runner.
            await db.close()
            db = DatabaseService(str(db_path))
            await db.initialize()
            router = _RecordingRouter(ToolDeps(search=None, memory=None, db=db))
            executor = md.build_tool_executor(
                router, bot, sender=_text_sender, db=db,
                now_fn=lambda: NOW)
            ts_restart = NOW + 3 * 86400
            await md.notify_event(db, {
                "event_key": f"msg:{CHAT}:2004:message",
                "kind": "message", "kinds": ["message"],
                "chat_id": CHAT, "user_id": SLAVIK, "message_id": 2004,
                "has_media": False, "media_kind": "", "reply_to_bot": False,
                "text": "после перезапуска",
            }, now=ts_restart)
            await md.DirectiveRunner(
                db, executor=executor, worker_id="photo-restart").run_due(
                    now=ts_restart)
            after_restart = list(session.media_sent)
            _check(checks, "photo_repeat_resumes_after_restart_on_target",
                   expected=True,
                   actual=(len(after_restart) == 3
                           and after_restart[-1].get("reply_to_message_id") == 2004
                           and after_restart[-1].get("data") == PNG))
            # After 7-day expiry no further deliveries.
            ts_expired = NOW + 7 * 86400 + 60
            await md.DirectiveRunner(
                db, executor=executor, worker_id="photo-expire").run_due(
                    now=ts_expired)
            await md.notify_event(db, {
                "event_key": f"msg:{CHAT}:2005:message",
                "kind": "message", "kinds": ["message"],
                "chat_id": CHAT, "user_id": SLAVIK, "message_id": 2005,
                "has_media": False, "media_kind": "", "reply_to_bot": False,
                "text": "после срока",
            }, now=ts_expired + 1)
            await md.DirectiveRunner(
                db, executor=executor, worker_id="photo-after-expiry").run_due(
                    now=ts_expired + 1)
            final_doc = await md.get_directive(db, d_id)
            _check(checks, "photo_repeat_stops_after_seven_days",
                   expected=(3, md.STATE_EXPIRED),
                   actual=(len(session.media_sent),
                           final_doc.state if final_doc else None))

        # Kind-first delivery through canonical media_send + simulator.
        from services import media_send
        kinds_cases = [
            ("photo", "image/png"), ("document", "image/png"),
            ("animation", "image/png"), ("voice", "audio/ogg"),
            ("video_note", "video/mp4"), ("audio", "audio/ogg"),
            ("video", "image/png"),
        ]
        for kind, mime in kinds_cases:
            before = len(session.media_sent)
            await media_send.send_media_asset(
                bot, CHAT, content=PNG + kind.encode(), mime=mime,
                kind=kind, filename=f"k.{kind}", reply_to=777)
            got = session.media_sent[before:]
            _check(checks, f"media_kind_first_{kind}",
                   expected=(1, kind, 777),
                   actual=(len(got), got[0].get("kind") if got else None,
                           got[0].get("reply_to_message_id") if got else None))
        # Public descriptors across all supported kinds hide raw file_id.
        from services import media_send as _ms  # noqa: F401
        for kind in ("photo", "video", "voice", "video_note", "audio",
                     "document"):
            desc = mr.normalize_media_descriptor({
                "kind": kind, "file_id": f"secret-{kind}-file-id",
                "file_unique_id": f"uniq-{kind}", "size": 123,
                "message_id": 555,
            })
            public = mr.public_descriptor(desc)
            _check(checks, f"media_descriptor_{kind}_public_no_file_id",
                   expected=(kind, True),
                   actual=(public.get("kind"),
                           "secret-" not in json.dumps(public)
                           and "file_id" not in public))
    finally:
        await db.close()
    return {"section": "photo_repeat", "checks": checks}


# ── Section C: prompt library HTTP + checkup final prompt contour ────────────
async def section_prompt_checkup_http() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    _prev_cwd = os.getcwd()
    os.chdir(_REPO_ROOT)  # create_app mounts relative web/ directory
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from tests.test_evol016_prompt_activation import FactoryEdition
    from tests.test_prompt_library_inheritance_01 import (
        _ChatPgConn, _PgChatJournal, _ChatPgConn as _CPg,
    )
    from tests.test_webapp_api import _FakePg as _ApiFakePg, _hdr, ADMIN_ID
    from services import prompt_factory as pf
    from services import prompt_registry as pr
    from services import prompt_release_policy as prp
    from services import prompt_readback
    from services import chat_params as cp_mod
    from services import hot_config as hc_mod
    from services.config_cache import ConfigCache
    from web.api import routes as routes_mod
    from web.app import create_app

    BLOCK = "summary.base.narrator"
    KEY = "prompts.summary_narrator_system_prompt"
    CHAT_A = -1009101
    CHAT_B = -1009102
    FACTORY_A = "ЗАВОДСКАЯ A (combined acceptance).\n"
    G_GLOBAL_1 = "ГЛОБАЛЬНАЯ 1 (combined acceptance): рассказчик.\n"
    G_GLOBAL_2 = "ГЛОБАЛЬНАЯ 2 (combined acceptance): обновлено.\n"
    G_LOCAL_A = "ЛОКАЛЬНАЯ A (combined acceptance): своя версия.\n"
    G_LOCAL_A2 = "ЛОКАЛЬНАЯ A2 (combined acceptance): вторая.\n"
    mp = MonkeyPatch()
    edition = FactoryEdition(mp)
    edition.set_edition(BLOCK, "narrator-a", FACTORY_A)
    env = None
    client = None
    original_prompt_journal = routes_mod._prompt_journal
    original_default_journal = prp.default_journal
    try:
        mp.setattr("web.api.deps.settings",
                   SimpleNamespace(API_TOKEN="123456:TEST_TOKEN_FOR_API_TESTS"))
        conn = _ChatPgConn(
            role_rows=[
                {"role_name": "admin", "permissions": {"wildcard": True},
                 "is_custom": False},
                {"role_name": "user", "permissions": {}, "is_custom": False},
            ],
            admin_rows=[
                {"telegram_id": ADMIN_ID, "role_name": "admin",
                 "added_by": None,
                 "created_at": "2026-12-15T00:00:00+00:00"},
            ],
        )
        conn.ensure_profile(CHAT_A)
        conn.ensure_profile(CHAT_B)
        cache = ConfigCache(pg=_ApiFakePg(conn), retry_attempts=1, retry_delay=0)
        journal = _PgChatJournal(conn, cache)
        routes_mod._prompt_journal = lambda cache_: journal
        prp.default_journal = lambda cache_: journal
        chat_cache = cp_mod.ChatParamsCache(cache.pg)
        cp_mod.set_chat_params_cache(chat_cache)
        hc_mod.set_config_cache(cache)
        client = TestClient(create_app(cache))
        client.__enter__()
        await prp.apply_release(
            cache, release_id="combined-accept-cutover", store=journal,
            blocks=[BLOCK])
        env = SimpleNamespace(client=client, conn=conn, cache=cache,
                              journal=journal, chat_cache=chat_cache)

        def hdr_chat(chat_id, user_id=ADMIN_ID):
            return {**_hdr(user_id), "X-Chat-Id": str(chat_id)}

        def token(chat_id):
            return env.conn.profiles[int(chat_id)]["updated_at"]

        def override(chat_id, key=KEY):
            return (env.conn.profiles[int(chat_id)].get("overrides") or {}).get(key)

        def versions(key, chat_id):
            r = env.client.get(f"/api/prompts/{key}/versions",
                               headers=hdr_chat(chat_id))
            return r

        # Save global + chat override via real HTTP API.
        r = env.client.post("/api/config", json={"items": [
            {"key": KEY, "value": G_GLOBAL_1}]}, headers=_hdr(ADMIN_ID))
        _check(checks, "prompt_http_save_global", expected=200,
               actual=r.status_code, detail=r.text[:300])
        r = env.client.post(
            "/api/config",
            json={"items": [{"key": KEY, "value": G_LOCAL_A}],
                  "updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        _check(checks, "prompt_http_save_chat_override",
               expected=(200, G_LOCAL_A),
               actual=(r.status_code, override(CHAT_A)),
               detail=r.text[:300])
        v = versions(KEY, CHAT_A).json()
        local_rev = v.get("effective_revision_id")
        _check(checks, "prompt_http_versions_chat_override_source",
               expected=("chat_override", "matched"),
               actual=(v.get("effective_origin"), v.get("effective_status")))

        # Inherit global through real DELETE /api/config/chat/{key}.
        r = env.client.delete(
            f"/api/config/chat/{KEY}",
            params={"expected_updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        body = r.json() if r.status_code == 200 else {}
        _check(checks, "prompt_http_inherit_global_removes_override",
               expected=(200, "chat_inherit_reset", True, None),
               actual=(r.status_code, body.get("journal"),
                       body.get("inherits_global"), override(CHAT_A)),
               detail=r.text[:400])
        v2 = versions(KEY, CHAT_A).json()
        _check(checks, "prompt_http_inherit_effective_global_history_kept",
               expected=(True, True),
               actual=(
                   v2.get("effective_origin") == "global"
                   and env.cache.get(KEY) == G_GLOBAL_1
                   and local_rev in {x.get("revision_id") for x in
                                     (v2.get("revisions") or [])},
                   any(e.get("kind") == "chat_inherit_reset"
                       for e in (v2.get("activations") or []))))
        # Change global: inheriting chat follows automatically, no copy.
        r = env.client.post("/api/config", json={"items": [
            {"key": KEY, "value": G_GLOBAL_2}]}, headers=_hdr(ADMIN_ID))
        v3 = versions(KEY, CHAT_A).json()
        _check(checks, "prompt_http_inherit_follows_new_global",
               expected=(200, "global", G_GLOBAL_2, None),
               actual=(r.status_code, v3.get("effective_origin"),
                       env.cache.get(KEY), override(CHAT_A)))

        # Restore local version from history -> local override only.
        r = env.client.post(
            f"/api/prompts/{KEY}/activate",
            json={"revision_id": local_rev,
                  "expected_updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        _check(checks, "prompt_http_restore_history_local_only",
               expected=(200, True, G_LOCAL_A, G_GLOBAL_2),
               actual=(r.status_code, (r.json() if r.status_code == 200 else {}).get("applied"),
                       override(CHAT_A), env.cache.get(KEY)),
               detail=r.text[:400])
        v4 = versions(KEY, CHAT_A).json()
        _check(checks, "prompt_http_restored_origin_chat_override",
               expected=("chat_override", "matched"),
               actual=(v4.get("effective_origin"), v4.get("effective_status")))

        # Concurrent edit conflict (stale optimistic token) -> 409 no write.
        stale = token(CHAT_A)
        r_new = env.client.post(
            "/api/config",
            json={"items": [{"key": KEY, "value": G_LOCAL_A2}],
                  "updated_at": stale},
            headers=hdr_chat(CHAT_A))
        r_conf = env.client.delete(
            f"/api/config/chat/{KEY}",
            params={"expected_updated_at": stale},
            headers=hdr_chat(CHAT_A))
        _check(checks, "prompt_http_conflict_409_preserves_newer_override",
               expected=(200, 409, G_LOCAL_A2),
               actual=(r_new.status_code, r_conf.status_code,
                       override(CHAT_A)),
               detail=r_conf.text[:300])

        # Chat B remains independent.
        r = env.client.post(
            "/api/config",
            json={"items": [{"key": KEY, "value": "ЛОКАЛЬНАЯ B."}],
                  "updated_at": token(CHAT_B)},
            headers=hdr_chat(CHAT_B))
        _check(checks, "prompt_http_chat_b_isolated",
               expected=(200, "chat_override", "ЛОКАЛЬНАЯ B.", G_LOCAL_A2),
               actual=(r.status_code,
                       versions(KEY, CHAT_B).json().get("effective_origin"),
                       override(CHAT_B), override(CHAT_A)))

        # Reopen / process-like restart over same durable stores.
        cache2 = ConfigCache(pg=_ApiFakePg(env.conn), retry_attempts=1,
                             retry_delay=0)
        client2 = TestClient(create_app(cache2))
        client2.__enter__()
        try:
            chat_params2 = cp_mod.ChatParamsCache(cache2.pg)
            cp_mod.set_chat_params_cache(chat_params2)
            hc_mod.set_config_cache(cache2)
            r = client2.get(f"/api/prompts/{KEY}/versions",
                            headers=hdr_chat(CHAT_A))
            v5 = r.json()
            _check(checks, "prompt_http_reopen_restart_state_persisted",
                   expected=(200, "chat_override", G_LOCAL_A2),
                   actual=(r.status_code, v5.get("effective_origin"),
                           override(CHAT_A)))
        finally:
            client2.__exit__(None, None, None)
        # Restore the active caches after the separate restart app instance.
        cp_mod.set_chat_params_cache(chat_cache)
        hc_mod.set_config_cache(cache)

        # Checkup contour: saved chat/global prompt -> resolver -> system ->
        # final model answer (no final-text substitution by the service).
        CHECKUP_KEY = "prompts.checkup_system_prompt"
        CHECKUP_GLOBAL = ("ГЛОБАЛЬНЫЙ ЧЕКАП COMBINED.\n"
                          "ОБЪЁМ: не больше {max_symbols} символов.")
        CHECKUP_GLOBAL_2 = ("ГЛОБАЛЬНЫЙ ЧЕКАП COMBINED 2.\n"
                            "ОБЪЁМ: не больше {max_symbols} символов.")
        CHECKUP_CHAT = ("ЧАТОВЫЙ ЧЕКАП COMBINED.\n"
                        "ОБЪЁМ: не больше {max_symbols} символов.")
        r = env.client.post("/api/config", json={"items": [
            {"key": CHECKUP_KEY, "value": CHECKUP_GLOBAL}]},
            headers=_hdr(ADMIN_ID))
        r2 = env.client.post(
            "/api/config",
            json={"items": [{"key": CHECKUP_KEY, "value": CHECKUP_CHAT}],
                  "updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        _check(checks, "checkup_prompt_http_saved_global_and_chat",
               expected=(200, 200, CHECKUP_CHAT),
               actual=(r.status_code, r2.status_code,
                       override(CHAT_A, CHECKUP_KEY)))

        from services import checkup_service as svc_mod
        mp2 = MonkeyPatch()
        mp2.setattr(svc_mod, "speech_owner_block",
                    (lambda _chat_id: asyncio.sleep(0, result="")))
        mp2.setattr(svc_mod.CheckupService, "_apply_outbound_style",
                    staticmethod(lambda text, chat_id: asyncio.sleep(
                        0, result=text)))

        class _CaptureCheckupLLM:
            def __init__(self, answer):
                self.answer = answer
                self.messages = []

            async def generate(self, messages, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return self.answer

        async def run_checkup(chat_id, answer="ФИНАЛЬНЫЙ ОТВЕТ МОДЕЛИ COMBINED."):
            llm = _CaptureCheckupLLM(answer)
            telemetry: dict = {}
            service = svc_mod.CheckupService(llm, db=None, memory=None,
                                              metrics_enabled=False)
            result = await service.checkup(
                "логи проверки", False, chat_id=chat_id,
                telemetry=telemetry)
            first = llm.messages[0]
            system = (first[0]["content"] if isinstance(first, list)
                      else first["content"])
            return system, result, telemetry

        max_symbols = str(hc_mod.get("limits.checkup_max_symbols", 3000))
        system_a, result_a, tel_a = await run_checkup(CHAT_A)
        _check(checks, "checkup_chat_saved_prompt_used_verbatim",
               expected=(True, "chat", "chat", True),
               actual=(system_a.startswith(
                           CHECKUP_CHAT.replace("{max_symbols}", max_symbols)),
                       tel_a.get("prompt_source"), tel_a.get("prompt_layer"),
                       result_a == "ФИНАЛЬНЫЙ ОТВЕТ МОДЕЛИ COMBINED."))
        # Inherit global for CHAT_A, global change must reach next checkup.
        r = env.client.delete(
            f"/api/config/chat/{CHECKUP_KEY}",
            params={"expected_updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        system_i, result_i, tel_i = await run_checkup(CHAT_A)
        _check(checks, "checkup_after_inherit_uses_global_not_stale_cache",
               expected=(200, True, "global", True),
               actual=(r.status_code, system_i.startswith(
                           CHECKUP_GLOBAL.replace("{max_symbols}", max_symbols)),
                       tel_i.get("prompt_source"),
                       "ЧАТОВЫЙ ЧЕКАП" not in system_i))
        r = env.client.post("/api/config", json={"items": [
            {"key": CHECKUP_KEY, "value": CHECKUP_GLOBAL_2}]},
            headers=_hdr(ADMIN_ID))
        system_g2, _, tel_g2 = await run_checkup(CHAT_A)
        _check(checks, "checkup_new_global_applies_after_inherit",
               expected=(200, True, "global"),
               actual=(r.status_code, system_g2.startswith(
                           CHECKUP_GLOBAL_2.replace("{max_symbols}", max_symbols)),
                       tel_g2.get("prompt_source")))
        # Restore local checkup version -> chat prompt again, global unchanged.
        checkup_local_rev = None
        vr = versions(CHECKUP_KEY, CHAT_A)
        # history revision was recorded before inherit
        hist = env.journal.revisions
        for rev_id, rev in hist.items():
            if rev.block_id == "checkup.base.system" and rev.body == CHECKUP_CHAT:
                checkup_local_rev = rev_id
                break
        if checkup_local_rev:
            r = env.client.post(
                f"/api/prompts/{CHECKUP_KEY}/activate",
                json={"revision_id": checkup_local_rev,
                      "expected_updated_at": token(CHAT_A)},
                headers=hdr_chat(CHAT_A))
            system_r, _, tel_r = await run_checkup(CHAT_A)
            _check(checks, "checkup_restore_local_version_reapplied",
                   expected=(200, True, "chat"),
                   actual=(r.status_code, system_r.startswith(
                               CHECKUP_CHAT.replace("{max_symbols}", max_symbols)),
                           tel_r.get("prompt_source")),
                   detail=r.text[:300])
        else:
            _check(checks, "checkup_restore_local_version_reapplied",
                   expected=True, actual=False,
                   detail={"error": "local checkup revision not found in journal"})
        # Tool path final text is the model's text, tool payload not dumped.
        from services.checkup_prompts import CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM
        from services.llm_client import LLMChatResult, LLMToolCall

        class _ToolCapture:
            def __init__(self, answers):
                self.answers = list(answers)
                self.messages = []
                self.tool_schemas = []

            async def generate_chat(self, messages, *, tools=None, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                self.tool_schemas.append(copy.deepcopy(tools))
                return self.answers.pop(0)

            async def generate(self, messages, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return self.answers.pop(0)

        class _CaptureRouter:
            def __init__(self):
                self.calls = []

            async def dispatch(self, name, arguments, ctx):
                self.calls.append((name, dict(arguments or {})))
                return '{"status":"ok","raw_field":"DO_NOT_DUMP_MARKER"}'

        final_text = "Финальный текст по-своему: причина названа."
        tool_llm = _ToolCapture([
            LLMChatResult(content=None, tool_calls=[LLMToolCall(
                id="c1", name="inspect_runtime",
                arguments=json.dumps({"probe": "logs.window"}))],
                finish_reason="tool_calls"),
            LLMChatResult(content=final_text, tool_calls=None,
                          finish_reason="stop"),
        ])
        router_c = _CaptureRouter()
        runtime = {
            "router": router_c,
            "ctx": SimpleNamespace(chat_id=CHAT_A, user_id=ADMIN_ID),
            "schemas": [{"type": "function",
                         "function": {"name": "inspect_runtime"}},
                        {"type": "function",
                         "function": {"name": "read_source_code"}}],
            "correlation_id": "combined-checkup",
        }
        telemetry_t: dict = {}
        svc_t = svc_mod.CheckupService(tool_llm, db=None, memory=None,
                                       metrics_enabled=False)
        result_t = await svc_t.checkup(
            "логи", False, chat_id=CHAT_A, telemetry=telemetry_t,
            tool_runtime=runtime)
        sys_t = tool_llm.messages[0][0]["content"]
        _check(checks, "checkup_tool_loop_keeps_saved_prompt_and_authorial_text",
               expected=True,
               actual=(CHECKUP_CHAT.replace("{max_symbols}", max_symbols)
                       in sys_t
                       and CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM in sys_t
                       and "Окончательное сообщение пиши по действующему "
                           "системному промпту" in sys_t
                       and "Форма отчёта:" not in sys_t
                       and router_c.calls == [("inspect_runtime",
                                                {"probe": "logs.window"})]
                       and result_t == final_text
                       and "DO_NOT_DUMP_MARKER" not in result_t),
               detail={"result": result_t, "calls": router_c.calls,
                       "telemetry": {k: telemetry_t.get(k) for k in (
                           "research_calls", "research_status",
                           "prompt_source", "prompt_layer")}})
        mp2.undo()
    finally:
        if client is not None:
            try:
                client.__exit__(None, None, None)
            except Exception:
                pass
        routes_mod._prompt_journal = original_prompt_journal
        prp.default_journal = original_default_journal
        cp_mod.set_chat_params_cache(None)
        hc_mod.set_config_cache(None)
        pr.set_release_policy_active(False)
        pr.set_retired_blocks(())
        pf._HISTORY_FROZEN = False
        pr.reset_cache()
        routes_mod._PROMPT_OP_RESULTS.clear()
        mp.undo()
        os.chdir(_prev_cwd)
    return {"section": "prompt_checkup_http", "checks": checks}


# ── Section D: self-code / P0 routing / backup / residual limits ─────────────
async def section_provider_selfcode_backup_residual() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    # 1. Own-code retrieval via real SourceReader/ToolRouter over real repo.
    identity = {
        "target": "self", "repo": sr.DEFAULT_REPO_ORIGIN, "ref": "a" * 40,
        "ref_source": "deployed_sha", "deployed_sha": "a" * 40,
        "checkout_sha": "a" * 40, "deployed_matches_checkout": True,
        "local_source_verification": "verified_deployed", "dirty": False,
        "conflict": [], "manifest_stale": False,
        "manifest_stale_reason": "", "identity_error": "", "note": "",
        "source": "local", "verification": "verified_deployed",
        "version_verified": True, "files_only": False,
        "selection_reason": "", "source_note": "",
    }
    source_record = {
        "usable": True, "root": str(_REPO_ROOT),
        "expected_origin": sr.DEFAULT_REPO_ORIGIN, "identity": identity,
    }

    class _NoRemote:
        name = sr.PROVIDER_GITHUB
        uses_auth = False
        calls: list[str] = []

        async def search_repos(self, query, *, limit=5):
            self.calls.append("search")
            return []

        async def resolve_repo(self, owner, repo):
            self.calls.append("resolve_repo")
            return None

    original_self_identity = sr.resolve_self_repo_identity
    sr.resolve_self_repo_identity = lambda: dict(identity)
    original_budget = sr.budget_limits_enforced
    async def _budgets_off(chat_id=None):
        return False
    sr.budget_limits_enforced = _budgets_off
    try:
        provider = sr.LocalSnapshotProvider(
            _REPO_ROOT, repo_origin=sr.DEFAULT_REPO_ORIGIN,
            identity_reader=lambda _root: dict(identity),
            source=source_record)
        remote = _NoRemote()
        reader = sr.SourceReader(provider=remote, local_provider=provider,
                                 repo_origin=sr.DEFAULT_REPO_ORIGIN)
        router = ToolRouter(ToolDeps(search=None, memory=None, aliases=None,
                                     source_reader=reader))
        ctx = ToolContext(CHAT, "посмотри в своём коде", user_id=OWNER)

        async def call(args):
            return json.loads(await router._read_source_code(args, ctx))

        payload = await call({
            "operation": "read", "target": "self",
            "query": "Бот, посмотри в своём коде, как устроена работа с "
                     "памятью, и коротко расскажи",
            "search_terms": ["memory", "database", "history"],
            "follow": False,
        })
        _check(checks, "self_code_natural_own_query_reads_real_repo",
               expected=True,
               actual=(payload.get("status") == sr.STATUS_OK
                       and payload.get("provider") == sr.PROVIDER_LOCAL
                       and payload.get("verified") is True
                       and payload.get("network_calls") == 0
                       and remote.calls == []
                       and bool(payload.get("path"))
                       and (_REPO_ROOT / str(payload.get("path"))).is_file()),
               detail={k: payload.get(k) for k in (
                   "status", "reason", "path", "provider", "verified",
                   "network_calls", "line_range")})
        # Named symbol retrieval remains precise and local.
        payload_sym = await call({
            "operation": "read", "target": "self",
            "query": "save_smart_message",
            "search_terms": ["save_smart_message"],
            "follow": False,
        })
        _check(checks, "self_code_named_symbol_local_verified",
               expected=True,
               actual=(payload_sym.get("status") == sr.STATUS_OK
                       and "save_smart_message" in str(payload_sym.get("snippet") or "")
                       and payload_sym.get("provider") == sr.PROVIDER_LOCAL
                       and payload_sym.get("network_calls") == 0),
               detail={k: payload_sym.get(k) for k in (
                   "status", "reason", "path", "verified", "network_calls")})
        # Denied path remains denied even for target=self.
        payload_secret = await call({
            "operation": "read", "target": "self", "path": ".env",
            "follow": False,
        })
        _check(checks, "self_code_denied_env_not_read",
               expected=True,
               actual=(payload_secret.get("status") != sr.STATUS_OK
                       and "SECRET" not in str(payload_secret.get("snippet") or "")),
               detail={k: payload_secret.get(k) for k in (
                   "status", "reason", "path", "provider")})
    finally:
        sr.resolve_self_repo_identity = original_self_identity
        sr.budget_limits_enforced = original_budget

    # 2. P0 provider capability / error taxonomy (no hardcoded provider host).
    from services import provider_routing as routing
    import httpx

    class _Settings:
        def __getattr__(self, name):
            return ""

    st = _Settings()
    st.LLM_BASE_URL = "https://chat-main.example/v1"
    st.EMBEDDING_BASE_URL = "https://apinet-embed.example/v1"
    st.LLM_FALLBACK_BASE_URL = "https://apinet-embed.example/v1"
    hot_values = {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.embedding_base_url": "https://apinet-embed.example/v1",
        "models.llm_fallback_base_url": "https://apinet-embed.example/v1",
    }
    hot_get = lambda key, default="": hot_values.get(key, default)
    caps_map = routing.configured_endpoint_capabilities(
        hot_get=hot_get, settings_obj=st)
    _check(checks, "p0_embedding_only_apinet_classified",
           expected=(True, "embedding_only_endpoint"),
           actual=("https://apinet-embed.example/v1" in caps_map["embedding"],
                   routing.chat_capability_denial(
                       "https://apinet-embed.example/v1",
                       hot_get=hot_get, settings_obj=st)))
    _check(checks, "p0_explicit_chat_endpoint_allowed",
           expected=None,
           actual=routing.chat_capability_denial(
               "https://chat-main.example/v1", hot_get=hot_get,
               settings_obj=st))
    info_402 = routing.classify_provider_error(
        402, body='{"error":{"code":"insufficient_balance","message":"no money"}}')
    info_403q = routing.classify_provider_error(
        403, body='{"error":{"code":"insufficient_user_quota","message":"quota"}}')
    info_403a = routing.classify_provider_error(
        403, body='{"error":{"code":"invalid_api_key","message":"bad key"}}')
    info_429 = routing.classify_provider_error(
        429, body='{"error":{"code":"rate_limit","message":"slow down"}}')
    _check(checks, "p0_error_taxonomy_402_403_429", expected={
        "402": (routing.CATEGORY_INSUFFICIENT_BALANCE, False),
        "403quota": (routing.CATEGORY_INSUFFICIENT_QUOTA, False),
        "403auth": (routing.CATEGORY_AUTH, False),
        "429": (routing.CATEGORY_RATE_LIMIT, True),
    }, actual={
        "402": (info_402.category, info_402.retryable),
        "403quota": (info_403q.category, info_403q.retryable),
        "403auth": (info_403a.category, info_403a.retryable),
        "429": (info_429.category, info_429.retryable),
    })
    ra = routing.parse_retry_after(httpx.Headers({"Retry-After": "30"}))
    _check(checks, "p0_retry_after_honored", expected=True,
           actual=ra is not None and 0 < float(ra) <= 30.0,
           detail={"retry_after": ra})

    # 3. Backup logic (isolated SQLite; no production backup).
    import sqlite3
    import services.memory_backup as mb
    import services.disk_retention as dr
    bdir = _WORK_ROOT / "backup_check"
    bdir.mkdir(parents=True, exist_ok=True)
    live = bdir / "live.db"
    conn = sqlite3.connect(str(live))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t(v) VALUES ('payload')")
    conn.execute("PRAGMA user_version = 65")
    conn.commit()
    conn.close()
    live_before = _sha256(live)
    backup_dir = bdir / "backups"
    created = mb.create_current_snapshot_sync(
        live, backup_dir=backup_dir, purpose="daily", compression="none")
    decision, result = mb.ensure_release_backup(
        live, release_class="code-only", old_code_schema_compatible=True,
        backup_dir=backup_dir, purpose="deploy")
    copies = sorted(p.name for p in backup_dir.iterdir()
                    if p.is_file() and dr.is_full_db_backup_name(p.name))
    _check(checks, "backup_code_only_reuses_existing_single_copy",
           expected=(False, True, True, True, [created.path.name], live_before),
           actual=(decision.requires_fresh_snapshot,
                   decision.requires_existing_verified_backup,
                   result.reused if result else None,
                   result.path == created.path if result else None,
                   copies, _sha256(live)))
    refused_dir = bdir / "backups_empty"
    refused = False
    try:
        mb.ensure_release_backup(
            live, release_class="code-only",
            old_code_schema_compatible=True, backup_dir=refused_dir,
            purpose="deploy")
    except mb.SnapshotError:
        refused = True
    _check(checks, "backup_code_only_without_snapshot_refuses_new_copy",
           expected=True, actual=refused)

    # 4. Residual limits: long goal preserved + 30 distinct steps delivered.
    from services import direct_l1 as l1
    long_goal = ("Подробный анализ переписки за длинный период с выводами, "
                 "именами, ссылками и продолжением " * 8 +
                 "ХВОСТ_ЦЕЛИ_COMBINED")
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "final_goal": "  " + long_goal,
        "free_task": {"needed": True, "kind": "analysis",
                      "goal": long_goal,
                      "capabilities": [f"c{i}" for i in range(25)]}})
    _check(checks, "residual_long_goal_and_capability_list_not_capped",
           expected=True,
           actual=(plan is not None and plan.final_goal is not None
                   and "ХВОСТ_ЦЕЛИ_COMBINED" in plan.final_goal
                   and plan.free_task is not None
                   and "ХВОСТ_ЦЕЛИ_COMBINED" in plan.free_task.goal
                   and len(plan.free_task.capabilities) == 25),
           detail={"goal_len": len(plan.final_goal) if plan else None,
                   "caps": len(plan.free_task.capabilities)
                   if plan and plan.free_task else None})

    # 30 distinct useful steps in one directive must all deliver.
    fake_pg = _FakePg()
    cache = _IsolatedConfigCache(fake_pg, admin_id=OWNER)
    _install_env(cache, fake_pg)
    db2 = DatabaseService(str(_WORK_ROOT / "residual_directive.sqlite"))
    await db2.initialize()
    session2 = vts.VirtualTelegramSession(
        chat_id=CHAT, owner_id=OWNER, member_count=2,
        participants=(
            vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                   username="owner_test"),
            vts.VirtualParticipant(SLAVIK, "member", first_name="Вячеслав",
                                   username="slav_renamed"),
        ), strict=True, clock={"now": NOW})
    bot2 = Bot("42:COMBINED-RESIDUAL", session=session2)
    sent2: list[dict[str, Any]] = []

    async def _sender2(chat_id, text, reply_to=None):
        kwargs = {}
        if reply_to is not None:
            kwargs["reply_to_message_id"] = int(reply_to)
        await bot2.send_message(int(chat_id), str(text), **kwargs)
        sent2.append({"chat_id": int(chat_id), "text": str(text)})
        return True
    try:
        grant2 = await _issue_directive_grant(db2)
        steps30 = [{"action": "deliver", "text": f"Полезный шаг {i}"}
                   for i in range(1, 31)]
        created2 = await md.create_directive(
            db2, owner_user_id=OWNER, chat_id=CHAT, steps=steps30,
            trigger={"kind": "at", "at": NOW + 5},
            grant_id=grant2.grant_id,
            grant_generation=grant2.generation,
            limits={"max_runs": 1}, expires_at=NOW + 3600,
            source_text="тридцать шагов", now=NOW)
        router2 = _RecordingRouter(ToolDeps(search=None, memory=None, db=db2))
        executor2 = md.build_tool_executor(
            router2, bot2, sender=_sender2, db=db2, now_fn=lambda: NOW)
        run2 = await md.DirectiveRunner(
            db2, executor=executor2, worker_id="residual-30").run_due(
                now=NOW + 6)
        delivered30 = [x for x in sent2 if "Полезный шаг" in x["text"]]
        _check(checks, "residual_30_distinct_steps_all_delivered",
               expected=(True, 30),
               actual=(bool(created2.ok), len(delivered30)),
               detail={"state": [r.state for r in run2
                                 if r.directive_id ==
                                 (created2.directive.directive_id
                                  if created2.directive else "")]})
    finally:
        await db2.close()
    return {"section": "provider_selfcode_backup_residual", "checks": checks}


# ── Section E: checkout lifecycle / isolation / unusable / active metadata ───
async def section_checkout_lifecycle() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    from datetime import datetime, timedelta, timezone
    from handlers import shop_panel as panel_handler
    from services import shop_panel as panel_module
    from services.shop_catalog import ProductKey
    from services.shop_panel_store import (
        PANEL_SESSION_TTL, SQLitePanelDraftStore, resolve_panel_session_ttl,
    )
    from services.shop_votes import DEFAULT_SESSION_TTL_SECONDS
    from tests.test_shop_panel import (
        BUYER, CHAT as PCHAT, NOW as P_NOW, OTHER, FakeMessage,
        settings_values, make_stack,
    )
    from tests.test_shop_checkout_lifecycle_ux_2026_12_15 import (
        _clocked_stack, _direct_plan, _snapshot, _start_personality,
    )
    try:
        _check(checks, "checkout_default_wait_180s_shared_setting",
               expected=(180, timedelta(seconds=180)),
               actual=(DEFAULT_SESSION_TTL_SECONDS, PANEL_SESSION_TTL))
        tmp = _WORK_ROOT / "checkout_independent"
        tmp.mkdir(parents=True, exist_ok=True)
        stack, store, clock = _clocked_stack(tmp, durable=True)
        try:
            session = await _start_personality(stack)
            token = session.token
            started = clock[0]
            _check(checks, "checkout_session_created_with_180s_deadline",
                   expected=started + timedelta(seconds=180),
                   actual=store.by_token_any(token).expires_at)
            # Plain chat/other participant does not extend or consume.
            clock[0] = started + timedelta(seconds=120)
            plain = FakeMessage("просто болтаю", bot=stack.bot, message_id=901)
            foreign = FakeMessage("чужое", user_id=OTHER, bot=stack.bot,
                                  message_id=902)
            r_plain = await panel_handler._shop_panel_pending_input(plain)
            r_foreign = await panel_handler._shop_panel_pending_input(foreign)
            unchanged = store.by_token_any(token)
            _check(checks, "checkout_plain_and_foreign_do_not_extend",
                   expected=(False, False,
                             started + timedelta(seconds=180)),
                   actual=(r_plain, r_foreign, unchanged.expires_at))
            # Buyer answer renews and moves stage.
            answer = FakeMessage("Спокойный экскурсовод", bot=stack.bot,
                                 message_id=903)
            # Mark as reply to current card to be recognized as answer.
            card_id = unchanged.session_message_id or unchanged.panel_message_id
            answer.reply_to_message = SimpleNamespace(message_id=card_id)
            consumed = await panel_handler._shop_panel_pending_input(answer)
            renewed = store.by_token_any(token)
            _check(checks, "checkout_buyer_answer_renews_wait",
                   expected=(True, "awaiting_content_confirm",
                             clock[0] + timedelta(seconds=180)),
                   actual=(consumed, renewed.stage, renewed.expires_at))
            # Expire via existing sweep: terminal, card edited, no invoice/order.
            clock[0] += timedelta(seconds=181)
            sweep = await panel_handler.sweep_shop_windows(now=clock[0])
            expired = store.by_token_any(token)
            _check(checks, "checkout_sweep_expires_terminal_no_order",
                   expected=("expired", [], []),
                   actual=(expired.stage, stack.store.list_by_user(BUYER),
                           stack.bot.invoices),
                   detail={"sweep": sweep})
            # Stale callback cannot revive expired session.
            from tests.test_shop_panel import FakeCallback
            cb = FakeCallback(f"sp:c:{token}", bot=stack.bot)
            await panel_handler.shop_panel_callback(cb)
            still = store.by_token_any(token)
            _check(checks, "checkout_stale_callback_never_revives",
                   expected=("expired", [], []),
                   actual=(still.stage, stack.store.list_by_user(BUYER),
                           stack.bot.invoices))
            # New start is a fresh session not the expired one.
            fresh = await _start_personality(stack)
            _check(checks, "checkout_new_start_fresh_token",
                   expected=(True, True),
                   actual=(fresh.token != token,
                           store.by_token_any(token).stage == "expired"))
            # Cancel + late result ignored silently.
            old_binding = _snapshot()
            cancel = FakeCallback(f"sp:x:{fresh.token}", bot=stack.bot)
            await panel_handler.shop_panel_callback(cancel)
            late = FakeMessage("Поздний результат", bot=stack.bot,
                               message_id=904)
            stale_plan = _direct_plan(description="Поздний результат",
                                      binding=old_binding)
            handled = await panel_handler.execute_service_request(
                stale_plan, late)
            _check(checks, "checkout_late_result_after_cancel_ignored",
                   expected=(True, [], [], []),
                   actual=(handled, late.answers,
                           stack.store.list_by_user(BUYER), stack.bot.invoices))
        finally:
            store.close()
            panel_handler.shop_panel_router._parent_router = None
            panel_handler._panel_service = None
            panel_handler._sessions = panel_module.SessionStore()
            panel_handler.reset_shop_panel_state()

        # Unusable answers guard: 2 re-asks, progress resets, 3 closes.
        tmp2 = _WORK_ROOT / "checkout_unusable"
        tmp2.mkdir(parents=True, exist_ok=True)
        stack2, store2, clock2 = _clocked_stack(tmp2, durable=True)
        try:
            s2 = await _start_personality(stack2)
            for attempt in (1, 2):
                binding = _snapshot()
                msg = FakeMessage("ахаха", bot=stack2.bot,
                                  message_id=910 + attempt)
                plan_u = _direct_plan(description="", relation="continue",
                                      service_action="unusable",
                                      binding=binding)
                await panel_handler.execute_service_request(plan_u, msg)
                cur = store2.by_token_any(s2.token)
                if attempt == 1:
                    _check(checks, "checkout_unusable_reasks_without_order",
                           expected=("awaiting_description", 1, [], []),
                           actual=(cur.stage, (cur.clarify_guard or {}).get("count"),
                                   stack2.store.list_by_user(BUYER),
                                   stack2.bot.invoices))
            # Progress resets guard.
            binding = _snapshot()
            useful = FakeMessage("Будь строгим экскурсоводом", bot=stack2.bot,
                                 message_id=920)
            plan_p = _direct_plan(description="Будь строгим экскурсоводом",
                                  relation="continue", service_action="start",
                                  binding=binding)
            await panel_handler.execute_service_request(plan_p, useful)
            prog = store2.by_token_any(s2.token)
            _check(checks, "checkout_useful_answer_resets_unusable_guard",
                   expected=("awaiting_content_confirm", None,
                             "Будь строгим экскурсоводом"),
                   actual=(prog.stage, prog.clarify_guard, prog.description))
            # Separate buyer: 3 unusable answers close gracefully.
            other_session = store2.create(
                chat_id=PCHAT, user_id=OTHER,
                product_key=ProductKey.PERSONALITY, duration_seconds=0,
                stage="awaiting_description", panel_message_id=111,
                panel_message_from_bot=True)
            other_session.content_required = True
            other_session.session_message_id = 112
            assert store2.save(other_session) is not None
            for idx in range(3):
                binding = _snapshot(user_id=OTHER)
                msg = FakeMessage("непонятно", user_id=OTHER,
                                  bot=stack2.bot, message_id=930 + idx)
                plan_u = _direct_plan(description="", relation="continue",
                                      service_action="unusable",
                                      binding=binding)
                await panel_handler.execute_service_request(plan_u, msg)
            closed = store2.by_token_any(other_session.token)
            _check(checks, "checkout_three_unusable_closes_no_charge",
                   expected=("cancelled", [], []),
                   actual=(closed.stage, stack2.store.list_by_user(OTHER),
                           stack2.bot.invoices))
        finally:
            store2.close()
            panel_handler.shop_panel_router._parent_router = None
            panel_handler._panel_service = None
            panel_handler._sessions = panel_module.SessionStore()
            panel_handler.reset_shop_panel_state()

        # Metadata: image package requires no prompt; active/cancel metadata
        # present via real catalog/order detail helpers (checked by pytest too).
        (_WORK_ROOT / "checkout_meta").mkdir(parents=True, exist_ok=True)
        stack3, store3, _ = _clocked_stack(
            _WORK_ROOT / "checkout_meta", durable=True)
        try:
            spec_img = stack3.service.catalog.get_spec(
                ProductKey.IMAGE_GENERATION)
            spec_pers = stack3.service.catalog.get_spec(
                ProductKey.PERSONALITY)
            _check(checks, "shop_metadata_generations_package_no_prompt",
                   expected=(False, False),
                   actual=(bool(getattr(spec_img, "requires_prompt", None)),
                           bool(getattr(spec_pers, "requires_prompt", None))))
        finally:
            store3.close()
            panel_handler.shop_panel_router._parent_router = None
            panel_handler._panel_service = None
            panel_handler._sessions = panel_module.SessionStore()
            panel_handler.reset_shop_panel_state()
    finally:
        pass
    return {"section": "checkout_lifecycle", "checks": checks}


# ── runner ───────────────────────────────────────────────────────────────────
async def main() -> int:
    started = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "task": "SHOP-UNIVERSAL-ACCEPT-FINAL-353",
        "kind": "independent-combined-seams-acceptance",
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
        "gaps": [
            "This deterministic harness runs in an isolated container with no "
            "configured model provider; semantic LLM behavior is covered by "
            "reused validated real-model evidence on the unchanged semantic "
            "product (d04d56a4: 8/8 cases 71/71 checks; F-01 recheck 6/6+4/4). "
            "Deterministic fixtures here do not prove free-language "
            "understanding.",
            "Live Telegram is checked separately once; if unreachable it is "
            "reported honestly as a platform blocker.",
        ],
    }
    selected = set(str(ARGS.sections or "all").split(","))
    try:
        sections = []
        candidates = (
            ("alias_consumers", section_alias_consumers),
            ("photo_repeat", section_photo_repeat),
            ("prompt_checkup_http", section_prompt_checkup_http),
            ("provider_selfcode_backup_residual",
             section_provider_selfcode_backup_residual),
            ("checkout_lifecycle", section_checkout_lifecycle),
        )
        for name, fn in candidates:
            if "all" not in selected and name not in selected:
                continue
            print(f"[section] {name}", flush=True)
            try:
                sections.append(await fn())
            except Exception as exc:
                sections.append({
                    "section": name,
                    "checks": [{
                        "name": "section_execution",
                        "expected": "ok",
                        "actual": f"{type(exc).__name__}: {exc}",
                        "ok": False,
                        "traceback": traceback.format_exc(limit=16),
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
            _OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
            _OUTPUT_PATH.write_text(text + "\n", encoding="utf-8")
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
