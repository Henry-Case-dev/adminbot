"""Additional MTProto client for the existing Adminbot (Telethon, bot token).

MODERATION-MTPROTO-IDENTITY-01 (2026-12-07).

aiogram stays the only client that handles user updates.  This module is a
*read source of trustworthy participant data* and a targeted username
resolver, authorised as the same bot with its existing ``bot_token``,
``api_id`` and ``api_hash``.  It never registers handlers, never dispatches
updates and never performs moderation.

Credentials are read from the environment only and are never logged:

* ``API_TOKEN`` (the existing aiogram bot token);
* ``TELEGRAM_API_ID`` / ``TELEGRAM_API_HASH`` (my.telegram.org);
* ``ADMINBOT_MTPROTO_SESSION_PATH`` (default ``var/mtproto/adminbot_identity``);
* ``ADMINBOT_MTPROTO_ENABLED`` / ``ADMINBOT_MTPROTO_RECONCILE_SECONDS``.

The Telethon session file lives outside Git (``var/`` is ignored) and is
protected by a per-file lock so two bot processes cannot race the same
session.  A lost/revoked session is re-created by the same bot-token flow;
there is no phone/SMS/QR login path in production.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from services import participant_directory as directory

logger = logging.getLogger(__name__)

DEFAULT_SESSION_PATH = "var/mtproto/adminbot_identity"
DEFAULT_RECONCILE_SECONDS = 21600        # full refresh cadence, not a visibility deadline
DEFAULT_RECONNECT_SECONDS = 300
DEFAULT_CONNECT_TIMEOUT = 20
PARTICIPANTS_PAGE_SIZE = 200             # Telegram's per-call maximum
LOOP_IDLE_SECONDS = 15


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)) or default)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class MtprotoConfig:
    enabled: bool = True
    session_path: str = DEFAULT_SESSION_PATH
    reconcile_seconds: int = DEFAULT_RECONCILE_SECONDS
    reconnect_seconds: int = DEFAULT_RECONNECT_SECONDS
    connect_timeout: int = DEFAULT_CONNECT_TIMEOUT
    api_id: int = 0
    api_hash: str = field(default="", repr=False)
    bot_token: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "MtprotoConfig":
        raw_id = os.getenv("TELEGRAM_API_ID", "").strip()
        try:
            api_id = int(raw_id) if raw_id else 0
        except ValueError:
            api_id = 0
        return cls(
            enabled=_env_bool("ADMINBOT_MTPROTO_ENABLED", True),
            session_path=os.getenv("ADMINBOT_MTPROTO_SESSION_PATH",
                                   DEFAULT_SESSION_PATH).strip()
            or DEFAULT_SESSION_PATH,
            reconcile_seconds=max(
                60, _env_int("ADMINBOT_MTPROTO_RECONCILE_SECONDS",
                             DEFAULT_RECONCILE_SECONDS)),
            reconnect_seconds=max(
                10, _env_int("ADMINBOT_MTPROTO_RECONNECT_SECONDS",
                             DEFAULT_RECONNECT_SECONDS)),
            connect_timeout=max(
                5, _env_int("ADMINBOT_MTPROTO_CONNECT_TIMEOUT",
                            DEFAULT_CONNECT_TIMEOUT)),
            api_id=api_id,
            api_hash=os.getenv("TELEGRAM_API_HASH", "").strip(),
            bot_token=os.getenv("API_TOKEN", "").strip(),
        )

    @property
    def missing(self) -> tuple[str, ...]:
        names = []
        if not self.api_id:
            names.append("TELEGRAM_API_ID")
        if not self.api_hash:
            names.append("TELEGRAM_API_HASH")
        if not self.bot_token:
            names.append("API_TOKEN")
        return tuple(names)


class MtprotoUnavailable(RuntimeError):
    """Typed failure for callers that must distinguish source outage."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = str(reason or "unavailable")


