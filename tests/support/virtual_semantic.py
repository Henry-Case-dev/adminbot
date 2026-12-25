"""Semantic mode for the virtual populated Telegram stand.

This module connects the *real product LLM configuration* to the restored
virtual populated chat (:mod:`tests.support.virtual_telegram_sim`):

* a synthetic participant writes natural Russian text;
* the message goes through the real ``aiogram`` Dispatcher (Direct Chat
  router, then the shop transport router);
* the real Direct Chat L1 planner (``services.direct_l1`` via
  ``DirectChatService``) decides the structured plan;
* the real ``ShopModerationIntake`` parses the moderation goal and resolves
  the target/term/price from the product catalog and identity directory;
* the panel renders the real preview, and the real ``sp:ix`` cancel callback
  cancels the durable intake session without any charge.

Only the *outside world* is simulated here: Telegram transport/state (the
virtual session from the stand), the chat history/memory source (empty in a
fresh temp DB) and, in deterministic tests, the external model response.
No product behavior is changed and no second classifier/simulator is added.

Model configuration is read through the same product seams the bot uses
(``config.settings`` + ``services.hot_config`` -> ``LLMClient``).  Secrets are
never printed or logged: only the provider host and model name may be read.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse

from aiogram.types import CallbackQuery, Chat, Message, User

from config.settings import settings
from services import hot_config as hot
from services.config_cache import ConfigCache
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.llm_client import LLMClient
from services.pg_db import PgDatabase
from services.shop_moderation_intake import ShopModerationIntake
from services.summary_aliases import AliasResolver

# Relative imports keep this module copyable into the product host's /tmp
# support package without depending on the repository's ``tests`` package.
from . import virtual_telegram_sim as vts
from .virtual_telegram_sim import (
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack,
)

PRODUCT_KEY = "moderation"
BOT_USERNAME = "adminbot"
SESSION_PREVIEW = "preview"
SESSION_CANCELLED = "cancelled"
SESSION_COLLECTING = "collecting"

#: Identity-directory provenance for the synthetic participants.  The product
#: resolver reads the same canonical tables a live Telegram update would fill.
VIRTUAL_IDENTITY_SOURCE = "virtual_sim"
VIRTUAL_IDENTITY_AUTHORITY = 100

_ROLE_IS_MEMBER = {
    "owner": True,
    "administrator": True,
    "member": True,
    "restricted": True,
    "bot": True,
    "banned": False,
    "left": False,
}


class ProductLLMUnavailable(RuntimeError):
    """The container has no product LLM configuration; live mode cannot run."""


async def load_product_config_cache(pg: Any | None = None) -> Any | None:
    """Load the product's effective hot settings **read-only** from PostgreSQL.

    The deployed bot keeps its active model/key/limits in ``bot_settings`` and
    reads them through ``ConfigCache``.  The ``.env`` copy can be stale (and is
    not the effective source in production).  This helper connects the same
    cache and performs only the read path (``_load_all``); it deliberately does
    NOT call ``PgDatabase.init()``/``ConfigCache.init()``, so no DDL or seed
    write touches the production database.

    Returns the cache (also injected via ``hot.set_config_cache``) or ``None``
    when PostgreSQL is unavailable; callers may then fall back to settings.
    """
    database = pg if pg is not None else PgDatabase()
    try:
        await database.connect()
    except Exception:      # noqa: BLE001 — no PG is a valid local state
        return None
    if getattr(database, "pool", None) is None:
        return None
    cache = ConfigCache(pg=database)
    try:
        # Read path only: roles/admins/settings, no DDL and no seeds.
        await cache._load_all()
    except Exception:      # noqa: BLE001 — keep env/settings fallback
        return None
    hot.set_config_cache(cache)
    return cache


def product_llm_config() -> dict[str, str]:
    """Effective product chat-model configuration (never returned to logs)."""
    return {
        "base_url": str(hot.get("models.llm_base_url",
                                 settings.LLM_BASE_URL) or ""),
        "api_key": str(hot.get("keys.llm_api_key",
                               settings.LLM_API_KEY) or ""),
        "model": str(hot.get("models.llm_model_name",
                             settings.LLM_MODEL_NAME) or ""),
        "embed_model": str(hot.get("models.embedding_model_name",
                                   settings.EMBEDDING_MODEL_NAME) or ""),
        "embed_base_url": str(hot.get("models.embedding_base_url",
                                      settings.EMBEDDING_BASE_URL) or ""),
        "embed_api_key": str(hot.get("keys.embedding_api_key",
                                     settings.EMBEDDING_API_KEY) or ""),
    }


def has_product_llm() -> bool:
    """True when the product configuration can make a real model call."""
    config = product_llm_config()
    return bool(config["base_url"] and config["api_key"]
                and config["model"])


def build_product_llm() -> LLMClient:
    """Build the same ``LLMClient`` the bot builds from effective settings."""
    config = product_llm_config()
    if not (config["base_url"] and config["api_key"] and config["model"]):
        raise ProductLLMUnavailable(
            "no product LLM configuration (base_url/api_key/model)")
    return LLMClient(
        config["base_url"], config["api_key"], config["model"],
        config["embed_model"],
        embed_base_url=(config["embed_base_url"] or None),
        embed_api_key=(config["embed_api_key"] or None),
    )


def model_identity(llm: Any) -> dict[str, str]:
    """Provider host + model name only; never a key or a full URL."""
    base = str(getattr(llm, "_base_url", "") or "")
    host = urlparse(base).hostname or ""
    model = str(getattr(llm, "_chat_model", "") or "")
    return {"provider": host, "model": model}


class EmptyMemorySeam:
    """Empty context source for a fresh isolated chat.

    The virtual chat in these scenarios starts with no persisted history and
    no facts, so the product memory reads return empty values.  This is the
    external data dependency, not the semantic mechanism under test: the L1
    planner, the intake parser and the checkout stay the real product code.
    """

    async def get_window_messages(self, chat_id: int) -> list[Any]:
        return []

    async def get_rag_facts(self, chat_id: int, query: str, **_: Any
                            ) -> list[Any]:
        return []

    async def get_rag_context(self, chat_id: int, query: str, **_: Any
                              ) -> str:
        return ""

    async def retrieve_fact_candidates(self, chat_id: int, query: str,
                                       **_: Any) -> list[Any]:
        return []

    async def rerank_rag_facts(self, query: str, facts: Iterable[Any]
                               ) -> list[Any]:
        return list(facts)

    async def fetch_golden_facts(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    async def remember_user_fact(self, *args: Any, **kwargs: Any) -> bool:
        return False

    async def memorize_facts(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def memorize_self_reply(self, *args: Any, **kwargs: Any) -> int:
        return 0


class SQLiteHistoryMemory(EmptyMemorySeam):
    """Truthful populated-history seam over the scenario's own SQLite DB.

    Reads the real ``smart_messages`` table (same columns as the product
    ``Database.get_smart_window`` reader) so L1/Writer actually receive the
    seeded/populated chat history.  Memory facts/vector hooks remain the
    empty external-data seam; product behaviour is unchanged.
    """

    def __init__(self, db):
        self.db = db

    async def get_window_messages(self, chat_id: int) -> list[Any]:
        sql = (
            "SELECT id, user_id, chat_id, text, reply_to_id, timestamp, "
            "media_type, author_name, is_forward, forward_source, "
            "tg_message_id, sent_at, edited_at, reply_to_author_id, "
            "quote_text, quote_author_id, quote_position, quote_is_manual, "
            "quote_entities FROM smart_messages WHERE chat_id = ? "
            "ORDER BY timestamp ASC, id ASC")
        try:
            cursor = await self.db.db.execute(sql, (int(chat_id),))
            rows = await cursor.fetchall()
            return list(rows or ())
        except Exception:      # pragma: no cover - fail-open external seam
            return []


@dataclass
class SemanticStack:
    """Real product graph + virtual Telegram state + semantic checkout lane."""

    stack: vts.VoteSimStack
    intake: ShopModerationIntake
    direct: DirectChatService
    llm: Any
    participants: tuple[VirtualParticipant, ...]
    chat_id: int = DEFAULT_CHAT
    next_message_id: int = 5000
    bot_message_ids: list[int] = field(default_factory=list)

    # -- participant ingress ------------------------------------------------
    def _message_id(self) -> int:
        self.next_message_id += 1
        return self.next_message_id

    def _participant(self, user_id: int) -> VirtualParticipant:
        for participant in self.participants:
            if int(participant.user_id) == int(user_id):
                return participant
        return VirtualParticipant(user_id=int(user_id), role="member",
                                  first_name=f"U{int(user_id)}")

    def _clock(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    async def send_text(self, user_id: int, text: str, *,
                        run_log: Any = None, message_id: int | None = None,
                        thread_id: int | None = None) -> Message:
        """Deliver one natural participant message through the real dispatcher."""
        participant = self._participant(user_id)
        mid = int(message_id) if message_id is not None else self._message_id()
        chat = Chat(id=int(self.chat_id), type="supergroup",
                    title="Виртуальная тестовая",
                    **({"is_forum": True} if thread_id is not None else {}))
        message = Message(
            message_id=mid, date=self._clock(), chat=chat,
            from_user=User(id=int(user_id), is_bot=False,
                           first_name=participant.first_name or f"U{int(user_id)}",
                           last_name=participant.last_name or "",
                           username=participant.username),
            text=str(text),
            **({"message_thread_id": int(thread_id),
                "is_topic_message": True}
               if thread_id is not None else {}))
        if run_log is not None:
            run_log.event(
                "user_message", source="virtual_participant",
                user_id=int(user_id), name=participant.display_name,
                message_id=mid, text=str(text))
        await self.stack.feed(message=message)
        return message

    async def click(self, user_id: int, data: str, *, message_id: int,
                    run_log: Any = None,
                    thread_id: int | None = None) -> None:
        """Deliver a real inline-button callback through the dispatcher."""
        participant = self._participant(user_id)
        ephemeral_id = None
        ephemeral_thread = None
        if int(message_id) == 0:
            for item in reversed(self.stack.session.ephemeral_messages):
                if int(item.get("receiver_user_id") or 0) == int(user_id):
                    ephemeral_id = int(
                        item.get("ephemeral_message_id") or 0)
                    ephemeral_thread = int(
                        item.get("message_thread_id") or 0) or None
                    break
        else:
            for item in self.stack.session.ephemeral_messages:
                if (int(item.get("receiver_user_id") or 0) == int(user_id)
                        and int(item.get("ephemeral_message_id") or 0)
                        == int(message_id)):
                    ephemeral_id = int(item["ephemeral_message_id"])
                    ephemeral_thread = int(
                        item.get("message_thread_id") or 0) or None
                    message_id = 0
                    break
        if thread_id is None:
            thread_id = ephemeral_thread
        bot_chat = Chat(
            id=int(self.chat_id), type="supergroup",
            title="Виртуальная тестовая",
            **({"is_forum": True} if thread_id is not None else {}))
        bot_message = Message(
            message_id=int(message_id), date=self._clock(),
            chat=bot_chat,
            from_user=User(id=int(self.stack.bot.id), is_bot=True,
                           first_name="Бот", username=BOT_USERNAME),
            text="",
            **({"message_thread_id": int(thread_id),
                "is_topic_message": True}
               if thread_id is not None else {}),
            **({"ephemeral_message_id": ephemeral_id}
               if ephemeral_id else {}))
        callback = CallbackQuery(
            id=f"cb-{int(message_id)}", from_user=User(
                id=int(user_id), is_bot=False,
                first_name=participant.first_name or f"U{int(user_id)}",
                username=participant.username),
            chat_instance="virtual-sim", data=str(data),
            message=bot_message)
        if run_log is not None:
            run_log.event(
                "button_pressed", source="virtual_participant",
                user_id=int(user_id), data=str(data),
                message_id=int(message_id))
        await self.stack.feed(callback_query=callback)

    # -- product-state reads ------------------------------------------------
    def session(self, user_id: int) -> Any | None:
        """Durable intake session for this buyer/product (product state)."""
        return self.intake.latest_open_session(
            user_id=int(user_id), chat_id=int(self.chat_id),
            product_key=PRODUCT_KEY)

    def session_snapshot(self, user_id: int) -> Any | None:
        session = self.session(user_id)
        if session is None:
            return None
        return self.session_snapshot_by_id(user_id, session.session_id)

    def session_snapshot_by_id(self, user_id: int,
                               session_id: str) -> Any | None:
        if not session_id:
            return None
        return self.intake.session_snapshot(
            user_id=int(user_id), chat_id=int(self.chat_id),
            session_id=str(session_id))

    def panel_session(self, user_id: int) -> Any | None:
        from handlers import shop_panel as panel_handler
        return panel_handler._sessions.get(int(self.chat_id), int(user_id))

    def _transcript_items(self) -> list[dict[str, Any]]:
        """Public and personal (ephemeral) product messages in event order."""
        items: list[dict[str, Any]] = []
        for item in self.stack.session.messages:
            items.append(dict(item))
        for item in self.stack.session.ephemeral_messages:
            copy = dict(item)
            copy["message_id"] = int(
                copy.get("ephemeral_message_id") or 0)
            items.append(copy)
        for item in self.stack.session.rich_messages:
            items.append(dict(item))
        items.sort(key=lambda item: int(item.get("seq") or 0))
        return items

    def preview_message_id(self, user_id: int) -> int | None:
        """Message id of the live checkout card, from actual product state."""
        from handlers import shop_panel as panel_handler
        panel = self.panel_session(user_id)
        if panel is not None:
            owner = panel_handler._owner_delivery_for(
                panel_handler._session_logical(panel))
            if owner is not None:
                if owner.ephemeral_message_id:
                    return int(owner.ephemeral_message_id)
                if owner.telegram_message_id:
                    return int(owner.telegram_message_id)
            if panel.session_message_id and int(panel.session_message_id) > 0:
                return int(panel.session_message_id)
        return None

    def replies_since(self, start_index: int) -> list[dict[str, Any]]:
        items = self._transcript_items()
        if isinstance(start_index, set):
            return [item for item in items
                    if int(item.get("seq") or 0) not in start_index]
        return [item for item in items[start_index:]]

    def bot_messages_count(self) -> int:
        return len(self._transcript_items())

    def cancel_button(self, user_id: int) -> tuple[int, str] | None:
        """Find the real rendered cancel button ``sp:ix:<token>``."""
        for item in reversed(self._transcript_items()):
            if int(item.get("receiver_user_id") or 0) not in (0, int(user_id)):
                if item.get("chat_id") == int(user_id):
                    pass
                elif int(item.get("receiver_user_id") or 0) != int(user_id):
                    continue
            data = _cancel_callback(item.get("reply_markup"))
            if data:
                return int(item.get("message_id") or 0), data
        return None

    async def close(self) -> None:
        await _reset_semantic_globals()
        await self.stack.close()


def _cancel_callback(markup: Any) -> str | None:
    rows = getattr(markup, "inline_keyboard", None)
    if not rows:
        return None
    for row in rows:
        for button in row:
            data = str(getattr(button, "callback_data", "") or "")
            if data.startswith("sp:ix:"):
                return data
    return None


def _role_is_member(participant: VirtualParticipant) -> bool:
    return bool(_ROLE_IS_MEMBER.get(participant.role,
                                    participant.role == "member"))


async def seed_identity_directory(stack: vts.VoteSimStack,
                                  participants: Sequence[VirtualParticipant],
                                  *, chat_id: int = DEFAULT_CHAT) -> None:
    """Record the virtual participants in the product's canonical directory.

    In production these rows arrive from Telegram updates/registration.  In the
    virtual stand the same product resolver must see the synthetic chat
    members, otherwise a natural display name cannot be resolved.  This writes
    only the isolated temp SQLite DB, never production.
    """
    now = int(stack.clock["now"])
    humans = 0
    for participant in participants:
        if participant.is_bot or participant.role == "bot":
            continue
        humans += 1
        await stack.db.upsert_tg_identity(
            int(participant.user_id),
            username=participant.username,
            first_name=participant.first_name or f"U{int(participant.user_id)}",
            last_name=participant.last_name or "",
            is_bot=False, source=VIRTUAL_IDENTITY_SOURCE, now=now)
        await stack.db.upsert_tg_membership(
            int(chat_id), int(participant.user_id),
            status=participant.status, is_member=_role_is_member(participant),
            authority=VIRTUAL_IDENTITY_AUTHORITY,
            source=VIRTUAL_IDENTITY_SOURCE, now=now)
    await stack.db.upsert_tg_chat_sync_state(
        int(chat_id), telegram_count=humans, known_count=humans,
        completeness="full", last_sync_at=now,
        source=VIRTUAL_IDENTITY_SOURCE, now=now)


class _PersonalityOverrides:
    """In-memory chat_overrides adapter for the real personality effect."""

    def __init__(self) -> None:
        self.docs: dict[int, dict] = {}

    async def get(self, chat_id: int):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id: int, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id: int, **_kwargs):
        self.docs.pop(int(chat_id), None)
        return True


class _AvatarProfile:
    """No-network Bot profile port for avatar effect tests."""

    async def current_photo(self, *, with_bytes=True):
        return None

    async def set_photo(self, content, mime):
        return True

    async def remove_photo(self):
        return True


def _register_product_effects(stack, tmp_path: Path) -> None:
    """Register the real product executors not owned by the base stack.

    The token/vote base registers moderation + personality_vote.  A populated
    product chat must also expose the actual executors of personality, task,
    image package and avatar; otherwise a truthful self-view would report
    them missing simply because the simulator was incomplete.
    """
    from services.shop_catalog import ProductKey
    if not stack.effects.available(ProductKey.PERSONALITY):
        from services.shop_personality_effect import PersonalityEffect
        effect = PersonalityEffect(
            db=stack.db, overrides=_PersonalityOverrides(),
            now_fn=lambda: stack.now)
        stack.effects.register(ProductKey.PERSONALITY, effect.handler,
                               cancel=getattr(effect, "cancel", None))
    if not stack.effects.available(ProductKey.TASK):
        from services.shop_task_effect import TaskEffect
        effect = TaskEffect(db=stack.db, now_fn=lambda: stack.now)
        stack.effects.register(ProductKey.TASK, effect.handler,
                               cancel=getattr(effect, "cancel", None))
    if not stack.effects.available(ProductKey.IMAGE_GENERATION):
        from services.shop_image_effect import build_image_generation_handler
        stack.effects.register(
            ProductKey.IMAGE_GENERATION,
            build_image_generation_handler(bot=stack.bot, db=stack.db))
    if not stack.effects.available(ProductKey.AVATAR):
        try:
            from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore
            from services.shop_avatar_effect import (
                build_avatar_effect_handler,
            )
            avatar_store = SQLiteAvatarStore(stack.path)
            avatar_store.ensure_schema()
            assets = AvatarAssetStore(directory=tmp_path / "avatar-assets")
            stack.effects.register(
                ProductKey.AVATAR,
                build_avatar_effect_handler(
                    store=avatar_store, assets=assets,
                    profile=_AvatarProfile(), db=stack.db, bot=stack.bot))
            stack.avatar_store = avatar_store
            stack.avatar_assets = assets
        except Exception:      # noqa: BLE001 — self-view reports it honestly
            logger.warning("[semantic-sim] avatar effect wiring unavailable",
                           exc_info=True)


async def build_semantic_stack(
        tmp_path: Path | str, *, participants: Sequence[VirtualParticipant],
        llm: Any, price: int = 0, seed: int = 0, strict: bool = False,
        chat_id: int = DEFAULT_CHAT,
        outcome_notifier: Any = None, memory: Any | None = None,
        tool_router: Any | None = None,
        free_task: Any | None = None,
        enable_tool_router: bool = False,
        populated_history: bool = False,
        tool_search: Any | None = None) -> SemanticStack:
    """Build the real product graph wired to the semantic checkout lane.

    By default the isolated memory seam is empty (the historical moderation
    scenarios start in a fresh chat).  Callers that need a populated chat can
    pass the real product memory over the same temp database and optionally
    the canonical ToolRouter/free-task hook; no other contract changes.
    """
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services import shop_panel as panel

    stack = await build_stack(
        Path(tmp_path), price=int(price), member_count=len(participants),
        participants=tuple(participants), seed=int(seed), strict=bool(strict),
        outcome_notifier=outcome_notifier)
    _register_product_effects(stack, Path(tmp_path))
    await seed_identity_directory(stack, participants, chat_id=chat_id)
    if populated_history and memory is None:
        memory = SQLiteHistoryMemory(stack.db)

    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm,
        db=stack.db)
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=stack.lifecycle)

    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    panel_handler._sessions = panel.SessionStore()
    if enable_tool_router and tool_router is None:
        from services.tool_router import ToolDeps, ToolRouter
        tool_router = ToolRouter(ToolDeps(
            search=tool_search,
            memory=memory if memory is not None else EmptyMemorySeam(),
            db=stack.db, aliases=AliasResolver("{}")))

    direct = DirectChatService(
        memory if memory is not None else EmptyMemorySeam(),
        stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        tool_router=tool_router,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request,
        free_task=free_task)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    return SemanticStack(
        stack=stack, intake=intake, direct=direct, llm=llm,
        participants=tuple(participants), chat_id=int(chat_id))


async def _reset_semantic_globals() -> None:
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from services import shop_panel as panel

    setup_direct_chat(None, None, None)
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def session_semantics(session: Any) -> dict[str, Any]:
    """Extract the independently checked moderation fields from a session."""
    if session is None:
        return {}
    intent = dict(getattr(session, "intent", None) or {})
    params = dict(intent.get("params") or {})
    addressee = dict(intent.get("addressee") or {})
    preview = dict(getattr(session, "preview", None) or {})
    target_user_id = (params.get("target_user_id")
                      or param_int(intent.get("target_user_id"))
                      or addressee.get("user_id"))
    duration = (params.get("duration_seconds")
                or intent.get("duration_seconds")
                or preview.get("duration_seconds"))
    price = preview.get("price_xtr")
    free = preview.get("free")
    return {
        "session_id": str(getattr(session, "session_id", "") or ""),
        "state": str(getattr(session, "state", "") or ""),
        "target_user_id": _as_int(target_user_id),
        "target_label": (preview.get("target")
                         or params.get("target_label")
                         or addressee.get("name") or ""),
        "duration_seconds": _as_int(duration),
        "price_xtr": _as_int(price),
        "free": (bool(free) if free is not None
                 else (_as_int(price) == 0)),
        "missing": list(getattr(session, "missing", ()) or ()),
        "question": str(getattr(session, "question", "") or ""),
    }


def param_int(value: Any) -> int | None:
    return _as_int(value)


def _as_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


__all__ = [
    "BOT_USERNAME", "DEFAULT_CHAT", "DEFAULT_OWNER", "EmptyMemorySeam",
    "SQLiteHistoryMemory",
    "PRODUCT_KEY", "ProductLLMUnavailable", "SESSION_CANCELLED",
    "SESSION_COLLECTING", "SESSION_PREVIEW", "SemanticStack",
    "VirtualParticipant", "build_product_llm", "build_semantic_stack",
    "has_product_llm", "json_safe", "load_product_config_cache",
    "model_identity", "param_int", "product_llm_config",
    "seed_identity_directory", "session_semantics",
]
