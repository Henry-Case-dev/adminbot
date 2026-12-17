"""Universal headless Chromium browsing capability.

A single shared headless Chromium process (Playwright) is started lazily and
reused across tool calls; each chat session gets an isolated incognito
``BrowserContext`` (fresh cookies/storage, never the Telegram E2E profile and
no persistent user-data directory).  Nothing here is a second agent, planner,
scheduler or capability registry: the tool is registered once through
``services.capability_catalog`` and called by the existing L1 / Action Router.

Network isolation reuses the existing SafeFetcher destination policy and
EgressGuard proxy:

* every request URL is validated by ``safe_fetch.aguarded_target(...,
  trusted=False)`` (no localhost/private/link-local/metadata hosts, no embedded
  credentials, HTTP(S) only);
* Chromium is launched with the loopback EgressGuard as its HTTP(S) proxy and
  without a loopback bypass, so redirects/subresources/connect targets pass
  the same destination check;
* non-HTTP(S) schemes (``file:``, ``chrome:``, ``ftp:``...) are blocked;
  ``data:``/``blob:`` are allowed only as non-navigation subresources;
* downloads are disabled and service workers are blocked so requests cannot
  bypass interception; no host files, bot secrets, production cookies or the
  authorized Telegram browser profile are exposed.

Screenshots are persisted through the existing ``services.media_artifacts``
store with ``origin=web_screenshot`` (a distinct role/source from chat media,
external downloads, web search results and generated images), published as
typed Artifact/Media refs, and can be delivered through ``send_media`` or
analyzed by the existing Vision service.

CAPTCHA, login and paywall gates are deliberately not bypassed: a challenge or
HTTP error is reported honestly.  Missing/broken sources never substitute an
unrelated image.
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import re
import secrets
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from services import action_runtime as _ar
from services import media_artifacts as _store
from services import safe_fetch

logger = logging.getLogger(__name__)

CAPABILITY_ID = "browser_use"
TOOL_NAME = "browser"

# Technical browser limits/timeouts (not product quotas).  They protect the
# assistant process from a hung browser/operation and release idle resources;
# there is no cap on the number of pages/scrolls/actions in a turn.
NAVIGATION_TIMEOUT_MS = 30_000
ACTION_TIMEOUT_MS = 15_000
WAIT_FOR_TIMEOUT_MS = 15_000
SESSION_IDLE_SECONDS = 300.0
BROWSER_IDLE_SECONDS = 120.0
VIEWPORT = {"width": 1280, "height": 720}

_LAUNCH_ARGS = (
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-sync",
    "--metrics-recording-only",
    "--no-first-run",
    "--disable-quic",
    "--dns-prefetch-disable",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--proxy-bypass-list=<-loopback>",
)

_ALLOWED_ACTIONS = (
    "open", "text", "elements", "scroll", "click", "fill", "press",
    "screenshot", "analyze", "close",
)

_SAFE_URL_MESSAGES = {
    "scheme_not_allowed": "Разрешены только публичные HTTP(S)-страницы",
    "credentials_in_url": "Ссылки с логином или паролем не допускаются",
    "invalid_url": "Некорректная ссылка",
    "destination_blocked": ("Адрес недоступен: локальные файлы и внутренние "
                            "сети запрещены"),
    "metadata_endpoint_blocked": ("Адрес недоступен: служебные/metadata "
                                  "адреса запрещены"),
    "redirect_blocked": "Переход по перенаправлению заблокирован",
    "too_many_redirects": "Слишком много перенаправлений",
    "resolve_failed": "Не удалось разрешить адрес сайта",
    "safe_fetch_timeout": "Сайт не ответил вовремя",
}


class BrowserToolError(Exception):
    """Typed, R17-safe browser failure (no secrets/bytes in the message)."""

    def __init__(self, reason: str, message: str = "",
                 **extra: Any) -> None:
        super().__init__(reason)
        self.reason = str(reason or "browser_failed")
        self.message = str(message or "")
        self.extra = dict(extra)


# ── availability / executable discovery ────────────────────────────────────

def _playwright_available() -> bool:
    try:
        return importlib.util.find_spec("playwright") is not None
    except Exception:
        return False


def _browser_cache_roots() -> list[Path]:
    roots: list[Path] = []
    explicit = str(os.getenv("PLAYWRIGHT_BROWSERS_PATH", "") or "").strip()
    if explicit and explicit != "0":
        roots.append(Path(explicit))
    xdg = str(os.getenv("XDG_CACHE_HOME", "") or "").strip()
    if xdg:
        roots.append(Path(xdg) / "ms-playwright")
    try:
        home = Path.home()
        roots.append(home / ".cache" / "ms-playwright")
        roots.append(home / "Library" / "Caches" / "ms-playwright")
    except Exception:
        pass
    roots.append(Path("/ms-playwright"))
    return roots


def find_chromium_executable() -> str:
    """Return a usable Chromium executable path without launching it."""
    explicit = str(
        os.getenv("BROWSER_EXECUTABLE_PATH", "")
        or os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE", "")
        or "").strip()
    if explicit and Path(explicit).is_file():
        return explicit
    patterns = (
        "chromium-*/chrome-linux64/chrome",
        "chromium-*/chrome-linux/chrome",
        "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium",
        "chromium-*/chrome-win/chrome.exe",
        "chromium_headless_shell-*/chrome-linux/headless_shell",
    )
    for root in _browser_cache_roots():
        for pattern in patterns:
            try:
                matches = sorted(root.glob(pattern))
            except OSError:
                matches = []
            if matches:
                return str(matches[-1])
    for name in ("chromium", "chromium-browser", "google-chrome",
                 "google-chrome-stable", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def available() -> bool:
    """True only when both Playwright and a Chromium executable are present."""
    return bool(_playwright_available() and find_chromium_executable())


# ── session / manager state ────────────────────────────────────────────────

@dataclass
class _Session:
    session_id: str
    chat_id: int
    context: Any
    page: Any = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = field(default_factory=time.monotonic)
    url: str = ""
    title: str = ""
    http_status: int = 0
    last_artifact_id: str = ""
    blocked_reason: str = ""
    blocked_count: int = 0
    last_block_reason: str = ""
    closed: bool = False


class _BrowserManager:
    """Single shared headless Chromium process with isolated chat sessions."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._playwright: Any = None
        self._browser: Any = None
        self._sessions: dict[str, _Session] = {}
        self._start_lock = asyncio.Lock()
        self._cleanup_lock = asyncio.Lock()
        self._owned_guard: Any = None
        self._last_browser_use: float = 0.0

    def _bind_loop(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if self._loop is not None and loop is not self._loop:
            # A previous test/process loop ended without an async shutdown;
            # Python/Playwright resources belonged to that loop and cannot be
            # awaited from here.  Drop references; never reuse old-loop
            # objects in the new loop.
            self._playwright = None
            self._browser = None
            self._sessions = {}
            self._owned_guard = None
        self._loop = loop

    async def _ensure_proxy(self) -> str:
        proxy = await safe_fetch.ensure_egress_guard()
        if proxy:
            return proxy
        # The existing env kill-switch may disable the shared guard helper;
        # browser isolation is not weakened: start the same EgressGuard
        # directly and fail closed if it cannot start.
        guard = self._owned_guard
        if guard is None:
            guard = safe_fetch.EgressGuard()
            self._owned_guard = guard
        proxy = await guard.start()
        if not proxy:
            raise BrowserToolError(
                "browser_unavailable",
                "Изолированный сетевой прокси браузера недоступен")
        return proxy

    async def _ensure_browser(self):
        self._bind_loop()
        async with self._start_lock:
            if self._browser is not None and self._browser_connected():
                return self._browser
            if self._browser is not None:
                await self._close_browser_locked()
            if not _playwright_available():
                raise BrowserToolError(
                    "browser_unavailable",
                    "Браузер недоступен: Playwright не установлен")
            proxy = await self._ensure_proxy()
            try:
                from playwright.async_api import async_playwright
                playwright = await async_playwright().start()
            except Exception as exc:
                logger.warning("[browser] playwright start failed | class=%s",
                               type(exc).__name__)
                raise BrowserToolError(
                    "browser_unavailable",
                    "Не удалось запустить браузерный движок") from exc
            try:
                launch_kwargs = {
                    "headless": True,
                    "proxy": {"server": proxy},
                    "args": list(_LAUNCH_ARGS),
                }
                try:
                    browser = await playwright.chromium.launch(
                        **launch_kwargs)
                except Exception as first_exc:
                    executable = find_chromium_executable()
                    if not executable:
                        raise first_exc
                    logger.info(
                        "[browser] default chromium launch failed | class=%s "
                        "| trying local executable", type(first_exc).__name__)
                    browser = await playwright.chromium.launch(
                        executable_path=executable, **launch_kwargs)
            except Exception as exc:
                try:
                    await playwright.stop()
                except Exception:
                    pass
                logger.warning("[browser] chromium launch failed | class=%s",
                               type(exc).__name__)
                raise BrowserToolError(
                    "browser_unavailable",
                    "Не удалось запустить Chromium") from exc
            self._playwright = playwright
            self._browser = browser
            self._last_browser_use = time.monotonic()
            logger.info("[browser] chromium started")
            return browser

    def _browser_connected(self) -> bool:
        browser = self._browser
        if browser is None:
            return False
        checker = getattr(browser, "is_connected", None)
        try:
            if callable(checker):
                return bool(checker())
        except Exception:
            return False
        return True

    async def _close_browser_locked(self) -> None:
        browser = self._browser
        playwright = self._playwright
        self._browser = None
        self._playwright = None
        self._sessions = {}
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                logger.debug("[browser] browser close failed", exc_info=True)
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception:
                logger.debug("[browser] playwright stop failed",
                             exc_info=True)
        guard = self._owned_guard
        self._owned_guard = None
        if guard is not None:
            try:
                await guard.stop()
            except Exception:
                logger.debug("[browser] owned guard stop failed",
                             exc_info=True)
        logger.info("[browser] chromium stopped")

    async def shutdown(self) -> None:
        """Close all sessions, browser, Playwright and any owned guard."""
        self._bind_loop()
        async with self._cleanup_lock:
            for session in list(self._sessions.values()):
                await self._close_session_locked(session)
            self._sessions.clear()
            await self._close_browser_locked()

    async def cleanup_idle(self) -> None:
        now = time.monotonic()
        async with self._cleanup_lock:
            stale: list[_Session] = []
            for session in list(self._sessions.values()):
                if session.lock.locked():
                    continue
                if now - session.last_used > SESSION_IDLE_SECONDS:
                    stale.append(session)
            for session in stale:
                await self._close_session_locked(session)
                self._sessions.pop(session.session_id, None)
            if (not self._sessions and self._browser is not None
                    and now - self._last_browser_use > BROWSER_IDLE_SECONDS):
                await self._close_browser_locked()

    async def _close_session_locked(self, session: _Session) -> None:
        if session.closed:
            return
        session.closed = True
        try:
            await session.context.close()
        except Exception:
            logger.debug("[browser] context close failed", exc_info=True)

    @staticmethod
    async def _abort_route(route, reason: str, session: _Session) -> None:
        session.blocked_reason = reason
        session.last_block_reason = reason
        session.blocked_count += 1
        try:
            await route.abort("blockedbyclient")
        except Exception:
            pass

    async def _route_handler(self, route, request, session: _Session) -> None:
        url = str(getattr(request, "url", "") or "")
        try:
            parts = urlsplit(url)
            scheme = (parts.scheme or "").lower()
        except Exception:
            await self._abort_route(route, "invalid_url", session)
            return
        if scheme in ("data", "blob"):
            is_navigation = False
            try:
                is_navigation = bool(request.is_navigation_request())
            except Exception:
                is_navigation = False
            resource_type = str(getattr(request, "resource_type", "") or "")
            if is_navigation or resource_type == "document":
                await self._abort_route(route, "scheme_not_allowed", session)
                return
            try:
                await route.continue_()
            except Exception:
                pass
            return
        if scheme not in ("http", "https"):
            await self._abort_route(route, "scheme_not_allowed", session)
            return
        try:
            await safe_fetch.aguarded_target(url, trusted=False)
        except safe_fetch.SafeFetchError as exc:
            await self._abort_route(route, exc.code or "destination_blocked",
                                    session)
            return
        except Exception as exc:
            logger.debug("[browser] route guard failed | class=%s",
                         type(exc).__name__)
            await self._abort_route(route, "resolve_failed", session)
            return
        try:
            await route.continue_()
        except Exception:
            pass

    async def _new_session(self, chat_id: int) -> _Session:
        browser = await self._ensure_browser()
        session_id = "bs_" + secrets.token_hex(8)
        context = None
        try:
            context = await browser.new_context(
                viewport=dict(VIEWPORT),
                accept_downloads=False,
                service_workers="block",
                java_script_enabled=True,
                ignore_https_errors=False,
            )
            context.set_default_timeout(ACTION_TIMEOUT_MS)
            context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
            session = _Session(session_id=session_id, chat_id=int(chat_id),
                               context=context)

            async def _handler(route, request,
                               _session=session) -> None:
                await self._route_handler(route, request, _session)

            await context.route("**/*", _handler)
            page = await context.new_page()
            session.page = page

            def _on_response(response) -> None:
                try:
                    req = response.request
                    if req.is_navigation_request() and \
                            response.frame == page.main_frame:
                        session.http_status = int(response.status or 0)
                except Exception:
                    pass

            def _on_request_failed(request) -> None:
                try:
                    if request.is_navigation_request():
                        if not session.blocked_reason:
                            failure = str(request.failure or "")
                            if "BLOCKED" in failure.upper() or \
                                    "PROXY" in failure.upper() or \
                                    "TUNNEL" in failure.upper():
                                session.last_block_reason = (
                                    session.last_block_reason
                                    or "destination_blocked")
                except Exception:
                    pass

            page.on("response", _on_response)
            page.on("requestfailed", _on_request_failed)
            self._sessions[session_id] = session
            self._last_browser_use = time.monotonic()
            return session
        except Exception:
            if context is not None:
                try:
                    await context.close()
                except Exception:
                    pass
            raise

    def _find_session(self, chat_id: int,
                      session_id: str = "") -> _Session | None:
        sid = str(session_id or "").strip()
        if sid:
            session = self._sessions.get(sid)
            if session is None:
                raise BrowserToolError(
                    "session_not_found", "Браузерная сессия не найдена")
            if int(session.chat_id) != int(chat_id):
                raise BrowserToolError(
                    "session_out_of_scope",
                    "Браузерная сессия принадлежит другому чату")
            return session
        candidates = [s for s in self._sessions.values()
                      if int(s.chat_id) == int(chat_id) and not s.closed]
        if not candidates:
            return None
        return max(candidates, key=lambda s: s.last_used)

    async def _session_for_action(self, chat_id: int, action: str,
                                  session_id: str = "") -> _Session | None:
        await self.cleanup_idle()
        session = self._find_session(chat_id, session_id)
        if action == "open" and session is None:
            session = await self._new_session(chat_id)
        if action in ("text", "elements", "scroll", "click", "fill", "press",
                      "screenshot", "analyze"):
            if session is None and action != "analyze":
                raise BrowserToolError(
                    "no_session",
                    "Страница ещё не открыта: сначала откройте ссылку")
        return session

    def _require_page(self, session: _Session):
        if session is None or session.page is None or session.closed:
            raise BrowserToolError(
                "no_session", "Нет открытой страницы")
        return session.page

    # ── operations ─────────────────────────────────────────────────────────

    async def execute(self, action: str, args: dict, *, chat_id: int,
                      ctx, db=None) -> dict:
        action = str(action or "").strip().lower()
        if action not in _ALLOWED_ACTIONS:
            raise BrowserToolError(
                "invalid_arguments",
                "Неизвестное действие браузера")
        if action == "open":
            return await self._op_open(args, chat_id=chat_id, ctx=ctx, db=db)
        if action == "close":
            return await self._op_close(args, chat_id=chat_id)
        if action == "analyze":
            return await self._op_analyze(args, chat_id=chat_id, ctx=ctx,
                                          db=db)
        session = await self._session_for_action(
            chat_id, action, str(args.get("session") or ""))
        if session is None:
            raise BrowserToolError("no_session", "Нет открытой страницы")
        async with session.lock:
            if session.closed:
                raise BrowserToolError("no_session", "Нет открытой страницы")
            session.last_used = time.monotonic()
            self._last_browser_use = session.last_used
            try:
                if action == "text":
                    return await self._op_text(session, args)
                if action == "elements":
                    return await self._op_elements(session, args)
                if action == "scroll":
                    return await self._op_scroll(session, args)
                if action == "click":
                    return await self._op_click(session, args)
                if action == "fill":
                    return await self._op_fill(session, args)
                if action == "press":
                    return await self._op_press(session, args)
                if action == "screenshot":
                    return await self._op_screenshot(session, args, ctx=ctx,
                                                     db=db)
            except BrowserToolError:
                raise
            except Exception as exc:
                logger.warning(
                    "[browser] action failed | action=%s | class=%s",
                    action, type(exc).__name__)
                raise self._map_playwright_error(exc, session) from exc
        raise BrowserToolError("browser_failed", "Не удалось выполнить действие")

    def _map_playwright_error(self, exc: BaseException,
                              session: _Session | None = None) -> BrowserToolError:
        name = type(exc).__name__
        text = " ".join(str(exc).split())
        if session is not None and session.last_block_reason:
            reason = session.last_block_reason
            return BrowserToolError(
                reason, _SAFE_URL_MESSAGES.get(
                    reason, "Адрес недоступен"))
        if "Timeout" in name or "Timeout" in text:
            return BrowserToolError("timeout", "Операция браузера не "
                                    "завершилась вовремя")
        if "ERR_INTERNET_DISCONNECTED" in text or \
                "ERR_NAME_NOT_RESOLVED" in text:
            return BrowserToolError("resolve_failed",
                                    "Не удалось открыть адрес сайта")
        if "ERR_TUNNEL" in text or "ERR_PROXY" in text or \
                "ERR_BLOCKED" in text:
            return BrowserToolError("destination_blocked",
                                    "Переход заблокирован")
        return BrowserToolError("browser_failed",
                                "Не удалось выполнить действие браузера")

    @staticmethod
    def _validated_url_for_open(raw_url: Any) -> str:
        text = str(raw_url or "").strip()
        if not text:
            raise BrowserToolError("invalid_url", "Не указана ссылка")
        return text

    async def _precheck_public_url(self, url: str) -> str:
        try:
            target = await safe_fetch.aguarded_target(url, trusted=False)
        except safe_fetch.SafeFetchError as exc:
            reason = str(exc.code or "invalid_url")
            raise BrowserToolError(
                reason, _SAFE_URL_MESSAGES.get(
                    reason, "Недопустимый адрес страницы")) from exc
        except Exception as exc:
            logger.warning("[browser] url precheck failed | class=%s",
                           type(exc).__name__)
            raise BrowserToolError("invalid_url",
                                   "Не удалось проверить адрес") from exc
        return str(target.url or "")

    async def _op_open(self, args: dict, *, chat_id: int, ctx, db) -> dict:
        raw_url = self._validated_url_for_open(args.get("url"))
        url = await self._precheck_public_url(raw_url)
        sid = str(args.get("session") or "").strip()
        await self.cleanup_idle()
        session = self._find_session(chat_id, sid) if sid else \
            self._find_session(chat_id, "")
        if session is None:
            session = await self._new_session(chat_id)
        async with session.lock:
            session.last_used = time.monotonic()
            self._last_browser_use = session.last_used
            page = self._require_page(session)
            session.blocked_reason = ""
            session.last_block_reason = ""
            session.blocked_count = 0
            try:
                try:
                    response = await page.goto(
                        url, wait_until="load",
                        timeout=NAVIGATION_TIMEOUT_MS)
                except Exception as exc:
                    if session.last_block_reason or \
                            session.blocked_reason:
                        reason = (session.blocked_reason
                                  or session.last_block_reason)
                        await self._discard_session(session)
                        raise BrowserToolError(
                            reason, _SAFE_URL_MESSAGES.get(
                                reason, "Адрес недоступен")) from exc
                    await self._discard_session(session)
                    raise self._map_playwright_error(exc, None) from exc
                status = int(getattr(response, "status", 0) or 0) \
                    if response is not None else 0
                if response is None:
                    await self._discard_session(session)
                    raise BrowserToolError(
                        "navigation_failed",
                        "Страница не вернула ответ")
                if status >= 400:
                    await self._discard_session(session)
                    raise BrowserToolError(
                        "http_error",
                        f"Страница вернула HTTP {status}",
                        http_status=status)
                if session.blocked_reason:
                    reason = session.blocked_reason
                    await self._discard_session(session)
                    raise BrowserToolError(
                        reason, _SAFE_URL_MESSAGES.get(
                            reason, "Адрес недоступен"))
                await self._optional_wait(session, args)
                session.url = page.url
                session.http_status = status
                try:
                    session.title = await page.title()
                except Exception:
                    session.title = ""
            except BrowserToolError:
                await self._discard_session(session)
                raise
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "http_status": session.http_status,
            "blocked_requests": session.blocked_count,
        }

    async def _optional_wait(self, session: _Session, args: dict) -> None:
        wait_for = str(args.get("wait_for") or "").strip()
        if wait_for:
            try:
                await session.page.wait_for_selector(
                    wait_for, timeout=WAIT_FOR_TIMEOUT_MS)
            except Exception as exc:
                self._maybe_raise_guard(session)
                raise BrowserToolError(
                    "wait_failed",
                    "Элемент не появился на странице") from exc
        wait_ms = args.get("wait_ms")
        if wait_ms not in (None, ""):
            ms = _non_negative_int(wait_ms)
            if ms is None:
                raise BrowserToolError(
                    "invalid_arguments", "wait_ms должен быть целым >= 0")
            if ms:
                await session.page.wait_for_timeout(ms)
        self._maybe_raise_guard(session)

    @staticmethod
    def _maybe_raise_guard(session: _Session) -> None:
        if session.blocked_reason:
            reason = session.blocked_reason
            raise BrowserToolError(
                reason, _SAFE_URL_MESSAGES.get(reason, "Адрес недоступен"))

    async def _discard_session(self, session: _Session) -> None:
        self._sessions.pop(session.session_id, None)
        await self._close_session_locked(session)

    async def _op_close(self, args: dict, *, chat_id: int) -> dict:
        await self.cleanup_idle()
        sid = str(args.get("session") or "").strip()
        session = self._find_session(chat_id, sid) if sid else \
            self._find_session(chat_id, "")
        if session is None:
            return {"status": "ok", "closed": False}
        await self._discard_session(session)
        return {"status": "ok", "closed": True,
                "session_id": session.session_id}

    async def _resolve_locator(self, session: _Session, args: dict):
        page = self._require_page(session)
        selector = str(args.get("selector") or "").strip()
        role = str(args.get("role") or "").strip()
        name = str(args.get("name") or "").strip()
        target_text = str(args.get("target_text") or "").strip()
        if not selector and not role and not target_text:
            raise BrowserToolError(
                "invalid_arguments",
                "Укажите selector, role/name или target_text")
        try:
            if selector:
                loc = page.locator(selector)
            elif role:
                kwargs = {}
                if name:
                    kwargs["name"] = name
                loc = page.get_by_role(role, **kwargs)
            else:
                loc = page.get_by_text(target_text, exact=False)
            count = await loc.count()
        except BrowserToolError:
            raise
        except Exception as exc:
            raise BrowserToolError(
                "invalid_arguments",
                "Некорректный селектор или роль элемента") from exc
        if count <= 0:
            self._maybe_raise_guard(session)
            raise BrowserToolError("element_not_found",
                                   "Элемент не найден на странице")
        if count > 1:
            raise BrowserToolError(
                "ambiguous_element",
                "Найдено несколько элементов; уточните selector/role/name",
                count=int(count))
        return loc

    async def _op_text(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        has_target = any(str(args.get(k) or "").strip()
                         for k in ("selector", "role", "target_text"))
        if has_target:
            loc = await self._resolve_locator(session, args)
            text = await loc.inner_text(timeout=ACTION_TIMEOUT_MS)
        else:
            text = await page.locator("body").inner_text(
                timeout=ACTION_TIMEOUT_MS)
        session.url = page.url
        try:
            session.title = await page.title()
        except Exception:
            pass
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "text": str(text or ""),
            "chars": len(str(text or "")),
            "blocked_requests": session.blocked_count,
        }

    async def _op_elements(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        script = r"""
        () => {
          const out = [];
          const roots = Array.from(document.querySelectorAll(
            'a[href],button,input,textarea,select,img[src],[role],' +
            '[contenteditable="true"],summary'))
            .filter(el => el.tagName !== 'LINK' && el.tagName !== 'META');
          const labelText = (el) => {
            const aria = el.getAttribute('aria-label');
            if (aria && aria.trim()) return aria.trim();
            const labelledBy = el.getAttribute('aria-labelledby');
            if (labelledBy) {
              const txt = labelledBy.split(/\s+/).map(id => {
                const n = document.getElementById(id);
                return n ? (n.innerText || n.textContent || '') : '';
              }).join(' ').trim();
              if (txt) return txt;
            }
            if (el.labels && el.labels.length) {
              const txt = Array.from(el.labels)
                .map(l => (l.innerText || l.textContent || '').trim())
                .filter(Boolean).join(' ').trim();
              if (txt) return txt;
            }
            const alt = el.getAttribute('alt');
            if (alt && alt.trim()) return alt.trim();
            const ph = el.getAttribute('placeholder');
            if (ph && ph.trim()) return ph.trim();
            const title = el.getAttribute('title');
            if (title && title.trim()) return title.trim();
            const tag = el.tagName.toLowerCase();
            if (tag === 'input' || tag === 'textarea' || tag === 'select') {
              if (el.type !== 'password' && el.value) return String(el.value);
            }
            const txt = (el.innerText || el.textContent || '')
              .replace(/\s+/g, ' ').trim();
            return txt;
          };
          const roleOf = (el) => {
            const explicit = (el.getAttribute('role') || '').trim().toLowerCase();
            if (explicit) return explicit;
            const tag = el.tagName.toLowerCase();
            if (tag === 'a') return 'link';
            if (tag === 'button' || tag === 'summary') return 'button';
            if (tag === 'textarea') return 'textbox';
            if (tag === 'select') return 'combobox';
            if (tag === 'img') return 'img';
            if (tag === 'input') {
              const type = (el.getAttribute('type') || 'text').toLowerCase();
              if (['button','submit','reset','image'].includes(type)) return 'button';
              if (type === 'checkbox') return 'checkbox';
              if (type === 'radio') return 'radio';
              if (type === 'range') return 'slider';
              if (type === 'number') return 'spinbutton';
              if (type === 'search') return 'searchbox';
              return 'textbox';
            }
            return 'generic';
          };
          const cssPath = (el) => {
            if (!(el instanceof Element)) return '';
            if (el.id) {
              const idSel = '#' + CSS.escape(el.id);
              try { if (document.querySelectorAll(idSel).length === 1)
                return idSel; } catch (e) {}
            }
            const parts = [];
            let cur = el;
            while (cur && cur.nodeType === 1 &&
                   cur !== document.documentElement) {
              let tag = cur.tagName.toLowerCase();
              if (!tag) break;
              const parent = cur.parentElement;
              if (parent) {
                const siblings = Array.from(parent.children)
                  .filter(c => c.tagName === cur.tagName);
                if (siblings.length > 1) {
                  tag += ':nth-of-type(' + (siblings.indexOf(cur) + 1) + ')';
                }
              }
              parts.unshift(tag);
              cur = parent;
            }
            return parts.join(' > ');
          };
          for (const el of roots) {
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            if (style.display === 'none' || style.visibility === 'hidden' ||
                style.opacity === '0') continue;
            if (rect.width <= 0 || rect.height <= 0) continue;
            const role = roleOf(el);
            const item = {
              index: out.length,
              tag: el.tagName.toLowerCase(),
              role: role,
              name: labelText(el),
              selector: cssPath(el),
            };
            const href = el.getAttribute('href');
            if (href) item.href = el.href || href;
            const type = el.getAttribute('type');
            if (type) item.input_type = String(type).toLowerCase();
            if (el.tagName.toLowerCase() === 'img') {
              item.src = el.currentSrc || el.src || '';
              item.alt = el.getAttribute('alt') || '';
            }
            if (el.tagName.toLowerCase() === 'input' &&
                String(type || 'text').toLowerCase() === 'password') {
              item.value_redacted = true;
            } else if ('value' in el &&
                ['input', 'textarea', 'select'].includes(
                  el.tagName.toLowerCase())) {
              item.value = String(el.value || '');
            }
            if ('disabled' in el) item.disabled = !!el.disabled;
            if (el.tagName.toLowerCase() === 'input' &&
                ['checkbox', 'radio'].includes(
                  String(type || '').toLowerCase())) {
              item.checked = !!el.checked;
            }
            out.push(item);
          }
          return out;
        }
        """
        try:
            items = await page.evaluate(script)
        except Exception as exc:
            raise self._map_playwright_error(exc, session) from exc
        items = items if isinstance(items, list) else []
        session.url = page.url
        try:
            session.title = await page.title()
        except Exception:
            pass
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "elements": items,
            "count": len(items),
            "blocked_requests": session.blocked_count,
        }

    async def _op_scroll(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        has_target = any(str(args.get(k) or "").strip()
                         for k in ("selector", "role", "target_text"))
        if has_target:
            loc = await self._resolve_locator(session, args)
            try:
                await loc.scroll_into_view_if_needed(
                    timeout=ACTION_TIMEOUT_MS)
            except Exception as exc:
                raise self._map_playwright_error(exc, session) from exc
        else:
            direction = str(args.get("direction") or "down").strip().lower()
            if direction not in ("up", "down", "top", "bottom"):
                raise BrowserToolError(
                    "invalid_arguments",
                    "direction: up, down, top или bottom")
            pixels = args.get("pixels")
            delta = None
            if pixels not in (None, ""):
                delta = _positive_int(pixels)
                if delta is None:
                    raise BrowserToolError(
                        "invalid_arguments",
                        "pixels должен быть целым > 0")
            script = """
            ({direction, pixels}) => {
              const doc = document.documentElement;
              const height = Math.max(
                document.body ? document.body.scrollHeight : 0,
                doc ? doc.scrollHeight : 0);
              const view = window.innerHeight || doc.clientHeight || 0;
              if (direction === 'top') window.scrollTo(0, 0);
              else if (direction === 'bottom') window.scrollTo(0, height);
              else {
                const amount = pixels || Math.max(1, Math.floor(view * 0.8));
                window.scrollBy(0, direction === 'up' ? -amount : amount);
              }
              return {
                x: window.scrollX || window.pageXOffset || 0,
                y: window.scrollY || window.pageYOffset || 0,
                viewport_height: view,
                scroll_height: height,
              };
            }
            """
            try:
                pos = await page.evaluate(
                    script, {"direction": direction, "pixels": delta or 0})
            except Exception as exc:
                raise self._map_playwright_error(exc, session) from exc
            _ = pos
        try:
            pos = await page.evaluate("""
              () => {
                const doc = document.documentElement;
                const height = Math.max(
                  document.body ? document.body.scrollHeight : 0,
                  doc ? doc.scrollHeight : 0);
                const view = window.innerHeight || doc.clientHeight || 0;
                return {
                  x: window.scrollX || window.pageXOffset || 0,
                  y: window.scrollY || window.pageYOffset || 0,
                  viewport_height: view,
                  scroll_height: height,
                };
              }
            """)
        except Exception as exc:
            raise self._map_playwright_error(exc, session) from exc
        y = int(pos.get("y") or 0)
        view = int(pos.get("viewport_height") or 0)
        height = int(pos.get("scroll_height") or 0)
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": page.url,
            "title": str(await _safe_title(page) or ""),
            "scroll_x": int(pos.get("x") or 0),
            "scroll_y": y,
            "viewport_height": view,
            "scroll_height": height,
            "at_top": y <= 0,
            "at_bottom": bool(view and y + view >= height - 1),
        }

    async def _op_click(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        loc = await self._resolve_locator(session, args)
        before_url = page.url
        session.http_status = 0
        try:
            await loc.click(timeout=ACTION_TIMEOUT_MS)
            try:
                await page.wait_for_load_state(
                    "load", timeout=NAVIGATION_TIMEOUT_MS)
            except Exception:
                pass
            await self._optional_wait(session, args)
        except BrowserToolError:
            raise
        except Exception as exc:
            self._maybe_raise_guard(session)
            raise self._map_playwright_error(exc, session) from exc
        self._maybe_raise_guard(session)
        if session.http_status >= 400:
            status = int(session.http_status)
            await self._discard_session(session)
            raise BrowserToolError(
                "http_error", f"Страница вернула HTTP {status}",
                http_status=status)
        session.url = page.url
        try:
            session.title = await page.title()
        except Exception:
            session.title = ""
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "navigation_changed": page.url != before_url,
            "blocked_requests": session.blocked_count,
        }

    async def _op_fill(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        value = str(args.get("value") if args.get("value") is not None
                    else "")
        loc = await self._resolve_locator(session, args)
        try:
            await loc.fill(value, timeout=ACTION_TIMEOUT_MS)
        except Exception as exc:
            raise self._map_playwright_error(exc, session) from exc
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": page.url,
            "filled": True,
        }

    async def _op_press(self, session: _Session, args: dict) -> dict:
        page = self._require_page(session)
        key = str(args.get("key") or "").strip()
        if not key:
            raise BrowserToolError("invalid_arguments", "Не указана клавиша key")
        has_target = any(str(args.get(k) or "").strip()
                         for k in ("selector", "role", "target_text"))
        before_url = page.url
        session.http_status = 0
        try:
            if has_target:
                loc = await self._resolve_locator(session, args)
                await loc.press(key, timeout=ACTION_TIMEOUT_MS)
            else:
                await page.keyboard.press(key)
            try:
                await page.wait_for_load_state(
                    "load", timeout=NAVIGATION_TIMEOUT_MS)
            except Exception:
                pass
            await self._optional_wait(session, args)
        except BrowserToolError:
            raise
        except Exception as exc:
            self._maybe_raise_guard(session)
            raise self._map_playwright_error(exc, session) from exc
        self._maybe_raise_guard(session)
        if session.http_status >= 400:
            status = int(session.http_status)
            await self._discard_session(session)
            raise BrowserToolError(
                "http_error", f"Страница вернула HTTP {status}",
                http_status=status)
        session.url = page.url
        try:
            session.title = await page.title()
        except Exception:
            session.title = ""
        return {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "navigation_changed": page.url != before_url,
        }

    async def _op_screenshot(self, session: _Session, args: dict, *,
                             ctx, db) -> dict:
        page = self._require_page(session)
        scope = str(args.get("scope") or "viewport").strip().lower()
        if scope not in ("viewport", "full_page", "element"):
            raise BrowserToolError(
                "invalid_arguments",
                "scope: viewport, full_page или element")
        fmt = str(args.get("format") or "png").strip().lower()
        if fmt not in ("png", "jpeg"):
            raise BrowserToolError(
                "invalid_arguments", "format: png или jpeg")
        shot_type = "jpeg" if fmt == "jpeg" else "png"
        mime = "image/jpeg" if shot_type == "jpeg" else "image/png"
        try:
            if scope == "element":
                loc = await self._resolve_locator(session, args)
                try:
                    await loc.scroll_into_view_if_needed(
                        timeout=ACTION_TIMEOUT_MS)
                except Exception:
                    pass
                png = await loc.screenshot(type=shot_type,
                                           timeout=ACTION_TIMEOUT_MS)
            else:
                png = await page.screenshot(
                    full_page=(scope == "full_page"),
                    type=shot_type, timeout=ACTION_TIMEOUT_MS)
        except BrowserToolError:
            raise
        except Exception as exc:
            self._maybe_raise_guard(session)
            raise self._map_playwright_error(exc, session) from exc
        data = bytes(png or b"")
        if not data:
            raise BrowserToolError("screenshot_failed",
                                   "Не удалось сделать скриншот")
        artifact = await self._persist_screenshot(
            chat_id=session.chat_id, data=data, mime=mime, ctx=ctx, db=db,
            url=page.url)
        session.last_artifact_id = artifact.asset_id
        session.url = page.url
        try:
            session.title = await page.title()
        except Exception:
            session.title = ""
        result = {
            "status": "ok",
            "session_id": session.session_id,
            "url": session.url,
            "title": session.title,
            "scope": scope,
            "origin": _store.ORIGIN_WEB_SCREENSHOT,
            "artifact": artifact.as_dict(),
            "_artifact_obj": artifact,
            "blocked_requests": session.blocked_count,
        }
        analyze = args.get("analyze")
        if isinstance(analyze, bool) and analyze:
            result["vision"] = await self._run_vision_analysis(
                artifact, chat_id=session.chat_id, ctx=ctx)
        return result

    async def _persist_screenshot(self, *, chat_id: int, data: bytes,
                                  mime: str, ctx, db, url: str = ""):
        suffix = ".jpg" if mime == "image/jpeg" else ".png"
        fd, tmp_name = tempfile.mkstemp(prefix="browser_shot_",
                                        suffix=suffix)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_bytes(data)
            try:
                _store.validate_media_file(
                    tmp_path, filename=f"web_screenshot{suffix}",
                    declared_mime=mime, require_known_media=True)
            except _store.MediaContentError as exc:
                raise BrowserToolError(
                    "screenshot_failed",
                    "Скриншот не прошёл проверку изображения") from exc
            filename = await self._screenshot_filename(
                ctx, suffix, url=url)
            artifact = await _store.persist_path_async(
                int(chat_id), tmp_path, filename=filename, mime=mime,
                kind="photo", db=db, move_source=True,
                origin=_store.ORIGIN_WEB_SCREENSHOT)
            tmp_path = None
            return artifact
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    async def _screenshot_filename(ctx, suffix: str, *, url: str = "") -> str:
        stamp = int(time.time())
        site = ""
        try:
            target = str(url or getattr(ctx, "resolved_url", "") or "")
            if target:
                host = urlsplit(target).hostname or ""
                if host:
                    site = re.sub(r"[^a-z0-9.-]+", "_", host.lower())[:48]
        except Exception:
            site = ""
        if not site:
            site = "page"
        return f"web_screenshot_{site}_{stamp}{suffix}"

    async def _run_vision_analysis(self, artifact, *, chat_id: int,
                                   ctx=None) -> dict:
        from services import postgen_vision
        if not getattr(artifact, "stored", False) or \
                not Path(artifact.path).is_file():
            raise BrowserToolError("artifact_unavailable",
                                   "Файл скриншота недоступен")
        try:
            data = Path(artifact.path).read_bytes()
        except OSError as exc:
            raise BrowserToolError("artifact_unavailable",
                                   "Файл скриншота недоступен") from exc
        outcome = await postgen_vision.analyze_image_bytes(
            data, chat_id=int(chat_id),
            correlation_id=getattr(ctx, "correlation_id", None))
        payload = {
            "status": outcome.status,
            "reason": outcome.reason,
            "visible_reason": outcome.visible_reason,
            "source": "web_screenshot",
            "visual_description": outcome.visual_description,
            "ocr_blocks": [dict(block) for block in outcome.ocr_blocks
                           if isinstance(block, dict)],
            "uncertainty": [str(u) for u in outcome.uncertainty],
            "cache_hit": bool(outcome.cache_hit),
        }
        return payload

    async def _op_analyze(self, args: dict, *, chat_id: int, ctx,
                          db) -> dict:
        sid = str(args.get("session") or "").strip()
        session = None
        if sid:
            session = self._find_session(chat_id, sid)
        elif args.get("artifact") in (None, ""):
            session = self._find_session(chat_id, "")
        artifact = None
        raw_artifact = str(args.get("artifact") or "").strip()
        if raw_artifact:
            asset_id = raw_artifact
            if raw_artifact.startswith("ar1:"):
                ref = _ar.decode_ref_token(raw_artifact)
                if ref is None:
                    raise BrowserToolError(
                        "invalid_arguments",
                        "Некорректная ссылка на артефакт")
                reason = _ar.validate_ref(ref, chat_id=int(chat_id))
                if reason:
                    raise BrowserToolError(
                        reason, "Артефакт вне области действия чата")
                if ref.kind not in (_ar.KIND_ARTIFACT, _ar.KIND_MEDIA):
                    raise BrowserToolError(
                        "type_mismatch",
                        "Ссылка не указывает на изображение")
                asset_id = str(ref.ref_id)
            artifact = _store.load_artifact(asset_id, chat_id=int(chat_id))
        else:
            if session is None:
                raise BrowserToolError(
                    "no_screenshot",
                    "Нет скриншота для анализа: сначала сделайте скриншот")
            asset_id = str(session.last_artifact_id or "")
            if asset_id:
                artifact = _store.load_artifact(asset_id,
                                                chat_id=int(chat_id))
        if artifact is None or not getattr(artifact, "stored", False) or \
                not Path(artifact.path).is_file():
            raise BrowserToolError(
                "artifact_unavailable",
                "Скриншот не найден в хранилище этого чата")
        if not str(artifact.mime or "").startswith("image/"):
            raise BrowserToolError(
                "type_mismatch", "Артефакт не является изображением")
        vision = await self._run_vision_analysis(
            artifact, chat_id=int(chat_id), ctx=ctx)
        result = {
            "status": "ok",
            "session_id": session.session_id if session is not None else "",
            "origin": _store.effective_origin(artifact),
            "artifact": artifact.as_dict(),
            "vision": vision,
        }
        vision_status = str(vision.get("status") or "")
        if vision_status not in ("ready", "no_text"):
            reason = str(vision.get("reason") or vision_status
                         or "vision_failed")
            result["status"] = "error"
            result["reason"] = reason
            result["error"] = reason
            result["message"] = (str(vision.get("visible_reason") or "")
                                 or "Vision не смог проанализировать "
                                    "скриншот")
        elif vision_status == "ready" and \
                vision.get("visual_description"):
            result["text"] = str(vision.get("visual_description") or "")
        return result