class _SessionLock:
    """Cross-process lock on the Telethon session file (pid-based, stale-aware)."""

    def __init__(self, session_path: str):
        self.path = Path(str(session_path) + ".lock")
        self.pid = os.getpid()
        self.held = False

    def acquire(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            logger.warning("[mtproto] cannot create session directory")
            return False
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._stale():
                    try:
                        self.path.unlink()
                    except OSError:
                        return False
                    continue
                return False
            except OSError:
                return False
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(str(self.pid))
            self.held = True
            return True
        return False

    def _stale(self) -> bool:
        try:
            value = int(self.path.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            value = 0
        if value <= 0:
            # A concurrent process may have created the lock but not written
            # its pid yet.  Do not steal a fresh lock in that window.
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                return True
            return age > 30
        return not _pid_alive(value)

    def release(self) -> None:
        if not self.held:
            return
        try:
            value = int(self.path.read_text(encoding="utf-8").strip() or 0)
            if value == self.pid:
                self.path.unlink()
        except (OSError, ValueError):
            pass
        self.held = False


class MTProtoIdentityClient:
    """Lifecycle + read methods for the bot's supplementary MTProto session."""

    def __init__(self, db=None, *, bot=None, config: MtprotoConfig | None = None,
                 chat_ids_provider: Callable[[], Any] | None = None):
        self.db = db
        self.bot = bot
        self.config = config or MtprotoConfig.from_env()
        self.chat_ids_provider = chat_ids_provider
        self.client = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._lock = _SessionLock(self.config.session_path)
        self._sync_locks: dict[int, asyncio.Lock] = {}
        self._pending_syncs: set[int] = set()
        self._requested_chats: set[int] = set()
        self._state = "new"
        self._reason = ""
        self._bot_id: int | None = None
        self._bot_username = ""
        self._connected_at = 0
        self._last_sync_at = 0
        self._dialogs_loaded = False
        self._mismatch_retry_done = False
        self._next_attempt_at = 0.0
        self._startup_reconcile_done = False

    # ── public state ───────────────────────────────────────────────────────
    @property
    def available(self) -> bool:
        return self._state == "ready" and self.client is not None

    def state(self) -> dict:
        return {
            "state": self._state,
            "reason": self._reason,
            "enabled": bool(self.config.enabled),
            "credentials_configured": not self.config.missing,
            "credentials_missing": list(self.config.missing),
            "session_configured": bool(self.config.session_path),
            "session_file_exists": Path(
                self.config.session_path + ".session").exists(),
            "lock_held": self._lock.held,
            "bot_id": self._bot_id,
            "bot_username": self._bot_username,
            "connected_at": self._connected_at,
            "last_sync_at": self._last_sync_at,
        }

    # ── lifecycle ──────────────────────────────────────────────────────────
    async def start(self) -> None:
        if not self.config.enabled:
            self._set_state("disabled", "ADMINBOT_MTPROTO_ENABLED=0")
            return
        if self.config.missing:
            self._set_state("credentials_missing",
                            "missing:" + ",".join(self.config.missing))
            logger.warning(
                "[mtproto] credentials missing (%s); MTProto identity source "
                "inactive — Bot API/reply/registry keep working",
                ", ".join(self.config.missing))
            return
        if not self._lock.acquire():
            self._set_state("instance_conflict",
                            "another process holds the session lock")
            logger.warning("[mtproto] session is in use by another process — "
                           "this instance will not open a second client")
            return
        try:
            await asyncio.wait_for(self._ensure_ready(),
                                   timeout=self.config.connect_timeout)
        except asyncio.TimeoutError:
            self._set_state("connect_timeout", "initial connection timed out")
        except Exception as exc:      # noqa: BLE001 — fail-open by design
            self._set_state("connect_error", _safe_error(exc))
            logger.warning("[mtproto] initial connect failed — fail-open | %s",
                           _safe_error(exc))
        if not self.available:
            self._next_attempt_at = time.time() + self.config.reconnect_seconds
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="mtproto-identity")
        if self.available:
            logger.info("[mtproto] client ready | bot_id=%s", self._bot_id)

    async def stop(self) -> None:
        self._stop.set()
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        await self._disconnect()
        self._lock.release()
        self._set_state("stopped", "")

    async def restart(self) -> None:
        """Re-read credentials from the environment and reconnect.

        Used after a credential rotation; the old session is discarded because
        an API id/hash or bot token change invalidates the authorization.
        """
        await self.stop()
        self.config = MtprotoConfig.from_env()
        self._startup_reconcile_done = False
        await self._discard_session()
        await self.start()

    async def request_sync(self, chat_id: int, *, reason: str = "event"
                           ) -> None:
        """Schedule an immediate refresh without blocking the Bot API update.

        A newly connected/upgraded chat is refreshed even when its last full
        reconciliation is recent.  If the source is currently down the request
        is kept in memory and drained by the background loop after reconnect.
        """
        cid = int(chat_id)
        logger.info("[mtproto] sync requested | chat=%s reason=%s", cid, reason)
        if self.available:
            if self.schedule_sync(cid, reason=reason):
                return
        self._requested_chats.add(cid)

    # ── connection / authorization ─────────────────────────────────────────
    async def _ensure_ready(self) -> bool:
        if self.available and self.client is not None and self.client.is_connected():
            return True
        if not self.available and time.time() < self._next_attempt_at:
            # Interactive resolution must not block on a known outage; the
            # background loop retries at the configured cadence.
            return False
        if not self.config.enabled:
            self._set_state("disabled", "")
            return False
        if self.config.missing:
            self._set_state("credentials_missing",
                            "missing:" + ",".join(self.config.missing))
            return False
        telethon = _import_telethon()
        if telethon is None:
            self._set_state("dependency_missing", "telethon is not installed")
            return False
        errors = telethon.errors
        if self.client is None:
            self.client = telethon.TelegramClient(
                self.config.session_path,
                int(self.config.api_id),
                self.config.api_hash,
                connection_retries=3,
                retry_delay=2,
                auto_reconnect=True,
                flood_sleep_threshold=0,
                receive_updates=False,
                entity_cache_limit=20000,
            )
        client = self.client
        try:
            if not client.is_connected():
                await client.connect()
            if not await client.is_user_authorized():
                await client.start(bot_token=self.config.bot_token)
            me = await client.get_me()
            if me is None:
                raise MtprotoUnavailable("get_me_empty")
        except errors.AuthKeyUnregisteredError as exc:
            await self._recover_session("auth_key_unregistered", exc)
            return False
        except errors.SessionRevokedError as exc:
            await self._recover_session("session_revoked", exc)
            return False
        except (OSError, asyncio.TimeoutError) as exc:
            self._set_state("network_unavailable", _safe_error(exc))
            return False
        except Exception as exc:      # noqa: BLE001
            self._set_state("connect_error", _safe_error(exc))
            return False
        expected_bot_id = await self._expected_bot_id()
        if expected_bot_id and int(me.id) != int(expected_bot_id):
            self._reason = "mtproto_identity_mismatch"
            self._set_state("identity_mismatch", self._reason)
            if not self._mismatch_retry_done:
                # One safe re-authorization with the currently configured
                # token (credential rotation).  A second mismatch means the
                # environment is inconsistent; stop retrying until restart.
                self._mismatch_retry_done = True
                logger.warning(
                    "[mtproto] identity mismatch: MTProto account=%s does not "
                    "match the configured bot=%s; re-authorizing once",
                    int(me.id), int(expected_bot_id))
                await self._disconnect()
                await self._discard_session()
            else:
                logger.error(
                    "[mtproto] identity mismatch persists: MTProto account=%s "
                    "does not match the configured bot=%s; source disabled",
                    int(me.id), int(expected_bot_id))
                await self._disconnect()
            return False
        self._mismatch_retry_done = False
        self._bot_id = int(me.id)
        self._bot_username = str(getattr(me, "username", "") or "")
        self._connected_at = int(time.time())
        _harden_session_file(self.config.session_path)
        self._reason = ""
        self._set_state("ready", "")
        try:
            await directory.persist_identity(
                self.db, me, source=directory.SOURCE_MT_CALL, confidence=0.99)
        except Exception:      # noqa: BLE001
            pass
        return True

    async def _ready_for_call(self) -> bool:
        if await self._ensure_ready():
            return True
        if self._state not in ("credentials_missing", "disabled",
                               "instance_conflict"):
            self._next_attempt_at = (time.time()
                                     + self.config.reconnect_seconds)
        return False

    async def _recover_session(self, reason: str, exc: Exception) -> None:
        """A revoked/lost session is re-created with the bot token (no QR)."""
        logger.warning("[mtproto] session invalid (%s) — re-authorizing with "
                       "the bot token", reason)
        self._set_state("session_invalid", reason)
        await self._disconnect()
        await self._discard_session()

    async def _expected_bot_id(self) -> int | None:
        value = getattr(self.bot, "id", None) if self.bot is not None else None
        if value is None and self.bot is not None:
            get_me = getattr(self.bot, "get_me", None)
            if callable(get_me):
                try:
                    me = await get_me()
                    value = getattr(me, "id", None)
                except Exception:      # noqa: BLE001
                    value = None
        try:
            return int(value) if value else None
        except (TypeError, ValueError):
            return None

    async def _discard_session(self) -> None:
        base = Path(self.config.session_path)
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = Path(str(base) + ".session" + suffix)
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                logger.warning("[mtproto] could not remove invalid session "
                               "file (path withheld)")
        self._dialogs_loaded = False
        if self.db is not None:
            try:
                await self.db.clear_tg_peer_cache()
            except Exception:      # noqa: BLE001
                logger.info("[mtproto] peer cache clear failed", exc_info=True)

    async def _disconnect(self) -> None:
        client, self.client = self.client, None
        if client is None:
            return
        try:
            disconnect = getattr(client, "disconnect", None)
            if callable(disconnect):
                result = disconnect()
                if asyncio.iscoroutine(result):
                    await result
        except Exception:      # noqa: BLE001
            logger.debug("[mtproto] disconnect raised", exc_info=True)

    def _set_state(self, state: str, reason: str) -> None:
        self._state = str(state)
        self._reason = str(reason or "")

    # ── background loop ────────────────────────────────────────────────────
    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                ready = await asyncio.wait_for(
                    self._ensure_ready(), timeout=self.config.connect_timeout)
                if ready:
                    await self._run_due_syncs()
                    delay = LOOP_IDLE_SECONDS
                else:
                    self._next_attempt_at = (time.time()
                                             + self.config.reconnect_seconds)
                    delay = self.config.reconnect_seconds
            except asyncio.CancelledError:
                raise
            except Exception as exc:      # noqa: BLE001 — keep source fail-open
                if _is_flood_wait(exc):
                    delay = self._flood_delay(exc)
                    self._set_state("flood_wait", f"retry_after={delay}")
                else:
                    self._set_state("error", _safe_error(exc))
                    logger.warning("[mtproto] background error — fail-open | %s",
                                   _safe_error(exc))
                    delay = self.config.reconnect_seconds
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=max(1, delay))
            except asyncio.TimeoutError:
                pass
        await self._disconnect()

    async def _run_due_syncs(self) -> None:
        if self.db is None or not self.available:
            return
        now = int(time.time())
        chat_ids = await self._known_chat_ids()
        forced = {int(cid) for cid in self._requested_chats}
        self._requested_chats.difference_update(forced)
        # Requested chats must be processed even when the provider did not
        # return them (e.g. joined during an MTProto outage).
        targets = sorted(set(int(cid) for cid in chat_ids) | forced)
        # A restart may have missed chat_member updates: reconcile every known
        # chat once, then fall back to the normal adaptive cadence.
        startup_pass = not self._startup_reconcile_done
        for chat_id in targets:
            if self._stop.is_set():
                return
            if int(chat_id) >= 0:
                continue
            try:
                state = await self.db.get_tg_chat_sync_state(int(chat_id))
            except Exception:      # noqa: BLE001
                state = None
            if state:
                if int(state.get("retry_after_at") or 0) > now:
                    if int(chat_id) in forced:
                        # A requested chat is not dropped by an existing
                        # FloodWait/retry window; drain it after the window.
                        self._requested_chats.add(int(chat_id))
                    continue
                last = int(state.get("last_sync_at") or 0)
                completed_full = (
                    str(state.get("completeness") or "")
                    == directory.COMPLETENESS_FULL)
                # The full-refresh cadence governs only a completed full
                # reconciliation.  An unfinished partial/error/flood result
                # follows its own stored retry deadline above; otherwise a due
                # 5-minute retry would be suppressed for the whole 6-hour
                # reconcile window.
                if (not startup_pass and int(chat_id) not in forced
                        and completed_full and last
                        and now - last < self.config.reconcile_seconds):
                    continue
            try:
                result = await self.sync_chat(int(chat_id), reason="reconcile")
                if int(chat_id) in forced and isinstance(result, dict):
                    # sync_chat converts FloodWait and other sync failures
                    # into a returned state instead of raising.  Keep the
                    # requested chat in the drain set until a real result.
                    reason = str(result.get("reason") or "")
                    if (reason == "flood_wait" or reason.startswith("error:")
                            or str(result.get("completeness") or "")
                            == directory.COMPLETENESS_ERROR):
                        self._requested_chats.add(int(chat_id))
            except asyncio.CancelledError:
                raise
            except Exception as exc:      # noqa: BLE001
                if _is_flood_wait(exc):
                    delay = self._flood_delay(exc)
                    await self._save_state(
                        int(chat_id), completeness=directory.COMPLETENESS_PARTIAL,
                        reason="flood_wait",
                        retry_after_at=now + delay,
                        source=directory.SOURCE_MT_PARTIAL)
                    return
                if int(chat_id) in forced:
                    self._requested_chats.add(int(chat_id))
                logger.warning("[mtproto] reconcile failed | chat=%s | %s",
                               chat_id, _safe_error(exc))
                if not self.available:
                    return
        self._startup_reconcile_done = True
        try:
            self._last_sync_at = int(time.time())
        except Exception:      # noqa: BLE001
            pass

    async def _known_chat_ids(self) -> list[int]:
        provider_ids: list[int] = []
        if callable(self.chat_ids_provider):
            try:
                result = self.chat_ids_provider()
                if asyncio.iscoroutine(result):
                    result = await result
                provider_ids = [int(value) for value in (result or ())
                                if value is not None]
            except Exception:      # noqa: BLE001
                logger.debug("[mtproto] chat id provider failed",
                             exc_info=True)
        try:
            smart = await self.db.get_smart_chat_ids()
        except Exception:      # noqa: BLE001
            smart = []
        try:
            known = await self.db.get_tg_known_chat_ids()
        except Exception:      # noqa: BLE001
            known = []
        # Provider is not exclusive: a chat joined during an outage exists only
        # in tg_chat_membership until its first sync.
        return sorted({int(x) for x in
                       list(provider_ids) + list(smart) + list(known)
                       if int(x) < 0})

    # ── participant sync ───────────────────────────────────────────────────
    def schedule_sync(self, chat_id: int, *, reason: str = "manual") -> bool:
        """Start one background refresh; repeated clicks are idempotent."""
        cid = int(chat_id)
        if cid in self._pending_syncs:
            return False
        if not self.available:
            return False
        self._pending_syncs.add(cid)

        async def _runner():
            try:
                await self.sync_chat(cid, reason=reason)
            except Exception:      # noqa: BLE001 — state records the failure
                logger.warning("[mtproto] background manual sync failed | "
                               "chat=%s", cid, exc_info=True)
            finally:
                self._pending_syncs.discard(cid)

        asyncio.create_task(_runner(), name=f"mtproto-sync-{cid}")
        return True

    async def sync_chat(self, chat_id: int, *, reason: str = "manual") -> dict:
        lock = self._sync_locks.setdefault(int(chat_id), asyncio.Lock())
        async with lock:
            try:
                return await self._sync_chat_locked(int(chat_id), reason=reason)
            except Exception as exc:      # noqa: BLE001
                if _is_flood_wait(exc):
                    delay = self._flood_delay(exc)
                    return await self._save_state(
                        int(chat_id),
                        completeness=directory.COMPLETENESS_PARTIAL,
                        reason="flood_wait",
                        retry_after_at=int(time.time()) + delay,
                        source=directory.SOURCE_MT_PARTIAL)
                raise

    async def _sync_chat_locked(self, chat_id: int, *, reason: str) -> dict:
        if not await self._ensure_ready():
            raise MtprotoUnavailable(self._state)
        now = int(time.time())
        await self._save_state(chat_id, last_attempt_at=now,
                               reason=f"sync:{reason}",
                               source=directory.SOURCE_MT_SYNC)
        if chat_id <= -1_000_000_000_000:
            return await self._sync_supergroup(chat_id, now)
        if chat_id < 0:
            return await self._sync_basic_group(chat_id, now)
        return await self._save_state(
            chat_id, completeness=directory.COMPLETENESS_UNKNOWN,
            reason="chat_not_group", source=directory.SOURCE_MT_SYNC,
            last_sync_at=now)

    async def _sync_supergroup(self, chat_id: int, now: int) -> dict:
        telethon = _import_telethon()
        types = telethon.tl.types
        functions = telethon.tl.functions
        input_channel, peer_json = await self._input_channel(chat_id)
        if input_channel is None:
            return await self._save_state(
                chat_id, completeness=directory.COMPLETENESS_ERROR,
                reason="peer_unavailable", source=directory.SOURCE_MT_SYNC,
                last_sync_at=0, peer_json=peer_json,
                retry_after_at=now + self.config.reconnect_seconds)
        participants: dict[int, dict] = {}
        users: dict[int, Any] = {}
        total: int | None = None
        offset = 0
        while True:
            try:
                result = await self.client(functions.channels.GetParticipantsRequest(
                    channel=input_channel,
                    filter=types.ChannelParticipantsSearch(q=""),
                    offset=offset,
                    limit=PARTICIPANTS_PAGE_SIZE,
                    hash=0,
                ))
            except Exception as exc:      # noqa: BLE001
                if _is_auth_error(exc):
                    # A revoked/lost session is still an interrupted
                    # pagination: keep fetched pages and replace a prior full
                    # snapshot with an explicitly incomplete recovery state.
                    # The session cache/access hashes are invalidated by the
                    # existing recovery, so peer_json must stay empty.
                    partial = offset > 0 or bool(participants)
                    await self._persist_partial_fragment(
                        chat_id, participants, users, "")
                    await self._recover_session(exc.__class__.__name__, exc)
                    await self._save_state(
                        chat_id,
                        completeness=(directory.COMPLETENESS_PARTIAL
                                      if partial
                                      else directory.COMPLETENESS_ERROR),
                        reason="session_invalid", telegram_count=total,
                        known_count=len(participants),
                        source=(directory.SOURCE_MT_PARTIAL if partial
                                else directory.SOURCE_MT_SYNC),
                        peer_json="",
                        last_sync_at=(now if partial else 0),
                        retry_after_at=(now
                                        + self.config.reconnect_seconds))
                    raise MtprotoUnavailable("session_invalid")
                # Pages that already succeeded are real Telegram facts.  Keep
                # them as an explicitly incomplete sample before the failure
                # propagates, so an interrupted pagination never discards a
                # member Telegram already supplied.  PARTIAL completeness
                # never absent-marks participants omitted by the truncation.
                if offset > 0 or participants:
                    await self._persist_partial_fragment(
                        chat_id, participants, users, peer_json)
                if _is_flood_wait(exc):
                    raise
                reason = _classify_sync_error(exc)
                partial = offset > 0
                forbidden = _is_forbidden_sync_error(exc)
                if forbidden:
                    completeness = directory.COMPLETENESS_FORBIDDEN
                    last_sync_at = 0
                    retry_delay = self.config.reconcile_seconds
                else:
                    completeness = (directory.COMPLETENESS_PARTIAL if partial
                                    else directory.COMPLETENESS_ERROR)
                    last_sync_at = now if partial else 0
                    retry_delay = self.config.reconnect_seconds
                return await self._save_state(
                    chat_id, completeness=completeness, reason=reason,
                    telegram_count=total,
                    source=(directory.SOURCE_MT_PARTIAL if partial
                            else directory.SOURCE_MT_SYNC),
                    peer_json=peer_json, last_sync_at=last_sync_at,
                    retry_after_at=now + retry_delay)
            total = int(getattr(result, "count", total) or 0)
            for participant in getattr(result, "participants", ()) or ():
                status = _participant_status(participant, types)
                uid = _participant_user_id(participant)
                # An unrecognised constructor is not a member guess: leave the
                # user untouched in this sample rather than persisting unknown.
                if uid and status != directory.STATUS_UNKNOWN:
                    participants[uid] = {
                        "status": status,
                        "rights": _participant_rights(participant)}
            for user in getattr(result, "users", ()) or ():
                uid = int(getattr(user, "id", 0) or 0)
                if uid:
                    users[uid] = user
            page_size = len(getattr(result, "participants", ()) or ())
            offset += page_size
            if page_size == 0:
                break
            if total and len(participants) >= total:
                break
        completeness = directory.COMPLETENESS_FULL
        if not total or len(participants) < total:
            # Without a positive authoritative count (or with a short list)
            # the sample cannot be proven complete, so it must not drive
            # absent-marking.
            completeness = directory.COMPLETENESS_PARTIAL
        await self._persist_sync(
            chat_id, participants, users, completeness=completeness,
            telegram_count=total, peer_json=peer_json,
            source=(directory.SOURCE_MT_SYNC if completeness
                    == directory.COMPLETENESS_FULL
                    else directory.SOURCE_MT_PARTIAL))
        retry_after = (0 if completeness == directory.COMPLETENESS_FULL
                       else now + self.config.reconnect_seconds)
        return await self._save_state(
            chat_id, completeness=completeness, reason="",
            telegram_count=total, known_count=len(participants),
            last_sync_at=now, peer_json=peer_json,
            retry_after_at=retry_after,
            source=(directory.SOURCE_MT_SYNC if completeness
                    == directory.COMPLETENESS_FULL
                    else directory.SOURCE_MT_PARTIAL))

    async def _sync_basic_group(self, chat_id: int, now: int) -> dict:
        telethon = _import_telethon()
        types = telethon.tl.types
        functions = telethon.tl.functions
        chat_native_id = abs(int(chat_id))
        peer_json = json.dumps({"kind": "chat", "chat_id": chat_native_id},
                               sort_keys=True)
        try:
            result = await self.client(functions.messages.GetFullChatRequest(
                chat_id=chat_native_id))
        except Exception as exc:      # noqa: BLE001
            if _is_auth_error(exc):
                await self._recover_session(exc.__class__.__name__, exc)
                # A prior full snapshot must not mask this failed
                # reconciliation; the recovery deadline follows reconnect.
                await self._save_state(
                    chat_id, completeness=directory.COMPLETENESS_ERROR,
                    reason="session_invalid", peer_json="",
                    source=directory.SOURCE_MT_SYNC, last_sync_at=0,
                    retry_after_at=(now + self.config.reconnect_seconds))
                raise MtprotoUnavailable("session_invalid")
            if _is_flood_wait(exc):
                raise
            forbidden = _is_forbidden_sync_error(exc)
            return await self._save_state(
                chat_id,
                completeness=(directory.COMPLETENESS_FORBIDDEN if forbidden
                              else directory.COMPLETENESS_ERROR),
                reason=_classify_sync_error(exc), peer_json=peer_json,
                source=directory.SOURCE_MT_SYNC, last_sync_at=0,
                retry_after_at=now + (self.config.reconcile_seconds if forbidden
                                      else self.config.reconnect_seconds))
        full_chat = getattr(result, "full_chat", None)
        participants_obj = getattr(full_chat, "participants", None)
        if isinstance(participants_obj, types.ChatParticipantsForbidden):
            return await self._save_state(
                chat_id, completeness=directory.COMPLETENESS_FORBIDDEN,
                reason="participants_forbidden", peer_json=peer_json,
                source=directory.SOURCE_MT_SYNC, last_sync_at=0,
                retry_after_at=now + self.config.reconcile_seconds)
        if participants_obj is None:
            return await self._save_state(
                chat_id, completeness=directory.COMPLETENESS_PARTIAL,
                reason="participants_unavailable", peer_json=peer_json,
                source=directory.SOURCE_MT_PARTIAL, last_sync_at=0,
                retry_after_at=now + self.config.reconnect_seconds)
        users = {int(getattr(u, "id", 0)): u
                 for u in (getattr(result, "users", ()) or ())
                 if getattr(u, "id", None)}
        participants: dict[int, dict] = {}
        unrecognized = False
        for participant in (getattr(participants_obj, "participants", ()) or ()):
            uid = _participant_user_id(participant)
            status = _participant_status(participant, types)
            if uid and status != directory.STATUS_UNKNOWN:
                participants[uid] = {
                    "status": status,
                    "rights": _participant_rights(participant)}
            elif uid:
                # An unknown constructor cannot be proven present; keep the
                # vector incomplete instead of absent-marking that user.
                unrecognized = True
        if not participants:
            # Never treat an empty basic-group vector as a complete list and
            # mark every known member left.
            return await self._save_state(
                chat_id, completeness=directory.COMPLETENESS_PARTIAL,
                reason="participants_unavailable", peer_json=peer_json,
                source=directory.SOURCE_MT_PARTIAL, last_sync_at=0,
                retry_after_at=now + self.config.reconnect_seconds)
        if unrecognized:
            await self._persist_sync(
                chat_id, participants, users,
                completeness=directory.COMPLETENESS_PARTIAL,
                telegram_count=len(participants), peer_json=peer_json,
                source=directory.SOURCE_MT_PARTIAL)
            return await self._save_state(
                chat_id, completeness=directory.COMPLETENESS_PARTIAL,
                reason="participant_unrecognized",
                telegram_count=len(participants),
                known_count=len(participants), last_sync_at=0,
                peer_json=peer_json, source=directory.SOURCE_MT_PARTIAL,
                retry_after_at=now + self.config.reconnect_seconds)
        await self._persist_sync(
            chat_id, participants, users,
            completeness=directory.COMPLETENESS_FULL,
            telegram_count=len(participants), peer_json=peer_json,
            source=directory.SOURCE_MT_SYNC)
        return await self._save_state(
            chat_id, completeness=directory.COMPLETENESS_FULL, reason="",
            telegram_count=len(participants),
            known_count=len(participants), last_sync_at=now,
            retry_after_at=0, peer_json=peer_json,
            source=directory.SOURCE_MT_SYNC)

    async def _persist_sync(self, chat_id: int, participants: dict[int, dict],
                            users: dict[int, Any], *, completeness: str,
                            telegram_count: int | None, peer_json: str,
                            source: str) -> None:
        if self.db is None:
            return
        now = int(time.time())
        for uid, meta in participants.items():
            user = users.get(uid)
            status = str(meta.get("status") or directory.STATUS_MEMBER)
            is_member = status in (directory.STATUS_CREATOR,
                                   directory.STATUS_ADMINISTRATOR,
                                   directory.STATUS_MEMBER,
                                   directory.STATUS_RESTRICTED)
            rights = str(meta.get("rights") or "")
            # A live/full list that says member/left proves stale admin rights
            # are gone; keep parsed MTProto admin/banned rights when present.
            clear_rights = bool(
                not rights and status not in (directory.STATUS_CREATOR,
                                              directory.STATUS_ADMINISTRATOR))
            if user is not None:
                # Missing user object means "no identity fields supplied";
                # never overwrite a known username/first_name/access_hash with
                # empty defaults.
                await directory.persist_identity(
                    self.db, user, source=source, confidence=0.95, now=now)
            await directory.persist_membership(
                self.db, chat_id, user or {"id": uid}, status=status,
                is_member=is_member, rights=rights or None,
                clear_rights=clear_rights, source=source, confidence=0.95,
                now=now)
        if completeness == directory.COMPLETENESS_FULL:
            try:
                await self.db.mark_tg_memberships_absent(
                    chat_id, participants.keys(), source=source, now=now)
            except Exception:      # noqa: BLE001
                logger.warning("[mtproto] absent marking failed | chat=%s",
                               chat_id, exc_info=True)

    async def _persist_partial_fragment(
            self, chat_id: int, participants: dict[int, dict],
            users: dict[int, Any], peer_json: str) -> None:
        """Persist pages fetched before an interrupted pagination.

        The sample is explicitly incomplete, so it can add/refresh known
        members and identities but never absent-marks the users Telegram did
        not get to return.
        """
        if not participants:
            return
        try:
            await self._persist_sync(
                chat_id, participants, users,
                completeness=directory.COMPLETENESS_PARTIAL,
                telegram_count=None, peer_json=peer_json,
                source=directory.SOURCE_MT_PARTIAL)
        except Exception:      # noqa: BLE001 — retry state is still recorded
            logger.warning("[mtproto] partial fragment persist failed | "
                           "chat=%s", chat_id, exc_info=True)

    async def _save_state(self, chat_id: int, **kwargs) -> dict:
        if self.db is not None:
            try:
                await self.db.upsert_tg_chat_sync_state(int(chat_id), **kwargs)
            except Exception:      # noqa: BLE001
                logger.warning("[mtproto] sync state write failed | chat=%s",
                               chat_id, exc_info=True)
        if self.db is not None:
            try:
                return await self.db.get_tg_chat_sync_state(int(chat_id)) or {}
            except Exception:      # noqa: BLE001
                return {}
        return dict(kwargs)

    # ── peer / entity resolution ───────────────────────────────────────────
    async def _input_channel(self, chat_id: int):
        telethon = _import_telethon()
        types = telethon.tl.types
        channel_id = int(chat_id) + 1_000_000_000_000
        channel_id = abs(channel_id)
        peer_json = ""
        access_hash = 0
        if self.db is not None:
            try:
                state = await self.db.get_tg_chat_sync_state(int(chat_id))
            except Exception:      # noqa: BLE001
                state = None
            if state and state.get("peer_json"):
                try:
                    data = json.loads(state["peer_json"])
                    if int(data.get("channel_id") or 0) == channel_id:
                        access_hash = int(data.get("access_hash") or 0)
                        peer_json = state["peer_json"]
                except (ValueError, TypeError):
                    data = {}
        if not access_hash:
            # A bot's Bot API chat_id is not enough for an InputPeer.  Resolve
            # the real entity from the session/dialog cache first; only then
            # fall back to a bare PeerChannel (which needs an access_hash).
            entity = await self._get_entity_safe(int(chat_id))
            if entity is not None:
                access_hash = int(getattr(entity, "access_hash", 0) or 0)
        if not access_hash:
            entity = await self._get_entity_safe(types.PeerChannel(channel_id))
            if entity is not None:
                access_hash = int(getattr(entity, "access_hash", 0) or 0)
        if not access_hash:
            return None, peer_json
        peer_json = json.dumps(
            {"kind": "channel", "channel_id": channel_id,
             "access_hash": access_hash}, sort_keys=True)
        return types.InputChannel(channel_id=channel_id,
                                  access_hash=access_hash), peer_json

    async def _input_chat(self, chat_id: int):
        telethon = _import_telethon()
        types = telethon.tl.types
        native = abs(int(chat_id))
        return types.InputPeerChat(chat_id=native)

    async def _get_entity_safe(self, peer):
        if self.client is None:
            return None
        try:
            return await self.client.get_entity(peer)
        except Exception:      # noqa: BLE001 — cache may not know the entity
            pass
        if not self._dialogs_loaded:
            try:
                # Bots only see their own chats; this populates the session
                # entity/access_hash cache used to build a real InputPeer.
                await self.client.get_dialogs()
                self._dialogs_loaded = True
            except Exception:      # noqa: BLE001
                logger.info("[mtproto] get_dialogs unavailable", exc_info=True)
        try:
            return await self.client.get_entity(peer)
        except Exception:      # noqa: BLE001
            return None

    # ── addressed resolution / membership ──────────────────────────────────
    async def resolve_username(self, username: str) -> dict:
        """Resolve a username to a real user entity.

        Returns ``{"kind": "user"|"chat"|"none"}``.  Source failures raise
        :class:`MtprotoUnavailable` so callers never turn an outage into a
        false "user does not exist".
        """
        if not await self._ready_for_call():
            raise MtprotoUnavailable(self._state)
        telethon = _import_telethon()
        types = telethon.tl.types
        functions = telethon.tl.functions
        try:
            result = await self.client(functions.contacts.ResolveUsernameRequest(
                username=str(username or "").lstrip("@")))
        except Exception as exc:      # noqa: BLE001
            if _is_auth_error(exc):
                await self._recover_session(exc.__class__.__name__, exc)
                raise MtprotoUnavailable("session_invalid") from exc
            if _is_flood_wait(exc):
                delay = self._flood_delay(exc)
                self._set_state("flood_wait", f"retry_after={delay}")
                self._next_attempt_at = time.time() + delay
                raise MtprotoUnavailable("flood_wait") from exc
            if exc.__class__.__name__ in ("UsernameNotOccupiedError",
                                          "UsernameInvalidError"):
                return {"kind": "none", "username": ""}
            logger.info("[mtproto] resolveUsername failed | %s",
                        _safe_error(exc))
            raise MtprotoUnavailable(_safe_error(exc)) from exc
        peer = getattr(result, "peer", None)
        users = list(getattr(result, "users", ()) or ())
        peer_user_id = int(getattr(peer, "user_id", 0) or 0)
        if peer_user_id:
            user = next((u for u in users
                         if int(getattr(u, "id", 0) or 0) == peer_user_id), None)
            if user is None:
                return {"kind": "none", "username": ""}
            return {
                "kind": "user",
                "user_id": peer_user_id,
                "username": str(getattr(user, "username", "") or ""),
                "first_name": str(getattr(user, "first_name", "") or ""),
                "last_name": str(getattr(user, "last_name", "") or ""),
                "is_bot": bool(getattr(user, "is_bot", False)
                               or getattr(user, "bot", False)),
                "access_hash": int(getattr(user, "access_hash", 0) or 0),
            }
        return {"kind": "chat", "username": str(username or "")}

    async def membership_fact(self, chat_id: int, user_id: int) -> dict | None:
        """MTProto fallback membership (used when Bot API has no answer)."""
        if not await self._ready_for_call():
            return None
        if int(chat_id) <= -1_000_000_000_000:
            return await self._membership_supergroup(chat_id, user_id)
        return await self._membership_basic(chat_id, user_id)

    async def _membership_supergroup(self, chat_id: int,
                                     user_id: int) -> dict | None:
        telethon = _import_telethon()
        types = telethon.tl.types
        functions = telethon.tl.functions
        input_channel, _peer = await self._input_channel(chat_id)
        if input_channel is None:
            return None
        access_hash = 0
        if self.db is not None:
            try:
                identity = await self.db.get_tg_identity(int(user_id))
            except Exception:      # noqa: BLE001
                identity = None
            if identity:
                access_hash = int(identity.get("access_hash") or 0)
        if not access_hash and self.client is not None:
            try:
                entity = await self.client.get_entity(int(user_id))
                access_hash = int(getattr(entity, "access_hash", 0) or 0)
            except Exception:      # noqa: BLE001
                access_hash = 0
        try:
            result = await self.client(functions.channels.GetParticipantRequest(
                channel=input_channel,
                participant=types.InputPeerUser(user_id=int(user_id),
                                                access_hash=access_hash or 0),
            ))
        except Exception as exc:      # noqa: BLE001
            if exc.__class__.__name__ in ("UserNotParticipantError",):
                return {"status": directory.STATUS_LEFT, "is_member": False,
                        "rights": "", "rights_known": True,
                        "source": directory.SOURCE_MT_CALL, "verified": True}
            logger.info("[mtproto] getParticipant unavailable | %s",
                        _safe_error(exc))
            return None
        participant = getattr(result, "participant", None)
        status = _participant_status(participant, types)
        if status == directory.STATUS_UNKNOWN:
            # Missing or unrecognised constructor is unavailable, never a
            # verified present member.
            logger.info("[mtproto] getParticipant unrecognised constructor")
            return None
        is_member = status in (directory.STATUS_CREATOR,
                               directory.STATUS_ADMINISTRATOR,
                               directory.STATUS_MEMBER,
                               directory.STATUS_RESTRICTED)
        user = next((u for u in (getattr(result, "users", ()) or ())
                     if int(getattr(u, "id", 0) or 0) == int(user_id)), None)
        if user is not None:
            try:
                await directory.persist_identity(
                    self.db, user, source=directory.SOURCE_MT_CALL,
                    confidence=0.99)
            except Exception:      # noqa: BLE001
                pass
        rights, rights_known = _participant_rights_info(participant)
        return {"status": status, "is_member": is_member,
                "rights": rights, "rights_known": rights_known,
                "source": directory.SOURCE_MT_CALL, "verified": True,
                "user": user}

    async def _membership_basic(self, chat_id: int,
                                user_id: int) -> dict | None:
        telethon = _import_telethon()
        types = telethon.tl.types
        functions = telethon.tl.functions
        try:
            result = await self.client(functions.messages.GetFullChatRequest(
                chat_id=abs(int(chat_id))))
        except Exception:      # noqa: BLE001
            return None
        full_chat = getattr(result, "full_chat", None)
        if full_chat is None:
            return None
        participants_obj = getattr(full_chat, "participants", None)
        if participants_obj is None or isinstance(
                participants_obj, types.ChatParticipantsForbidden):
            return None
        participants = list(
            getattr(participants_obj, "participants", ()) or ())
        if not participants:
            # An empty participant vector is not proof of absence: the bot
            # itself must be present in a basic group it can inspect.
            return None
        user = next((u for u in (getattr(result, "users", ()) or ())
                     if int(getattr(u, "id", 0) or 0) == int(user_id)), None)
        for participant in participants:
            if _participant_user_id(participant) == int(user_id):
                status = _participant_status(participant, types)
                if status == directory.STATUS_UNKNOWN:
                    return None
                rights, rights_known = _participant_rights_info(participant)
                is_member = status in (directory.STATUS_CREATOR,
                                       directory.STATUS_ADMINISTRATOR,
                                       directory.STATUS_MEMBER,
                                       directory.STATUS_RESTRICTED)
                return {"status": status,
                        "is_member": is_member,
                        "rights": rights, "rights_known": rights_known,
                        "source": directory.SOURCE_MT_CALL,
                        "verified": True, "user": user}
        return {"status": directory.STATUS_LEFT, "is_member": False,
                "rights": "", "rights_known": True,
                "source": directory.SOURCE_MT_CALL, "verified": True}

    # ── helpers ────────────────────────────────────────────────────────────
    def _flood_delay(self, exc: Exception) -> int:
        try:
            seconds = int(getattr(exc, "seconds", 0) or 0)
        except (TypeError, ValueError):
            seconds = 0
        return max(1, seconds)


