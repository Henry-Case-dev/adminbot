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
    message_date: int | None = None
    thread_id: int | None = None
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
        """Exact whole-field match (username/display name/separate name)."""
        raw = " ".join(str(value or "").split())
        if not raw:
            return ()
        found: list[AddresseeCandidate] = []
        for item in self.candidates:
            matches = _candidate_field_matches(
                item, raw, allow_prefix=False)
            if any(match.exact for match in matches):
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




#: Word tokens of an identity field.  This is purely lexical tokenization of
#: the written fields; no suffix table or name dictionary is involved.
_IDENTITY_WORD_RE = re.compile(r"[^\W_]+(?:-[^\W_]+)*", re.UNICODE)

#: Lazy, process-wide morphology/transliteration libraries.  Both are real
#: language libraries (pymorphy3 dictionaries, cyrtranslit language tables),
#: not a project name/suffix dictionary.
_MORPH_ANALYZER = None
_MORPH_CACHE: dict[str, frozenset[str]] = {}
_VARIANT_CACHE: dict[str, frozenset[str]] = {}


def _normalize_text(value: Any) -> str:
    """Unicode NFC + collapsed whitespace + casefold (ё/е spelling fold)."""
    import unicodedata
    text = unicodedata.normalize("NFC", str(value or ""))
    text = " ".join(text.split()).casefold()
    return text.replace("ё", "е")


def _morph_analyzer():
    global _MORPH_ANALYZER
    if _MORPH_ANALYZER is None:
        import pymorphy3
        _MORPH_ANALYZER = pymorphy3.MorphAnalyzer()
    return _MORPH_ANALYZER


def _lemma_forms(word: str) -> frozenset[str]:
    """Full normalized wordforms/lemmas from the morphology library.

    All parses are considered (a form can be ambiguous) and the surface form
    itself is kept.  No truncated stems are derived.
    """
    norm = _normalize_text(word)
    if not norm:
        return frozenset()
    cached = _MORPH_CACHE.get(norm)
    if cached is not None:
        return cached
    forms = {norm}
    if any(ch.isalpha() for ch in norm):
        try:
            analyzer = _morph_analyzer()
            for parse in analyzer.parse(norm):
                normal = _normalize_text(getattr(parse, "normal_form", ""))
                if normal:
                    forms.add(normal)
        except Exception:      # noqa: BLE001 — library unavailable = exact only
            pass
    result = frozenset(forms)
    _MORPH_CACHE[norm] = result
    return result


def _translit_forms(value: str) -> frozenset[str]:
    """Bounded cyrtranslit variants (both directions, one step only)."""
    norm = _normalize_text(value)
    if not norm:
        return frozenset()
    forms = {norm}
    has_cyr = any("\u0400" <= ch <= "\u04ff" for ch in norm)
    has_lat = any(("a" <= ch <= "z") for ch in norm)
    try:
        import cyrtranslit
        if has_cyr:
            latin = cyrtranslit.to_latin(norm, "ru")
            if latin:
                forms.add(_normalize_text(latin))
        if has_lat:
            cyr = cyrtranslit.to_cyrillic(norm, "ru")
            if cyr:
                forms.add(_normalize_text(cyr))
    except Exception:      # noqa: BLE001 — unavailable = exact only
        pass
    return frozenset(forms)


def _word_variants(word: str) -> frozenset[str]:
    """Variants used for one written word: form/lemmas + one translit step."""
    norm = _normalize_text(word)
    if not norm:
        return frozenset()
    cached = _VARIANT_CACHE.get(norm)
    if cached is not None:
        return cached
    out: set[str] = set()
    for base in _lemma_forms(norm):
        out.update(_translit_forms(base))
    result = frozenset(out)
    _VARIANT_CACHE[norm] = result
    return result