async def _safe_title(page) -> str:
    try:
        return str(await page.title() or "")
    except Exception:
        return ""


def _non_negative_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _positive_int(value) -> int | None:
    number = _non_negative_int(value)
    return number if number and number > 0 else None


_manager: _BrowserManager | None = None


def _get_manager() -> _BrowserManager:
    global _manager
    if _manager is None:
        _manager = _BrowserManager()
    return _manager


async def execute(args: dict, *, chat_id: int, ctx, db=None) -> dict:
    """Execute one browser capability operation for this trusted chat."""
    if not available():
        raise BrowserToolError(
            "browser_unavailable",
            "Браузер недоступен: не установлен Chromium или Playwright")
    payload = dict(args) if isinstance(args, dict) else {}
    action = str(payload.get("action") or "").strip().lower()
    if not action:
        raise BrowserToolError("invalid_arguments",
                               "Не указано действие браузера")
    manager = _get_manager()
    return await manager.execute(action, payload, chat_id=int(chat_id),
                                 ctx=ctx, db=db)


async def shutdown() -> None:
    """Release the shared browser process and all contexts."""
    manager = _manager
    if manager is None:
        return
    await manager.shutdown()


__all__ = [
    "BrowserToolError", "available", "execute", "find_chromium_executable",
    "shutdown", "CAPABILITY_ID", "TOOL_NAME",
]
