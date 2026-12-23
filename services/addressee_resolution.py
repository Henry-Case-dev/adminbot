"""Shared addressee resolution for chat actions.

The language model decides *who* the user means; this module owns execution:
which real Telegram user/message is that, and does the reference belong to the
target chat.

Candidates are built only from existing sources:

* the message the user replied to;
* recent chat participants (``smart_messages`` aggregate, the same source as
  the Direct ``UserResolutionMap``);
* configured aliases (``services.summary_aliases.AliasResolver``);
* the canonical identity/membership directory
  (``services.participant_directory``) and ``contacts.resolveUsername`` for an
  explicit ``@username`` — not a scan of the limited recent-activity roster;
* a compact sample of participants known from that directory (including people
  who never wrote a message after the bot joined);
* verified Telegram message links (``t.me/c/<peer>/<id>`` or a public group
  link whose username matches the chat) resolved through the chat-scoped
  ``smart_messages`` record.

Nothing here guesses a person by name similarity: exact identity keys
(username, display name, alias) are compared case-insensitively, and the model
receives stable ``ref`` handles to choose from.  A model-invented id is never
accepted: the model returns a ref, and the ref must exist in the roster built
from real chat data.  Membership/protection/rights are still checked by
``shop_moderation_intent.verify_target``.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping

logger = logging.getLogger(__name__)

#: Telegram username syntax (formal protocol token, not a semantic hint).
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{4,32}$")

#: Canonical human description of the identification inputs this resolver
#: actually accepts.  Consumers (L1/Writer self-capability truth) render this
#: single string instead of duplicating a parallel capability list.
NATURAL_TARGET_HELP = (
    "Участника лучше указать @username; также подходит ответ на его "
    "сообщение, имя, ник или известный алиас — если однозначно, иначе "
    "переспрошу.")

#: Telegram message links: private-supergroup ``/c/<peer>/<id>`` or
#: public ``/<username>/<id>``.  Forum/topic links carry an extra topic id
#: (``.../<topic>/<id>``); the final number is always the message id.
MESSAGE_LINK_RE = re.compile(
    r"(?:https?://)?t\.me/"
    r"(?:(?:c/(?P<peer>\d+))|(?P<public>[A-Za-z0-9_]{4,64}))/"
    r"(?:(?P<topic>\d+)/)?(?P<message_id>\d+)",
    re.IGNORECASE,
)

_SUPERGROUP_PREFIX = 1_000_000_000_000


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _row_get(row: Any, key: str) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def _display_name_from_row(row: Any) -> str:
    name = _text(_row_get(row, "display_name"))
    if name:
        return name
    return _text(" ".join(filter(None, [
        str(_row_get(row, "first_name") or ""),
        str(_row_get(row, "last_name") or ""),
    ])))


@dataclass(frozen=True)
class AddresseeCandidate:
    """One resolvable target from real chat data."""

    ref: str
    user_id: int | None = None
    message_id: int | None = None
    name: str = ""
    username: str = ""
    is_bot: bool = False
    aliases: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    # Actual chat membership status when known (member/administrator/left/...).
    # Identity resolution does not treat "known" as "currently a member";
    # verify_target still checks membership before an irreversible action.
    membership_status: str = ""

    @property
    def label(self) -> str:
        if self.username:
            return "@" + self.username
        if self.name:
            return self.name
        if self.user_id is not None:
            return f"участник #{int(self.user_id)}"
        if self.message_id is not None:
            return f"сообщение #{int(self.message_id)}"
        return self.ref


@dataclass(frozen=True)
class AddresseeRoster:
    """Immutable candidate set for one chat/request.

    ``identity_complete`` is ``True`` only when the candidate set was read from
    a complete chat directory (full identity read, no read/permission error,
    sync state reports the full participant set).  An incomplete roster can
    still offer real candidates, but a single matching name is never treated as
    proof of uniqueness.
    """

    candidates: tuple[AddresseeCandidate, ...] = ()
    identity_complete: bool = True
    identity_reason: str = ""
    _by_ref: Mapping[str, AddresseeCandidate] = field(
        default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_ref = {item.ref: item for item in self.candidates}
        object.__setattr__(self, "_by_ref", by_ref)

    @property
    def by_ref(self) -> Mapping[str, AddresseeCandidate]:
        return self._by_ref

    def get(self, ref: str) -> AddresseeCandidate | None:
        return self._by_ref.get(str(ref or "").strip())

    def persons(self) -> tuple[AddresseeCandidate, ...]:
        return tuple(item for item in self.candidates
                     if item.user_id is not None)

    def extended(self, candidate: AddresseeCandidate) -> "AddresseeRoster":
        """Return a new roster with one server-verified candidate appended.

        Used when an explicit username/display name was resolved from the
        canonical directory and is not among the compact prompt candidates.
        """
        if candidate is None or self.get(candidate.ref) is not None:
            return self
        return AddresseeRoster(
            self.candidates + (candidate,),
            identity_complete=self.identity_complete,
            identity_reason=self.identity_reason)

    def find_username(self, username: str) -> tuple[AddresseeCandidate, ...]:
        token = _text(username).lstrip("@").casefold()
        if not token:
            return ()
        return tuple(item for item in self.candidates
                     if item.username and item.username.casefold() == token)

    def find_exact(self, value: str) -> tuple[AddresseeCandidate, ...]:
        """Exact identity-key match (username/display name/alias).

        Deterministic lookup of real member attributes, not similarity: an
        inflected or partial form does not match.  The model chooses a ref for
        those cases.
        """
        token = _text(value).lstrip("@").casefold()
        if not token:
            return ()
        found: list[AddresseeCandidate] = []
        for item in self.candidates:
            keys = {item.username.casefold()} if item.username else set()
            if item.name:
                keys.add(item.name.casefold())
            keys.update(alias.casefold() for alias in item.aliases)
            if token in keys:
                found.append(item)
        return tuple(found)

    def prompt_block(self, schema: str = "moderation") -> str:
        """Data-only candidate list for a consumer's own output schema.

        The block names no output field: each consumer's system prompt owns
        its schema (moderation intent: ``target_ref``/``target_username``/
        ``needs_clarification``; task planner: ``targets.addressed_ref``/
        ``needs``). Keeping the roster data-only prevents one consumer's field
        names from contradicting the other's in a shared prompt.
        """
        if schema not in ("moderation", "task_plan"):
            schema = "moderation"
        if not self.candidates:
            if schema == "task_plan":
                return ("В этом чате не удалось собрать известных участников. "
                        "Числовой id адресата не подставляй; если адресат "
                        "нужен — верни needs.")
            return ("В этом чате не удалось собрать известных участников. "
                    "Если пользователь назвал человека, верни его точный "
                    "@username в target_username; иначе needs_clarification.")
        lines = ["Кандидаты в этом чате (ref — идентификатор кандидата):"]
        for item in self.candidates:
            bits = [item.label]
            if item.aliases:
                bits.append("алиас: " + ", ".join(item.aliases))
            if item.message_id is not None and item.ref.startswith("m"):
                bits.append(f"сообщение #{int(item.message_id)}")
            if item.sources:
                bits.append("источник: " + ", ".join(item.sources))
            if item.membership_status:
                bits.append("статус: " + item.membership_status)
            lines.append(f"- {item.ref}: " + "; ".join(bits))
        return "\n".join(lines)




#: Word-form grouping for ordinary Russian case endings.  This is a formal
#: lexical normalizer (not a name list or semantic classifier): it only says
#: whether two written word forms can belong to the same name/nickname.
_IDENTITY_WORD_RE = re.compile(r"[^\W_]+(?:-[^\W_]+)*", re.UNICODE)
_NAME_ENDINGS = (
    "иями", "ями", "ами", "ого", "его", "ому", "ему", "ыми", "ими", "ией",
    "ей", "ой", "ий", "ый", "ая", "яя", "ое", "ее", "ие", "ые", "ам", "ям",
    "ах", "ях", "ом", "ем", "ую", "юю", "ия", "ию", "ии", "а", "я", "о",
    "е", "ы", "и", "у", "ю", "ь", "й",
)


def _norm_word(value: Any) -> str:
    """Lower-case and fold ё→е (a formal spelling equivalence, not a name)."""
    return str(value or "").casefold().replace("ё", "е")


def name_form_words(value: Any) -> tuple[str, ...]:
    """Lower-cased name/word tokens, including short personal names."""
    return tuple(
        _norm_word(word)
        for word in _IDENTITY_WORD_RE.findall(
            " ".join(str(value or "").split()))
        if len(word) >= 2
    )


def name_form_keys(word: str) -> frozenset[str]:
    low = _norm_word(word)
    if len(low) < 3:
        return frozenset({low}) if low else frozenset()
    minimum = 2 if len(low) == 3 else 3
    keys = {low}
    for ending in _NAME_ENDINGS:
        if low.endswith(ending) and len(low) - len(ending) >= minimum:
            keys.add(low[: len(low) - len(ending)])
    return frozenset(keys)


def _simple_word_match(left: str, right: str) -> bool:
    a = _norm_word(left)
    b = _norm_word(right)
    if not a or not b:
        return False
    if a == b:
        return True
    return bool(name_form_keys(a) & name_form_keys(b))


def name_forms_match(left: str, right: str) -> bool:
    """True when two word forms can be ordinary forms of the same name."""
    a = _norm_word(left)
    b = _norm_word(right)
    if not a or not b:
        return False
    if "-" in a or "-" in b:
        left_parts = a.split("-")
        right_parts = b.split("-")
        if len(left_parts) != len(right_parts):
            return False
        return all(_simple_word_match(x, y)
                   for x, y in zip(left_parts, right_parts))
    return _simple_word_match(a, b)


def _mention_words_fit(mention_words: tuple[str, ...],
                       label_words: tuple[str, ...]) -> bool:
    if not mention_words or not label_words:
        return False
    if len(mention_words) > len(label_words):
        return False
    unused = list(label_words)
    for word in mention_words:
        index = next((i for i, candidate in enumerate(unused)
                      if name_forms_match(word, candidate)), None)
        if index is None:
            return False
        unused.pop(index)
    return True


def candidate_identity_labels(candidate) -> tuple[str, ...]:
    labels: list[str] = []
    name = _text(getattr(candidate, "name", ""))
    if name:
        labels.append(name)
    for alias in (getattr(candidate, "aliases", ()) or ()):
        alias_text = _text(alias)
        if alias_text and alias_text not in labels:
            labels.append(alias_text)
    username = _text(getattr(candidate, "username", "")).lstrip("@")
    if username and username not in labels:
        labels.append(username)
    return tuple(labels)


def candidate_matches_mention(candidate, mention: Any) -> bool:
    """True when ``mention`` is a written form of this candidate's identity.

    An explicit ``@username`` is a formal token and only matches the account's
    username.  Display names, nicknames/aliases accept ordinary inflected word
    forms and any leading subset of a multi-word name.
    """
    if candidate is None:
        return False
    raw = " ".join(str(mention or "").split())
    if not raw:
        return False
    explicit_handle = raw.startswith("@")
    mention_words = name_form_words(raw.lstrip("@"))
    if not mention_words:
        return False
    username = _text(getattr(candidate, "username", "")).lstrip("@")
    if explicit_handle:
        return bool(username) and (
            _norm_word(raw.lstrip("@")) == _norm_word(username))
    for index, label in enumerate(candidate_identity_labels(candidate)):
        is_username_label = bool(username) and index == len(
            candidate_identity_labels(candidate)) - 1 and label == username
        label_words = name_form_words(label)
        if is_username_label:
            if len(mention_words) == 1 \
                    and mention_words[0] == _norm_word(label):
                return True
            continue
        if _mention_words_fit(mention_words, label_words):
            return True
    return False


def roster_matches_mention(roster, mention: Any, *,
                           include_bots: bool = False,
                           include_inactive: bool = False) -> tuple:
    """All real roster candidates whose identity matches one mention."""
    if roster is None or not str(mention or "").strip():
        return ()
    found: list = []
    seen: set[int] = set()
    for item in roster.persons():
        if item.user_id is None:
            continue
        if bool(getattr(item, "is_bot", False)) and not include_bots:
            continue
        status = str(getattr(item, "membership_status", "") or "").lower()
        if status in ("left", "kicked", "banned") and not include_inactive:
            continue
        if candidate_matches_mention(item, mention):
            uid = int(item.user_id)
            if uid not in seen:
                seen.add(uid)
                found.append(item)
    return tuple(found)


def label_named_in_text(label: Any, text: Any) -> bool:
    """True when any identity word of ``label`` occurs in ``text`` in a form."""
    label_words = name_form_words(label)
    text_words = name_form_words(text)
    if not label_words or not text_words:
        return False
    return any(name_forms_match(label_word, text_word)
               for label_word in label_words
               for text_word in text_words)


def ambiguous_candidates_for_label(roster, label: Any) -> tuple:
    """All real roster people whose identity matches this mention label."""
    return roster_matches_mention(roster, label)


def identity_ambiguity_candidates(roster, *, mention: Any = "",
                                  text: Any = "", candidate=None,
                                  include_inactive: bool = True,
                                  include_bots: bool = False) -> tuple:
    """All real roster people the user's own naming could refer to.

    The model may canonicalize an inflected short name into a full name
    (``Алине`` → ``Алина Смирнова``) or omit the mention entirely.  Therefore
    ambiguity is derived from the model mention *and* from the words the user
    actually typed: every identity word of the mention/candidate that appears
    (in any ordinary word form) in the user's text is queried against the whole
    roster.  A single candidate is not returned as unique when the roster is
    known to be incomplete; callers decide that separately from the returned
    matches and ``roster.identity_complete``.
    """
    if roster is None:
        return ()
    raw_mention = " ".join(str(mention or "").split())
    text_words = name_form_words(text)
    found: dict[int, object] = {}

    def _add(items) -> None:
        for item in items:
            uid = getattr(item, "user_id", None)
            if uid is None:
                continue
            if not include_bots and bool(getattr(item, "is_bot", False)):
                continue
            found.setdefault(int(uid), item)

    # Formal @username tokens are exact account keys, never name forms.
    if raw_mention.startswith("@"):
        _add(roster_matches_mention(
            roster, raw_mention, include_bots=include_bots,
            include_inactive=include_inactive))
        return tuple(found.values())

    anchors: list[tuple[int, str]] = []

    def _anchors_for_label(label: str) -> None:
        label_words = [word for word in name_form_words(label)
                       if not word.isdigit()]
        if not label_words or not text_words:
            return
        matched_words: list[str] = []
        for label_word in label_words:
            hit = next((text_word for text_word in text_words
                        if name_forms_match(label_word, text_word)), None)
            if hit is not None:
                matched_words.append(hit)
        if not matched_words:
            return
        # A fully matched multi-word identity is one phrase; a partial match is
        # only the word(s) the user actually said.
        if len(matched_words) == len(label_words) and len(label_words) >= 2:
            anchors.append((len(label_words), " ".join(matched_words)))
        else:
            for word in matched_words:
                anchors.append((1, word))

    labels: list[str] = []
    if raw_mention:
        labels.append(raw_mention)
    if candidate is not None:
        username = _text(getattr(candidate, "username", "")).lstrip("@")
        for label in candidate_identity_labels(candidate):
            if username and label == username:
                continue
            if not any(label == existing for existing in labels):
                labels.append(label)
    for label in labels:
        _anchors_for_label(label)

    if anchors:
        strongest = max(item[0] for item in anchors)
        for strength, phrase in anchors:
            if strength != strongest:
                continue
            _add(roster_matches_mention(
                roster, phrase, include_bots=include_bots,
                include_inactive=include_inactive))
    elif raw_mention:
        # The model named a person but the user's turn used no matching word
        # (for example a pronoun).  The model's canonical mention still must
        # not turn several real identity forms into one silent choice.
        _add(roster_matches_mention(
            roster, raw_mention, include_bots=include_bots,
            include_inactive=include_inactive))
    return tuple(found.values())


def candidate_option_payload(candidates, *, max_label: int = 160
                             ) -> tuple[dict[str, str], ...]:
    """Opaque button options for real candidate records.

    Accepts candidate objects or ``(user_id, name, username)`` tuples.  Labels
    are deduplicated so two indistinguishable names without usernames do not
    produce a misleading guess button (the user is asked for @username/reply).
    """
    items: list[dict[str, str]] = []
    seen_ids: set[int] = set()
    for record in candidates or ():
        if isinstance(record, (tuple, list)):
            try:
                uid, name, username = record
                uid = int(uid)
            except (TypeError, ValueError):
                continue
            name = str(name or "").strip()
            username = str(username or "").strip().lstrip("@")
        else:
            uid_raw = getattr(record, "user_id", None)
            try:
                uid = int(uid_raw)
            except (TypeError, ValueError):
                continue
            name = str(getattr(record, "name", "") or "").strip()
            username = str(
                getattr(record, "username", "") or "").strip().lstrip("@")
        if uid <= 0 or uid in seen_ids:
            continue
        seen_ids.add(uid)
        if username and name and username.casefold() not in name.casefold():
            label = f"{name} (@{username})"
        elif username:
            label = f"@{username}"
        else:
            label = name
        label = _text(label)[:max_label]
        if not label:
            continue
        items.append({"id": str(uid), "label": label})
    counts: dict[str, int] = {}
    for item in items:
        key = item["label"].casefold()
        counts[key] = counts.get(key, 0) + 1
    return tuple(item for item in items
                 if counts[item["label"].casefold()] == 1)


def _participant_window(now_ts: int) -> tuple[int, int]:
    """(since_ts, cap) from the existing chat-map settings (no new limit)."""
    hours = 24
    cap = 150
    try:
        from services import hot_config as hot
        from config.settings import settings

        hours = int(hot.get(
            "limits.chat_map_participants_hours",
            getattr(settings, "CHAT_MAP_PARTICIPANTS_HOURS", 24)) or 24)
        cap = int(hot.get(
            "limits.chat_map_participants_cap",
            getattr(settings, "CHAT_MAP_PARTICIPANTS_CAP", 150)) or 150)
    except Exception:      # noqa: BLE001 — unavailable config = documented defaults
        hours, cap = 24, 150
    hours = max(1, hours)
    cap = max(1, cap)
    return int(now_ts) - hours * 3600, cap


def _merge_person(store: dict[int, dict], user_id: int, *,
                  name: str = "", username: str = "", alias: str = "",
                  source: str = "", is_bot: bool | None = None,
                  membership_status: str = "") -> None:
    entry = store.setdefault(int(user_id), {
        "user_id": int(user_id), "name": "", "username": "", "aliases": [],
        "sources": [], "is_bot": False, "membership_status": ""})
    if name and not entry["name"]:
        entry["name"] = _text(name)
    if username and not entry["username"]:
        entry["username"] = _text(username).lstrip("@")
    if alias and alias.casefold() not in {
            item.casefold() for item in entry["aliases"]}:
        entry["aliases"].append(_text(alias))
    if source and source not in entry["sources"]:
        entry["sources"].append(source)
    if is_bot is not None:
        entry["is_bot"] = bool(is_bot)
    if membership_status:
        entry["membership_status"] = _text(membership_status)


async def _chat_public_username(bot, chat_id: int, cache: dict) -> str:
    if chat_id in cache:
        return cache[chat_id]
    value = ""
    getter = getattr(bot, "get_chat", None) if bot is not None else None
    if callable(getter):
        try:
            chat = await getter(chat_id=int(chat_id))
            value = _text(getattr(chat, "username", "")).lstrip("@")
        except Exception:      # noqa: BLE001 — unverifiable link is ignored
            logger.warning("[addressee] get_chat failed for link check | "
                           "chat=%s", chat_id, exc_info=True)
    cache[chat_id] = value
    return value


def _link_is_for_chat(*, peer: str, public: str, chat_id: int,
                      chat_username: str) -> bool:
    if peer:
        if int(chat_id) >= 0:
            return False
        # Telegram private-supergroup links use the internal peer id without
        # the -100 prefix.  This is link-format parsing, not guesswork.
        expected = abs(int(chat_id)) - _SUPERGROUP_PREFIX
        return expected > 0 and str(expected) == str(peer)
    if public:
        return bool(chat_username) and public.casefold() == chat_username.casefold()
    return False


async def _message_link_candidates(*, text: str, chat_id: int, db, bot,
                                   cache: dict) -> list[dict]:
    if db is None:
        return []
    getter = getattr(db, "get_smart_message_by_tg_id", None)
    if not callable(getter):
        return []
    out: list[dict] = []
    seen: set[int] = set()
    public = ""
    for match in MESSAGE_LINK_RE.finditer(str(text or "")):
        message_id = _as_int(match.group("message_id"))
        if message_id is None or message_id in seen:
            continue
        peer = match.group("peer") or ""
        public_link = match.group("public") or ""
        if public_link:
            public = await _chat_public_username(bot, int(chat_id), cache)
        if not _link_is_for_chat(peer=peer, public=public_link,
                                 chat_id=int(chat_id), chat_username=public):
            continue
        try:
            row = await getter(int(chat_id), int(message_id))
        except Exception:      # noqa: BLE001 — unverifiable message is ignored
            logger.warning("[addressee] message link lookup failed | chat=%s",
                           chat_id, exc_info=True)
            continue
        if row is None:
            continue
        seen.add(int(message_id))
        # A message link identifies a message, not a participant: forwarded
        # messages may carry the original author's id, which is not the member
        # to moderate in this chat.  Only the display name is kept for context.
        out.append({
            "message_id": int(message_id),
            "name": _text(_row_get(row, "author_name")),
        })
    return out


async def build_roster(*, chat_id: int, db=None, bot=None, reply=None,
                       aliases: Mapping[str, str] | None = None,
                       text: str = "", known_users: Mapping | None = None,
                       now_ts: int | None = None,
                       identity_limit: int | None = None,
                       full_identity: bool = False) -> AddresseeRoster:
    """Build the candidate set from real chat data.

    ``reply`` is a ``ReplyTarget``-like object (user_id/username/name/
    message_id/is_bot).  ``aliases`` is the existing ``AliasResolver`` map
    ``{user_id: name}``.  ``known_users`` may carry live turn data
    ``{user_id: {...}}`` (usernames are not stored in the DB historically).

    ``identity_limit`` bounds only the compact prompt sample.  By default it
    reuses the existing chat-map participant cap (no newly invented number);
    explicit resolution is never bounded by this sample nor by recent
    activity: a username/display name is resolved against the canonical
    directory/``contacts.resolveUsername``.
    """
    now = int(now_ts if now_ts is not None else time.time())
    since, cap = _participant_window(now)
    compact_limit = max(1, int(identity_limit)) if identity_limit else cap
    directory_limit = None if full_identity else compact_limit
    persons: dict[int, dict] = {}
    messages: list[dict] = []
    identity_complete = bool(full_identity and db is not None)
    identity_reason = ""
    if db is None:
        identity_complete = False
        identity_reason = "no_database"
    elif not full_identity:
        identity_complete = False
        identity_reason = "compact_sample"

    reply_user_id = _as_int(getattr(reply, "user_id", None))
    reply_message_id = _as_int(getattr(reply, "message_id", None))
    reply_is_bot = bool(getattr(reply, "is_bot", False))
    if reply_user_id is not None:
        _merge_person(
            persons, reply_user_id,
            name=_text(getattr(reply, "name", "")),
            username=_text(getattr(reply, "username", "")).lstrip("@"),
            source="ответ", is_bot=reply_is_bot)

    # Canonical identity/membership registry: participants who never wrote a
    # message after the bot joined.  The prompt sample is compact, but it is
    # not the source used to decide whether a person exists or is a member.
    if db is not None:
        lister = getattr(db, "list_tg_identity_chat_rows", None)
        if not callable(lister):
            lister = getattr(db, "list_tg_identity_members", None)
        if callable(lister):
            try:
                rows = await lister(int(chat_id), limit=directory_limit)
            except Exception:      # noqa: BLE001 — registry unavailable
                logger.info("[addressee] identity directory unavailable | "
                            "chat=%s", chat_id, exc_info=True)
                rows = []
                identity_complete = False
                identity_reason = "directory_read_error"
            for row in rows or ():
                uid = _as_int(_row_get(row, "user_id"))
                if uid is None:
                    continue
                raw_name = _display_name_from_row(row)
                status = _text(_row_get(row, "membership_status"))
                is_member = _row_get(row, "membership_is_member")
                if not status:
                    status = ("member" if is_member in (1, True)
                              else ("left" if is_member == 0 else ""))
                _merge_person(
                    persons, uid, name=raw_name,
                    username=_text(_row_get(row, "username")).lstrip("@"),
                    source="реестр",
                    is_bot=(True if _row_get(row, "is_bot") else None),
                    membership_status=status)
            if identity_complete:
                # Full identity read alone is not proof while the authoritative
                # sync state says the participant list is partial/forbidden/
                # unknown or counts contradict it.
                state_getter = getattr(db, "get_tg_chat_sync_state", None)
                if callable(state_getter):
                    try:
                        state = await state_getter(int(chat_id))
                    except Exception:      # noqa: BLE001 — unknown = not proof
                        state = None
                        identity_complete = False
                        identity_reason = "sync_state_unavailable"
                    else:
                        if not isinstance(state, Mapping):
                            identity_complete = False
                            identity_reason = "sync_state_missing"
                        else:
                            completeness = _text(
                                state.get("completeness")).casefold()
                            if completeness != "full":
                                identity_complete = False
                                identity_reason = "sync_incomplete"
                            else:
                                try:
                                    known_count = int(
                                        state.get("known_count")) \
                                        if state.get("known_count") is not None \
                                        else None
                                    telegram_count = int(
                                        state.get("telegram_count")) \
                                        if state.get("telegram_count") is not None \
                                        else None
                                except (TypeError, ValueError):
                                    known_count = telegram_count = None
                                if (known_count is not None
                                        and telegram_count is not None
                                        and known_count < telegram_count):
                                    identity_complete = False
                                    identity_reason = "sync_count_mismatch"
                else:
                    # No authoritative sync-state reader is available: a full
                    # list alone is not proof that the participant roster is
                    # complete (owner §2.4 / B2).
                    identity_complete = False
                    identity_reason = "sync_state_method_missing"
        else:
            identity_complete = False
            identity_reason = "directory_missing"

    if db is not None:
        # All historical participants known by the existing relationship store
        # (not only the 24h active window). This is identity presence, not a
        # proof of current membership; names remain empty until a trusted
        # source (reply/identity/message) supplies them.
        meta_getter = getattr(db, "get_users_meta", None)
        if callable(meta_getter):
            try:
                meta_rows = await meta_getter(
                    int(chat_id), limit=directory_limit)
            except Exception:      # noqa: BLE001
                meta_rows = []
                identity_complete = False
                identity_reason = identity_reason or "history_read_error"
            for row in meta_rows or ():
                uid = _as_int(_row_get(row, "user_id"))
                if uid is None:
                    continue
                _merge_person(persons, uid, source="история чата")

        getter = getattr(db, "get_active_participants", None)
        if callable(getter):
            try:
                rows = await getter(int(chat_id), since, cap)
            except Exception:      # noqa: BLE001 — history unavailable
                logger.warning("[addressee] active participants failed | "
                               "chat=%s", chat_id, exc_info=True)
                rows = []
            for row in rows or ():
                uid = _as_int(_row_get(row, "user_id"))
                if uid is None:
                    continue
                _merge_person(persons, uid,
                              name=_text(_row_get(row, "author_name")),
                              source="история")

    for uid_raw, alias in (aliases or {}).items():
        uid = _as_int(uid_raw)
        if uid is None:
            continue
        _merge_person(persons, uid, alias=_text(alias), source="алиас")

    for uid_raw, data in (known_users or {}).items():
        uid = _as_int(uid_raw)
        if uid is None:
            continue
        if isinstance(data, Mapping):
            first = _text(data.get("first_name"))
            last = _text(data.get("last_name"))
            name = _text(data.get("name")) or " ".join(filter(None, [first, last]))
            username = data.get("username") or ""
            is_bot = data.get("is_bot")
        else:
            first = _text(getattr(data, "first_name", ""))
            last = _text(getattr(data, "last_name", ""))
            name = " ".join(filter(None, [first, last]))
            username = getattr(data, "username", "") or ""
            is_bot = getattr(data, "is_bot", None)
        _merge_person(persons, uid, name=name, username=_text(username),
                      source="ход", is_bot=is_bot)

    cache: dict = {}
    for item in await _message_link_candidates(
            text=text, chat_id=int(chat_id), db=db, bot=bot, cache=cache):
        messages.append(item)

    candidates: list[AddresseeCandidate] = []
    used_refs: set[str] = set()

    if reply_user_id is not None:
        entry = persons.get(reply_user_id) or {}
        candidates.append(AddresseeCandidate(
            ref="reply", user_id=reply_user_id,
            message_id=reply_message_id,
            name=_text(entry.get("name")),
            username=_text(entry.get("username")),
            is_bot=reply_is_bot,
            aliases=tuple(entry.get("aliases") or ()),
            sources=tuple(entry.get("sources") or ("ответ",)),
            membership_status=_text(entry.get("membership_status"))))
        used_refs.add("reply")

    if reply_user_id is None and reply_message_id is not None:
        candidates.append(AddresseeCandidate(
            ref="reply", message_id=reply_message_id,
            is_bot=reply_is_bot, sources=("ответ",)))
        used_refs.add("reply")

    seen_message_ids = {reply_message_id} if reply_message_id else set()
    for item in messages:
        mid = int(item["message_id"])
        if mid in seen_message_ids:
            continue
        seen_message_ids.add(mid)
        candidates.append(AddresseeCandidate(
            ref=f"m{mid}", message_id=mid,
            name=_text(item.get("name")), sources=("ссылка",)))
        used_refs.add(f"m{mid}")

    index = 0
    for uid, entry in persons.items():
        if uid == reply_user_id:
            continue
        index += 1
        ref = f"p{index}"
        while ref in used_refs:
            index += 1
            ref = f"p{index}"
        used_refs.add(ref)
        candidates.append(AddresseeCandidate(
            ref=ref, user_id=uid,
            name=_text(entry.get("name")),
            username=_text(entry.get("username")),
            is_bot=bool(entry.get("is_bot")),
            aliases=tuple(entry.get("aliases") or ()),
            sources=tuple(entry.get("sources") or ()),
            membership_status=_text(entry.get("membership_status"))))

    return AddresseeRoster(
        tuple(candidates), identity_complete=identity_complete,
        identity_reason=identity_reason)


async def known_participants(chat_id: int, *, db=None,
                             limit: int | None = None
                             ) -> tuple[AddresseeCandidate, ...]:
    """Full known-identity access for a chat (no 24h/150 activity window).

    Returns everyone the canonical directory knows for this chat, including
    former members (left/banned) with their actual status.  This is the
    public lookup for callers that need identity beyond the compact context
    sample; it does not create a second registry and does not prove current
    membership.  ``limit`` is an optional caller-side technical bound, not a
    product availability limit.
    """
    directory = None
    if db is None:
        try:
            from services import participant_directory
            directory = participant_directory.get_runtime()
            db = directory.db if directory is not None else None
        except Exception:      # noqa: BLE001 — no runtime = empty result
            db = None
    if db is None:
        return ()
    lister = getattr(db, "list_tg_identity_chat_rows", None)
    if not callable(lister):
        lister = getattr(db, "list_tg_identity_members", None)
    if not callable(lister):
        return ()
    try:
        rows = await lister(int(chat_id), limit=limit)
    except Exception:      # noqa: BLE001 — unavailable registry is not proof
        logger.info("[addressee] known_participants unavailable | chat=%s",
                    chat_id, exc_info=True)
        rows = []
    out: list[AddresseeCandidate] = []
    seen: set[int] = set()
    for row in rows or ():
        uid = _as_int(_row_get(row, "user_id"))
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        status = _text(_row_get(row, "membership_status"))
        is_member = _row_get(row, "membership_is_member")
        if not status:
            status = ("member" if is_member in (1, True)
                      else ("left" if is_member == 0 else ""))
        out.append(AddresseeCandidate(
            ref=f"k{uid}", user_id=uid,
            name=_display_name_from_row(row),
            username=_text(_row_get(row, "username")).lstrip("@"),
            is_bot=bool(_row_get(row, "is_bot")),
            sources=("реестр",), membership_status=status))
    # Existing relationship store adds historical participants that predate
    # the identity directory; uid-only rows are still real identities.
    meta_getter = getattr(db, "get_users_meta", None)
    if callable(meta_getter):
        try:
            meta_rows = await meta_getter(int(chat_id), limit=limit)
        except Exception:      # noqa: BLE001
            meta_rows = []
        for row in meta_rows or ():
            uid = _as_int(_row_get(row, "user_id"))
            if uid is None or uid in seen:
                continue
            seen.add(uid)
            out.append(AddresseeCandidate(
                ref=f"k{uid}", user_id=uid, sources=("история чата",)))
    return tuple(out)


async def known_participants_roster(chat_id: int, *, db=None,
                                    limit: int | None = None) -> AddresseeRoster:
    """Roster form of :func:`known_participants` for existing consumers."""
    return AddresseeRoster(await known_participants(chat_id, db=db, limit=limit))


async def resolve_username(
        username: str, *, roster: AddresseeRoster,
        lookup_member: Callable[[int], Awaitable[Any]] | None = None,
        chat_id: int | None = None, db=None, bot=None, mtproto=None,
) -> tuple[AddresseeCandidate | None, bool]:
    """Resolve an explicit ``@username`` against real server data.

    The canonical directory (current username + membership) and
    ``contacts.resolveUsername`` are authoritative.  The roster is only an
    exact-match fast path: this function no longer walks a limited list of
    recently active participants looking for a matching live username.

    Returns ``(candidate, ambiguous)`` for backward compatibility.  Callers
    that need the precise failure reason use
    :func:`resolve_explicit_identity` (or ``participant_directory.resolve_explicit``).
    """
    token = _text(username).lstrip("@")
    if not token or not USERNAME_RE.match(token):
        return None, False
    if chat_id is not None and (db is not None or bot is not None
                                or mtproto is not None):
        from services.participant_directory import (  # local: avoid import cycle
            AMBIGUOUS, RESOLVED, resolve_explicit,
        )
        result = await resolve_explicit(
            token, "username", chat_id=int(chat_id), db=db, bot=bot,
            mtproto=mtproto)
        if result.status == RESOLVED and result.match is not None:
            match = result.match
            return AddresseeCandidate(
                ref=f"u{match.user_id}", user_id=int(match.user_id),
                name=_text(match.name),
                username=_text(match.username).lstrip("@"),
                is_bot=bool(match.is_bot),
                sources=(match.source or "реестр",)), False
        if result.status == AMBIGUOUS:
            return None, True
        if result.status not in ("source_unavailable", "unknown_user"):
            # not_member / username_changed / not_a_user / invalid_username:
            # an unresolved identity must not fall back to another person.
            return None, False
    # Exact roster match only (a candidate already carries a real user_id and
    # a live-verified username, e.g. from the replied message).
    matches = roster.find_username(token)
    if len(matches) == 1:
        candidate = matches[0]
        if chat_id is not None and candidate.user_id is not None \
                and callable(lookup_member):
            member = await _verified_member(lookup_member,
                                            int(candidate.user_id))
            if member is None:
                return None, False
        return candidate, False
    if len(matches) > 1:
        return None, True
    return None, False


async def resolve_explicit_matches(
        value: str, kind: str, *, chat_id: int, db=None, bot=None,
        mtproto=None, allow_banned: bool = False,
        allow_absent: bool = False, strict_username: bool = False
) -> tuple[tuple[AddresseeCandidate, ...], str]:
    """Resolve a model-named username/display name with a typed status.

    ``kind`` is ``"username"`` or ``"name"`` (formal selector).  The returned
    status distinguishes unknown user, absent member, unavailable source,
    ambiguity and changed username.  ``allow_banned`` lets a reverse action
    (unban) receive a known participant whose current live status is a ban;
    the default answer for that state stays ``not_member``.
    """
    from services.participant_directory import (  # local: avoid import cycle
        AMBIGUOUS, RESOLVED, resolve_explicit,
    )
    result = await resolve_explicit(
        value, kind, chat_id=int(chat_id), db=db, bot=bot, mtproto=mtproto,
        allow_banned=allow_banned, allow_absent=allow_absent,
        strict_username=strict_username)
    if result.status == RESOLVED and result.match is not None:
        match = result.match
        return (AddresseeCandidate(
            ref=f"u{match.user_id}", user_id=int(match.user_id),
            name=_text(match.name),
            username=_text(match.username).lstrip("@"),
            is_bot=bool(match.is_bot),
            sources=(match.source or "реестр",)),), RESOLVED
    if result.status == AMBIGUOUS:
        matches = tuple(
            AddresseeCandidate(
                ref=f"u{int(match.user_id)}", user_id=int(match.user_id),
                name=_text(match.name),
                username=_text(match.username).lstrip("@"),
                is_bot=bool(match.is_bot),
                sources=("реестр",),
                membership_status=_text(match.membership_status))
            for match in (result.matches or ()) if match.user_id)
        return matches, AMBIGUOUS
    return (), result.status


async def resolve_explicit_identity(
        value: str, kind: str, *, chat_id: int, db=None, bot=None,
        mtproto=None, allow_banned: bool = False,
        allow_absent: bool = False, strict_username: bool = False
) -> tuple[AddresseeCandidate | None, str]:
    """Resolve one candidate; ambiguity returns (None, "ambiguous")."""
    matches, status = await resolve_explicit_matches(
        value, kind, chat_id=int(chat_id), db=db, bot=bot, mtproto=mtproto,
        allow_banned=allow_banned, allow_absent=allow_absent,
        strict_username=strict_username)
    if status == "resolved" and matches:
        return matches[0], status
    return None, status


async def _verified_member(lookup_member, user_id: int) -> bool | None:
    """True iff the live member exists; None when the source is unavailable."""
    if not callable(lookup_member):
        return None
    try:
        member = await lookup_member(int(user_id))
    except Exception:      # noqa: BLE001 — source unavailable
        return None
    return member is not None


__all__ = [
    "AddresseeCandidate", "AddresseeRoster", "MESSAGE_LINK_RE",
    "USERNAME_RE", "NATURAL_TARGET_HELP", "build_roster",
    "candidate_option_payload", "identity_ambiguity_candidates",
    "known_participants",
    "known_participants_roster", "resolve_explicit_identity",
    "resolve_username",
]