def _pid_alive(pid: int) -> bool:
    """Cross-platform liveness probe for a stale-lock decision.

    Unknown platforms/errors are treated as "alive" so a password/session
    lock is never stolen on a false negative.  On Windows ``os.kill(pid, 0)``
    would terminate the process, so ``OpenProcess`` is used instead.
    """
    if pid <= 0:
        return False
    try:
        import psutil
        return bool(psutil.pid_exists(pid))
    except Exception:      # noqa: BLE001 — optional dependency
        pass
    if os.name == "nt":
        try:
            import ctypes
            process_query_limited_information = 0x1000
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(
                process_query_limited_information, False, int(pid))
            if handle:
                kernel32.CloseHandle(handle)
                return True
            error = int(kernel32.GetLastError() or 0)
            # 87 = ERROR_INVALID_PARAMETER → no such process.  Anything else
            # (e.g. access denied) is not proof of death: keep the lock.
            return error != 87
        except Exception:      # noqa: BLE001 — cannot decide: assume alive
            return True
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def _harden_session_file(session_path: str) -> None:
    """Best-effort owner-only permissions for the auth-key file (POSIX)."""
    if os.name == "nt":
        return
    try:
        os.chmod(str(session_path) + ".session", 0o600)
    except OSError:
        pass
    try:
        os.chmod(str(Path(session_path).parent), 0o700)
    except OSError:
        pass


