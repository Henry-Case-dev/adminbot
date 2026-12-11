"""Composable Telegram E2E primitives for the canonical test chat.

Every public primitive returns compact structured data and never logs the
message body, session path or API credentials.  The runner accepts any object
with Telethon's relevant async methods, which keeps the primitives testable
without installing Telethon or touching the network.
"""
from __future__ import annotations

import asyncio
import inspect
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from tools.telegram_e2e.client import (
    UserInfo,
    _import_telethon,
    retry_flood_wait,
)
from tools.telegram_e2e.errors import (
    CleanupRefused,
    NotAuthorized,
    ScenarioError,
    TelegramE2EError,
    WaitTimeout,
)
from tools.telegram_e2e.safety import TEST_CHAT_ID, assert_test_chat


@dataclass(frozen=True)
class MessageRecord:
    """Compact view of a Telegram message.

    ``raw`` is retained for follow-up operations (click/edit/delete) but is
    excluded from ``repr`` and from :meth:`as_dict`, so ordinary logs never
    contain a full private payload.
    """

    message_id: int | None
    date: str | None
    media_kind: str
    text: str | None
    sender_id: int | None
    chat_id: int | None
    raw: Any = field(default=None, repr=False, compare=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "date": self.date,
            "media_kind": self.media_kind,
            "text": self.text,
            "sender_id": self.sender_id,
            "chat_id": self.chat_id,
        }


def _get(obj: Any, name: str, default: Any = None) -> Any:
    try:
        return getattr(obj, name, default)
    except Exception:
        return default


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    return str(value)


def _sender_id(message: Any) -> int | None:
    value = _get(message, "sender_id")
    if value is None:
        from_id = _get(message, "from_id")
        value = _get(from_id, "user_id")
    if value is None:
        peer_id = _get(message, "peer_id")
        value = _get(peer_id, "user_id")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _message_text(message: Any) -> str | None:
    value = _get(message, "message")
    if value is None:
        value = _get(message, "text")
    return value if isinstance(value, str) else None


def _media_kind(message: Any) -> str:
    if _get(message, "photo") is not None:
        return "photo"
    if _get(message, "video") is not None:
        return "video"
    if _get(message, "voice") is not None:
        return "voice"
    if _get(message, "gif") is not None:
        return "gif"
    if _get(message, "sticker") is not None:
        return "sticker"
    if _get(message, "audio") is not None:
        return "audio"
    if _get(message, "poll") is not None:
        return "poll"
    media = _get(message, "media")
    if media is not None and type(media).__name__ == "MessageMediaPoll":
        return "poll"
    if _get(message, "document") is not None:
        return "document"
    return "text" if _message_text(message) else "none"


def _record(message: Any, chat_id: int) -> MessageRecord:
    return MessageRecord(
        message_id=_get(message, "id"),
        date=_iso(_get(message, "date")),
        media_kind=_media_kind(message),
        text=_message_text(message),
        sender_id=_sender_id(message),
        chat_id=_get(message, "chat_id", chat_id),
        raw=message,
    )


