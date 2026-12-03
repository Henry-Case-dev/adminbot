"""Minimal, fail-closed DOM adapter for Telegram Web (A and K).

Telegram Web has no public extension API, so the browser transport drives the
same controls a human uses.  All version-specific knowledge is centralized in
the selector tables below.  When a required control is missing the adapter
raises :class:`BrowserUiError` instead of guessing: a wrong click (delete,
forward, payment) is worse than a loud failure.

The adapter is intentionally thin so it can be exercised through a fake in
tests; only :class:`TelegramWebPage` touches Playwright.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import urlsplit

from config.test_environment import (
    TEST_CHAT_ID,
    TEST_CHAT_TITLE,
    TEST_CHAT_WEB_PEER_ID,
)
from tools.telegram_e2e.browser_auth import PROFILE_UNKNOWN, PageState
from tools.telegram_e2e.browser_guards import assert_allowed_navigation
from tools.telegram_e2e.browser_identity import IDENTITY_JS
from tools.telegram_e2e.errors import BrowserUiError, BrowserUnavailable

WEB_ORIGIN = "https://web.telegram.org"

# Message bubbles carry a numeric id: WebK uses ``data-mid``, WebA
# ``data-message-id``.  Querying both keeps one extraction path.
MESSAGE_NODE_SELECTOR = "[data-mid], [data-message-id]"

COMPOSER_SELECTORS: tuple[str, ...] = (
    "#editable-message-text",
    "#column-center [contenteditable='true']",
    ".input-message-input[contenteditable='true']",
)

QR_SELECTORS: tuple[str, ...] = (
    ".qr-container",
    "[class*='qr-canvas']",
    "canvas[class*='qr']",
)

LOGIN_FORM_SELECTORS: tuple[str, ...] = (
    "input[name='phone']",
    "input[type='tel']",
    ".auth-pages",
    ".auth-form",
)

CHAT_TITLE_SELECTORS: tuple[str, ...] = (
    ".ChatInfo .peer-title",
    ".chat-info .peer-title",
    "#column-center .peer-title",
    ".topbar .peer-title",
)

FILE_INPUT_SELECTORS: tuple[str, ...] = (
    "input[type=file][accept*='image']",
    ".attach-file input[type=file]",
    "#column-center input[type=file]",
    "input[type=file]",
)

# The media editor is opened by selecting files; sending requires its own
# confirm control.  Never fall back to pressing Enter on the page: in a
# different editor state that could send an unrelated draft.
MEDIA_CONFIRM_SELECTORS: tuple[str, ...] = (
    "[role='dialog'] button[class*='send']",
    ".popup-new-media button[class*='send']",
    ".media-editor button[class*='send']",
    "[class*='popup'] button[aria-label='Send']",
    "[class*='popup'] .btn-send",
)

MENU_ITEM_SELECTORS: tuple[str, ...] = (
    "[class*='MenuItem']",
    ".btn-menu-item",
    "[role='menuitem']",
)

CONFIRM_DIALOG_SELECTORS: tuple[str, ...] = (
    "[role='dialog'] button",
    "[class*='popup'] button",
)

NOTICE_SELECTORS: tuple[str, ...] = (
    "[class*='toast']",
    "[class*='alert']",
    ".error",
)

INLINE_BUTTON_SELECTORS: tuple[str, ...] = (
    "[class*='reply-markup'] button",
    "[class*='InlineButtons'] button",
    ".inline-buttons button",
)

POLL_OPTION_SELECTORS: tuple[str, ...] = (
    "[class*='PollOption']",
    "[class*='poll-option']",
    "[class*='Poll'] [class*='option']",
    "[class*='poll'] [class*='option']",
)

POLL_SUBMIT_TEXT = re.compile(r"^\s*(vote|голосовать|проголосовать)\s*$", re.IGNORECASE)

POLL_SUBMIT_TEXT_SELECTORS: tuple[str, ...] = (
    "[class*='Poll'] button",
    "[class*='poll'] button",
)

REPLY_MENU_TEXT = re.compile(r"^\s*(reply|ответить|ответ)\s*$", re.IGNORECASE)
DELETE_MENU_TEXT = re.compile(r"^\s*(delete|удалить)\s*$", re.IGNORECASE)
DELETE_CONFIRM_TEXT = re.compile(
    r"^\s*(delete|delete for me|delete for everyone|удалить|удалить у всех)\s*$",
    re.IGNORECASE,
)

MESSAGE_EXTRACTION_JS = """
() => {
  const nodes = Array.from(
    document.querySelectorAll('[data-mid], [data-message-id]')
  );
  return nodes.map((node) => {
    const rawId = node.getAttribute('data-mid')
      || node.getAttribute('data-message-id')
      || '';
    const id = Number(rawId);
    if (!Number.isFinite(id) || id <= 0) return null;
    const classes = node.classList ? Array.from(node.classList) : [];
    const own = classes.includes('is-out')
      || classes.includes('own')
      || classes.includes('is-own')
      || classes.some((name) => name.toLowerCase() === 'own');
    const text = (node.innerText || '').trim().slice(0, 4000);
    const media = node.querySelector(
      'img.media-photo, .media-photo, video, .document, .audio, .voice'
    ) ? 'media' : (text ? 'text' : 'none');
    const buttons = node.querySelectorAll(
      "[class*='reply-markup'] button, [class*='InlineButtons'] button, .inline-buttons button"
    ).length;
    return {id, own, text, media, buttons};
  }).filter(Boolean);
}
"""

STORAGE_PRESENT_JS = """
() => {
  try { return window.localStorage.length > 0; } catch (error) { return null; }
}
"""


def parse_dom_messages(raw: Iterable[Any]) -> list[dict[str, Any]]:
    """Normalize raw DOM extraction into compact, de-duplicated records.

    Telegram nests wrappers that also carry a message id; the first occurrence
    (outermost node, document order) wins.  Invalid or non-positive ids are
    dropped rather than coerced.
    """
    seen: set[int] = set()
    result: list[dict[str, Any]] = []
    for item in raw or ():
        if not isinstance(item, dict):
            continue
        try:
            message_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if message_id <= 0 or message_id in seen:
            continue
        seen.add(message_id)
        text = item.get("text")
        if not isinstance(text, str):
            text = None
        media = item.get("media")
        if media not in {"text", "media", "none", "photo"}:
            media = "media" if media else ("text" if text else "none")
        try:
            buttons = max(0, int(item.get("buttons") or 0))
        except (TypeError, ValueError):
            buttons = 0
        result.append({
            "id": message_id,
            "own": bool(item.get("own")),
            "text": text,
            "media": media,
            "buttons": buttons,
        })
    return result


def web_peer_id(chat_id: int) -> int:
    """Map a Bot API chat id to the peer id used in Telegram Web deep links.

    Supergroups do not use the Bot API ``-100...`` id in the web hash: the
    canonical test chat is opened by ``#-<raw peer id>``.  The mapping is
    explicit in ``config/test_environment.py``; this function never derives it
    by arithmetic and leaves other ids unchanged.
    """
    value = int(chat_id)
    if value == int(TEST_CHAT_ID):
        return int(TEST_CHAT_WEB_PEER_ID)
    return value


def web_peer_id_from_url(url: str | None) -> int | None:
    """Return the numeric peer id of a Telegram Web page, else ``None``.

    Only an exact numeric fragment (an optional minus plus digits) on a
    ``web.telegram.org/a|k`` URL is exposed.  Tokens, query strings, textual
    fragments and any other page content never reach the report.
    """
    if not url:
        return None
    try:
        parts = urlsplit(str(url).strip())
    except ValueError:
        return None
    if (parts.scheme or "").lower() != "https":
        return None
    if (parts.hostname or "").lower() != "web.telegram.org":
        return None
    if parts.username or parts.password or parts.port:
        return None
    if (parts.path or "/").rstrip("/") not in {"/a", "/k"}:
        return None
    if parts.query:
        return None
    fragment = (parts.fragment or "").lstrip("#")
    negative = fragment.startswith("-")
    digits = fragment[1:] if negative else fragment
    if not digits or not digits.isdigit():
        return None
    value = -int(digits) if negative else int(digits)
    return value or None


def chat_url(chat_id: int, variant: str = "a") -> str:
    """Build the canonical deep link for a chat id on Telegram Web."""
    normalized = "k" if str(variant).lower() == "k" else "a"
    return f"{WEB_ORIGIN}/{normalized}/#{web_peer_id(chat_id)}"


def variant_from_url(url: str | None) -> str:
    if not url:
        return "unknown"
    try:
        parts = urlsplit(url)
    except ValueError:
        return "unknown"
    if "web.telegram.org" not in (parts.hostname or ""):
        return "unknown"
    path = parts.path or ""
    if "/k" in path:
        return "k"
    return "a"


def safe_page_url(url: str | None) -> str:
    """Strip query and fragment so the diagnostic never carries a token."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    host = parts.hostname or ""
    if not host:
        return ""
    return f"{parts.scheme}://{host}{parts.path or '/'}"