def _import_telethon():
    try:
        import telethon      # noqa: F401
        from telethon import TelegramClient  # noqa: F401
        return telethon
    except Exception:      # noqa: BLE001 — optional dependency, fail-open
        return None


def _is_flood_wait(exc: Exception) -> bool:
    return exc.__class__.__name__ in ("FloodWaitError", "FloodPremiumWaitError")


def _is_auth_error(exc: Exception) -> bool:
    return exc.__class__.__name__ in (
        "AuthKeyUnregisteredError", "SessionRevokedError",
        "UserDeactivatedError", "AuthKeyDuplicatedError")


def _safe_error(exc: Exception) -> str:
    """Error class name only: no token, hash, path or message payload leaks."""
    return exc.__class__.__name__ if exc is not None else "unknown"


_FORBIDDEN_SYNC_ERRORS = frozenset({
    "ChatAdminRequiredError", "ChannelPrivateError", "ChatForbiddenError",
    "ChannelInvalidError", "PeerIdInvalidError", "UserBannedInChannelError",
    "ChatWriteForbiddenError", "ChannelMonoforumUnsupported",
})


def _is_forbidden_sync_error(exc: Exception) -> bool:
    """Only a permission/private/peer denial is a stable forbidden state."""
    return exc.__class__.__name__ in _FORBIDDEN_SYNC_ERRORS


