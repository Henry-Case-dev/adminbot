"""Trusted references for the messages of one visitor turn.

The current incoming Telegram message and its direct reply-parent are facts of
the live update.  They must never depend on whether the history window still
contains the corresponding ``smart_messages`` row.  This module builds the one
in-memory reference snapshot used by:

* Direct L1 context rendering (canonical ``[msg:<smart_messages.id>]`` for a
  real DB row, honest ``[tg:<telegram_id>]`` otherwise);
* SocialTurnFrame (speaker / reply-parent author / quoted author are distinct
  slots; a reply-parent author is not declared the semantic addressee);
* delivery resolution (which targets/anchors are trusted and current);
* the Writer plan block (resolved delivery/addressee/target facts).

No second store, no LLM calls, no message text logging.
"""
from __future__ import annotations

import dataclasses
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

SOURCE_CURRENT = "current"
SOURCE_REPLY_PARENT = "reply_parent"
SOURCE_WINDOW = "window"

STATE_ACTIVE = "active"
STATE_UNAVAILABLE = "unavailable"
STATE_DELETED = "deleted"
UNAVAILABLE_STATES = frozenset({STATE_UNAVAILABLE, STATE_DELETED})


def _as_positive_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _text_of(obj_or_dict) -> str:
    if obj_or_dict is None:
        return ""
    if isinstance(obj_or_dict, dict):
        value = (obj_or_dict.get("text")
                 or obj_or_dict.get("caption") or "")
        return str(value).strip() if isinstance(value, str) else ""
    for key in ("text", "caption"):
        value = getattr(obj_or_dict, key, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _row_get(row, key, default=None):
    if row is None:
        return default
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        try:
            return getattr(row, key, default)
        except Exception:
            return default


@dataclass(frozen=True)
class TurnMessageRef:
    """One immutable message reference backed by the live update or DB row."""

    source_kind: str
    tg_message_id: int | None = None
    row_id: int | None = None
    author_user_id: int | None = None
    alias: str = ""
    text: str = ""
    media_type: str = ""
    timestamp: int | None = None
    state: str = ""
    available: bool = True
    reply_to_tg_id: int | None = None
    quote_text: str | None = None
    quote_author_user_id: int | None = None
    #: Current Telegram nickname / username are attributes of the canonical
    #: user_id, not separate identities.  They let callers show current names
    #: beside the trustworthy id without conflating participants.
    nickname: str = ""
    username: str = ""

    @property
    def canonical_ref(self) -> str:
        if self.row_id is not None:
            return f"msg:{self.row_id}"
        if self.tg_message_id is not None:
            return f"tg:{self.tg_message_id}"
        return ""

    @property
    def label(self) -> str:
        ref = self.canonical_ref
        return f"[{ref}]" if ref else ""

    @property
    def user_label(self) -> str:
        return (f"[user:{self.author_user_id}]"
                if self.author_user_id is not None else "")

    @property
    def display_name(self) -> str:
        """Effective display name; never a bare numeric id as a name."""
        for value in (self.alias, self.nickname, self.username):
            text = str(value or "").strip().lstrip("@").strip()
            if text and (self.author_user_id is None
                         or text != str(self.author_user_id)):
                return text
        return ""

    @property
    def known_names(self) -> tuple[str, ...]:
        """Names/aliases linked to this canonical user_id (deduplicated)."""
        names: list[str] = []
        for value in (self.alias, self.nickname, self.username):
            text = str(value or "").strip().lstrip("@").strip()
            if not text:
                continue
            if self.author_user_id is not None and text == str(self.author_user_id):
                continue
            if text not in names:
                names.append(text)
        return tuple(names)

    def unavailable_reason(self) -> str:
        state = str(self.state or "").strip().lower()
        if state == STATE_DELETED:
            return "target_deleted"
        if state == STATE_UNAVAILABLE or not self.available:
            return "target_unavailable"
        return ""


@dataclass(frozen=True)
class TurnMessageRefs:
    """All trusted references of a single turn (immutable snapshot)."""

    chat_id: int
    current: TurnMessageRef | None = None
    reply_parent: TurnMessageRef | None = None
    window: tuple[TurnMessageRef, ...] = ()
    quote_text: str | None = None
    quote_author_user_id: int | None = None
    quote_author_alias: str = ""
    _by_row: dict = field(default_factory=dict, repr=False, compare=False)
    _by_tg: dict = field(default_factory=dict, repr=False, compare=False)
    _anchor_row_ids: frozenset = field(default=frozenset(), repr=False,
                                       compare=False)
    _allowed_row_ids: frozenset = field(default=frozenset(), repr=False,
                                        compare=False)

    @property
    def current_row_id(self) -> int | None:
        return (self.current.row_id
                if self.current is not None else None)

    @property
    def current_tg_id(self) -> int | None:
        return (self.current.tg_message_id
                if self.current is not None else None)

    @property
    def reply_parent_row_id(self) -> int | None:
        return (self.reply_parent.row_id
                if self.reply_parent is not None else None)

    @property
    def reply_parent_tg_id(self) -> int | None:
        return (self.reply_parent.tg_message_id
                if self.reply_parent is not None else None)

    def ref_by_row_id(self, row_id) -> TurnMessageRef | None:
        number = _as_positive_int(row_id)
        if number is None:
            return None
        return self._by_row.get(number)

    def ref_by_tg_id(self, tg_id) -> TurnMessageRef | None:
        number = _as_positive_int(tg_id)
        if number is None:
            return None
        return self._by_tg.get(number)

    def is_anchor(self, *, row_id=None, tg_id=None) -> bool:
        ref = (self.ref_by_row_id(row_id) if row_id is not None
               else self.ref_by_tg_id(tg_id))
        return bool(ref is not None and ref.row_id in self._anchor_row_ids)

    def is_allowed_target(self, ref: TurnMessageRef | None) -> bool:
        if ref is None or ref.row_id is None:
            return False
        if ref.row_id in self._anchor_row_ids:
            return True
        return ref.row_id in self._allowed_row_ids

    def alias_for_user(self, user_id) -> str:
        """Current display alias for a known participant in this turn."""
        uid = _as_positive_int(user_id)
        if uid is None:
            return ""
        for ref in (self.current, self.reply_parent, *self.window):
            if (ref is not None and ref.author_user_id == uid
                    and ref.display_name):
                return ref.display_name
        if (self.quote_author_user_id == uid and self.quote_author_alias):
            return self.quote_author_alias
        return ""


def _resolve_alias(alias_resolver, uid, raw_name=None, username=None) -> str:
    name = str(raw_name or "").strip()
    if alias_resolver is not None and uid is not None:
        try:
            resolved = str(alias_resolver.resolve(
                int(uid), name or None,
                username if isinstance(username, str) else None) or "").strip()
            if resolved and resolved != str(uid):
                return resolved
        except Exception:
            pass
    return name.lstrip("@").strip()


def _telegram_nickname(user) -> str:
    if user is None:
        return ""
    parts: list[str] = []
    for attr in ("first_name", "last_name"):
        value = getattr(user, attr, None)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    return " ".join(parts).strip()


def _clean_username(value) -> str:
    return str(value or "").strip().lstrip("@").strip() if isinstance(value, str) or value else ""


def _live_timestamp(message) -> int | None:
    try:
        value = getattr(message, "date", None)
        if isinstance(value, (int, float)):
            return int(value)
        if value is not None and hasattr(value, "timestamp"):
            # Avoid MagicMock arithmetic in contract tests.
            if type(value).__name__ != "MagicMock":
                ts = value.timestamp()
                if isinstance(ts, (int, float)):
                    return int(ts)
    except Exception:
        pass
    return None


def _state_of_row(row) -> tuple[str, bool]:
    state = str(_row_get(row, "message_state", "") or "").strip().lower()
    available = state not in UNAVAILABLE_STATES
    return state, available


def _ref_from_row(row, source_kind: str, *, alias_resolver=None
                  ) -> TurnMessageRef | None:
    if row is None:
        return None
    row_id = _as_positive_int(_row_get(row, "id"))
    tg_id = _as_positive_int(_row_get(row, "tg_message_id"))
    if row_id is None and tg_id is None:
        return None
    uid = _as_positive_int(_row_get(row, "user_id"))
    raw_name = _row_get(row, "author_name") or ""
    alias = _resolve_alias(alias_resolver, uid, raw_name)
    state, available = _state_of_row(row)
    text = _text_of(row)
    media_type = str(_row_get(row, "media_type", "") or "")
    ts = _as_positive_int(_row_get(row, "timestamp"))
    reply_tg = _as_positive_int(_row_get(row, "reply_to_id"))
    quote_text = _row_get(row, "quote_text")
    if not isinstance(quote_text, str) or not quote_text.strip():
        quote_text = None
    else:
        quote_text = quote_text.strip()
    quote_author = _as_positive_int(_row_get(row, "quote_author_id"))
    return TurnMessageRef(
        source_kind=source_kind, tg_message_id=tg_id, row_id=row_id,
        author_user_id=uid, alias=alias, text=text, media_type=media_type,
        timestamp=ts, state=state, available=available,
        reply_to_tg_id=reply_tg, quote_text=quote_text,
        quote_author_user_id=quote_author, nickname=str(raw_name or "").strip(),
        username="")


def _live_current_ref(message, *, alias_resolver=None) -> TurnMessageRef | None:
    if message is None:
        return None
    tg_id = _as_positive_int(getattr(message, "message_id", None))
    if tg_id is None:
        return None
    author = getattr(message, "from_user", None)
    uid = _as_positive_int(getattr(author, "id", None)
                           if author is not None else None)
    nickname = _telegram_nickname(author)
    raw_name = nickname or (
        getattr(author, "first_name", None) if author is not None else "")
    username = _clean_username(
        getattr(author, "username", None) if author is not None else None)
    alias = _resolve_alias(alias_resolver, uid, raw_name, username or None)
    media_type = ("text" if getattr(message, "text", None)
                  else ("photo" if getattr(message, "photo", None) else ""))
    quote = getattr(message, "quote", None)
    quote_text = getattr(quote, "text", None) if quote is not None else None
    if isinstance(quote_text, str):
        quote_text = quote_text.strip() or None
    else:
        quote_text = None
    return TurnMessageRef(
        source_kind=SOURCE_CURRENT, tg_message_id=tg_id,
        author_user_id=uid, alias=alias, text=_text_of(message),
        media_type=str(media_type or ""), quote_text=quote_text,
        timestamp=_live_timestamp(message), nickname=nickname,
        username=username)


def _live_reply_ref(message, *, alias_resolver=None) -> TurnMessageRef | None:
    if message is None:
        return None
    parent = getattr(message, "reply_to_message", None)
    if parent is None:
        return None
    tg_id = _as_positive_int(getattr(parent, "message_id", None))
    if tg_id is None:
        return None
    author = getattr(parent, "from_user", None)
    uid = _as_positive_int(getattr(author, "id", None)
                           if author is not None else None)
    nickname = _telegram_nickname(author)
    raw_name = nickname or (
        getattr(author, "first_name", None) if author is not None else "")
    username = _clean_username(
        getattr(author, "username", None) if author is not None else None)
    alias = _resolve_alias(alias_resolver, uid, raw_name, username or None)
    return TurnMessageRef(
        source_kind=SOURCE_REPLY_PARENT, tg_message_id=tg_id,
        author_user_id=uid, alias=alias, text=_text_of(parent),
        timestamp=_live_timestamp(parent), nickname=nickname,
        username=username)


async def _lookup_row(db, chat_id: int, tg_id: int | None):
    if db is None or tg_id is None:
        return None
    getter = getattr(db, "get_smart_message_by_tg_id", None)
    if not callable(getter):
        return None
    try:
        return await getter(int(chat_id), int(tg_id))
    except Exception:
        logger.debug("[turn-refs] canonical row lookup failed | chat=%s",
                     chat_id, exc_info=True)
        return None


def _merge_live_row(live: TurnMessageRef | None,
                    row_ref: TurnMessageRef | None,
                    source_kind: str) -> TurnMessageRef | None:
    if live is None and row_ref is None:
        return None
    if live is None:
        return row_ref
    if row_ref is None:
        return live
    return TurnMessageRef(
        source_kind=source_kind,
        tg_message_id=live.tg_message_id or row_ref.tg_message_id,
        row_id=row_ref.row_id,
        author_user_id=(row_ref.author_user_id or live.author_user_id),
        # The live Telegram update is fresher than historical author_name:
        # a nickname change must not be reverted by an old DB row.
        alias=(live.alias or row_ref.alias),
        text=(live.text or row_ref.text),
        media_type=(live.media_type or row_ref.media_type),
        timestamp=row_ref.timestamp or live.timestamp,
        state=row_ref.state,
        available=row_ref.available,
        reply_to_tg_id=row_ref.reply_to_tg_id,
        quote_text=(live.quote_text or row_ref.quote_text),
        quote_author_user_id=(row_ref.quote_author_user_id
                              or live.quote_author_user_id),
        nickname=(live.nickname or row_ref.nickname),
        username=(live.username or row_ref.username))


def _normalize_window(window) -> list[dict]:
    rows: list[dict] = []
    for row in (window or ()):
        if isinstance(row, dict):
            rows.append(dict(row))
            continue
        keys = getattr(row, "keys", None)
        if callable(keys):
            try:
                rows.append({str(k): row[k] for k in keys()})
                continue
            except Exception:
                continue
        getter = getattr(row, "get", None)
        if callable(getter):
            try:
                rows.append({k: getter(k) for k in (
                    "id", "tg_message_id", "user_id", "author_name", "text",
                    "caption", "timestamp", "media_type", "reply_to_id",
                    "message_state", "quote_text", "quote_author_id")
                    if getter(k) is not None})
            except Exception:
                continue
    return rows


async def build_turn_message_refs(db, chat_id: int, message=None, *,
                                  window=None, alias_resolver=None
                                  ) -> TurnMessageRefs:
    """Build the immutable trusted message refs of one turn. Never raises."""
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        cid = 0
    try:
        live_cur = _live_current_ref(message, alias_resolver=alias_resolver)
        cur_row = None
        if live_cur is not None:
            cur_row = await _lookup_row(db, cid, live_cur.tg_message_id)
        cur_ref = _merge_live_row(
            live_cur, _ref_from_row(cur_row, SOURCE_CURRENT,
                                    alias_resolver=alias_resolver),
            SOURCE_CURRENT)

        live_reply = _live_reply_ref(message, alias_resolver=alias_resolver)
        reply_row = None
        if live_reply is not None:
            reply_row = await _lookup_row(db, cid, live_reply.tg_message_id)
        reply_ref = _merge_live_row(
            live_reply, _ref_from_row(reply_row, SOURCE_REPLY_PARENT,
                                      alias_resolver=alias_resolver),
            SOURCE_REPLY_PARENT)

        rows = _normalize_window(window)
        live_identity: dict[int, dict] = {}
        for source in (cur_ref, reply_ref):
            if source is None or source.author_user_id is None:
                continue
            if source.author_user_id in live_identity:
                continue
            live_identity[source.author_user_id] = {
                "alias": source.alias,
                "nickname": source.nickname,
                "username": source.username,
            }
        by_row: dict[int, TurnMessageRef] = {}
        by_tg: dict[int, TurnMessageRef] = {}
        for source in (reply_ref, cur_ref):
            if source is None:
                continue
            if source.row_id is not None:
                by_row.setdefault(source.row_id, source)
            if source.tg_message_id is not None:
                by_tg.setdefault(source.tg_message_id, source)
        window_refs: list[TurnMessageRef] = []
        for index, row in enumerate(rows):
            ref = _ref_from_row(row, SOURCE_WINDOW,
                                alias_resolver=alias_resolver)
            if ref is None:
                continue
            live_id = live_identity.get(ref.author_user_id)
            if live_id is not None:
                ref = dataclasses.replace(
                    ref,
                    alias=(live_id.get("alias") or ref.alias),
                    nickname=(live_id.get("nickname") or ref.nickname),
                    username=(live_id.get("username") or ref.username))
            # Prefer the live lookup/state when the row is the current message
            # or its reply-parent (the same canonical DB row, fresher state).
            if ref.row_id is not None and ref.row_id in by_row:
                existing = by_row[ref.row_id]
                if existing.source_kind != SOURCE_WINDOW:
                    ref = existing
            if cur_ref is not None and ref.row_id is None \
                    and ref.tg_message_id == cur_ref.tg_message_id:
                ref = cur_ref
            if reply_ref is not None and ref.row_id is None \
                    and ref.tg_message_id == reply_ref.tg_message_id:
                ref = reply_ref
            window_refs.append(ref)
            if ref.row_id is not None:
                by_row.setdefault(ref.row_id, ref)
            if ref.tg_message_id is not None:
                by_tg.setdefault(ref.tg_message_id, ref)

        quote_text = (cur_ref.quote_text if cur_ref is not None else None)
        quote_author = (cur_ref.quote_author_user_id
                        if cur_ref is not None else None)
        if quote_text is None and reply_ref is not None:
            quote_text = reply_ref.quote_text
        if quote_text is not None and quote_author is None:
            if cur_ref is not None and cur_ref.quote_author_user_id is not None:
                quote_author = cur_ref.quote_author_user_id
            elif reply_ref is not None:
                quote_author = reply_ref.author_user_id
        anchors = frozenset(
            ref.row_id for ref in (cur_ref, reply_ref)
            if ref is not None and ref.row_id is not None)
        allowed = frozenset(
            list(anchors) + [ref.row_id for ref in window_refs
                             if ref.row_id is not None])
        return TurnMessageRefs(
            chat_id=cid, current=cur_ref, reply_parent=reply_ref,
            window=tuple(window_refs), quote_text=quote_text,
            quote_author_user_id=quote_author,
            quote_author_alias=_resolve_alias(alias_resolver, quote_author),
            _by_row=by_row, _by_tg=by_tg,
            _anchor_row_ids=anchors, _allowed_row_ids=allowed)
    except Exception:
        logger.warning("[turn-refs] snapshot failed — empty refs | chat=%s",
                       cid, exc_info=True)
        return TurnMessageRefs(chat_id=cid)


def message_label_for_row(refs: TurnMessageRefs | None, row_id) -> str:
    if refs is None:
        return ""
    ref = refs.ref_by_row_id(row_id)
    return ref.label if ref is not None else ""


def message_label_for_tg(refs: TurnMessageRefs | None, tg_id) -> str:
    if refs is None:
        return ""
    ref = refs.ref_by_tg_id(tg_id)
    return ref.label if ref is not None else ""


def _role_who(uid, alias: str = "", *, username: str = "",
              nickname: str = "") -> str:
    """Stable participant label: canonical user_id first, name only as attr."""
    if uid is None:
        return str(alias or "").strip()
    base = f"[user:{uid}]"
    name = str(alias or "").strip().lstrip("@").strip()
    if name == str(uid):
        name = ""
    extra: list[str] = []
    nick = str(nickname or "").strip()
    if nick and nick != name and nick != str(uid):
        extra.append(f"ник: {nick}")
    uname = str(username or "").strip().lstrip("@").strip()
    if uname and uname != name and uname != str(uid):
        extra.append(f"@{uname}")
    suffix = f" ({', '.join(extra)})" if extra else ""
    return f"{base} {name}{suffix}" if name else (f"{base}{suffix}" if suffix else base)


def _ref_who(ref: TurnMessageRef | None, refs: TurnMessageRefs | None = None
             ) -> str:
    if ref is None:
        return ""
    if ref.author_user_id is not None:
        alias = ref.alias
        # Overlapping display names are not a person key: omit only the
        # ambiguous name while keeping canonical user_id (and username).
        if refs is not None and str(alias or "").strip():
            folded = str(alias).strip().casefold()
            uids = set()
            for other in (refs.current, refs.reply_parent, *refs.window):
                if (other is not None and other.author_user_id is not None
                        and str(other.alias or "").strip().casefold() == folded):
                    uids.add(int(other.author_user_id))
            if len(uids) > 1:
                alias = ""
                # The duplicate nickname is the same ambiguous display name;
                # only the unique username/id remain reliable attributes.
                return _role_who(ref.author_user_id, "",
                                 username=ref.username, nickname="")
        return _role_who(ref.author_user_id, alias,
                         username=ref.username, nickname=ref.nickname)
    return ref.display_name or ""


def render_roles_line(refs: TurnMessageRefs | None, *,
                      semantic_addressee_user_id: int | None = None) -> str:
    """Compact canonical role data for L1/Writer (facts, not instructions)."""
    if refs is None:
        return ""
    parts: list[str] = []
    if refs.current is not None:
        cur = refs.current
        who = _ref_who(cur, refs)
        parts.append("входящее " + (cur.label or "") + (
            (" " + who) if who else ""))
    if refs.reply_parent is not None:
        rp = refs.reply_parent
        rwho = _ref_who(rp, refs)
        parts.append("reply-родитель " + (rp.label or "") + (
            (" автор " + rwho) if rwho else ""))
    if refs.quote_text:
        if refs.quote_author_user_id is not None:
            qref = None
            for ref in (refs.current, refs.reply_parent, *refs.window):
                if ref is not None and ref.author_user_id == refs.quote_author_user_id:
                    qref = ref
                    break
            qa = _ref_who(qref, refs) if qref is not None else _role_who(
                refs.quote_author_user_id,
                refs.alias_for_user(refs.quote_author_user_id))
        else:
            qa = "автор не определён"
        parts.append(f"цитата автора {qa}: «{refs.quote_text[:240]}»")
    if semantic_addressee_user_id is not None:
        aref = None
        for ref in (refs.current, refs.reply_parent, *refs.window):
            if ref is not None and ref.author_user_id == semantic_addressee_user_id:
                aref = ref
                break
        who = _ref_who(aref, refs) if aref is not None else _role_who(
            semantic_addressee_user_id,
            refs.alias_for_user(semantic_addressee_user_id))
        parts.append(f"смысловой адресат {who}")
    return "; ".join(parts)


__all__ = [
    "SOURCE_CURRENT", "SOURCE_REPLY_PARENT", "SOURCE_WINDOW",
    "STATE_ACTIVE", "STATE_UNAVAILABLE", "STATE_DELETED",
    "TurnMessageRef", "TurnMessageRefs", "build_turn_message_refs",
    "message_label_for_row", "message_label_for_tg", "render_roles_line",
]
