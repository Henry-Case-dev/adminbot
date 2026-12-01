"""Telethon client lifecycle for the permanent Telegram E2E harness.

Telethon is an optional tool dependency, not a product runtime dependency.
It is imported lazily so the product venv and the ordinary test suite do not
need it.  Credentials and the session path are never printed or logged.
"""
from __future__ import annotations

import asyncio
import inspect
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, TypeVar
from urllib.parse import unquote, urlsplit

from tools.telegram_e2e.errors import (
    CredentialsMissing,
    FloodWaitExceeded,
    NotAuthorized,
    SafetyError,
    SessionRevoked,
    TelethonUnavailable,
)
from tools.telegram_e2e.paths import is_inside_repository, repo_root

T = TypeVar("T")

DEFAULT_SESSION_DIR = (
    Path.home() / ".config" / "opencode" / "WorkspaceData" / "telegram-e2e"
)
DEFAULT_SESSION_BASENAME = "lightnight"

SESSION_REVOKED_ERROR_NAMES = frozenset({
    "AuthKeyUnregisteredError",
    "AuthKeyDuplicatedError",
    "SessionRevokedError",
    "UserDeactivatedError",
    "UserDeactivatedBanError",
})
FLOOD_WAIT_ERROR_NAMES = frozenset({
    "FloodWaitError",
    "FloodPremiumWaitError",
    "FloodTestPhoneWaitError",
})


@dataclass(frozen=True)
class UserInfo:
    """Minimal identity of the authorized MTProto account."""

    user_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    display_name: str

    def as_dict(self) -> dict[str, Any]:
        # Phone numbers and session material are deliberately omitted.
        return {
            "user_id": self.user_id,
            "username": self.username,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "display_name": self.display_name,
        }


def _import_telethon():
    """Import Telethon lazily with an actionable error."""
    try:
        import telethon  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise TelethonUnavailable(
            "Telethon is not installed in this interpreter; install "
            "tools/telegram_e2e/requirements.txt in an isolated tool venv"
        ) from exc
    return telethon