def _classify_sync_error(exc: Exception) -> str:
    name = exc.__class__.__name__
    mapping = {
        "ChatAdminRequiredError": "bot_admin_required",
        "ChannelPrivateError": "channel_private",
        "ChatForbiddenError": "chat_forbidden",
        "ChannelInvalidError": "channel_invalid",
        "PeerIdInvalidError": "peer_invalid",
        "UserBannedInChannelError": "bot_banned",
        "ChatWriteForbiddenError": "chat_forbidden",
        "ChannelMonoforumUnsupported": "monoforum_unsupported",
    }
    return mapping.get(name, "error:" + name)


def _participant_user_id(participant: Any) -> int:
    for attr in ("user_id", "peer"):
        value = getattr(participant, attr, None)
        if value is None:
            continue
        if isinstance(value, int):
            return int(value)
        uid = getattr(value, "user_id", None)
        if uid:
            return int(uid)
    return 0


def _participant_rights_info(participant: Any) -> tuple[str, bool]:
    """Boolean MTProto rights snapshot plus whether Telegram supplied one.

    Bot API-style rights_json keys are reused where possible; admin rights are
    prefixed to avoid colliding with banned-rights names.  ``False`` means the
    constructor carries no rights vector at all (e.g. ChatParticipantAdmin),
    which is *unknown*, not an authoritative empty permission set.
    """
    data: dict[str, bool] = {}
    supplied = False
    for attr, prefix in (("admin_rights", "admin_"),
                         ("banned_rights", "banned_")):
        rights = getattr(participant, attr, None)
        if rights is None:
            continue
        supplied = True
        try:
            items = vars(rights).items()
        except TypeError:      # no __dict__ on a TLObject
            continue
        for name, value in items:
            if name.startswith("_") or not isinstance(value, bool):
                continue
            data[prefix + name] = bool(value)
    return (json.dumps(data, sort_keys=True) if data else ""), supplied


