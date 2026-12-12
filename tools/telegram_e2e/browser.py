"""Browser transport for the permanent Telegram E2E harness.

Three ways to reach the already-authenticated Telegram Web session:

``attach``
    Use an already-running Chrome that was started **outside** the gateway
    (the prepared ``Adminbot E2E Chrome.lnk`` shortcut or a Task Scheduler
    job), so the browser inherits the interactive user's VPN/tunnelling
    profile.  The gateway connects to a loopback-only CDP endpoint
    (``ADMINBOT_E2E_CDP``), selects the existing Telegram Web ``/a`` or ``/k``
    page and never launches a browser, opens a tab or drives a foreign origin.

``cdp``
    Attach to a running Chromium-family browser over
    ``TELEGRAM_E2E_CDP``/``--cdp`` (for example ``http://127.0.0.1:9222``).
    The existing context and its cookies/localStorage/IndexedDB are reused.
    A new context is never created (that would lose the session) and the
    user's browser is never closed.

``persistent``
    Launch a dedicated persistent profile outside the repository and outside
    temporary directories.  Cookies, localStorage and IndexedDB survive
    restarts.  The profile is never cleared, reset or deleted.

All modes keep the canonical-chat guard: every runner is constructed through
``assert_test_chat`` and verifies the open chat title before acting.

This module imports Playwright lazily; the product runtime and the ordinary
test suite must not need it.
"""
from __future__ import annotations

import asyncio
import inspect
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Sequence

from tools.telegram_e2e import browser_auth
from tools.telegram_e2e.attach import (
    BROWSER_NOT_RUNNING,
    FOREIGN_ORIGIN,
    MODE_ATTACH,
    NEXT_START_SHORTCUT,
    SHORTCUT_HINT,
    is_telegram_web_surface,
    validate_attach_cdp,
)
from tools.telegram_e2e.browser_auth import (
    AUTHENTICATED,
    LOGIN_REQUIRED,
    SECURITY_NOTICE,
    SERVER_REVOKED,
    BrowserAuthReport,
    PageState,
    classify_auth,
)
from tools.telegram_e2e.browser_identity import (
    BotIdentity,
    WebIdentity,
    compare_bot_identity,
    parse_bot_identity_payload,
    parse_identity_payload,
    require_bot_verified,
)
from tools.telegram_e2e.errors import (
    BrowserAttachError,
    BrowserAuthError,
    BrowserChatMismatch,
    BrowserLaunchConfigError,
    BrowserLoginRequired,
    BrowserSessionRevoked,
    BrowserUiError,
    BrowserUnavailable,
    CleanupRefused,
    NotAuthorized,
    SafetyError,
    ScenarioError,
    WaitTimeout,
)
from tools.telegram_e2e.paths import (
    is_inside,
    is_inside_repository,
    is_inside_temp,
)
from tools.telegram_e2e.runner import MessageRecord
from tools.telegram_e2e.safety import TEST_CHAT_ID, TEST_CHAT_TITLE, assert_test_chat
from tools.telegram_e2e.telegram_web import (
    DeleteOutcome,
    TelegramWebPage,
    is_canonical_chat_url,
    parse_dom_messages,
    variant_from_url,
)

PROFILE_ENV = "TELEGRAM_E2E_BROWSER_PROFILE"
CDP_ENV = "TELEGRAM_E2E_CDP"
HEADLESS_ENV = "TELEGRAM_E2E_BROWSER_HEADLESS"
E2E_HOME_ENV = "ADMINBOT_E2E_HOME"