def _compact_value(value: Any) -> Any:
    if isinstance(value, MessageRecord):
        return value.as_dict()
    if isinstance(value, (list, tuple)):
        return [_compact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _compact_value(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    as_dict = getattr(value, "as_dict", None)
    if callable(as_dict):
        return as_dict()
    return {"type": type(value).__name__}


def _validate_file(value: str | Path) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"file does not exist: {path}")
    return str(path)


class TelegramRunner:
    """Thin async wrapper around Telethon's client for one test chat."""

    def __init__(
        self,
        client: Any,
        chat_id: int | str | None = TEST_CHAT_ID,
        *,
        max_flood_retries: int = 2,
        max_flood_wait_seconds: float = 60.0,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        # Safety is checked before the runner can issue any external action.
        self.chat_id = assert_test_chat(chat_id)
        self.client = client
        self.max_flood_retries = max_flood_retries
        self.max_flood_wait_seconds = max_flood_wait_seconds
        self.sleep = sleep
        self.clock = clock
        self._me: UserInfo | None = None

    async def _call(self, operation: Callable[[], Any]) -> Any:
        return await retry_flood_wait(
            operation,
            max_retries=self.max_flood_retries,
            max_wait_seconds=self.max_flood_wait_seconds,
            sleep=self.sleep,
        )

    async def whoami(self) -> UserInfo:
        if self._me is None:
            me = await self._call(lambda: self.client.get_me())
            if me is None:
                raise NotAuthorized("Telegram returned no authorized user")
            user_id = _get(me, "id")
            if user_id is None:
                raise NotAuthorized(
                    "Telegram returned an authorized user without an id"
                )
            username = _get(me, "username")
            first_name = _get(me, "first_name")
            last_name = _get(me, "last_name")
            display_name = " ".join(
                part for part in (first_name, last_name) if part
            ) or (username or str(user_id))
            self._me = UserInfo(
                user_id=int(user_id),
                username=username,
                first_name=first_name,
                last_name=last_name,
                display_name=display_name,
            )
        return self._me

    async def me_id(self) -> int:
        return (await self.whoami()).user_id

    def _record(self, message: Any) -> MessageRecord:
        if message is None:
            raise TelegramE2EError("Telegram returned no message")
        return _record(message, self.chat_id)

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
        kwargs: dict[str, Any] = {}
        if reply_to is not None:
            kwargs["reply_to"] = reply_to
        if parse_mode is not None:
            kwargs["parse_mode"] = parse_mode
        if link_preview is not None:
            kwargs["link_preview"] = link_preview
        result = await self._call(
            lambda: self.client.send_message(self.chat_id, text, **kwargs)
        )
        return self._record(result)

    async def _send_file(
        self,
        file: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
        force_document: bool = False,
        voice_note: bool = False,
        supports_streaming: bool | None = None,
    ) -> MessageRecord:
        path = _validate_file(file)
        kwargs: dict[str, Any] = {"force_document": force_document}
        if caption is not None:
            kwargs["caption"] = caption
        if reply_to is not None:
            kwargs["reply_to"] = reply_to
        if voice_note:
            kwargs["voice_note"] = True
        if supports_streaming is not None:
            kwargs["supports_streaming"] = supports_streaming
        result = await self._call(
            lambda: self.client.send_file(self.chat_id, path, **kwargs)
        )
        record = self._record(result)
        return record

    async def send_photo(
        self,
        photo: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> MessageRecord:
        return await self._send_file(
            photo, caption=caption, reply_to=reply_to, force_document=False
        )

    async def send_video(
        self,
        video: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> MessageRecord:
        return await self._send_file(
            video,
            caption=caption,
            reply_to=reply_to,
            force_document=False,
            supports_streaming=True,
        )

    async def send_document(
        self,
        document: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> MessageRecord:
        return await self._send_file(
            document, caption=caption, reply_to=reply_to, force_document=True
        )

    async def send_voice(
        self,
        voice: str | Path,
        *,
        caption: str | None = None,
        reply_to: int | None = None,
    ) -> MessageRecord:
        return await self._send_file(
            voice,
            caption=caption,
            reply_to=reply_to,
            force_document=False,
            voice_note=True,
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
        paths = [_validate_file(file) for file in files]
        kwargs: dict[str, Any] = {}
        if caption is not None:
            kwargs["caption"] = caption
        if reply_to is not None:
            kwargs["reply_to"] = reply_to
        result = await self._call(
            lambda: self.client.send_file(self.chat_id, paths, **kwargs)
        )
        if not isinstance(result, list):
            result = [result]
        return [self._record(message) for message in result]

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
            if text is not None and caption is not None:
                raise ValueError("use text or caption, not both, for media replies")
            media_caption = caption if caption is not None else text
            return await self._send_file(
                value,
                caption=media_caption,
                reply_to=message_id,
                force_document=(kind == "document"),
                voice_note=(kind == "voice"),
                supports_streaming=(kind == "video"),
            )
        if text is None:
            raise ValueError("reply_to needs text or a media payload")
        return await self.send_text(
            text,
            reply_to=message_id,
            parse_mode=parse_mode,
            link_preview=link_preview,
        )

    async def edit_message(
        self,
        message_id: int,
        *,
        text: str | None = None,
        caption: str | None = None,
        parse_mode: str | None = None,
        link_preview: bool | None = None,
    ) -> MessageRecord:
        if text is None and caption is None:
            raise ValueError("edit_message needs text or caption")
        value = text if text is not None else caption
        kwargs: dict[str, Any] = {}
        if parse_mode is not None:
            kwargs["parse_mode"] = parse_mode
        if link_preview is not None:
            kwargs["link_preview"] = link_preview
        result = await self._call(
            lambda: self.client.edit_message(
                self.chat_id, message_id, value, **kwargs
            )
        )
        return self._record(result)

    async def click_inline_button(
        self,
        message_id: int,
        button_index: int = 0,
    ) -> dict[str, Any]:
        """Press one inline button by its flat index across all rows.

        Telethon exposes ``Message.buttons`` as ``list[list[MessageButton]]``
        while ``Message.click(i=N)`` addresses buttons by a single flat index
        across every row (its internal ``_buttons_flat``).  We therefore
        validate and pass the total-button index, never a row index.
        """
        record = await self.get_message(message_id)
        if record is None:
            raise ScenarioError("message not found for inline button click")
        buttons = _get(record.raw, "buttons")
        if not buttons:
            raise ScenarioError("message has no inline buttons")
        if isinstance(button_index, bool) or not isinstance(button_index, int):
            raise ScenarioError("button index must be a non-negative integer")
        if button_index < 0:
            raise ScenarioError("button index must be a non-negative integer")
        rows = list(buttons)
        total = 0
        for row in rows:
            if not isinstance(row, (list, tuple)):
                raise ScenarioError(
                    "message buttons are not the Telethon list-of-rows shape"
                )
            total += len(row)
        if total == 0:
            raise ScenarioError("message has no inline buttons")
        if button_index >= total:
            raise ScenarioError(
                f"button index {button_index} is out of range: message has "
                f"{total} button(s) across {len(rows)} row(s)"
            )
        click = _get(record.raw, "click")
        if not callable(click):
            raise ScenarioError("message does not support button clicks")
        result = await self._call(lambda: click(i=button_index))
        return {
            "message_id": message_id,
            "button_index": button_index,
            "clicked": result is not None,
            "result": _compact_value(result),
        }

    def _build_send_vote_request(
        self, peer: Any, message_id: int, options: list[bytes]
    ) -> Any:
        telethon = _import_telethon()
        request_cls = telethon.tl.functions.messages.SendVoteRequest
        # Defence in depth for ``Vector<bytes>``: never let an answer index
        # reach the request, where Telethon would fail with TypeError.
        if not all(isinstance(option, bytes) for option in options):
            raise ScenarioError(
                "poll options must be encoded bytes before SendVoteRequest"
            )
        return request_cls(peer=peer, msg_id=message_id, options=options)

    @staticmethod
    def _poll_option_bytes(poll: Any, indexes: list[int]) -> list[bytes]:
        """Resolve poll answer indexes to the ``bytes`` Telethon needs.

        ``messages.SendVoteRequest.options`` is ``Vector<bytes>``; each entry
        is ``PollAnswer.option`` (the server-side option token), not the
        answer position.
        """
        answers = _get(_get(poll, "poll"), "answers")
        if not answers:
            raise ScenarioError("message has no poll or poll answers")
        total = len(answers)
        for index in indexes:
            if index >= total:
                raise ScenarioError(
                    f"poll option index {index} is out of range: "
                    f"poll has {total} answer(s)"
                )
        encoded: list[bytes] = []
        for index in indexes:
            option = _get(answers[index], "option")
            if isinstance(option, bytes):
                encoded.append(option)
            elif isinstance(option, bytearray):
                encoded.append(bytes(option))
            elif isinstance(option, str):
                encoded.append(option.encode("utf-8"))
            else:
                raise ScenarioError(
                    "poll answer does not expose the option bytes Telethon needs"
                )
        return encoded

    async def retract_vote(self, message_id: int) -> dict[str, Any]:
        """Retraction is only implemented by the Telegram Web browser runner.

        The MTProto transport is retired (there is no login path); fail as a
        typed bad request instead of an AttributeError if an old caller still
        asks this gateway for a poll retraction.
        """
        raise ScenarioError(
            "poll retraction requires the Telegram Web browser runner"
        )

    async def vote_poll(
        self,
        message_id: int,
        options: list[int] | tuple[int, ...],
    ) -> dict[str, Any]:
        """Vote in a native poll using the answers' real ``bytes`` options."""
        normalized = [int(option) for option in options]
        if not normalized:
            raise ValueError("poll vote needs at least one option")
        if any(option < 0 for option in normalized):
            raise ValueError("poll option indexes must be non-negative")
        if len(set(normalized)) != len(normalized):
            raise ValueError("poll option indexes must be unique")
        record = await self.get_message(message_id)
        if record is None:
            raise ScenarioError("message not found for poll vote")
        option_bytes = self._poll_option_bytes(_get(record.raw, "poll"), normalized)
        peer = await self._call(
            lambda: self.client.get_input_entity(self.chat_id)
        )
        request = self._build_send_vote_request(peer, message_id, option_bytes)
        await self._call(lambda: self.client(request))
        return {
            "message_id": message_id,
            "options": normalized,
            "voted": True,
        }

    async def get_messages(
        self,
        *,
        limit: int | None = 20,
        ids: int | list[int] | None = None,
        search: str | None = None,
    ) -> list[MessageRecord]:
        kwargs: dict[str, Any] = {}
        if limit is not None:
            kwargs["limit"] = limit
        if ids is not None:
            kwargs["ids"] = ids
        if search is not None:
            kwargs["search"] = search
        result = await self._call(
            lambda: self.client.get_messages(self.chat_id, **kwargs)
        )
        if result is None:
            return []
        if isinstance(result, list):
            messages = result
        else:
            messages = [result]
        return [self._record(message) for message in messages]

    async def get_message(self, message_id: int) -> MessageRecord | None:
        records = await self.get_messages(ids=message_id, limit=1)
        for record in records:
            if record.message_id == message_id:
                return record
        return records[0] if records else None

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
        me = await self.me_id() if from_self is not None else None
        deadline = self.clock() + timeout
        while True:
            records = await self.get_messages(limit=limit)
            for record in reversed(records):
                if since_id is not None and (record.message_id or 0) <= since_id:
                    continue
                if from_self is not None:
                    is_self = record.sender_id == me
                    if is_self != from_self:
                        continue
                if query is not None:
                    haystack = (record.text or "").casefold()
                    if query.casefold() not in haystack:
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
                raise WaitTimeout(
                    f"no matching message within {timeout:.1f}s"
                )
            await self.sleep(min(poll_interval, remaining))

    async def delete_own_messages(
        self,
        message_ids: list[int] | tuple[int, ...],
        *,
        revoke: bool = True,
        full_wipe: bool = False,
    ) -> list[int]:
        ids = [int(message_id) for message_id in message_ids]
        if not ids:
            return []
        records = await self.get_messages(ids=ids, limit=len(ids))
        by_id = {
            record.message_id: record
            for record in records
            if record.message_id is not None
        }
        me = await self.me_id()
        foreign = [
            message_id
            for message_id in ids
            if message_id in by_id and by_id[message_id].sender_id != me
        ]
        if foreign:
            raise ScenarioError(
                "refusing to delete messages not sent by the test account"
            )
        to_delete = [message_id for message_id in ids if message_id in by_id]
        if not to_delete:
            return []
        if not full_wipe:
            raise CleanupRefused(
                "cleanup preserves product messages; deleting test requests, "
                "answers, photos, attachments, polls or results needs an "
                "explicit full-wipe issued under a separate owner instruction"
            )
        await self._call(
            lambda: self.client.delete_messages(
                self.chat_id, to_delete, revoke=revoke
            )
        )
        return to_delete

    async def delete_last_own(
        self, limit: int = 20, *, full_wipe: bool = False
    ) -> list[int]:
        if limit <= 0:
            raise ValueError("limit must be > 0")
        records = await self.get_messages(limit=limit)
        me = await self.me_id()
        ids = [
            record.message_id
            for record in records
            if record.message_id is not None and record.sender_id == me
        ]
        return await self.delete_own_messages(ids, full_wipe=full_wipe)


@dataclass
class Step:
    name: str
    action: Callable[[TelegramRunner, dict[str, Any]], Awaitable[Any]]
    save_as: str | None = None


@dataclass
class StepResult:
    name: str
    ok: bool
    duration_ms: int
    value: Any = None
    error_type: str | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "duration_ms": self.duration_ms,
            "value": self.value,
            "error_type": self.error_type,
            "error": self.error,
        }


@dataclass
class ScenarioResult:
    name: str
    steps: list[StepResult]
    context: dict[str, Any]

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "steps": [step.as_dict() for step in self.steps],
        }


class Scenario:
    """A named, ordered set of runner steps with a shared context."""

    def __init__(
        self,
        name: str,
        steps: list[Step],
        *,
        stop_on_error: bool = True,
    ):
        self.name = name
        self.steps = steps
        self.stop_on_error = stop_on_error

    async def run(self, runner: TelegramRunner) -> ScenarioResult:
        context: dict[str, Any] = {}
        results: list[StepResult] = []
        for step in self.steps:
            started = time.perf_counter()
            try:
                value = await step.action(runner, context)
                if step.save_as:
                    context[step.save_as] = value
                results.append(
                    StepResult(
                        name=step.name,
                        ok=True,
                        duration_ms=int((time.perf_counter() - started) * 1000),
                        value=_compact_value(value),
                    )
                )
            except Exception as exc:
                results.append(
                    StepResult(
                        name=step.name,
                        ok=False,
                        duration_ms=int((time.perf_counter() - started) * 1000),
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
                )
                if self.stop_on_error:
                    break
        return ScenarioResult(name=self.name, steps=results, context=context)

    @classmethod
    def from_spec(cls, spec: dict[str, Any]) -> "Scenario":
        if not isinstance(spec, dict):
            raise ScenarioError("scenario spec must be an object")
        raw_steps = spec.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            raise ScenarioError("scenario needs a non-empty steps list")
        steps: list[Step] = []
        for index, item in enumerate(raw_steps):
            if not isinstance(item, dict):
                raise ScenarioError(f"scenario step {index} must be an object")
            action_name = item.get("action")
            if not isinstance(action_name, str) or action_name not in ACTIONS:
                raise ScenarioError(
                    f"scenario step {index} has unknown action {action_name!r}"
                )
            args = item.get("args", {})
            if not isinstance(args, dict):
                raise ScenarioError(f"scenario step {index} args must be an object")
            save_as = item.get("save_as")
            if save_as is not None and not isinstance(save_as, str):
                raise ScenarioError(f"scenario step {index} save_as must be a string")
            steps.append(
                Step(
                    name=str(item.get("name") or action_name),
                    action=_make_step(action_name, args),
                    save_as=save_as,
                )
            )
        return cls(
            name=str(spec.get("name") or "scenario"),
            steps=steps,
            stop_on_error=bool(spec.get("stop_on_error", True)),
        )


def _resolve_refs(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        path = value[1:].split(".")
        current: Any = context
        for part in path:
            if isinstance(current, dict):
                if part not in current:
                    raise ScenarioError(f"scenario reference not found: {value}")
                current = current[part]
            elif isinstance(current, (list, tuple)):
                try:
                    current = current[int(part)]
                except (ValueError, IndexError) as exc:
                    raise ScenarioError(
                        f"scenario reference not found: {value}"
                    ) from exc
            elif hasattr(current, part):
                current = getattr(current, part)
            else:
                raise ScenarioError(f"scenario reference not found: {value}")
        return current
    if isinstance(value, dict):
        return {key: _resolve_refs(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_refs(item, context) for item in value]
    return value


def _make_step(
    action_name: str,
    args: dict[str, Any],
) -> Callable[[TelegramRunner, dict[str, Any]], Awaitable[Any]]:
    async def _step(runner: TelegramRunner, context: dict[str, Any]) -> Any:
        method = getattr(runner, action_name)
        resolved = _resolve_refs(args, context)
        return await method(**resolved)

    return _step


ACTIONS = frozenset({
    "send_text",
    "send_photo",
    "send_album",
    "send_video",
    "send_document",
    "send_voice",
    "reply_to",
    "edit_message",
    "click_inline_button",
    "vote_poll",
    "retract_vote",
    "wait_for_message",
    "get_messages",
})


async def run_scenario_spec(
    runner: TelegramRunner,
    spec: dict[str, Any],
) -> ScenarioResult:
    return await Scenario.from_spec(spec).run(runner)