def _split_compound_components(raw: Any) -> frozenset[str]:
    """Whole field plus compound components at explicit boundaries.

    Boundaries are: separators (non-alphanumeric), letter<->digit changes and
    explicit case changes detected BEFORE casefolding.  ``Alina_789`` yields
    the component ``Alina``; ``RedFox_77`` yields ``RedFox`` plus ``Red`` and
    ``Fox``; ``Malina`` yields no ``Alina`` component (no substring matching).
    """
    import unicodedata
    text = unicodedata.normalize("NFC", str(raw or "")).strip()
    if not text:
        return frozenset()
    whole = _normalize_text(text)
    components: set[str] = set()
    if whole:
        components.add(whole)
    # Level 1: separator and letter<->digit boundaries preserve case.
    segments: list[str] = []
    current = ""
    prev_kind = ""
    for ch in text:
        if ch.isspace() or not ch.isalnum():
            if current:
                segments.append(current)
                current = ""
            prev_kind = ""
            continue
        kind = "digit" if ch.isdigit() else "letter"
        if prev_kind and kind != prev_kind:
            if current:
                segments.append(current)
                current = ""
        current += ch
        prev_kind = kind
    if current:
        segments.append(current)
    for segment in segments:
        norm_seg = _normalize_text(segment)
        if norm_seg:
            components.add(norm_seg)
        # Level 2: explicit case boundaries within one segment (RedFox).
        parts: list[str] = []
        buf = ""
        for idx, ch in enumerate(segment):
            if buf and ch.isupper():
                prev = segment[idx - 1]
                nxt = segment[idx + 1] if idx + 1 < len(segment) else ""
                if prev.islower() or (prev.isupper() and nxt.islower()):
                    parts.append(buf)
                    buf = ""
            buf += ch
        if buf:
            parts.append(buf)
        for part in parts:
            norm_part = _normalize_text(part)
            if norm_part:
                components.add(norm_part)
    return frozenset(components)


def name_form_words(value: Any) -> tuple[str, ...]:
    """Normalized identity tokens of a written label/query."""
    out: list[str] = []
    for part in str(value or "").split():
        for word in part.replace("_", " ").split():
            clean = word.strip(".,!?;:()[]{}\"'")
            if not clean or not any(ch.isalpha() for ch in clean):
                continue
            norm = _normalize_text(clean)
            if norm:
                out.append(norm)
    return tuple(out)


def name_form_keys(word: str) -> frozenset[str]:
    """Compatibility alias: full morphology forms (never cut stems)."""
    return _lemma_forms(word)