def adminbot_e2e_home() -> Path:
    """Canonical durable root outside repos, worktrees, Temp and the owner's
    personal browser profile: ``%LOCALAPPDATA%\\AdminbotE2E`` on Windows and
    ``$XDG_DATA_HOME/AdminbotE2E`` on POSIX.
    """
    explicit = os.getenv(E2E_HOME_ENV, "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = os.getenv("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return (root / "AdminbotE2E").resolve()


E2E_HOME = adminbot_e2e_home()
PROFILE_SUBDIR = "profile"
CONFIG_SUBDIR = "config"
LOGS_SUBDIR = "logs"
TEMP_SUBDIR = "tmp"
STATE_SUBDIR = "state"
DEFAULT_BROWSER_PROFILE_DIR = E2E_HOME / PROFILE_SUBDIR
DEFAULT_SCREENSHOT_DIR = E2E_HOME / TEMP_SUBDIR / "screenshots"
DEFAULT_UPLOADS_DIR = E2E_HOME / TEMP_SUBDIR / "uploads"
DEFAULT_RUNNER_LOCK = E2E_HOME / STATE_SUBDIR / "runner.lock"

MODE_CDP = "cdp"
MODE_PERSISTENT = "persistent"
# ``MODE_ATTACH`` is imported from :mod:`tools.telegram_e2e.attach`: it is also
# CDP, but stricter.  The page must already be a Telegram Web tab, a new
# tab/context is never created, and a missing browser is a typed
# ``browser_not_running`` instead of a fallback launch.

CHANNEL_ENV = "ADMINBOT_E2E_BROWSER_CHANNEL"
EXECUTABLE_ENV = "ADMINBOT_E2E_BROWSER_EXECUTABLE"
CHANNEL_BUNDLED = "none"
BROWSER_CHANNELS: tuple[str, ...] = (CHANNEL_BUNDLED, "chrome", "msedge")


@dataclass(frozen=True)
class BrowserLaunch:
    """Which browser binary the persistent profile is launched with.

    ``channel`` is Playwright's ``channel`` (``chrome``/``msedge`` install a
    system browser independent of ``ms-playwright/chromium-XXXX``);
    ``executable`` is an explicit absolute binary path.  Both ``None`` keeps
    the bundled Playwright Chromium, exactly as before this option existed.
    The durable profile is a user-data directory and is independent of the
    binary, so switching the channel never invalidates the session.
    """

    channel: str | None = None
    executable: Path | None = None

    @property
    def channel_label(self) -> str:
        return self.channel or CHANNEL_BUNDLED

    def as_dict(self) -> dict[str, Any]:
        # A binary path carries no credentials; it is reported so the live
        # runner state is observable.  Other paths stay out of status output.
        return {
            "channel": self.channel_label,
            "executable": str(self.executable) if self.executable else None,
        }

    def launch_kwargs(self) -> dict[str, Any]:
        """Playwright keyword arguments; empty means the bundled build."""
        kwargs: dict[str, Any] = {}
        if self.channel:
            kwargs["channel"] = self.channel
        if self.executable is not None:
            kwargs["executable_path"] = str(self.executable)
        return kwargs


def validate_launch(launch: BrowserLaunch) -> BrowserLaunch:
    """Reject an unusable channel/executable before any browser is started."""
    channel = launch.channel
    if channel is not None:
        channel = str(channel).strip().lower()
        if channel == CHANNEL_BUNDLED:
            channel = None
        elif channel not in BROWSER_CHANNELS:
            raise BrowserLaunchConfigError(
                "ADMINBOT_E2E_BROWSER_CHANNEL must be one of "
                f"{', '.join(BROWSER_CHANNELS)}",
                reason="unknown_channel",
            )
    executable = launch.executable
    if executable is not None:
        path = Path(executable).expanduser()
        if not path.is_absolute():
            raise BrowserLaunchConfigError(
                "ADMINBOT_E2E_BROWSER_EXECUTABLE must be an absolute path to "
                "a browser binary",
                reason="executable_not_absolute",
            )
        if not path.is_file():
            raise BrowserLaunchConfigError(
                "ADMINBOT_E2E_BROWSER_EXECUTABLE does not point to an "
                "existing file",
                reason="executable_missing",
            )
        executable = path.resolve()
    return BrowserLaunch(channel=channel, executable=executable)


def resolve_launch_options(
    channel: str | None = None,
    executable: str | os.PathLike[str] | None = None,
) -> BrowserLaunch:
    """Resolve ``ADMINBOT_E2E_BROWSER_CHANNEL``/``..._EXECUTABLE`` (or the
    explicit arguments) into a validated launch description."""
    raw_channel = channel if channel is not None else os.getenv(CHANNEL_ENV)
    raw_executable = (
        executable if executable is not None else os.getenv(EXECUTABLE_ENV)
    )
    channel_text = str(raw_channel).strip() if raw_channel is not None else ""
    executable_text = (
        str(raw_executable).strip() if raw_executable is not None else ""
    )
    if (
        not channel_text
        and not executable_text
        and os.name == "posix"
    ):
        # The Docker/CI host ships the distro Chromium; using it keeps the
        # primary contour on the same browser binary as the live viewer and
        # avoids depending on Playwright's separately downloaded build.
        for candidate in (
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/google-chrome",
        ):
            if Path(candidate).is_file():
                executable_text = candidate
                break
    return validate_launch(
        BrowserLaunch(
            channel=channel_text or None,
            executable=Path(executable_text) if executable_text else None,
        )
    )


@dataclass(frozen=True)
class BrowserTarget:
    """Where the browser session comes from (never carries secret values)."""

    mode: str
    cdp_url: str | None = None
    profile_dir: Path | None = None
    launch: BrowserLaunch = field(default_factory=BrowserLaunch)

    def as_dict(self) -> dict[str, Any]:
        # Paths and CDP endpoints are deliberately omitted: they can contain
        # account-specific or token-bearing data.  The browser binary is
        # reported because it is not a secret and the live state matters.
        report = {
            "mode": self.mode,
            "profile_persistence": profile_persistence(self.profile_dir)
            if self.profile_dir is not None else "unknown",
        }
        report.update(self.launch.as_dict())
        return report


def _is_inside(path: Path, root: Path) -> bool:
    """Backward-compatible alias for the shared path guard."""
    return is_inside(path, root)


def resolve_browser_profile_dir(
    explicit: str | os.PathLike[str] | None = None,
) -> Path:
    """Resolve the dedicated persistent profile directory.

    Priority: explicit argument -> ``TELEGRAM_E2E_BROWSER_PROFILE`` -> the
    default under the workflow workspace.  Paths inside the repository, any
    checkout/worktree of it, or a temporary directory are refused, because a
    throw-away profile silently loses the authenticated session on the next
    run.
    """
    raw = explicit
    if raw is None or str(raw).strip() == "":
        raw = os.getenv(PROFILE_ENV)
    if raw is None or str(raw).strip() == "":
        raw = str(DEFAULT_BROWSER_PROFILE_DIR)

    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()

    if is_inside_repository(path):
        raise SafetyError(
            "refusing to keep the Telegram E2E browser profile inside a "
            "repository, checkout or git worktree"
        )
    if is_inside_temp(path):
        raise SafetyError(
            "refusing to keep the Telegram E2E browser profile in a "
            "temporary directory"
        )
    if not is_inside(path, adminbot_e2e_home()):
        raise SafetyError(
            "the Telegram E2E browser profile must stay under the canonical "
            "ADMINBOT_E2E_HOME root (default %LOCALAPPDATA%\\AdminbotE2E)"
        )
    if path.exists() and not path.is_dir():
        raise SafetyError(
            "the Telegram E2E browser profile path exists and is not a "
            "directory"
        )
    return path


def profile_persistence(profile_dir: Path | None) -> str:
    """Classify a profile directory without reading any stored values."""
    if profile_dir is None:
        return browser_auth.PROFILE_UNKNOWN
    try:
        if not profile_dir.exists():
            return browser_auth.FRESH_CONTEXT
        if not profile_dir.is_dir():
            return browser_auth.PROFILE_UNKNOWN
        next(profile_dir.iterdir())
    except StopIteration:
        return browser_auth.FRESH_CONTEXT
    except OSError:
        return browser_auth.PROFILE_UNKNOWN
    return browser_auth.PERSISTED_PROFILE


def _validate_cdp_url(value: str) -> str:
    text = str(value).strip()
    if "://" not in text:
        raise ValueError(
            "TELEGRAM_E2E_CDP must be a URL such as http://127.0.0.1:9222"
        )
    scheme = text.split("://", 1)[0].lower()
    if scheme not in {"http", "https", "ws", "wss"}:
        raise ValueError("CDP endpoint scheme must be http(s) or ws(s)")
    from urllib.parse import urlsplit

    parts = urlsplit(text)
    if not parts.hostname:
        raise ValueError("CDP endpoint URL needs a host")
    return text


def resolve_browser_target(
    cdp: str | None = None,
    profile: str | os.PathLike[str] | None = None,
    channel: str | None = None,
    executable: str | os.PathLike[str] | None = None,
) -> BrowserTarget:
    """Choose CDP attachment or the dedicated persistent profile."""
    raw_cdp = cdp if cdp is not None else os.getenv(CDP_ENV)
    raw_cdp = str(raw_cdp).strip() if raw_cdp is not None else ""
    if raw_cdp:
        if profile is not None:
            raise ValueError(
                "CDP attachment reuses the running browser's own profile; "
                "do not pass a separate --browser-profile"
            )
        return BrowserTarget(mode=MODE_CDP, cdp_url=_validate_cdp_url(raw_cdp))
    return BrowserTarget(
        mode=MODE_PERSISTENT,
        profile_dir=resolve_browser_profile_dir(profile),
        launch=resolve_launch_options(channel, executable),
    )


def _headless_default() -> bool:
    """Explicit override wins; otherwise use a real display when one exists.

    The Docker/CI host has no X server.  A headful launch there fails before
    the durable profile is usable, so the default is headless on POSIX without
    ``DISPLAY``.  A local desktop or the live viewer can still force a display
    or an explicit headful run.
    """
    raw = os.getenv(HEADLESS_ENV)
    if raw is None or raw.strip() == "":
        if os.name == "posix" and not os.getenv("DISPLAY"):
            return True
        return False
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def clear_stale_profile_lock(profile: Path) -> None:
    """Remove a Chromium SingletonLock left by a dead process only.

    A Docker restart/container recreation can leave the symlink pointing at a
    PID from the old container.  The profile data is preserved; removing a
    stale *runtime* lock lets one live Chromium start.  A lock owned by a live
    process is never touched.
    """
    lock = profile / "SingletonLock"
    try:
        target = os.readlink(lock)
    except OSError:
        return
    try:
        pid = int(str(target).rsplit("-", 1)[-1])
    except (TypeError, ValueError):
        return
    try:
        os.kill(pid, 0)
        return
    except OSError:
        pass
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        try:
            (profile / name).unlink()
        except OSError:
            pass


def _import_playwright() -> Any:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise BrowserUnavailable(
            "Playwright is not installed in this interpreter; install "
            "tools/telegram_e2e/requirements.txt in the isolated tool venv"
        ) from exc
    return async_playwright


class BrowserSession:
    """Owns a Playwright connection and the Telegram Web page adapter.

    ``close()`` never closes a browser attached over CDP; it only disconnects.
    A persistent context launched by us is closed (the profile stays on disk
    and keeps its cookies/localStorage/IndexedDB).
    """

    def __init__(
        self,
        target: BrowserTarget,
        *,
        timeout_ms: int = 15000,
        headless: bool | None = None,
        playwright_factory: Callable[[], Any] | None = None,
    ):
        if target.mode in {MODE_CDP, MODE_ATTACH} and not target.cdp_url:
            raise ValueError("CDP target requires an endpoint URL")
        if target.mode == MODE_PERSISTENT and target.profile_dir is None:
            raise ValueError("persistent target requires a profile directory")
        if target.mode == MODE_ATTACH:
            # Defence in depth: the gateway validates this at startup too, so a
            # hand-built target cannot point CDP at a non-loopback host.
            validate_attach_cdp(target.cdp_url)
        self.target = target
        # Validated before Playwright starts: an unknown channel/missing
        # executable is a typed startup error, never a silent fallback.
        self.launch = validate_launch(target.launch)
        self.timeout_ms = int(timeout_ms)
        # An unreachable attach endpoint must fail fast, not sit in a long
        # Playwright connect timeout.
        self.connect_timeout_ms = min(self.timeout_ms, 5000)
        self.headless = _headless_default() if headless is None else bool(headless)
        self._factory = playwright_factory
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._owned_context = False
        self._owned_page = False
        self._console_lines: list[str] = []
        # Captured before the launch: launching writes browser files, so a
        # post-launch directory read would always look "persisted" and could
        # never report a genuinely new context.
        self.persistence = (
            profile_persistence(target.profile_dir)
            if target.mode == MODE_PERSISTENT
            else browser_auth.PROFILE_UNKNOWN
        )
        self.adapter: TelegramWebPage | None = None
        self.tab_count = 0
        self.tab_conflict = False

    async def __aenter__(self) -> "BrowserSession":
        await self.open()
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self.close()

    async def open(self) -> TelegramWebPage:
        factory = self._factory or _import_playwright()
        try:
            self._playwright = await factory().start()
        except Exception as exc:
            raise BrowserUnavailable(
                "Playwright could not start "
                f"({type(exc).__name__}); install tools/telegram_e2e/"
                "requirements.txt in the isolated tool venv"
            ) from exc
        try:
            if self.target.mode in {MODE_CDP, MODE_ATTACH}:
                await self._attach_cdp()
            else:
                await self._launch_persistent()
        except BrowserAttachError:
            await self.close()
            raise
        except BrowserUnavailable:
            await self.close()
            raise
        except Exception as exc:
            await self.close()
            raise BrowserUnavailable(
                "the browser could not be opened "
                f"({type(exc).__name__}); check the CDP endpoint or the "
                "dedicated profile"
            ) from exc

        if self.target.mode == MODE_PERSISTENT:
            # We own this profile: deduplicate only when a canonical chat tab
            # proves which tab is the working one.  Attach mode never closes
            # the owner's tabs; it only reports the conflict.
            await self.reconcile_telegram_tabs()
        else:
            self.tab_count = len(self.telegram_pages())
            self.tab_conflict = self.tab_count > 1

        self.adapter = self._build_adapter(self._page)
        return self.adapter

    def _build_adapter(self, page: Any) -> TelegramWebPage:
        page.on("console", self._record_console)
        page.on("pageerror", self._record_page_error)
        return TelegramWebPage(
            page,
            variant=variant_from_url(getattr(page, "url", None)),
            timeout_ms=self.timeout_ms,
            console_lines=self._console_lines,
            profile_persistence=self.persistence,
        )

    async def refresh_telegram_tabs(self) -> None:
        """Reconcile the live Telegram tab set on every probe, not only open.

        A tab may be opened or closed after the session was created (the
        owner closed the working tab, Telegram opened a parallel login, a
        crash left two tabs).  ``launch``-mode profiles are deduplicated;
        attached owner tabs are only counted, never closed.  When the
        surviving page is not the page bound to the current adapter, the
        adapter is rebuilt so later operations act on the real tab.
        """
        if self.target.mode == MODE_PERSISTENT:
            await self.reconcile_telegram_tabs()
        else:
            pages = self.telegram_pages()
            self.tab_count = len(pages)
            self.tab_conflict = self.tab_count > 1
            # A closed working tab leaves the session bound to a dead page;
            # rebind to the surviving owner tab without closing anything.
            if pages and self._page not in pages:
                self._page = pages[0]
        if (
            self.adapter is not None
            and self._page is not None
            and getattr(self.adapter, "_page", None) is not self._page
        ):
            self.adapter = self._build_adapter(self._page)

    async def _attach_cdp(self) -> None:
        assert self._playwright is not None
        strict = self.target.mode == MODE_ATTACH
        try:
            if strict:
                self._browser = await self._playwright.chromium.connect_over_cdp(
                    self.target.cdp_url,
                    timeout=self.connect_timeout_ms,
                )
            else:
                self._browser = await self._playwright.chromium.connect_over_cdp(
                    self.target.cdp_url
                )
        except Exception as exc:
            if strict:
                raise BrowserAttachError(
                    "no loopback CDP endpoint is reachable; no browser was "
                    f"launched ({SHORTCUT_HINT})",
                    reason=BROWSER_NOT_RUNNING,
                    next_action=NEXT_START_SHORTCUT,
                ) from exc
            raise

        contexts = list(self._browser.contexts)
        if strict:
            await self._select_attached_page(contexts)
            return

        if not contexts:
            raise BrowserUnavailable(
                "the CDP browser exposes no existing context; refusing to "
                "create a new context that would lose the authenticated "
                "Telegram Web session"
            )
        self._context = contexts[0]
        pages = [page for page in self._context.pages]
        telegram_pages = [
            page for page in pages
            if "web.telegram.org" in (getattr(page, "url", "") or "")
        ]
        if telegram_pages:
            self._page = telegram_pages[0]
        elif pages:
            # Reuse an existing tab instead of opening a new one in the same,
            # still authenticated context.
            self._page = pages[0]
        else:
            self._page = await self._context.new_page()
            self._owned_page = True

    async def _select_attached_page(self, contexts: list[Any]) -> None:
        """Select an existing Telegram Web tab; never open one or navigate away.

        The CDP browser belongs to the owner and is launched by the prepared
        shortcut.  A page that is not ``https://web.telegram.org/a|k`` is a
        typed refusal because the runner must not drive an unrelated tab.
        """
        pages: list[tuple[Any, Any]] = []
        for context in contexts:
            for page in list(getattr(context, "pages", []) or []):
                pages.append((context, page))
        for context, page in pages:
            if is_telegram_web_surface(getattr(page, "url", "") or ""):
                self._context = context
                self._page = page
                return
        if pages:
            raise BrowserAttachError(
                "the CDP endpoint exposes no Telegram Web tab, only a foreign "
                f"origin; refusing to drive it ({SHORTCUT_HINT})",
                reason=FOREIGN_ORIGIN,
                next_action=NEXT_START_SHORTCUT,
            )
        raise BrowserAttachError(
            "the CDP endpoint exposes no page; open Telegram Web with the "
            f"prepared shortcut and retry ({SHORTCUT_HINT})",
            reason=BROWSER_NOT_RUNNING,
            next_action=NEXT_START_SHORTCUT,
        )


    def telegram_pages(self) -> list[Any]:
        """Return the Telegram Web pages in this context (no side effects)."""
        context = self._context
        if context is None:
            return []
        return [
            page for page in list(getattr(context, "pages", []) or [])
            if "web.telegram.org" in (getattr(page, "url", "") or "")
        ]

    async def reconcile_telegram_tabs(self) -> tuple[int, int]:
        """Keep one working Telegram Web tab per profile.

        If a canonical chat tab exists, duplicate Telegram tabs are closed and
        the canonical one is reused.  If no canonical tab exists, the count is
        returned as a conflict and no tab is closed or replaced: the caller
        must report ``tab_conflict`` instead of starting a parallel login.
        Returns ``(remaining_count, closed_count)``.
        """
        pages = self.telegram_pages()
        self.tab_count = len(pages)
        if len(pages) <= 1:
            # Even with one tab, a previously bound page may have been closed
            # externally; rebind to the live survivor (never close it).
            if pages:
                self._page = pages[0]
            self.tab_conflict = False
            return len(pages), 0
        canonical = [
            page for page in pages
            if is_canonical_chat_url(getattr(page, "url", "") or "")
        ]
        if not canonical:
            self.tab_conflict = True
            # Keep the session usable for diagnostics/status: bind the first
            # live page but never close any owner tab.
            if pages and self._page not in pages:
                self._page = pages[0]
            return len(pages), 0
        keep = canonical[0]
        closed = 0
        for page in pages:
            if page is keep:
                continue
            try:
                await page.close()
                closed += 1
            except Exception:
                continue
        self._page = keep
        remaining = len(self.telegram_pages())
        self.tab_count = remaining
        self.tab_conflict = remaining > 1
        return remaining, closed

    async def _launch_persistent(self) -> None:
        assert self._playwright is not None
        profile = self.target.profile_dir
        assert profile is not None
        profile.mkdir(parents=True, exist_ok=True)
        clear_stale_profile_lock(profile)
        kwargs: dict[str, Any] = {
            "user_data_dir": str(profile),
            "headless": self.headless,
        }
        kwargs.update(self.launch.launch_kwargs())
        self._context = await self._playwright.chromium.launch_persistent_context(
            **kwargs
        )
        self._owned_context = True
        pages = list(getattr(self._context, "pages", []) or [])
        telegram_pages = [
            page for page in pages
            if "web.telegram.org" in (getattr(page, "url", "") or "")
        ]
        self._page = (
            telegram_pages[0]
            if telegram_pages
            else (pages[0] if pages else await self._context.new_page())
        )

    def _record_console(self, message: Any) -> None:
        try:
            text = str(message.text)
        except Exception:
            return
        self._console_lines.append(text[:300])
        del self._console_lines[:-50]

    def _record_page_error(self, error: Any) -> None:
        self._console_lines.append(str(error)[:300])
        del self._console_lines[:-50]

    async def close(self) -> None:
        # The user's CDP browser is never closed: only our connection stops.
        if self._owned_page and self._page is not None:
            try:
                await self._page.close()
            except Exception:
                pass
        if self._owned_context and self._context is not None:
            try:
                await self._context.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    def is_alive(self) -> bool:
        """True when the Playwright page still looks open (no side effects)."""
        page = self._page
        if page is None:
            return False
        checker = getattr(page, "is_closed", None)
        if callable(checker):
            try:
                return not bool(checker())
            except Exception:
                return True
        return True


def require_authenticated(report: BrowserAuthReport) -> None:
    """Raise a typed error when the page is not an authorized user session."""
    if report.state == AUTHENTICATED:
        return
    if report.state == SERVER_REVOKED:
        raise BrowserSessionRevoked(
            "Telegram Web reported a revoked or unregistered session "
            f"({report.reason}); re-authorize the dedicated test account"
        )
    if report.state == LOGIN_REQUIRED:
        raise BrowserLoginRequired(
            "Telegram Web needs an interactive sign-in "
            f"({report.reason}); a logged-out context is not proof of "
            "server-side revocation"
        )
    if report.state == SECURITY_NOTICE:
        raise BrowserUiError(
            "Telegram Web shows a security notice, which is not a logout "
            f"({report.reason}); dismiss it and verify the composer"
        )
    raise BrowserUiError(
        "Telegram Web page is not recognizable as a logged-in chat "
        f"({report.reason})"
    )


@dataclass(frozen=True)
class BrowserIdentity:
    transport: str
    chat_id: int
    chat_title: str | None
    ui_variant: str
    authentication: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "chat_id": self.chat_id,
            "chat_title": self.chat_title,
            "ui_variant": self.ui_variant,
            "authentication": self.authentication,
            "reason": self.reason,
        }


