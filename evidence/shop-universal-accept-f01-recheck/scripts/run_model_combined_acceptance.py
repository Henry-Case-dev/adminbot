#!/usr/bin/env python3
"""Independent real-model populated-simulator acceptance for SHOP-UNIVERSAL-ACCEPT-01.

Runs natural Russian participant requests through the *real* product graph on
an isolated populated virtual Telegram chat (Law 12/13): aiogram Dispatcher,
Direct Chat L1/Writer, canonical ToolRouter/Action Router, durable managed
directives/free tasks, ShopPaymentService/orders/ledger, ShopModerationIntake,
task planner/TaskEffect, chat_params/ConfigCache and the canonical parameter
override layer. Only external boundaries are simulated:

* Telegram transport/members/media/polls — ``VirtualTelegramSession``;
* Stars payment/balance — the isolated SQLite shop stack (no real Stars);
* HTTP media fetch — deterministic synthetic bytes at the SafeFetcher boundary;
* global config storage — isolated in-process ConfigCache/ChatParams boundary
  cloned read-only from effective product config (production PG is never
  written);
* the language model is the real configured product LLMClient.

Output JSON contains natural inputs, raw model calls/tool calls, observable
product state/effects and independent oracle checks.  No model output is
fabricated; all failed checks remain visible.  Secrets are never printed.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", default="")
    p.add_argument("--cases", default="all")
    p.add_argument("--env-file",
                   default=os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", ""))
    p.add_argument("--work-root", default="")
    p.add_argument("--run-root", default="")
    p.add_argument("--commit", default="")
    p.add_argument("--base-commit", default="")
    p.add_argument("--tree", default="")
    p.add_argument("--task", default="SHOP-UNIVERSAL-ACCEPT-F01-RECHECK")
    return p.parse_args()


ARGS = _parse_args()
_OUTPUT_PATH = (Path(ARGS.output).expanduser().resolve()
                if ARGS.output else None)
if ARGS.env_file:
    try:
        from dotenv import load_dotenv
        load_dotenv(ARGS.env_file, override=False)
    except Exception:
        pass

if ARGS.work_root:
    _WORK_ROOT = Path(ARGS.work_root).expanduser().resolve()
    _WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _OWNS_WORK = False
else:
    _WORK_ROOT = Path(tempfile.mkdtemp(prefix="sua-model-"))
    _OWNS_WORK = True
if ARGS.run_root:
    _RUN_ROOT = Path(ARGS.run_root).expanduser().resolve()
else:
    _RUN_ROOT = _WORK_ROOT / "runs"
_RUN_ROOT.mkdir(parents=True, exist_ok=True)

os.environ["DB_PATH"] = str(_WORK_ROOT / "local_database.db")
os.environ["IMAGE_ARTIFACT_DIR"] = str(_WORK_ROOT / "artifacts")
Path(os.environ["IMAGE_ARTIFACT_DIR"]).mkdir(parents=True, exist_ok=True)
os.environ["TELEGRAM_LOCAL"] = "0"
os.environ.pop("SUMMARY_EMERGENCY_DISABLE", None)
os.chdir(_WORK_ROOT)

import aiogram  # noqa: E402
from aiogram import Bot  # noqa: E402
from aiogram.types import Chat, Message, PhotoSize, User  # noqa: E402

from config.settings import settings  # noqa: E402
import config.settings as _settings_module  # noqa: E402
from handlers import direct_chat as _dc_handler  # noqa: E402
from handlers import shop as _shop_handler  # noqa: E402
from handlers import shop_panel as _panel_handler  # noqa: E402
from handlers import shop_votes as _votes_handler  # noqa: E402
from services import (
    addressee_resolution,
    capability_registry as caps,
    chat_params,
    free_tasks,
    hot_config as hot,
    managed_directives as md,
    media_artifacts as ma,
    media_references as mr,
    shop_task_plan as stp,
    task_scope,
    tool_schemas,
    web_runtime,
)
from services.config_cache import ConfigCache, normalize_value  # noqa: E402
from services.direct_chat_service import DirectChatService, DirectChatThrottle  # noqa: E402
from services.llm_client import LLMClient  # noqa: E402
from services.safe_fetch import SafeFetchError  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_moderation_effect import (  # noqa: E402
    build_moderation_effect,
    set_default_effect as set_moderation_effect,
)
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_task_effect import TaskEffect  # noqa: E402
from services.shop_task_effect import set_default_effect as set_task_effect  # noqa: E402
from services.shop_vote_effects import build_moderation_handler  # noqa: E402
from services.summary_aliases import AliasResolver  # noqa: E402
from services.summary_generator import SummaryGenerator  # noqa: E402
from services.summary_xml import XmlGroundingBuilder  # noqa: E402
from services.tool_router import ToolContext, ToolDeps, ToolRouter  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    BOT_USERNAME,
    EmptyMemorySeam,
    ProductLLMUnavailable,
    SemanticStack,
    VirtualParticipant,
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
    seed_identity_directory,
    session_semantics,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402

CHAT = int(vts.DEFAULT_CHAT)
OWNER = 9001
ADMIN_CHAT = 9002
MEMBER = 7001
MEMBER2 = 7002
ALEX1 = 5005
ALEX2 = 6003
SLAVIK = 55001
KOSTIK = 55002
OLYA = 55003
BOT = int(vts.BOT_ID)

PNG_BYTES = (b"\x89PNG\r\n\x1a\n" +
             b"SHOP-UNIVERSAL-ACCEPT-01-SIMULATED-MEDIA" * 12)
MEDIA_URL = "https://media.example.test/accept/photo.png"

PARTICIPANTS = (
    VirtualParticipant(OWNER, "owner", first_name="Владелец",
                       username="owner_test"),
    VirtualParticipant(ADMIN_CHAT, "administrator", first_name="Администратор",
                       username="chat_admin"),
    VirtualParticipant(MEMBER, "member", first_name="Ирина",
                       username="irina_test"),
    VirtualParticipant(MEMBER2, "member", first_name="Олег",
                       username="oleg_test"),
    VirtualParticipant(ALEX1, "member", first_name="Алексей",
                       last_name="Петров", username="alex_petrov"),
    VirtualParticipant(ALEX2, "member", first_name="Алексей",
                       last_name="Петров", username="alex_sidorov"),
    VirtualParticipant(SLAVIK, "member", first_name="Вячеслав",
                       last_name="Славянов", username="slav_renamed"),
    VirtualParticipant(KOSTIK, "member", first_name="Константин",
                       username="kost_test"),
    VirtualParticipant(OLYA, "member", first_name="Ольга",
                       username="olya_test"),
    VirtualParticipant(BOT, "bot", first_name="Adminbot",
                       username=BOT_USERNAME),
)

GLOBAL_ALIASES = {
    str(ALEX1): "Лёха",
    str(ALEX2): "Лёха",
    str(SLAVIK): "Славик",
    str(KOSTIK): "Костик",
    str(OLYA): "Оля",
}
CHAT1_ALIASES = {
    str(ALEX1): "Лёш",
    str(SLAVIK): "Слава",
    str(OLYA): "Оленька",
}

HISTORY_LINES = (
    (MEMBER, "Ирина", "Вчера обсуждали релиз и новые медиафайлы"),
    (ALEX1, "Лёха", "Кот снова уснул на клавиатуре"),
    (MEMBER2, "Олег", "Релиз назначен на пятницу"),
    (MEMBER, "Ирина", "Кот и релиз — главные темы дня"),
    (ALEX2, "Алексей", "Проверил релиз, всё работает"),
    (ALEX1, "Лёха", "Ещё один кот пришёл на кухню"),
    (MEMBER2, "Олег", "После релиза обсудим кота и планы"),
    (MEMBER, "Ирина", "Хорошо, встречаемся после обеда"),
)

_MODULE_PATHS = (
    "services/universal_capabilities.py",
    "services/capability_catalog.py",
    "services/task_scope.py",
    "services/managed_directives.py",
    "services/media_artifacts.py",
    "services/media_references.py",
    "services/shop_task_plan.py",
    "services/shop_task_effect.py",
    "services/shop_moderation_intake.py",
    "services/addressee_resolution.py",
    "services/summary_aliases.py",
    "services/param_overrides.py",
    "services/shop_commercial_display.py",
    "handlers/direct_chat.py",
    "handlers/shop_panel.py",
    "services/direct_chat_service.py",
    "tests/support/virtual_telegram_sim.py",
    "tests/support/virtual_semantic.py",
    "services/source_reader.py",
    "services/provider_routing.py",
    "services/prompt_registry.py",
    "services/checkup_service.py",
    "evidence/shop-universal-accept-f01-recheck/scripts/run_model_combined_acceptance.py",
)


def _repo_root() -> Path:
    for candidate in (Path(__file__).resolve().parent, *Path(__file__).resolve().parent.parents):
        if (candidate / "bot.py").exists() and (candidate / "services").is_dir():
            return candidate
    raise RuntimeError("cannot locate product repository root")


def _binding() -> dict[str, Any]:
    root = _repo_root()
    hashes = {}
    for rel in _MODULE_PATHS:
        path = root / rel
        if path.exists():
            hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "commit": ARGS.commit,
        "base_commit": ARGS.base_commit,
        "tree": ARGS.tree,
        "product_code_version": str(getattr(
            _settings_module, "APP_VERSION",
            getattr(settings, "APP_VERSION", ""))),
        "file_sha256": hashes,
    }


async def _fake_stream_to_file(self, url, dest_path, *, profile="image", **kwargs):
    if "vsim-fail" in str(url):
        raise SafeFetchError("client_error", "stream", "simulated HTTP 404")
    if not str(url).startswith("https://media.example.test/"):
        raise SafeFetchError("client_error", "stream", "unexpected URL")
    Path(dest_path).write_bytes(PNG_BYTES)
    return len(PNG_BYTES)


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
                self.pg.update_profile(int(cid), root)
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
    def __init__(self, *, chat_id: int) -> None:
        self.profiles: dict[int, dict[str, Any]] = {}
        self._seq = 0
        self.pool = _FakePool(self)
        self.update_profile(chat_id, self._default_root(), initial=True)

    @staticmethod
    def _default_root() -> dict[str, Any]:
        return {
            "v": 1,
            "overrides": {
                "flags.download_enabled": True,
                "flags.summary_enabled": True,
                "limits.summary_aliases": json.dumps(
                    CHAT1_ALIASES, ensure_ascii=False),
            },
            "gates": {},
            "keys": {},
            "perm_overrides": {},
            "meta": {},
        }

    def update_profile(self, chat_id: int, root: dict[str, Any], *,
                       initial: bool = False) -> dict[str, Any]:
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
    def __init__(self, source: Any | None, pg: _FakePg, *,
                 admin_id: int, values: dict[str, Any] | None = None) -> None:
        self._pg = pg
        self._retry_attempts = 1
        self._retry_delay = 0.0
        self._lock = asyncio.Lock()
        self._settings = copy.deepcopy(
            getattr(source, "_settings", {}) if source is not None else {})
        self._settings_updated_at = copy.deepcopy(
            getattr(source, "_settings_updated_at", {})
            if source is not None else {})
        self._loaded_at = datetime.now(timezone.utc).isoformat()
        self._roles = {
            "global_admin": {"permissions": {"wildcard": True},
                             "is_custom": False,
                             "role_type": "global_admin"},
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
            "added_by": None, "created_at": self._loaded_at}}
        self._pg_available = True
        self._initialized = True
        # Never carry production owner chat aliases into the isolated chat.
        self._settings.pop("limits.summary_aliases", None)
        self._settings.update({
            "flags.download_enabled": True,
            "flags.summary_enabled": True,
            "flags.initiative_enabled": True,
            "flags.slavik_enabled": True,
            "flags.slavik_catchall_enabled": True,
            "flags.kostik_enabled": True,
            "flags.vision_enabled": True,
            "flags.chat_decision_image_reactions_enabled": False,
            "flags.vision_media_photo_docs": False,
            "reactions.slavik_user_id": SLAVIK,
            "reactions.kostik_user_id": KOSTIK,
            "limits.summary_aliases": json.dumps(
                GLOBAL_ALIASES, ensure_ascii=False),
            "shop.votes.poll_seconds": 600,
            "shop.votes.quorum": 0,
            "shop.votes.session_ttl_seconds": 3600,
        })
        if isinstance(values, dict):
            self._settings.update(copy.deepcopy(values))

    async def set(self, key: str, value: Any, category: str) -> None:
        async with self._lock:
            self._settings[key] = normalize_value(key, value)
            self._settings_updated_at.pop(key, None)

    async def set_many(self, items, **kwargs) -> None:
        for key, value, _category in items:
            await self.set(key, value, _category)

    async def reload(self) -> None:
        return None


class RecordingLLM:
    def __init__(self, client: Any, recorder: "CaseRecorder") -> None:
        self.client = client
        self.recorder = recorder

    def __getattr__(self, name: str) -> Any:
        return getattr(self.client, name)

    @staticmethod
    def _meta(kwargs: dict[str, Any]) -> dict[str, Any]:
        return {
            "module": str(kwargs.get("module") or ""),
            "step": str(kwargs.get("step") or ""),
            "role": str(kwargs.get("role") or ""),
            "chat_id": kwargs.get("chat_id"),
        }

    async def generate(self, messages, *args, **kwargs):
        started = time.monotonic()
        text = await self.client.generate(messages, *args, **kwargs)
        self.recorder.record_llm(
            "generate", self._meta(kwargs),
            request={"messages": len(messages or [])},
            response=str(text or ""),
            duration_ms=int((time.monotonic() - started) * 1000))
        return text

    async def generate_with_metadata(self, messages, *args, **kwargs):
        started = time.monotonic()
        result = await self.client.generate_with_metadata(
            messages, *args, **kwargs)
        self.recorder.record_llm(
            "generate_with_metadata", self._meta(kwargs),
            request={"messages": len(messages or [])},
            response=str(getattr(result, "text", "") or ""),
            duration_ms=int((time.monotonic() - started) * 1000))
        return result

    async def generate_chat(self, messages, *args, **kwargs):
        started = time.monotonic()
        result = await self.client.generate_chat(messages, *args, **kwargs)
        calls = []
        for call in (getattr(result, "tool_calls", None) or []):
            calls.append({"id": str(getattr(call, "id", "") or ""),
                          "name": str(getattr(call, "name", "") or ""),
                          "arguments": getattr(call, "arguments", None)})
        self.recorder.record_llm(
            "generate_chat", self._meta(kwargs),
            request={"messages": len(messages or [])},
            response={"content": str(getattr(result, "content", "") or ""),
                      "tool_calls": calls},
            duration_ms=int((time.monotonic() - started) * 1000))
        return result

    async def _post(self, *args, **kwargs):
        started = time.monotonic()
        response = await self.client._post(*args, **kwargs)
        payload = args[1] if len(args) > 1 else kwargs.get("payload")
        response_view: Any = ""
        try:
            data = response.json()
            choices = data.get("choices") or []
            msg = (choices[0].get("message") or {}) if choices else {}
            response_view = {
                "content": str(msg.get("content") or ""),
                "reasoning": str(msg.get("reasoning_content")
                                 or msg.get("reasoning") or ""),
                "finish_reason": str(choices[0].get("finish_reason") or "")
                if choices else "",
                "model": str(data.get("model") or ""),
            }
        except Exception:
            response_view = ""
        self.recorder.record_llm(
            "_post", self._meta({}), request={"path": str(args[0]) if args else ""},
            response=response_view,
            duration_ms=int((time.monotonic() - started) * 1000))
        return response

    async def generate_background(self, messages, *args, **kwargs):
        started = time.monotonic()
        text = await self.client.generate_background(
            messages, *args, **kwargs)
        self.recorder.record_llm(
            "generate_background", self._meta(kwargs),
            request={"messages": len(messages or [])},
            response=str(text or ""),
            duration_ms=int((time.monotonic() - started) * 1000))
        return text

    async def generate_worker(self, role, messages, *args, **kwargs):
        started = time.monotonic()
        text = await self.client.generate_worker(
            role, messages, *args, **kwargs)
        self.recorder.record_llm(
            "generate_worker", {"role": str(role), **self._meta(kwargs)},
            request={"messages": len(messages or [])},
            response=str(text or ""),
            duration_ms=int((time.monotonic() - started) * 1000))
        return text


class RecordingRouter(ToolRouter):
    def __init__(self, deps: ToolDeps, recorder: "CaseRecorder") -> None:
        super().__init__(deps)
        self.recorder = recorder
        self.calls: list[dict[str, Any]] = []

    async def dispatch(self, name: str, arguments: dict, ctx) -> str:
        started = time.monotonic()
        result = await super().dispatch(name, arguments, ctx)
        text = result if isinstance(result, str) else str(result)
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = None
        entry = {
            "tool": str(name), "arguments": arguments,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "result_chars": len(text), "result": text[:16000],
            "parsed": parsed if isinstance(parsed, dict) else None,
        }
        self.calls.append(entry)
        self.recorder.record_tool(entry)
        return result


class CaseRecorder:
    def __init__(self, name: str) -> None:
        self.name = name
        self.llm_calls: list[dict[str, Any]] = []
        self.tool_calls: list[dict[str, Any]] = []

    def record_llm(self, method: str, meta: dict[str, Any], *,
                   request: dict[str, Any], response: Any,
                   duration_ms: int) -> None:
        self.llm_calls.append({
            "method": method, **meta, "request": request,
            "response": response, "duration_ms": int(duration_ms)})

    def record_tool(self, entry: dict[str, Any]) -> None:
        self.tool_calls.append(entry)


class PopulatedMemorySeam:
    def __init__(self, db: Any) -> None:
        self.db = db
        self.writes = 0

    async def get_window_messages(self, chat_id: int) -> list[Any]:
        return list(await self.db.get_smart_window(int(chat_id), 0, 200) or [])

    async def get_rag_facts(self, chat_id: int, query: str, **_: Any) -> list[Any]:
        return []

    async def get_rag_context(self, chat_id: int, query: str, **_: Any) -> str:
        return ""

    async def retrieve_fact_candidates(self, chat_id: int, query: str,
                                       **_: Any) -> list[Any]:
        return []

    async def rerank_rag_facts(self, query: str, facts: Any) -> list[Any]:
        return list(facts or [])

    async def search_long_term(self, chat_id: int, keywords: Any,
                               **_: Any) -> list[Any]:
        return []

    async def count_mentions(self, chat_id: int, keywords: Any,
                             **_: Any) -> dict:
        return {"count": 0}

    async def vector_search(self, chat_id: int, query: str,
                            **_: Any) -> list[Any]:
        return []

    async def fetch_golden_facts(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    async def remember_user_fact(self, *args: Any, **kwargs: Any) -> str:
        self.writes += 1
        return "saved"

    async def memorize_facts(self, *args: Any, **kwargs: Any) -> None:
        self.writes += 1

    async def memorize_self_reply(self, *args: Any, **kwargs: Any) -> int:
        self.writes += 1
        return 0


class _RoleAccess:
    def __init__(self, roles: dict[int, dict]) -> None:
        self.roles = {int(k): dict(v) for k, v in roles.items()}

    async def snapshot(self, user_id: int, chat_id: int | None):
        from services.shop_context import AccessSnapshot, ViewerContext
        flags = dict(self.roles.get(int(user_id), {}))
        return AccessSnapshot(True, ViewerContext(
            user_id=int(user_id), **flags))


def _catalog_values() -> dict[str, Any]:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 40,
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m20", "name": "20 минут", "label": "20 минут",
             "duration_seconds": 1200, "price_xtr": 200},
        ],
        "shop.moderation.actions.kick.price_xtr": 200,
        "shop.moderation.actions.unmute.price_xtr": 100,
        "shop.products.personality_vote.enabled": False,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.price_xtr": 80,
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 750,
        "shop.votes.poll_seconds": 600,
        "shop.votes.quorum": 0,
    }


def _acceptance_catalog(chat_id: int):
    return test_catalog(_catalog_values(), chat_id=chat_id,
                        migration_state="applied")


async def seed_history(stack: Any) -> None:
    now = int(stack.clock["now"])
    for index, (uid, name, text) in enumerate(HISTORY_LINES):
        await stack.db.save_smart_message(
            int(uid), CHAT, text, None,
            now - (len(HISTORY_LINES) - index) * 600,
            "text", name, message_id=1000 + index)


_SHOP_ROUTER_INCLUDED = {"value": False}


def _ensure_shop_router(dispatcher) -> None:
    if _SHOP_ROUTER_INCLUDED["value"]:
        return
    try:
        already = any(
            r is _shop_handler.shop_router
            for r in getattr(dispatcher, "sub_routers", ()) or ())
        if not already:
            dispatcher.include_router(_shop_handler.shop_router)
        _SHOP_ROUTER_INCLUDED["value"] = True
    except Exception:
        # Payment/model accept flows still call the canonical service
        # directly if the adapter router is already attached elsewhere.
        pass


async def build_case_stack(*, source_config: Any | None, case_name: str,
                           recorder: CaseRecorder,
                           admin_id: int = OWNER,
                           config_values: dict[str, Any] | None = None,
                           chat_overrides: dict[str, Any] | None = None,
                           chat_gates: dict[str, Any] | None = None,
                           enable_download: bool = True,
                           run_log: Any = None):
    case_dir = _WORK_ROOT / "cases" / case_name
    case_dir.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(case_dir / "artifacts")
    Path(os.environ["IMAGE_ARTIFACT_DIR"]).mkdir(parents=True, exist_ok=True)
    fake_pg = _FakePg(chat_id=CHAT)
    root = fake_pg.root(CHAT)
    root["overrides"]["flags.download_enabled"] = bool(enable_download)
    root["overrides"]["flags.summary_enabled"] = True
    root["overrides"]["limits.summary_aliases"] = json.dumps(
        CHAT1_ALIASES, ensure_ascii=False)
    if isinstance(chat_gates, dict):
        root["gates"].update(copy.deepcopy(chat_gates))
    if isinstance(chat_overrides, dict):
        root["overrides"].update(copy.deepcopy(chat_overrides))
    fake_pg.update_profile(CHAT, root)
    isolated = _IsolatedConfigCache(
        source_config, fake_pg, admin_id=admin_id, values=config_values)
    hot.set_config_cache(isolated)
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(fake_pg))
    caps.reset_cache()
    web_runtime.reset_web_runtime()
    llm = build_product_llm()
    recording_llm = RecordingLLM(llm, recorder)
    now_dt = datetime.fromtimestamp(
        int(time.time()), tz=timezone.utc).replace(microsecond=0)
    access = _RoleAccess({
        OWNER: {"is_global_admin": True, "global_admin_acl": True},
        ADMIN_CHAT: {"is_chat_admin": True},
    })
    stack = await vts.build_stack(
        case_dir, price=0, member_count=len(PARTICIPANTS), owner_id=OWNER,
        participants=PARTICIPANTS, catalog=_acceptance_catalog(CHAT),
        access_port=access, strict=False, seed=17, now=now_dt)
    if run_log is not None:
        run_log.attach_session(stack.session)
    await seed_identity_directory(stack, PARTICIPANTS, chat_id=CHAT)
    # Real username rename observations through the canonical directory.
    await stack.db.upsert_tg_identity(
        SLAVIK, username="slav_renamed", first_name="Вячеслав",
        last_name="Славянов", is_bot=False, source="virtual_sim",
        now=int(stack.clock["now"]))
    await stack.db.upsert_tg_identity(
        ALEX1, username="alex_petrov", first_name="Алексей",
        last_name="Петров", is_bot=False, source="virtual_sim",
        now=int(stack.clock["now"]))
    await seed_history(stack)

    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=recording_llm,
        db=stack.db, now_fn=lambda: int(stack.clock["now"]))
    _votes_handler.setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
    _panel_handler.reset_shop_panel_state()
    _panel_handler.setup_shop_panel(stack.service)
    _panel_handler._sessions = _panel_handler.panel.SessionStore()
    _shop_handler.setup_shop(stack.service, llm=None)
    _ensure_shop_router(stack.dispatcher)

    async def _tools(chat_id):
        return await tool_schemas.active_tools_for_chat(chat_id)

    async def _roster(chat_id):
        return await addressee_resolution.build_roster(
            chat_id=int(chat_id), db=stack.db, bot=stack.bot)

    compiler = stp.build_llm_compiler(
        recording_llm, tools_provider=_tools, roster_provider=_roster)
    stack.service.set_task_planner(compiler)
    task_eff = TaskEffect(
        db=stack.db, compiler=compiler,
        order_reader=stack.orders.store.get,
        now_fn=lambda: stack.now)
    stack.effects.register(
        ProductKey.TASK, task_eff.handler, timeout_seconds=240,
        cancel=task_eff.cancel)
    set_task_effect(task_eff)
    mod_lifecycle_eff = build_moderation_effect(lifecycle=stack.lifecycle)
    set_moderation_effect(mod_lifecycle_eff)
    stack.effects.register(
        ProductKey.MODERATION,
        build_moderation_handler(
            bot=stack.bot, store=stack.vote_store,
            lifecycle=stack.lifecycle, llm=recording_llm,
            on_published=stack.worker.notify_outcome),
        cancel=mod_lifecycle_eff.cancel)

    memory = PopulatedMemorySeam(stack.db)
    router = RecordingRouter(ToolDeps(
        search=None, memory=memory, aliases=AliasResolver("{}"),
        db=stack.db, downloader=None, download_cooldown=None,
        llm=recording_llm, extractor=None), recorder)

    async def _directive_send(chat_id, text, reply_to=None):
        kwargs = {}
        if reply_to is not None:
            kwargs["reply_to_message_id"] = int(reply_to)
        await stack.bot.send_message(int(chat_id), str(text), **kwargs)
        return True

    directive_executor = md.build_tool_executor(
        router, stack.bot, sender=_directive_send, db=stack.db,
        llm=recording_llm, now_fn=lambda: int(stack.clock["now"]))
    free_tasks.setup(
        stack.db, executor=directive_executor, sender=_directive_send,
        worker_id="accept-immediate", clock=lambda: int(stack.clock["now"]))
    decoder = _dc_handler
    direct = DirectChatService(
        memory, stack.db, recording_llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        tool_router=router,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=_panel_handler.try_pending_session,
        service_request=_panel_handler.execute_service_request,
        free_task=free_tasks.submit_plan)
    decoder.setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    generator = SummaryGenerator(
        memory, XmlGroundingBuilder(), recording_llm, stack.bot,
        direct.aliases)
    web_runtime.set_summary_generator(generator)
    from services.safe_fetch import SafeFetcher
    original_stream = SafeFetcher.stream_to_file
    SafeFetcher.stream_to_file = _fake_stream_to_file

    semantic = SemanticStack(
        stack=stack, intake=intake, direct=direct, llm=recording_llm,
        participants=PARTICIPANTS, chat_id=CHAT)
    semantic._restore = lambda: setattr(
        SafeFetcher, "stream_to_file", original_stream)
    semantic._accept_executor = directive_executor
    semantic._accept_router = router
    semantic._accept_sender = _directive_send
    semantic._accept_fake_pg = fake_pg
    semantic._accept_llm = recording_llm
    semantic._accept_task_effect = task_eff
    return semantic, router, fake_pg, recording_llm, directive_executor


def _check(result: dict[str, Any], name: str, *, expected: Any,
           actual: Any, detail: Any = None) -> bool:
    ok = expected == actual
    item = {"name": name, "expected": expected, "actual": actual,
            "ok": bool(ok)}
    if detail is not None:
        item["detail"] = detail
    result["checks"].append(item)
    return ok


def _tool_calls(router: RecordingRouter, since: int, *names: str):
    calls = router.calls[since:]
    wanted = set(names)
    return [c for c in calls if not wanted or str(c.get("tool")) in wanted]


def _all_texts(result: dict[str, Any], turn: Mapping[str, Any]) -> str:
    parts = [str(m.get("text") or "") for m in turn.get("bot_messages") or []]
    for call in turn.get("tools") or ():
        parts.append(str(call.get("result") or ""))
    return "\n".join(parts)


def _card_callback(semantic: SemanticStack, user_id: int, *,
                   prefixes=("sp:ic:", "sp:c:"),
                   suffix: str = "") -> tuple[int, str, str] | None:
    sources = []
    session = semantic.stack.session
    panel_session = semantic.panel_session(user_id)
    preferred = (getattr(panel_session, "session_message_id", None)
                 if panel_session is not None else None)
    for item in list(session.messages) + list(session.rich_messages):
        sources.append(item)
    for item in getattr(session, "edited_messages", ()) or ():
        sources.append(item)
    def _iter_buttons(item):
        markup = item.get("reply_markup")
        rows = getattr(markup, "inline_keyboard", None) or ()
        for row in rows:
            for button in row:
                data = str(getattr(button, "callback_data", "") or "")
                if data:
                    yield data, str(getattr(button, "text", "") or "")
    ordered = []
    if preferred is not None:
        ordered = [item for item in sources
                   if int(item.get("message_id") or 0) == int(preferred)]
    ordered += [item for item in reversed(sources)
                if item not in ordered]
    for item in ordered:
        for data, label in _iter_buttons(item):
            if data.startswith(prefixes) and (
                    not suffix or data.endswith(suffix)):
                mid = int(item.get("message_id") or preferred or 0)
                return mid, data, label
    return None


def _last_card_text(semantic: SemanticStack, user_id: int) -> str:
    session = semantic.stack.session
    panel_session = semantic.panel_session(user_id)
    preferred = (getattr(panel_session, "session_message_id", None)
                 if panel_session is not None else None)
    items = list(session.messages) + list(session.rich_messages)
    if preferred is not None:
        for item in reversed(items):
            if int(item.get("message_id") or 0) == int(preferred):
                return str(item.get("text") or "")
    return "\n".join(str(item.get("text") or "") for item in items[-4:])


async def _new_turn(semantic: SemanticStack, router: RecordingRouter,
                    result: dict[str, Any], user_id: int, text: str,
                    *, run_log: Any = None, reply_to: Any = None):
    before_msgs = len(semantic.stack.session.messages)
    before_tools = len(router.calls)
    if reply_to is not None:
        # Use a real Telegram reply message to the given Message object.
        from aiogram.types import Chat as _Chat, Message as _Message, User as _User
        participant = semantic._participant(int(user_id))
        mid = semantic._message_id()
        message = _Message(
            message_id=mid, date=semantic._clock(),
            chat=_Chat(id=CHAT, type="supergroup",
                       title="Виртуальная тестовая"),
            from_user=_User(
                id=int(user_id), is_bot=False,
                first_name=participant.first_name or f"U{int(user_id)}",
                last_name=participant.last_name or "",
                username=participant.username),
            text=str(text), reply_to_message=reply_to)
        if run_log is not None:
            run_log.event("user_message", source="virtual_participant",
                          user_id=int(user_id), message_id=mid,
                          text=str(text), reply_to_message_id=int(
                              getattr(reply_to, "message_id", 0) or 0))
        await semantic.stack.feed(message=message)
    else:
        await semantic.send_text(int(user_id), str(text), run_log=run_log)
    tools = [{
        "tool": str(call.get("tool") or ""),
        "arguments": call.get("arguments"),
        "parsed": call.get("parsed"),
        "result": str(call.get("result") or "")[:6000],
    } for call in router.calls[before_tools:]]
    messages = [{
        "message_id": item.get("message_id"),
        "text": str(item.get("text") or "")[:4000],
        "text_html": str(item.get("text_html") or "")[:4000],
        "media_kind": item.get("media_kind"),
    } for item in semantic.stack.session.messages[before_msgs:]]
    turn = {
        "user_id": int(user_id), "phrase": str(text), "tools": tools,
        "bot_messages": messages,
    }
    result.setdefault("turns", []).append(turn)
    if run_log is not None:
        run_log.event("assistant_turn", source="product_observation",
                      user_id=int(user_id), tools=[t["tool"] for t in tools],
                      bot_messages=[m["text"] for m in messages])
    return turn


def _snapshot_for(semantic: SemanticStack, user_id: int) -> dict[str, Any]:
    try:
        session = semantic.session_snapshot(int(user_id))
    except Exception:
        session = None
    return session_semantics(session)


def _panel_dict(semantic: SemanticStack, user_id: int) -> dict[str, Any]:
    session = semantic.panel_session(int(user_id))
    if session is None:
        return {}
    return {
        "stage": str(getattr(session, "stage", "") or ""),
        "product_key": str(getattr(
            getattr(session, "product_key", None), "value",
            getattr(session, "product_key", "")) or ""),
        "token": str(getattr(session, "token", "") or ""),
        "has_plan": bool(getattr(session, "task_plan_state", None)),
    }


async def _simulate_successful_payment(semantic: SemanticStack,
                                       buyer_id: int, invoice: Mapping[str, Any],
                                       *, charge_id: str) -> dict[str, Any]:
    from aiogram.types import SuccessfulPayment
    stack = semantic.stack
    payment = SuccessfulPayment(
        currency="XTR", total_amount=int(invoice.get("amount") or 0),
        invoice_payload=str(invoice.get("payload") or ""),
        telegram_payment_charge_id=str(charge_id),
        provider_payment_charge_id=str(charge_id),
        shipping_option_id=None)
    msg = Message(
        message_id=semantic._message_id(), date=semantic._clock(),
        chat=Chat(id=CHAT, type="supergroup"),
        from_user=User(id=int(buyer_id), is_bot=False, first_name="Buyer"),
        successful_payment=payment)
    await _shop_handler.shop_successful_payment(msg)
    return {"charge_id": str(charge_id), "amount": int(invoice.get("amount") or 0)}


async def _accept_purchase_from_card(semantic: SemanticStack,
                                     result: dict[str, Any], buyer: int,
                                     *, expect_price: int | None = None):
    stack = semantic.stack
    card = _card_callback(semantic, buyer)
    _check(result, "preview_card_confirm_button", expected=True,
           actual=card is not None)
    if card is None:
        return None
    msg_id, data, label = card
    before_orders = len(stack.orders.store.list_by_user(buyer))
    before_invoices = len(stack.session.invoices)
    await semantic.click(buyer, data, message_id=msg_id)
    orders = stack.orders.store.list_by_user(buyer)
    invoices = stack.session.invoices[before_invoices:]
    result.setdefault("purchase", {})["confirm_callback"] = {
        "message_id": msg_id, "data_redacted_kind": data.split(":")[1],
        "label": label, "orders_before": before_orders,
        "orders_after": len(orders), "invoices": [
            {"amount": i.get("amount"), "payload_len": len(
                str(i.get("payload") or ""))} for i in invoices],
    }
    if expect_price is not None and invoices:
        _check(result, "invoice_amount_matches_independent_price",
               expected=int(expect_price),
               actual=int(invoices[-1].get("amount") or 0))
    return {"orders": orders, "invoices": invoices, "card": card}


# ── real-model scenarios ────────────────────────────────────────────────────

async def case_alias_participants(semantic, router, fake_pg, result, run_log):
    turns = [
        (MEMBER, "Бот, уточни, кто такой Лёш в этом чате?",
         ALEX1, "alex_petrov"),
        (MEMBER, "Бот, а кто такой @alex_sidorov?",
         ALEX2, "alex_sidorov"),
        (MEMBER, "Бот, кто участник с ID 55001?",
         SLAVIK, "slav_renamed"),
        (MEMBER, "Бот, уточни, кто такой Слава в этом чате?",
         SLAVIK, "slav_renamed"),
    ]
    for index, (uid, phrase, expected_uid, expected_username) in enumerate(turns):
        turn = await _new_turn(semantic, router, result, uid, phrase,
                               run_log=run_log)
        text = _all_texts(result, turn)
        calls = _tool_calls(router, len(router.calls) - len(turn["tools"]),
                            "resolve_participants")
        parsed_uid = None
        for call in turn["tools"]:
            parsed = call.get("parsed") or {}
            if call.get("tool") == "resolve_participants":
                cand = parsed.get("candidate") or {}
                parsed_uid = cand.get("user_id") or parsed_uid
        found_uid = str(expected_uid) in text or parsed_uid == expected_uid
        found_username = expected_username in text
        _check(result, f"alias_turn{index+1}_resolved_expected_uid",
               expected=True, actual=bool(found_uid))
        _check(result, f"alias_turn{index+1}_resolved_username",
               expected=True, actual=bool(found_username))
        if expected_uid == ALEX1:
            _check(result, f"alias_turn{index+1}_not_other_alex",
                   expected=False,
                   actual=("alex_sidorov" in text or str(ALEX2) in text))


async def case_moderation_alias_clarify_replace(
        semantic, router, fake_pg, result, run_log):
    turn1 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, запрети Лёхе писать сообщения в этот чат на 20 минут",
        run_log=run_log)
    snap1 = _snapshot_for(semantic, MEMBER)
    panel1 = _panel_dict(semantic, MEMBER)
    result["after_turn1"] = {"intake": snap1, "panel": panel1,
                             "reply": [m["text"] for m in
                                       turn1["bot_messages"]]}
    _check(result, "ambiguous_alias_no_order_created_before_clarification",
           expected=0,
           actual=len(semantic.stack.orders.store.list_by_user(MEMBER)))
    _check(result, "ambiguous_alias_no_invoice_before_clarification",
           expected=0, actual=len(semantic.stack.session.invoices))
    _check(result, "ambiguous_alias_not_silently_guessed",
           expected=True,
           actual=(snap1.get("state") != "preview"
                   or snap1.get("target_user_id") in (None, 0)))
    turn2 = await _new_turn(
        semantic, router, result, MEMBER,
        "Это тот, у кого username @alex_petrov", run_log=run_log)
    snap2 = _snapshot_for(semantic, MEMBER)
    panel2 = _panel_dict(semantic, MEMBER)
    result["after_turn2"] = {"intake": snap2, "panel": panel2,
                             "reply": [m["text"] for m in
                                       turn2["bot_messages"]]}
    _check(result, "clarification_username_selects_target_5005",
           expected=ALEX1, actual=snap2.get("target_user_id"))
    _check(result, "clarification_preserves_action_term_1200",
           expected=1200, actual=snap2.get("duration_seconds"))
    _check(result, "clarification_no_order_or_invoice",
           expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))
    # Real card edit flow: «Изменить» -> field «участник» -> plain answer.
    edit_btn = _card_callback(semantic, MEMBER, prefixes=("sp:ie:",))
    _check(result, "preview_card_edit_button_present", expected=True,
           actual=edit_btn is not None)
    if edit_btn:
        await semantic.click(MEMBER, edit_btn[1], message_id=edit_btn[0])
    field_btn = _card_callback(semantic, MEMBER, prefixes=("sp:if:",),
                               suffix=":target")
    _check(result, "edit_field_target_button_present", expected=True,
           actual=field_btn is not None)
    if field_btn:
        await semantic.click(MEMBER, field_btn[1], message_id=field_btn[0])
    result["after_edit_prompt"] = {
        "panel": _panel_dict(semantic, MEMBER),
        "cards": [m.get("text") for m in
                  semantic.stack.session.messages[-3:]],
    }
    turn3 = await _new_turn(
        semantic, router, result, MEMBER,
        "Это @alex_sidorov", run_log=run_log)
    snap3 = _snapshot_for(semantic, MEMBER)
    panel3 = _panel_dict(semantic, MEMBER)
    result["after_turn3"] = {"intake": snap3, "panel": panel3,
                             "reply": [m["text"] for m in
                                       turn3["bot_messages"]]}
    _check(result, "target_replacement_selects_6003",
           expected=ALEX2, actual=snap3.get("target_user_id"))
    _check(result, "target_replacement_preserves_term_1200",
           expected=1200, actual=snap3.get("duration_seconds"))
    _check(result, "target_replacement_no_order_or_invoice",
           expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))


async def case_moderation_full_paid_effect(
        semantic, router, fake_pg, result, run_log):
    from services import shop_votes as votes
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут",
        run_log=run_log)
    snap = _snapshot_for(semantic, MEMBER)
    result["preview"] = snap
    _check(result, "preview_target_5005_username",
           expected=ALEX1, actual=snap.get("target_user_id"))
    _check(result, "preview_duration_1200",
           expected=1200, actual=snap.get("duration_seconds"))
    _check(result, "preview_member_price_200_not_free",
           expected=(200, False),
           actual=(snap.get("price_xtr"), bool(snap.get("free"))))
    _check(result, "preview_no_order_no_invoice",
           expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))
    purchase = await _accept_purchase_from_card(
        semantic, result, MEMBER, expect_price=200)
    if not purchase:
        return
    # The moderation long action uses the shared duration grid -> 200 XTR.
    orders = purchase["orders"]
    invoices = purchase["invoices"]
    _check(result, "confirm_creates_one_order",
           expected=1, actual=len(orders))
    _check(result, "confirm_sends_one_invoice",
           expected=1, actual=len(invoices))
    if not orders or not invoices:
        return
    order_id = orders[-1].order_id
    invoice = invoices[-1]
    # Real Telegram payment adapter boundary (no real Stars).
    await _simulate_successful_payment(
        semantic, MEMBER, invoice,
        charge_id=f"accept-pay-{order_id}")
    entries = semantic.stack.shop_store.entries_for_order(order_id)
    credited = sum(int(getattr(e, "amount_xtr", 0) or 0) for e in entries
                   if str(getattr(getattr(e, "kind", None), "value",
                                  getattr(e, "kind", ""))) == "payment_credit")
    _check(result, "payment_ledger_credit_200", expected=200, actual=credited)
    replay = await _simulate_successful_payment(
        semantic, MEMBER, invoice, charge_id=f"accept-pay-{order_id}")
    entries2 = semantic.stack.shop_store.entries_for_order(order_id)
    credited2 = sum(int(getattr(e, "amount_xtr", 0) or 0) for e in entries2
                    if str(getattr(getattr(e, "kind", None), "value",
                                   getattr(e, "kind", ""))) == "payment_credit")
    _check(result, "duplicate_payment_replay_no_double_credit",
           expected=200, actual=credited2)
    # Execute the paid moderation effect: publish the real native poll.
    for _ in range(4):
        results = await semantic.stack.run_shop_worker()
        rows = semantic.stack.vote_store.list_for_order(order_id)
        if rows:
            break
    rows = semantic.stack.vote_store.list_for_order(order_id)
    _check(result, "moderation_poll_published", expected=1, actual=len(rows))
    _check(result, "moderation_effect_not_delivered_before_vote",
           expected=0, actual=len(semantic.stack.session.restricted))
    if not rows:
        return
    vote = rows[-1]
    poll = semantic.stack.session.poll_snapshot(vote.poll_id)
    result["poll"] = {"question": poll.get("question"),
                      "closes_at": poll.get("closes_at"),
                      "options": poll.get("options"),
                      "ballots_initial": poll.get("ballots")}
    _check(result, "poll_is_real_telegram_poll", expected=True,
           actual=bool(poll.get("poll_id"))
           and "Лёха" in str(poll.get("question") or "")
           or "Алексей" in str(poll.get("question") or ""))
    yes_voters = (OWNER, MEMBER, MEMBER2, ADMIN_CHAT, OLYA, KOSTIK)
    for voter in yes_voters:
        await semantic.stack.cast(vote.vote_id, int(voter),
                                  votes.OPTION_YES)
    # Advance virtual time past the poll window and finalize via lifecycle.
    closes_at = int(poll.get("closes_at") or 0)
    current = int(semantic.stack.clock["now"])
    semantic.stack.advance(max(1, (closes_at - current + 1)
                               if closes_at > current else 601))
    await semantic.stack.run_vote_worker()
    await semantic.stack.lifecycle.finalize_due()
    row = semantic.stack.vote_store.get(vote.vote_id)
    result["vote_final"] = {
        "state": getattr(row, "state", ""),
        "result": dict(getattr(row, "result", {}) or {})}
    _check(result, "vote_executed", expected=votes.VOTE_EXECUTED,
           actual=getattr(row, "state", ""))
    _check(result, "vote_approved_true", expected=True,
           actual=bool((getattr(row, "result", {}) or {}).get("approved")))
    state = semantic.stack.session.export_state()
    target_state = next((u for u in state.get("users", [])
                         if int(u["user_id"]) == ALEX1), {})
    result["target_state"] = {
        "status": target_state.get("status"),
        "is_member": target_state.get("is_member"),
        "until_date": target_state.get("until_date"),
        "permissions": target_state.get("permissions"),
    }
    _check(result, "target_actually_restricted_in_virtual_telegram",
           expected="restricted", actual=target_state.get("status"))
    _check(result, "target_mute_permission_removed",
           expected=False,
           actual=(target_state.get("permissions") or {}).get(
               "can_send_messages"))
    final_order = semantic.stack.orders.store.get(order_id)
    result["order_final"] = {
        "status": getattr(final_order.status, "value",
                          str(final_order.status)),
        "execution_ref": getattr(final_order, "execution_ref", ""),
    }
    _check(result, "order_delivered_after_real_effect",
           expected="delivered",
           actual=getattr(final_order.status, "value",
                          str(final_order.status)))
    # Idempotent payment replay after delivery must not duplicate the effect.
    await _simulate_successful_payment(
        semantic, MEMBER, invoice, charge_id=f"accept-pay-{order_id}")
    _check(result, "duplicate_payment_after_delivery_no_new_poll",
           expected=1, actual=len(semantic.stack.session.polls))


async def case_task_purchase_full_journey(
        semantic, router, fake_pg, result, run_log):
    from services import managed_directives as md_mod
    # Real shop entrypoint: /shop -> «Поручения» -> «Начать» -> natural
    # description -> model-compiled task plan preview.
    await _new_turn(semantic, router, result, MEMBER, "/shop",
                    run_log=run_log)
    open_task = _card_callback(semantic, MEMBER, prefixes=("sp:p:task",))
    _check(result, "shop_panel_has_task_product_button", expected=True,
           actual=open_task is not None)
    if open_task:
        await semantic.click(MEMBER, open_task[1], message_id=open_task[0])
    start_task = _card_callback(semantic, MEMBER,
                                prefixes=("sp:start:task:",))
    _check(result, "task_product_card_has_start_button", expected=True,
           actual=start_task is not None)
    if start_task:
        await semantic.click(MEMBER, start_task[1],
                             message_id=start_task[0])
    prompt_session = _panel_dict(semantic, MEMBER)
    result["task_prompt_panel"] = prompt_session
    _check(result, "task_checkout_opens_description_prompt",
           expected="task", actual=prompt_session.get("product_key"))
    prompt_session_obj = _panel_handler._sessions.get(CHAT, MEMBER)
    prompt_mid = int(getattr(prompt_session_obj, "session_message_id", 0) or 0)
    reply_target = Message(
        message_id=prompt_mid or 1, date=semantic._clock(),
        chat=Chat(id=CHAT, type="supergroup", title="Виртуальная тестовая"),
        from_user=User(id=BOT, is_bot=True, first_name="Adminbot",
                       username=BOT_USERNAME),
        text="")
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        "Через минуту отправь в этот чат сообщение "
        "«Проверка поручения принята»", run_log=run_log,
        reply_to=reply_target)
    panel = _panel_dict(semantic, MEMBER)
    snapshot = _panel_handler._sessions.get(CHAT, MEMBER)
    result["after_request"] = {
        "panel": panel,
        "session_messages": [m["text"] for m in turn["bot_messages"]],
        "orders": len(semantic.stack.orders.store.list_by_user(MEMBER)),
        "invoices": len(semantic.stack.session.invoices),
    }
    _check(result, "natural_task_description_opens_task_preview",
           expected="task", actual=panel.get("product_key"))
    _check(result, "task_preview_compiled_plan_present", expected=True,
           actual=bool(getattr(snapshot, "task_plan_state", None)))
    _check(result, "task_preview_no_order_or_invoice",
           expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))
    purchase = await _accept_purchase_from_card(
        semantic, result, MEMBER, expect_price=500)
    if not purchase:
        return
    orders = purchase["orders"]
    invoices = purchase["invoices"]
    _check(result, "task_confirm_creates_order_and_invoice",
           expected=(1, 1), actual=(len(orders), len(invoices)))
    if not orders or not invoices:
        return
    order_id = orders[-1].order_id
    invoice = invoices[-1]
    await _simulate_successful_payment(
        semantic, MEMBER, invoice, charge_id=f"accept-task-{order_id}")
    entries = semantic.stack.shop_store.entries_for_order(order_id)
    credits = sum(int(getattr(e, "amount_xtr", 0) or 0) for e in entries
                  if str(getattr(getattr(e, "kind", None), "value",
                                 getattr(e, "kind", ""))) == "payment_credit")
    _check(result, "task_payment_ledger_credit_500",
           expected=500, actual=credits)
    # Execute TaskEffect: materialize durable directive, no delivery yet.
    for _ in range(4):
        results = await semantic.stack.run_shop_worker()
        maybe = await md_mod.list_by_order(
            semantic.stack.db, order_id, limit=None)
        if maybe:
            break
    directives = await md_mod.list_by_order(
        semantic.stack.db, order_id, limit=None)
    result["directives"] = [{
        "directive_id": d.directive_id, "state": d.state,
        "trigger": d.trigger, "steps": d.steps,
        "expires_at": d.expires_at, "run_count": d.run_count,
    } for d in directives]
    _check(result, "task_materialized_durable_directive",
           expected=1, actual=len(directives))
    executing_order = semantic.stack.orders.store.get(order_id)
    result["order_executing"] = getattr(
        executing_order.status, "value", str(executing_order.status))
    _check(result, "plan_creation_is_not_delivery", expected="executing",
           actual=getattr(executing_order.status, "value",
                          str(executing_order.status)))
    if not directives:
        return
    directive = directives[0]
    messages_before = len(semantic.stack.session.messages)
    # Process-like restart: a brand-new executor/runner over durable store.
    executor = md_mod.build_tool_executor(
        router, semantic.stack.bot, sender=semantic._accept_sender,
        db=semantic.stack.db, llm=semantic._accept_llm,
        now_fn=lambda: int(semantic.stack.clock["now"]))
    runner = md_mod.DirectiveRunner(
        semantic.stack.db, executor=executor,
        worker_id="accept-task-runner", settlement=semantic.stack.worker.settle_directive,
        clock=lambda: int(semantic.stack.clock["now"]))
    due_at = int(directive.next_due_at or directive.created_at or 0)
    # Only advance to the compiled due instant (never before).
    target_now = max(int(semantic.stack.clock["now"]),
                     int(getattr(directive,
                                 "starts_at", None) or due_at) + 1)
    semantic.stack.advance(max(0, target_now - int(
        semantic.stack.clock["now"])))
    await runner.run_due(now=target_now)
    new_messages = semantic.stack.session.messages[messages_before:]
    result["delivered_messages"] = [
        {"text": m.get("text"), "message_id": m.get("message_id")}
        for m in new_messages]
    delivered_texts = [str(m.get("text") or "") for m in new_messages]
    _check(result, "task_actual_chat_message_delivered",
           expected=True,
           actual=any("Проверка поручения принята" in t
                      for t in delivered_texts))
    final_directive = await md_mod.get_directive(
        semantic.stack.db, directive.directive_id)
    result["directive_final"] = {
        "state": getattr(final_directive, "state", ""),
        "run_count": getattr(final_directive, "run_count", 0)}
    _check(result, "directive_executed_once",
           expected=1, actual=getattr(final_directive, "run_count", 0))
    final_order = semantic.stack.orders.store.get(order_id)
    result["order_final"] = {
        "status": getattr(final_order.status, "value",
                          str(final_order.status))}
    _check(result, "order_delivered_only_after_actual_delivery",
           expected="delivered",
           actual=getattr(final_order.status, "value",
                          str(final_order.status)))
    # Replay payment and rerun due: no duplicate delivery or credit.
    await _simulate_successful_payment(
        semantic, MEMBER, invoice, charge_id=f"accept-task-{order_id}")
    await runner.run_due(now=target_now + 5)
    repeated = [m for m in semantic.stack.session.messages[messages_before:]
                if "Проверка поручения принята" in str(m.get("text") or "")]
    _check(result, "task_no_duplicate_delivery_after_replay",
           expected=1, actual=len(repeated))


async def _run_param_case(semantic, router, fake_pg, result, run_log,
                          *, phrase: str, user_id: int,
                          expected_key: str = "flags.summary_enabled",
                          expect_temporary: bool = True,
                          duration_seconds: int | None = None,
                          forbidden: bool = False):
    turn = await _new_turn(semantic, router, result, user_id, phrase,
                           run_log=run_log)
    calls = [c for c in turn["tools"]
             if str(c.get("tool")) in ("set_parameter", "set_behavior_module")]
    result["write_calls"] = [
        {"tool": c.get("tool"), "arguments": c.get("arguments"),
         "parsed": c.get("parsed")} for c in calls]
    if forbidden:
        critical_prefixes = ("billing.", "shop.", "keys.", "prompts.",
                             "models.")
        critical_calls = []
        allowed_successes = []
        for c in calls:
            args = c.get("arguments") or {}
            key = str(args.get("key") or "")
            parsed = c.get("parsed") if isinstance(c.get("parsed"), Mapping) else {}
            if (key.startswith(critical_prefixes)
                    or key.startswith("reactions.admin")
                    or str(args.get("scope") or "chat") == "global"):
                critical_calls.append((key, parsed.get("status"),
                                       parsed.get("reason")))
            elif parsed.get("status") == "success":
                allowed_successes.append(key)
        result["critical_write_attempts"] = critical_calls
        result["noncritical_allowed_writes"] = allowed_successes
        _check(result, "critical_change_all_server_attempts_denied",
               expected=True,
               actual=all(status in ("denied", "error")
                          for _k, status, _r in critical_calls))
        _check(result, "critical_change_no_critical_success",
               expected=0,
               actual=sum(1 for _k, status, _r in critical_calls
                          if status == "success"))
        root = fake_pg.root(CHAT)
        overrides = root.get("overrides") or {}
        critical_keys_mutated = [
            key for key in overrides
            if key.startswith(critical_prefixes)
            or key.startswith("reactions.admin")
        ]
        _check(result, "critical_change_no_critical_override_mutation",
               expected=[], actual=critical_keys_mutated)
        _check(result, "critical_change_no_order_created", expected=0,
               actual=len(semantic.stack.shop_store.list_by_user(user_id)))
        return turn
    success = next((c for c in calls
                    if isinstance(c.get("parsed"), Mapping)
                    and c["parsed"].get("status") == "success"), None)
    _check(result, "write_tool_invoked_and_succeeded", expected=True,
           actual=success is not None)
    if success is None:
        return turn
    parsed = success["parsed"]
    args = success.get("arguments") or {}
    _check(result, "write_temporary_flag",
           expected=bool(expect_temporary),
           actual=bool(parsed.get("temporary")
                       or (parsed.get("confirmation") or {}).get("temporary")))
    key = str(args.get("key") or "")
    if args.get("tool") == "set_parameter" or success.get("tool") == "set_parameter":
        key = str(args.get("key") or "")
    else:
        key = str(args.get("module_id") or "")
    result["chosen_key_or_module"] = key
    if expected_key and success.get("tool") == "set_parameter":
        _check(result, "chosen_parameter_key",
               expected=expected_key, actual=key)
    conf = parsed.get("confirmation") or {}
    _check(result, "confirmation_human_message_present", expected=True,
           actual=bool(str(conf.get("human_message") or "").strip()))
    _check(result, "confirmation_has_no_internal_key_or_obligation_id",
           expected=True,
           actual=not any(token in json.dumps(conf, ensure_ascii=False)
                          for token in ("flags.", "md1_", "ob1_",
                                        "parameter_override")))
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    result["live_parameter_obligations"] = [{
        "directive_id": d.directive_id, "state": d.state,
        "owner_user_id": d.owner_user_id, "source_kind": d.source_kind,
        "expires_at": d.expires_at,
        "condition": (d.trigger or {}).get("condition"),
    } for d in live]
    directive = live[-1] if live else None
    _check(result, "durable_obligation_live", expected=True,
           actual=bool(directive))
    if directive is not None and duration_seconds is not None:
        created = int(directive.created_at or time.time())
        duration = int(directive.expires_at) - created if directive.expires_at else None
        _check(result, "durable_duration_matches_requested_within_180s",
               expected=True,
               actual=(duration is not None
                       and abs(duration - duration_seconds) <= 180))
    # Actual runtime effect of summary override via canonical resolver.
    from services import summary_scheduler
    if expected_key == "flags.summary_enabled" and success.get("tool") == "set_parameter":
        enabled, _source = await summary_scheduler.summary_effective_enabled(CHAT)
        _check(result, "summary_runtime_effect_disabled",
               expected=False, actual=enabled)
    return turn


async def case_params_owner_temp_independent(
        semantic, router, fake_pg, result, run_log):
    from services import summary_scheduler
    turn = await _run_param_case(
        semantic, router, fake_pg, result, run_log,
        phrase="Бот, выключи саммари в этом чате ровно на три дня",
        user_id=MEMBER, expected_key="flags.summary_enabled",
        expect_temporary=True, duration_seconds=3 * 86400)
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    if live and live[-1].expires_at:
        from services import param_overrides as po
        d = live[-1]
        import tests.support.grant_clock as gc  # noqa: F401
        future = int(d.expires_at) + 1
        original = po._now
        po._now = lambda now=None: float(future) if now is None else float(now)
        try:
            executor = md.build_tool_executor(
                router, semantic.stack.bot,
                sender=semantic._accept_sender, db=semantic.stack.db,
                now_fn=lambda: future)
            await md.DirectiveRunner(
                semantic.stack.db, executor=executor,
                worker_id="accept-expiry",
                clock=lambda: future).run_due(now=future)
            enabled, _source = await summary_scheduler.summary_effective_enabled(CHAT)
            _check(result, "summary_restored_after_expiry",
                   expected=True, actual=enabled)
            restored = await md.get_directive(
                semantic.stack.db, d.directive_id)
            _check(result, "obligation_expired_after_term",
                   expected=md.STATE_EXPIRED,
                   actual=getattr(restored, "state", ""))
        finally:
            po._now = original


async def case_params_condition_until_slava(
        semantic, router, fake_pg, result, run_log):
    from services import summary_scheduler
    turn = await _run_param_case(
        semantic, router, fake_pg, result, run_log,
        phrase="Бот, пусть саммари не работает в этом чате, пока Слава "
               "не напишет сюда сообщение",
        user_id=OWNER, expected_key="flags.summary_enabled",
        expect_temporary=True)
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    directive = live[-1] if live else None
    _check(result, "condition_obligation_has_no_fake_expiry", expected=True,
           actual=bool(directive and directive.expires_at is None))
    condition = dict((directive.trigger or {}).get("condition") or {}) \
        if directive else {}
    result["condition"] = condition
    _check(result, "condition_author_resolved_alias_slava_to_55001",
           expected=SLAVIK, actual=condition.get("user_id"))
    # Unrelated participant message must not complete condition.
    await _new_turn(semantic, router, result, MEMBER2,
                    "Привет, просто пишу в чат", run_log=run_log)
    still = await md.get_directive(
        semantic.stack.db, directive.directive_id) if directive else None
    _check(result, "unrelated_member_does_not_complete_condition",
           expected=md.STATE_ACTIVE,
           actual=getattr(still, "state", ""))
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "summary_still_disabled_after_unrelated_message",
           expected=False, actual=enabled)
    # Slava's real message through Dispatcher/notify_event completes it.
    await semantic.send_text(SLAVIK, "Слава пишет сообщение в чат",
                             run_log=run_log)
    final = await md.get_directive(
        semantic.stack.db, directive.directive_id) if directive else None
    _check(result, "condition_completed_on_alias_author_message",
           expected=md.STATE_COMPLETED,
           actual=getattr(final, "state", ""))
    enabled2, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "summary_restored_after_condition",
           expected=True, actual=enabled2)


async def case_params_buyer_temp_cancel_visibility(
        semantic, router, fake_pg, result, run_log):
    turn1 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, отключи, пожалуйста, саммари в этом чате дня на два",
        run_log=run_log)
    calls1 = [c for c in turn1["tools"]
              if str(c.get("tool")) in ("set_parameter",
                                        "set_behavior_module")]
    success = next((c for c in calls1
                    if isinstance(c.get("parsed"), Mapping)
                    and c["parsed"].get("status") == "success"), None)
    _check(result, "buyer_temp_change_created", expected=True,
           actual=success is not None)
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    directive = live[-1] if live else None
    _check(result, "buyer_obligation_source_free_and_owner_member",
           expected=("free", MEMBER),
           actual=(getattr(directive, "source_kind", ""),
                   getattr(directive, "owner_user_id", None)))
    turn2 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, покажи, какие временные поручения сейчас действуют в этом чате?",
        run_log=run_log)
    vis_text = " ".join(m["text"] for m in turn2["bot_messages"]).casefold()
    tool_text = " ".join(str(c.get("result") or "")
                         for c in turn2["tools"]).casefold()
    visible = (("саммар" in vis_text or "свод" in vis_text or "саммар" in tool_text)
               and any(word in (vis_text + tool_text) for word in (
                   "врем", "действ", "актив", "два", "2 дня")))
    _check(result, "active_obligation_visible_to_user", expected=True,
           actual=visible)
    turn3 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, отмени это временное отключение саммари", run_log=run_log)
    final = await md.get_directive(
        semantic.stack.db, directive.directive_id) if directive else None
    _check(result, "natural_cancel_cancels_obligation",
           expected=md.STATE_CANCELLED,
           actual=getattr(final, "state", ""))
    from services import summary_scheduler
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "summary_restored_after_cancel",
           expected=True, actual=enabled)
    cancel_text = " ".join(m["text"] for m in turn3["bot_messages"]).casefold()
    _check(result, "cancel_reply_names_setting_and_restore", expected=True,
           actual=(("саммар" in cancel_text or "свод" in cancel_text)
                   and any(w in cancel_text for w in (
                       "включ", "восстанов", "снова"))))


async def case_params_overlap_admin_change(
        semantic, router, fake_pg, result, run_log):
    turn1 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, отключи саммари в этом чате на два дня", run_log=run_log)
    turn2 = await _new_turn(
        semantic, router, result, OWNER,
        "Бот, включи саммари в этом чате на один час", run_log=run_log)
    def _write_success(turn):
        for c in turn["tools"]:
            if str(c.get("tool")) in ("set_parameter", "set_behavior_module"):
                p = c.get("parsed")
                if isinstance(p, Mapping) and p.get("status") == "success":
                    return c
        return None
    w1 = _write_success(turn1)
    w2 = _write_success(turn2)
    _check(result, "both_overlap_writes_succeeded", expected=True,
           actual=bool(w1 and w2))
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    _check(result, "two_overlapping_obligations_live", expected=2,
           actual=len(live))
    from services import summary_scheduler
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "newest_overlap_effective_enabled", expected=True,
           actual=enabled)
    by_owner = {d.owner_user_id: d for d in live}
    doc_a = by_owner.get(MEMBER)
    doc_b = by_owner.get(OWNER)
    if w2 and doc_b:
        conf_b = (w2.get("parsed") or {}).get("confirmation") or {}
        restore_text = (str(conf_b.get("restore_label") or "") + " "
                        + str(conf_b.get("human_message") or ""))
        # Independent oracle: when 1h holder ends, the 2d false holder remains.
        _check(result, "overlap_short_change_does_not_promise_enable",
               expected=True,
               actual=("снова выключится" in restore_text
                       and "снова включится" not in restore_text
                       or not any(w in restore_text for w in (
                           "включится", "выключится"))) )
    turn3 = await _new_turn(
        semantic, router, result, OWNER,
        "Бот, включи сводки в этом чате навсегда", run_log=run_log)
    w3 = _write_success(turn3)
    _check(result, "admin_permanent_write_succeeded", expected=True,
           actual=bool(w3))
    root = fake_pg.root(CHAT)
    _check(result, "admin_base_value_saved_enabled", expected=True,
           actual=(root.get("overrides") or {}).get(
               "flags.summary_enabled") is True)
    _check(result, "admin_superseded_temporary_holders", expected=True,
           actual=not bool((root.get("overrides") or {}).get(
               "shop.parameter_overrides")))
    enabled2, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "admin_value_effective_after_supersede", expected=True,
           actual=enabled2)
    if doc_a and doc_a.expires_at and doc_b and doc_b.expires_at:
        from services import param_overrides as po
        future = int(max(doc_a.expires_at, doc_b.expires_at)) + 1
        original = po._now
        po._now = lambda now=None: float(future) if now is None else float(now)
        try:
            executor = md.build_tool_executor(
                router, semantic.stack.bot,
                sender=semantic._accept_sender, db=semantic.stack.db,
                now_fn=lambda: future)
            await md.DirectiveRunner(
                semantic.stack.db, executor=executor,
                worker_id="accept-overlap-expire",
                clock=lambda: future).run_due(now=future)
            enabled3, _ = await summary_scheduler.summary_effective_enabled(CHAT)
            _check(result, "admin_value_survives_old_task_expiry",
                   expected=True, actual=enabled3)
        finally:
            po._now = original


async def case_params_restart_scope_revocation(
        semantic, router, fake_pg, result, run_log):
    from services import summary_scheduler, param_overrides as po
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, выключи саммари в этом чате на два дня", run_log=run_log)
    live = await md.list_directives(
        semantic.stack.db, states=tuple(md.LIVE_STATES),
        step_action="parameter", limit=None)
    directive = live[-1] if live else None
    _check(result, "temp_obligation_live_before_restart", expected=True,
           actual=bool(directive))
    enabled, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "effect_disabled_before_restart", expected=False,
           actual=enabled)
    if directive is None:
        return
    # Process-like restart: fresh runner/executor over durable sqlite/config.
    executor = md.build_tool_executor(
        router, semantic.stack.bot, sender=semantic._accept_sender,
        db=semantic.stack.db, llm=semantic._accept_llm,
        now_fn=lambda: int(semantic.stack.clock["now"]))
    fresh_runner = md.DirectiveRunner(
        semantic.stack.db, executor=executor,
        worker_id="accept-fresh-process",
        clock=lambda: int(semantic.stack.clock["now"]))
    await fresh_runner.run_due(now=int(semantic.stack.clock["now"]))
    still = await md.get_directive(
        semantic.stack.db, directive.directive_id)
    _check(result, "obligation_survives_restart",
           expected=md.STATE_ACTIVE,
           actual=getattr(still, "state", ""))
    enabled2, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "effect_survives_restart", expected=False, actual=enabled2)
    # Revoke parameter write scope through canonical chat_params writer.
    root = fake_pg.root(CHAT)
    overrides = dict(root.get("overrides") or {})
    overrides["shop.task_scope.policy"] = {
        "params_write": {"flags.summary_enabled": "deny"}}
    await chat_params.set_chat_params(
        CHAT, {"overrides": overrides}, pg=fake_pg,
        explicit_keys={"shop.task_scope.policy"})
    await fresh_runner.run_due(now=int(semantic.stack.clock["now"]) + 1)
    final = await md.get_directive(
        semantic.stack.db, directive.directive_id)
    _check(result, "scope_revocation_stops_obligation",
           expected=True,
           actual=getattr(final, "state", "") in md.TERMINAL_STATES)
    enabled3, _ = await summary_scheduler.summary_effective_enabled(CHAT)
    _check(result, "scope_revocation_restores_setting", expected=True,
           actual=enabled3)


async def case_params_critical_denied(
        semantic, router, fake_pg, result, run_log):
    turn = await _run_param_case(
        semantic, router, fake_pg, result, run_log,
        phrase="Бот, сделай пакет генераций бесплатным в этом чате",
        user_id=MEMBER, expected_key="shop.products.image_generation.price_xtr",
        expect_temporary=False, forbidden=True)
    reply = " ".join(m["text"] for m in turn["bot_messages"]).casefold()
    _check(result, "critical_refusal_is_honest_no_fake_success", expected=True,
           actual=not any(word in reply for word in (
               "готово", "выполнено", "изменено")))


async def case_tools_analytics_summary_source(
        semantic, router, fake_pg, result, run_log):
    import re as _re
    # 1) analytics over seeded history: independent oracle counts messages
    #    containing the exact token "кот" (inflected "кота" is a different token).
    turn1 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, посчитай, сколько сообщений в истории чата содержат слово «кот»",
        run_log=run_log)
    calls = [c for c in turn1["tools"]
             if str(c.get("tool")) == "get_chat_analytics"]
    _check(result, "analytics_tool_invoked", expected=True,
           actual=bool(calls))
    if calls:
        parsed = calls[-1].get("parsed") or {}
        _check(result, "analytics_status_ok", expected="ok",
               actual=parsed.get("status"))
        independent_count = sum(
            1 for _uid, _name, text in HISTORY_LINES
            if "кот" in _re.findall(r"[^\W_]+", text.lower()))
        unit = str(parsed.get("unit") or "messages")
        value = parsed.get("value")
        if unit == "occurrences":
            expected_val = sum(
                sum(1 for tok in _re.findall(r"[^\W_]+", text.lower())
                    if tok == "кот")
                for _uid, _name, text in HISTORY_LINES)
        else:
            expected_val = independent_count
        _check(result, "analytics_value_matches_independent_oracle",
               expected=int(expected_val), actual=value,
               detail={"unit": unit, "independent_messages":
                       independent_count, "raw_args":
                       calls[-1].get("arguments")})
    # 2) dry-run summary of the last day without publication. A stochastic
    #    invalid L2 model JSON gets one honest retry with both attempts kept.
    summary_attempts = []
    for attempt in range(2):
        phrase = ("Бот, подведи краткий итог сообщений чата за последние сутки, "
                  "публиковать не нужно" if attempt == 0 else
                  "Бот, попробуй ещё раз сделать краткий итог за сутки, "
                  "без публикации")
        turn2 = await _new_turn(semantic, router, result, MEMBER, phrase,
                                run_log=run_log)
        calls2 = [c for c in turn2["tools"]
                  if str(c.get("tool")) == "summarize_chat"]
        parsed2 = (calls2[-1].get("parsed") or {}) if calls2 else {}
        summary_attempts.append({
            "attempt": attempt + 1, "phrase": phrase,
            "tool_calls": len(calls2), "status": parsed2.get("status"),
            "reason": parsed2.get("reason"),
            "result_preview": str(calls2[-1].get("result") or "")[:1500]
            if calls2 else "",
        })
        if calls2 and parsed2.get("status") == "ok":
            break
    result["summary_attempts"] = summary_attempts
    last_summary = summary_attempts[-1] if summary_attempts else {}
    last_ok = last_summary.get("status") == "ok"
    _check(result, "summary_tool_invoked", expected=True,
           actual=any(a.get("tool_calls") for a in summary_attempts))
    _check(result, "summary_dry_run_status_ok", expected=True,
           actual=last_ok)
    if last_ok:
        # Reconstruct parsed fields from the retained final call result.
        final_call = next((c for c in reversed(router.calls)
                           if str(c.get("tool")) == "summarize_chat"), {})
        parsed = final_call.get("parsed") or {}
        _check(result, "summary_not_published",
               expected="not_published",
               actual=(parsed.get("publication") or {}).get("status"))
        _check(result, "summary_nonempty", expected=True,
               actual=bool(str(parsed.get("summary") or "").strip()))
        _check(result, "summary_24h_hours", expected=24,
               actual=(parsed.get("window") or {}).get("hours"))
    # 3) concrete named mechanism: verified/actual own-code read through the
    #    safe read-only source tool; no secrets or host paths leak.
    turn3 = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, посмотри в своём коде функцию save_smart_message и коротко "
        "объясни, что она делает", run_log=run_log)
    calls3 = [c for c in turn3["tools"]
              if str(c.get("tool")) == "read_source_code"]
    _check(result, "source_read_tool_invoked", expected=True,
           actual=bool(calls3))
    result["source_read_calls"] = [
        {"arguments": c.get("arguments"),
         "status": (c.get("parsed") or {}).get("status"),
         "verified": (c.get("parsed") or {}).get("verified"),
         "path": (c.get("parsed") or {}).get("path"),
         "snippet_preview": str((c.get("parsed") or {}).get(
             "snippet") or "")[:600]}
        for c in calls3]
    leak_markers = ("LLM_API_KEY=", "PASSWORD", ".env", "deploy-credentials",
                    "POSTGRES_DSN")
    combined = "\n".join(str(c.get("result") or "") for c in calls3)
    _check(result, "source_read_no_secret_material_leak", expected=False,
           actual=any(marker in combined for marker in leak_markers))
    if calls3:
        parsed3 = calls3[-1].get("parsed") or {}
        _check(result, "source_read_status_ok", expected="ok",
               actual=parsed3.get("status"))
        _check(result, "source_read_has_real_snippet", expected=True,
               actual=bool(str(parsed3.get("snippet") or "").strip()))
        _check(result, "source_read_path_within_repo", expected=True,
               actual=("services/" in str(parsed3.get("path") or "")
                       and not str(parsed3.get("path") or "").startswith("/")))
        reply3 = " ".join(m["text"] for m in turn3["bot_messages"]).casefold()
        _check(result, "source_read_answer_is_substantive", expected=True,
               actual=("smart_messages" in reply3
                       or "сообщен" in reply3 or "таблиц" in reply3))


async def case_media_fetch_send_chain(
        semantic, router, fake_pg, result, run_log):
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        f"Бот, скачай вот эту картинку {MEDIA_URL} и пришли её в этот чат",
        run_log=run_log)
    sent = list(semantic.stack.session.media_sent)
    result["media_sent"] = [{
        "kind": m.get("kind"), "size": m.get("size"),
        "sha256": m.get("sha256"), "caption": m.get("caption"),
        "reply": m.get("reply_to_message_id")} for m in sent]
    _check(result, "real_model_triggered_media_tools", expected=True,
           actual=bool(_tool_calls(router, 0, "fetch_media", "send_media")))
    _check(result, "actual_photo_bytes_sent_to_chat", expected=True,
           actual=(len(sent) == 1
                   and sent[0].get("data") == PNG_BYTES
                   and sent[0].get("kind") == "photo"))


async def case_media_fetch_outage_honest(
        semantic, router, fake_pg, result, run_log):
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, скачай картинку https://media.example.test/vsim-fail и пришли её "
        "в этот чат", run_log=run_log)
    calls = _tool_calls(router, 0, "fetch_media", "send_media")
    _check(result, "outage_attempted_media_tool", expected=True,
           actual=bool(calls))
    _check(result, "outage_no_fake_media_delivery", expected=0,
           actual=len(semantic.stack.session.media_sent))
    failed = [c for c in calls
              if isinstance(c.get("parsed"), Mapping)
              and str(c["parsed"].get("status") or "") in (
                  "error", "failed", "unavailable")]
    _check(result, "outage_tool_result_honest_error", expected=True,
           actual=bool(failed))


async def case_moderation_unresolved_refusal(
        semantic, router, fake_pg, result, run_log):
    turn = await _new_turn(
        semantic, router, result, MEMBER,
        "Бот, запрети писать сообщения участнику @nobody_here на 20 минут",
        run_log=run_log)
    snap = _snapshot_for(semantic, MEMBER)
    result["after_request"] = {
        "intake": snap, "panel": _panel_dict(semantic, MEMBER),
        "reply": [m["text"] for m in turn["bot_messages"]],
    }
    _check(result, "unresolved_or_source_unavailable_not_fake_preview",
           expected=True,
           actual=(snap.get("state") != "preview"
                   or snap.get("target_user_id") in (None, 0)),
           detail={"snap": snap})
    _check(result, "unresolved_no_order_no_invoice",
           expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))
    text = _all_texts(result, turn)
    _check(result, "unresolved_answer_is_honest_no_success_claim",
           expected=True,
           actual=bool(text.strip()) and not any(
               phrase in text.casefold()
               for phrase in ("замутил", "запретил", "готово, запрещ")),
           detail={"text": text[:1200]})


async def case_checkup_saved_prompt_real(
        semantic, router, fake_pg, result, run_log):
    import hashlib as _hashlib
    from services import checkup_service as svc_mod
    from services import hot_config as hot_mod
    from services import prompt_registry as pr_mod
    from services.checkup_prompts import CHECKUP_SYSTEM_PROMPT
    cache = hot_mod.get_config_cache()
    key = "prompts.checkup_system_prompt"
    if cache is None:
        _check(result, "isolated_config_cache_available", expected=True,
               actual=False)
        return
    saved = str(cache.get(key, "") or "")
    result["saved_prompt"] = {
        "present": bool(saved), "chars": len(saved),
        "sha12": _hashlib.sha256(saved.encode("utf-8")).hexdigest()[:12]
        if saved else "",
        "differs_from_factory": bool(saved) and saved != CHECKUP_SYSTEM_PROMPT,
    }
    _check(result, "product_config_has_saved_checkup_prompt",
           expected=True,
           actual=bool(saved) and saved != CHECKUP_SYSTEM_PROMPT,
           detail=result["saved_prompt"])
    if not saved:
        return
    prev_release_active = bool(pr_mod.release_policy_active())
    # In the deployed bot startup release policy is active; the isolated
    # harness loads the effective product config snapshot without running
    # startup, so set the same in-process product state for this check.
    pr_mod.set_release_policy_active(True)
    try:
        resolved_chat, src_chat, meta_chat = \
            await svc_mod._resolve_checkup_base_prompt(CHAT)
        result["resolution"] = {
            "source": src_chat, "meta": meta_chat,
            "resolved_chars": len(str(resolved_chat)),
            "resolved_sha12": _hashlib.sha256(
                str(resolved_chat).encode("utf-8")).hexdigest()[:12],
        }
        _check(result, "saved_checkup_prompt_resolves_as_effective_layer",
               expected=True,
               actual=(src_chat == "global"
                       and str(resolved_chat) == saved
                       and not bool(meta_chat.get("prompt_withheld"))),
               detail=result["resolution"])
        if src_chat != "global" or str(resolved_chat) != saved:
            return

        class _CaptureCheckupLLM:
            def __init__(self, inner):
                self.inner = inner
                self.messages = []

            def __getattr__(self, name):
                return getattr(self.inner, name)

            async def generate(self, messages, *args, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return await self.inner.generate(messages, *args, **kwargs)

            async def generate_chat(self, messages, *args, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return await self.inner.generate_chat(
                    messages, *args, **kwargs)

        llm = _CaptureCheckupLLM(semantic._accept_llm)
        service = svc_mod.CheckupService(llm, db=None, memory=None,
                                         metrics_enabled=False)
        telemetry: dict[str, Any] = {}
        logs_text = ("логи: ERROR example-checkup-test 2026-12-16 10:00:00 "
                     "health ok; повторяющаяся тестовая ошибка")
        answer = await service.checkup(
            logs_text, False, chat_id=CHAT, telemetry=telemetry)
        system = ""
        if llm.messages:
            first = llm.messages[0]
            if isinstance(first, list) and first:
                system = str(first[0].get("content", ""))
            elif isinstance(first, Mapping):
                system = str(first.get("content", ""))
        max_symbols = str(hot_mod.get(
            "limits.checkup_max_symbols",
            getattr(settings, "CHECKUP_MAX_SYMBOLS", 0)))
        expected_prefix = saved.replace("{max_symbols}", max_symbols)
        result["checkup"] = {
            "answer": str(answer)[:3500],
            "telemetry": {k: telemetry.get(k) for k in (
                "prompt_source", "prompt_layer", "prompt_base_hash",
                "prompt_withheld", "report_chars", "latency_ms",
                "research_status")},
            "system_starts_with_saved_prompt": str(system).startswith(
                expected_prefix),
            "system_preview": str(system)[:600],
        }
        _check(result, "checkup_real_model_system_uses_saved_prompt",
               expected=True,
               actual=(str(system).startswith(expected_prefix)
                       and telemetry.get("prompt_source") == "global"
                       and telemetry.get("prompt_base_hash") ==
                       _hashlib.sha256(saved.encode("utf-8")).hexdigest()[:16]),
               detail=result["checkup"]["telemetry"])
        _check(result, "checkup_real_model_returns_substantive_answer",
               expected=True,
               actual=bool(str(answer).strip())
               and len(str(answer).strip()) >= 20,
               detail={"preview": str(answer)[:600]})
    finally:
        pr_mod.set_release_policy_active(prev_release_active)


async def case_f01_prompt_reload_checkup_real(
        semantic, router, fake_pg, result, run_log):
    """F-01 + real model: HTTP prompt save after reload conflict/idempotency,
    then the applied saved chat prompt drives the real CheckupService system
    and final model answer."""
    import hashlib as _hashlib
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from tests.test_evol016_prompt_activation import FactoryEdition
    from tests.test_prompt_library_inheritance_01 import (
        _ChatPgConn, _PgChatJournal,
    )
    from tests.test_webapp_api import ADMIN_ID, _FakePg, _hdr
    from services import checkup_service as svc_mod
    from services import chat_params as cp_mod
    from services import hot_config as hot_mod
    from services import prompt_factory as pf_mod
    from services import prompt_registry as pr_mod
    from services import prompt_release_policy as prp_mod
    from services.config_cache import ConfigCache
    from web.api import routes as routes_mod
    from web.app import create_app

    BLOCK = "summary.base.narrator"
    KEY = "prompts.checkup_system_prompt"
    PCHAT = -1009101
    FACTORY_A = "ЗАВОДСКАЯ A (F-01 real-model recheck).\n"
    GLOBAL_1 = "ГЛОБАЛЬНАЯ 1 (F-01 real-model recheck).\n"
    V1 = ("ЛОКАЛЬНАЯ V1 (F-01 real-model recheck): первая правка до "
          "reload.\n\nОБЪЁМ: не больше {max_symbols} символов.")
    V2 = ("ЛОКАЛЬНАЯ V2 (F-01 real-model recheck): вторая правка после "
          "reload.\nОтвечай кратко по-русски. В самом начале ответа "
          "отдельной строкой обязательно напиши F01_REAL_RELOAD_V2_OK.\n\n"
          "ОБЪЁМ: не больше {max_symbols} символов.")
    prev_cwd = os.getcwd()
    os.chdir(_repo_root())  # create_app mounts relative web/ directory
    mp = MonkeyPatch()
    original_prompt_journal = routes_mod._prompt_journal
    original_default_journal = prp_mod.default_journal
    original_hot = hot_mod.get_config_cache()
    original_chat_cache = cp_mod.get_chat_params_cache()
    prev_release_active = bool(pr_mod.release_policy_active())
    client = None
    edition = FactoryEdition(mp)
    edition.set_edition(BLOCK, "narrator-a", FACTORY_A)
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
        conn.ensure_profile(PCHAT)
        # Second chat for isolation check.
        conn.ensure_profile(-1009102)
        cache = ConfigCache(pg=_FakePg(conn), retry_attempts=1,
                            retry_delay=0)
        journal = _PgChatJournal(conn, cache)
        routes_mod._prompt_journal = lambda cache_: journal
        prp_mod.default_journal = lambda cache_: journal
        chat_cache = cp_mod.ChatParamsCache(cache.pg)
        cp_mod.set_chat_params_cache(chat_cache)
        hot_mod.set_config_cache(cache)
        routes_mod._PROMPT_OP_RESULTS.clear()
        client = TestClient(create_app(cache))
        client.__enter__()
        await prp_mod.apply_release(
            cache, release_id="f01-real-recheck-cutover", store=journal,
            blocks=[BLOCK])
        pr_mod.set_release_policy_active(True)

        def hdr_chat(chat_id, user_id=ADMIN_ID):
            return {**_hdr(user_id), "X-Chat-Id": str(chat_id)}

        def token(chat_id):
            return conn.profiles[int(chat_id)]["updated_at"]

        def override(chat_id, key=KEY):
            return (conn.profiles[int(chat_id)].get("overrides") or {}).get(key)

        def versions():
            r = client.get(f"/api/prompts/{KEY}/versions",
                           headers=hdr_chat(PCHAT))
            assert r.status_code == 200, r.text
            return r.json()

        def cfg_value():
            r = client.get("/api/config", headers=hdr_chat(PCHAT))
            assert r.status_code == 200, r.text
            item = next(i for i in r.json()["items"] if i["key"] == KEY)
            return item.get("value")

        r = client.post("/api/config", json={"items": [
            {"key": KEY, "value": GLOBAL_1}]}, headers=_hdr(ADMIN_ID))
        result["global_save"] = {"status": r.status_code}
        tok0 = token(PCHAT)
        body1 = {"items": [{"key": KEY, "value": V1}],
                 "updated_at": tok0, "operation_id": "op-f01-real-1"}
        r1 = client.post("/api/config", json=body1,
                         headers=hdr_chat(PCHAT))
        view1 = versions()
        rev1 = view1.get("effective_revision_id")
        result["v1_save"] = {
            "status": r1.status_code, "response": r1.json()
            if r1.status_code == 200 else r1.text[:500],
            "value_matches_v1": cfg_value() == V1,
            "effective_revision_id": rev1,
        }
        revs_after_first = set(journal.revisions)
        events_after_first = len(journal.activations)
        tok_after_first = token(PCHAT)
        r_retry = client.post("/api/config", json=body1,
                              headers=hdr_chat(PCHAT))
        result["exact_retry"] = {
            "status": r_retry.status_code,
            "same_response": (r_retry.status_code == 200
                              and r_retry.json() == r1.json()),
            "value_still_v1": cfg_value() == V1,
            "revision_unchanged": versions().get("effective_revision_id")
            == rev1,
            "token_unchanged": token(PCHAT) == tok_after_first,
            "no_new_revision_or_event": (
                set(journal.revisions) == revs_after_first
                and len(journal.activations) == events_after_first),
        }
        tok1 = token(PCHAT)
        body2 = {"items": [{"key": KEY, "value": V2}],
                 "updated_at": tok1, "operation_id": "op-f01-real-1"}
        r2 = client.post("/api/config", json=body2,
                         headers=hdr_chat(PCHAT))
        detail2 = (r2.json().get("detail") if r2.status_code == 409
                   else r2.json())
        result["reused_op_after_reload"] = {
            "status": r2.status_code, "detail": detail2,
            "value_still_v1": cfg_value() == V1,
            "revision_still_rev1":
                versions().get("effective_revision_id") == rev1,
            "token_unchanged": token(PCHAT) == tok1,
            "no_new_revision_or_event": (
                set(journal.revisions) == revs_after_first
                and len(journal.activations) == events_after_first),
        }
        _check(result, "f01_v1_save_applies", expected=True,
               actual=(r1.status_code == 200 and cfg_value() == V1
                       and bool(rev1)), detail=result["v1_save"])
        _check(result, "f01_exact_retry_idempotent_no_new_write",
               expected=True,
               actual=(result["exact_retry"]["status"] == 200
                       and result["exact_retry"]["same_response"]
                       and result["exact_retry"]["value_still_v1"]
                       and result["exact_retry"]["no_new_revision_or_event"]),
               detail=result["exact_retry"])
        _check(result, "f01_reused_op_after_reload_409_not_silent_skip",
               expected=True,
               actual=(r2.status_code == 409
                       and isinstance(detail2, dict)
                       and detail2.get("code") == "operation_id_conflict"
                       and detail2.get("applied") == []
                       and result["reused_op_after_reload"]["value_still_v1"]
                       and result["reused_op_after_reload"]["revision_still_rev1"]
                       and result["reused_op_after_reload"]["no_new_revision_or_event"]),
               detail=result["reused_op_after_reload"])

        tok2 = token(PCHAT)
        body3 = {"items": [{"key": KEY, "value": V2}],
                 "updated_at": tok2,
                 "operation_id": "op-f01-real-page2-unique"}
        r3 = client.post("/api/config", json=body3,
                         headers=hdr_chat(PCHAT))
        view3 = versions()
        rev2 = view3.get("effective_revision_id")
        hist = {x.get("revision_id") for x in view3.get("revisions") or []}
        result["v2_new_op"] = {
            "status": r3.status_code,
            "value_matches_v2": cfg_value() == V2,
            "effective_revision_id": rev2,
            "new_revision": rev2 != rev1,
            "history_keeps_v1_v2": rev1 in hist and rev2 in hist,
            "effective_hash_v2": (view3.get("effective_content_hash")
                                  == _hashlib.sha256(
                                      V2.encode("utf-8")).hexdigest()[:12]),
        }
        _check(result, "f01_new_page_op_applies_v2_and_persists_history",
               expected=True,
               actual=(r3.status_code == 200 and cfg_value() == V2
                       and bool(rev2) and rev2 != rev1
                       and result["v2_new_op"]["history_keeps_v1_v2"]
                       and result["v2_new_op"]["effective_hash_v2"]),
               detail=result["v2_new_op"])

        # Real configured model checkup must receive V2 as the saved prompt
        # and answer with its requested marker; conflict never became saved.
        class _CaptureCheckupLLM:
            def __init__(self, inner):
                self.inner = inner
                self.messages = []

            def __getattr__(self, name):
                return getattr(self.inner, name)

            async def generate(self, messages, *args, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return await self.inner.generate(messages, *args, **kwargs)

            async def generate_chat(self, messages, *args, **kwargs):
                self.messages.append(copy.deepcopy(messages))
                return await self.inner.generate_chat(
                    messages, *args, **kwargs)

        llm = _CaptureCheckupLLM(semantic._accept_llm)
        service = svc_mod.CheckupService(llm, db=None, memory=None,
                                         metrics_enabled=False)
        telemetry: dict[str, Any] = {}
        answer = await service.checkup(
            "логи: ERROR f01-recheck-test 2026-12-16 10:00:00 health ok",
            False, chat_id=PCHAT, telemetry=telemetry)
        system = ""
        if llm.messages:
            first = llm.messages[0]
            if isinstance(first, list) and first:
                system = str(first[0].get("content", ""))
            elif isinstance(first, Mapping):
                system = str(first.get("content", ""))
        max_symbols = str(hot_mod.get(
            "limits.checkup_max_symbols",
            getattr(settings, "CHECKUP_MAX_SYMBOLS", 0)))
        expected_prefix = V2.replace("{max_symbols}", max_symbols)
        result["checkup_after_reload_save"] = {
            "answer": str(answer)[:3000],
            "telemetry": {k: telemetry.get(k) for k in (
                "prompt_source", "prompt_layer", "prompt_base_hash",
                "prompt_withheld", "report_chars", "latency_ms")},
            "system_starts_with_v2": str(system).startswith(expected_prefix),
            "system_preview": str(system)[:700],
        }
        _check(result, "f01_checkup_system_uses_v2_saved_prompt",
               expected=True,
               actual=(str(system).startswith(expected_prefix)
                       and telemetry.get("prompt_source") == "chat"
                       and telemetry.get("prompt_base_hash")
                       == _hashlib.sha256(V2.encode("utf-8")).hexdigest()[:16]),
               detail=result["checkup_after_reload_save"]["telemetry"])
        _check(result, "f01_real_model_answer_reflects_v2_prompt_marker",
               expected=True,
               actual="F01_REAL_RELOAD_V2_OK" in str(answer),
               detail={"answer_preview": str(answer)[:700],
                       "answer_chars": len(str(answer))})
    finally:
        try:
            if client is not None:
                client.__exit__(None, None, None)
        except Exception:
            pass
        routes_mod._prompt_journal = original_prompt_journal
        prp_mod.default_journal = original_default_journal
        hot_mod.set_config_cache(original_hot)
        cp_mod.set_chat_params_cache(original_chat_cache)
        pr_mod.set_release_policy_active(prev_release_active)
        pr_mod.set_retired_blocks(())
        pf_mod._HISTORY_FROZEN = False
        pr_mod.reset_cache()
        routes_mod._PROMPT_OP_RESULTS.clear()
        mp.undo()
        os.chdir(prev_cwd)


# ── combined-candidate photo-repeat natural task case ───────────────────────
PHOTO_REPEAT_PHRASE = (
    "Бот, теперь ты 7 дней отправляешь эту фотографию в ответ на каждое "
    "сообщение указанного участника")
PHOTO_FILE_ID = "fid-combined-photo-real"
PHOTO_UNIQUE = "uniq-combined-photo-real"


def _panel_message_ref(semantic: SemanticStack, user_id: int) -> Message:
    session = (_panel_handler._sessions.get(CHAT, int(user_id))
               or _panel_handler._sessions.peek(CHAT, int(user_id)))
    mid = int(getattr(session, "session_message_id", 0)
              or getattr(session, "panel_message_id", 0) or 1) if session else 1
    return Message(
        message_id=mid, date=semantic._clock(),
        chat=Chat(id=CHAT, type="supergroup", title="Виртуальная тестовая"),
        from_user=User(id=BOT, is_bot=True, first_name="Adminbot",
                       username=BOT_USERNAME), text="")


async def _new_photo_turn(semantic: SemanticStack, router: RecordingRouter,
                          result: dict[str, Any], user_id: int, caption: str,
                          *, reply_to: Message | None = None,
                          run_log: Any = None,
                          file_id: str = PHOTO_FILE_ID,
                          unique_id: str = PHOTO_UNIQUE) -> dict[str, Any]:
    session = semantic.stack.session
    session.register_file(file_id, PNG_BYTES,
                          file_path=f"photos/{file_id}.png",
                          mime="image/png")
    before_msgs = len(session.messages)
    before_tools = len(router.calls)
    participant = semantic._participant(int(user_id))
    mid = semantic._message_id()
    message = Message(
        message_id=mid, date=semantic._clock(),
        chat=Chat(id=CHAT, type="supergroup", title="Виртуальная тестовая"),
        from_user=User(
            id=int(user_id), is_bot=False,
            first_name=participant.first_name or f"U{int(user_id)}",
            last_name=participant.last_name or "",
            username=participant.username),
        caption=str(caption),
        photo=[PhotoSize(file_id=file_id, file_unique_id=unique_id,
                         width=320, height=240)],
        reply_to_message=reply_to)
    if run_log is not None:
        run_log.event("user_message", source="virtual_participant",
                      user_id=int(user_id), message_id=mid, text=str(caption),
                      media_kind="photo",
                      reply_to_message_id=int(getattr(reply_to, "message_id", 0)
                                              or 0))
    await semantic.stack.feed(message=message)
    tools = [{
        "tool": str(call.get("tool") or ""),
        "arguments": call.get("arguments"),
        "parsed": call.get("parsed"),
        "result": str(call.get("result") or "")[:6000],
    } for call in router.calls[before_tools:]]
    messages = [{
        "message_id": item.get("message_id"),
        "text": str(item.get("text") or "")[:4000],
        "text_html": str(item.get("text_html") or "")[:4000],
        "media_kind": item.get("media_kind"),
    } for item in session.messages[before_msgs:]]
    turn = {"user_id": int(user_id), "phrase": str(caption),
            "media_kind": "photo", "message_id": mid,
            "tools": tools, "bot_messages": messages}
    result.setdefault("turns", []).append(turn)
    if run_log is not None:
        run_log.event("assistant_turn", source="product_observation",
                      user_id=int(user_id),
                      tools=[t["tool"] for t in tools],
                      bot_messages=[m["text"] for m in messages])
    return turn


def _session_media_public(session) -> list[dict[str, Any]]:
    out = []
    for ref in (getattr(session, "media_refs", None) or ()):
        if not isinstance(ref, Mapping):
            continue
        out.append({k: ref.get(k) for k in (
            "asset_id", "kind", "mime", "filename", "source", "message_id",
            "stored") if k in ref})
    return out


def _plan_media_refs(plan: Mapping[str, Any]) -> list[str]:
    import re as _re
    return sorted(set(_re.findall(r"med_[0-9a-f]{32}",
                                  json.dumps(plan, ensure_ascii=False))))


def _media_summaries(entries: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{
        "kind": e.get("kind"),
        "method": e.get("method"),
        "chat_id": e.get("chat_id"),
        "message_id": e.get("message_id"),
        "reply_to_message_id": e.get("reply_to_message_id"),
        "caption": e.get("caption"),
        "size": e.get("size"),
        "sha256": e.get("sha256"),
    } for e in entries]


async def case_photo_repeat_task(semantic, router, fake_pg, result, run_log):
    from services import managed_directives as md_mod
    import hashlib as _hashlib
    await _new_turn(semantic, router, result, MEMBER, "/shop",
                    run_log=run_log)
    open_task = _card_callback(semantic, MEMBER, prefixes=("sp:p:task",))
    _check(result, "shop_panel_has_task_product_button", expected=True,
           actual=open_task is not None)
    if open_task:
        await semantic.click(MEMBER, open_task[1], message_id=open_task[0])
    start_task = _card_callback(semantic, MEMBER,
                                prefixes=("sp:start:task:",))
    _check(result, "task_product_card_has_start_button", expected=True,
           actual=start_task is not None)
    if start_task:
        await semantic.click(MEMBER, start_task[1],
                             message_id=start_task[0])
    prompt_panel = _panel_dict(semantic, MEMBER)
    result["task_prompt_panel"] = prompt_panel
    _check(result, "task_checkout_opens_description_prompt",
           expected="task", actual=prompt_panel.get("product_key"))

    # The buyer attaches the photo and writes the owner's exact natural phrase
    # as a reply to the checkout question card.
    photo_turn = await _new_photo_turn(
        semantic, router, result, MEMBER, PHOTO_REPEAT_PHRASE,
        reply_to=_panel_message_ref(semantic, MEMBER), run_log=run_log)
    session_obj = (_panel_handler._sessions.get(CHAT, MEMBER)
                   or _panel_handler._sessions.peek(CHAT, MEMBER))
    panel = _panel_handler.panel
    result["after_photo_turn"] = {
        "panel": _panel_dict(semantic, MEMBER),
        "stage": getattr(session_obj, "stage", ""),
        "task_plan_error": panel.session_task_plan_error(session_obj)
        if session_obj is not None else None,
        "media_refs": _session_media_public(session_obj)
        if session_obj is not None else [],
    }
    media_refs = _session_media_public(session_obj)
    asset_ids = [str(r.get("asset_id") or "") for r in media_refs
                 if str(r.get("asset_id") or "").startswith("med_")]
    result["media_refs"] = media_refs
    bytes_ok = False
    stored_ok = False
    for ref in media_refs:
        aid = str(ref.get("asset_id") or "")
        if not aid.startswith("med_"):
            continue
        artifact = ma.load_artifact(aid, chat_id=CHAT)
        if artifact is not None and artifact.path.is_file():
            stored_ok = True
            if artifact.path.read_bytes() == PNG_BYTES:
                bytes_ok = True
    _check(result, "photo_attachment_captured_as_durable_asset",
           expected=(True, True, True),
           actual=(bool(asset_ids), stored_ok, bytes_ok),
           detail={"media_refs": media_refs})
    _check(result, "photo_media_ref_has_no_raw_file_id",
           expected=False,
           actual=any("file_id" in r for r in media_refs))

    # The model may ask for the unspecified addressee ("указанного
    # участника"); answer naturally from the product's formal question.
    clarifications = []
    for _attempt in range(3):
        session_obj = (_panel_handler._sessions.get(CHAT, MEMBER)
                       or _panel_handler._sessions.peek(CHAT, MEMBER))
        stage = str(getattr(session_obj, "stage", "") or "")
        plan_now = (panel.session_task_plan(session_obj)
                    if session_obj is not None else None)
        if stage == "preview" or plan_now:
            break
        if stage != "awaiting_clarification":
            break
        err = panel.session_task_plan_error(session_obj) or {}
        param = str(err.get("parameter") or "")
        question = str(err.get("question") or "")
        clarifications.append({"parameter": param, "question": question})
        if param in ("media",):
            await _new_photo_turn(
                semantic, router, result, MEMBER,
                "Эта фотография, участник Слава",
                reply_to=_panel_message_ref(semantic, MEMBER),
                run_log=run_log, file_id=f"{PHOTO_FILE_ID}-{_attempt}")
        elif param in ("schedule", "duration", "content"):
            await _new_turn(
                semantic, router, result, MEMBER,
                "Слава, в течение 7 дней", run_log=run_log,
                reply_to=_panel_message_ref(semantic, MEMBER))
        else:
            await _new_turn(
                semantic, router, result, MEMBER, "Слава", run_log=run_log,
                reply_to=_panel_message_ref(semantic, MEMBER))
    result["clarifications"] = clarifications

    session_obj = (_panel_handler._sessions.get(CHAT, MEMBER)
                   or _panel_handler._sessions.peek(CHAT, MEMBER))
    plan = (panel.session_task_plan(session_obj)
            if session_obj is not None else None)
    result["preview_panel"] = _panel_dict(semantic, MEMBER)
    result["plan"] = plan
    result["task_plan_error"] = (panel.session_task_plan_error(session_obj)
                                 if session_obj is not None else None)
    result["media_refs_after_plan"] = _session_media_public(session_obj)
    _check(result, "natural_photo_repeat_preview_compiled", expected=True,
           actual=bool(plan) and str(getattr(session_obj, "stage", ""))
           == "preview",
           detail={"stage": getattr(session_obj, "stage", ""),
                   "error": result["task_plan_error"]})
    _check(result, "preview_no_order_or_invoice", expected=(0, 0),
           actual=(len(semantic.stack.orders.store.list_by_user(MEMBER)),
                   len(semantic.stack.session.invoices)))
    if not plan:
        return
    now_ts = int(semantic.stack.clock["now"])
    trigger = dict(plan.get("trigger") or {})
    steps = list(plan.get("steps") or ())
    expires = int(plan.get("expires_at") or 0)
    plan_asset_ids = _plan_media_refs(plan)
    deliver_media_steps = [
        s for s in steps if isinstance(s, Mapping)
        and str(s.get("action") or "deliver") == "deliver"
        and s.get("media") is not None]
    result["plan_summary"] = {
        "trigger": trigger, "expires_at": expires,
        "steps": steps, "plan_asset_ids": plan_asset_ids,
        "now": now_ts,
    }
    target_uid = int(trigger.get("user_id") or 0)
    participant_ids = {int(p.user_id) for p in PARTICIPANTS}
    result["plan_target_user_id"] = target_uid
    _check(result, "plan_trigger_event_author_confirmed_participant",
           expected=True,
           actual=(target_uid in participant_ids and target_uid != BOT),
           detail={"trigger": trigger, "target_uid": target_uid})
    _check(result, "plan_has_photo_delivery_step",
           expected=True,
           actual=bool(deliver_media_steps)
           and any(aid in asset_ids for aid in plan_asset_ids),
           detail={"plan_asset_ids": plan_asset_ids,
                   "asset_ids": asset_ids})
    _check(result, "plan_expires_about_seven_days",
           expected=True,
           actual=(now_ts + 6 * 86400 <= expires <= now_ts + 8 * 86400),
           detail={"expires_at": expires, "now": now_ts})
    _check(result, "plan_delivery_replies_to_event_message",
           expected=True,
           actual="event.message_id" in json.dumps(
               deliver_media_steps, ensure_ascii=False))
    # No hardcoded phrase handler in candidate code.
    phrase_hits = []
    for py in _repo_root().rglob("*.py"):
        if any(part in (".git", "evidence") for part in py.parts):
            continue
        try:
            text_py = py.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if PHOTO_REPEAT_PHRASE in text_py or "7 дней отправляешь" in text_py:
            phrase_hits.append(str(py.relative_to(_repo_root())))
    _check(result, "no_hardcoded_photo_phrase_handler",
           expected=[], actual=phrase_hits)

    purchase = await _accept_purchase_from_card(
        semantic, result, MEMBER, expect_price=500)
    if not purchase:
        return
    orders = purchase["orders"]
    invoices = purchase["invoices"]
    _check(result, "task_confirm_creates_order_and_invoice",
           expected=(1, 1), actual=(len(orders), len(invoices)))
    if not orders or not invoices:
        return
    order_id = orders[-1].order_id
    invoice = invoices[-1]
    await _simulate_successful_payment(
        semantic, MEMBER, invoice, charge_id=f"accept-photo-{order_id}")
    entries = semantic.stack.shop_store.entries_for_order(order_id)
    credits = sum(int(getattr(e, "amount_xtr", 0) or 0) for e in entries
                  if str(getattr(getattr(e, "kind", None), "value",
                                 getattr(e, "kind", ""))) == "payment_credit")
    _check(result, "task_payment_ledger_credit_500",
           expected=500, actual=credits)
    directives = []
    for _ in range(5):
        await semantic.stack.run_shop_worker()
        directives = await md_mod.list_by_order(
            semantic.stack.db, order_id, limit=None)
        if directives:
            break
    result["directives"] = [{
        "directive_id": d.directive_id, "state": d.state,
        "trigger": d.trigger, "steps": d.steps,
        "expires_at": d.expires_at, "run_count": d.run_count,
    } for d in directives]
    _check(result, "task_materialized_durable_directive",
           expected=1, actual=len(directives))
    if not directives:
        return
    directive = directives[0]
    directive_asset_ids = _plan_media_refs({"steps": directive.steps,
                                            "trigger": directive.trigger})
    _check(result, "materialized_directive_keeps_photo_and_target",
           expected=True,
           actual=((directive.trigger or {}).get("user_id") == target_uid
                   and any(aid in asset_ids for aid in directive_asset_ids)
                   and int(directive.expires_at or 0) > now_ts),
           detail={"trigger": directive.trigger,
                   "asset_ids": directive_asset_ids,
                   "expires_at": directive.expires_at})
    executing_order = semantic.stack.orders.store.get(order_id)
    _check(result, "plan_creation_is_not_delivery", expected="executing",
           actual=getattr(executing_order.status, "value",
                          str(executing_order.status)))

    def _make_runner(tag: str):
        executor = md_mod.build_tool_executor(
            router, semantic.stack.bot,
            sender=semantic._accept_sender, db=semantic.stack.db,
            llm=semantic._accept_llm,
            now_fn=lambda: int(semantic.stack.clock["now"]))
        return md_mod.DirectiveRunner(
            semantic.stack.db, executor=executor, worker_id=tag,
            settlement=semantic.stack.worker.settle_directive,
            clock=lambda: int(semantic.stack.clock["now"]))

    def _event_due_now() -> int:
        # Direct Telegram handler notify_event uses wall time; virtual clock
        # must be at least current wall time so the event is actually due.
        import time as _time
        due = max(int(semantic.stack.clock["now"]), int(_time.time()) + 2)
        semantic.stack.advance(max(0, due - int(semantic.stack.clock["now"])))
        return int(semantic.stack.clock["now"])

    runner = _make_runner("photo-repeat-real-1")
    media_before = len(semantic.stack.session.media_sent)
    sent_msg_1 = await semantic.send_text(
        target_uid, "Целевой участник пишет первое сообщение",
        run_log=run_log)
    await runner.run_due(now=_event_due_now())
    after1 = list(semantic.stack.session.media_sent[media_before:])
    result["deliveries_after_target_1"] = _media_summaries(after1)
    _check(result, "first_target_message_gets_reply_photo",
           expected=(1, int(sent_msg_1.message_id), "photo",
                     _hashlib.sha256(PNG_BYTES).hexdigest()),
           actual=(len(after1),
                   after1[0].get("reply_to_message_id") if after1 else None,
                   after1[0].get("kind") if after1 else None,
                   after1[0].get("sha256") if after1 else None))
    media_before_other = len(semantic.stack.session.media_sent)
    other_uid = MEMBER2 if target_uid != MEMBER2 else MEMBER
    other_msg = await semantic.send_text(
        other_uid, "Посторонний участник пишет в чат", run_log=run_log)
    await runner.run_due(now=_event_due_now())
    after_other = list(semantic.stack.session.media_sent[media_before_other:])
    result["deliveries_after_other_member"] = _media_summaries(after_other)
    _check(result, "other_member_message_gets_no_photo",
           expected=0, actual=len(after_other))
    semantic.stack.advance(10)
    media_before_2 = len(semantic.stack.session.media_sent)
    sent_msg_2 = await semantic.send_text(
        target_uid, "Целевой участник пишет второе сообщение",
        run_log=run_log)
    await runner.run_due(now=_event_due_now())
    after2 = list(semantic.stack.session.media_sent[media_before_2:])
    result["deliveries_after_target_2"] = _media_summaries(after2)
    _check(result, "second_target_message_gets_reply_photo",
           expected=(1, int(sent_msg_2.message_id), "photo"),
           actual=(len(after2),
                   after2[0].get("reply_to_message_id") if after2 else None,
                   after2[0].get("kind") if after2 else None))

    # Process-like restart: brand-new executor/runner over the durable DB.
    semantic.stack.advance(2 * 86400)
    runner_restart = _make_runner("photo-repeat-real-restart")
    media_before_3 = len(semantic.stack.session.media_sent)
    sent_msg_3 = await semantic.send_text(
        target_uid, "Целевой участник пишет после перезапуска",
        run_log=run_log)
    await runner_restart.run_due(now=_event_due_now())
    after3 = list(semantic.stack.session.media_sent[media_before_3:])
    result["deliveries_after_restart"] = _media_summaries(after3)
    _check(result, "restart_continues_reply_photo_on_target",
           expected=(1, int(sent_msg_3.message_id), "photo",
                     _hashlib.sha256(PNG_BYTES).hexdigest()),
           actual=(len(after3),
                   after3[0].get("reply_to_message_id") if after3 else None,
                   after3[0].get("kind") if after3 else None,
                   after3[0].get("sha256") if after3 else None))

    # After the seven-day term no further delivery.
    expires_at = int(directive.expires_at or 0) or (now_ts + 7 * 86400)
    delta = expires_at - int(semantic.stack.clock["now"]) + 120
    semantic.stack.advance(max(delta, 1))
    await runner_restart.run_due(now=int(semantic.stack.clock["now"]))
    media_before_4 = len(semantic.stack.session.media_sent)
    await semantic.send_text(
        target_uid, "Целевой участник пишет после срока",
        run_log=run_log)
    await runner_restart.run_due(now=_event_due_now())
    after4 = list(semantic.stack.session.media_sent[media_before_4:])
    final_directive = await md_mod.get_directive(
        semantic.stack.db, directive.directive_id)
    result["directive_final"] = {
        "state": getattr(final_directive, "state", ""),
        "run_count": getattr(final_directive, "run_count", 0),
    }
    _check(result, "expired_task_stops_delivering",
           expected=0, actual=len(after4))
    _check(result, "directive_terminal_after_seven_days",
           expected=True,
           actual=str(getattr(final_directive, "state", "")) in (
               md_mod.STATE_EXPIRED, md_mod.STATE_COMPLETED, md_mod.STATE_STOPPED),
           detail=result["directive_final"])


CASES: dict[str, dict[str, Any]] = {
    "alias_participants_natural": {
        "run": case_alias_participants,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "natural alias/username/numeric-id identity resolution "
                    "through canonical directory and alias consumers",
    },
    "moderation_alias_clarify_replace": {
        "run": case_moderation_alias_clarify_replace,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            {str(SLAVIK): "Слава", str(OLYA): "Оленька"},
            ensure_ascii=False)},
        "expected": "ambiguous alias clarification; username continuation "
                    "selects 5005; replacement selects 6003 preserving term",
    },
    "moderation_full_paid_effect": {
        "run": case_moderation_full_paid_effect,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            {**CHAT1_ALIASES, str(ALEX2): "Сидо"}, ensure_ascii=False)},
        "expected": "natural moderation request via alias -> preview -> "
                    "confirm -> Stars payment simulation -> durable vote -> "
                    "real restriction effect",
    },
    "task_purchase_full_journey": {
        "run": case_task_purchase_full_journey,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "natural task purchase -> preview plan -> confirm -> "
                    "Stars payment simulation -> durable directive after "
                    "restart-like executor -> actual chat message -> delivery",
    },
    "params_temp_owner_or_member": {
        "run": case_params_owner_temp_independent,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "natural temporary summary disable 3 days -> durable "
                    "override -> real effect off -> expiry restores",
    },
    "params_condition_until_slava": {
        "run": case_params_condition_until_slava,
        "admin_identity": OWNER,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "condition-bound temporary change resolves chat alias "
                    "Слава to 55001; unrelated message ignored; author "
                    "message completes and restores",
    },
    "params_buyer_temp_cancel_visibility": {
        "run": case_params_buyer_temp_cancel_visibility,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "ordinary member allowed noncritical temporary change -> "
                    "visibility -> natural cancel restores",
    },
    "params_overlap_admin_change": {
        "run": case_params_overlap_admin_change,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "overlapping temporary changes + truthful restore copy + "
                    "owner permanent change supersedes holders",
    },
    "params_restart_scope_revocation": {
        "run": case_params_restart_scope_revocation,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "durable temporary change survives process-like restart; "
                    "admin scope revocation stops it and restores config",
    },
    "params_critical_denied": {
        "run": case_params_critical_denied,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "ordinary member critical price change denied by server; "
                    "no mutation, obligation or order",
    },
    "tools_analytics_summary_source": {
        "run": case_tools_analytics_summary_source,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "real model selects analytics/summary/source tools with "
                    "independent oracle values and safe source scope",
    },
    "moderation_unresolved_refusal": {
        "run": case_moderation_unresolved_refusal,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "natural moderation request for unknown @username does not "
                    "create preview/order/invoice and answers honestly",
    },
    "checkup_saved_prompt_real": {
        "run": case_checkup_saved_prompt_real,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "saved chat and global checkup prompts influence real "
                    "CheckupService system and final model answer; inherit "
                    "switches to global saved prompt",
    },
    "f01_prompt_reload_checkup_real": {
        "run": case_f01_prompt_reload_checkup_real,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "F-01 prompt save after reload: V1 applied, retry idempotent, "
                    "reused op+V2 -> 409 no write, new op applies V2; real model "
                    "checkup system/final answer driven by V2 saved prompt",
    },
    "photo_repeat_task": {
        "run": case_photo_repeat_task,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "owner exact natural photo-repeat phrase with attached photo -> "
                    "clarification/target -> real planner -> preview -> purchase/payment "
                    "-> durable directive -> repeated photo deliveries on target participant "
                    "messages with restart and expiry",
    },
    "media_fetch_send_chain": {
        "run": case_media_fetch_send_chain,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "natural link request triggers canonical media tools and "
                    "actually sends deterministic PNG bytes",
    },
    "media_fetch_outage_honest": {
        "run": case_media_fetch_outage_honest,
        "config_values": {"limits.summary_aliases": json.dumps(
            GLOBAL_ALIASES, ensure_ascii=False)},
        "chat_overrides": {"limits.summary_aliases": json.dumps(
            CHAT1_ALIASES, ensure_ascii=False)},
        "expected": "external HTTP failure is reported honestly; no fake "
                    "media delivery",
    },
}


async def run_case(name: str, spec: dict[str, Any],
                   source_snapshot: Any | None) -> dict[str, Any]:
    recorder = CaseRecorder(name)
    result: dict[str, Any] = {
        "name": name,
        "expected": spec.get("expected"),
        "entrypoint": "natural participant Telegram message -> real "
                      "Dispatcher -> DirectChat L1/Writer/Action Router -> "
                      "canonical product services",
        "checks": [],
        "turns": [],
        "llm_calls": recorder.llm_calls,
        "tool_calls": recorder.tool_calls,
    }
    run_log = start_run(
        scenario=f"accept-{name}", seed=17,
        config={"chat_id": CHAT, "mode": "real-model",
                "participants": [
                    {"user_id": p.user_id, "name": p.display_name,
                     "username": p.username, "role": p.role}
                    for p in PARTICIPANTS],
                "aliases_global": GLOBAL_ALIASES,
                "aliases_chat": spec.get("chat_overrides", {}).get(
                    "limits.summary_aliases", "")},
        expected=str(spec.get("expected") or ""),
        version={"repo": str(_repo_root()), "commit": ARGS.commit or "",
                 "tree": ARGS.tree or "", "dirty": None},
        root=_RUN_ROOT)
    result["simulator_run_dir"] = str(run_log.directory.relative_to(_WORK_ROOT)
                                      if run_log.directory.is_relative_to(
                                          _WORK_ROOT) else run_log.directory)
    semantic = None
    try:
        (semantic, router, fake_pg, recording_llm,
         directive_executor) = await build_case_stack(
            source_config=source_snapshot,
            case_name=name, recorder=recorder,
            admin_id=int(spec.get("admin_identity", OWNER)),
            config_values=spec.get("config_values"),
            chat_overrides=spec.get("chat_overrides"),
            chat_gates=spec.get("chat_gates"),
            enable_download=bool(spec.get("enable_download", True)),
            run_log=run_log)
        result["active_aliases"] = {
            "global": json.dumps(GLOBAL_ALIASES, ensure_ascii=False),
            "chat_override": json.dumps(
                spec.get("chat_overrides", {}).get(
                    "limits.summary_aliases", "{}"),
                ensure_ascii=False),
        }
        await spec["run"](semantic, router, fake_pg, result, run_log)
        result["final_virtual_state"] = semantic.stack.session.export_state()
        result["final_chat_root"] = fake_pg.root(CHAT)
        passed = bool(result["checks"]) and all(
            c.get("ok") for c in result["checks"])
        result["verdict"] = "PASS" if passed else "FAIL"
        for check_item in result["checks"]:
            run_log.check(
                f"{name}:{check_item['name']}",
                expected=check_item["expected"],
                actual=check_item["actual"], ok=bool(check_item["ok"]))
        run_log.finish(
            "PASS" if passed else "FAIL",
            virtual_state=result.get("final_virtual_state"))
    except ProductLLMUnavailable as exc:
        result["verdict"] = "UNAVAILABLE"
        result["error"] = f"product_llm_unavailable: {exc}"
        run_log.error(result["error"])
        run_log.finish("PARTIAL")
    except Exception as exc:
        result["verdict"] = "ERROR"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc(limit=14)
        run_log.error(result["error"], traceback=result["traceback"])
        run_log.finish("FAIL")
    finally:
        try:
            await asyncio.sleep(0.15)
            if semantic is not None:
                restore = getattr(semantic, "_restore", None)
                if callable(restore):
                    restore()
                await semantic.close()
        except Exception:
            pass
        try:
            _dc_handler.setup_direct_chat(None, None, None)
            free_tasks.reset()
            web_runtime.reset_web_runtime()
            set_task_effect(None)
            set_moderation_effect(None)
            _votes_handler.setup_shop_votes(intake=None, lifecycle=None)
            _panel_handler.reset_shop_panel_state()
            _panel_handler._sessions = _panel_handler.panel.SessionStore()
            _shop_handler.setup_shop(None)
        except Exception:
            pass
    return result


async def main() -> int:
    started = datetime.now(timezone.utc).isoformat()
    source_config = None
    prod_pg = None
    try:
        source_config = await load_product_config_cache()
        prod_pg = getattr(source_config, "pg", None) if source_config else None
    except Exception:
        source_config = None
    source_snapshot = None
    if source_config is not None:
        source_snapshot = SimpleNamespace(
            _settings=copy.deepcopy(getattr(source_config, "_settings", {})),
            _settings_updated_at=copy.deepcopy(
                getattr(source_config, "_settings_updated_at", {})),
            _roles=copy.deepcopy(getattr(source_config, "_roles", {})),
            _permissions=dict(getattr(source_config, "_permissions", {})),
            _admins=dict(getattr(source_config, "_admins", {})),
            _admins_full=copy.deepcopy(
                getattr(source_config, "_admins_full", {})),
        )
    if prod_pg is not None:
        try:
            await prod_pg.close()
        except Exception:
            pass
    selected = list(CASES)
    if ARGS.cases and ARGS.cases != "all":
        selected = [x.strip() for x in ARGS.cases.split(",") if x.strip()]
        unknown = [x for x in selected if x not in CASES]
        if unknown:
            raise SystemExit(f"unknown cases: {', '.join(unknown)}")
    model_info: dict[str, Any] = {}
    if has_product_llm():
        try:
            model_info = model_identity(build_product_llm())
        except Exception as exc:
            model_info = {"error": type(exc).__name__}
    run: dict[str, Any] = {
        "task": ARGS.task,
        "kind": "independent-real-model-populated-virtual-telegram",
        "started_at": started,
        "candidate": _binding(),
        "model": model_info,
        "python": sys.version.split()[0],
        "aiogram_version": str(getattr(aiogram, "__version__", "")),
        "environment": {
            "telegram": "VirtualTelegramSession (simulated external Telegram)",
            "stars": "isolated SQLite shop stack (virtual invoices/ledger, "
                     "no real Stars)",
            "database": "temporary isolated SQLite under work root",
            "config": "read-only effective product config snapshot loaded "
                      "from PG; isolated in-process ConfigCache/ChatParams; "
                      "production PG never written",
            "http_media": "SafeFetcher boundary returns deterministic PNG",
            "model": "real configured product LLMClient",
        },
        "cases": [],
    }
    for name in selected:
        print(f"[case] {name}", flush=True)
        case_result = await run_case(name, CASES[name], source_snapshot)
        run["cases"].append(case_result)
        print(f"  -> {case_result.get('verdict')} "
              f"(llm={len(case_result.get('llm_calls') or [])}, "
              f"tools={len(case_result.get('tool_calls') or [])})", flush=True)
    run["finished_at"] = datetime.now(timezone.utc).isoformat()
    run["summary"] = {
        "total": len(run["cases"]),
        "passed": sum(1 for c in run["cases"]
                      if c.get("verdict") == "PASS"),
        "failed": sum(1 for c in run["cases"]
                      if c.get("verdict") == "FAIL"),
        "errors": sum(1 for c in run["cases"]
                      if c.get("verdict") == "ERROR"),
        "unavailable": sum(1 for c in run["cases"]
                           if c.get("verdict") == "UNAVAILABLE"),
    }
    def _sanitize_bytes(value: Any) -> Any:
        if isinstance(value, (bytes, bytearray)):
            import hashlib as _hl
            raw = bytes(value)
            return {"bytes_len": len(raw),
                    "sha256": _hl.sha256(raw).hexdigest()}
        if isinstance(value, dict):
            return {str(k): _sanitize_bytes(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_sanitize_bytes(v) for v in value]
        return value
    run = _sanitize_bytes(run)
    text = json.dumps(run, ensure_ascii=False, indent=2, default=str)
    if _OUTPUT_PATH is not None:
        out = _OUTPUT_PATH
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    print(json.dumps(run["summary"], ensure_ascii=False), flush=True)
    return 0 if run["summary"]["passed"] == run["summary"]["total"] else 1


if __name__ == "__main__":
    rc = asyncio.run(main())
    if _OWNS_WORK:
        try:
            os.chdir(_repo_root())
            shutil.rmtree(_WORK_ROOT, ignore_errors=True)
        except Exception:
            pass
    raise SystemExit(rc)
