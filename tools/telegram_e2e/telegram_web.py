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
from dataclasses import dataclass, field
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

# Telegram Web K encodes outgoing messages with a virtual mid:
# ``mid = MESSAGE_ID_OFFSET + server_message_id``.  ``getServerMessageId.ts``
# in the Web K bundle converts it back with ``mid % 2**32``; ids in
# ``[2*offset, 3*offset)`` are ephemeral and map to 0.  The DOM attribute is
# therefore not the Bot API id until it is normalized; without that step a
# runner-reported id disagrees with the product database, message links and
# the real poll/moderation ids, and selectors built from a previously
# reported id stop matching after a Web K update.
MESSAGE_ID_OFFSET = 2 ** 32
EPHEMERAL_MESSAGE_ID_OFFSET = 2 * MESSAGE_ID_OFFSET
EPHEMERAL_MESSAGE_ID_LIMIT = 3 * MESSAGE_ID_OFFSET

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

# The media editor opens asynchronously after ``set_input_files`` and the send
# button lives inside it.  These containers are the editor's positive evidence;
# a missing one is a typed timeout, never an instant "button not found".
MEDIA_EDITOR_SELECTORS: tuple[str, ...] = (
    "[class*='popup-new-media']",
    "[class*='media-editor']",
    "[role='dialog']",
    "[class*='popup']",
)

MEDIA_CAPTION_SELECTORS: tuple[str, ...] = (
    "[class*='popup'] [contenteditable='true']",
    "[role='dialog'] [contenteditable='true']",
    ".media-editor [contenteditable='true']",
)

# Web K mounts the photo input behind its attach menu: setting the hidden
# composer input directly fires no editor on the current build.  The attach
# button opens a menu whose "Photo or Video" item raises a real file chooser.
ATTACH_BUTTON_SELECTORS: tuple[str, ...] = (
    "attach-menu-button",
    "[aria-label='Attach']",
    "[aria-label='Прикрепить']",
    ".attach-file",
    "[class*='attach-file']",
)

PHOTO_MENU_TEXT = re.compile(
    r"^\s*(photo or video|photo|video|фото или видео|фото|видео)\s*$",
    re.IGNORECASE,
)

# DOM-driven waits poll instead of one-shot lookups: Telegram Web renders its
# context menu, media editor and delete dialog a few frames after the click.
UI_POLL_INTERVAL_S = 0.1
UI_CONTROL_TIMEOUT_MS = 5000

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
    # Current Web K renders every real option with this stable data attribute;
    # the previous class-name guesses never matched a live poll.
    "[data-poll-option-idx]",
    "[class*='PollOption']",
    "[class*='poll-option']",
    "[class*='pollOption']",
)

POLL_SUBMIT_TEXT = re.compile(
    r"^\s*(vote|голосовать|проголосовать|submit|отправить)\s*$",
    re.IGNORECASE,
)

POLL_SUBMIT_SELECTORS: tuple[str, ...] = (
    "[class*='footerButton']",
    "[class*='poll-message-content'] button",
    "[class*='Poll'] button",
    "[class*='poll'] button",
)

POLL_VOTER_SELECTORS: tuple[str, ...] = (
    "[class*='avatarGroup'] [data-peer-id]",
    "[class*='pollVoters'] [data-peer-id]",
)

# A bot callback answer with ``show_alert`` opens a one-button confirmation
# popup that blocks the composer until it is acknowledged.  Only that exact
# shape is dismissed: the delete confirmation has two buttons and the media
# editor is not a confirmation popup, so neither is ever auto-clicked.
ALERT_POPUP_SELECTOR = ".popup-confirmation"
ALERT_BUTTON_SELECTORS: tuple[str, ...] = (
    ".popup-buttons button",
    "button.popup-button",
)
ALERT_OK_TEXT = re.compile(
    r"^\s*(ok|ок|okay|хорошо|понятно)\s*$",
    re.IGNORECASE,
)
ALERT_DISMISS_TIMEOUT_MS = 1500