def _participant_rights(participant: Any) -> str:
    return _participant_rights_info(participant)[0]


def _participant_status(participant: Any, types) -> str:
    """Map every documented Telegram participant constructor explicitly.

    An unrecognised/missing constructor is ``unknown``: guessing "member"
    would turn malformed or newer transport data into a verified presence.
    """
    if participant is None:
        return directory.STATUS_UNKNOWN
    if isinstance(participant, getattr(types, "ChannelParticipantLeft", ())):
        return directory.STATUS_LEFT
    if isinstance(participant, getattr(types, "ChannelParticipantCreator", ())):
        return directory.STATUS_CREATOR
    if isinstance(participant, getattr(types, "ChannelParticipantAdmin", ())):
        return directory.STATUS_ADMINISTRATOR
    if isinstance(participant, getattr(types, "ChannelParticipantBanned", ())):
        if bool(getattr(participant, "left", False)):
            return directory.STATUS_LEFT
        if bool(getattr(participant, "kicked", False)):
            return directory.STATUS_KICKED
        return directory.STATUS_RESTRICTED
    if isinstance(participant, getattr(types, "ChannelParticipantSelf", ())):
        return directory.STATUS_MEMBER
    if isinstance(participant, getattr(types, "ChannelParticipant", ())):
        return directory.STATUS_MEMBER
    if isinstance(participant, getattr(types, "ChatParticipantCreator", ())):
        return directory.STATUS_CREATOR
    if isinstance(participant, getattr(types, "ChatParticipantAdmin", ())):
        return directory.STATUS_ADMINISTRATOR
    if isinstance(participant, getattr(types, "ChatParticipant", ())):
        return directory.STATUS_MEMBER
    return directory.STATUS_UNKNOWN


__all__ = [
    "MTProtoIdentityClient", "MtprotoConfig", "MtprotoUnavailable",
    "DEFAULT_SESSION_PATH",
]