def _variants_match(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    return bool(_word_variants(left) & _word_variants(right))


def _simple_word_match(left: str, right: str) -> bool:
    return _variants_match(_normalize_text(left), _normalize_text(right))


def name_forms_match(left: str, right: str) -> bool:
    """True when two word forms can be ordinary forms of the same word.

    Uses full library wordforms/lemmas and one-step bidirectional
    transliteration; a shared truncated stem is never sufficient.
    """
    a = _normalize_text(left)
    b = _normalize_text(right)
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


def _field_word_sequence_match(query_words: tuple[str, ...],
                               field_words: tuple[str, ...]) -> bool:
    if not query_words or not field_words:
        return False
    if len(query_words) != len(field_words):
        return False
    return all(_variants_match(q, f)
               for q, f in zip(query_words, field_words))


@dataclass(frozen=True)
class FieldMatch:
    field: str            # "username" | "name" | "alias"
    raw: str
    exact: bool = False   # exact whole field / separate name field
    prefix: bool = False  # prefix suggestion only
    basis: str = "exact"  # exact|morphology|transliteration|component|prefix


def _match_value_field(raw_field: Any, query: str, *, kind: str,
                       allow_prefix: bool) -> FieldMatch | None:
    """Compare one registered value with the user's target fragment."""
    raw = " ".join(str(raw_field or "").split())
    if not raw:
        return None
    q_norm = _normalize_text(query)
    f_norm = _normalize_text(raw)
    if not q_norm or not f_norm:
        return None
    if q_norm == f_norm:
        return FieldMatch(kind, raw, exact=True, basis="exact")
    q_words = name_form_words(query)
    f_words = name_form_words(raw)
    if len(q_words) == 1:
        q_word = q_words[0]
        # A separate first/last name word is an exact name field (not a
        # username or alias part).
        if kind == "name" and len(f_words) >= 2 \
                and any(word == q_word for word in f_words):
            return FieldMatch(kind, raw, exact=True, basis="exact")
        # Compound nick components (whole segment / camel part).
        components = _split_compound_components(raw)
        if q_word in components and q_word != f_norm:
            return FieldMatch(kind, raw, exact=False, basis="component")
        # Full library wordforms/lemmas and bidirectional transliteration
        # against the whole field, name words and explicit components.
        candidates = {f_norm, *f_words, *components}
        q_variants = _word_variants(q_word)
        for target in candidates:
            if not target:
                continue
            if q_variants & _word_variants(target):
                q_cyr = any("\u0400" <= c <= "\u04ff" for c in q_word)
                t_cyr = any("\u0400" <= c <= "\u04ff" for c in target)
                if q_cyr != t_cyr \
                        and not (_lemma_forms(q_word) & _lemma_forms(target)):
                    basis = "transliteration"
                else:
                    basis = "morphology"
                return FieldMatch(kind, raw, exact=False, basis=basis)
        if allow_prefix and len(q_word) >= 2:
            targets = {f_norm, *f_words, *components}
            if any(target.startswith(q_word) for target in targets
                   if target != q_word):
                return FieldMatch(kind, raw, exact=False, prefix=True,
                                  basis="prefix")
        return None
    # Multi-word query: compare the whole phrase only (never one word).
    if _field_word_sequence_match(q_words, f_words):
        return FieldMatch(kind, raw, exact=False, basis="morphology")
    if allow_prefix and f_norm.startswith(q_norm):
        return FieldMatch(kind, raw, exact=False, prefix=True, basis="prefix")
    return None


def _candidate_field_matches(candidate, query: str, *,
                             allow_prefix: bool = False,
                             allow_component_username: bool = True
                             ) -> tuple[FieldMatch, ...]:
    """All matching registered fields of one candidate (no early return)."""
    raw_query = " ".join(str(query or "").split())
    if not raw_query:
        return ()
    found: list[FieldMatch] = []
    username = _text(getattr(candidate, "username", "")).lstrip("@")
    if raw_query.startswith("@"):
        token = _normalize_text(raw_query.lstrip("@"))
        if username and _normalize_text(username) == token:
            return (FieldMatch("username", username, exact=True,
                               basis="exact"),)
        # An explicit @username never matches by transliteration/prefix.
        return ()
    if username:
        # Whole login exact key first; morph/translit/component only for a
        # plain word (never an arbitrary substring).
        match = _match_value_field(
            username, raw_query, kind="username", allow_prefix=allow_prefix)
        if match is not None:
            found.append(FieldMatch("username", username,
                                    exact=match.exact,
                                    prefix=match.prefix, basis=match.basis))
    name = _text(getattr(candidate, "name", ""))
    if name:
        match = _match_value_field(
            name, raw_query, kind="name", allow_prefix=allow_prefix)
        if match is not None:
            found.append(FieldMatch("name", name, exact=match.exact,
                                    prefix=match.prefix, basis=match.basis))
    for alias in (getattr(candidate, "aliases", ()) or ()):
        alias_text = _text(alias)
        if not alias_text:
            continue
        match = _match_value_field(
            alias_text, raw_query, kind="alias", allow_prefix=allow_prefix)
        if match is not None:
            found.append(FieldMatch("alias", alias_text, exact=match.exact,
                                    prefix=match.prefix, basis=match.basis))
    return tuple(found)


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
    """True when ``mention`` names this candidate through any allowed field."""
    if candidate is None:
        return False
    if _candidate_field_matches(candidate, str(mention or "")):
        return True
    # Compatibility for an exact full username passed without a field wrapper.
    return False


@dataclass(frozen=True)
class AddresseeMatch:
    candidate: Any
    user_id: int
    exact: bool = False
    prefix: bool = False
    basis: str = ""
    fields: tuple[FieldMatch, ...] = ()

    @property
    def sources(self) -> tuple[str, ...]:
        return tuple(sorted({item.field for item in self.fields}))


def match_roster(roster, mention: Any, *,
                 include_bots: bool = False,
                 include_inactive: bool = False,
                 allow_prefix: bool = False) -> tuple[AddresseeMatch, ...]:
    """Search every allowed source simultaneously; dedupe by Telegram ID.

    The result depends only on the registered fields and the target fragment:
    model refs, candidate order, recent activity and the short model list do
    not influence the set of IDs.
    """
    raw = " ".join(str(mention or "").split())
    if roster is None or not raw:
        return ()
    by_uid: dict[int, AddresseeMatch] = {}
    for item in roster.persons():
        uid = getattr(item, "user_id", None)
        if uid is None:
            continue
        uid = int(uid)
        if bool(getattr(item, "is_bot", False)) and not include_bots:
            continue
        status = str(getattr(item, "membership_status", "") or "").lower()
        if status in ("left", "kicked", "banned") and not include_inactive:
            continue
        matches = _candidate_field_matches(
            item, raw, allow_prefix=allow_prefix)
        if not matches:
            continue
        exact_matches = [m for m in matches if m.exact]
        prefix_only = bool(matches and not exact_matches
                           and all(m.prefix for m in matches))
        non_prefix = [m for m in matches if not m.prefix]
        chosen = exact_matches or non_prefix or matches
        # If one field is exact, the same ID's indirect/prefix fields do not
        # create a second question: it is one person with exact evidence.
        best_exact = bool(exact_matches)
        basis = ("exact" if best_exact else
                 (chosen[0].basis if chosen else "exact"))
        existing = by_uid.get(uid)
        new_match = AddresseeMatch(
            candidate=item, user_id=uid, exact=best_exact,
            prefix=bool(prefix_only and not best_exact), basis=basis,
            fields=tuple(chosen))
        if existing is None:
            by_uid[uid] = new_match
        else:
            # Merge sources from one ID; exact always wins.
            merged_fields = tuple(existing.fields) + tuple(
                m for m in new_match.fields if m not in existing.fields)
            by_uid[uid] = AddresseeMatch(
                candidate=existing.candidate, user_id=uid,
                exact=bool(existing.exact or new_match.exact),
                prefix=bool(existing.prefix and new_match.prefix),
                basis=(existing.basis if existing.exact else new_match.basis),
                fields=merged_fields)
    return tuple(by_uid.values())


def roster_matches_mention(roster, mention: Any, *,
                           include_bots: bool = False,
                           include_inactive: bool = False) -> tuple:
    """All real roster candidates whose identity matches one mention."""
    matches = match_roster(
        roster, mention, include_bots=include_bots,
        include_inactive=include_inactive)
    exact_or_indirect = [m for m in matches if not m.prefix]
    return tuple(m.candidate for m in (exact_or_indirect or matches))


def label_named_in_text(label: Any, text: Any) -> bool:
    """True when a label's word appears in *text* in a recognized form."""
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
    """All real roster people the user's named fragment can refer to.

    The set is derived from the explicit target fragment only.  Model refs,
    candidate order/activity and words outside the fragment never change the
    result.
    """
    if roster is None:
        return ()
    fragment = " ".join(str(mention or "").split())
    if fragment:
        matches = match_roster(
            roster, fragment, include_bots=include_bots,
            include_inactive=include_inactive)
        return tuple(m.candidate for m in matches if not m.prefix)
    return ()


def anchor_fragment(text: Any, mention: Any, *,
                    reason: str = "") -> str:
    """Anchor a semantic target fragment to the user's own message.

    Returns a verbatim source span when the words match through library
    morphology/transliteration; model-invented words absent from the source
    are discarded.  Public seam shared by moderation and task planning.
    """
    raw = str(text or "")
    note = " ".join(str(mention or "").split())
    if not raw or not note:
        return ""
    exclude = None
    reason_text = " ".join(str(reason or "").split())
    if reason_text:
        pattern = r"\s+".join(re.escape(p) for p in reason_text.split() if p)
        if pattern:
            match = re.search(pattern, raw, re.IGNORECASE)
            if match is not None:
                exclude = (match.start(), match.end())
    norm_raw = _normalize_text(raw)
    norm_note = _normalize_text(note)
    if norm_note and norm_note in norm_raw:
        return note
    q_words = name_form_words(note)
    if not q_words:
        return ""
    tokens = []
    for match in re.finditer(r"[^\W_]+", raw, re.UNICODE):
        start, end = match.start(), match.end()
        if start > 0 and raw[start - 1] == "@":
            continue
        if exclude is not None and start >= exclude[0] and end <= exclude[1]:
            continue
        tokens.append((start, end, match.group()))
    if not tokens:
        return ""
    for idx in range(0, len(tokens) - len(q_words) + 1):
        window = tokens[idx:idx + len(q_words)]
        if all(name_forms_match(q, tok[2])
               for q, tok in zip(q_words, window)):
            return raw[window[0][0]:window[-1][1]]
    matched: list[int] = []
    for q in q_words:
        for idx, tok in enumerate(tokens):
            if name_forms_match(q, tok[2]):
                matched.append(idx)
                break
    matched = sorted(set(matched))
    if not matched:
        return ""
    runs: list[list[int]] = [[matched[0]]]
    for idx in matched[1:]:
        if idx == runs[-1][-1] + 1:
            runs[-1].append(idx)
        else:
            runs.append([idx])
    best = max(runs, key=len)
    return raw[tokens[best[0]][0]:tokens[best[-1]][1]]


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
        raw_stamp = _row_get(row, "sent_at")
        if raw_stamp in (None, ""):
            raw_stamp = _row_get(row, "timestamp")
        message_date = None
        if isinstance(raw_stamp, (int, float)) and not isinstance(raw_stamp, bool):
            message_date = int(raw_stamp)
        elif isinstance(raw_stamp, str) and raw_stamp.strip():
            try:
                from datetime import datetime
                parsed = datetime.fromisoformat(
                    raw_stamp.strip().replace("Z", "+00:00"))
                message_date = int(parsed.timestamp())
            except Exception:
                message_date = None
        out.append({
            "message_id": int(message_id),
            "name": _text(_row_get(row, "author_name")),
            "message_date": message_date,
            "thread_id": _as_int(_row_get(row, "thread_id")),
        })
    return out


_ACTIVE_MEMBER_STATUSES = frozenset({
    "member", "restricted", "administrator", "creator",
})


def _row_active_member(row: Any) -> bool:
    status = _text(_row_get(row, "membership_status")).casefold()
    if not status:
        status = _text(_row_get(row, "status")).casefold()
    flag = _row_get(row, "membership_is_member")
    if flag is None:
        flag = _row_get(row, "is_member")
    if status in ("left", "kicked", "banned"):
        return False
    if flag in (0, False):
        return False
    return bool(status in _ACTIVE_MEMBER_STATUSES or flag in (1, True))


async def _sync_state_proves_complete(db, chat_id: int, *, row_count: int
                                      ) -> tuple[bool, str]:
    """Verify one completed current directory version without freshness caps.

    A lone ``full`` flag or equal counts is insufficient: the signal must
    exist, have no source error/flood reason, have both counts present and
    equal, and the actual chat-scoped directory rows must match that finished
    participant count (including bots/deleted current participants).
    """
    getter = getattr(db, "get_tg_chat_sync_state", None)
    if not callable(getter):
        return False, "sync_state_method_missing"
    try:
        state = await getter(int(chat_id))
    except Exception:      # noqa: BLE001 — unreadable = not proof
        return False, "sync_state_unavailable"
    if not isinstance(state, Mapping):
        return False, "sync_state_missing"
    completeness = _text(state.get("completeness")).casefold()
    if completeness != "full":
        return False, "sync_incomplete"
    reason = _text(state.get("reason"))
    if reason:
        return False, "sync_error_reason"
    try:
        known_count = (int(state.get("known_count"))
                       if state.get("known_count") is not None else None)
        telegram_count = (int(state.get("telegram_count"))
                          if state.get("telegram_count") is not None else None)
        last_sync_at = int(state.get("last_sync_at") or 0)
        retry_after_at = int(state.get("retry_after_at") or 0)
    except (TypeError, ValueError):
        return False, "sync_counts_invalid"
    if known_count is None or telegram_count is None:
        return False, "sync_counts_missing"
    if telegram_count <= 0 or known_count != telegram_count:
        return False, "sync_count_mismatch"
    if last_sync_at <= 0:
        return False, "sync_not_completed"
    if retry_after_at > 0:
        return False, "sync_retry_pending"
    if int(row_count) != telegram_count:
        return False, "directory_count_mismatch"
    return True, ""


async def build_roster(*, chat_id: int, db=None, bot=None, reply=None,
                       aliases: Mapping[str, str] | None = None,
                       alias_ok: bool = True,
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
    directory_rows: list = []
    directory_loaded = False
    if db is not None:
        lister = getattr(db, "list_tg_identity_chat_rows", None)
        if not callable(lister):
            lister = getattr(db, "list_tg_identity_members", None)
        if callable(lister):
            try:
                rows = await lister(int(chat_id), limit=directory_limit)
                directory_loaded = True
            except Exception:      # noqa: BLE001 — registry unavailable
                logger.info("[addressee] identity directory unavailable | "
                            "chat=%s", chat_id, exc_info=True)
                rows = []
                identity_complete = False
                identity_reason = "directory_read_error"
            directory_rows = list(rows or ())
            active_rows = [row for row in directory_rows
                           if _row_active_member(row)]
            for row in directory_rows:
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
                complete, reason = await _sync_state_proves_complete(
                    db, int(chat_id), row_count=len(active_rows))
                if not complete:
                    identity_complete = False
                    identity_reason = reason
            if not alias_ok:
                identity_complete = False
                identity_reason = identity_reason or "alias_source_unavailable"
        else:
            identity_complete = False
            identity_reason = "directory_missing"
    else:
        identity_complete = False
        identity_reason = "no_database"

    if db is not None and not identity_complete:
        # Incomplete roster: visible real participants from existing sources
        # may be shown as checkable options, but never as proof of unique
        # current membership.  When the canonical directory is complete its
        # snapshot is the sole name source: recent authors / the model short
        # list cannot change the identity set.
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
                identity_complete = False
                identity_reason = identity_reason or "active_read_error"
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
        # Aliases enrich a real participant of this source chat; arbitrary
        # global IDs of other chats are not current group targets.
        if uid not in persons:
            continue
        _merge_person(persons, uid, alias=_text(alias), source="алиас")

    for uid_raw, data in (known_users or {}).items():
        uid = _as_int(uid_raw)
        if uid is None:
            continue
        if identity_complete and uid not in persons:
            # Complete directory snapshot is authoritative; the model's short
            # turn list cannot inject or remove identities.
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
            message_date=_as_int(getattr(reply, "message_date", None)),
            thread_id=_as_int(getattr(reply, "thread_id", None)),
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
            name=_text(item.get("name")), sources=("ссылка",),
            message_date=item.get("message_date"),
            thread_id=item.get("thread_id")))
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
    "AddresseeMatch", "FieldMatch", "match_roster", "anchor_fragment",
    "candidate_matches_mention", "roster_matches_mention",
    "identity_ambiguity_candidates", "name_forms_match",
]