# Deletion is only reported once the bubble is really gone from the loaded
# history.  Telegram Web keeps a stale bubble after the server accepted the
# delete; one bounded reload separates "UI is late" from "still there".
DELETE_VERIFY_TIMEOUT_MS = 4000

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
    let own = classes.includes('is-out')
      || classes.includes('own')
      || classes.includes('is-own')
      || classes.some((name) => name.toLowerCase() === 'own');
    // A grouped album puts data-mid on the inner album item; the outgoing
    // marker lives on its .bubble ancestor.  Walk up a few levels but stop at
    // the message list so an unrelated container can never mark it own.
    let ancestor = node;
    if (!own && classes.includes('album-item')) {
      for (let depth = 0; depth < 6 && !own && ancestor; depth += 1) {
        ancestor = ancestor.parentElement;
        if (!ancestor || !ancestor.classList) break;
        const parentClasses = Array.from(ancestor.classList);
        own = parentClasses.includes('is-out')
          || parentClasses.includes('own')
          || parentClasses.includes('is-own')
          || parentClasses.some((name) => name.toLowerCase() === 'own');
        if (parentClasses.includes('bubbles-group')
            || parentClasses.includes('bubbles-inner')) break;
      }
    }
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


def _menu_labels(text: str | None) -> list[str]:
    """Return the clickable labels of a menu item, without icons/shortcuts.

    Telegram Web K prefixes every context-menu item with an icon glyph (a
    private-use character on its own line) and may render a keyboard shortcut
    after a wide gap.  Matching only the first line therefore missed ``Reply``
    even while the item was visible.
    """
    labels: list[str] = []
    for line in str(text or "").splitlines():
        candidate = re.split(r"\s{2,}|\t", line, maxsplit=1)[0].strip()
        if not candidate:
            continue
        # Icon-only lines carry no alphanumeric characters; skip them.
        if not any(char.isalnum() for char in candidate):
            continue
        labels.append(candidate)
    return labels


def _file_input_selectors(multiple: bool | None) -> tuple[str, ...]:
    """Prefer the multi-file input for albums and the single one for a photo."""
    preferred: list[str] = []
    if multiple is True:
        preferred = [
            "input[type=file][multiple]",
            ".attach-file input[type=file][multiple]",
            "#column-center input[type=file][multiple]",
        ]
    elif multiple is False:
        preferred = [
            "input[type=file]:not([multiple])",
            ".attach-file input[type=file]:not([multiple])",
            "#column-center input[type=file]:not([multiple])",
        ]
    return tuple(preferred) + FILE_INPUT_SELECTORS


def normalize_message_mid(raw: Any) -> int | None:
    """Return the Bot API message id behind a Web K/Web A DOM message id.

    Telegram Web K virtualizes outgoing mids as ``2**32 + server_id`` and uses
    another range for ephemeral messages.  Normalizing here keeps a single
    id space across reads, cleanup, replies, polls and the product database;
    an ephemeral mid has no server id and is dropped instead of being guessed.
    """
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if EPHEMERAL_MESSAGE_ID_OFFSET <= value < EPHEMERAL_MESSAGE_ID_LIMIT:
        return None
    if value >= MESSAGE_ID_OFFSET:
        value %= MESSAGE_ID_OFFSET
    return value or None


def message_mid_variants(message_id: int | str) -> tuple[int, ...]:
    """Return the DOM attribute values that can carry ``message_id``.

    Accepts either the normalized id or a raw virtual mid and yields both
    spellings so a selector works before and after Web K changes its encoding.
    """
    value = normalize_message_mid(message_id)
    if value is None:
        return ()
    variants = {value, value + MESSAGE_ID_OFFSET}
    return tuple(sorted(variants))


@dataclass
class DeleteOutcome:
    """True result of a delete batch, verified against the live DOM."""

    deleted: list[int] = field(default_factory=list)
    remaining: list[int] = field(default_factory=list)
    unknown: list[int] = field(default_factory=list)
    reloaded: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "deleted": list(self.deleted),
            "not_deleted": list(self.remaining),
            "unknown": list(self.unknown),
            "reloaded": bool(self.reloaded),
        }


@dataclass
class PollVoteOutcome:
    """Result of selecting poll options, with the registration evidence."""

    selected: list[int] = field(default_factory=list)
    submitted: bool = False
    verified: bool = False
    evidence: str = "none"

    def as_dict(self) -> dict[str, Any]:
        return {
            "options": list(self.selected),
            "submitted": bool(self.submitted),
            "verified": bool(self.verified),
            "evidence": self.evidence,
        }