def resolve_session_path(session_path: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the Telethon SQLite session path and keep it outside repos.

    Priority: explicit argument -> ``ADMINBOT_TELEGRAM_SESSION`` -> the
    default ``~/.config/opencode/WorkspaceData/telegram-e2e/lightnight``.
    Telethon appends ``.session`` to the returned base path.

    Any checkout or git worktree of the project is refused, not only the one
    the harness runs from (the same guard protects the browser profile).
    """
    raw = session_path
    if raw is None or str(raw).strip() == "":
        raw = os.getenv("ADMINBOT_TELEGRAM_SESSION")
    if raw is None or str(raw).strip() == "":
        raw = str(DEFAULT_SESSION_DIR / DEFAULT_SESSION_BASENAME)

    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()

    if is_inside_repository(path):
        raise SafetyError(
            "refusing to store the Telegram E2E session inside a "
            "repository, checkout or git worktree"
        )
    return path


def _ensure_session_parent(path: Path) -> None:
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            parent.chmod(0o700)
        except OSError:
            pass


def load_api_credentials(
    api_id: int | str | None = None,
    api_hash: str | None = None,
) -> tuple[int, str]:
    """Read the existing Telegram API credentials without exposing them.

    ``TELEGRAM_API_ID`` / ``TELEGRAM_API_HASH`` are the project's canonical
    names.  If they are not in the process environment yet, importing
    ``config.settings`` performs the normal ``.env`` load as a side effect.
    """
    raw_id = api_id if api_id is not None else os.getenv("TELEGRAM_API_ID")
    raw_hash = api_hash if api_hash is not None else os.getenv("TELEGRAM_API_HASH")

    if not raw_id or not raw_hash:
        try:
            import config.settings  # noqa: F401  (loads .env when allowed)
        except Exception:
            pass
        raw_id = raw_id or os.getenv("TELEGRAM_API_ID")
        raw_hash = raw_hash or os.getenv("TELEGRAM_API_HASH")

    if not raw_id or not raw_hash:
        raise CredentialsMissing(
            "TELEGRAM_API_ID and TELEGRAM_API_HASH must be configured"
        )
    try:
        numeric_id = int(str(raw_id).strip())
    except (TypeError, ValueError) as exc:
        raise CredentialsMissing("TELEGRAM_API_ID must be an integer") from exc
    return numeric_id, str(raw_hash).strip()


def parse_proxy(raw: Any) -> Any:
    """Parse ``socks5://user:pass@host:port`` into Telethon's proxy dict.

    Non-URL values are passed through so callers may supply a Telethon tuple
    or dict directly.  Credentials in the URL are never logged.
    """
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        return raw
    if "://" not in raw:
        return raw
    parsed = urlsplit(raw)
    if parsed.scheme not in {"socks5", "socks4", "http"}:
        raise SafetyError("unsupported Telegram E2E proxy scheme")
    if not parsed.hostname or not parsed.port:
        raise SafetyError("Telegram E2E proxy URL needs host and port")
    result: dict[str, Any] = {
        "proxy_type": parsed.scheme,
        "addr": parsed.hostname,
        "port": parsed.port,
        "rdns": True,
    }
    if parsed.username:
        result["username"] = unquote(parsed.username)
    if parsed.password:
        result["password"] = unquote(parsed.password)
    return result


def proxy_from_env() -> Any:
    return parse_proxy(os.getenv("ADMINBOT_TELEGRAM_PROXY"))


def build_client(
    session_path: str | os.PathLike[str] | None = None,
    *,
    api_id: int | str | None = None,
    api_hash: str | None = None,
    proxy: Any = None,
    connection: Any = None,
):
    """Construct a Telethon ``TelegramClient`` without connecting."""
    telethon = _import_telethon()
    path = resolve_session_path(session_path)
    _ensure_session_parent(path)
    numeric_id, secret_hash = load_api_credentials(api_id, api_hash)
    kwargs: dict[str, Any] = {}
    resolved_proxy = proxy if proxy is not None else proxy_from_env()
    if resolved_proxy:
        kwargs["proxy"] = resolved_proxy
    if connection is not None:
        kwargs["connection"] = connection
    return telethon.TelegramClient(str(path), numeric_id, secret_hash, **kwargs)


def is_session_revoked(exc: BaseException) -> bool:
    """Detect Telethon session-revocation errors without importing Telethon."""
    for cls in type(exc).__mro__:
        if cls.__name__ in SESSION_REVOKED_ERROR_NAMES:
            return True
    return False


def is_flood_wait(exc: BaseException) -> bool:
    for cls in type(exc).__mro__:
        if cls.__name__ in FLOOD_WAIT_ERROR_NAMES:
            return True
    return False


def _flood_seconds(exc: BaseException) -> float:
    for attr in ("seconds", "retry_after"):
        value = getattr(exc, attr, None)
        if value is None:
            continue
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 0.0
    return 0.0


async def retry_flood_wait(
    operation: Callable[[], T | Awaitable[T]],
    *,
    max_retries: int = 2,
    max_wait_seconds: float = 60.0,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> T:
    """Run ``operation`` with a small, bounded FloodWait retry policy.

    ``max_retries`` is the number of retries after the first attempt.  A wait
    longer than ``max_wait_seconds`` is surfaced immediately instead of
    sleeping for an unbounded Telegram-mandated interval.
    """
    if max_retries < 0:
        raise ValueError("max_retries must be >= 0")
    attempt = 0
    while True:
        try:
            result = operation()
            if inspect.isawaitable(result):
                result = await result
            return result  # type: ignore[return-value]
        except Exception as exc:
            if is_session_revoked(exc):
                raise SessionRevoked(
                    "the Telegram E2E session is revoked or no longer authorized"
                ) from exc
            if not is_flood_wait(exc):
                raise
            seconds = _flood_seconds(exc)
            if seconds > max_wait_seconds or attempt >= max_retries:
                raise FloodWaitExceeded(
                    f"Telegram FloodWait is {seconds:.0f}s; "
                    f"retry bound is {max_retries} and "
                    f"max wait is {max_wait_seconds:.0f}s"
                ) from exc
            attempt += 1
            await sleep(seconds)


async def safe_disconnect(client: Any) -> None:
    if client is None:
        return
    try:
        await client.disconnect()
    except Exception:
        pass


async def connect_client(
    session_path: str | os.PathLike[str] | None = None,
    *,
    api_id: int | str | None = None,
    api_hash: str | None = None,
    proxy: Any = None,
    connection: Any = None,
):
    """Build, connect and verify an authorized Telethon client."""
    client = build_client(
        session_path,
        api_id=api_id,
        api_hash=api_hash,
        proxy=proxy,
        connection=connection,
    )
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise NotAuthorized(
                "the Telethon session is not authorized as a user; "
                "authorize the dedicated test account first"
            )
        return client
    except Exception as exc:
        await safe_disconnect(client)
        if isinstance(exc, (NotAuthorized, SessionRevoked)):
            raise
        if is_session_revoked(exc):
            raise SessionRevoked(
                "the Telegram E2E session is revoked or no longer authorized"
            ) from exc
        raise
    except BaseException:
        # ``asyncio.wait_for`` cancels the bounded ``auto`` probe; the
        # half-open client must still be disconnected.
        await safe_disconnect(client)
        raise


async def whoami(client: Any) -> UserInfo:
    """Return the authorized account's minimal public identity."""
    me = await retry_flood_wait(lambda: client.get_me())
    if me is None:
        raise NotAuthorized("Telegram returned no authorized user")
    user_id = getattr(me, "id", None)
    if user_id is None:
        raise NotAuthorized("Telegram returned an authorized user without an id")
    username = getattr(me, "username", None)
    first_name = getattr(me, "first_name", None)
    last_name = getattr(me, "last_name", None)
    display_name = " ".join(
        part for part in (first_name, last_name) if part
    ) or (username or str(user_id))
    return UserInfo(
        user_id=int(user_id),
        username=username,
        first_name=first_name,
        last_name=last_name,
        display_name=display_name,
    )