def _require_file(value: str | Path) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"file does not exist: {path}")
    return str(path)


class BrowserRunner:
    """Telegram Web executor with the same primitives as ``TelegramRunner``.

    Text, photo, album (2..10), reply, inline buttons, waiting, reading,
    deleting own messages and voting in real polls are supported.  Deleting is
    verified against the DOM (one stale-UI reload) and a poll vote is only
    reported when its registration is visible.  Editing messages raises
    :class:`BrowserUiError` instead of pretending success.
    """

    transport = "browser"

    def __init__(
        self,
        page: TelegramWebPage,
        chat_id: int | str | None = TEST_CHAT_ID,
        *,
        screenshot_dir: str | os.PathLike[str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        recheck_chat: bool = False,
    ):
        # Safety runs before the adapter can be touched.
        self.chat_id = assert_test_chat(chat_id)
        self.page = page
        self.clock = clock
        self.sleep = sleep
        self._screenshot_dir = (
            Path(screenshot_dir).expanduser()
            if screenshot_dir is not None
            else DEFAULT_SCREENSHOT_DIR
        )
        # A CDP-attached browser is shared with the owner: the tab can be
        # navigated after open(), so mutating actions re-verify the chat.
        self.recheck_chat = bool(recheck_chat)
        self.authentication: BrowserAuthReport | None = None
        self.chat_title: str | None = None
        self.last_screenshot: str | None = None

    async def open(self, *, timeout: float = 15.0) -> "BrowserRunner":
        return await self._guard(
            "open-chat",
            self._open_impl(timeout=timeout),
        )

    async def _open_impl(self, *, timeout: float) -> "BrowserRunner":
        await self.page.open_chat(self.chat_id)
        deadline = self.clock() + timeout
        report: BrowserAuthReport | None = None
        while True:
            state = await self.page.snapshot()
            report = classify_auth(state)
            if report.state in {AUTHENTICATED, SERVER_REVOKED, LOGIN_REQUIRED}:
                break
            if self.clock() >= deadline:
                break
            await self.sleep(0.5)
        assert report is not None
        require_authenticated(report)
        self.authentication = report
        title = (await self.page.snapshot()).chat_title
        if not title:
            title = await self._wait_for_title(self.clock() + timeout)
        if not title:
            raise BrowserChatMismatch(
                "the canonical test chat title is not visible after opening it"
            )
        # The header may append a subtitle/member count on its own line; the
        # first line is the chat title.
        visible_title = title.strip().splitlines()[0].strip()
        if visible_title != TEST_CHAT_TITLE:
            raise BrowserChatMismatch(
                "the open Telegram Web chat is not the canonical test chat"
            )
        self.chat_title = visible_title
        return self

    async def _wait_for_title(self, deadline: float) -> str | None:
        while self.clock() < deadline:
            await self.sleep(0.5)
            title = (await self.page.snapshot()).chat_title
            if title:
                return title
        return None

    async def _preflight(self) -> None:
        """Re-verify auth and the canonical chat before a mutating action."""
        if not self.recheck_chat:
            return
        state = await self.page.snapshot()
        report = classify_auth(state)
        require_authenticated(report)
        title = (state.chat_title or "").strip().splitlines()
        if not title or title[0].strip() != TEST_CHAT_TITLE:
            raise BrowserChatMismatch(
                "the open chat changed after open(); refusing to act on a "
                "non-canonical chat"
            )

    async def whoami(self) -> BrowserIdentity:
        if self.authentication is None:
            raise NotAuthorized("browser transport is not opened")
        return BrowserIdentity(
            transport=self.transport,
            chat_id=self.chat_id,
            chat_title=self.chat_title,
            ui_variant=self.authentication.ui_variant,
            authentication=self.authentication.state,
            reason=self.authentication.reason,
        )

    async def read_identity(self) -> WebIdentity:
        """Read the signed-in account identity from the page's own state."""
        method = getattr(self.page, "read_identity", None)
        if method is None:
            return WebIdentity(None, None, "none")
        try:
            payload = await method()
        except Exception:
            return WebIdentity(None, None, "none")
        return parse_identity_payload(payload)

    async def read_bot_identity(self) -> BotIdentity:
        """Read the canonical bot's own persisted identity, if present."""
        method = getattr(self.page, "read_bot_identity", None)
        if method is None:
            return BotIdentity(None, None, "none")
        try:
            payload = await method()
        except Exception:
            return BotIdentity(None, None, "none")
        return parse_bot_identity_payload(payload)

    async def require_bot_identity(self) -> BotIdentity:
        """Refuse a bot-targeting action unless the numeric bot id matches."""
        identity = await self.read_bot_identity()
        verdict = compare_bot_identity(identity)
        require_bot_verified(verdict)
        return identity

    async def read_bot_identity(self) -> BotIdentity:
        """Read the target bot's numeric id from Telegram Web's own state."""
        method = getattr(self.page, "read_bot_identity", None)
        if method is None:
            return BotIdentity(None, None, "none")
        try:
            payload = await method()
        except Exception:
            return BotIdentity(None, None, "none")
        return parse_bot_identity_payload(payload)

    async def require_bot_identity(self) -> BotIdentity:
        """Verify the canonical bot by numeric id before a bot-target action."""
        identity = await self.read_bot_identity()
        require_bot_verified(compare_bot_identity(identity))
        return identity

    async def capture_failure_screenshot(self, label: str) -> str | None:
        """Best-effort screenshot outside the repository; never raises.

        A login/QR page can itself be a credential, so screenshots are only
        taken for an already-authenticated session.
        """
        authentication = self.authentication
        if authentication is None or authentication.state != AUTHENTICATED:
            # Attach mode opens the chat through the adapter and never calls
            # ``runner.open()``, so the cached report can be absent even though
            # the page is a healthy signed-in chat.  Re-check the page rather
            # than refusing the diagnostic screenshot.
            try:
                authentication = classify_auth(await self.page.snapshot())
            except Exception:
                return None
            if authentication.state != AUTHENTICATED:
                return None
            self.authentication = authentication
        try:
            directory = self._screenshot_dir
            if is_inside_repository(directory):
                return None
            directory.mkdir(parents=True, exist_ok=True)
            safe_label = "".join(
                char if char.isalnum() or char in {"-", "_"} else "-"
                for char in label
            )[:60] or "failure"
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            path = directory / f"{stamp}-{safe_label}.png"
            await self.page.screenshot(path)
            try:
                written = path.is_file() and path.stat().st_size > 0
            except OSError:
                written = False
            if not written:
                # A path alone is not proof; do not report a screenshot that
                # does not exist on disk.
                self.last_screenshot = None
                return None
            self.last_screenshot = str(path)
            return self.last_screenshot
        except Exception:
            return None

    def _record(self, item: dict[str, Any]) -> MessageRecord:
        media = item.get("media")
        media_kind = "photo" if media == "photo" else (
            "media" if media == "media" else (
                "text" if item.get("text") else "none"
            )
        )
        return MessageRecord(
            message_id=int(item["id"]),
            date=None,
            media_kind=media_kind,
            text=item.get("text") or None,
            sender_id=(
                item.get("senderId")
                if isinstance(item.get("senderId"), int)
                and not isinstance(item.get("senderId"), bool)
                and item.get("senderId") > 0
                else None
            ),
            chat_id=self.chat_id,
            raw={
                "out": bool(item.get("own")),
                "buttons": int(item.get("buttons") or 0),
                "replyTo": item.get("replyTo"),
            },
        )

    async def get_messages(
        self,
        *,
        limit: int | None = 50,
        ids: int | list[int] | None = None,
        search: str | None = None,
    ) -> list[MessageRecord]:
        raw = await self.page.get_dom_messages(limit if limit is not None else 0)
        records = [self._record(item) for item in parse_dom_messages(raw)]
        if ids is not None:
            wanted = {ids} if isinstance(ids, int) else set(ids)
            records = [r for r in records if r.message_id in wanted]
        if search is not None:
            needle = search.casefold()
            records = [
                r for r in records
                if needle in (r.text or "").casefold()
            ]
        return records

    async def get_message(self, message_id: int) -> MessageRecord | None:
        records = await self.get_messages(ids=message_id, limit=0)
        for record in records:
            if record.message_id == message_id:
                return record
        return records[0] if records else None

    @staticmethod
    def _is_own(record: MessageRecord) -> bool:
        raw = record.raw if isinstance(record.raw, dict) else {}
        return bool(raw.get("out"))

    @staticmethod
    def _max_id(records: Sequence[MessageRecord]) -> int:
        return max((r.message_id or 0) for r in records) if records else 0

    async def _await_new_out(
        self,
        baseline: int,
        *,
        text: str | None = None,
        timeout: float = 15.0,
        prefer: str = "latest",
        settle_reads: int = 2,
    ) -> MessageRecord:
        """Return the new outgoing message that belongs to this send.

        Telegram Web first paints an optimistic bubble and can update its id a
        moment later, so the first visible candidate is not trustworthy.  The
        candidate id set must stay unchanged for ``settle_reads`` consecutive
        polls; only then is the newest (or, for an album, the earliest) id
        returned.  Reading the first frame used to return an id one below the
        actual message.
        """
        if prefer not in {"latest", "earliest"}:
            raise ValueError("prefer must be 'latest' or 'earliest'")
        deadline = self.clock() + timeout
        needle = text.casefold() if text else None
        last_signature: tuple[int, ...] | None = None
        stable_reads = 0
        required = max(1, int(settle_reads))
        while True:
            records = await self.get_messages(limit=50)
            candidates = [
                record for record in records
                if (record.message_id or 0) > baseline
                and self._is_own(record)
                and (
                    needle is None
                    or needle in (record.text or "").casefold()
                )
            ]
            if candidates:
                signature = tuple(
                    sorted(record.message_id for record in candidates)
                )
                if signature == last_signature:
                    stable_reads += 1
                else:
                    last_signature = signature
                    stable_reads = 1
                if stable_reads >= required:
                    candidates.sort(key=lambda record: record.message_id or 0)
                    return candidates[0] if prefer == "earliest" else candidates[-1]
            else:
                last_signature = None
                stable_reads = 0
            if self.clock() >= deadline:
                raise BrowserUiError(
                    "Telegram Web did not show the sent message; the send may "
                    "have failed or the chat is still loading"
                )
            await self.sleep(0.25)

    async def _guard(self, label: str, operation: Awaitable[Any]) -> Any:
        try:
            return await operation
        except (BrowserUiError, BrowserAuthError, BrowserChatMismatch):
            await self.capture_failure_screenshot(label)
            raise

    async def send_text(
        self,
        text: str,
        *,
        reply_to: int | None = None,
        parse_mode: str | None = None,
        link_preview: bool | None = None,
    ) -> MessageRecord:
        if not isinstance(text, str) or not text:
            raise ValueError("text must be a non-empty string")
        if parse_mode is not None:
            raise ValueError(
                "parse_mode is not supported by the browser transport"
            )
        if link_preview is not None:
            raise ValueError(
                "link_preview is not supported by the browser transport"
            )
        return await self._guard(
            "send-text",
            self._send_text_impl(text, reply_to=reply_to),
        )

    async def _send_text_impl(
        self, text: str, *, reply_to: int | None
    ) -> MessageRecord:
        await self._preflight()
        baseline = self._max_id(await self.get_messages(limit=50))
        if reply_to is not None:
            await self.page.start_reply(reply_to)
        await self.page.send_text(text)
        return await self._await_new_out(baseline, text=text)

    async def send_photo(
        self,
        photo: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> MessageRecord:
        return await self._guard(
            "send-photo",
            self._send_files_impl([photo], caption=caption, reply_to=reply_to),
        )

    async def _send_files_impl(
        self,
        files: Sequence[str | Path],
        *,
        caption: str | None,
        reply_to: int | None,
    ) -> MessageRecord:
        paths = [_require_file(path) for path in files]
        await self._preflight()
        baseline = self._max_id(await self.get_messages(limit=50))
        if reply_to is not None:
            await self.page.start_reply(reply_to)
        await self.page.send_files(paths, caption=caption)
        # An album is returned as the contiguous group starting at its first
        # item; a single photo is correlated with the newest own message.
        return await self._await_new_out(
            baseline, prefer="earliest" if len(paths) > 1 else "latest"
        )

    async def send_album(
        self,
        files: list[str | Path] | tuple[str | Path, ...],
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> list[MessageRecord]:
        if not isinstance(files, (list, tuple)):
            raise ValueError("album files must be a list")
        if not 2 <= len(files) <= 10:
            raise ValueError("a Telegram album needs 2..10 files")
        first = await self._guard(
            "send-album",
            self._send_files_impl(files, caption=caption, reply_to=reply_to),
        )
        # Return the contiguous own group that starts at the first new message
        # instead of every later message (a fast bot reply must not be counted
        # as an album item).  Album items can render one by one, so wait until
        # the group reaches the expected size (bounded) rather than returning a
        # partial album after the first frame.
        expected = len(files)
        deadline = self.clock() + 10.0
        group: list[MessageRecord] = []
        while True:
            records = await self.get_messages(limit=50)
            group = []
            for record in sorted(
                records, key=lambda item: item.message_id or 0
            ):
                if (record.message_id or 0) < (first.message_id or 0):
                    continue
                if not self._is_own(record):
                    break
                group.append(record)
            if len(group) >= expected or self.clock() >= deadline:
                break
            await self.sleep(0.25)
        return group or [first]

    async def send_video(self, *args: Any, **kwargs: Any) -> MessageRecord:
        raise BrowserUiError(
            "video uploads are not implemented for the browser transport; "
            "use the telethon transport"
        )

    async def send_document(self, *args: Any, **kwargs: Any) -> MessageRecord:
        raise BrowserUiError(
            "document uploads are not implemented for the browser transport; "
            "use the telethon transport"
        )

    async def send_voice(self, *args: Any, **kwargs: Any) -> MessageRecord:
        raise BrowserUiError(
            "voice uploads are not implemented for the browser transport; "
            "use the telethon transport"
        )

    async def reply_to(
        self,
        message_id: int,
        *,
        text: str | None = None,
        photo: str | Path | None = None,
        video: str | Path | None = None,
        document: str | Path | None = None,
        voice: str | Path | None = None,
        file: str | Path | None = None,
        caption: str | None = None,
        parse_mode: str | None = None,
        link_preview: bool | None = None,
    ) -> MessageRecord:
        if int(message_id) <= 0:
            raise ValueError("message id must be positive")
        media = [
            ("photo", photo),
            ("video", video),
            ("document", document),
            ("voice", voice),
            ("file", file),
        ]
        provided = [(kind, value) for kind, value in media if value is not None]
        if len(provided) > 1:
            raise ValueError("reply_to accepts at most one media payload")
        if provided:
            kind, value = provided[0]
            if kind != "photo":
                raise BrowserUiError(
                    f"the browser transport does not send {kind} replies"
                )
            if text is not None and caption is not None:
                raise ValueError("use text or caption, not both, for media replies")
            return await self.send_photo(
                value,
                caption=caption if caption is not None else text,
                reply_to=message_id,
            )
        if text is None:
            raise ValueError("reply_to needs text or a media payload")
        return await self.send_text(
            text,
            reply_to=message_id,
            parse_mode=parse_mode,
            link_preview=link_preview,
        )

    async def edit_message(self, *args: Any, **kwargs: Any) -> MessageRecord:
        raise BrowserUiError(
            "editing messages is not implemented for the browser transport; "
            "use the telethon transport"
        )

    async def vote_poll(
        self,
        message_id: int,
        options: list[int] | tuple[int, ...],
    ) -> dict[str, Any]:
        """Vote in a real poll message and report verified registration."""
        if isinstance(options, bool) or not isinstance(options, (list, tuple)):
            raise ScenarioError("poll options must be a list")
        indexes = [int(value) for value in options]
        if not 1 <= len(indexes) <= 10:
            raise ScenarioError("poll needs 1..10 option indexes")
        if any(value < 0 or value > 100 for value in indexes):
            raise ScenarioError("poll option index is out of range")
        if len(set(indexes)) != len(indexes):
            raise ScenarioError("poll option indexes must be unique")
        record = await self.get_message(message_id)
        if record is None:
            raise ScenarioError("message not found for poll voting")
        method = getattr(self.page, "vote_poll", None)
        if method is None:
            raise BrowserUiError(
                "poll voting is not supported by this browser adapter"
            )
        await self._preflight()
        outcome = await self._guard(
            "vote", method(int(message_id), list(indexes))
        )
        if not hasattr(outcome, "as_dict"):
            raise BrowserUiError(
                "the browser adapter returned no verified poll outcome; "
                "not claiming a vote"
            )
        result = outcome.as_dict()
        result["message_id"] = int(message_id)
        result["voted"] = bool(result.get("verified")) and not bool(
            result.get("retracted")
        )
        result["changed"] = bool(result.get("changed"))
        if not result["voted"]:
            raise BrowserUiError(
                "the poll vote was submitted but no registration is visible "
                f"(evidence={result.get('evidence')}); not claiming a vote"
            )
        return result

    async def retract_vote(self, message_id: int) -> dict[str, Any]:
        """Remove the account's vote in a real poll and report verification."""
        if int(message_id) <= 0:
            raise ValueError("message id must be positive")
        record = await self.get_message(message_id)
        if record is None:
            raise ScenarioError("message not found for poll retraction")
        method = getattr(self.page, "retract_vote", None)
        if method is None:
            raise BrowserUiError(
                "poll retraction is not supported by this browser adapter"
            )
        await self._preflight()
        outcome = await self._guard(
            "retract", method(int(message_id))
        )
        if not hasattr(outcome, "as_dict"):
            raise BrowserUiError(
                "the browser adapter returned no verified poll outcome; "
                "not claiming a retraction"
            )
        result = outcome.as_dict()
        result["message_id"] = int(message_id)
        result["retracted"] = bool(result.get("retracted"))
        if not result.get("verified"):
            raise BrowserUiError(
                "the poll retraction was requested but no change is visible "
                f"(evidence={result.get('evidence')}); not claiming a retraction"
            )
        if not result["retracted"] and result.get("evidence") != "no_vote":
            raise BrowserUiError(
                "the browser adapter did not confirm a vote removal; "
                "not claiming a retraction"
            )
        return result

    async def click_inline_button(
        self,
        message_id: int,
        button_index: int = 0,
        button_text: str | None = None,
    ) -> dict[str, Any]:
        if isinstance(button_index, bool) or not isinstance(button_index, int):
            raise ScenarioError("button index must be a non-negative integer")
        if button_index < 0:
            raise ScenarioError("button index must be a non-negative integer")
        if button_text is not None:
            if not isinstance(button_text, str) or not button_text.strip():
                raise ScenarioError("button text must be a non-empty string")
            if len(button_text) > 256:
                raise ScenarioError("button text is too long")
        record = await self.get_message(message_id)
        if record is None:
            raise ScenarioError("message not found for inline button click")
        raw = record.raw if isinstance(record.raw, dict) else {}
        total = int(raw.get("buttons") or 0)
        if total == 0:
            raise ScenarioError("message has no enabled inline controls")
        if button_text is None and button_index >= total:
            raise ScenarioError(
                f"button index {button_index} is out of range: message has "
                f"{total} button(s)"
            )
        await self._preflight()
        if button_text is not None:
            method = getattr(self.page, "click_inline_button_by_text", None)
            if method is None:
                raise BrowserUiError(
                    "clicking an inline button by text is not supported by "
                    "this adapter"
                )
            await self._guard(
                "click-inline",
                method(int(message_id), button_text.strip()),
            )
            return {
                "message_id": int(message_id),
                "button_text": button_text.strip(),
                "clicked": True,
            }
        await self._guard(
            "click-inline",
            self.page.click_inline_button(int(message_id), button_index),
        )
        return {
            "message_id": int(message_id),
            "button_index": button_index,
            "clicked": True,
        }

    async def wait_for_message(
        self,
        *,
        predicate: Callable[[MessageRecord], bool | Awaitable[bool]] | None = None,
        query: str | None = None,
        timeout: float = 30.0,
        poll_interval: float = 1.0,
        limit: int = 50,
        since_id: int | None = None,
        from_self: bool | None = None,
    ) -> MessageRecord:
        if timeout < 0:
            raise ValueError("timeout must be >= 0")
        if poll_interval <= 0:
            raise ValueError("poll_interval must be > 0")
        deadline = self.clock() + timeout
        while True:
            records = await self.get_messages(limit=limit)
            for record in reversed(records):
                if since_id is not None and (record.message_id or 0) <= since_id:
                    continue
                if from_self is not None and self._is_own(record) != from_self:
                    continue
                if query is not None:
                    if query.casefold() not in (record.text or "").casefold():
                        continue
                if predicate is not None:
                    matched = predicate(record)
                    if inspect.isawaitable(matched):
                        matched = await matched
                    if not matched:
                        continue
                return record
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise WaitTimeout(f"no matching message within {timeout:.1f}s")
            await self.sleep(min(poll_interval, remaining))

    async def delete_own_messages(
        self,
        message_ids: list[int] | tuple[int, ...],
        *,
        revoke: bool = True,
        full_wipe: bool = False,
    ) -> DeleteOutcome:
        """Delete own messages through the Telegram Web context menu.

        ``revoke`` is accepted for interface parity with Telethon.  Telegram
        Web decides "for everyone"/"for me" in its own confirmation dialog, so
        the flag cannot be enforced from here; deletion is always limited to
        outgoing bubbles.  The returned outcome is verified against the live
        DOM (with one reload if the UI is stale); nothing is reported deleted
        while its bubble is still present.

        Product interactions are preserved by default.  A normal run must not
        delete the natural test request, the bot answer, a photo, attachment,
        poll, vote or execution result.  ``full_wipe`` is only for the
        dedicated command issued under a separate owner instruction; it still
        refuses messages sent by anyone else.
        """
        ids = [int(message_id) for message_id in message_ids]
        if not ids:
            return DeleteOutcome()
        await self._preflight()
        by_id = await self._resolve_own_records(ids)
        foreign = [
            message_id for message_id in ids
            if message_id in by_id and not self._is_own(by_id[message_id])
        ]
        if foreign:
            raise ScenarioError(
                "refusing to delete messages not sent by the test account"
            )
        to_delete = [message_id for message_id in ids if message_id in by_id]
        missing = [message_id for message_id in ids if message_id not in by_id]
        if not to_delete:
            # Nothing was in the loaded window; this is the honest outcome, not
            # a successful deletion.
            return DeleteOutcome(unknown=missing)
        if not full_wipe:
            raise CleanupRefused(
                "cleanup preserves product messages; deleting test requests, "
                "answers, photos, attachments, polls or results needs an "
                "explicit full-wipe issued under a separate owner instruction"
            )
        outcome = await self._guard(
            "delete", self.page.delete_messages(to_delete)
        )
        if missing:
            # Never silently drop a requested id: a message list that is still
            # rendering, or one that is already gone, is reported as unknown.
            outcome.unknown = list(dict.fromkeys(
                list(outcome.unknown) + missing
            ))
        return outcome

    async def _resolve_own_records(
        self, ids: Sequence[int], *, timeout: float = 5.0
    ) -> dict[int, MessageRecord]:
        """Read requested ids, retrying briefly while the list renders.

        Right after recovering from the chat list the center pane can be open
        before its message list has rendered; a single read then misses an
        explicitly requested id.  A short bounded re-read keeps cleanup from
        silently skipping it.
        """
        wanted = [int(value) for value in ids]
        deadline = self.clock() + max(0.0, timeout)
        while True:
            records = await self.get_messages(ids=wanted, limit=0)
            by_id = {
                record.message_id: record
                for record in records
                if record.message_id is not None
            }
            if all(value in by_id for value in wanted):
                return by_id
            if self.clock() >= deadline:
                return by_id
            await self.sleep(0.2)

    async def own_message_ids(self, limit: int = 20) -> list[int]:
        """Resolve the ids of own messages currently in the loaded window."""
        if limit <= 0:
            raise ValueError("limit must be > 0")
        records = await self.get_messages(limit=limit)
        return [
            record.message_id
            for record in records
            if record.message_id is not None and self._is_own(record)
        ]

    async def delete_last_own(
        self, limit: int = 20, *, full_wipe: bool = False
    ) -> DeleteOutcome:
        ids = await self.own_message_ids(limit=limit)
        if not ids:
            return DeleteOutcome()
        return await self.delete_own_messages(ids, full_wipe=full_wipe)


async def open_browser_runner(
    chat_id: int = TEST_CHAT_ID,
    *,
    cdp: str | None = None,
    profile: str | os.PathLike[str] | None = None,
    headless: bool | None = None,
    timeout_ms: int = 15000,
    screenshot_dir: str | os.PathLike[str] | None = None,
    recheck_chat: bool | None = None,
) -> tuple[BrowserRunner, BrowserSession]:
    """Open the browser transport and verify the canonical chat."""
    assert_test_chat(chat_id)
    target = resolve_browser_target(cdp=cdp, profile=profile)
    session = BrowserSession(target, timeout_ms=timeout_ms, headless=headless)
    try:
        adapter = await session.open()
        runner = BrowserRunner(
            adapter,
            chat_id,
            screenshot_dir=screenshot_dir,
            # In CDP/attach mode the tab is shared with the owner; in the
            # standalone runner the durable window is long-lived, so it also
            # re-verifies every mutating action.
            recheck_chat=(
                (target.mode in {MODE_CDP, MODE_ATTACH})
                if recheck_chat is None
                else bool(recheck_chat)
            ),
        )
        await runner.open()
        return runner, session
    except BaseException:
        await session.close()
        raise


async def check_browser_auth(
    *,
    cdp: str | None = None,
    profile: str | os.PathLike[str] | None = None,
    headless: bool | None = None,
    timeout_ms: int = 15000,
    chat_id: int = TEST_CHAT_ID,
) -> dict[str, Any]:
    """Report ``authenticated``/``login_required``/``server_revoked`` safely."""
    assert_test_chat(chat_id)
    target = resolve_browser_target(cdp=cdp, profile=profile)
    session = BrowserSession(target, timeout_ms=timeout_ms, headless=headless)
    try:
        adapter = await session.open()
        await adapter.open_chat(chat_id)
        # Telegram Web renders the auth shell asynchronously; poll briefly so a
        # slow load is not misreported as an unrecognized page.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(1.0, timeout_ms / 1000.0)
        state: PageState = await adapter.snapshot()
        report = classify_auth(state)
        while report.state == browser_auth.UNKNOWN and loop.time() < deadline:
            await asyncio.sleep(0.5)
            state = await adapter.snapshot()
            report = classify_auth(state)
        result = report.as_dict()
        result["transport"] = "browser"
        result["mode"] = target.mode
        # The title itself can belong to an unrelated chat; report only whether
        # it is the canonical one.
        result["chat_title_matches"] = state.chat_title == TEST_CHAT_TITLE
        result["note"] = (
            "profile_persistence=fresh with a login screen means a new empty "
            "context, not a revoked account; only explicit auth-key/session "
            "markers are reported as server_revoked"
        )
        return result
    finally:
        await session.close()