def parse_dom_messages(raw: Iterable[Any]) -> list[dict[str, Any]]:
    """Normalize raw DOM extraction into compact, de-duplicated records.

    Telegram nests wrappers that also carry a message id; the first occurrence
    (outermost node, document order) wins.  Invalid, ephemeral or non-positive
    ids are dropped rather than coerced.  Web K virtual mids are reduced to
    their server id so the reported id matches the Bot API/product id space.
    """
    seen: set[int] = set()
    result: list[dict[str, Any]] = []
    for item in raw or ():
        if not isinstance(item, dict):
            continue
        message_id = normalize_message_mid(item.get("id"))
        if message_id is None or message_id in seen:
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

    async def reload(self) -> None:
        """Reload the current canonical chat page.

        Web K can keep the chat list (or an empty center pane) after a
        hash-only navigation even though the URL is already canonical; a real
        reload is the documented recovery for that state.
        """
        try:
            await self._page.reload(
                wait_until="domcontentloaded", timeout=self._timeout_ms
            )
        except Exception as exc:
            raise BrowserUnavailable(
                "Telegram Web could not be reloaded "
                f"({type(exc).__name__})"
            ) from exc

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

    async def _require_visible(
        self,
        selectors: Iterable[str],
        what: str,
        *,
        timeout_ms: int | None = None,
    ) -> Any:
        """Wait (bounded) for one visible control, then fail with a typed error.

        Telegram Web renders controls asynchronously.  A one-shot lookup turns a
        normal paint delay into a bogus UI failure, so the default is a short
        bounded wait instead of a single DOM snapshot.
        """
        if timeout_ms is None:
            timeout_ms = min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS)
        return await self._wait_for_visible(
            selectors, what=what, timeout_ms=timeout_ms
        )

    async def _wait_for_visible(
        self,
        selectors: Iterable[str],
        *,
        what: str,
        timeout_ms: int,
    ) -> Any:
        timeout = max(1, int(timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            locator = await self._first_visible(selectors)
            if locator is not None:
                return locator
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))
        raise BrowserUiError(
            f"Telegram Web control not found: {what} (waited {timeout} ms)"
        )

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
        # A bot callback alert (``show_alert``) stays open over the composer
        # after an inline-button click; dismissing it is bounded and a no-op
        # when no such popup exists.
        await self.dismiss_alert_popup()
        composer = await self._composer()
        try:
            await composer.click(timeout=UI_CONTROL_TIMEOUT_MS)
        except Exception:
            if not await self.dismiss_alert_popup():
                raise
            composer = await self._composer()
            await composer.click(timeout=UI_CONTROL_TIMEOUT_MS)
        await composer.fill(text)
        await composer.press("Enter")

    async def dismiss_alert_popup(
        self, *, timeout_ms: int = ALERT_DISMISS_TIMEOUT_MS
    ) -> bool:
        """Dismiss a one-button Telegram alert popup, bounded and typed.

        The callback-answer alert renders as ``.popup-confirmation`` with one
        ``OK`` button and intercepts every pointer event, which made the next
        ``send`` time out with a network error.  Anything that is not exactly
        that shape (delete confirmation, media editor, poll editor) is left
        untouched: clicking an unrelated button is worse than the alert.
        """
        timeout = max(1, int(timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        dismissed = False
        while True:
            button = await self._alert_ok_button()
            if button is not None:
                try:
                    await button.click(timeout=UI_CONTROL_TIMEOUT_MS)
                except Exception:
                    return dismissed
                dismissed = True
                # A second stacked alert is possible; the deadline bounds it.
                continue
            if dismissed:
                return True
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))

    async def _alert_ok_button(self) -> Any:
        containers = self._page.locator(ALERT_POPUP_SELECTOR)
        try:
            count = await containers.count()
        except Exception:
            return None
        for index in range(min(count, 5)):
            container = containers.nth(index)
            try:
                if not await container.is_visible():
                    continue
            except Exception:
                continue
            for selector in ALERT_BUTTON_SELECTORS:
                buttons = container.locator(selector)
                try:
                    button_count = await buttons.count()
                except Exception:
                    continue
                if button_count != 1:
                    continue
                button = buttons.first
                try:
                    label = await self._element_text(button)
                except Exception:
                    continue
                if ALERT_OK_TEXT.match(label):
                    return button
        return None

    @staticmethod
    async def _element_text(locator: Any) -> str:
        """Read a label without trusting ``inner_text`` on popup containers."""
        for reader in ("text_content", "inner_text"):
            method = getattr(locator, reader, None)
            if method is None:
                continue
            try:
                value = await method()
            except Exception:
                continue
            if isinstance(value, str):
                text = re.sub(r"\s+", " ", value).strip()
                if text:
                    return text
        return ""

    async def _file_input(self, *, multiple: bool | None = None) -> Any:
        selectors = _file_input_selectors(multiple)
        timeout = max(1, int(self._timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            for selector in selectors:
                locator = self._page.locator(selector)
                try:
                    if await locator.count() > 0:
                        return locator.first
                except Exception:
                    continue
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))
        raise BrowserUiError(
            "Telegram Web file input not found "
            f"(waited {timeout} ms)"
        )

    async def _confirm_media(self, caption: str | None) -> None:
        timeout = max(1, int(self._timeout_ms))
        # The editor must exist before a caption can be typed into it; requiring
        # the send button first used to fail on the very first frame.
        await self._wait_for_visible(
            MEDIA_EDITOR_SELECTORS, what="media editor", timeout_ms=timeout
        )
        if caption:
            caption_box = await self._first_visible(MEDIA_CAPTION_SELECTORS)
            if caption_box is None:
                caption_box = await self._wait_for_visible(
                    MEDIA_CAPTION_SELECTORS,
                    what="media caption field",
                    timeout_ms=min(timeout, UI_CONTROL_TIMEOUT_MS),
                )
            await caption_box.fill(caption)
        confirm = await self._wait_for_visible(
            MEDIA_CONFIRM_SELECTORS, what="media send button",
            timeout_ms=timeout,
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
        if not await self._send_via_file_chooser(resolved):
            # Adapter fake or a page without Playwright's file-chooser bridge:
            # use the hidden input directly.  The live Web K path above is the
            # one that actually opens the media editor.
            upload = await self._file_input(multiple=len(resolved) > 1)
            await upload.set_input_files(resolved)
        await self._confirm_media(caption)

    async def _send_via_file_chooser(
        self, resolved: Sequence[str]
    ) -> bool:
        """Open the attach menu and upload through the real file chooser.

        Returns ``False`` when the page exposes no ``expect_file_chooser``
        (unit-test fakes); a failure on a real page stays a typed UI error.
        """
        page = self._page
        expect = getattr(page, "expect_file_chooser", None)
        if expect is None:
            return False
        timeout = max(1, int(self._timeout_ms))
        item = await self._find_menu_item(PHOTO_MENU_TEXT)
        if item is None:
            item = await self._open_attach_photo_menu(timeout)
        try:
            async with expect(timeout=timeout) as info:
                await item.click(
                    timeout=max(1, min(timeout, UI_CONTROL_TIMEOUT_MS))
                )
            chooser = await info.value
            await chooser.set_files(list(resolved))
        except BrowserUiError:
            raise
        except Exception as exc:
            raise BrowserUiError(
                "Telegram Web media file chooser did not open "
                f"(waited {timeout} ms)"
            ) from exc
        return True

    async def _open_attach_photo_menu(self, timeout: int) -> Any:
        """Click Attach (at most twice) and wait for the photo menu item."""
        for _attempt in range(2):
            attach = await self._require_visible(
                ATTACH_BUTTON_SELECTORS, "attach button", timeout_ms=timeout
            )
            try:
                await attach.click(
                    timeout=max(1, min(timeout, UI_CONTROL_TIMEOUT_MS))
                )
            except Exception as exc:
                raise BrowserUiError(
                    "Telegram Web attach button could not be clicked"
                ) from exc
            try:
                return await self._menu_item(
                    PHOTO_MENU_TEXT,
                    "photo or video",
                    timeout_ms=min(timeout, UI_CONTROL_TIMEOUT_MS),
                )
            except BrowserUiError:
                # The attach click may have only closed a menu that was left
                # open by a previous failure; one bounded retry is enough.
                continue
        raise BrowserUiError(
            "Telegram Web attach menu has no photo item "
            f"(waited {timeout} ms)"
        )

    async def start_reply(self, message_id: int) -> None:
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for reply"
            ) from exc
        try:
            await node.click(
                button="right",
                timeout=max(1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS)),
            )
        except Exception as exc:
            raise BrowserUiError(
                "Telegram Web context menu could not be opened for message "
                f"{message_id}"
            ) from exc
        item = await self._menu_item(REPLY_MENU_TEXT, "reply")
        try:
            await item.click(
                timeout=max(1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS))
            )
        except Exception as exc:
            raise BrowserUiError(
                "Telegram Web reply menu item could not be clicked"
            ) from exc

    def _message_selector(self, message_id: int) -> str:
        variants = message_mid_variants(message_id) or (int(message_id),)
        return ", ".join(
            f'[data-mid="{value}"], [data-message-id="{value}"]'
            for value in variants
        )

    async def _menu_item(
        self,
        pattern: re.Pattern[str],
        what: str,
        *,
        timeout_ms: int | None = None,
    ) -> Any:
        """Wait (bounded) for a context-menu item whose label matches."""
        timeout = max(1, int(self._timeout_ms if timeout_ms is None else timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            item = await self._find_menu_item(pattern)
            if item is not None:
                return item
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))
        raise BrowserUiError(
            "Telegram Web context menu item not found: "
            f"{what} (waited {timeout} ms)"
        )

    async def _find_menu_item(self, pattern: re.Pattern[str]) -> Any:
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
                label = _menu_labels(text)
                if any(pattern.match(item) for item in label):
                    return candidate
        return None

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
        await self.dismiss_alert_popup()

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
            await self.dismiss_alert_popup()
            return
        raise BrowserUiError(
            f"no inline button with the exact label {wanted!r}"
        )

    async def vote_poll(
        self, message_id: int, indexes: Sequence[int]
    ) -> PollVoteOutcome:
        """Vote in a real Telegram Web poll and verify the vote registered.

        Current Web K renders each option as ``[data-poll-option-idx="N"]``;
        selecting options only marks them and the vote is sent by the footer
        ``Vote`` control.  The old path clicked class-name guesses and never
        submitted, so a live poll reported "has no poll option".  Registration
        is proven by the voter avatar carrying the signed-in account id or by
        an option gaining a count/percentage it did not have before.
        """
        node = self._page.locator(self._message_selector(message_id)).first
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for poll voting"
            ) from exc
        before: dict[int, str] = {}
        selected: list[int] = []
        # A poll the account already voted in shows its avatar before this
        # call; that pre-existing mark cannot prove the new vote registered.
        voters_before = await self._poll_voter_ids(node)
        for index in indexes:
            option = await self._poll_option(node, message_id, int(index))
            before[int(index)] = await self._element_text(option)
            target = option.locator("[class*='clickableArea']")
            try:
                clickable = (
                    target.first if await target.count() > 0 else option
                )
                await clickable.click(timeout=UI_CONTROL_TIMEOUT_MS)
            except Exception as exc:
                raise BrowserUiError(
                    f"poll option {index} could not be clicked"
                ) from exc
            selected.append(int(index))
        submit = await self._poll_submit(node)
        submitted = False
        if submit is not None:
            try:
                await submit.click(timeout=UI_CONTROL_TIMEOUT_MS)
                submitted = True
            except Exception as exc:
                raise BrowserUiError(
                    "poll vote button could not be clicked"
                ) from exc
        verified, evidence = await self._await_vote_registered(
            node, message_id, before, voters_before
        )
        return PollVoteOutcome(
            selected=selected,
            submitted=submitted or verified,
            verified=verified,
            evidence=evidence,
        )

    async def _poll_option(
        self, node: Any, message_id: int, index: int
    ) -> Any:
        for selector in POLL_OPTION_SELECTORS:
            candidates = node.locator(selector)
            try:
                count = await candidates.count()
            except Exception:
                continue
            for position in range(min(count, 30)):
                candidate = candidates.nth(position)
                try:
                    if selector == POLL_OPTION_SELECTORS[0]:
                        raw = await candidate.get_attribute(
                            "data-poll-option-idx"
                        )
                        if str(raw) != str(index):
                            continue
                    elif position != index:
                        continue
                    if not await candidate.is_visible():
                        continue
                except Exception:
                    continue
                return candidate
        raise BrowserUiError(
            f"message {message_id} has no poll option at index {index}"
        )

    async def _poll_submit(self, node: Any, *, timeout_ms: int | None = None) -> Any:
        """Wait (bounded) for the poll's Vote control, else return ``None``.

        An older single-choice build submits on the option click and has no
        separate control; that state is verified by the outcome polling.
        """
        timeout = max(
            1,
            int(
                min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS)
                if timeout_ms is None
                else timeout_ms
            ),
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            for selector in POLL_SUBMIT_SELECTORS:
                candidates = node.locator(selector)
                try:
                    count = await candidates.count()
                except Exception:
                    continue
                for position in range(min(count, 5)):
                    candidate = candidates.nth(position)
                    try:
                        if not await candidate.is_visible():
                            continue
                        label = await self._element_text(candidate)
                    except Exception:
                        continue
                    if POLL_SUBMIT_TEXT.match(label):
                        return candidate
            remaining = deadline - loop.time()
            if remaining <= 0:
                return None
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))

    async def _await_vote_registered(
        self,
        node: Any,
        message_id: int,
        before: dict[int, str],
        voters_before: set[int] | None = None,
    ) -> tuple[bool, str]:
        own_id = await self._own_user_id()
        prior = voters_before or set()
        already_marked = own_id is not None and own_id in prior
        timeout = max(1, int(self._timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + min(timeout, DELETE_VERIFY_TIMEOUT_MS) / 1000.0
        while True:
            if (
                own_id is not None
                and not already_marked
                and own_id in await self._poll_voter_ids(node)
            ):
                return True, "voter_avatar"
            for index, previous in before.items():
                try:
                    option = await self._poll_option(node, message_id, index)
                    current = await self._element_text(option)
                except BrowserUiError:
                    continue
                if self._grew_a_count(previous, current):
                    return True, "option_count"
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False, "none"
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))

    @staticmethod
    def _grew_a_count(before: str, after: str) -> bool:
        """True when the option now shows a number it did not show before."""
        if not after or after == before:
            return False
        suffix = after[len(before):] if before and after.startswith(before) else after
        return bool(re.search(r"\d", suffix))

    async def _poll_voter_ids(self, node: Any) -> set[int]:
        voters: set[int] = set()
        for selector in POLL_VOTER_SELECTORS:
            candidates = node.locator(selector)
            try:
                count = await candidates.count()
            except Exception:
                continue
            for position in range(min(count, 20)):
                candidate = candidates.nth(position)
                try:
                    raw = await candidate.get_attribute("data-peer-id")
                    value = int(str(raw))
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    voters.add(value)
        return voters

    async def _own_user_id(self) -> int | None:
        try:
            payload = await self.read_identity()
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        try:
            value = int(payload.get("userId"))
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    async def delete_messages(
        self, message_ids: Sequence[int]
    ) -> DeleteOutcome:
        """Delete outgoing messages and report what is actually gone.

        Each id is located explicitly (scrolled into view first), the delete
        confirmation is clicked, and the resulting bubble presence is polled.
        A stale DOM is reloaded once.  An id that cannot be located in the
        loaded history is reported as ``unknown``, never as deleted: claiming
        a removal that is still visible was the original defect.
        """
        requested = [int(message_id) for message_id in message_ids]
        outcome = DeleteOutcome()
        if not requested:
            return outcome
        touched: list[int] = []
        for message_id in requested:
            try:
                node = await self._locate_message(message_id)
            except BrowserUiError:
                outcome.unknown.append(message_id)
                continue
            try:
                await node.click(
                    button="right",
                    timeout=max(1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS)),
                )
            except Exception as exc:
                # The node can be attached but off the scrollable viewport;
                # bringing it into view once recovers the original failure.
                try:
                    await self._scroll_to_message(node)
                    await node.click(
                        button="right",
                        timeout=max(
                            1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS)
                        ),
                    )
                except Exception:
                    raise BrowserUiError(
                        "Telegram Web context menu could not be opened for "
                        f"message {message_id}"
                    ) from exc
            menu_item = await self._menu_item(DELETE_MENU_TEXT, "delete")
            try:
                await menu_item.click(
                    timeout=max(1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS))
                )
            except Exception as exc:
                raise BrowserUiError(
                    "Telegram Web delete menu item could not be clicked"
                ) from exc
            confirm = await self._confirm_dialog()
            try:
                await confirm.click(timeout=UI_CONTROL_TIMEOUT_MS)
            except Exception as exc:
                raise BrowserUiError(
                    f"Telegram Web delete confirmation for {message_id} "
                    "could not be clicked"
                ) from exc
            touched.append(message_id)
            await self._wait_confirm_dialog_closed()
        deleted, remaining = await self._verify_absent(touched)
        if remaining:
            reloaded = await self._reload_once()
            outcome.reloaded = reloaded
            if reloaded:
                deleted, remaining = await self._verify_absent(touched)
        outcome.deleted = deleted
        outcome.remaining = remaining
        return outcome

    async def _locate_message(self, message_id: int) -> Any:
        node = self._page.locator(self._message_selector(message_id)).first
        locate_timeout = max(1, min(self._timeout_ms, UI_CONTROL_TIMEOUT_MS))
        try:
            await node.wait_for(state="attached", timeout=locate_timeout)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not in the loaded Telegram Web history"
            ) from exc
        await self._scroll_to_message(node)
        try:
            await node.wait_for(state="visible", timeout=self._timeout_ms)
        except Exception as exc:
            raise BrowserUiError(
                f"message {message_id} is not visible for deletion"
            ) from exc
        return node

    async def _scroll_to_message(self, node: Any) -> None:
        scroller = getattr(node, "scroll_into_view_if_needed", None)
        if scroller is None:
            return
        try:
            await scroller(timeout=UI_CONTROL_TIMEOUT_MS)
        except Exception:
            # A virtualized list may refuse the scroll while it is moving; the
            # following visibility wait/click remains the real gate.
            return

    async def _wait_confirm_dialog_closed(self, timeout_ms: int = 2000) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(1, timeout_ms) / 1000.0
        while True:
            if await self._find_confirm_dialog() is None:
                return
            remaining = deadline - loop.time()
            if remaining <= 0:
                return
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))

    async def _present_ids(self, ids: Iterable[int]) -> set[int]:
        wanted = {int(value) for value in ids}
        if not wanted:
            return set()
        records = await self.get_dom_messages(limit=0)
        return {record["id"] for record in records} & wanted

    async def _verify_absent(
        self, ids: Sequence[int]
    ) -> tuple[list[int], list[int]]:
        ordered = list(dict.fromkeys(int(value) for value in ids))
        if not ordered:
            return [], []
        loop = asyncio.get_running_loop()
        deadline = loop.time() + DELETE_VERIFY_TIMEOUT_MS / 1000.0
        present = await self._present_ids(ordered)
        while present:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))
            present = await self._present_ids(ordered)
        deleted = [value for value in ordered if value not in present]
        return deleted, sorted(present)

    async def _reload_once(self) -> bool:
        reloader = getattr(self._page, "reload", None)
        if not callable(reloader):
            return False
        try:
            await reloader()
        except Exception:
            return False
        return True

    async def _confirm_dialog(self, *, timeout_ms: int | None = None) -> Any:
        timeout = max(1, int(self._timeout_ms if timeout_ms is None else timeout_ms))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000.0
        while True:
            found = await self._find_confirm_dialog()
            if found is not None:
                return found
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(UI_POLL_INTERVAL_S, remaining))
        raise BrowserUiError(
            "Telegram Web delete confirmation not found "
            f"(waited {timeout} ms)"
        )

    async def _find_confirm_dialog(self) -> Any:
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
                if any(
                    DELETE_CONFIRM_TEXT.match(label)
                    for label in _menu_labels(text)
                ):
                    return candidate
        return None

    async def screenshot(self, path: Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._page.screenshot(
                path=str(target),
                full_page=True,
                timeout=self._timeout_ms,
                animations="disabled",
            )
        except Exception:
            # A hung context menu can make a full-page capture time out; a
            # viewport capture is still a useful diagnostic.  If this also
            # fails the typed error below is raised by the caller.
            await self._page.screenshot(
                path=str(target),
                full_page=False,
                timeout=self._timeout_ms,
                animations="disabled",
            )
        try:
            written = target.is_file() and target.stat().st_size > 0
        except OSError:
            written = False
        if not written:
            raise BrowserUiError("Telegram Web screenshot was not written")