class TelegramWebPage:
    """Playwright-backed adapter implementing the browser transport contract."""

    def __init__(
        self,
        page: Any,
        *,
        variant: str | None = None,
        timeout_ms: int = 15000,
        console_lines: Sequence[str] | None = None,
        profile_persistence: str = PROFILE_UNKNOWN,
    ):
        self._page = page
        self._variant = variant or variant_from_url(getattr(page, "url", None))
        self._timeout_ms = int(timeout_ms)
        self._console_lines = console_lines if console_lines is not None else []
        # Supplied by the session: "fresh"/"persisted" for our durable
        # profile, "unknown" for a CDP-attached browser we do not own.
        self._profile_persistence = profile_persistence

    @property
    def page(self) -> Any:
        return self._page

    @property
    def variant(self) -> str:
        if self._variant in {"a", "k"}:
            return self._variant
        detected = variant_from_url(getattr(self._page, "url", None))
        return detected if detected in {"a", "k"} else "a"

    async def open_chat(self, chat_id: int) -> None:
        url = chat_url(chat_id, self.variant)
        # Defence in depth: the URL builder is local, but a future change must
        # not be able to navigate the durable profile to a login/settings page.
        assert_allowed_navigation(url)
        try:
            await self._page.goto(url, wait_until="domcontentloaded",
                                  timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUnavailable(
                "Telegram Web navigation failed or timed out in this browser "
                f"({type(exc).__name__}); check the network path or attach the "
                "already-authenticated browser over CDP"
            ) from exc

    async def wait_for_chat_surface(self, timeout_ms: int | None = None) -> bool:
        """Wait until the opened chat shows its composer or canonical title.

        A freshly opened ``/k/`` tab can sit on the chat list after a hash-only
        navigation.  ``False`` on timeout is not an auth failure: the caller
        re-classifies the page and may retry.  A real login/QR screen returns
        immediately because waiting cannot open a chat there.
        """
        timeout = max(
            0, int(self._timeout_ms if timeout_ms is None else timeout_ms)
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            if await self._first_visible(COMPOSER_SELECTORS) is not None:
                return True
            title = await self._chat_title()
            if title and title.strip().splitlines()[0].strip() == TEST_CHAT_TITLE:
                return True
            if await self._first_visible(QR_SELECTORS) is not None:
                return False
            if await self._first_visible(LOGIN_FORM_SELECTORS) is not None:
                return False
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(0.25)

    async def open_home(self) -> None:
        """Open the Telegram Web shell (used only to show the owner's sign-in).

        This is the bare ``/a/`` or ``/k/`` surface: no account, security,
        device, login or settings route is ever requested by the runner.
        """
        url = f"{WEB_ORIGIN}/{self.variant}/"
        assert_allowed_navigation(url)
        try:
            await self._page.goto(url, wait_until="domcontentloaded",
                                  timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUnavailable(
                "Telegram Web could not be opened in the durable profile "
                f"({type(exc).__name__}); this is a transport failure, not a "
                "logout"
            ) from exc

    async def _first_visible(self, selectors: Iterable[str]) -> Any:
        for selector in selectors:
            locator = self._page.locator(selector)
            try:
                count = await locator.count()
            except Exception:
                continue
            for index in range(min(count, 5)):
                candidate = locator.nth(index)
                try:
                    if await candidate.is_visible():
                        return candidate
                except Exception:
                    continue
        return None

    async def _require_visible(self, selectors: Iterable[str], what: str) -> Any:
        locator = await self._first_visible(selectors)
        if locator is None:
            raise BrowserUiError(
                f"Telegram Web control not found: {what}"
            )
        return locator

    async def snapshot(self) -> PageState:
        url = getattr(self._page, "url", "") or ""
        composer = await self._first_visible(COMPOSER_SELECTORS)
        qr = await self._first_visible(QR_SELECTORS)
        login_form = await self._first_visible(LOGIN_FORM_SELECTORS)
        title = await self._chat_title()
        notices: list[str] = []
        for selector in NOTICE_SELECTORS:
            locator = self._page.locator(selector)
            try:
                count = await locator.count()
            except Exception:
                continue
            for index in range(min(count, 5)):
                try:
                    text = await locator.nth(index).inner_text()
                except Exception:
                    continue
                if text:
                    notices.append(text[:500])
        storage_present: bool | None
        try:
            value = await self._page.evaluate(STORAGE_PRESENT_JS)
            storage_present = value if isinstance(value, bool) else None
        except Exception:
            storage_present = None
        return PageState(
            url=safe_page_url(url),
            has_composer=composer is not None,
            has_qr=qr is not None,
            has_login_form=login_form is not None,
            chat_title=title,
            ui_variant=variant_from_url(url),
            notices=tuple(notices),
            console_lines=tuple(self._console_lines),
            storage_present=storage_present,
            profile_persistence=self._profile_persistence,
            peer_id=web_peer_id_from_url(url),
        )

    async def _chat_title(self) -> str | None:
        locator = await self._first_visible(CHAT_TITLE_SELECTORS)
        if locator is None:
            return None
        try:
            text = (await locator.inner_text()).strip()
        except Exception:
            return None
        return text or None

    async def read_identity(self) -> dict[str, Any] | None:
        """Read the signed-in account id/username from Telegram Web state.

        Only the two account containers are inspected; the probe returns three
        scalar fields.  Cookies, tokens, login codes and message data are never
        read.  A page without the containers returns ``None`` (unverified).
        """
        try:
            raw = await self._page.evaluate(IDENTITY_JS)
        except Exception:
            return None
        return raw if isinstance(raw, dict) else None

    async def get_dom_messages(self, limit: int = 50) -> list[dict[str, Any]]:
        try:
            raw = await self._page.evaluate(MESSAGE_EXTRACTION_JS)
        except Exception as exc:
            raise BrowserUiError(
                "Telegram Web message list is not readable"
            ) from exc
        records = parse_dom_messages(raw if isinstance(raw, list) else [])
        if limit is not None and limit > 0:
            records = records[-int(limit):]
        return records

    async def _composer(self) -> Any:
        return await self._require_visible(COMPOSER_SELECTORS, "message composer")

    async def send_text(self, text: str) -> None:
        composer = await self._composer()
        await composer.click()
        await composer.fill(text)
        await composer.press("Enter")

    async def _file_input(self) -> Any:
        for selector in FILE_INPUT_SELECTORS:
            locator = self._page.locator(selector)
            try:
                if await locator.count() > 0:
                    return locator.first
            except Exception:
                continue
        raise BrowserUiError("Telegram Web file input not found")

    async def _confirm_media(self, caption: str | None) -> None:
        if caption:
            caption_box = await self._first_visible((
                "[class*='popup'] [contenteditable='true']",
                "[role='dialog'] [contenteditable='true']",
                ".media-editor [contenteditable='true']",
            ))
            if caption_box is not None:
                await caption_box.fill(caption)
        confirm = await self._require_visible(
            MEDIA_CONFIRM_SELECTORS, "media send button"
        )
        await confirm.click()

    async def send_files(
        self,
        paths: Sequence[str | Path],
        *,
        caption: str | None = None,
    ) -> None:
        resolved = [str(Path(path)) for path in paths]
        if not resolved:
            raise BrowserUiError("no file selected for Telegram Web upload")
        upload = await self._file_input()
        await upload.set_input_files(resolved)
        await self._confirm_media(caption)

    async def start_reply(self, message_id: int) -> None:
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for reply"
            ) from exc
        await node.click(button="right")
        item = await self._menu_item(REPLY_MENU_TEXT, "reply")
        await item.click()

    def _message_selector(self, message_id: int) -> str:
        value = int(message_id)
        return f'[data-mid="{value}"], [data-message-id="{value}"]'

    async def _menu_item(self, pattern: re.Pattern[str], what: str) -> Any:
        for selector in MENU_ITEM_SELECTORS:
            locator = self._page.locator(selector)
            try:
                count = await locator.count()
            except Exception:
                continue
            for index in range(min(count, 20)):
                candidate = locator.nth(index)
                try:
                    if not await candidate.is_visible():
                        continue
                    text = (await candidate.inner_text()).strip()
                except Exception:
                    continue
                if pattern.match(text):
                    return candidate
        raise BrowserUiError(f"Telegram Web context menu item not found: {what}")

    async def click_inline_button(self, message_id: int, index: int) -> None:
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for an inline button"
            ) from exc
        buttons = None
        for selector in INLINE_BUTTON_SELECTORS:
            candidate = node.locator(selector)
            try:
                if await candidate.count() > index:
                    buttons = candidate
                    break
            except Exception:
                continue
        if buttons is None:
            raise BrowserUiError(
                f"message {message_id} has no inline button at index {index}"
            )
        await buttons.nth(index).click()

    async def click_inline_button_by_text(
        self, message_id: int, text: str
    ) -> None:
        """Click exactly one visible inline button whose label matches ``text``."""
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for an inline button"
            ) from exc
        wanted = text.strip()
        for selector in INLINE_BUTTON_SELECTORS:
            candidate = node.locator(selector)
            try:
                count = await candidate.count()
            except Exception:
                continue
            if count == 0:
                continue
            matches: list[Any] = []
            for index in range(min(count, 20)):
                button = candidate.nth(index)
                try:
                    if not await button.is_visible():
                        continue
                    label = (await button.inner_text()).strip()
                except Exception:
                    continue
                if label == wanted:
                    matches.append(button)
            if not matches:
                continue
            if len(matches) > 1:
                raise BrowserUiError(
                    f"more than one inline button matches {wanted!r}"
                )
            await matches[0].click()
            return
        raise BrowserUiError(
            f"no inline button with the exact label {wanted!r}"
        )

    async def vote_poll(
        self, message_id: int, indexes: Sequence[int]
    ) -> list[int]:
        """Click poll option bubbles in a message, in the requested order.

        Telegram Web submits single-choice polls on the option click; a
        multi-choice poll exposes a separate "Vote" control that is clicked
        when present.  Missing options raise ``BrowserUiError`` instead of
        guessing or clicking an unrelated control.
        """
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for poll voting"
            ) from exc
        clicked: list[int] = []
        for index in indexes:
            option = None
            for selector in POLL_OPTION_SELECTORS:
                candidate = node.locator(selector)
                try:
                    count = await candidate.count()
                except Exception:
                    continue
                if count > index:
                    option = candidate.nth(index)
                    break
            if option is None:
                raise BrowserUiError(
                    f"message {message_id} has no poll option at index {index}"
                )
            try:
                await option.click()
            except Exception as exc:
                raise BrowserUiError(
                    f"poll option {index} could not be clicked"
                ) from exc
            clicked.append(int(index))
        submit = await self._first_visible(POLL_SUBMIT_TEXT_SELECTORS)
        if submit is not None:
            try:
                text = (await submit.inner_text()).strip()
            except Exception:
                text = ""
            if POLL_SUBMIT_TEXT.match(text):
                try:
                    await submit.click()
                except Exception as exc:
                    raise BrowserUiError("poll vote button could not be clicked") from exc
        return clicked

    async def delete_messages(self, message_ids: Sequence[int]) -> list[int]:
        deleted: list[int] = []
        for message_id in message_ids:
            node = self._page.locator(self._message_selector(message_id)).first
            try:
                await node.wait_for(state="visible", timeout=self._timeout_ms)
            except Exception as exc:
                raise BrowserUiError(
                    f"message {message_id} is not visible for deletion"
                ) from exc
            await node.click(button="right")
            menu_item = await self._menu_item(DELETE_MENU_TEXT, "delete")
            await menu_item.click()
            confirm = await self._confirm_dialog()
            await confirm.click()
            deleted.append(int(message_id))
        return deleted

    async def _confirm_dialog(self) -> Any:
        for selector in CONFIRM_DIALOG_SELECTORS:
            locator = self._page.locator(selector)
            try:
                count = await locator.count()
            except Exception:
                continue
            for index in range(min(count, 10)):
                candidate = locator.nth(index)
                try:
                    if not await candidate.is_visible():
                        continue
                    text = (await candidate.inner_text()).strip()
                except Exception:
                    continue
                if DELETE_CONFIRM_TEXT.match(text):
                    return candidate
        raise BrowserUiError("Telegram Web delete confirmation not found")

    async def screenshot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        await self._page.screenshot(path=str(path), full_page=True)
