"""EPIC-LIVING-PERSONALITY §7 — семантический разбор и исполнение модерации.

Три обязанности, все серверные:

1. **Свободный текст → типизированное намерение.** Пользователь пишет как в
   живом разговоре («ограничить участника на день», «удалять новые медиа
   два часа», «удали это»). LLM выбирает ОДНУ зарегистрированную
   moderation capability и аргументы; никакой таблицы фраз, regex-классификатора
   или списка ключевых слов здесь нет. Набор возможностей — это
   ``MODERATION_CAPABILITIES``: добавление нового инструмента расширяет выбор
   модели, а не словарь.
2. **Идентичность и права — только сервер.** Модель может назвать цель словами
   и выбрать ``ref`` из реального списка кандидатов; она не является
   источником ``user_id``/``message_id``. Кандидаты собираются из reply,
   истории участников, Telegram username, display name, алиасов чата и
   проверенных ссылок на сообщения (``services.addressee_resolution``), а
   затем проверяются членство, защита (бот/владелец/администратор/сам
   покупатель) и фактические права бота.
3. **Исполнение одобренной возможности.** ``execute_capability`` выполняет
   ровно утверждённое действие узким Telegram-вызовом и возвращает честный
   исход; длительное правило удаления новых сообщений создаётся durable-строкой
   ``shop_moderation_rules`` и исполняется событийным хуком.

Модуль не публикует опросы и не принимает решений по голосам — это
``services.shop_vote_lifecycle``.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from config.settings import settings
from services import addressee_resolution as addressees
from services import shop_votes as votes
from services.shop_bot_rights import is_full_admin as _is_full_admin
from services.text_morphology import stem_word

logger = logging.getLogger(__name__)

#: Boolean administrator rights exposed by the Bot API member object.  The
#: snapshot is taken before demotion and drives the exact restoration; unknown
#: future fields are ignored instead of invented.
ADMIN_RIGHT_FIELDS: tuple[str, ...] = (
    "is_anonymous",
    "can_manage_chat",
    "can_delete_messages",
    "can_manage_video_chats",
    "can_restrict_members",
    "can_promote_members",
    "can_change_info",
    "can_invite_users",
    "can_post_stories",
    "can_edit_stories",
    "can_delete_stories",
    "can_send_welcome_messages",
    "can_post_messages",
    "can_edit_messages",
    "can_pin_messages",
    "can_manage_topics",
    "can_manage_direct_messages",
    "can_manage_tags",
)

#: Cadence of the existing directive runner for an admin-rights restoration
#: obligation.  It is a technical retry cadence on the one shared scheduler,
#: not a product limit: the obligation stays until it is settled or the owner
#: cancels it.
ADMIN_RESTORE_POLL_SECONDS = 60


def interactive_deadline_seconds() -> float:
    """Предел одного интерактивного разбора модерации.

    Берётся из именованной настройки
    ``SHOP_MODERATION_INTENT_DEADLINE_SECONDS`` (документированный дефолт 20 с),
    а не из локальной константы. Область — только интерактивный разбор
    ``parse_intent``/``parse_edit_intent``; при исчерпании пользователь
    получает предсказуемый ``llm_unavailable``. Число повторов, backoff,
    таймаут одного HTTP-ответа и общий бюджет остаются за транспортной
    политикой клиента (``max_attempts`` не задаётся).
    """
    return float(settings.SHOP_MODERATION_INTENT_DEADLINE_SECONDS)

# ── capability registry (единственный источник возможностей) ───────────────
CAP_MUTE = "mute"
CAP_KICK = "kick"
CAP_BAN = "ban"
CAP_DELETE_MESSAGE = "delete_message"
CAP_DELETE_NEW = "delete_new_messages"
#: Media restriction: blocks the named media kinds (or every media kind when
#: no per-kind scope is given) using Telegram's granular permission fields while
#: ordinary text stays allowed.  The reverse restores exactly the permissions
#: the shop removed, never a blanket "send everything".
CAP_MEDIA_RESTRICT = "media_restrict"
CAP_MEDIA_ALLOW = "media_allow"
#: Reverse actions are executed by the same executor and offered by the
#: semantic capability catalogue/pricing (own pricing modes, including
#: ``media_allow``); the interaction state machine returns typed decisions.
CAP_UNMUTE = "unmute"
CAP_UNBAN = "unban"
CAP_WARN = "warn"

#: Approved restriction actions whose meaning does not disappear when the
#: target is currently absent.  A voluntary leave never cancels them; the
#: executor attempts Telegram and otherwise keeps a durable deferred duty.
ABSENCE_DEFERRABLE_CAPABILITIES = frozenset(
    {CAP_MUTE, CAP_BAN, CAP_MEDIA_RESTRICT})

#: Actions for which absence from the chat does not make the effect meaningless
#: (delete message/rule and warn are independent of membership; a one-shot kick
#: is already fulfilled by absence; a reverse lift of an active durable
#: obligation must still be able to cancel it).  ``kick`` remains outside
#: ``ABSENCE_DEFERRABLE_CAPABILITIES`` so it never becomes a deferred ban.
ABSENCE_TOLERANT_CAPABILITIES = frozenset(
    {CAP_MUTE, CAP_BAN, CAP_MEDIA_RESTRICT,
     CAP_DELETE_MESSAGE, CAP_DELETE_NEW, CAP_WARN, CAP_KICK,
     CAP_UNMUTE, CAP_UNBAN, CAP_MEDIA_ALLOW})

#: Capabilities whose Telegram execution needs the target to stop being an
#: administrator first.  Deleting a message (or a standing delete rule) does
#: NOT need demotion, and reverse actions do not either.  A media restriction
#: is a native ``restrictChatMember`` call, so an administrator target must be
#: demoted exactly like mute/ban (the durable restoration obligation restores
#: the snapshot afterwards).
ADMIN_DEMOTION_CAPABILITIES = frozenset(
    {CAP_MUTE, CAP_BAN, CAP_KICK, CAP_MEDIA_RESTRICT})

#: Telegram документирует превращение слишком коротких/длинных ``until_date``
#: в бессрочное ограничение (менее 30 секунд или более 366 суток).
#: Executable/sellable minimum (catalog 60 s), not Telegram's 30 s raw floor.
MIN_RESTRICTION_SECONDS = 60
MAX_RESTRICTION_SECONDS = 366 * 86400


def _duration_bounds() -> tuple[int, int, int]:
    """Catalog-owned duration bounds (single source, no duplicated constant).

    Returns ``(catalog_min, per_sub_interval_max, logical_max)``.  The catalog
    minimum is 60 s: Telegram's documented 30 s platform floor plus 30 s of
    real quote-to-send safety margin (a native call with <30 s remaining is
    applied permanently).  A longer logical term is delivered as a chain of
    ``per_sub_interval_max`` windows.
    """
    from services import shop_catalog
    return (int(shop_catalog.MODERATION_MIN_DURATION_SECONDS),
            int(shop_catalog.MODERATION_MAX_DURATION_SECONDS),
            int(shop_catalog.MODERATION_MAX_LOGICAL_TERM_SECONDS))

#: Formal message-kind filter for a long delete obligation.  The model
#: chooses the semantic target ("only photos", "videos"); this enum is the
#: deterministic server contract, never a phrase list.
MATCH_MEDIA_VALUES = frozenset({
    "photo", "video", "document", "animation", "audio", "voice",
    "video_note", "sticker", "text",
})

#: Formal canonical order of the media kinds a restriction can name.  ``text``
#: is excluded on purpose: ``media_restrict`` keeps ordinary text allowed, so a
#: text-only filter is a different request and must not be silently widened.
MEDIA_RESTRICT_KIND_ORDER: tuple[str, ...] = (
    "photo", "video", "document", "animation", "audio", "voice",
    "video_note", "sticker",
)
_MEDIA_RESTRICT_FILTER_KINDS = frozenset(MEDIA_RESTRICT_KIND_ORDER)

#: Telegram Bot API granular ``ChatPermissions`` fields for each formal media
#: kind.  The Bot API has no separate animation/sticker fields: both live in
#: ``can_send_other_messages`` (with other non-media attachment kinds).  The
#: complete media set is the union of these seven fields.
MEDIA_KIND_PERMISSION_FIELDS: dict[str, tuple[str, ...]] = {
    "photo": ("can_send_photos",),
    "video": ("can_send_videos",),
    "document": ("can_send_documents",),
    "animation": ("can_send_other_messages",),
    "audio": ("can_send_audios",),
    "voice": ("can_send_voice_notes",),
    "video_note": ("can_send_video_notes",),
    "sticker": ("can_send_other_messages",),
}


def capability_supports_media_scope(capability: object) -> bool:
    """Whether a capability accepts a formal per-kind media scope."""
    return str(capability or "").strip().lower() in (
        CAP_DELETE_NEW, CAP_MEDIA_RESTRICT)


def media_permission_fields_for_match_media(
        match_media: object) -> tuple[str, ...]:
    """Telegram granular fields blocked by a canonical ``match_media`` value.

    An empty value is the complete media set (preserving the original
    whole-media contract).  A non-empty value is a canonical comma-separated
    subset of the closed media-kind enum; an unknown token is an error, never
    a silent fallback to all media.  Returned names follow the canonical
    ``MEDIA_SEND_PERMISSION_FIELDS`` order.
    """
    from services import moderation_interaction as interaction
    raw = str(match_media or "").strip().lower()
    if not raw:
        return tuple(interaction.MEDIA_SEND_PERMISSION_FIELDS)
    fields: set[str] = set()
    for token in (part.strip() for part in raw.split(",")):
        if not token:
            continue
        mapped = MEDIA_KIND_PERMISSION_FIELDS.get(token)
        if mapped is None:
            raise ValueError("unknown media kind: %s" % token)
        fields.update(mapped)
    if not fields:
        raise ValueError("empty media scope")
    return tuple(name for name in interaction.MEDIA_SEND_PERMISSION_FIELDS
                 if name in fields)


def _media_fields_from_mapping(mapping: object) -> tuple[str, ...]:
    """Restricted permission fields recorded by a media effect/directive.

    New rows persist the exact affected fields; earlier whole-media rows have
    no scope and remain the complete media set.  An unreadable/unknown stored
    scope conservatively keeps the whole set for that legacy row.
    """
    from services import moderation_interaction as interaction
    if not isinstance(mapping, Mapping):
        return tuple(interaction.MEDIA_SEND_PERMISSION_FIELDS)
    raw_fields = mapping.get("restricted_fields")
    if isinstance(raw_fields, (list, tuple)):
        allowed = set(interaction.MEDIA_SEND_PERMISSION_FIELDS)
        chosen = {str(name) for name in raw_fields if str(name) in allowed}
        if chosen:
            return tuple(name for name in interaction.MEDIA_SEND_PERMISSION_FIELDS
                         if name in chosen)
    raw_media = mapping.get("match_media")
    try:
        return media_permission_fields_for_match_media(raw_media)
    except ValueError:
        return tuple(interaction.MEDIA_SEND_PERMISSION_FIELDS)

#: Closed vocabulary of the same formal message kinds, including the Russian
#: nouns the specialized prompt uses to explain them.  The L1 structured plan
#: may spell the filter in either language and may join kinds without a comma
#: (the real 2.58.345 model emitted ``photo_video``); normalisation maps every
#: spelling to the canonical kind above.  This is an enum vocabulary, not a
#: phrase-to-action table: only these kinds are meaningful, and anything else
#: stays an unknown token.
_MEDIA_KIND_ALIASES = {
    "photo": "photo", "фото": "photo",
    "video": "video", "видео": "video",
    "document": "document", "документ": "document",
    "animation": "animation", "анимация": "animation",
    "audio": "audio", "аудио": "audio",
    "voice": "voice", "голосовое": "voice",
    "video_note": "video_note", "видеосообщение": "video_note",
    "sticker": "sticker", "стикер": "sticker",
    "text": "text", "текст": "text",
}

#: Filter separators are protocol punctuation, never content: commas/space and
#: the common joiners a model uses between enum values.  ``_``/``-`` are
#: handled inside a chunk so a real member such as ``video_note`` is not torn
#: apart before it is recognised; a chunk that is only ``_``/``-`` (the spaced
#: form ``photo - video``) is a separator too, never an unknown kind.
_MEDIA_FILTER_SEPARATORS = re.compile(r"[,\s/\\|+;&]+")
#: Grammatical conjunction between kinds («фото и видео»), not a media kind.
_MEDIA_FILTER_CONNECTIVES = frozenset({"и", "and"})
#: Longest-first segmentation of a joined chunk; underscore is not significant
#: for matching (``photo_video_note`` → ``photo`` + ``video_note``).
_MEDIA_KIND_SEGMENTS = tuple(sorted(
    ((alias.replace("_", ""), kind)
     for alias, kind in _MEDIA_KIND_ALIASES.items()),
    key=lambda item: len(item[0]), reverse=True))


def _segment_media_kinds(chunk: str) -> tuple[str, ...] | None:
    """Canonical kinds of one filter chunk, or ``None`` when it is unknown.

    A chunk is a single enum member (``photo``, ``video_note``) or several
    members joined without a separator (``photo_video``, ``фотовидео``).  The
    whole chunk must be covered by known kinds; a partially matched chunk is
    unknown and must not be silently narrowed.
    """
    direct = _MEDIA_KIND_ALIASES.get(chunk)
    if direct is not None:
        return (direct,)
    compact = chunk.replace("_", "").replace("-", "")
    if not compact:
        return None
    kinds: list[str] = []
    position = 0
    while position < len(compact):
        for key, kind in _MEDIA_KIND_SEGMENTS:
            if compact.startswith(key, position):
                kinds.append(kind)
                position += len(key)
                break
        else:
            return None
    return tuple(kinds) or None


def _media_filter_tokens(raw: object) -> tuple[str, ...]:
    """Formal message-kind tokens of a model-supplied media filter.

    The specialized intent parser accepts exactly one enum value, while the
    L1 structured plan may join several (for example ``"photo,video"`` or the
    real ``"photo_video"``).  Splitting on separators and segmenting a joined
    chunk by the closed kind vocabulary is protocol normalisation, not phrase
    matching: unknown tokens are returned unchanged for the caller to reject.
    """
    tokens: list[str] = []
    for chunk in _MEDIA_FILTER_SEPARATORS.split(
            str(raw or "").strip().lower()):
        if not chunk or chunk in _MEDIA_FILTER_CONNECTIVES \
                or not chunk.strip("_-"):
            continue
        kinds = _segment_media_kinds(chunk)
        if kinds is None:
            tokens.append(chunk)
        else:
            tokens.extend(kinds)
    return tuple(tokens)


#: Structured L1 plan markers that name the complete media set instead of one
#: message kind.  ``match_media`` is a free string in the L1 plan schema, and
#: the live P3 plan emitted the generic word ``media`` for «разреши присылать
#: медиа» while the specialized parser emitted no filter at all.  These are
#: protocol markers of the whole-media scope — the same closed-enum
#: normalisation as the kind aliases above — not a phrase-to-action table:
#: only an exact marker spelling (any separator between its words) is
#: recognised, and anything else stays unknown for the caller to refuse.
_WHOLE_MEDIA_FILTER_MARKERS = frozenset({
    "media", "all", "any",
    "allmedia", "mediaall", "anymedia",
    "медиа", "все", "всё", "всемедиа",
})


def _media_filter_names_whole_set(raw: object) -> bool:
    """True only when a filter denotes the complete media set.

    ``media_allow`` restores every media permission the shop's restriction
    removed and has no per-kind field, so a generic whole-media marker is
    exactly the reverse effect.  A proper subset (for example only photos) is
    not the whole set: allowing it as a whole-media grant would widen a
    permission the user did not ask for, so it stays unhonoured.
    """
    tokens = _media_filter_tokens(raw)
    if not tokens:
        return False
    compact = re.sub(r"[^0-9a-zа-яё]+", "", "".join(tokens))
    if compact in _WHOLE_MEDIA_FILTER_MARKERS:
        return True
    # A filter naming every blocked media kind (and nothing else, for example
    # no ``text``) is the same complete set.
    return set(tokens) == _MEDIA_RESTRICT_FILTER_KINDS


def _media_restrict_kinds(raw: object) -> tuple[str, ...] | None:
    """Canonical restricted kinds for a media-restriction filter.

    Returns ``()`` for the complete media set (generic marker or every blocked
    kind), a sorted subset tuple for a proper subset, and ``None`` for an
    unsupported filter (text, unknown token, mixed generic+kind).  This is the
    single formal boundary shared by ``build_intent`` and frozen validation.
    """
    if _media_filter_names_whole_set(raw):
        return ()
    tokens = _media_filter_tokens(raw)
    if not tokens:
        return None
    if any(token not in _MEDIA_RESTRICT_FILTER_KINDS for token in tokens):
        return None
    present = set(tokens)
    kinds = tuple(kind for kind in MEDIA_RESTRICT_KIND_ORDER
                  if kind in present)
    if len(kinds) == len(MEDIA_RESTRICT_KIND_ORDER):
        return ()
    return kinds


#: Шаг удаления хранится в ``shop_moderation_rules.cadence INTEGER``.
#: SQLite INTEGER — знаковое 64-битное значение; большее число не сохраняется
#: (``OverflowError`` уже после оплаты). Это технический предел хранилища,
#: а не продуктовое ограничение: принимается любое целое от 1 до этого числа.
MAX_CADENCE = (1 << 63) - 1


@dataclass(frozen=True)
class ModerationCapability:
    key: str
    title: str
    description: str
    needs_target_user: bool = True
    needs_duration: bool = False
    needs_reply_message: bool = False
    allows_cadence: bool = False
    #: A formal message-kind filter is meaningful for a standing delete rule.
    allows_media_filter: bool = False
    #: True only where the permanent native effect is actually implemented
    #: and sold (currently mute/ban).  A purely declarative flag is not enough:
    #: the catalog needs a real indefinite tier and the executor a permanent
    #: call.
    allows_indefinite: bool = False

    def as_prompt_row(self) -> dict:
        return {
            "capability": self.key,
            "title": self.title,
            "description": self.description,
            "requires": {
                "target_person": self.needs_target_user,
                "duration": self.needs_duration,
                "reply_message": self.needs_reply_message,
                "cadence": self.allows_cadence,
                "media_filter": self.allows_media_filter,
                "indefinite": self.allows_indefinite,
            },
        }


MODERATION_CAPABILITIES: dict[str, ModerationCapability] = {
    CAP_MUTE: ModerationCapability(
        key=CAP_MUTE,
        title="Мут",
        description=("Запретить участнику отправлять сообщения в этом чате: "
                     "на указанный срок или бессрочно. Требует срока либо "
                     "явной бессрочности."),
        needs_duration=True,
        allows_indefinite=True,
    ),
    CAP_KICK: ModerationCapability(
        key=CAP_KICK,
        title="Кик",
        description=("Однократно исключить участника из чата с возможностью "
                     "вернуться. Срок не нужен; это не бан."),
    ),
    CAP_BAN: ModerationCapability(
        key=CAP_BAN,
        title="Бан",
        description=("Запретить участнику вход в чат: на указанный срок или "
                     "бессрочно. Требует срока либо явной бессрочности."),
        needs_duration=True,
        allows_indefinite=True,
    ),
    CAP_DELETE_MESSAGE: ModerationCapability(
        key=CAP_DELETE_MESSAGE,
        title="Удалить одно сообщение",
        description=("Удалить конкретное сообщение. Нужна ссылка на него: "
                     "reply на сообщение или ссылка t.me на сообщение этого "
                     "чата."),
        needs_target_user=False,
        needs_reply_message=True,
    ),
    CAP_DELETE_NEW: ModerationCapability(
        key=CAP_DELETE_NEW,
        title="Удалять новые сообщения",
        description=("В течение указанного срока или бессрочно удалять новые "
                     "сообщения участника: каждое подходящее (N=1) или каждое "
                     "N-е. Можно ограничить только одним формальным типом "
                     "сообщений (фото, видео, текст и т.п.). Требует срока "
                     "либо явной бессрочности."),
        needs_duration=True,
        allows_cadence=True,
        allows_media_filter=True,
        allows_indefinite=True,
    ),
    CAP_MEDIA_RESTRICT: ModerationCapability(
        key=CAP_MEDIA_RESTRICT,
        title="Запрет медиа",
        description=("Запретить участнику отправлять медиа в этом чате: фото, "
                     "видео, документы, аудио, голосовые, видеосообщения, "
                     "стикеры и прочие вложения. Можно ограничить только "
                     "названные виды медиа. Обычные текстовые сообщения "
                     "остаются разрешены. Требует срока либо явной "
                     "бессрочности."),
        needs_duration=True,
        allows_indefinite=True,
        allows_media_filter=True,
    ),
    CAP_MEDIA_ALLOW: ModerationCapability(
        key=CAP_MEDIA_ALLOW,
        title="Снять запрет медиа",
        description=("Снять действующий запрет медиа, включая бессрочный. "
                     "Восстанавливает только те медиа-права, которые были до "
                     "запрета; текст и чужие ограничения не меняются."),
    ),
    CAP_UNMUTE: ModerationCapability(
        key=CAP_UNMUTE,
        title="Снять мут",
        description=("Снять действующее ограничение на отправку сообщений, "
                     "включая бессрочный мут."),
    ),
    CAP_UNBAN: ModerationCapability(
        key=CAP_UNBAN,
        title="Разбанить",
        description=("Снять запрет входа в чат, включая бессрочный бан. "
                     "Участник не возвращается автоматически."),
    ),
}


# ── checkout direction (canonical capability data, not wording) ─────────────
#: Formal compatibility ids of the SAME capability, not another direction: the
#: old keys of the indefinite ban variant (``services/shop_catalog.py``
#: ``MODERATION_PRICING_ACTION_ALIASES``), the existing media-restore timer key
#: (``services/shop_votes.py`` ``_CAPABILITY_TO_TIMER``) and the real L1 token
#: for a media restore.  A turn or an old card may name them; they resolve to
#: their canonical capability before any direction comparison.
CHECKOUT_ACTION_ALIASES: dict[str, str] = {
    "temp_ban": CAP_BAN,
    "ban_permanent": CAP_BAN,
    "permanent_ban": CAP_BAN,
    "media_unrestrict": CAP_MEDIA_ALLOW,
    "unmute_media": CAP_MEDIA_ALLOW,
}

#: Formal reverse families of the existing moderation capabilities.  The
#: direction of a restriction is a separate purchasable action, not a value of
#: the open order's action field.  This is protocol data over the canonical
#: capability names, not phrase matching; every request still passes the same
#: target/pricing/vote path.
REVERSE_CHECKOUT_ACTIONS: dict[str, frozenset[str]] = {
    CAP_MUTE: frozenset({CAP_UNMUTE}),
    CAP_MEDIA_RESTRICT: frozenset({CAP_UNMUTE, CAP_MEDIA_ALLOW}),
    CAP_BAN: frozenset({CAP_UNBAN}),
    CAP_UNMUTE: frozenset({CAP_MUTE, CAP_MEDIA_RESTRICT}),
    CAP_MEDIA_ALLOW: frozenset({CAP_MEDIA_RESTRICT}),
    CAP_UNBAN: frozenset({CAP_BAN}),
}


def canonical_checkout_action(value) -> str:
    """Canonical capability id for a formal action/order key."""
    name = str(value or "").strip().lower()
    return CHECKOUT_ACTION_ALIASES.get(name, name)


def reverse_actions_for(capability) -> frozenset[str]:
    """Every reverse direction of one open checkout, aliases included.

    The returned ids are exact formal values: canonical capability keys plus
    the compatibility keys that resolve to the same capability.  The handler
    also uses this to keep opposite directions out of the action-field editor.
    """
    reverse = REVERSE_CHECKOUT_ACTIONS.get(
        canonical_checkout_action(capability), frozenset())
    if not reverse:
        return frozenset()
    return frozenset(reverse | {
        alias for alias, target in CHECKOUT_ACTION_ALIASES.items()
        if target in reverse})


def is_reverse_action(open_capability, action) -> bool:
    """Whether ``action`` is the opposite direction of the open checkout."""
    opened = canonical_checkout_action(open_capability)
    if not opened:
        return False
    chosen = canonical_checkout_action(action)
    if not chosen or chosen == opened:
        return False
    return chosen in reverse_actions_for(opened)


def is_reverse_capability(capability) -> bool:
    """Whether this capability lifts an existing restriction by itself.

    The formal reverse set is owned by ``moderation_interaction``; this helper
    only normalizes the compatibility action aliases before the lookup.  A
    reverse target may legitimately be a currently banned/restricted member,
    which is why the canonical identity resolver is asked not to turn that
    live membership state into "never known".
    """
    from services import moderation_interaction as interaction
    return canonical_checkout_action(capability) in interaction.REVERSE_ACTIONS


#: Stable machine reason for refusing to turn an open order's action into its
#: opposite direction.  The opposite direction is a separate order; the open
#: row, fingerprint, revision and card must stay as they are.  The text lives
#: here (not in the Telegram handler) because the durable intake is the
#: authoritative boundary: the pre-L1 reply-to-card path reaches it without
#: passing the handler's L1 reverse guard.
REVERSE_ACTION_REASON = "reverse_action"
REVERSE_ACTION_TEXT = (
    "Противоположное действие оформляется отдельным заказом. Это оформление "
    "не изменено. Опиши новое действие сообщением.")


class IntentError(ValueError):
    """Намерение не может быть построено; ``reason_code`` — машинный код."""

    def __init__(self, reason_code: str):
        super().__init__(str(reason_code))
        self.reason_code = str(reason_code or "intent_invalid")[:96]


@dataclass(frozen=True)
class IntentDraft:
    """Типизированное намерение после серверной проверки.

    ``target_user_id`` — только реальный Telegram id (из reply или канонического
    серверного разрешения), не из текста и не из аргументов модели.
    ``revision`` — immutable отпечаток намерения.
    """

    capability: str
    target_user_id: int | None = None
    target_label: str = ""
    target_username: str = ""
    target_message_id: int | None = None
    target_message_date: int | None = None
    target_message_thread_id: int | None = None
    duration_seconds: int | None = None
    indefinite: bool = False
    cadence: int = 1
    #: Formal message-kind filter for ``delete_new_messages``; empty = any.
    match_media: str = ""
    #: Periodic moderation: the schedule of occurrences (existing
    #: managed_directives trigger shape) and the duration of ONE occurrence.
    #: ``duration_seconds`` remains the purchased obligation term, not the
    #: per-occurrence effect.
    schedule: dict | None = None
    effect_duration_seconds: int | None = None
    reason: str = ""
    proposal_text: str = ""
    revision: str = ""
    long_term_mode: str = ""
    requested_duration_seconds: int | None = None
    #: The target is an administrator and the purchased action needs a
    #: temporary demotion.  Server fact from ``verify_target``; it only drives
    #: the compact pre-confirmation note and the execution obligation.
    admin_demotion_required: bool = False
    #: Baseline of the exact restriction a reverse action is authorized to
    #: lift (until/indefinite/resource identity), captured at preview/confirm
    #: and rechecked at execution so a later replacement is never removed.
    restriction_expected_until: int | None = None
    restriction_expected_indefinite: bool | None = None
    restriction_expected_revision: int | None = None
    restriction_expected_effect_key: str = ""
    #: Source forum topic of the checkout (context preserved into votes).
    thread_id: int | None = None

    def as_params(self) -> dict:
        """Плоские params для frozen quote (только JSON-примитивы)."""
        params: dict[str, Any] = {"capability": self.capability}
        if self.target_user_id is not None:
            params["target_user_id"] = int(self.target_user_id)
        if self.target_username:
            # Имя/username в заголовке опроса — из проверенного reply, не из
            # свободного текста и не из аргументов модели.
            params["target_username"] = str(self.target_username).lstrip("@")[:64]
        if self.target_label:
            # Verified display name from the resolved target; bounded metadata
            # that also lets the outcome reaction distinguish the participant
            # from the initiator without re-reading the durable session.
            params["target_label"] = sanitize_target_label(
                self.target_label)[:128]
        if self.target_message_id is not None:
            params["message_id"] = int(self.target_message_id)
        if self.target_message_date is not None:
            params["message_date"] = int(self.target_message_date)
        if self.target_message_thread_id is not None:
            params["message_thread_id"] = int(self.target_message_thread_id)
        if self.indefinite:
            # Never a far-future duration or a 366-day substitute.
            params["indefinite"] = True
        elif self.duration_seconds is not None:
            params["duration_seconds"] = int(self.duration_seconds)
        if self.capability == CAP_DELETE_NEW:
            params["cadence"] = int(self.cadence)
        if capability_supports_media_scope(self.capability) \
                and self.match_media:
            params["match_media"] = str(self.match_media)
        if self.schedule:
            params["schedule"] = dict(self.schedule)
            if self.effect_duration_seconds is not None:
                params["effect_duration_seconds"] = int(
                    self.effect_duration_seconds)
        if self.admin_demotion_required:
            params["admin_demotion_required"] = True
        if self.revision:
            params["proposal_revision"] = self.revision[:64]
        if self.long_term_mode:
            params["long_term_mode"] = str(self.long_term_mode)
        if self.requested_duration_seconds:
            params["requested_duration_seconds"] = int(
                self.requested_duration_seconds)
        if self.restriction_expected_until is not None:
            params["restriction_expected_until"] = int(
                self.restriction_expected_until)
        if self.restriction_expected_indefinite is not None:
            params["restriction_expected_indefinite"] = bool(
                self.restriction_expected_indefinite)
        if self.restriction_expected_revision is not None:
            params["restriction_expected_revision"] = int(
                self.restriction_expected_revision)
        if self.restriction_expected_effect_key:
            params["restriction_expected_effect_key"] = str(
                self.restriction_expected_effect_key)
        if self.thread_id is not None:
            params["thread_id"] = int(self.thread_id)
        return params

    def as_intent(self) -> dict:
        data = self.as_params()
        # The full proposal is durable vote data, not a grant parameter: grant
        # params have a formal 256-char metadata bound, so keeping the text
        # here (TEXT columns/JSON) is what prevents meaning loss.  No
        # truncation: only delivery-time splitting may split a long proposal.
        if self.proposal_text:
            data["proposal_text"] = self.proposal_text
        data["target_label"] = sanitize_target_label(self.target_label)[:128]
        data["target_username"] = str(self.target_username or "").lstrip("@")[:64]
        if self.reason:
            data["reason"] = self.reason[:200]
        return data


# ── LLM parse ──────────────────────────────────────────────────────────────
_SYSTEM_PROMPT = (
    "Ты разбираешь просьбу о модерации чата. Верни СТРОГО один JSON-объект "
    "без пояснений и без markdown. Поля: capability (одна из перечисленных "
    "возможностей), duration_seconds (целое число секунд или null), "
    "indefinite (true, если пользователь явно просит бессрочно/навсегда/"
    "без срока для возможности, где indefinite=true; иначе false), cadence "
    "(целое N>=1 или null), match_media (photo|video|document|animation|"
    "audio|voice|video_note|sticker|text или null: для удаления новых "
    "сообщений — ровно один формальный тип; для запрета медиа — перечисленные "
    "через запятую виды, если пользователь ограничил только их; иначе null), "
    "effect_duration_seconds (длительность ОДНОГО эффекта для периодического "
    "поручения; null для одноразового), schedule (расписание периодического "
    "поручения: {\"kind\":\"interval\",\"every\":<секунды>} или "
    "{\"kind\":\"calendar\",\"freq\":\"daily|weekly|monthly\","
    "\"at\":\"HH:MM\",\"weekday\":null,\"monthday\":null}; null для "
    "одноразового), "
    "target_fragment (дословный фрагмент текста пользователя, "
    "называющий именно цель действия; не дописывай и не перефразируй его; "
    "или null), target_via_reply (true, если цель — автор сообщения, на "
    "которое отвечает пользователь, например «него»), "
    "target_ref (ref одного кандидата из списка в "
    "контексте: reply, pN или mN; или null), target_refs (список ВСЕХ "
    "реально подходящих ref кандидатов, если под имя в любой форме, включая "
    "падеж, подходят несколько разных людей; не выбирай одного из них), "
    "target_username (точный "
    "@username из текста без @ или null), target_mention (слова, которыми "
    "пользователь назвал участника, или null), reason (короткая причина по "
    "правилам чата или null), needs_clarification (true/false), clarify_target "
    "(true, если именно цель-участник остаётся невыясненной, иначе false), question "
    "(один короткий вопрос, если не хватает обязательного параметра, иначе "
    "null). Если indefinite=true, duration_seconds должен быть null; "
    "бессрочность — отдельный срок, а не большое число секунд. "
    "Определяй цель действия по смыслу обращения, контексту разговора и "
    "реальным кандидатам. Имя, фамилия, склонение, сокращение, ник, "
    "прозвище, прежнее имя и @username могут относиться к одной личности. "
    "Выбирай только подтверждённую ссылку на кандидата; не выдумывай "
    "идентификаторы. Если не удалось выбрать кандидата, сохрани названное "
    "пользователем имя или username для серверного поиска. Если пользователь "
    "назвал числовой Telegram ID участника, сохрани это число в target_username "
    "без слов — сервер проверит его как идентификатор. "
    "Различай адресата просьбы, инициатора и цель действия. Упоминание "
    "самого бота может обозначать как обращение к нему, так и намерение "
    "применить действие к нему самому. Если бот является целью, сохраняй "
    "это намерение; допустимость действия проверяет сервер. "
    "Если пользователь указывает цель ответом на сообщение участника, "
    "используй соответствующую reply-связь. Ответ на собственный вопрос "
    "бота сам по себе не означает, что целью является бот. При явном "
    "исправлении цели используй новые сведения вместо прежних. Если "
    "пользователь явно назвал другого участника, не подменяй его автором "
    "сообщения, на которое он отвечает. "
    "Различай одного участника, несколько участников, весь чат и действия "
    "над самим чатом. Не превращай описание группы людей или всего чата в "
    "имя одного человека. Не подменяй составное поручение произвольной "
    "частью исходной задачи. "
    "Если имени соответствуют несколько реальных кандидатов, заполни "
    "target_refs всеми ими, не выбирай одного и выставь needs_clarification=true, "
    "clarify_target=true. Если кандидат один — укажи его в target_ref. "
    "При неоднозначности сохрани имеющиеся сведения и уточни только то, "
    "чего действительно не хватает. Если твой вопрос явно просит выбрать "
    "участника, выставь clarify_target=true, даже если capability уже выбрана; "
    "не ставь его для вопросов о сроке или условии действия. "
    "Поле action_named — true, если пользователь сам назвал действие или "
    "возможность в этом сообщении; false, если сообщение только уточняет "
    "срок, условие или участника уже оформляемого действия. "
    "Не придумывай capability, не придумывай идентификаторы, не добавляй "
    "полей. Если просьба не про модерацию — needs_clarification=true и "
    "question с просьбой уточнить. Срок понимай буквально: «день»=86400, "
    "«час»=3600, «два часа»=7200, «неделя»=604800. "
    "Для удаления новых сообщений: если условие отбора — ровно один "
    "формальный тип сообщения (фото, видео, документ, анимация, аудио, "
    "голосовое, видеосообщение, стикер или текст), укажи его в match_media. "
    "Если условие сложнее (содержание, слова, смысл) или неоднозначно, не "
    "подменяй его удалением всех сообщений: needs_clarification=true и "
    "коротко уточни, какой формальный тип сообщений удалять. "
    "Для запрета медиа (media_restrict): если пользователь назвал только "
    "часть видов медиа (например, фото или фото и видео), перечисли эти виды "
    "в match_media через запятую (photo, video, document, animation, audio, "
    "voice, video_note, sticker); если запрещены все медиа — match_media=null. "
    "Не расширяй названный набор до всех медиа; если условие включает текст "
    "или неизвестный/сложный признак, needs_clarification=true. "
    "Для периодической модерации («каждый вечер…», «каждые два часа…») "
    "duration_seconds — срок всего обязательства, effect_duration_seconds — "
    "длительность одного ограничения, schedule — само расписание. Для "
    "«каждого вечера» используй calendar daily с локальным временем начала "
    "вечера; часовой пояс и дату начала добавит сервер. Не превращай "
    "периодическое ограничение в один бессрочный эффект."
)


def _catalogue_text() -> str:
    rows = [cap.as_prompt_row() for cap in MODERATION_CAPABILITIES.values()]
    return json.dumps(rows, ensure_ascii=False, sort_keys=True)


def _context_block(*, chat_title: str, reply_author: Mapping | None,
                   buyer_is_reply_author: bool,
                   candidates_block: str = "", bot=None) -> str:
    lines = [f"Чат: {chat_title or 'без названия'}."]
    if reply_author:
        lines.append(
            "Пользователь ответил на сообщение участника: "
            f"имя={reply_author.get('name', '')!r}, "
            f"username={('@' + str(reply_author.get('username'))) if reply_author.get('username') else 'нет'}, "
            f"это сам покупатель={buyer_is_reply_author}.")
    else:
        lines.append("Пользователь НЕ ответил на сообщение участника.")
    bot_line = _bot_identity_line(bot)
    if bot_line:
        lines.append(bot_line)
    if candidates_block:
        lines.append(candidates_block)
    lines.append("Доступные возможности: " + _catalogue_text())
    return "\n".join(lines)


def _extract_json(raw: str) -> dict:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise IntentError("parse_invalid")
    try:
        data = json.loads(text[start:end + 1])
    except (TypeError, ValueError) as exc:
        raise IntentError("parse_invalid") from exc
    if not isinstance(data, dict):
        raise IntentError("parse_invalid")
    return data


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = int(value)
    return number if number > 0 else None


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class ParsedIntent:
    capability: str = ""
    duration_seconds: int | None = None
    indefinite: bool = False
    cadence: int | None = None
    match_media: str = ""
    schedule: dict | None = None
    effect_duration_seconds: int | None = None
    target_ref: str = ""
    target_username: str = ""
    target_mention: str = ""
    #: Verbatim fragment of the user's own message naming the target.
    target_fragment: str = ""
    #: Semantic fact: the user pointed at the replied-to author ("него"/"его").
    target_via_reply: bool = False
    #: Semantic fact: the user targets themselves ("меня"/"себе").
    target_self: bool = False
    #: All real candidate refs the semantic parser matched for one name.
    target_refs: tuple[str, ...] = ()
    #: Real server candidate records for an ambiguous name selection:
    #: tuple of (user_id, name, username).
    target_candidates: tuple[tuple[int, str, str], ...] = ()
    # Server-resolved identity (never from model text).  ``target_resolution``
    # carries the typed canonical status so a failed lookup is reported as a
    # concrete reason instead of re-asking the same username.
    target_user_id: int | None = None
    target_resolution: str = ""
    reason: str = ""
    needs_clarification: bool = False
    question: str = ""
    clarify_target: bool | None = None
    #: Explicit semantic fact of THIS turn: the user's own words named the
    #: action (``True``) versus only a parameter of an already-offered action
    #: (``False``).  ``None`` means the model did not state it (older/other
    #: transport); callers must then keep their previous conservative rule.
    #: This is not a phrase table: the model reads the meaning, the flag makes
    #: the difference between "на час" and "замуть на час" explicit instead of
    #: guessing from the defaulted capability.
    action_named: bool | None = None
    #: Explicit choice for terms longer than one native Telegram window:
    #: "exact" (renewable finite term) or "indefinite".
    long_term_mode: str = ""
    #: Original finite duration the user asked before choosing the mode.
    requested_duration_seconds: int | None = None


SCHEDULE_KINDS = frozenset({"interval", "calendar"})
CALENDAR_FREQS = frozenset({"daily", "weekly", "monthly"})


def _parse_schedule(raw: Any) -> dict | None:
    """Validate the model's periodic schedule shape (server adds tz/anchor)."""
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise IntentError("schedule_invalid")
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in SCHEDULE_KINDS:
        raise IntentError("schedule_invalid")
    if kind == "interval":
        every = _positive_int(raw.get("every"))
        if every is None:
            raise IntentError("schedule_invalid")
        return {"kind": "interval", "every": int(every)}
    freq = str(raw.get("freq") or "").strip().lower()
    if freq not in CALENDAR_FREQS:
        raise IntentError("schedule_invalid")
    at = _clean_text(raw.get("at"), 8)
    if not at:
        raise IntentError("schedule_invalid")
    clean: dict[str, Any] = {"kind": "calendar", "freq": freq, "at": at}
    if str(raw.get("tz") or "").strip():
        clean["tz"] = str(raw.get("tz")).strip()
    if str(raw.get("anchor_date") or "").strip():
        clean["anchor_date"] = str(raw.get("anchor_date")).strip()
    if freq == "weekly":
        weekday = _int_or_none(raw.get("weekday"))
        if weekday is None or not 0 <= weekday <= 6:
            raise IntentError("schedule_invalid")
        clean["weekday"] = int(weekday)
    if freq == "monthly":
        monthday = _int_or_none(raw.get("monthday"))
        if monthday is None or not 1 <= monthday <= 31:
            raise IntentError("schedule_invalid")
        clean["monthday"] = int(monthday)
    return clean


async def resolve_schedule(chat_id: int, schedule: Mapping | None) -> dict | None:
    """Add the server-owned chat zone and anchor date to a calendar schedule.

    The model chooses the local wall time/frequency; it never chooses the
    timezone or invents an absolute UTC instant (§3). Interval schedules need
    no zone. Idempotent for an already-resolved trigger.
    """
    clean = _parse_schedule(schedule)
    if clean is None or clean.get("kind") != "calendar":
        return clean
    if clean.get("tz") and clean.get("anchor_date"):
        return clean
    import datetime as _dt
    try:
        from services import chat_clock
        tz, _source, _version = await chat_clock.resolve_chat_timezone(
            int(chat_id))
    except Exception:      # noqa: BLE001 — no zone = fail closed
        return None
    if not tz:
        return None
    try:
        from zoneinfo import ZoneInfo
        day = _dt.datetime.now(ZoneInfo(tz)).date().isoformat()
    except Exception:      # noqa: BLE001
        return None
    clean["tz"] = str(tz)
    clean["anchor_date"] = day
    return clean


def parse_llm_intent(raw: str) -> ParsedIntent:
    """Строгий разбор ответа модели; неизвестная capability не принимается."""
    data = _extract_json(raw)
    capability = _clean_text(data.get("capability"), 64).lower()
    if capability and capability not in MODERATION_CAPABILITIES:
        raise IntentError("unsupported_capability")
    needs = bool(data.get("needs_clarification"))
    question = _clean_text(data.get("question"), 300)
    if needs and not capability and not question:
        raise IntentError("parse_invalid")
    # Keep the model's explicit signal even when it is not a formal Telegram
    # username (for example a display name): resolution will ask instead of
    # silently falling back to the reply author or an established target.
    username = _clean_text(data.get("target_username"), 64).lstrip("@")
    indefinite = bool(data.get("indefinite"))
    duration = _positive_int(data.get("duration_seconds"))
    if indefinite:
        # The model's explicit indefinite signal must not smuggle a duration.
        duration = None
    raw_media = _clean_text(data.get("match_media"), 128).lower()
    if raw_media in ("", "any", "all"):
        match_media = ""
    elif raw_media in MATCH_MEDIA_VALUES:
        match_media = raw_media
    elif capability in (CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW, CAP_MUTE) and (
            _media_filter_names_whole_set(raw_media)
            or _media_restrict_kinds(raw_media) is not None):
        match_media = raw_media
    else:
        raise IntentError("condition_invalid")
    raw_refs = data.get("target_refs")
    target_refs: tuple[str, ...] = ()
    if isinstance(raw_refs, list):
        cleaned = [
            _clean_text(item, 32) for item in raw_refs
            if isinstance(item, (str, int)) and not isinstance(item, bool)
            and _clean_text(item, 32)
        ]
        target_refs = tuple(dict.fromkeys(cleaned))
    return ParsedIntent(
        capability=capability,
        duration_seconds=duration,
        indefinite=indefinite,
        cadence=_positive_int(data.get("cadence")),
        match_media=match_media,
        schedule=_parse_schedule(data.get("schedule")),
        effect_duration_seconds=_positive_int(
            data.get("effect_duration_seconds")),
        target_ref=_clean_text(data.get("target_ref"), 32),
        target_username=username,
        target_mention=_clean_text(data.get("target_mention"), 128),
        target_fragment=_clean_text(data.get("target_fragment"), 128),
        target_via_reply=bool(data.get("target_via_reply")),
        target_self=bool(data.get("target_self")),
        target_refs=target_refs,
        reason=_clean_text(data.get("reason"), 200),
        needs_clarification=needs,
        question=question,
        clarify_target=(data.get("clarify_target")
                        if isinstance(data.get("clarify_target"), bool) else None),
        action_named=(data.get("action_named")
                      if isinstance(data.get("action_named"), bool) else None),
    )


def _bot_identity(bot) -> tuple[str, int | None, str]:
    """Formal identity of the bot itself, never a hardcoded user/name.

    ``aiogram.Bot`` caches the result of ``getMe`` in ``_me``; production
    startup calls it before the Direct/shop routers are used.  Reading that
    cache keeps the own-bot refusal available without another network call;
    an explicit ``username``/name attribute (test or transport wrapper) still
    wins for compatibility.
    """
    if bot is None:
        return "", None, ""
    cached = getattr(bot, "_me", None)
    username = str(
        getattr(bot, "username", "")
        or getattr(cached, "username", "")
        or getattr(bot, "_bot_username", "") or "").lstrip("@").casefold()
    raw_id = getattr(bot, "id", None)
    try:
        user_id = int(raw_id) if raw_id is not None else None
    except (TypeError, ValueError):
        user_id = None
    name = " ".join(str(
        getattr(bot, "first_name", "")
        or getattr(cached, "first_name", "")
        or getattr(bot, "character_name", "") or "").split()).casefold()
    return username, user_id, name


def is_bot_target(*, bot=None, username: str = "",
                  user_id: int | None = None, name: str = "") -> bool:
    """True when an identity is the bot itself, not a moderation target."""
    bot_username, bot_id, bot_name = _bot_identity(bot)
    token = str(username or "").lstrip("@").strip().casefold()
    if token and bot_username and token == bot_username:
        return True
    if user_id is not None and bot_id is not None:
        try:
            if int(user_id) == int(bot_id):
                return True
        except (TypeError, ValueError):
            pass
    label = " ".join(str(name or "").split()).casefold().lstrip("@")
    if not label:
        return False
    if bot_username and label == bot_username:
        return True
    return bool(bot_name and label == bot_name)


def _bot_identity_line(bot) -> str:
    bot_username, _bot_id, bot_name = _bot_identity(bot)
    bits = []
    if bot_username:
        bits.append("@" + bot_username)
    if bot_name:
        bits.append(bot_name)
    if not bits:
        return ""
    # Only the dynamic own identity plus the brief addressee-vs-target rule.
    # The full distinction (address vs action target, server admissibility) is
    # owned by ``_SYSTEM_PROMPT``; duplicating it here would contradict it.
    return ("Этот бот: " + ", ".join(bits) + ". Различай адресата обращения и "
            "цель действия по смыслу сообщения.")



#: A formal Telegram @username typed in the user's own message.  This is
#: protocol syntax (an exact identity key), not a semantic phrase: it is
#: matched as a token, not by wording.  The lookbehind keeps e-mail addresses
#: and URL paths out; the lookahead ends the token at punctuation.
_TEXT_USERNAME_RE = re.compile(r"(?<![\w@/])@([A-Za-z0-9_]{4,32})(?![\w])")


def _text_usernames(text: str, *, bot=None) -> tuple[str, ...]:
    """Distinct @usernames the user typed, excluding the bot's own name.

    The parser is asked to keep an explicit @username in ``target_username``,
    but live P3 evidence (journey14) shows it can drop the literal token and
    return an unrelated roster ref instead.  A username typed by the user is
    the strongest identity key in the existing contract (``resolve_target``:
    "A Telegram @username is a formal key"), so the message itself is read
    here as a cross-check.  Several distinct names mean the sentence does not
    identify one person; the model's semantic choice stays in charge.
    """
    bot_username, _bot_id, _bot_name = _bot_identity(bot)
    found: list[str] = []
    seen: set[str] = set()
    for match in _TEXT_USERNAME_RE.finditer(str(text or "")):
        token = match.group(1)
        key = token.casefold()
        if bot_username and key == bot_username:
            # Addressing the bot is not the action target.
            continue
        if key in seen:
            continue
        seen.add(key)
        found.append(token)
    return tuple(found)


#: Word tokens of an identity label.  This is purely lexical grounding of the
#: *user's own words*: it never interprets intent, it only answers whether a
#: model-supplied name appears in the message the user typed.  A paraphrase the
#: model produced (for example «Сергей» when the user typed only ``@u6003``)
#: is not grounded and therefore cannot outrank a differently named target.
_IDENTITY_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

#: Canonical resolution statuses that prove the named person is not a usable
#: participant (as opposed to a temporary source failure).  Only these make a
#: named, grounded identity a real competing target.
DEFINITIVE_UNRESOLVED = frozenset({
    "invalid_username", "unknown_user", "not_member", "username_changed",
    "name_changed", "not_a_user",
})


def identity_words(value: Any) -> tuple[str, ...]:
    """Lower-cased word tokens (>=3 letters) of a name/label/text."""
    return tuple(
        word.casefold()
        for word in _IDENTITY_WORD_RE.findall(" ".join(str(value or "").split()))
        if len(word) >= 3
    )


def _word_same(left: str, right: str) -> bool:
    """True when two name words are ordinary forms of the same word.

    Delegates to the shared addressee word-form matcher so moderation and
    purchased tasks resolve arbitrary names identically.
    """
    return addressees.name_forms_match(left, right)


def _label_occurs(label: str, body: str) -> bool:
    """True when *label* occurs in *body* as a standalone token sequence."""
    if not label or not body:
        return False
    return re.search(rf"(?<![\w@]){re.escape(label)}(?!\w)", body) is not None


def identity_label_matches(left: Any, right: Any) -> bool:
    """True when two labels name the same identity (inflection included)."""
    left_label = " ".join(str(left or "").split()).casefold()
    right_label = " ".join(str(right or "").split()).casefold()
    if not left_label or not right_label:
        return False
    if left_label == right_label:
        return True
    if _label_occurs(left_label, right_label) or _label_occurs(
            right_label, left_label):
        return True
    left_words = identity_words(left_label)
    right_words = identity_words(right_label)
    return any(_word_same(a, b) for a in left_words for b in right_words)


def identity_named_in_text(value: Any, text: Any, *, bot=None) -> bool:
    """True when the user's own message literally names this identity.

    An ``@username`` is protocol syntax and must appear as the exact token; a
    display name/nickname is grounded when one of its word roots appears in the
    message.  This is not a meaning classifier: semantic target choice stays
    with the model, while this check only rejects a model-supplied label that
    the user never actually wrote.
    """
    label = " ".join(str(value or "").split())
    if not label:
        return False
    if label.startswith("@"):
        token = label.lstrip("@").casefold()
        return any(name.casefold() == token
                   for name in _text_usernames(text, bot=bot))
    return identity_label_matches(label, text)


def target_label_matches_candidate(candidate, label: Any) -> bool:
    """True when *label* is a name/username of this resolved candidate."""
    if candidate is None:
        return False
    token = " ".join(str(label or "").split()).lstrip("@").casefold()
    if not token:
        return False
    username = str(getattr(candidate, "username", "") or "").lstrip("@").casefold()
    if username and token == username:
        return True
    values = [getattr(candidate, "name", "")]
    values.extend(getattr(candidate, "aliases", ()) or ())
    return any(identity_label_matches(label, value) for value in values if value)


def candidate_for_target(parsed: ParsedIntent, roster) -> Any:
    """Return the roster candidate a materialized target names, if any.

    Identity evidence is compared on the canonical candidate (username, live
    display name, aliases) rather than on the model's paraphrase.
    """
    if roster is None:
        return None
    ref = str(getattr(parsed, "target_ref", "") or "").strip()
    if ref and ref != "reply":
        candidate = roster.get(ref)
        if candidate is not None:
            return candidate
    username = str(getattr(parsed, "target_username", "") or "").strip().lstrip("@")
    if username:
        matches = roster.find_username(username)
        if len(matches) == 1:
            return matches[0]
    user_id = getattr(parsed, "target_user_id", None)
    if user_id is not None:
        for item in roster.persons():
            if item.user_id is not None and int(item.user_id) == int(user_id):
                return item
    return None


def candidate_named_in_text(candidate, text: Any, *, bot=None) -> bool:
    """True when the user's message names this candidate."""
    if candidate is None:
        return False
    username = str(getattr(candidate, "username", "") or "").strip().lstrip("@")
    if username and identity_named_in_text("@" + username, text, bot=bot):
        return True
    values = [getattr(candidate, "name", "")]
    values.extend(getattr(candidate, "aliases", ()) or ())
    return any(value and identity_named_in_text(value, text, bot=bot)
               for value in values)


def target_named_in_text(target: ReplyTarget | None, text: Any, *,
                         roster=None, bot=None) -> bool:
    """True when the user's message names this concrete target.

    A username must appear as the exact typed token; a display name must be
    grounded by its words.  This only checks whether the user wrote the
    identity, never what the user meant.
    """
    if target is None:
        return False
    username = str(getattr(target, "username", "") or "").strip().lstrip("@")
    if username and identity_named_in_text("@" + username, text, bot=bot):
        return True
    name = str(getattr(target, "name", "") or "").strip()
    if name and identity_named_in_text(name, text, bot=bot):
        return True
    user_id = getattr(target, "user_id", None)
    if user_id is not None and roster is not None:
        for item in roster.persons():
            if item.user_id is not None and int(item.user_id) == int(user_id):
                return candidate_named_in_text(item, text, bot=bot)
    return False


async def _mention_conflict_ids(mention: str, roster, lookup_member=None
                                ) -> set[int]:
    """Live chat-scoped ids for a display-name conflict (never non-members).

    Global aliases may name a person who is not a member of this chat (or has
    left).  Such an alias is not a competing *current chat target* and must
    not block an explicit @username of a real present participant.  Unknown
    membership stays conservative (included) unless a live lookup proves
    absence.  The lookup callback is the same canonical membership seam used
    by the resolver; intake caches its results.
    """
    if not mention or roster is None:
        return set()
    matches = addressees.roster_matches_mention(
        roster, mention, include_bots=True, include_inactive=True)
    if not matches:
        return set()
    result: set[int] = set()
    for item in matches:
        uid = getattr(item, "user_id", None)
        if uid is None:
            continue
        status = str(getattr(item, "membership_status", "") or "").strip().lower()
        present: bool | None = None
        if status in ("left", "kicked", "banned"):
            present = False
        elif status in ("member", "creator", "administrator", "restricted"):
            present = True
        if present is None and lookup_member is not None:
            try:
                member = lookup_member(int(uid))
                if hasattr(member, "__await__"):
                    member = await member
            except Exception:      # noqa: BLE001 — unknown = conservative
                member = None
            if member is not None:
                mstatus = _status_value(member)
                if mstatus == "restricted":
                    present = bool(getattr(member, "is_member", False))
                elif mstatus in ("member", "creator", "administrator"):
                    present = True
                elif mstatus in ("left", "kicked", "banned"):
                    present = False
        if present is not False:
            result.add(int(uid))
    return result


def _candidate_option(candidate) -> tuple[int, str, str]:
    return (int(candidate.user_id),
            str(candidate.name or candidate.username or ""),
            str(candidate.username or "").lstrip("@"))


def _name_mention_candidates(value: str, roster, *,
                             include_inactive: bool = False) -> list:
    """All roster people whose identity form matches the mentioned name.

    The shared addressee matcher handles arbitrary names, aliases, nicknames
    and ordinary inflections over the real roster; no name list or per-name
    special case lives here.
    """
    return list(addressees.roster_matches_mention(
        roster, value, include_inactive=include_inactive))


async def _apply_typed_handle_constraint(
        parsed: ParsedIntent, *, roster, chat_id: int | None,
        db=None, bot=None, mtproto=None, text: str = "",
        allow_banned: bool = False, allow_absent: bool = False,
        ref_candidate=None, username: str = "", mention: str = "",
        ref: str = "", mention_ids: set[int] | frozenset[int] = frozenset()
) -> ParsedIntent | None:
    """Enforce an explicit @username the user actually typed as identity key.

    A user-typed ``@username`` is a formal account key in the source chat.  A
    model ref/mention may not silently replace it with a different person, an
    unknown handle must never fall back to a display-name match, and a
    conflicting model target asks for clarification.

    A handle that the model attributed to the reason/complaint clause (for
    example «за оскорбления @u6003» after the user already named another
    target before the reason) is not the action target.  This is structural
    positioning against the model's reason field, not a name/phrase list.
    """
    raw_text = str(text or "")
    if not raw_text:
        return None
    reason = " ".join(str(parsed.reason or "").split())
    reason_start = reason_end = -1
    if reason:
        words = [re.escape(part) for part in reason.split() if part]
        if words:
            match = re.search(r"\s+".join(words), raw_text, re.IGNORECASE)
            if match is not None:
                reason_start, reason_end = match.start(), match.end()
    reason_tokens = {token.casefold()
                     for token in _text_usernames(reason, bot=bot)}

    model_candidates: list = []
    seen_model: set[int] = set()

    def _add_model(candidate) -> None:
        uid = getattr(candidate, "user_id", None)
        if uid is None or bool(getattr(candidate, "is_bot", False)):
            return
        if int(uid) in seen_model:
            return
        seen_model.add(int(uid))
        model_candidates.append(candidate)

    if ref_candidate is not None:
        _add_model(ref_candidate)
    if username and roster is not None:
        for item in roster.find_username(username):
            _add_model(item)
    if mention and roster is not None:
        for item in addressees.roster_matches_mention(
                roster, mention, include_bots=False, include_inactive=True):
            _add_model(item)

    # Display-name grounding is checked on the message with @tokens removed,
    # so a handle's Latin token cannot look like a different person's name.
    grounding_text = _TEXT_USERNAME_RE.sub(" ", raw_text)
    named_roster_candidates = [
        item for item in (roster.persons() if roster is not None else ())
        if getattr(item, "user_id", None) is not None
        and not bool(getattr(item, "is_bot", False))
        and candidate_named_in_text(item, grounding_text, bot=bot)]
    model_has_selection = bool(
        str(parsed.target_ref or "").strip()
        or str(parsed.target_username or "").strip()
        or str(parsed.target_mention or "").strip()
        or parsed.target_user_id is not None)
    if not model_candidates and model_has_selection:
        # The model returned a structured target (possibly an unsupported or
        # unknown ref/name).  Leave it to the existing resolution ladder; the
        # typed-handle override only fills a completely omitted target here.
        return None

    prefix_text = (grounding_text[:reason_start]
                   if reason_start >= 0 else grounding_text)
    independent_target = bool(
        ref == "reply"
        or any(candidate_named_in_text(item, prefix_text, bot=bot)
               for item in named_roster_candidates))

    bot_username, _bot_id, _bot_name = _bot_identity(bot)
    handles: list[str] = []
    seen_handles: set[str] = set()
    for match in _TEXT_USERNAME_RE.finditer(raw_text):
        token = match.group(1)
        key = token.casefold()
        if bot_username and key == bot_username:
            continue
        if key in seen_handles:
            continue
        if key in reason_tokens:
            continue
        if reason_start >= 0:
            start, end = match.start(1), match.end(1)
            if start >= reason_start and end <= reason_end:
                continue
            if start >= reason_end and independent_target:
                # The handle follows the reason clause while the user already
                # named/selected another target before it.
                continue
        seen_handles.add(key)
        handles.append(token)
    if not handles:
        return None

    resolved: list = []
    statuses: list[str] = []
    seen_resolved: set[int] = set()
    for handle in handles:
        matches: tuple = ()
        status = ""
        if chat_id is not None and (db is not None or bot is not None
                                    or mtproto is not None):
            matches, status = await addressees.resolve_explicit_matches(
                handle, "username", chat_id=int(chat_id), db=db, bot=bot,
                mtproto=mtproto, allow_banned=allow_banned,
                allow_absent=allow_absent, strict_username=True)
        elif roster is not None:
            exact = tuple(
                item for item in roster.persons()
                if str(getattr(item, "username", "") or "").lstrip("@")
                .casefold() == handle.casefold())
            matches = exact
            status = ("resolved" if len(exact) == 1
                      else ("ambiguous" if len(exact) > 1 else "unknown_user"))
        else:
            status = "source_unavailable"
        statuses.append(str(status or "unknown_user"))
        if status == "resolved" and matches:
            item = matches[0]
            uid = getattr(item, "user_id", None)
            if uid is not None and int(uid) not in seen_resolved:
                seen_resolved.add(int(uid))
                resolved.append(item)
        elif status == "ambiguous" and matches:
            for item in matches:
                uid = getattr(item, "user_id", None)
                if uid is not None and int(uid) not in seen_resolved:
                    seen_resolved.add(int(uid))
                    resolved.append(item)
    if len(handles) > 1 and len(resolved) == 1 and any(
            status not in ("resolved", "ambiguous") for status in statuses):
        # One explicit handle is verified and another typed handle could not
        # be verified: never silently pick one as the target.
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username=handles[0], target_mention="",
            target_resolution="ambiguous",
            target_candidates=(_candidate_option(resolved[0]),))
    if len(resolved) > 1:
        options = tuple(_candidate_option(item) for item in resolved)
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username=handles[0], target_mention="",
            target_resolution="ambiguous", target_candidates=options)
    if not resolved:
        status = statuses[0] if statuses else "unknown_user"
        if "ambiguous" in statuses:
            status = "ambiguous"
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username=handles[0], target_mention="",
            target_resolution=status)
    typed_candidate = resolved[0]
    typed_uid = int(typed_candidate.user_id)
    def _inactive(item) -> bool:
        return str(getattr(item, "membership_status", "") or "").lower() in (
            "left", "kicked", "banned")

    conflicting: list = []
    seen_conflict: set[int] = set()

    username_uids: set[int] = set()
    if username and roster is not None:
        for item in roster.find_username(username):
            uid = getattr(item, "user_id", None)
            if uid is not None:
                username_uids.add(int(uid))

    def _add_conflict(item, *, from_model: bool = False) -> None:
        uid = getattr(item, "user_id", None)
        if uid is None or int(uid) == typed_uid:
            return
        if from_model:
            if _inactive(item):
                return
            from_ref = bool(
                ref_candidate is not None
                and getattr(ref_candidate, "user_id", None) is not None
                and int(ref_candidate.user_id) == int(uid))
            if not (from_ref or int(uid) in username_uids
                    or int(uid) in mention_ids):
                # A global alias/nonmember mention is not a current competing
                # identity for an explicit @username.
                return
        if int(uid) in seen_conflict:
            return
        seen_conflict.add(int(uid))
        conflicting.append(item)

    # A former/absent participant named only by a model ref is not a current
    # competing handle; a display name found in the user's own text still is.
    for item in model_candidates:
        _add_conflict(item, from_model=True)
    for item in named_roster_candidates:
        _add_conflict(item)
    # A model-supplied structured target that names a different/unverified
    # identity is also a competing identifier: the user-typed handle never
    # silently overrides or is overridden by a conflicting model parsing.
    structured_conflict = False
    ref_norm = str(ref or "").strip()
    if ref_norm:
        if ref_norm == "reply":
            if ref_candidate is not None and (
                    ref_candidate.user_id is None
                    or int(ref_candidate.user_id) != typed_uid):
                structured_conflict = True
        elif (ref_candidate is None
              or ref_candidate.user_id is None
              or (int(ref_candidate.user_id) != typed_uid
                  and not _inactive(ref_candidate))):
            structured_conflict = True
    if username:
        model_username = str(username).strip().lstrip("@").casefold()
        typed_username = str(
            getattr(typed_candidate, "username", "") or ""
        ).strip().lstrip("@").casefold()
        if not typed_username or model_username != typed_username:
            structured_conflict = True
    if mention:
        if not target_label_matches_candidate(typed_candidate, mention):
            structured_conflict = True
    if parsed.target_user_id is not None:
        try:
            if int(parsed.target_user_id) != typed_uid:
                structured_conflict = True
        except (TypeError, ValueError):
            structured_conflict = True
    if conflicting or structured_conflict:
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username=str(typed_candidate.username or handles[0]),
            target_mention="", target_resolution="ambiguous",
            target_candidates=())
    return replace(
        parsed, target_ref="", target_user_id=typed_uid,
        target_username=str(typed_candidate.username or handles[0]),
        target_mention="", target_resolution="resolved",
        target_candidates=())


def _reason_span(text: str, reason: str) -> tuple[int, int] | None:
    raw = str(text or "")
    reason_text = " ".join(str(reason or "").split())
    if not raw or not reason_text:
        return None
    parts = [re.escape(part) for part in reason_text.split() if part]
    if not parts:
        return None
    match = re.search(r"\s+".join(parts), raw, re.IGNORECASE)
    if match is None:
        return None
    return int(match.start()), int(match.end())


def _anchor_text_tokens(text: str, *, exclude: tuple[int, int] | None = None):
    out = []
    for match in re.finditer(r"[^\W_]+", str(text or ""), re.UNICODE):
        start, end = match.start(), match.end()
        if start > 0 and str(text)[start - 1] == "@":
            continue
        if exclude is not None and start >= exclude[0] and end <= exclude[1]:
            continue
        out.append((start, end, match.group()))
    return out


def _anchor_mention_fragment(text: str, mention: str, *,
                             exclude: tuple[int, int] | None = None) -> str:
    """Anchor a model-supplied target fragment to the user's own words.

    A verbatim normalized occurrence wins.  Otherwise each word is matched
    against source tokens via library morphology/transliteration and the
    verbatim source span is returned; words the model invented (surname or
    @username absent from the text) cannot enter the fragment.
    """
    raw = str(text or "")
    note = " ".join(str(mention or "").split())
    if not raw or not note:
        return ""
    norm_raw = addressees._normalize_text(raw)
    norm_note = addressees._normalize_text(note)
    if norm_note and norm_note in norm_raw:
        # Return the corresponding original-case fragment when possible, else
        # the normalized literal (still anchored).
        return note
    q_words = addressees.name_form_words(note)
    if not q_words:
        return ""
    tokens = _anchor_text_tokens(raw, exclude=exclude)
    if not tokens:
        return ""
    # Exact contiguous phrase alignment first.
    for idx in range(0, len(tokens) - len(q_words) + 1):
        window = tokens[idx:idx + len(q_words)]
        if all(addressees.name_forms_match(q, tok[2])
               for q, tok in zip(q_words, window)):
            return raw[window[0][0]:window[-1][1]]
    # Partial anchored words: longest contiguous source run.  This keeps a
    # real name form while discarding an invented surname/alias.
    matched: list[int] = []
    for q in q_words:
        for idx, tok in enumerate(tokens):
            if addressees.name_forms_match(q, tok[2]):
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


def _utf16_slice(text: str, offset: int, length: int) -> str:
    """Slice a Python string by Telegram UTF-16 entity offset/length."""
    raw = str(text or "")
    if offset < 0 or length <= 0:
        return ""
    units = 0
    start_idx = None
    end_idx = None
    for index, ch in enumerate(raw):
        if units == offset and start_idx is None:
            start_idx = index
        units += 2 if ord(ch) > 0xFFFF else 1
        if start_idx is not None and units >= offset + length:
            end_idx = index + 1
            break
    if start_idx is None:
        return ""
    return raw[start_idx:end_idx]


def _entity_bindings(entities, text: str) -> tuple[list[int], list[str]]:
    """(text_mention user ids, mention usernames) from Telegram entities."""
    ids: list[int] = []
    usernames: list[str] = []
    if not entities:
        return ids, usernames
    for entity in entities or ():
        try:
            if isinstance(entity, Mapping):
                etype = str(entity.get("type") or "")
                user = entity.get("user")
                offset = entity.get("offset")
                length = entity.get("length")
            else:
                raw_type = getattr(entity, "type", "")
                etype = str(getattr(raw_type, "value", raw_type) or "")
                user = getattr(entity, "user", None)
                offset = getattr(entity, "offset", None)
                length = getattr(entity, "length", None)
        except Exception:      # noqa: BLE001
            continue
        if etype == "text_mention":
            if isinstance(user, Mapping):
                uid = user.get("id")
            else:
                uid = getattr(user, "id", None)
            try:
                number = int(uid)
            except (TypeError, ValueError):
                number = 0
            if number > 0:
                ids.append(number)
        elif etype == "mention":
            try:
                span = _utf16_slice(
                    text, int(offset or 0), int(length or 0))
            except (TypeError, ValueError):
                span = ""
            token = span.strip().lstrip("@")
            if token:
                usernames.append(token)
    return ids, usernames


def _resolved_candidate_option(candidate) -> tuple[int, str, str]:
    return _candidate_option(candidate)


def _parse_uuid_placeholder():
    return None


async def _materialize_target(parsed: ParsedIntent, *, roster,
                              lookup_member=None, chat_id: int | None = None,
                              db=None, bot=None,
                              mtproto=None,
                              known_unresolved: Mapping | None = None,
                              text: str = "",
                              allow_short_numeric: bool = False,
                              allow_banned: bool = False,
                              allow_absent: bool = False,
                              entities=None
                              ) -> ParsedIntent:
    """Server-side canonical addressee selection for one personal action.

    Model ``target_ref``/``target_refs`` never select a person.  The server
    anchors the semantic target fragment to the user's own message, combines
    real direct bindings (reply author, text_mention/entity ID, exact current
    @username, explicitly typed Telegram ID, confirmed candidate button) and
    the complete field search over the source roster, then returns a typed
    result: confirmed ID, choices, short confirmation, unresolved, or a
    concrete error.
    """
    raw_text = str(text or "").strip()
    ref_input = str(getattr(parsed, "target_ref", "") or "").strip()
    if (ref_input.startswith("m") and ref_input[1:].isdigit()
            and roster is not None):
        link_candidate = roster.get(ref_input)
        if link_candidate is not None and link_candidate.message_id is not None:
            return replace(
                parsed, target_ref=ref_input, target_username="",
                target_mention=(link_candidate.name
                                or str(getattr(parsed, "target_mention", "") or "")),
                target_user_id=None, target_resolution="", target_candidates=())
    # Server-resolved identity (button choice, prior canonical resolution):
    # never re-decide it from model refs/paraphrase.  Error statuses pass
    # through to the intake question/refusal mapper.
    if parsed.target_user_id is not None \
            and str(parsed.target_resolution or "") == "resolved":
        return parsed
    if str(parsed.target_resolution or "") in _RESOLUTION_REASONS:
        return parsed

    reason_span = _reason_span(raw_text, parsed.reason)
    bot_username, bot_id, bot_name = _bot_identity(bot)
    mention_src = str(parsed.target_fragment or parsed.target_mention or "").strip()
    fragment = ""
    if raw_text:
        if parsed.target_fragment and addressees._normalize_text(
                parsed.target_fragment) in addressees._normalize_text(raw_text):
            tf = " ".join(parsed.target_fragment.split())
            if (tf.isdigit() and parsed.target_mention
                    and not str(parsed.target_mention).strip().isdigit()):
                # The semantic parse pointed at a number while also naming a
                # person: the number is a duration/reason, not the target.
                tf = ""
            fragment = tf
        if not fragment and mention_src:
            fragment = _anchor_mention_fragment(
                raw_text, mention_src, exclude=reason_span)
        # A full login/number typed without @ may be carried by the model in
        # target_username; accept it only when it is grounded in the source.
        model_username_raw = str(parsed.target_username or "").strip().lstrip("@")
        if not fragment and model_username_raw:
            if model_username_raw.isdigit():
                if re.search(rf"(?<![\w@]){re.escape(model_username_raw)}(?!\w)",
                             raw_text):
                    fragment = model_username_raw
            else:
                fragment = _anchor_mention_fragment(
                    raw_text, model_username_raw, exclude=reason_span)
    else:
        # Direct programmatic callers without raw text (older seam/tests):
        # the supplied mention is already the caller's source fragment.
        fragment = " ".join(mention_src.split())

    # A model-invented @username not present in the user's own text is
    # discarded (never becomes a direct binding or a search query).
    model_username = str(parsed.target_username or "").strip().lstrip("@")
    anchored_username = ""
    if model_username and not model_username.isdigit():
        if re.search(rf"(?<![\w@])@{re.escape(model_username)}(?!\w)",
                     raw_text or model_username, re.IGNORECASE):
            if reason_span is None or not (
                    reason_span[0] <= (raw_text.lower().find(
                        ("@" + model_username).lower()) if raw_text else -1)
                    < reason_span[1]):
                anchored_username = model_username
        elif not raw_text:
            anchored_username = model_username

    known_status = ""
    known_token = ""
    known_mention_norm = ""
    if isinstance(known_unresolved, Mapping):
        known_status = str(known_unresolved.get("target_resolution") or "")
        known_token = str(
            known_unresolved.get("target_username") or "").strip().lstrip("@")
        known_mention_norm = " ".join(str(
            known_unresolved.get("target_mention") or "").split()
            or str(known_unresolved.get("target_label") or "").split()).casefold()

    def _same_known_unavailable_name(value: str) -> bool:
        if known_status != "source_unavailable":
            return False
        candidate = " ".join(str(value or "").split()).casefold()
        reference = known_mention_norm or known_token.casefold()
        if not candidate or not reference:
            return False
        return bool(candidate == reference
                    or addressees.name_forms_match(candidate, reference))

    if bool(getattr(parsed, "target_self", False)) \
            and not anchored_username and not model_username:
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="",
            target_mention=fragment or mention_src,
            target_resolution="self", target_candidates=())
    # Direct bindings and their sources.
    direct_ids: list[tuple[int, str, Any]] = []  # (uid, source, candidate)
    direct_errors: list[str] = []
    direct_options: dict[int, tuple[int, str, str]] = {}

    def _remember_option(candidate_or_tuple) -> tuple[int, str, str] | None:
        if candidate_or_tuple is None:
            return None
        if isinstance(candidate_or_tuple, tuple):
            try:
                uid = int(candidate_or_tuple[0])
            except (TypeError, ValueError, IndexError):
                return None
            option = (uid, str(candidate_or_tuple[1] or ""),
                      str(candidate_or_tuple[2] or "").lstrip("@"))
        else:
            uid = getattr(candidate_or_tuple, "user_id", None)
            if uid is None:
                return None
            option = _candidate_option(candidate_or_tuple)
        if option[0] > 0:
            direct_options[int(option[0])] = option
            return option
        return None

    def _roster_person(uid: int):
        if roster is None:
            return None
        for item in roster.persons():
            if item.user_id is not None and int(item.user_id) == int(uid):
                return item
        return None

    # 1) Real reply author (never a bot/forwarded/channel/admin placeholder).
    reply_uid = None
    if roster is not None:
        reply_candidate = roster.get("reply")
        if (reply_candidate is not None
                and reply_candidate.user_id is not None
                and not bool(getattr(reply_candidate, "is_bot", False))
                and getattr(reply_candidate, "message_id", None) is not None):
            reply_uid = int(reply_candidate.user_id)
            direct_ids.append((reply_uid, "reply", reply_candidate))

    # 2) Telegram text_mention / mention entities.
    entity_ids, entity_handles = _entity_bindings(entities, raw_text)
    handles: list[str] = []
    handles.extend(entity_handles)
    if anchored_username:
        handles.append(anchored_username)
    # An @username literally present in the target fragment.
    for match in _TEXT_USERNAME_RE.finditer(fragment or ""):
        token = match.group(1)
        if not (bot_username and token.casefold() == bot_username):
            handles.append(token)
    # Every non-bot @username typed in the source (outside the reason span)
    # is a direct binding, even when another name fragment is also present.
    if raw_text:
        candidate_handles = []
        for match in re.finditer(r"(?<![\w@/])@([A-Za-z0-9_]{4,32})(?![\w])",
                                 raw_text):
            if reason_span is not None and (
                    match.start() >= reason_span[0]
                    and match.end() <= reason_span[1]):
                continue
            token = match.group(1)
            if bot_username and token.casefold() == bot_username:
                continue
            candidate_handles.append(token)
        handles.extend(candidate_handles)
    # Preserve order, drop duplicates.
    handles = list(dict.fromkeys(h.casefold() for h in handles))

    async def _verify_handle(handle: str):
        if chat_id is not None and (
                db is not None or bot is not None or mtproto is not None):
            try:
                matches, status = await addressees.resolve_explicit_matches(
                    handle, "username", chat_id=int(chat_id), db=db, bot=bot,
                    mtproto=mtproto, allow_banned=allow_banned,
                    allow_absent=allow_absent, strict_username=True)
            except Exception:      # noqa: BLE001 — unreadable = unavailable
                return (), "source_unavailable"
            return tuple(matches or ()), str(status or "unknown_user")
        if roster is not None:
            exact = roster.find_username(handle)
            return tuple(exact), ("resolved" if len(exact) == 1 else
                                  ("ambiguous" if len(exact) > 1
                                   else "unknown_user"))
        return (), "source_unavailable"

    for handle in handles:
        if bot_username and handle.casefold() == bot_username:
            return replace(
                parsed, target_ref="", target_username=bot_username or handle,
                target_user_id=(int(bot_id) if bot_id is not None else None),
                target_mention=fragment or (bot_name or ""),
                target_resolution="own_bot")
        if (known_status == "source_unavailable" and known_token
                and handle.casefold() == known_token.casefold()):
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username=handle, target_mention=fragment or mention_src,
                target_resolution="source_unavailable", target_candidates=())
        matches, status = await _verify_handle(handle)
        if status == "resolved" and matches:
            item = matches[0]
            uid = getattr(item, "user_id", None)
            if uid is not None:
                direct_ids.append((int(uid), "username", item))
                _remember_option(item)
                continue
        if status == "ambiguous" and matches:
            for item in matches:
                _remember_option(item)
                uid = getattr(item, "user_id", None)
                if uid is not None:
                    direct_ids.append((int(uid), "username", item))
            continue
        direct_errors.append(status or "unknown_user")

    # 3) Telegram text_mention entity IDs (verified in the source chat).
    async def _verify_id(uid: int, *, source: str):
        if chat_id is not None and (
                db is not None or bot is not None or mtproto is not None):
            candidate, status = await addressees.resolve_explicit_identity(
                str(int(uid)), "user_id", chat_id=int(chat_id), db=db, bot=bot,
                mtproto=mtproto, allow_banned=allow_banned,
                allow_absent=allow_absent)
            if candidate is not None and candidate.user_id is not None:
                direct_ids.append((int(candidate.user_id), source, candidate))
                _remember_option(candidate)
                return True
            direct_errors.append(str(status or "unknown_user"))
            return False
        person = _roster_person(int(uid))
        if person is not None:
            direct_ids.append((int(uid), source, person))
            _remember_option(person)
            return True
        direct_ids.append((int(uid), source, None))
        return True

    for uid in entity_ids:
        if bot_id is not None and int(uid) == int(bot_id):
            return replace(
                parsed, target_ref="", target_user_id=int(bot_id),
                target_username=(bot_username or ""),
                target_mention=(fragment or bot_name or ""),
                target_resolution="own_bot")
        await _verify_id(int(uid), source="text_mention")

    # 4) Explicit numeric Telegram id in the target role only (never from a
    # duration/reason number).
    numeric_token = ""
    if fragment and fragment.isdigit():
        if (allow_short_numeric or len(fragment) >= 5
                or (model_username.isdigit()
                    and model_username == fragment)):
            numeric_token = fragment
    elif (not fragment) and model_username.isdigit() and raw_text and re.search(
            rf"(?<![\w@]){re.escape(model_username)}(?!\w)", raw_text):
        # A bare numeric answer while the checkout waits for the participant.
        if allow_short_numeric or (reason_span is None or not (
                reason_span[0] <= raw_text.find(model_username) < reason_span[1])):
            numeric_token = model_username
    if numeric_token:
        try:
            number = int(numeric_token)
        except (TypeError, ValueError):
            number = 0
        if 0 < number <= 2 ** 52:
            if bot_id is not None and number == int(bot_id):
                return replace(
                    parsed, target_ref="", target_user_id=int(bot_id),
                    target_username=(bot_username or numeric_token),
                    target_mention=fragment or numeric_token,
                    target_resolution="own_bot")
            await _verify_id(number, source="telegram_id")

    # 5) Root-level name search over all allowed roster sources (same result
    # independent of model ref/order/activity/short list).
    search_fragment = fragment
    if not search_fragment and mention_src and not raw_text:
        search_fragment = mention_src
    roster_matches = ()
    if search_fragment and roster is not None:
        roster_matches = addressees.match_roster(
            roster, search_fragment, include_bots=True,
            include_inactive=False, allow_prefix=True)
        # If no exact/indirect result, an explicit unknown name still means
        # unresolved, never the model ref.
        if not roster_matches:
            roster_matches = addressees.match_roster(
                roster, search_fragment, include_bots=True,
                include_inactive=True, allow_prefix=True)

    # Own-bot target named by the anchored fragment (not a model guess).
    if fragment and is_bot_target(bot=bot, username="", name=fragment):
        return replace(
            parsed, target_ref="", target_user_id=(int(bot_id)
                                                   if bot_id is not None else None),
            target_username=(bot_username or ""),
            target_mention=fragment, target_resolution="own_bot")

    # Combine direct bindings.  Multiple different direct IDs -> ask; all
    # direct bindings to one ID need no extra duplicate-name question.
    direct_ids_unique = list(dict.fromkeys(uid for uid, _src, _cand in direct_ids))
    if direct_errors and not direct_ids_unique:
        # A direct @username/ID that could not be verified never falls back
        # to a similar display name or a roster guess.
        status = "ambiguous" if "ambiguous" in direct_errors else direct_errors[0]
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username=(model_username if anchored_username else ""),
            target_mention=fragment or mention_src,
            target_resolution=status, target_candidates=())
    if direct_errors and len(direct_ids_unique) == 1 and len(handles) > 1:
        options = dict(direct_options)
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="ambiguous",
            target_candidates=tuple(options.values()))
    if len(direct_ids_unique) > 1:
        options = dict(direct_options)
        for uid in direct_ids_unique:
            if uid not in options:
                person = _roster_person(uid)
                if person is not None:
                    options[uid] = _candidate_option(person)
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="ambiguous",
            target_candidates=tuple(options.values()))
    if len(direct_ids_unique) == 1:
        uid = int(direct_ids_unique[0])
        # A real reply does not override an explicit different name fragment
        # that matches nobody in the roster: ask instead of substituting the
        # reply author.
        reply_only = all(src == "reply" for _u, src, _c in direct_ids)
        if (reply_only and search_fragment and not roster_matches):
            reply_cand = roster.get("reply") if roster is not None else None
            reply_matches_fragment = bool(
                reply_cand is not None
                and addressees.candidate_matches_mention(
                    reply_cand, search_fragment))
            if not reply_matches_fragment and not bool(
                    getattr(parsed, "target_via_reply", False)) \
                    and str(parsed.target_ref or "").strip() != "reply":
                lookup_status = "unknown_user"
                lookup_found = ()
                if chat_id is not None and (
                        db is not None or bot is not None or mtproto is not None):
                    try:
                        lookup_found, lookup_status = \
                            await addressees.resolve_explicit_matches(
                                search_fragment, "name", chat_id=int(chat_id),
                                db=db, bot=bot, mtproto=mtproto,
                                allow_banned=allow_banned,
                                allow_absent=allow_absent)
                    except Exception:      # noqa: BLE001
                        lookup_found, lookup_status = (), "source_unavailable"
                if lookup_status in ("resolved", "ambiguous") and lookup_found:
                    options = dict(direct_options)
                    for item in lookup_found:
                        option = _candidate_option(item)
                        if option[0] > 0:
                            options[int(option[0])] = option
                    return replace(
                        parsed, target_ref="", target_user_id=None,
                        target_username="", target_mention=fragment or mention_src,
                        target_resolution="ambiguous",
                        target_candidates=tuple(options.values()))
                if lookup_status in ("source_unavailable", "no_rights",
                                     "not_member", "not_a_user"):
                    return replace(
                        parsed, target_ref="", target_user_id=None,
                        target_username="", target_mention=fragment or mention_src,
                        target_resolution=lookup_status, target_candidates=())
                return replace(
                    parsed, target_ref="", target_user_id=None,
                    target_username="", target_mention=fragment or mention_src,
                    target_resolution="unknown_user", target_candidates=())
        # A conflicting anchored name search (none of whose IDs is the
        # direct account) is a real conflict: ask, never silently ignore.
        name_ids = {int(m.user_id) for m in roster_matches if not m.prefix}
        if name_ids and uid not in name_ids:
            options = dict(direct_options)
            if uid not in options:
                person = _roster_person(uid)
                if person is not None:
                    options[uid] = _candidate_option(person)
            for match in roster_matches:
                if not match.prefix:
                    options[int(match.user_id)] = _candidate_option(
                        match.candidate)
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username="", target_mention=fragment or mention_src,
                target_resolution="ambiguous",
                target_candidates=tuple(options.values()))
        person = _roster_person(uid)
        source_cand = next((c for u, _src, c in direct_ids
                            if u == uid and c is not None), None)
        chosen = person or source_cand
        username = str(getattr(chosen, "username", "") or "").lstrip("@")
        label = str(getattr(chosen, "name", "") or username or fragment or "")
        if not username and source_cand is not None:
            username = str(getattr(source_cand, "username", "") or "").lstrip("@")
        return replace(
            parsed, target_ref=(str(getattr(chosen, "ref", "") or "")
                                if chosen is not None else ""),
            target_user_id=uid,
            target_username=username or anchored_username or (
                model_username if anchored_username else ""),
            target_mention=fragment or mention_src,
            target_resolution="resolved", target_candidates=())

    async def _historical_active_obligation(uid: int) -> bool:
        """TZ2 §3.2.6 exception: an active ban/unban order proves the old ID.

        A former participant is still resolvable for a reverse action only
        when the server has a real active obligation for that exact ID and the
        capability being lifted; this is a verified historical binding, not
        permission to guess from a former name.
        """
        if db is None or chat_id is None or uid is None:
            return False
        capability = str(parsed.capability or "")
        from services import moderation_interaction as interaction
        fold = interaction.REVERSE_ACTIONS.get(capability)
        if not fold:
            return False
        try:
            from services import moderation_deferred
            found = await moderation_deferred.active_obligation_exists(
                db, chat_id=int(chat_id), user_id=int(uid),
                capability=str(fold))
            if found:
                return True
        except Exception:
            pass
        return False

    # No direct binding: resolve the anchored name through the roster.
    if roster_matches:
        # Prefer exact matches; only prefix-only results become suggestions.
        non_prefix = [m for m in roster_matches if not m.prefix]
        if non_prefix:
            ids = {int(m.user_id) for m in non_prefix}
            if len(ids) > 1:
                return replace(
                    parsed, target_ref="", target_user_id=None,
                    target_username="", target_mention=fragment or mention_src,
                    target_resolution="ambiguous",
                    target_candidates=tuple(
                        _candidate_option(m.candidate) for m in non_prefix))
            match = non_prefix[0]
            exact = any(m.exact for m in non_prefix)
            cand = match.candidate
            candidate_status = str(
                getattr(cand, "membership_status", "") or "").strip().lower()
            current_member = candidate_status in (
                "member", "administrator", "creator", "restricted")
            roster_complete = bool(getattr(roster, "identity_complete", False))
            historical_candidate = not current_member
            historical_active = False
            if exact and historical_candidate and bool(
                    allow_absent or allow_banned):
                historical_active = await _historical_active_obligation(
                    int(match.user_id))
            # Historical/absent candidates may resolve only through the
            # exact active-obligation exception; a complete roster proves the
            # name spelling, not current membership.  Current members require
            # a complete roster and never use the historical exception.
            if exact and ((current_member and roster_complete)
                          or (historical_candidate and historical_active)):
                cand = match.candidate
                return replace(
                    parsed, target_ref=str(getattr(cand, "ref", "") or ""),
                    target_user_id=int(match.user_id),
                    target_username=str(getattr(cand, "username", "") or "").lstrip("@"),
                    target_mention=fragment or mention_src,
                    target_resolution="resolved", target_candidates=())
            # Indirect (case/morphology/transliteration/component), an
            # incomplete roster without an active obligation, or an ordinary
            # current member still requires a short confirmation.
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username="", target_mention=fragment or mention_src,
                target_resolution="ambiguous",
                target_candidates=(_candidate_option(match.candidate),))
        # Prefix suggestions only; never automatic selection.
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="ambiguous",
            target_candidates=tuple(
                _candidate_option(m.candidate) for m in roster_matches))

    # No roster result: try the canonical directory (name/alias) once, but
    # require confirmation because field exactness/completeness is unproven.
    if search_fragment and chat_id is not None and (
            db is not None or bot is not None or mtproto is not None):
        try:
            found, status = await addressees.resolve_explicit_matches(
                search_fragment, "name", chat_id=int(chat_id), db=db, bot=bot,
                mtproto=mtproto, allow_banned=allow_banned,
                allow_absent=allow_absent)
        except Exception:      # noqa: BLE001
            found, status = (), "source_unavailable"
        if status == "resolved" and found:
            cand = found[0]
            option = _candidate_option(cand)
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username="", target_mention=fragment or mention_src,
                target_resolution="ambiguous",
                target_candidates=(option,))
        if status == "ambiguous" and found:
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username="", target_mention=fragment or mention_src,
                target_resolution="ambiguous",
                target_candidates=tuple(
                    _candidate_option(item) for item in found
                    if item.user_id is not None))
        if (_same_known_unavailable_name(search_fragment or mention_src)
                and status in ("unknown_user", "ambiguous", "name_changed",
                               "source_unavailable", "not_member")):
            status = "source_unavailable"
        if status and status != "unknown_user":
            return replace(
                parsed, target_ref="", target_user_id=None,
                target_username="", target_mention=fragment or mention_src,
                target_resolution=status, target_candidates=())
    if _same_known_unavailable_name(search_fragment or mention_src):
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="source_unavailable", target_candidates=())
    if search_fragment:
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="unknown_user", target_candidates=())
    # A non-reply model ref with no user-grounded identity is an unresolved
    # attempted selection, not a parameter-only continuation: ask instead of
    # silently reusing an earlier target.
    if ref_input and ref_input != "reply":
        return replace(
            parsed, target_ref="", target_user_id=None,
            target_username="", target_mention=fragment or mention_src,
            target_resolution="unknown_user", target_candidates=())
    # No target evidence at all (a parameter-only continuation may still use
    # the established addressee later in the intake).
    return replace(
        parsed, target_ref="", target_username="",
        target_mention="", target_user_id=None, target_resolution="")


async def resolve_explicit_target(parsed: ParsedIntent, *, roster,
                                  lookup_member=None, chat_id: int | None = None,
                                  db=None, bot=None, mtproto=None,
                                  known_unresolved: Mapping | None = None,
                                  text: str = "",
                                  allow_short_numeric: bool = False,
                                  allow_banned: bool = False,
                                  allow_absent: bool = False,
                                  entities=None
                                  ) -> ParsedIntent:
    """Resolve an explicitly named identity through the canonical directory.

    Public seam for the initial parse and for a target correction: a model may
    name a participant by display name, nickname, old name or alias.  The
    server resolves it against the full chat-scoped identity directory and
    live membership (never a compact sample) and returns a typed status.
    """
    return await _materialize_target(
        parsed, roster=roster, lookup_member=lookup_member, chat_id=chat_id,
        db=db, bot=bot, mtproto=mtproto,
        known_unresolved=known_unresolved, text=text,
        allow_short_numeric=allow_short_numeric, allow_banned=allow_banned,
        allow_absent=allow_absent, entities=entities)


async def parse_intent(llm, text: str, *, chat_title: str = "",
                       reply_author: Mapping | None = None,
                       buyer_is_reply_author: bool = False,
                       roster=None, lookup_member=None,
                       chat_id: int | None = None, db=None, bot=None,
                       mtproto=None,
                       known_unresolved: Mapping | None = None,
                       user_text: str = "",
                       pending_action: str | None = None,
                       entities=None) -> ParsedIntent:
    """LLM-разбор свободного текста. Сбой модели — ``llm_unavailable``."""
    body = str(text or "").strip()
    if not body:
        raise IntentError("proposal_empty")
    if llm is None or not callable(getattr(llm, "generate_background", None)):
        raise IntentError("llm_unavailable")
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content":
            _context_block(
                chat_title=chat_title, reply_author=reply_author,
                buyer_is_reply_author=buyer_is_reply_author,
                candidates_block=(roster.prompt_block()
                                  if roster is not None else ""),
                bot=bot)
            + (f"\nОформляется {pending_action}. Участник пока не выбран. "
               "Если ответ меняет только срок или условия, оставь поля цели "
               "пустыми, укажи capability оформляемого действия и "
               "action_named=false."
               if pending_action else "")
            + "\nПросьба пользователя: " + body},
    ]
    try:
        # Interactive UX bound from a named setting; attempts/backoff stay
        # transport-owned (`max_attempts=None`). An exhausted deadline is an
        # honest `llm_unavailable` for this interactive request.
        raw = await llm.generate_background(
            messages, purpose="shop_moderation_intent",
            deadline=interactive_deadline_seconds(), max_attempts=None)
    except Exception:      # noqa: BLE001 — модель недоступна = честный отказ
        logger.warning("[shop-moderation] intent LLM failed", exc_info=True)
        raise IntentError("llm_unavailable")
    parsed = parse_llm_intent(raw)
    return await _materialize_target(
        parsed, roster=roster, lookup_member=lookup_member,
        chat_id=chat_id, db=db, bot=bot, mtproto=mtproto,
        known_unresolved=known_unresolved,
        # Only this turn's words are a new explicit identity; the accumulated
        # proposal text is context, and re-resolving an old @username from it
        # would re-query a typed failure the contract forbids.
        text=(str(user_text or "").strip() or body),
        allow_banned=is_reverse_capability(parsed.capability),
        allow_absent=is_reverse_capability(parsed.capability),
        entities=entities)


_EDIT_SYSTEM_PROMPT = (
    "Ты редактируешь уже согласованное предложение модерации чата. Пользователь "
    "исправляет ровно одно поле. Верни СТРОГО один JSON-объект без пояснений и "
    "без markdown. Поля: capability (одна из перечисленных возможностей), "
    "duration_seconds (целое число секунд или null), cadence (целое N>=1 или "
    "null), match_media (photo|video|document|animation|audio|voice|"
    "video_note|sticker|text или null; для запрета медиа можно перечислить "
    "нужные виды через запятую), "
    "target_mention (слова, которыми пользователь назвал участника, или "
    "null), reason (короткая причина по правилам чата или null), "
    "needs_clarification (true/false), question (один короткий вопрос, если без "
    "него исправление нельзя применить, иначе null). Сохрани остальные поля "
    "текущего предложения без изменений; меняй только названное поле и только "
    "если пользователь действительно просит это изменить. Не придумывай "
    "capability, не придумывай идентификаторы, не добавляй полей. Срок понимай "
    "буквально: «день»=86400, «час»=3600, «два часа»=7200, «неделя»=604800. "
    "Различай обращение к боту и новую цель действия. Если пользователь явно "
    "меняет цель, сохрани указанную им личность, даже если это сам бот. Не "
    "восстанавливай прежнюю цель вместо явно указанной новой. Если человек "
    "ссылается на того, на кого отвечает («его», «её», «этого»), сохрани в "
    "target_mention имя автора ответа из контекста; если он назвал другого "
    "человека — верни именно это имя. Числовой Telegram ID сохрани числом в "
    "target_mention."
)


async def parse_edit_intent(llm, text: str, *, field: str,
                            current: Mapping[str, Any] | None = None,
                            chat_title: str = "",
                            reply_author: Mapping | None = None,
                            buyer_is_reply_author: bool = False,
                            bot=None
                            ) -> ParsedIntent:
    """LLM-разбор исправления одного поля уже показанного предложения.

    Смысл исправления понимает модель; код не сопоставляет фразы. Серверная
    сборка всё равно перепроверяет capability/срок/цель через ``build_intent``
    и ``resolve_target``. ``field`` — формальное имя поля (target/duration/
    action/proposal), а не пользовательская формулировка.
    """
    body = str(text or "").strip()
    if not body:
        raise IntentError("proposal_empty")
    if llm is None or not callable(getattr(llm, "generate_background", None)):
        raise IntentError("llm_unavailable")
    payload = json.dumps(dict(current or {}), ensure_ascii=False,
                         sort_keys=True, default=str)
    messages = [
        {"role": "system", "content": _EDIT_SYSTEM_PROMPT},
        {"role": "user", "content":
            _context_block(chat_title=chat_title, reply_author=reply_author,
                           buyer_is_reply_author=buyer_is_reply_author,
                           bot=bot)
            + "\nТекущее предложение: " + payload
            + "\nИзменяемое поле: " + str(field or "")
            + "\nИсправление пользователя: " + body},
    ]
    try:
        # Same contract as `parse_intent`: interactive deadline from settings,
        # retries/backoff owned by the transport.
        raw = await llm.generate_background(
            messages, purpose="shop_moderation_intent",
            deadline=interactive_deadline_seconds(), max_attempts=None)
    except Exception:      # noqa: BLE001 — модель недоступна = честный отказ
        logger.warning("[shop-moderation] intent edit LLM failed", exc_info=True)
        raise IntentError("llm_unavailable")
    return parse_llm_intent(raw)


# ── target resolution ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class ReplyTarget:
    """A real Telegram target resolved from chat data.

    ``ref`` names the roster handle the model chose; ``source`` records the
    real source ("ответ", "история", "алиас", "ссылка").  ``user_id`` and
    ``message_id`` always come from Telegram/DB data, never from model text.
    """

    user_id: int | None = None
    username: str = ""
    name: str = ""
    message_id: int | None = None
    message_date: int | None = None
    thread_id: int | None = None
    is_bot: bool = False
    ref: str = ""
    source: str = ""

    def as_mapping(self) -> dict:
        return {
            "user_id": self.user_id, "username": self.username,
            "name": self.name, "message_id": self.message_id,
            "message_date": self.message_date,
            "thread_id": self.thread_id,
            "is_bot": bool(self.is_bot), "ref": self.ref,
            "source": self.source,
        }

    @classmethod
    def from_mapping(cls, data: Mapping | None) -> "ReplyTarget | None":
        if not isinstance(data, Mapping):
            return None
        user_id = data.get("user_id")
        message_id = data.get("message_id")
        try:
            user_id = int(user_id) if user_id is not None else None
        except (TypeError, ValueError):
            user_id = None
        try:
            message_id = int(message_id) if message_id is not None else None
        except (TypeError, ValueError):
            message_id = None
        if user_id is None and message_id is None:
            return None
        def _opt_int(key):
            raw = data.get(key)
            if raw is None or isinstance(raw, bool):
                return None
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        return cls(
            user_id=user_id, username=str(data.get("username") or ""),
            name=str(data.get("name") or ""), message_id=message_id,
            message_date=_opt_int("message_date"),
            thread_id=_opt_int("thread_id"),
            is_bot=bool(data.get("is_bot", False)),
            ref=str(data.get("ref") or ""), source=str(data.get("source") or ""))


def _target_from_candidate(candidate: addressees.AddresseeCandidate) -> ReplyTarget:
    return ReplyTarget(
        user_id=candidate.user_id, username=candidate.username,
        name=candidate.name, message_id=candidate.message_id,
        message_date=getattr(candidate, "message_date", None),
        thread_id=getattr(candidate, "thread_id", None),
        is_bot=candidate.is_bot, ref=candidate.ref,
        source=(candidate.sources[0] if candidate.sources else ""))


def _target_from_reply(reply: ReplyTarget) -> ReplyTarget:
    return ReplyTarget(
        user_id=reply.user_id, username=reply.username, name=reply.name,
        message_id=reply.message_id, message_date=reply.message_date,
        thread_id=reply.thread_id, is_bot=reply.is_bot,
        ref=reply.ref or "reply", source=reply.source or "ответ")


def _same_target(left: ReplyTarget, right: ReplyTarget) -> bool:
    return (left.user_id, left.message_id) == (right.user_id, right.message_id)


def _dedupe_targets(items: Sequence[ReplyTarget], *, needs_user: bool,
                    needs_message: bool) -> list[ReplyTarget]:
    """Collapse duplicates by the identity the requested capability uses."""
    merged: dict[tuple, ReplyTarget] = {}
    for item in items:
        if needs_user and item.user_id is None:
            continue
        if needs_message and not needs_user and item.message_id is None:
            continue
        if needs_user:
            key: tuple = ("u", item.user_id)
        elif needs_message:
            key = ("m", item.message_id)
        else:
            key = ("u", item.user_id, "m", item.message_id)
        existing = merged.get(key)
        if existing is None:
            merged[key] = item
            continue
        # Same identity from two sources: keep one row but do not lose the
        # message reference when the same participant is also a link target.
        merged[key] = ReplyTarget(
            user_id=existing.user_id or item.user_id,
            username=existing.username or item.username,
            name=existing.name or item.name,
            message_id=existing.message_id or item.message_id,
            is_bot=existing.is_bot or item.is_bot,
            ref=existing.ref or item.ref,
            source=existing.source or item.source)
    return list(merged.values())


_RESOLUTION_REASONS = {
    "invalid_username": "target_unresolved",
    "unknown_user": "target_unresolved",
    # A token that resolves to a bot/channel rather than a private member is a
    # real impossibility, not an unknown name: report it instead of asking for
    # the same @username again.
    "not_a_user": "target_not_a_user",
    "not_member": "target_not_member",
    "ambiguous": "target_ambiguous",
    "no_rights": "target_unavailable",
    "source_unavailable": "target_source_unavailable",
    "username_changed": "target_identity_changed",
    "name_changed": "target_identity_changed",
    "own_bot": "target_own_bot",
    "self": "target_self",
}


def resolution_reason(status: str) -> str:
    """Typed user-facing reason for a canonical resolution status.

    One shared mapping so the intake, the target editor and the resolver seam
    cannot disagree about what an unresolved identity means.
    """
    return _RESOLUTION_REASONS.get(str(status or ""), "target_unresolved")


def _target_matches_explicit(target: ReplyTarget | None, *, username: str,
                             mention: str) -> bool:
    """True only when ``target`` is the explicitly named identity.

    A ref/reply is never a substitute for a different person merely because
    canonical username resolution failed.  A username is the strongest key;
    a display-name mention is accepted only as an exact normalized match.
    """
    if target is None:
        return False
    if username:
        return bool(str(target.username or "").strip()) and (
            str(target.username).lstrip("@").casefold() == username.casefold())
    if mention:
        if not str(target.name or "").strip():
            return False
        return bool(addressees.candidate_matches_mention(target, mention))
    return False


def _explicit_target(parsed: ParsedIntent, *, roster, reply: ReplyTarget | None,
                     needs_user: bool = False, needs_message: bool = False
                     ) -> tuple[ReplyTarget | None, str]:
    """Resolve server-verified target evidence without guessing from a ref.

    Model ``target_ref``/``target_refs`` are never identity proof.  Direct
    reply/username/ID/confirmed-choice results come from the canonical
    materializer (``target_user_id``/``target_resolution``) or a real reply.
    An explicit display-name fragment is matched against all allowed roster
    fields; a single indirect/incomplete match asks for confirmation.
    """
    if parsed.target_user_id is not None:
        uid = int(parsed.target_user_id)
        msg_id = None
        if (needs_message and reply is not None and not reply.is_bot
                and reply.user_id is not None
                and int(reply.user_id) == int(uid)
                and reply.message_id is not None):
            msg_id = int(reply.message_id)
        return ReplyTarget(
            user_id=uid,
            username=str(parsed.target_username or "").strip().lstrip("@"),
            name=str(parsed.target_mention or "").strip(),
            message_id=msg_id,
            message_date=(reply.message_date if msg_id is not None
                          and reply is not None else None),
            thread_id=(reply.thread_id if msg_id is not None
                       and reply is not None else None),
            ref=f"u{uid}", source="реестр"), ""
    status = str(parsed.target_resolution or "")
    if status:
        if status == "resolved":
            return None, "target_unresolved"
        if status == "ambiguous":
            return None, "target_ambiguous"
        reason = _RESOLUTION_REASONS.get(status)
        if reason is None and status != "source_unavailable":
            reason = "target_unresolved"
        if reason is not None:
            return None, reason
    source_unavailable = status == "source_unavailable"

    username = str(parsed.target_username or "").strip().lstrip("@")
    mention = " ".join(str(parsed.target_mention or "").split())
    reply_target = (_target_from_reply(reply)
                    if reply is not None and not bool(reply.is_bot) else None)

    named: list[ReplyTarget] = []
    if username:
        if not username.isdigit():
            if roster is not None:
                matches = roster.find_username(username)
                named.extend(_target_from_candidate(item) for item in matches)
            elif reply_target is not None and _target_matches_explicit(
                    reply_target, username=username, mention=""):
                named.append(reply_target)
        if not named and not source_unavailable:
            # A direct @username that cannot be verified is never replaced by
            # a similar name, a model ref or the reply author.
            return None, ("target_source_unavailable" if source_unavailable
                          else "target_unresolved_reply")
    elif mention:
        matches: tuple = ()
        if roster is not None:
            matches = addressees.match_roster(
                roster, mention, include_inactive=False,
                allow_prefix=True)
        if (reply_target is not None
                and _target_matches_explicit(
                    reply_target, username="", mention=mention)):
            named.append(reply_target)
        if not matches and not named:
            return None, ("target_source_unavailable" if source_unavailable
                          else "target_unresolved_reply")
        if not matches:
            matches = ()
        non_prefix = [m for m in matches if not m.prefix]
        if matches and not non_prefix:
            return None, "target_ambiguous"
        if non_prefix:
            ids = {int(m.user_id) for m in non_prefix}
            if len(ids) > 1:
                return None, "target_ambiguous"
            match = non_prefix[0]
            exact = any(m.exact for m in non_prefix)
            if exact and bool(getattr(roster, "identity_complete", False)):
                named.append(_target_from_candidate(match.candidate))
            elif not named:
                return None, "target_ambiguous"

    unique_named = _dedupe_targets(
        named, needs_user=needs_user, needs_message=needs_message)
    if len(unique_named) > 1:
        return None, "target_ambiguous"
    named_target = unique_named[0] if unique_named else None

    # A real reply and an explicit different identity conflict -> ask.
    if named_target is not None:
        if reply_target is not None and reply_target.user_id is not None \
                and named_target.user_id is not None \
                and int(reply_target.user_id) != int(named_target.user_id):
            return None, "target_ambiguous"
        return named_target, ""
    # A non-empty model ref that is neither "reply" nor a real roster ref is
    # an unknown selection: never silently fall back to the replied author.
    # A grounded message-link candidate (mN from the user's own text link) is
    # a real message reference even when no participant is needed.
    ref_value = str(getattr(parsed, "target_ref", "") or "").strip()
    if ref_value and ref_value != "reply":
        candidate = roster.get(ref_value) if roster is not None else None
        if candidate is None:
            return None, ("target_source_unavailable" if source_unavailable
                          else "target_unresolved")
        if (needs_message and candidate.message_id is not None
                and str(ref_value).startswith("m")):
            return _target_from_candidate(candidate), ""
    if reply_target is not None:
        if source_unavailable and mention:
            return None, "target_source_unavailable"
        return reply_target, ""
    if parsed.target_ref and str(parsed.target_ref).strip() not in ("", "reply"):
        # Ignored for identity; a non-reply ref alone cannot choose a person.
        return None, ("target_source_unavailable" if source_unavailable
                      else "target_unresolved")
    return None, ""


def resolve_target(parsed: ParsedIntent, *, reply: ReplyTarget | None,
                   buyer_user_id: int, roster=None,
                   established: ReplyTarget | None = None,
                   bot=None
                   ) -> tuple[ReplyTarget, str]:
    """Resolve the real target from roster/reply/established, or ask.

    No source is mandatory: a reply, an explicit @username, a display name, a
    chat alias, a previously known participant or a verified message link can
    identify the target.  Without a usable reference the server asks instead
    of guessing.
    """
    capability = MODERATION_CAPABILITIES.get(parsed.capability)
    needs_user = bool(capability is not None and capability.needs_target_user)
    needs_message = bool(capability is not None
                         and capability.needs_reply_message)
    if bot is not None and is_bot_target(
            bot=bot, username=parsed.target_username,
            user_id=parsed.target_user_id, name=parsed.target_mention):
        return ReplyTarget(), "target_own_bot"
    explicit, reason = _explicit_target(
        parsed, roster=roster, reply=reply,
        needs_user=needs_user, needs_message=needs_message)
    if reason:
        return ReplyTarget(), reason
    if (explicit is not None and explicit.is_bot and bot is not None
            and is_bot_target(bot=bot, user_id=explicit.user_id)
            and not (str(parsed.target_username or "").strip()
                     or str(parsed.target_mention or "").strip()
                     or parsed.target_user_id is not None)):
        # A bare `target_ref="reply"` to the bot's own message is the answer
        # being replied to, not an explicit request to moderate the bot.  Only
        # a model-named own identity is the meaningful ``target_own_bot``.
        explicit, reason = None, ""
    if explicit is not None:
        target = explicit
    elif reply is not None and not reply.is_bot:
        target = _target_from_reply(reply)
    elif established is not None:
        target = established
    else:
        # A reply to the bot's own clarifying question is not itself a target;
        # a model that really wants the bot sets its identity explicitly and
        # is caught as ``target_own_bot`` above.
        target = ReplyTarget()

    if capability is not None and capability.needs_target_user:
        if target.user_id is None:
            return ReplyTarget(), "target_required"
        if target.is_bot:
            # Distinguish "this is the bot itself" (a meaningful server
            # refusal) from another protected bot/administrator target.
            if bot is not None and is_bot_target(
                    bot=bot, user_id=target.user_id,
                    username=target.username, name=target.name):
                return ReplyTarget(), "target_own_bot"
            return ReplyTarget(), "target_protected"
        if bot is not None and is_bot_target(bot=bot, user_id=target.user_id):
            return ReplyTarget(), "target_own_bot"
        if int(target.user_id) == int(buyer_user_id):
            return ReplyTarget(), "target_self"
    if capability is not None and capability.needs_reply_message:
        if target.message_id is None:
            return ReplyTarget(), "message_required"
        if target.is_bot:
            if bot is not None and is_bot_target(
                    bot=bot, user_id=target.user_id):
                return ReplyTarget(), "target_own_bot"
            return ReplyTarget(), "target_protected"
    return target, ""


def capability_duration(parsed: ParsedIntent, *, fallback_seconds: int | None,
                        max_seconds: int) -> tuple[int | None, str]:
    """Срок из текста/тарифа; обязательный срок без значения — уточнение."""
    capability = MODERATION_CAPABILITIES.get(parsed.capability)
    if capability is None or not capability.needs_duration:
        return None, ""
    if parsed.indefinite:
        if not capability.allows_indefinite:
            return None, "indefinite_not_available"
        # An indefinite term is not a duration; never fall back to a tariff.
        return None, ""
    value = parsed.duration_seconds or fallback_seconds
    if not value:
        return None, "duration_required"
    product_min, _, logical_max = _duration_bounds()
    ceiling = min(int(max_seconds or 0) or logical_max, logical_max)
    if value < product_min:
        # The sellable minimum is the catalog's 60 s: Telegram's 30 s platform
        # floor plus a 30 s margin so quote-to-send latency cannot make the
        # purchased finite term permanent.
        return None, "duration_too_short"
    if value > ceiling:
        return None, "duration_too_long"
    return int(value), ""


def build_intent(parsed: ParsedIntent, *, reply: ReplyTarget | None,
                 buyer_user_id: int, fallback_seconds: int | None,
                 max_seconds: int, proposal_text: str, roster=None,
                 established: ReplyTarget | None = None,
                 target: ReplyTarget | None = None,
                 indefinite: bool = False, bot=None) -> tuple[
                     IntentDraft | None, str, tuple[str, ...]]:
    """Серверная сборка намерения: (intent, reason, missing)."""
    if not parsed.capability:
        missing = ("capability",)
        return None, "capability_required", missing
    if indefinite and not parsed.indefinite:
        parsed = replace(parsed, indefinite=True)
    capability = MODERATION_CAPABILITIES[parsed.capability]
    # A capability owns its mandatory parameter type.  A model can fill the
    # generic structured fields for any action; fields that do not belong to
    # this capability are not a new requirement and must not dead-end the
    # turn (live 2.58.322: kick arrived with indefinite=true, a finite mute
    # arrived with effect_duration_seconds but no schedule).
    if bool(indefinite) and not capability.allows_indefinite:
        # An explicit caller-selected permanent term is a real request that
        # cannot be honoured; only the model's optional artifact is ignored.
        return None, "indefinite_not_available", ()
    if parsed.indefinite and not capability.allows_indefinite:
        parsed = replace(parsed, indefinite=False)
    elif (parsed.indefinite and capability.allows_cadence
          and parsed.duration_seconds is not None):
        # A model artifact may set indefinite=true together with an explicit
        # duration for a standing rule; the concrete finite term wins instead
        # of silently turning the rule permanent.
        parsed = replace(parsed, indefinite=False)
    if parsed.schedule and capability.key not in (CAP_MUTE, CAP_BAN):
        return None, "schedule_not_supported", ()
    if parsed.schedule and parsed.indefinite:
        # A periodic obligation is bounded by its own term; an indefinite
        # schedule is a separate product decision and is not silently turned
        # into a permanent restriction.
        return None, "schedule_indefinite_not_supported", ()
    if not parsed.schedule and parsed.effect_duration_seconds is not None:
        # ``effect_duration_seconds`` is the length of one occurrence inside a
        # real schedule.  Without ``schedule`` it is a model artifact of a
        # plain one-shot action; it must not ask "how often to repeat".
        parsed = replace(parsed, effect_duration_seconds=None)
    missing: list[str] = []
    if target is None:
        target, target_reason = resolve_target(
            parsed, reply=reply, buyer_user_id=buyer_user_id, roster=roster,
            established=established, bot=bot)
    else:
        target_reason = ""
        if (bot is not None and target.user_id is not None
                and is_bot_target(bot=bot, user_id=target.user_id)):
            target_reason = "target_own_bot"
    if target_reason in ("target_required", "message_required"):
        missing.append("target")
    elif target_reason:
        return None, target_reason, ()
    duration, duration_reason = capability_duration(
        parsed, fallback_seconds=fallback_seconds, max_seconds=max_seconds)
    if parsed.indefinite:
        duration = None
    if duration_reason == "duration_required":
        missing.append("duration")
    elif duration_reason:
        return None, duration_reason, ()
    cadence = 1
    if capability.allows_cadence:
        raw_cadence = parsed.cadence
        cadence = 1 if raw_cadence is None else int(raw_cadence)
        # Cadence is a positive step counter, not a quota: every N-th message
        # is valid for any N >= 1.  The only upper bound is the SQLite signed
        # 64-bit storage limit of ``shop_moderation_rules.cadence``; larger
        # values would overflow after payment, so they are rejected here.
        if cadence < 1:
            return None, "cadence_invalid", ()
        if cadence > MAX_CADENCE:
            return None, "cadence_too_large", ()
        if parsed.indefinite and cadence != 1:
            return None, "indefinite_term_invalid", ()
    match_media = ""
    if capability.allows_media_filter:
        raw_media = str(parsed.match_media or "").strip().lower()
        if raw_media:
            if capability.key == CAP_DELETE_NEW:
                if raw_media not in MATCH_MEDIA_VALUES:
                    return None, "condition_invalid", ()
                match_media = raw_media
            else:
                # ``media_restrict`` keeps the requested formal subset: a
                # photo-only request blocks only can_send_photos, never the
                # whole media set.  The generic whole-media marker or the
                # complete set stays represented by the canonical empty value.
                kinds = _media_restrict_kinds(parsed.match_media)
                if kinds is None:
                    return None, "condition_not_applicable", ()
                match_media = ",".join(kinds)
    elif parsed.match_media:
        # A media filter on a capability without a per-kind field.  The L1
        # structured plan expresses "restrict these media kinds" as
        # ``action=mute`` + ``match_media``; the specialized parse names
        # ``media_restrict``.
        if capability.key == CAP_MEDIA_ALLOW:
            # The reverse effect restores only the permission fields the
            # shop's restriction removed (from the journaled snapshot).  A
            # generic whole-media marker is exactly that effect.  A narrower
            # filter is not honoured: it would grant media permissions the
            # user did not ask for, so it stays fail-closed.
            if not _media_filter_names_whole_set(parsed.match_media):
                return None, "condition_not_applicable", ()
            match_media = ""
        elif capability.key == CAP_MUTE and not parsed.schedule:
            # A finite mute narrowed to media kinds is a media restriction,
            # not a plain mute: applying the mute would also block text while
            # dropping the filter would silently widen the request.
            kinds = _media_restrict_kinds(parsed.match_media)
            if kinds is None:
                return None, "condition_not_applicable", ()
            capability = MODERATION_CAPABILITIES[CAP_MEDIA_RESTRICT]
            parsed = replace(parsed, capability=CAP_MEDIA_RESTRICT)
            match_media = ",".join(kinds)
        elif capability.key == CAP_MEDIA_RESTRICT:
            kinds = _media_restrict_kinds(parsed.match_media)
            if kinds is None:
                return None, "condition_not_applicable", ()
            match_media = ",".join(kinds)
        else:
            # A media filter on a capability that cannot honour it would
            # silently broaden a conditional request into an unconditional
            # effect.
            return None, "condition_not_applicable", ()
    schedule = None
    effect_duration = None
    if parsed.schedule:
        raw_effect = _positive_int(parsed.effect_duration_seconds)
        if raw_effect is None:
            return None, "effect_duration_required", ()
        product_min, native_max, _logical_max = _duration_bounds()
        if raw_effect < product_min:
            return None, "effect_duration_too_short", ()
        if raw_effect > int(native_max):
            # One occurrence must fit one native Telegram window; a longer
            # periodic effect would need a renewal chain inside every
            # occurrence, which is a different contract and is not silently
            # approximated.
            return None, "effect_duration_too_long", ()
        if duration is not None and raw_effect > int(duration):
            # One occurrence cannot outlast the purchased obligation term.
            return None, "effect_duration_too_long", ()
        schedule = dict(parsed.schedule)
        effect_duration = int(raw_effect)
    message_id = target.message_id if capability.needs_reply_message else None
    if capability.needs_reply_message and message_id is None:
        missing.append("target")
    if missing:
        return None, "missing_parameters", tuple(dict.fromkeys(missing))
    indefinite = bool(parsed.indefinite)
    revision = _revision_of(parsed.capability, target.user_id, message_id,
                            duration, cadence, proposal_text,
                            indefinite=indefinite, match_media=match_media,
                            schedule=schedule,
                            effect_duration_seconds=effect_duration)
    intent = IntentDraft(
        capability=parsed.capability,
        target_user_id=(int(target.user_id)
                        if capability.needs_target_user
                        and target.user_id is not None else None),
        target_label=(target.name or target.username or ""),
        target_username=str(target.username or ""),
        target_message_id=(int(message_id) if message_id is not None else None),
        target_message_date=(_positive_int(getattr(target, "message_date", None))
                             if message_id is not None else None),
        target_message_thread_id=(_positive_int(
            getattr(target, "thread_id", None))
            if message_id is not None else None),
        duration_seconds=duration,
        indefinite=indefinite,
        cadence=cadence,
        match_media=match_media,
        schedule=schedule,
        effect_duration_seconds=effect_duration,
        reason=parsed.reason,
        proposal_text=str(proposal_text or ""),
        revision=revision,
        long_term_mode=str(getattr(parsed, "long_term_mode", "") or ""),
        requested_duration_seconds=_positive_int(
            getattr(parsed, "requested_duration_seconds", None)),
    )
    return intent, "", ()


def _revision_of(capability: str, user_id: int | None, message_id: int | None,
                 duration: int | None, cadence: int, proposal: str, *,
                 indefinite: bool = False, match_media: str = "",
                 schedule: Mapping | None = None,
                 effect_duration_seconds: int | None = None) -> str:
    import hashlib
    import json as _json
    raw = "|".join([
        str(capability), str(user_id or ""), str(message_id or ""),
        "indefinite" if indefinite else str(duration or ""),
        str(cadence), str(match_media or ""),
        _json.dumps(schedule or {}, sort_keys=True, separators=(",", ":")),
        str(effect_duration_seconds or ""),
        str(proposal or "").strip(),
    ])
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


# ── человекочитаемые тексты (без имён в коде) ──────────────────────────────
def _human_duration(seconds: int | None) -> str:
    if not seconds:
        return "без срока"
    value = int(seconds)
    if value % 86400 == 0:
        return f"{value // 86400} дн."
    if value % 3600 == 0:
        return f"{value // 3600} ч"
    if value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def _plural(value: int, one: str, few: str, many: str) -> str:
    number = abs(int(value))
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def natural_duration(seconds: int | None) -> str:
    """Human term with the owner's wording ("1 день", "2 часа", "5 минут").

    Kept separate from the compact ``_human_duration`` used in result texts:
    the pre-confirmation question is read as a sentence, not as metadata.
    """
    if not seconds:
        return "без срока"
    value = int(seconds)
    if value % 86400 == 0:
        days = value // 86400
        return f"{days} {_plural(days, 'день', 'дня', 'дней')}"
    if value % 3600 == 0:
        hours = value // 3600
        return f"{hours} {_plural(hours, 'час', 'часа', 'часов')}"
    if value % 60 == 0:
        minutes = value // 60
        return f"{minutes} {_plural(minutes, 'минуту', 'минуты', 'минут')}"
    return f"{value} с"


def sanitize_target_label(value: Any) -> str:
    """Plain target text for every vote path; never a Telegram ping.

    Strips leading ``@`` from each whitespace token so a message-only label
    such as ``@legit_handle`` renders as ``legit_handle``.  Display names are
    preserved as plain text; no mention entity is ever constructed.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    return " ".join(
        token for token in (part.lstrip("@") for part in text.split())
        if token)


def target_label(intent: IntentDraft) -> str:
    """Human label for vote text: display name, never a Telegram ping.

    The poll/control/result text may identify the target by the resolved
    display name; it must not emit ``@username`` or a mention entity.  If only
    a username is known, use it as plain text without the leading ``@``.
    """
    label = sanitize_target_label(intent.target_label)
    if label:
        return label
    username = sanitize_target_label(intent.target_username)
    if username:
        return username
    if intent.target_user_id is not None:
        return "участник"
    if intent.target_message_id is not None:
        return "сообщение"
    return "участник"


def preview_target(intent: IntentDraft) -> str:
    """Target label for the confirmation card (not the poll question).

    The card is not a Telegram poll, so a verified @username may be used when
    it disambiguates an emoji-only display name.  The poll keeps the
    ping-free ``target_label``.
    """
    username = sanitize_target_label(intent.target_username)
    if username:
        return f"@{username}"
    return target_label(intent)


def _term_phrase(intent: IntentDraft) -> str:
    return "бессрочно" if intent.indefinite else natural_duration(
        intent.duration_seconds)


_MEDIA_PHRASE = {
    "photo": "фото", "video": "видео", "document": "документы",
    "animation": "анимации", "audio": "аудио", "voice": "голосовые",
    "video_note": "видеосообщения", "sticker": "стикеры", "text": "текст",
}


def _join_ru_phrases(phrases: Sequence[str]) -> str:
    items = list(dict.fromkeys(item for item in phrases if item))
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} и {items[1]}"
    return ", ".join(items[:-1]) + " и " + items[-1]


def media_filter_phrase(value: object) -> str:
    """Human phrase for a formal ``match_media`` value (empty if unknown)."""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if raw in _MEDIA_PHRASE:
        return _MEDIA_PHRASE[raw]
    tokens = _media_filter_tokens(raw)
    if not tokens:
        return ""
    phrases: list[str] = []
    for token in tokens:
        phrase = _MEDIA_PHRASE.get(token, "")
        if not phrase:
            return ""
        phrases.append(phrase)
    return _join_ru_phrases(phrases)


def media_restriction_phrase_for(match_media: object) -> str:
    """Human phrase of the media kinds actually blocked by the field scope.

    The Telegram field granularity is reflected here: requesting animation or
    sticker shares ``can_send_other_messages``, so both formal kinds are
    named rather than silently hiding the sibling kind.
    """
    raw = str(match_media or "").strip().lower()
    if not raw:
        return ""
    try:
        fields = media_permission_fields_for_match_media(raw)
    except ValueError:
        return media_filter_phrase(raw)
    field_set = set(fields)
    phrases: list[str] = []
    for kind in MEDIA_RESTRICT_KIND_ORDER:
        mapped = MEDIA_KIND_PERMISSION_FIELDS.get(kind, ())
        if any(name in field_set for name in mapped):
            phrase = _MEDIA_PHRASE.get(kind, "")
            if phrase:
                phrases.append(phrase)
    return _join_ru_phrases(phrases)


def media_restriction_phrase(intent: IntentDraft) -> str:
    return media_restriction_phrase_for(
        getattr(intent, "match_media", "") or "")


def media_restriction_action_label(match_media: object) -> str:
    """Short title of a media restriction scoped to concrete kinds."""
    phrase = media_restriction_phrase_for(match_media)
    return f"Запрет только {phrase}" if phrase else "Запрет медиа"


def media_phrase(intent: IntentDraft) -> str:
    return media_filter_phrase(getattr(intent, "match_media", "") or "")


def schedule_phrase(intent: IntentDraft) -> str:
    schedule = getattr(intent, "schedule", None)
    if not isinstance(schedule, Mapping):
        return ""
    kind = str(schedule.get("kind") or "")
    if kind == "interval":
        every = _int_or_none(schedule.get("every"))
        return (f"каждые {_human_duration(every)}" if every else "")
    if kind == "calendar":
        at = str(schedule.get("at") or "")
        freq = str(schedule.get("freq") or "")
        when = {"daily": "каждый день", "weekly": "каждую неделю",
                "monthly": "каждый месяц"}.get(freq, "по расписанию")
        return f"{when} в {at}" if at else when
    return ""


def build_question(intent: IntentDraft, *, who: str | None = None) -> str:
    """Вопрос опроса строится backend'ом из проверенного контракта.

    ``who`` lets the confirmation card use a verified @username; the poll
    itself always calls this without it and keeps the ping-free display label.
    """
    who = who or target_label(intent)
    capability = intent.capability
    term = _term_phrase(intent)
    recurring = schedule_phrase(intent)
    effect = _human_duration(getattr(intent, "effect_duration_seconds", None))
    if capability == CAP_MUTE:
        if recurring:
            return (f"Мутить {who} {recurring} на {effect} "
                    f"в течение {_human_duration(intent.duration_seconds)}?")
        return (f"Замутить {who} бессрочно?" if intent.indefinite
                else f"Замутить {who} на {term}?")
    if capability == CAP_KICK:
        return f"Кикнуть {who}?"
    if capability == CAP_BAN:
        if recurring:
            return (f"Банить {who} {recurring} на {effect} "
                    f"в течение {_human_duration(intent.duration_seconds)}?")
        return (f"Забанить {who} бессрочно?" if intent.indefinite
                else f"Забанить {who} на {term}?")
    if capability == CAP_DELETE_MESSAGE:
        return f"Удалить сообщение {who}?"
    if capability == CAP_DELETE_NEW:
        every = "каждое" if intent.cadence <= 1 else f"каждое {intent.cadence}-е"
        media = media_phrase(intent)
        only = f" ({media})" if media else ""
        if intent.indefinite:
            return f"Удалять {every} новое сообщение{only} {who} бессрочно?"
        return (f"Удалять {every} новое сообщение{only} {who} в течение "
                f"{_human_duration(intent.duration_seconds)}?")
    if capability == CAP_MEDIA_RESTRICT:
        restricted = media_restriction_phrase(intent)
        media = f"только {restricted}" if restricted else "медиа"
        if recurring:
            return (f"Запретить {who} отправлять {media} {recurring} на "
                    f"{effect} в течение "
                    f"{_human_duration(intent.duration_seconds)}?")
        return (f"Запретить {who} отправлять {media} бессрочно?"
                if intent.indefinite
                else f"Запретить {who} отправлять {media} на {term}?")
    if capability == CAP_MEDIA_ALLOW:
        return f"Снять запрет медиа с {who}?"
    if capability == CAP_UNMUTE:
        return f"Размутить {who}?"
    if capability == CAP_UNBAN:
        return f"Разбанить {who}?"
    if capability == CAP_WARN:
        return f"Предупредить {who}?"
    return "Применить предложенное действие?"


def capability_choice_label(capability: str) -> str:
    """Short storefront choice label for a moderation capability."""
    labels = {
        CAP_MUTE: "Сообщения",
        CAP_BAN: "Бан",
        CAP_KICK: "Кик",
        CAP_DELETE_MESSAGE: "Удалить сообщение",
        CAP_DELETE_NEW: "Удаление новых сообщений",
        CAP_MEDIA_RESTRICT: "Медиа",
        CAP_MEDIA_ALLOW: "Снять запрет медиа",
        CAP_UNMUTE: "Снять мут",
        CAP_UNBAN: "Разбан",
        CAP_WARN: "Предупреждение",
    }
    return labels.get(str(capability or ""), str(capability or "Действие"))


def capability_action_text(capability: str) -> str:
    """Human action label for one capability (single source, no duplicates).

    Infinitive, sentence-ready wording.  The old refusals ("исключить из чата
    с возможностью вернуться", "запретить вход в чат") were technical and no
    longer appear in any moderation preview.
    """
    if capability == CAP_MUTE:
        return "замутить"
    if capability == CAP_KICK:
        return "кикнуть"
    if capability == CAP_BAN:
        return "забанить"
    if capability == CAP_DELETE_MESSAGE:
        return "удалить сообщение"
    if capability == CAP_DELETE_NEW:
        return "удалять новые сообщения"
    if capability == CAP_MEDIA_RESTRICT:
        return "запретить медиа"
    if capability == CAP_MEDIA_ALLOW:
        return "разрешить медиа"
    if capability == CAP_UNMUTE:
        return "снять мут"
    if capability == CAP_UNBAN:
        return "разбанить"
    if capability == CAP_WARN:
        return "предупредить"
    return "модерационное действие"


def action_text(intent: IntentDraft) -> str:
    """Человекочитаемое действие без срока и цены (единый источник)."""
    if intent.capability == CAP_MEDIA_RESTRICT:
        restricted = media_restriction_phrase(intent)
        if restricted:
            return f"запретить только {restricted}"
    return capability_action_text(intent.capability)


def _action_details_lines(intent: IntentDraft) -> list[str]:
    if intent.capability == CAP_MUTE:
        lines = ["Действие: мут."]
        if intent.indefinite:
            lines.append("Срок: бессрочно, до отдельного снятия.")
        return lines
    if intent.capability == CAP_KICK:
        return ["Действие: кик."]
    if intent.capability == CAP_BAN:
        lines = ["Действие: бан."]
        if intent.indefinite:
            lines.append("Срок: бессрочно, до отдельного разбана.")
        return lines
    if intent.capability == CAP_DELETE_MESSAGE:
        return ["Действие: удаление одного сообщения без возможности "
                "восстановить."]
    if intent.capability == CAP_DELETE_NEW:
        lines = ["Действие: удаление только новых подходящих сообщений "
                 "после активации; прошлая история не затрагивается."]
        every = ("каждое" if int(intent.cadence or 1) <= 1
                 else f"каждое {int(intent.cadence)}-е")
        lines.append(f"Удалять: {every} новое сообщение.")
        if intent.indefinite:
            lines.append("Срок: бессрочно, до отдельного снятия.")
        return lines
    if intent.capability == CAP_UNMUTE:
        return ["Действие: размут."]
    if intent.capability == CAP_UNBAN:
        return ["Действие: разбан."]
    if intent.capability == CAP_MEDIA_RESTRICT:
        restricted = media_restriction_phrase(intent)
        media = f"только {restricted}" if restricted else "медиа"
        lines = [f"Действие: запрет {media}; обычные текстовые сообщения "
                 "остаются разрешены."]
        if intent.indefinite:
            lines.append("Срок: бессрочно, до отдельного снятия.")
        return lines
    if intent.capability == CAP_MEDIA_ALLOW:
        return ["Действие: снятие запрета медиа."]
    return []


def admin_demotion_note(intent: IntentDraft) -> str:
    """One compact pre-confirmation line when admin rights must be removed."""
    if not bool(getattr(intent, "admin_demotion_required", False)):
        return ""
    if intent.capability == CAP_KICK:
        return ("Перед киком административные права будут сняты; после "
                "возвращения в чат бот попробует восстановить их.")
    if intent.capability == CAP_BAN:
        return "На время бана административные права будут сняты."
    if intent.capability == CAP_MUTE:
        return "На время мута административные права будут сняты."
    if intent.capability == CAP_MEDIA_RESTRICT:
        return ("На время ограничения административные права будут сняты; "
                "после окончания восстановим.")
    return ""


def _canonical_price_text(price_text: str) -> str:
    """Canonical star glyph U+2605; stored/legacy U+2B50 is still accepted."""
    return (str(price_text or "")
            .replace("\u2b50\ufe0f", "★").replace("\u2b50", "★"))


def build_owner_confirmation_text(intent: IntentDraft, *, price_text: str,
                                  free: bool,
                                  initiator_is_owner: bool,
                                  initiator: str = "") -> str:
    """Условия микрогруппы: решение принимает фактический владелец.

    Ни срок действия, ни цена не подменяются тарифом или длительностью
    голосования: опроса здесь нет.
    """
    price_text = _canonical_price_text(price_text)
    lines: list[str] = []
    if str(initiator or "").strip():
        lines.extend([f"Инициатор: {str(initiator).strip()}", ""])
    lines += ["Предложение действия", *_action_details_lines(intent),
              f"Участник: {target_label(intent)}."]
    note = admin_demotion_note(intent)
    if note:
        lines.append(note)
    if intent.indefinite:
        lines.append("Срок: бессрочно.")
    elif intent.duration_seconds:
        lines.append(f"Срок: {_human_duration(intent.duration_seconds)}.")
    lines.append(f"Стоимость: {price_text}.")
    if initiator_is_owner:
        lines.append("Решение подтверждает владелец группы.")
    else:
        lines.append("Решение подтверждает владелец группы: он может "
                     "подтвердить или отклонить действие в этом чате.")
    if not free:
        # The actual price is already on the card («Бесплатно»); a free
        # operation has no payment/refund sentence.
        lines.append("Оплата уже авторизована; при отклонении вернётся.")
    if intent.reason:
        lines.append(f"Заявленная инициатором причина: {intent.reason}")
    return "\n".join(lines)


def build_personality_owner_confirmation_text(*, proposal_text: str,
                                              duration_seconds: int | None,
                                              price_text: str, free: bool,
                                              initiator_is_owner: bool,
                                              initiator: str = "") -> str:
    price_text = _canonical_price_text(price_text)
    lines = []
    if str(initiator or "").strip():
        lines.extend([f"Инициатор: {str(initiator).strip()}", ""])
    lines += [
        "Предложение новой личности",
        # Полный текст предложения без обрезки: доставка расщепляет его по
        # физическому лимиту Telegram на стороне транспорта, а не здесь.
        f"Личность: {str(proposal_text or '')}",
        "Область: этот чат.",
    ]
    if duration_seconds:
        lines.append(f"Срок роли: {_human_duration(duration_seconds)}.")
    lines.append(f"Стоимость: {price_text}.")
    if initiator_is_owner:
        lines.append("Решение подтверждает владелец группы.")
    else:
        lines.append("Решение подтверждает владелец группы: он может "
                     "подтвердить или отклонить действие в этом чате.")
    if not free:
        lines.append("Оплата уже авторизована; при отклонении она не "
                     "возвращается по условиям товара.")
    return "\n".join(lines)


def build_terms_text(intent: IntentDraft, *, quorum: int,
                     poll_seconds: int, price_text: str,
                     cleanup_guaranteed: bool, free: bool | None = None,
                     effective_quorum: int | None = None,
                     eligible_voters: int | None = None,
                     approval_text: str = "",
                     initiator: str = "") -> str:
    """Compact immutable voting terms (one rule; no duplicate question).

    Only the initiator, the actual financial state, the single decision rule
    and an explicitly given reason are shown.  The poll itself carries the
    question and native timer, so repeating them here is noise.
    """
    # Contract parameters kept for existing callers; the derby/quorum axes are
    # no longer part of the rendered terms for new orders.
    del quorum, poll_seconds, cleanup_guaranteed, effective_quorum
    del eligible_voters, approval_text
    price_text = _canonical_price_text(price_text)
    is_free = (price_text.strip().lower() in ("бесплатно", "0 ★", "0 ⭐")
               if free is None else bool(free))
    lines: list[str] = []
    if str(initiator or "").strip():
        lines.extend([f"Инициатор: {str(initiator).strip()}", ""])
    if is_free:
        # Actual free (including an owner/admin waiver over a public price):
        # one simple «Бесплатно», never the ordinary price plus a duplicate
        # privilege note (owner 2026-12-16 exact copy).
        lines.append("Бесплатно. Одобрено, если «За» больше «Против».")
    else:
        lines.append(f"Оплачено: {price_text.strip()}")
        lines.append("")
        lines.append("Одобрено, если «За» больше «Против». "
                     "При отклонении — возврат.")
    if str(intent.reason or "").strip():
        lines.extend(["", f"Причина: {str(intent.reason).strip()}"])
    return "\n".join(lines)


# ── validation against the live chat ───────────────────────────────────────
@dataclass(frozen=True)
class TargetFacts:
    ok: bool
    reason: str = ""
    status: str = ""
    username: str = ""
    name: str = ""
    chat_type: str = ""
    #: Target is an administrator and the setting allowed moderation.
    admin: bool = False
    #: This capability must temporarily remove the target's admin rights.
    admin_demotion_required: bool = False
    #: The target is currently absent from the chat (status left / non-member).
    absent: bool = False


async def _admin_moderation_allowed(chat_id: int) -> bool:
    from services import shop_config
    return await shop_config.admin_moderation_allowed(int(chat_id))


def _admin_rights_snapshot(member: Any) -> dict[str, bool]:
    """Real boolean admin rights of an administrator member (no invention)."""
    rights: dict[str, bool] = {}
    for name in ADMIN_RIGHT_FIELDS:
        value = getattr(member, name, None)
        if isinstance(value, bool):
            rights[name] = value
    return rights


def admin_demotion_required(capability: str, *, needs_restrict: bool) -> bool:
    """Whether this action needs the target demoted before execution."""
    if capability:
        return capability in ADMIN_DEMOTION_CAPABILITIES
    # Legacy callers pass only the right flags; a restricting action is the
    # conservative case that needs a removable admin status.
    return bool(needs_restrict)


async def verify_target(bot, *, chat_id: int, user_id: int | None,
                        needs_restrict: bool, needs_delete: bool,
                        buyer_user_id: int,
                        reverse: bool = False,
                        allow_banned: bool = False,
                        capability: str = "",
                        allow_admin_moderation: bool | None = None,
                        allow_absent: bool = False
                        ) -> TargetFacts:
    """Проверить фактический тип чата, членство цели и права бота.

    ``reverse`` relaxes the *membership* gate for ``unmute``/``unban``: their
    legitimate target is precisely a currently restricted/kicked participant,
    who is not an ordinary present member. The protected-target and self-target
    checks still apply; authorization is still the approved grant/order.

    Administrator targets are governed by the per-chat setting
    ``Разрешить модерацию администраторов`` (owner 2026-12-10 §19-20).  With
    the setting OFF the previous protection stays.  With it ON, the admin
    status alone is not a refusal; the action still needs the real Telegram
    rights: ``can_be_edited`` on the target and ``can_promote_members`` on the
    bot for actions that require removing admin rights.  The chat owner and
    this bot remain unconditionally protected.
    """
    try:
        chat = await bot.get_chat(chat_id=int(chat_id))
    except Exception:      # noqa: BLE001 — нет чата = отказ
        logger.warning("[shop-moderation] get_chat failed | chat=%s", chat_id,
                       exc_info=True)
        return TargetFacts(False, "chat_unavailable")
    chat_type = str(getattr(chat, "type", "") or "")
    if chat_type not in ("supergroup", "group"):
        return TargetFacts(False, "chat_not_group", chat_type=chat_type)
    if needs_restrict and chat_type != "supergroup":
        return TargetFacts(False, "chat_not_supergroup", chat_type=chat_type)
    bot_id = getattr(bot, "id", None)
    if bot_id is None:
        me = getattr(bot, "me", None)
        bot_id = getattr(me, "id", None)
    if bot_id is None:
        try:
            me = await bot.get_me()
            bot_id = getattr(me, "id", None)
        except Exception:      # noqa: BLE001 — неизвестный бот = отказ
            return TargetFacts(False, "bot_unavailable", chat_type=chat_type)
    if user_id is not None and int(user_id) == int(bot_id):
        # The canonical Telegram id proves the target is this bot itself.
        # This is a real server prohibition, not "participant not found".
        return TargetFacts(False, "target_own_bot", chat_type=chat_type)
    try:
        rights = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(bot_id))
    except Exception:      # noqa: BLE001 — нет прав = отказ
        logger.warning("[shop-moderation] bot rights check failed | chat=%s",
                       chat_id, exc_info=True)
        return TargetFacts(False, "bot_rights_unavailable", chat_type=chat_type)
    if (needs_restrict and not _is_full_admin(rights)
            and not bool(getattr(rights, "can_restrict_members", False))):
        return TargetFacts(False, "bot_cannot_restrict", chat_type=chat_type)
    if (needs_delete and not _is_full_admin(rights)
            and not bool(getattr(rights, "can_delete_messages", False))):
        return TargetFacts(False, "bot_cannot_delete", chat_type=chat_type)
    if user_id is None:
        return TargetFacts(True, chat_type=chat_type)
    try:
        member = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(user_id))
    except Exception:      # noqa: BLE001 — цель не проверена = отказ
        logger.warning("[shop-moderation] target member check failed | "
                       "chat=%s", chat_id, exc_info=True)
        return TargetFacts(False, "target_unavailable", chat_type=chat_type)
    status = str(getattr(getattr(member, "status", ""), "value",
                         getattr(member, "status", "")) or "")
    user = getattr(member, "user", None)
    username = str(getattr(user, "username", "") or "")
    name = " ".join(filter(None, [
        str(getattr(user, "first_name", "") or ""),
        str(getattr(user, "last_name", "") or "")])).strip()
    if bool(getattr(user, "is_bot", False)):
        return TargetFacts(False, "target_protected", status=status,
                           username=username, name=name, chat_type=chat_type)
    if status == "creator":
        # The Telegram chat owner's membership and rights are never a shop
        # target, regardless of the per-chat admin-moderation setting.
        return TargetFacts(False, "target_protected", status=status,
                           username=username, name=name, chat_type=chat_type)
    if status == "administrator":
        allowed = allow_admin_moderation
        if allowed is None:
            allowed = await _admin_moderation_allowed(int(chat_id))
        if not allowed:
            return TargetFacts(False, "target_protected", status=status,
                               username=username, name=name,
                               chat_type=chat_type)
        demotion = admin_demotion_required(
            capability, needs_restrict=needs_restrict)
        if demotion:
            if not bool(getattr(member, "can_be_edited", False)):
                # Real Bot API fact: this administrator cannot be edited by
                # this bot.  Never report a false "participant not found".
                return TargetFacts(False, "target_admin_immutable",
                                   status=status, username=username,
                                   name=name, chat_type=chat_type)
            bot_can_promote = (_is_full_admin(rights)
                               or bool(getattr(rights, "can_promote_members",
                                               False)))
            if not bot_can_promote:
                return TargetFacts(False, "bot_cannot_edit_admin",
                                   status=status, username=username,
                                   name=name, chat_type=chat_type)
        return TargetFacts(True, status=status, username=username, name=name,
                           chat_type=chat_type, admin=True,
                           admin_demotion_required=bool(demotion))
    absent = False
    absent_allowed = bool(allow_absent) and (
        capability in ABSENCE_TOLERANT_CAPABILITIES)
    confirmed_absent = False
    if status == "restricted":
        raw_is_member = getattr(member, "is_member", None)
        if isinstance(raw_is_member, bool):
            member_flag = raw_is_member
        else:
            # Telegram omitted the membership fact in an incomplete
            # ``restricted`` object: this is unknown, not confirmed absence.
            return TargetFacts(False, "membership_unknown", status=status,
                               username=username, name=name,
                               chat_type=chat_type)
        if not member_flag and not reverse:
            if not absent_allowed:
                return TargetFacts(False, "target_not_member", status=status,
                                   username=username, name=name,
                                   chat_type=chat_type)
            confirmed_absent = True
    elif status in ("kicked", "banned"):
        # A ban target is exactly the inactive participant that unban lifts.
        if not (reverse or allow_banned or absent_allowed):
            return TargetFacts(False, "target_not_member", status=status,
                               username=username, name=name,
                               chat_type=chat_type)
        confirmed_absent = bool(absent_allowed and not reverse
                                and not allow_banned)
    elif status == "left":
        if not absent_allowed:
            return TargetFacts(False, "target_not_member", status=status,
                               username=username, name=name,
                               chat_type=chat_type)
        confirmed_absent = True
    elif status != "member":
        # Unknown/empty/unsupported status is never evidence of absence.
        return TargetFacts(False, "target_unavailable", status=status,
                           username=username, name=name,
                           chat_type=chat_type)
    absent = bool(confirmed_absent)
    if int(user_id) == int(buyer_user_id):
        return TargetFacts(False, "target_self", status=status,
                           username=username, name=name, chat_type=chat_type)
    return TargetFacts(True, status=status, username=username, name=name,
                       chat_type=chat_type, absent=absent)


@dataclass(frozen=True)
class AdminRemovalPlan:
    """Server facts for one temporary admin demotion."""

    required: bool = False
    reason: str = ""
    snapshot: Mapping[str, bool] | None = None


@dataclass(frozen=True)
class AdminRestoreObligation:
    """Durable restoration duty backed by its own dedicated grant."""

    directive_id: str = ""
    grant_id: str = ""
    reason: str = ""


async def _read_member(bot, *, chat_id: int, user_id: int):
    return await bot.get_chat_member(chat_id=int(chat_id),
                                     user_id=int(user_id))


async def inspect_admin_removal(
    bot, db, *, chat_id: int, user_id: int | None, capability: str,
    authority: Any | None, now: int,
    allow_admin_moderation: bool | None = None,
) -> AdminRemovalPlan:
    """Re-read the real target/bot rights right before a paid execution.

    No state is changed here.  A required demotion needs a durable restoration
    obligation (``ensure_admin_restore_obligation``) before any native call.
    """
    if capability not in ADMIN_DEMOTION_CAPABILITIES \
            or not isinstance(user_id, int):
        return AdminRemovalPlan()
    try:
        member = await _read_member(bot, chat_id=int(chat_id),
                                    user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = refuse, never invent
        return AdminRemovalPlan(required=True, reason="target_unavailable")
    status = _status_value(member)
    if status == "creator":
        return AdminRemovalPlan(required=True, reason="target_protected")
    if status != "administrator":
        return AdminRemovalPlan()
    allowed = allow_admin_moderation
    if allowed is None:
        allowed = await _admin_moderation_allowed(int(chat_id))
    if not allowed:
        return AdminRemovalPlan(required=True, reason="target_protected")
    if not bool(getattr(member, "can_be_edited", False)):
        return AdminRemovalPlan(required=True, reason="target_admin_immutable")
    bot_id = await _bot_user_id(bot)
    if bot_id is None:
        return AdminRemovalPlan(required=True, reason="bot_unavailable")
    try:
        bot_member = await _read_member(bot, chat_id=int(chat_id),
                                        user_id=int(bot_id))
    except Exception:      # noqa: BLE001
        return AdminRemovalPlan(required=True, reason="bot_rights_unavailable")
    if not (_is_full_admin(bot_member)
            or bool(getattr(bot_member, "can_promote_members", False))):
        return AdminRemovalPlan(required=True, reason="bot_cannot_edit_admin")
    if not (_is_full_admin(bot_member)
            or bool(getattr(bot_member, "can_restrict_members", False))):
        return AdminRemovalPlan(required=True, reason="bot_cannot_restrict")
    snapshot = _admin_rights_snapshot(member)
    if not snapshot:
        return AdminRemovalPlan(required=True, reason="target_admin_rights_unknown")
    if authority is None or db is None:
        # A demotion without the durable restoration obligation is not
        # acceptable: it would turn a temporary restriction into an
        # unaccounted indefinite loss of rights.
        return AdminRemovalPlan(
            required=True, reason="admin_rights_obligation_unavailable")
    return AdminRemovalPlan(required=True, snapshot=snapshot)


async def ensure_admin_restore_obligation(
    db, *, authority, chat_id: int, user_id: int, capability: str,
    snapshot: Mapping[str, bool], now: int,
) -> AdminRestoreObligation:
    """Create the durable restore obligation in the existing directive store.

    The restoration duty has its own dedicated, indefinite ``action_grants``
    authority.  It must not be coupled to the paid order grant: a refund,
    cancellation, expiry or supersede of the purchase may revoke that paid
    grant, but it must never leave the demoted administrator without the
    restoration attempt.  The dedicated grant is revoked only when the
    restoration duty itself is settled or explicitly cancelled.

    It is also a separate ``obligation_id`` so cancelling the restoration can
    never mark the paid mute/ban effect as reverted.  The existing directive
    runner is the only executor/scheduler.
    """
    from services import action_grants
    from services import managed_directives as directives

    if db is None or authority is None:
        return AdminRestoreObligation(
            reason="admin_rights_obligation_unavailable")
    targets = dict(getattr(authority, "target", {}) or {})
    order_id = str(targets.get("order_id") or "") or None
    owner = _positive_int(getattr(authority, "actor_user_id", None))
    if owner is None:
        owner = _positive_int(targets.get("buyer_user_id"))
    if owner is None:
        owner = _positive_int(targets.get("owner_user_id"))
    operation_key = str(getattr(authority, "operation_key", "") or "")
    if owner is None or not operation_key:
        return AdminRestoreObligation(
            reason="admin_rights_obligation_scope_missing")
    grant_key = "moderation-admin-restore-grant:%s:%s:%s" % (
        operation_key, int(user_id), str(capability))
    try:
        issued = await action_grants.issue_grant(
            db, kind=action_grants.KIND_MODERATION,
            owner_user_id=int(owner), chat_id=int(chat_id),
            capabilities=("shop_moderation_action",),
            scope={"params": {
                "capability": str(capability),
                "target_user_id": int(user_id),
                "chat_id": int(chat_id),
                "admin_restore": True,
            }},
            source_kind=action_grants.SOURCE_SYSTEM,
            idempotency_key=grant_key,
            ttl_seconds=None,
            reason="admin_rights_restore",
            now=int(now))
    except Exception:      # noqa: BLE001 — no independent authority = no demotion
        logger.warning("[shop-moderation] admin restore grant issue failed | "
                       "chat=%s | target=%s", chat_id, user_id,
                       exc_info=True)
        return AdminRestoreObligation(
            reason="admin_rights_obligation_unavailable")
    if not issued.issued or issued.grant is None:
        return AdminRestoreObligation(
            reason=str(issued.reason_code
                       or "admin_rights_obligation_unavailable"))
    restore_grant = issued.grant
    idem = "moderation-admin-restore:%s:%s:%s" % (
        operation_key, int(user_id), str(capability))
    restore_targets = {
        "kind": "moderation_admin_restore",
        "chat_id": int(chat_id),
        "target_user_id": int(user_id),
        "capability": str(capability),
        "admin_rights": {str(key): bool(value)
                         for key, value in snapshot.items()
                         if isinstance(value, bool)},
        "admin_rights_captured_at": int(now),
        "order_id": order_id,
        "buyer_user_id": int(owner),
        "basis": str(getattr(authority, "basis", "") or ""),
        "grant_capability": "shop_moderation_action",
        # This internal grant is the restoration's own non-paid authority.
        # The paid order grant is never referenced here.
        "restore_grant_id": str(restore_grant.grant_id),
    }
    try:
        result = await directives.create_directive(
            db, owner_user_id=int(owner), chat_id=int(chat_id),
            steps=[{"action": "moderation"}],
            # The shared runner retries on its normal tick.  This is a
            # technical cadence, not a product term limit; the obligation
            # remains until it is settled or the owner cancels it.
            trigger={"kind": "interval",
                     "every": int(ADMIN_RESTORE_POLL_SECONDS)},
            grant_id=str(restore_grant.grant_id),
            grant_generation=int(restore_grant.generation),
            source_kind=directives.SOURCE_SHOP_ORDER,
            order_id=order_id,
            source_text=("Восстановление прав администратора после "
                         "ограничения"),
            targets=restore_targets,
            expires_at=None,
            idempotency_key=idem,
            obligation_id="adminrestore:" + uuid.uuid4().hex,
            indefinite=True,
            now=int(now))
    except Exception:      # noqa: BLE001 - no durable duty = no demotion
        logger.warning("[shop-moderation] admin restore obligation create "
                       "failed | chat=%s | target=%s", chat_id, user_id,
                       exc_info=True)
        result = None
    if result is not None and result.ok and result.directive is not None:
        return AdminRestoreObligation(
            directive_id=str(result.directive.directive_id),
            grant_id=str(getattr(result.directive, "grant_id", "")
                         or restore_grant.grant_id))
    if (result is not None
            and str(result.reason_code or "")
            == getattr(directives, "REASON_DIRECTIVE_IDEMPOTENCY_CONFLICT",
                       "")
            and result.directive is not None):
        existing_grant = str(getattr(result.directive, "grant_id", "") or "")
        if existing_grant and existing_grant != restore_grant.grant_id:
            # The duty already exists under another internal grant; do not
            # leave this second authority standing.
            try:
                await action_grants.revoke_grant(
                    db, str(restore_grant.grant_id),
                    reason="admin_restore_duplicate_grant", now=int(now))
            except Exception:      # noqa: BLE001 — best effort
                logger.warning(
                    "[shop-moderation] duplicate restore grant cleanup "
                    "failed | grant=%s", restore_grant.grant_id,
                    exc_info=True)
        return AdminRestoreObligation(
            directive_id=str(result.directive.directive_id),
            grant_id=(existing_grant or str(restore_grant.grant_id)))
    # The dedicated grant never authorized an effect; revoke it so a failed
    # obligation creation cannot leave a standing internal authority.
    try:
        await action_grants.revoke_grant(
            db, str(restore_grant.grant_id),
            reason="admin_restore_obligation_not_created", now=int(now))
    except Exception:      # noqa: BLE001 — best effort cleanup
        logger.warning("[shop-moderation] admin restore grant cleanup failed "
                       "| grant=%s", restore_grant.grant_id, exc_info=True)
    reason = (str(getattr(result, "reason_code", "") or "")
              if result is not None
              else "admin_rights_obligation_unavailable")
    return AdminRestoreObligation(
        reason=reason or "admin_rights_obligation_unavailable")


async def demote_admin_once(bot, *, chat_id: int, user_id: int,
                            snapshot: Mapping[str, bool]) -> tuple[bool, str]:
    """Remove exactly the administrator rights Telegram allows this bot to."""
    rights = {str(key): False for key, value in snapshot.items()
              if isinstance(value, bool)}
    if not rights:
        return False, "target_admin_rights_unknown"
    try:
        await bot.promote_chat_member(
            chat_id=int(chat_id), user_id=int(user_id), **rights)
    except Exception as exc:      # noqa: BLE001 — honest typed reason
        reason = classify_telegram_failure(exc, CAP_KICK)
        logger.warning("[shop-moderation] admin demotion failed | chat=%s | "
                       "target=%s | reason=%s", chat_id, user_id, reason)
        if reason in ("bot_cannot_restrict", "bot_cannot_delete"):
            return False, "bot_cannot_edit_admin"
        if reason == "target_not_member":
            return False, "target_not_member"
        return False, "admin_rights_removal_failed"
    try:
        member = await _read_member(bot, chat_id=int(chat_id),
                                    user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = not declared success
        return False, "target_unavailable"
    if _status_value(member) == "administrator":
        return False, "admin_rights_removal_failed"
    return True, ""


def _restorable_admin_rights(snapshot: Mapping[str, Any],
                             bot_member: Any) -> dict[str, bool]:
    """Original rights the bot is actually able to grant back.

    Passing every original flag is not enough: a bot cannot grant a right it
    does not hold.  Rights outside the bot's own set are reported as a partial
    restoration instead of a false full success.
    """
    bot_full = _is_full_admin(bot_member)
    rights: dict[str, bool] = {}
    for key, value in snapshot.items():
        if not isinstance(value, bool):
            continue
        if value and not bot_full \
                and not bool(getattr(bot_member, str(key), False)):
            continue
        rights[str(key)] = value
    return rights


def _restore_confirmed(snapshot: Mapping[str, Any], member: Any) -> list[str]:
    """Original rights still missing after the promote call."""
    missing: list[str] = []
    for key, value in snapshot.items():
        if isinstance(value, bool) and value \
                and not bool(getattr(member, str(key), False)):
            missing.append(str(key))
    return missing


def _classify_restore_failure(exc: BaseException) -> str:
    """``transient`` when a later tick can succeed, else ``permanent``."""
    try:
        from aiogram import exceptions as tg
    except Exception:      # pragma: no cover
        return "transient"
    if isinstance(exc, (
            getattr(tg, "TelegramRetryAfter", ()),
            getattr(tg, "TelegramNetworkError", ()),
            getattr(tg, "TelegramServerError", ()),
            getattr(tg, "TelegramConflictError", ()))):
        return "transient"
    if isinstance(exc, (
            getattr(tg, "TelegramUnauthorizedError", ()),
            getattr(tg, "TelegramForbiddenError", ()),
            getattr(tg, "TelegramNotFound", ()),
            getattr(tg, "TelegramMigrateToChat", ()))):
        return "permanent"
    text = _normalized_telegram_text(exc)
    if any(token in text for token in (
            "user not found", "participant", "user is deactivated",
            "user id invalid")):
        # The participant is not in the chat right now; the membership gate
        # already defers, and this race stays retryable.
        return "transient"
    if isinstance(exc, getattr(tg, "TelegramBadRequest", ())):
        return "permanent"
    return "transient"


async def _notify_admin_restore(sender, chat_id: int, text: str) -> None:
    if not callable(sender):
        return
    try:
        await sender(int(chat_id), str(text))
    except Exception:      # noqa: BLE001 — the durable result is authoritative
        logger.warning("[shop-moderation] admin restore notice failed | "
                       "chat=%s", chat_id, exc_info=True)


def _restore_message(capability: str, outcome: str) -> str:
    if capability == CAP_MUTE:
        if outcome == "restored":
            return "Мут закончился. Права администратора восстановлены."
        if outcome == "partial":
            return ("Мут закончился. Права администратора восстановлены "
                    "не полностью.")
        return "Мут закончился, но восстановить права администратора не удалось."
    if outcome == "restored":
        return "Ограничение закончилось. Права администратора восстановлены."
    if outcome == "partial":
        return ("Ограничение закончилось. Права администратора восстановлены "
                "не полностью.")
    return ("Ограничение закончилось, но восстановить права администратора "
            "не удалось.")


async def revoke_admin_restore_grant(
    db, targets: Mapping[str, Any], *, reason: str,
    actor_user_id: int | None = None, now: int | None = None,
) -> bool:
    """Revoke only the restoration duty's own dedicated grant.

    The paid order grant is deliberately never touched: a refund/cancel of the
    purchase may revoke that grant and must not affect the restoration.
    """
    from services import action_grants
    grant_id = str((targets or {}).get("restore_grant_id") or "")
    if not grant_id:
        return False
    try:
        return bool(await action_grants.revoke_grant(
            db, grant_id, reason=reason, actor_user_id=actor_user_id,
            now=now))
    except Exception:      # noqa: BLE001 — the duty still remains durable
        logger.warning("[shop-moderation] admin restore grant revoke failed | "
                       "grant=%s", grant_id, exc_info=True)
        return False


async def _settle_restore_directive(db, ctx, *, reason: str) -> None:
    from services import managed_directives as directives
    try:
        result = await directives.cancel_directive(
            db, str(getattr(ctx, "directive_id", "") or ""),
            expected_generation=int(getattr(ctx, "directive_generation", 0) or 0),
            actor_source="system", reason=reason)
        if result.ok:
            await revoke_admin_restore_grant(
                db, dict(getattr(ctx, "targets", {}) or {}),
                reason=reason, now=int(getattr(ctx, "now", 0) or 0) or None)
    except Exception:      # noqa: BLE001 — the run result remains recorded
        logger.warning("[shop-moderation] admin restore directive settle "
                       "failed | directive=%s",
                       getattr(ctx, "directive_id", ""), exc_info=True)


async def execute_admin_restore_step(
    step, *, ctx, db, bot, sender=None, now_fn=None,
) -> dict:
    """One restoration tick for the existing directive runner.

    Deferral is a successful tick (the interval schedules the next one); a
    confirmed restoration/partial/permanent failure settles the obligation.
    The checks use the live Telegram state, so restarts, extensions and
    concurrent restrictions are handled by observation, not by a second
    scheduler or a mutable in-memory flag.
    """
    del step
    from services import shop_bot_rights

    targets = dict(getattr(ctx, "targets", {}) or {})
    chat_id = _int_or_none(targets.get("chat_id")) or _int_or_none(
        getattr(ctx, "chat_id", None))
    user_id = _int_or_none(targets.get("target_user_id"))
    capability = str(targets.get("capability") or "")
    snapshot = targets.get("admin_rights")
    if chat_id is None or user_id is None or not capability \
            or not isinstance(snapshot, Mapping):
        return {"ok": False, "reason": "admin_restore_scope_missing"}
    try:
        member = await _read_member(bot, chat_id=int(chat_id),
                                    user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = try again later
        return {"ok": True, "result": {"restored": False,
                                       "deferred": True,
                                       "reason": "target_unavailable"}}
    status = _status_value(member)
    if status == "creator":
        # The owner's later decision / platform protection wins.
        await _settle_restore_directive(db, ctx, reason="owner_protected")
        return {"ok": True, "result": {"restored": False,
                                       "complete": True,
                                       "reason": "owner_protected"}}
    if status == "administrator":
        # Somebody (the owner or another admin) promoted the participant after
        # the shop demoted them.  Never overwrite that later decision.
        await _settle_restore_directive(db, ctx, reason="external_admin_change")
        return {"ok": True, "result": {"restored": False,
                                       "complete": True,
                                       "reason": "external_admin_change"}}
    if status in ("restricted", "kicked", "banned", "left"):
        # An incompatible restriction or missing membership is a real reason
        # not to restore yet; the obligation stays durable.
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": status}}
    if status != "member":
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "membership_unknown"}}
    bot_id = await _bot_user_id(bot)
    if bot_id is None:
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "bot_unavailable"}}
    try:
        bot_member = await _read_member(bot, chat_id=int(chat_id),
                                        user_id=int(bot_id))
    except Exception:      # noqa: BLE001
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "bot_rights_unavailable"}}
    if not (shop_bot_rights.is_full_admin(bot_member)
            or bool(getattr(bot_member, "can_promote_members", False))):
        # The bot cannot currently grant any admin right.  Keep the duty
        # visible (active directive) instead of silently dropping it.
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "bot_cannot_edit_admin"}}
    rights = _restorable_admin_rights(snapshot, bot_member)
    if not rights:
        await _notify_admin_restore(
            sender, int(chat_id), _restore_message(capability, "failed"))
        await _settle_restore_directive(db, ctx, reason="admin_rights_not_restorable")
        return {"ok": True, "result": {"restored": False, "complete": True,
                                       "reason": "admin_rights_not_restorable"}}
    try:
        await bot.promote_chat_member(
            chat_id=int(chat_id), user_id=int(user_id), **rights)
    except Exception as exc:      # noqa: BLE001 — typed, never a false success
        kind = _classify_restore_failure(exc)
        logger.warning("[shop-moderation] admin rights restore failed | "
                       "chat=%s | target=%s | kind=%s | %s", chat_id, user_id,
                       kind, exc.__class__.__name__)
        if kind == "permanent":
            await _notify_admin_restore(
                sender, int(chat_id), _restore_message(capability, "failed"))
            await _settle_restore_directive(
                db, ctx, reason="admin_rights_restore_failed")
            return {"ok": True, "result": {
                "restored": False, "complete": True,
                "reason": "admin_rights_restore_failed"}}
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "telegram_transient"}}
    try:
        confirmed = await _read_member(bot, chat_id=int(chat_id),
                                       user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = not successful
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "restore_unconfirmed"}}
    if _status_value(confirmed) != "administrator":
        return {"ok": True, "result": {"restored": False, "deferred": True,
                                       "reason": "restore_unconfirmed"}}
    missing = _restore_confirmed(snapshot, confirmed)
    if missing:
        # A truthful partial outcome: the bot cannot grant more than it holds.
        await _notify_admin_restore(
            sender, int(chat_id), _restore_message(capability, "partial"))
        await _settle_restore_directive(db, ctx, reason="admin_rights_partial")
        return {"ok": True, "result": {
            "restored": False, "partial": True, "complete": True,
            "missing_rights": missing,
            "reason": "admin_rights_partial"}}
    await _notify_admin_restore(
        sender, int(chat_id), _restore_message(capability, "restored"))
    await _settle_restore_directive(db, ctx, reason="admin_rights_restored")
    return {"ok": True, "result": {"restored": True, "complete": True,
                                   "reason": "admin_rights_restored"}}


async def existing_restriction_state(
    bot, *, chat_id: int, user_id: int | None, capability: str,
    duration_seconds: int | None, now: int,
) -> str:
    """Server fact: is the target under an equal/stronger restriction?

    This is a capability/permission check, not a text classifier.  ``mute`` is
    compared by ``can_send_messages``/``until_date``; a kicked/banned member is
    reported as ``banned``.  Unknown membership returns ``unknown`` and the
    caller must not treat it as an authorization to execute.
    """
    if user_id is None:
        return "none"
    try:
        member = await bot.get_chat_member(
            chat_id=int(chat_id), user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = unknown
        return "unknown"
    status = _status_value(member)
    if status in ("kicked", "banned"):
        return "banned"
    if status != "restricted":
        return "none"
    if capability != CAP_MUTE:
        # kick/ban are stronger than an existing mute; the normal target check
        # still decides whether they are executable.
        return "none"
    can_send = send_permissions_of(member).get("can_send_messages")
    until = member_until(member)
    requested = int(duration_seconds or 0)
    if can_send is False:
        if until <= 0:
            # The existing mute is already permanent: it is equal/stronger for
            # both finite and indefinite requests.
            return "equal_or_stronger"
        if requested <= 0:
            # A requested indefinite term is stronger than any finite mute;
            # it must be allowed to supersede the existing bounded effect
            # instead of being refused as "already restricted".
            return "weaker"
        if until >= int(now) + requested:
            return "equal_or_stronger"
        return "weaker"
    return "none"


def _status_value(member: Any) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


#: Permissions a shop mute removes and a shop unmute may restore.  Admin/forum
#: rights are never touched: an unmute lifts a send mute, it does not promote.
SEND_PERMISSION_FIELDS: tuple[str, ...] = (
    "can_send_messages",
    "can_send_audios",
    "can_send_documents",
    "can_send_photos",
    "can_send_videos",
    "can_send_video_notes",
    "can_send_voice_notes",
    "can_send_polls",
    "can_send_other_messages",
    "can_add_web_page_previews",
)

#: A purchased reverse may lift only a restriction this shop actually applied
#: and journaled.  A manual/admin restriction has no shop contribution and is
#: not silently cancelled by money.
REASON_PROTECTED_RESTRICTION = "protected_restriction"


def send_permissions_of(member: Any) -> dict[str, bool]:
    """Read the present send permissions of a ``ChatMember`` (no invention)."""
    # ChatMemberRestricted exposes these fields directly. ChatPermissions is
    # used by getChat/default permissions and by older adapters.
    permissions = getattr(member, "permissions", None) or member
    result: dict[str, bool] = {}
    for name in SEND_PERMISSION_FIELDS:
        value = getattr(permissions, name, None)
        if value is not None:
            result[name] = bool(value)
    return result


def member_until(member: Any) -> int:
    value = getattr(member, "until_date", None)
    if hasattr(value, "timestamp"):
        return int(value.timestamp())
    return int(value or 0)


def permissions_mapping(value: Any) -> dict[str, bool]:
    """Normalise a frozen/journaled permission snapshot to known booleans."""
    if not isinstance(value, Mapping):
        return {}
    result: dict[str, bool] = {}
    for name in SEND_PERMISSION_FIELDS:
        raw = value.get(name)
        if isinstance(raw, bool):
            result[name] = raw
    return result


async def _journal_conn(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


async def latest_resource_effect(db, *, resource_key: str,
                                 effect_kind: str = "") -> dict | None:
    """Newest applied/unknown effect on a resource (read-only provenance)."""
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    conn = await _journal_conn(db)
    if conn is None:
        return None
    return await effects.latest_effect(
        conn, resource_key=str(resource_key), effect_kind=str(effect_kind),
        states=(obligations.EFFECT_APPLIED, obligations.EFFECT_UNKNOWN))


def _effect_desired(row: Mapping | None) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        return {}
    raw = row.get("desired_json")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = None
    if not isinstance(raw, Mapping):
        return {}
    return dict(raw)


def _effect_snapshot(row: Mapping | None) -> dict[str, bool]:
    return permissions_mapping(
        _effect_desired(row).get("preserved_permissions"))


def _merge_accumulated_media_snapshot(
        preserved: object, *,
        previous_desired: Mapping[str, Any],
        observed_state: Any,
        current_fields: Sequence[str]) -> dict[str, bool]:
    """Merge per-field pre-restriction snapshots for media accumulation.

    A field already restricted by the shop keeps the original snapshot from
    the earlier effect.  A newly added field must instead take its currently
    observed value before this call restricts it; reusing the old all-true
    snapshot would later make ``media_allow`` lift an independent admin
    restriction that appeared between the two shop actions.
    """
    from services import moderation_interaction as interaction
    merged = dict(permissions_mapping(preserved))
    previous_fields = set(_media_fields_from_mapping(previous_desired))
    previous_snapshot = permissions_mapping(
        previous_desired.get("preserved_permissions"))
    observed = permissions_mapping(
        getattr(observed_state, "send_permissions", None))
    current = set(current_fields)
    for name in interaction.MEDIA_SEND_PERMISSION_FIELDS:
        if name in previous_fields:
            if name in previous_snapshot:
                merged[name] = bool(previous_snapshot[name])
        elif name in current:
            if name in observed:
                merged[name] = bool(observed[name])
            else:
                # Missing live value must not leave a stale snapshot grant.
                merged.pop(name, None)
    return merged


def _intent_media_scope_fields(intent: Mapping[str, Any]) -> tuple[str, ...]:
    """Granular fields requested by one media-restriction intent/renewal."""
    from services import moderation_interaction as interaction
    raw_fields = intent.get("restricted_fields")
    if isinstance(raw_fields, (list, tuple)):
        allowed = set(interaction.MEDIA_SEND_PERMISSION_FIELDS)
        chosen = {str(name) for name in raw_fields if str(name) in allowed}
        if chosen:
            return tuple(name for name in interaction.MEDIA_SEND_PERMISSION_FIELDS
                         if name in chosen)
    return media_permission_fields_for_match_media(
        intent.get("match_media"))


def effect_matches_state(row, state, *, capability: str, now: int) -> bool:
    """A historical shop receipt is authority only for its observed effect.

    Expiry, a manual replacement and a reverse invalidate the old baseline.
    Unknown effects are reconciled separately, never used as lifting authority.
    """
    if not row or state is None or row.get("state") != "applied":
        return False
    if capability == "mute":
        active = state.muted
        until = state.mute_until
        indefinite = state.mute_indefinite
    elif capability == "ban":
        active = state.banned
        until = state.ban_until
        indefinite = state.ban_indefinite
    elif capability == CAP_MEDIA_RESTRICT:
        from services import moderation_interaction as interaction
        active, indefinite, until = interaction.media_active(state, now=int(now))
    else:
        return False
    expected = row.get("expected_until")
    if not active:
        return False
    try:
        desired = json.loads(row.get("desired_json") or "{}")
    except (TypeError, ValueError):
        desired = {}
    if not isinstance(desired, Mapping):
        desired = {}
    if expected is None:
        if not indefinite:
            return False
    else:
        if int(expected) <= int(now) or int(until or 0) not in (
                int(expected), int(desired.get("logical_end") or expected)):
            return False
    if capability == "mute":
        return all(state.send_permissions.get(name) is False
                   for name in SEND_PERMISSION_FIELDS)
    if capability == CAP_MEDIA_RESTRICT:
        fields = _media_fields_from_mapping(desired)
        return bool(fields) and all(
            state.send_permissions.get(name) is False for name in fields)
    return True


def native_term_state(state, capability: str, *,
                      now: float | int | None = None
                      ) -> tuple[int | None, bool]:
    """(native until, permanent) of one capability in an observed state.

    The renewal runner uses the same per-action fields as the classifier; a
    media restriction is never answered from a mute/ban term.
    """
    if state is None:
        return None, False
    if capability == "mute":
        return state.mute_until, bool(state.mute_indefinite)
    if capability == "ban":
        return state.ban_until, bool(state.ban_indefinite)
    if capability == CAP_MEDIA_RESTRICT:
        from services import moderation_interaction as interaction
        active, indefinite, until = interaction.media_active(
            state, now=int(now if now is not None else time.time()))
        if not active:
            return None, False
        return (None if indefinite else until), bool(indefinite)
    return None, False


async def contribution_count(db, *, chat_id: int, user_id: int,
                             capability: str, state=None,
                             now: float | int | None = None) -> int:
    """Number of journaled contributions occupying one moderation resource."""
    from services import moderation_interaction as interaction
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    conn = await _journal_conn(db)
    if conn is None:
        return 0
    capability = interaction.REVERSE_ACTIONS.get(capability, capability)
    row = await latest_resource_effect(
        db, resource_key=interaction.resource_key(
            int(chat_id), int(user_id), capability), effect_kind=capability)
    if not row:
        return 0
    if state is not None and not effect_matches_state(
            row, state, capability=capability,
            now=int(now if now is not None else time.time())):
        return 0
    desired = json.loads(row.get("desired_json") or "{}")
    return len(set(desired.get("contributions") or (row["effect_key"],)))


def restriction_snapshot(state, capability: str) -> dict:
    """Structured current-restriction context for the vote planner prompt."""
    if state is None:
        return {"capability": capability, "known": False}
    if capability in ("mute", "unmute"):
        active = bool(state.muted)
        until = state.mute_until
        indefinite = bool(state.mute_indefinite)
    elif capability in ("ban", "unban"):
        active = bool(state.banned)
        until = state.ban_until
        indefinite = bool(state.ban_indefinite)
    elif capability in (CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW):
        from services import moderation_interaction as interaction
        active, indefinite, until = interaction.media_active(
            state, now=int(time.time()))
    else:
        active, until, indefinite = False, None, False
    return {
        "capability": str(capability),
        "known": True,
        "active": bool(active),
        "until": int(until) if until is not None else None,
        "indefinite": bool(indefinite),
        "member": bool(state.member),
        "banned": bool(state.banned),
        "muted": bool(state.muted),
    }


async def preserved_permissions_for(db, *, chat_id: int,
                                    user_id: int, state=None,
                                    now: float | int | None = None,
                                    capability: str = "mute"
                                    ) -> dict[str, bool]:
    """The permission snapshot carried by one shop restriction resource.

    A later extension keeps the *original* pre-restriction snapshot: while the
    target is already restricted Telegram only reports the restricted values,
    so reading it again would incorrectly treat the shop's own restriction as
    an independent admin restriction.
    """
    from services import moderation_interaction as interaction
    row = await latest_resource_effect(
        db, resource_key=interaction.resource_key(
            int(chat_id), int(user_id), capability),
        effect_kind=capability)
    if not effect_matches_state(
            row, state, capability=capability,
            now=int(now if now is not None else time.time())):
        return {}
    return _effect_snapshot(row)


async def read_moderation_state(bot, *, chat_id: int, user_id: int | None,
                                message_id: int | None = None, db=None,
                                now: float | int | None = None,
                                ) -> "interaction.ModerationState | None":
    """Read the actual Telegram moderation state of one target.

    ``None`` means membership could not be proven; the caller must fail closed
    instead of treating an unknown state as "no restriction".
    """
    from services import moderation_interaction as interaction
    from services import obligation_model as obligations
    deleted: tuple[int, ...] = ()
    if db is not None and message_id is not None:
        row = await latest_resource_effect(
            db, resource_key=interaction.message_resource_key(
                int(chat_id), int(message_id)),
            effect_kind=interaction.ACTION_DELETE_MESSAGE)
        if row is not None and str(row.get("state") or "") in (
                obligations.EFFECT_APPLIED,):
            deleted = (int(message_id),)
        if not deleted:
            coord = await coordinated_message_deletion(
                db, int(chat_id), int(message_id))
            if coord is not None and str(coord.get("state") or "") in (
                    "applied", "absent"):
                deleted = (int(message_id),)
    if user_id is None:
        return interaction.ModerationState(deleted_message_ids=deleted)
    try:
        member = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(user_id))
    except Exception:      # noqa: BLE001 — not proven = not an empty state
        logger.warning("[shop-moderation] moderation state unavailable | "
                       "chat=%s | target=%s", chat_id, user_id,
                       exc_info=True)
        return None
    status = _status_value(member)
    permissions = send_permissions_of(member)
    if status in ("member", "administrator") and not permissions:
        # Ordinary ChatMemberMember has no permission fields; an administrator
        # member object has no per-member send flags either.  After the
        # temporary demotion (or for an ordinary participant) the chat's
        # default ChatPermissions are the actual baseline, not an invented
        # all-true set.
        try:
            chat = await bot.get_chat(chat_id=int(chat_id))
            permissions = send_permissions_of(chat)
        except Exception:
            return None
    until = member_until(member)
    member_flag = bool(getattr(member, "is_member", False)) or status in (
        "creator", "administrator", "member")
    muted = status == "restricted" and permissions.get(
        "can_send_messages") is False
    banned = status in ("kicked", "banned")
    return interaction.ModerationState(
        member=bool(member_flag and not banned),
        muted=bool(muted),
        mute_until=(until if muted and until > 0 else None),
        mute_indefinite=bool(muted and until <= 0),
        banned=bool(banned),
        ban_until=(until if banned and until > 0 else None),
        ban_indefinite=bool(banned and until <= 0),
        deleted_message_ids=deleted,
        send_permissions=permissions,
        restricted=bool(status == "restricted"),
        restriction_until=(until if status == "restricted" and until > 0
                           else None),
        restriction_indefinite=bool(status == "restricted" and until <= 0),
        member_status=status)


def intent_request(intent: Mapping[str, Any], *,
                   mode: str = "add",
                   allow_absent: bool = False
                   ) -> "interaction.ModerationRequest":
    """Map a frozen typed intent to the pure interaction request."""
    from services import moderation_interaction as interaction
    return interaction.ModerationRequest(
        action=str(intent.get("capability") or ""),
        duration_seconds=_positive_int(intent.get("duration_seconds")),
        indefinite=bool(intent.get("indefinite")),
        mode=mode,
        message_id=_positive_int(intent.get("message_id")),
        allow_absent=bool(allow_absent))


def classify_intent(state, intent: Mapping[str, Any], *, chat_id: int,
                    user_id: int | None, now: float | int | None = None,
                    allow_absent: bool = False
                    ) -> "interaction.InteractionDecision":
    """Production wrapper around the pure interaction state machine."""
    from services import moderation_interaction as interaction
    capability = str(intent.get("capability") or "")
    return interaction.classify(
        state=state,
        request=intent_request(
            intent, allow_absent=(bool(allow_absent)
                                  and capability in ABSENCE_TOLERANT_CAPABILITIES)),
        chat_id=int(chat_id),
        user_id=(int(user_id) if user_id is not None else None), now=now)


async def _read_member_send_permissions(bot, chat_id: int,
                                        user_id: int) -> dict[str, bool]:
    try:
        member = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(user_id))
    except Exception:      # noqa: BLE001 — best effort; journal is preferred
        return {}
    return send_permissions_of(member)


@dataclass(frozen=True)
class ModerationFence:
    """Concrete ownership snapshot that bounds moderation resource mutations.

    Captured with :func:`observe_moderation_resource` BEFORE the native
    Telegram read, or from the executor's own durable applied effect.  A
    mutating caller may only settle journal rows and directives of the observed
    operation and older ones (``resource_seq``); a newer or unknown operation
    is preserved.  A legacy owner without ``resource_seq`` is handled by exact
    observed identity (effect key + obligation/logical run key), never by
    unbounded resource-wide mutation.
    """
    chat_id: int
    user_id: int
    resource_seq: int
    observed_target_seq: int
    effect_key: str = ""
    include_owner: bool = False
    obligation_id: str = ""
    logical_run_key: str = ""
    legacy_exact: bool = False

    @property
    def bounded(self) -> bool:
        return int(self.resource_seq) > 0

    @property
    def mutations_allowed(self) -> bool:
        return self.bounded or self.legacy_exact


def _target_prefix(chat_id: int, user_id: int) -> str:
    from services import moderation_interaction as interaction
    return interaction.resource_key(int(chat_id), int(user_id), "")


async def _target_high_water(db, *, chat_id: int, user_id: int) -> int:
    """Highest durable applied/unknown settlement seq for one target."""
    from services import obligation_effects as effects
    conn = _conn_of(db)
    if conn is None:
        return 0
    try:
        if not await effects.journal_available(conn):
            return 0
        cursor = await conn.execute(
            "SELECT COALESCE(MAX(resource_seq), 0) FROM obligation_effects "
            "WHERE resource_key LIKE ? AND effect_kind<>'moderation_resource' "
            "AND state IN ('applied','unknown')",
            (_target_prefix(chat_id, user_id) + "%",))
        row = await cursor.fetchone()
    except Exception as exc:      # noqa: BLE001 - pre-v62/v63 compatibility
        if _missing_schema_text(exc):
            return 0
        raise
    try:
        return int(row[0] or 0) if row is not None else 0
    except (TypeError, IndexError):
        return 0


async def _target_has_newer_than(db, fence: "ModerationFence") -> bool:
    """True when a newer applied/unknown target operation appeared."""
    from services import obligation_effects as effects
    conn = _conn_of(db)
    if conn is None:
        return False
    try:
        if not await effects.journal_available(conn):
            return False
        cursor = await conn.execute(
            "SELECT 1 FROM obligation_effects WHERE resource_key LIKE ? "
            "AND effect_kind<>'moderation_resource' "
            "AND state IN ('applied','unknown') "
            "AND COALESCE(resource_seq,0) > ? LIMIT 1",
            (_target_prefix(fence.chat_id, fence.user_id) + "%",
             int(fence.observed_target_seq)))
        return await cursor.fetchone() is not None
    except Exception as exc:      # noqa: BLE001 - pre-v62/v63 compatibility
        if _missing_schema_text(exc):
            return False
        raise


def _missing_schema_text(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "no such table" in text or "no such column" in text


async def observe_moderation_resource(db, *, chat_id: int, user_id: int,
                                      capability: str) -> "ModerationFence":
    """Capture the ownership snapshot BEFORE the native state read.

    The high-water mark is taken here, not after the observation, so a newer
    operation committed while Telegram is being read cannot become part of the
    bound.  A legacy origin (NULL sequence) yields an unbounded fence: the
    caller then mutates nothing and preserves uncertainty.
    """
    from services import moderation_interaction as interaction
    origin = await latest_resource_effect(
        db, resource_key=interaction.resource_key(
            int(chat_id), int(user_id), capability), effect_kind=capability)
    sequence = 0
    effect_key = ""
    obligation_id = ""
    logical_run_key = ""
    if origin is not None:
        sequence = int(origin.get("resource_seq") or 0)
        effect_key = str(origin.get("effect_key") or "")
        obligation_id = str(origin.get("obligation_id") or "")
        logical_run_key = str(origin.get("logical_run_key") or "")
    high_water = await _target_high_water(
        db, chat_id=int(chat_id), user_id=int(user_id))
    legacy_exact = bool(sequence <= 0 and effect_key
                        and (obligation_id or logical_run_key))
    return ModerationFence(
        chat_id=int(chat_id), user_id=int(user_id),
        resource_seq=sequence, observed_target_seq=high_water,
        effect_key=effect_key, include_owner=True,
        obligation_id=obligation_id, logical_run_key=logical_run_key,
        legacy_exact=legacy_exact)


async def with_durable_term(db, state, *, chat_id: int, user_id: int,
                            capability: str, fence: "ModerationFence",
                            now: float | int | None = None):
    """Fold an active durable obligation into the observed native state.

    Telegram only holds one platform window, so its ``until_date`` can be much
    earlier than the logical end of a purchased 400-day term.  The directive or
    applied journal row is the durable fact for the remaining obligation;
    accumulation must extend the *logical* end, otherwise the extension would
    cancel the chain and silently discard the remaining paid time.

    A voluntary exit removes the native restriction fields while the approved
    obligation remains valid.  That membership lifecycle event must never be
    mistaken for an external replacement/unban: absence keeps the durable term
    folded into the state for later extension/reverse logic.  Only a present
    participant whose active restriction disappeared is an observed external
    replacement and may retire the stale shop operation.
    """
    from dataclasses import replace as _replace
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    if db is None or state is None:
        return state
    if capability not in ("mute", "ban", CAP_MEDIA_RESTRICT):
        return state
    if not isinstance(fence, ModerationFence) \
            or fence.chat_id != int(chat_id) \
            or fence.user_id != int(user_id):
        # Mandatory concrete ownership: without it no mutation and no stale
        # folding is allowed.
        return state
    moment = int(now if now is not None else time.time())
    origin = await latest_resource_effect(
        db, resource_key=interaction.resource_key(chat_id, user_id, capability),
        effect_kind=capability)
    current_key = str((origin or {}).get("effect_key") or "")
    current_seq = int((origin or {}).get("resource_seq") or 0)
    if (fence.effect_key or fence.resource_seq) and (
            current_key != fence.effect_key
            or current_seq != fence.resource_seq):
        # A newer operation replaced the owner observed before the native read;
        # the observation is stale and must neither retire nor fold it.
        return state
    absent = (not bool(getattr(state, "member", False))
              and not bool(getattr(state, "banned", False))
              and not bool(getattr(state, "muted", False))
              and not bool(getattr(state, "restricted", False)))
    matches = effect_matches_state(
        origin, state, capability=capability, now=moment)
    if not matches and not absent and origin is not None:
        origin_active = (
            origin.get("expected_until") is None
            or int(origin["expected_until"]) > moment)
        if origin_active:
            if fence.mutations_allowed \
                    and (not fence.bounded
                         or not await _target_has_newer_than(db, fence)):
                # An early disappearance/replacement while the target is still
                # a present/banned participant is an actual external state
                # change.  Retire only the observed operation (and older
                # sequenced state); a legacy owner is retired by exact
                # identity, never by an unbounded resource-wide mutation.
                from services import obligation_model as obligations
                await _reconcile_moderation_resource(
                    db, chat_id=chat_id, user_id=user_id,
                    capability=capability,
                    target_state=obligations.EFFECT_SUPERSEDED,
                    reason="observed_external_replacement", now=moment,
                    fence=fence)
            return state
        # The native window simply elapsed: the durable chain (renewal or
        # guard) is still the active obligation and must remain foldable.
    try:
        from services import action_grants as grants
        rows = await directives.list_directives(
            db, scope_key=grants.scope_key_for(int(chat_id)),
            states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001 — no proof = keep the native state
        return state
    logical_end = 0
    indefinite = False
    media_fields: list[str] = []
    for directive in rows or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        if str(targets.get("kind") or "") == "moderation_admin_restore":
            # An admin-rights restoration duty is not a restriction obligation
            # and must not fold a media scope into the observed state.
            continue
        if str(targets.get("capability") or "") != str(capability):
            continue
        if _int_or_none(targets.get("target_user_id")) != int(user_id):
            continue
        directive_indefinite = bool(getattr(directive, "indefinite", False))
        end = _int_or_none(getattr(directive, "expires_at", None))
        if end is None:
            end = _int_or_none(targets.get("logical_end"))
        if not directive_indefinite and (end is None or int(end) <= moment):
            continue
        if capability == CAP_MEDIA_RESTRICT:
            for name in _media_fields_from_mapping(targets):
                if name not in media_fields:
                    media_fields.append(name)
        if directive_indefinite:
            indefinite = True
        if end is not None and int(end) > logical_end:
            logical_end = int(end)
    # The applied journal row itself carries the logical end/indefinite fact
    # even for a legacy obligation whose durable directive was not created by
    # this release.  Only an applied row is a valid obligation baseline.
    if origin is not None and str(origin.get("state") or "") == "applied":
        desired = _effect_desired(origin)
        origin_indefinite = bool(desired.get("indefinite"))
        origin_end = _int_or_none(desired.get("logical_end"))
        if origin_end is None:
            origin_end = _int_or_none(origin.get("expected_until"))
        if origin_indefinite:
            indefinite = True
        elif origin_end is not None and int(origin_end) > logical_end:
            logical_end = int(origin_end)
        if capability == CAP_MEDIA_RESTRICT:
            for name in _media_fields_from_mapping(desired):
                if name not in media_fields:
                    media_fields.append(name)
    if capability == CAP_MEDIA_RESTRICT:
        scope = tuple(name for name in interaction.MEDIA_SEND_PERMISSION_FIELDS
                      if name in set(media_fields)) \
            or tuple(interaction.MEDIA_SEND_PERMISSION_FIELDS)
    else:
        scope = ()
    if indefinite:
        if capability == "mute":
            return _replace(state, muted=True, mute_until=None,
                            mute_indefinite=True)
        if capability == CAP_MEDIA_RESTRICT:
            permissions = dict(state.send_permissions)
            for name in scope:
                permissions[name] = False
            return _replace(
                state, restricted=True, restriction_until=None,
                restriction_indefinite=True, send_permissions=permissions)
        return _replace(state, banned=True, ban_until=None,
                        ban_indefinite=True)
    if logical_end <= moment:
        return state
    if capability == "mute":
        current = state.mute_until or 0
        return _replace(state, muted=True,
                        mute_until=max(int(current), logical_end))
    if capability == CAP_MEDIA_RESTRICT:
        current = state.restriction_until or 0
        permissions = dict(state.send_permissions)
        for name in scope:
            permissions[name] = False
        return _replace(
            state, restricted=True,
            restriction_until=max(int(current), int(logical_end)),
            restriction_indefinite=False, send_permissions=permissions)
    current = state.ban_until or 0
    return _replace(state, banned=True,
                    ban_until=max(int(current), logical_end))

async def reverse_has_shop_origin(db, *, chat_id: int, user_id: int,
                                  capability: str, state=None,
                                  now: float | int | None = None) -> bool:
    """Whether this shop owns the restriction a reverse purchase lifts.

    A deferred obligation that has not reached Telegram yet has no applied
    effect journal row, but it is still an authorized shop obligation and an
    authorized reverse must be able to cancel it.
    """
    from services import moderation_interaction as interaction
    lifted = interaction.REVERSE_ACTIONS.get(str(capability))
    if not lifted:
        return False
    row = await latest_resource_effect(
        db, resource_key=interaction.resource_key(
            int(chat_id), int(user_id), lifted), effect_kind=lifted)
    if effect_matches_state(
            row, state, capability=lifted,
            now=int(now if now is not None else time.time())):
        return True
    if db is None:
        return False
    try:
        from services import action_grants as grants
        from services import managed_directives as directives
        rows = await directives.list_directives(
            db, scope_key=grants.scope_key_for(int(chat_id)),
            states=(directives.STATE_ACTIVE,), limit=None)
    except Exception:      # noqa: BLE001 — no proof = refuse
        return False
    for directive in rows or ():
        targets = (directive.targets
                   if isinstance(directive.targets, Mapping) else {})
        kind = str(targets.get("kind") or "")
        if kind not in ("moderation_deferred", "moderation_indefinite",
                        "moderation_renewal", "moderation_periodic"):
            continue
        if str(targets.get("capability") or "") != str(lifted):
            continue
        if _int_or_none(targets.get("target_user_id")) != int(user_id):
            continue
        return True
    return False


@dataclass(frozen=True)
class ModerationAssessment:
    """One server assessment reused by preview, confirmation and execution."""

    decision: Any = None
    state: Any = None
    reason: str = ""
    capability: str = ""
    applicable: bool = False
    no_action_reason: str = ""
    baseline: Mapping[str, Any] | None = None


def _restriction_baseline(state, fence) -> dict[str, Any] | None:
    if state is None:
        return None
    return {
        "restriction_expected_until": (
            int(state.mute_until)
            if getattr(state, "mute_until", None) is not None else 0),
        "restriction_expected_indefinite": bool(
            getattr(state, "mute_indefinite", False)),
        "restriction_expected_revision": int(
            getattr(fence, "resource_seq", 0) or 0),
        "restriction_expected_effect_key": str(
            getattr(fence, "effect_key", "") or ""),
    }


def _baseline_matches_intent(intent: Mapping[str, Any], state, fence) -> bool:
    if state is None:
        return False
    keys = ("restriction_expected_until", "restriction_expected_indefinite",
            "restriction_expected_revision",
            "restriction_expected_effect_key")
    if not any(key in intent for key in keys):
        # Legacy/frozen rows without a baseline: only the live active-state
        # classification applies; never invent a newer restriction removal.
        return True
    expected_until = _int_or_none(intent.get("restriction_expected_until"))
    if expected_until is not None:
        actual_until = _int_or_none(getattr(state, "mute_until", None)) or 0
        if int(actual_until) != int(expected_until):
            return False
    if "restriction_expected_indefinite" in intent:
        if bool(getattr(state, "mute_indefinite", False)) != bool(
                intent.get("restriction_expected_indefinite")):
            return False
    if "restriction_expected_revision" in intent:
        expected_rev = _int_or_none(
            intent.get("restriction_expected_revision"))
        if expected_rev is not None:
            if int(getattr(fence, "resource_seq", 0) or 0) != int(expected_rev):
                return False
    if "restriction_expected_effect_key" in intent:
        expected_key = str(
            intent.get("restriction_expected_effect_key") or "")
        if expected_key or getattr(fence, "effect_key", ""):
            if str(getattr(fence, "effect_key", "") or "") != expected_key:
                return False
    return True


async def _deletion_coord_conn(db):
    conn = _conn_of(db)
    if conn is None:
        return None, None
    try:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS shop_message_deletions ("
            "chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, "
            "state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL "
            "DEFAULT 0, retry_after_at INTEGER NOT NULL DEFAULT 0, reason TEXT "
            "NOT NULL DEFAULT '', result_json TEXT NOT NULL DEFAULT '{}', "
            "updated_at INTEGER NOT NULL, PRIMARY KEY (chat_id, message_id))")
    except Exception:
        pass
    return conn, getattr(db, "write_transaction", None)


async def coordinated_message_deletion(db, chat_id: int, message_id: int
                                       ) -> dict | None:
    if db is None or message_id is None:
        return None
    conn = _conn_of(db)
    if conn is None:
        return None
    try:
        cursor = await conn.execute(
            "SELECT state, retry_after_at, reason, result_json FROM "
            "shop_message_deletions WHERE chat_id=? AND message_id=?",
            (int(chat_id), int(message_id)))
        row = await cursor.fetchone()
    except Exception:
        return None
    if row is None:
        return None
    return {
        "state": str(_row_value(row, 0) or ""),
        "retry_after_at": _positive_int(_row_value(row, 1)) or 0,
        "reason": str(_row_value(row, 2) or ""),
        "result": _row_value(row, 3) or "{}",
    }


def _row_value(row, index):
    try:
        return row[index]
    except Exception:
        try:
            return row[0 if index == 0 else index]
        except Exception:
            return None


async def coordinated_claim_deletion(db, *, chat_id: int, message_id: int,
                                     now: int) -> tuple[bool, str, str]:
    """Claim the single physical deletion for ``(chat_id, message_id)``.

    Returns ``(claimed, state, reason)``; rule and one-off moderation paths use
    one row so they cannot race each other into two Telegram calls.
    """
    conn, writer = await _deletion_coord_conn(db)
    if conn is None:
        return True, "", ""

    async def op(c):
        await c.execute(
            "INSERT OR IGNORE INTO shop_message_deletions (chat_id, "
            "message_id, state, attempts, retry_after_at, reason, "
            "result_json, updated_at) VALUES (?,?,'pending',0,0,'','{}',?)",
            (int(chat_id), int(message_id), int(now)))
        cursor = await c.execute(
            "SELECT state, retry_after_at FROM shop_message_deletions "
            "WHERE chat_id=? AND message_id=?",
            (int(chat_id), int(message_id)))
        row = await cursor.fetchone()
        state = str(_row_value(row, 0) or "") if row is not None else ""
        retry_at = _positive_int(_row_value(row, 1)) or 0
        if state in ("applied", "absent"):
            return False, state, "already_settled"
        if state in ("unknown", "in_flight"):
            return False, "unknown", "outcome_unknown"
        if retry_at and int(retry_at) > int(now):
            return False, state, "retry_after"
        upd = await c.execute(
            "UPDATE shop_message_deletions SET state='in_flight', "
            "attempts=attempts+1, updated_at=? WHERE chat_id=? AND "
            "message_id=? AND state=?",
            (int(now), int(chat_id), int(message_id), state))
        if int(upd.rowcount or 0) != 1:
            return False, state, "busy"
        return True, "in_flight", ""

    if callable(writer):
        return await writer(op, op_name="coordinated_delete_claim")
    try:
        result = await op(conn)
        if hasattr(conn, "commit"):
            await conn.commit()
        return result
    except Exception:
        return True, "", ""


async def coordinated_settle_deletion(db, *, chat_id: int, message_id: int,
                                      state: str, reason: str = "",
                                      retry_after_at: int = 0, now: int = 0,
                                      result: Mapping | None = None) -> None:
    conn, writer = await _deletion_coord_conn(db)
    if conn is None:
        return

    async def op(c):
        await c.execute(
            "INSERT INTO shop_message_deletions (chat_id, message_id, state, "
            "attempts, retry_after_at, reason, result_json, updated_at) "
            "VALUES (?,?,?,0,?,?,?,?) ON CONFLICT(chat_id, message_id) DO "
            "UPDATE SET state=excluded.state, retry_after_at=excluded."
            "retry_after_at, reason=excluded.reason, result_json=excluded."
            "result_json, updated_at=excluded.updated_at",
            (int(chat_id), int(message_id), str(state)[:32],
             int(retry_after_at or 0), str(reason)[:200],
             json.dumps(dict(result or {}), sort_keys=True), int(now)))

    if callable(writer):
        await writer(op, op_name="coordinated_delete_settle")
        return
    try:
        await op(conn)
        if hasattr(conn, "commit"):
            await conn.commit()
    except Exception:
        logger.warning("[shop-moderation] coordinated delete settle failed",
                       exc_info=True)


async def assess_intent_detailed(bot, db, *, chat_id: int,
                                 intent: Mapping[str, Any],
                                 now: float | int | None = None
                                 ) -> ModerationAssessment:
    """Assess applicability/current facts once for preview/confirm/execute.

    Reads the canonical state before any tariff, duration, vote or order
    decision.  ``no_action_reason`` is an intake-level result for a reverse
    request whose restriction is not active (e.g. ``no_active_mute``); an
    unreadable state stays a retryable error, never "no restriction".
    """
    from services import moderation_interaction as interaction
    capability = canonical_checkout_action(str(intent.get("capability") or ""))
    user_id = _positive_int(intent.get("target_user_id"))
    message_id = _positive_int(intent.get("message_id"))
    fold_capability = interaction.REVERSE_ACTIONS.get(capability, capability)
    fence = await observe_moderation_resource(
        db, chat_id=int(chat_id), user_id=int(user_id or 0),
        capability=fold_capability)
    state = await read_moderation_state(
        bot, chat_id=int(chat_id), user_id=user_id, message_id=message_id,
        db=db, now=now)
    if state is None:
        return ModerationAssessment(
            decision=None, state=None, reason="membership_unverified",
            capability=capability, applicable=False)
    state = await with_durable_term(
        db, state, chat_id=int(chat_id), user_id=int(user_id or 0),
        capability=fold_capability, fence=fence, now=now)
    if capability == CAP_DELETE_MESSAGE and message_id is not None:
        moment = int(now if now is not None else time.time())
        coord = await coordinated_message_deletion(
            db, int(chat_id), int(message_id))
        if coord is not None:
            from services import moderation_interaction as interaction
            cstate = str(coord.get("state") or "")
            blocked_reason = ""
            no_action = None
            if cstate in ("applied", "absent"):
                blocked_reason = interaction.REASON_MESSAGE_ALREADY_DELETED
                no_action = "message_already_deleted"
            elif cstate in ("unknown", "in_flight"):
                blocked_reason = "message_outcome_unknown"
            elif cstate == "too_old":
                blocked_reason = "message_too_old"
            elif cstate == "invalid":
                blocked_reason = "message_invalid"
            if blocked_reason:
                decision = interaction.InteractionDecision(
                    interaction.OUTCOME_INVALID_REPEAT, capability,
                    reason=blocked_reason, reapply=False)
                return ModerationAssessment(
                    decision=decision, state=state,
                    reason=(no_action or blocked_reason),
                    capability=capability, applicable=False,
                    no_action_reason=no_action)
        message_date = _positive_int(intent.get("message_date"))
        if message_date is not None and moment - int(message_date) >= (
                48 * 3600):
            from services import moderation_interaction as interaction
            decision = interaction.InteractionDecision(
                interaction.OUTCOME_INVALID_REPEAT, capability,
                reason="message_too_old", reapply=False)
            return ModerationAssessment(
                decision=decision, state=state, reason="message_too_old",
                capability=capability, applicable=False)
        target_thread = _positive_int(intent.get("message_thread_id"))
        request_thread = _positive_int(intent.get("thread_id"))
        if target_thread is not None and request_thread is not None \
                and int(target_thread) != int(request_thread):
            from services import moderation_interaction as interaction
            decision = interaction.InteractionDecision(
                interaction.OUTCOME_INVALID_REPEAT, capability,
                reason="thread_mismatch", reapply=False)
            return ModerationAssessment(
                decision=decision, state=state, reason="thread_mismatch",
                capability=capability, applicable=False)
    # An unknown permission field on a restricted member cannot be treated as
    # an absent mute (Telegram exposes per-type rights).
    if capability == CAP_UNMUTE and bool(getattr(state, "restricted", False)) \
            and bool(getattr(state, "member", False)):
        perms = permissions_mapping(
            getattr(state, "send_permissions", None))
        if "can_send_messages" not in perms:
            return ModerationAssessment(
                decision=None, state=state, reason="permissions_unverified",
                capability=capability, applicable=False)
    allow_absent = False
    if capability in interaction.REVERSE_ACTIONS and user_id is not None:
        try:
            from services import moderation_deferred
            allow_absent = await moderation_deferred.active_obligation_exists(
                db, chat_id=int(chat_id), user_id=int(user_id),
                capability=fold_capability)
        except Exception:      # noqa: BLE001 — no proof = not allowed
            allow_absent = False
    decision = classify_intent(state, intent, chat_id=int(chat_id),
                               user_id=user_id, now=now,
                               allow_absent=allow_absent)
    if capability == CAP_UNMUTE:
        active_mute = bool(state.muted) and (
            bool(state.mute_indefinite)
            or int(state.mute_until or 0) > int(
                now if now is not None else time.time()))
        if not active_mute:
            return ModerationAssessment(
                decision=decision, state=state, reason="",
                capability=capability, applicable=False,
                no_action_reason="no_active_mute",
                baseline=_restriction_baseline(state, fence))
        # A later replacement (different version/term/resource) must never be
        # lifted on the authority of the old request.
        if not _baseline_matches_intent(intent, state, fence):
            return ModerationAssessment(
                decision=decision, state=state, reason="restriction_changed",
                capability=capability, applicable=False)
        # Active text mute: provenance/ownership is checked exactly as before.
        if not await reverse_has_shop_origin(
                db, chat_id=int(chat_id), user_id=int(user_id),
                capability=capability, state=state, now=now):
            return ModerationAssessment(
                decision=decision, state=state,
                reason=REASON_PROTECTED_RESTRICTION,
                capability=capability, applicable=False)
        if not decision.ok:
            return ModerationAssessment(
                decision=decision, state=state,
                reason=(decision.reason or decision.outcome),
                capability=capability, applicable=False)
        return ModerationAssessment(
            decision=decision, state=state, reason="",
            capability=capability, applicable=True,
            baseline=_restriction_baseline(state, fence))
    if not decision.ok:
        return ModerationAssessment(
            decision=decision, state=state,
            reason=(decision.reason or decision.outcome),
            capability=capability, applicable=False)
    if capability in interaction.REVERSE_ACTIONS and user_id is not None:
        if not await reverse_has_shop_origin(
                db, chat_id=int(chat_id), user_id=int(user_id),
                capability=capability, state=state, now=now):
            return ModerationAssessment(
                decision=decision, state=state,
                reason=REASON_PROTECTED_RESTRICTION,
                capability=capability, applicable=False)
    baseline = None
    if capability == CAP_UNMUTE:
        baseline = _restriction_baseline(state, fence)
    return ModerationAssessment(
        decision=decision, state=state, reason="", capability=capability,
        applicable=True, baseline=baseline)


async def assess_intent(bot, db, *, chat_id: int, intent: Mapping[str, Any],
                        now: float | int | None = None,
                        ) -> tuple["interaction.InteractionDecision | None",
                                   "interaction.ModerationState | None", str]:
    """Backward-compatible tuple wrapper around the detailed assessment."""
    assessment = await assess_intent_detailed(
        bot, db, chat_id=chat_id, intent=intent, now=now)
    reason = assessment.reason
    if not reason and assessment.decision is not None \
            and not assessment.decision.ok:
        reason = (assessment.decision.reason
                  or assessment.decision.outcome)
    if not reason and assessment.no_action_reason:
        reason = assessment.no_action_reason
    return assessment.decision, assessment.state, reason


async def _bot_user_id(bot) -> int | None:
    value = getattr(bot, "id", None)
    if value is None:
        me = getattr(bot, "me", None)
        value = getattr(me, "id", None)
    if value is None:
        get_me = getattr(bot, "get_me", None)
        if callable(get_me):
            try:
                me = await get_me()
                value = getattr(me, "id", None)
            except Exception:      # noqa: BLE001 — неизвестный бот = None
                value = None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


async def _participant_count(bot, chat_id: int) -> int | None:
    getter = getattr(bot, "get_chat_member_count", None)
    if not callable(getter):
        return None
    try:
        value = await getter(chat_id=int(chat_id))
        number = int(value)
    except Exception:      # noqa: BLE001 — нет данных = None (не угадываем)
        logger.warning("[shop-moderation] member count unavailable | chat=%s",
                       chat_id, exc_info=True)
        return None
    return number if number >= 0 else None


async def chat_population(bot, *, chat_id: int
                          ) -> tuple[int | None, int | None]:
    """(participant_count, eligible_voters) из одного getChatMemberCount.

    ``participant_count`` включает этого бота; ``eligible_voters`` — уже без
    него (каноническая формула ``count_eligible_voters``). ``None`` — Telegram
    не дал достоверного числа; вызывающий код не подменяет его догадкой.
    """
    total = await _participant_count(bot, chat_id=int(chat_id))
    if total is None:
        return None, None
    bot_id = await _bot_user_id(bot)
    if bot_id is None:
        # Бот не идентифицирован: не вычитаем «на глаз», оставляем верхнюю
        # оценку — она не ослабляет кворум.
        return total, total
    return total, max(0, int(total) - 1)


async def count_eligible_voters(bot, *, chat_id: int) -> int | None:
    """Фактическое число избирателей: участники без этого бота.

    ``None`` — Telegram не дал достоверного числа; вызывающий код обязан
    сохранить настроенный кворум, а не понижать его произвольно.
    """
    _, eligible = await chat_population(bot, chat_id=int(chat_id))
    return eligible


async def fetch_chat_owner(bot, *, chat_id: int) -> tuple[int | None, str]:
    """Фактический владелец группы из Telegram (status=creator)."""
    getter = getattr(bot, "get_chat_administrators", None)
    if not callable(getter):
        return None, ""
    try:
        members = await getter(chat_id=int(chat_id))
    except Exception:      # noqa: BLE001 — права/транспорт недоступны
        logger.warning("[shop-moderation] chat administrators unavailable | "
                       "chat=%s", chat_id, exc_info=True)
        return None, ""
    for member in members or ():
        if _status_value(member) != "creator":
            continue
        user = getattr(member, "user", None)
        try:
            user_id = int(getattr(user, "id", 0) or 0)
        except (TypeError, ValueError):
            user_id = 0
        if user_id:
            return user_id, str(getattr(user, "username", "") or "")
    return None, ""


@dataclass(frozen=True)
class ChatDecisionFacts:
    """Фактические данные для выбора способа решения.

    ``participant_count`` включает этого бота; ``eligible_voters`` — уже без
    него. Любое поле может быть ``None``: отсутствие данных не является
    разрешением и не понижает кворум само по себе.
    """

    participant_count: int | None = None
    eligible_voters: int | None = None
    owner_user_id: int | None = None
    owner_username: str = ""
    initiator_user_id: int | None = None

    @property
    def initiator_is_owner(self) -> bool:
        return (self.owner_user_id is not None
                and self.initiator_user_id is not None
                and int(self.owner_user_id) == int(self.initiator_user_id))

    @property
    def owner_known(self) -> bool:
        return self.owner_user_id is not None


async def inspect_chat_decision(bot, *, chat_id: int,
                                initiator_user_id: int | None = None
                                ) -> ChatDecisionFacts:
    """Собрать фактическое число участников и владельца группы.

    Это чтение, а не решение: способ принятия выбирает lifecycle по
    настройкам. Ошибки Telegram не превращаются в «маленькая группа».
    """
    total = await _participant_count(bot, chat_id=int(chat_id))
    bot_id = await _bot_user_id(bot)
    eligible = (None if total is None
                else max(0, int(total) - 1) if bot_id is not None else total)
    owner_id, owner_username = await fetch_chat_owner(bot,
                                                      chat_id=int(chat_id))
    return ChatDecisionFacts(
        participant_count=total, eligible_voters=eligible,
        owner_user_id=owner_id, owner_username=owner_username,
        initiator_user_id=(int(initiator_user_id)
                           if initiator_user_id is not None else None))


def capability_needs(capability: str) -> tuple[bool, bool]:
    """(нужен restrict, нужно delete) для проверки прав бота."""
    if capability in (CAP_MUTE, CAP_KICK, CAP_BAN, CAP_UNMUTE, CAP_UNBAN,
                      CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW):
        return True, False
    if capability in (CAP_DELETE_MESSAGE, CAP_DELETE_NEW):
        return False, True
    return False, False


# ── execution of one approved capability ───────────────────────────────────
@dataclass(frozen=True)
class ExecutionOutcome:
    ok: bool
    ref: str = ""
    reason: str = ""
    rule_id: str = ""
    #: Durable effect-journal state after this attempt ("" when no authority).
    effect_state: str = ""
    #: Typed Phase-1 compatibility marker (never a second authorization path).
    compat: str = ""
    #: Typed interaction outcome (new/accumulated/cancelled/...); wording stays
    #: with the user-facing layer.
    outcome: str = ""
    #: Frozen sub-interval plan (terms only) for a renewable long logical term.
    plan: Mapping[str, Any] | None = None
    sub_index: int = 0
    next_sub_index: int | None = None
    expected_until: int | None = None
    #: The original administrator rights snapshot when this execution had to
    #: demote the target (empty for ordinary actions).
    admin_rights_snapshot: Mapping[str, bool] | None = None
    #: Provider-mandated retry delay (Telegram 429 Retry-After) for a
    #: definitive pre-effect refusal; the operation remains retryable.
    retry_after: int | None = None


def _mute_permissions():
    """Только отправка сообщений запрещена; остальные права не трогаются."""
    from aiogram import types
    return types.ChatPermissions(
        can_send_messages=False,
        can_send_audios=False,
        can_send_documents=False,
        can_send_photos=False,
        can_send_videos=False,
        can_send_video_notes=False,
        can_send_voice_notes=False,
        can_send_polls=False,
        can_send_other_messages=False,
        can_add_web_page_previews=False,
        can_change_info=False,
        can_invite_users=False,
        can_pin_messages=False,
    )


def _unmute_permissions(preserved: Mapping[str, Any] | None = None,
                        current: Mapping[str, Any] | None = None):
    """Restore exactly the send permissions the shop's mute removed.

    ``preserved`` is the snapshot taken before the shop applied its mute.  It
    is authoritative: an independent admin restriction (for example
    ``can_send_photos=False``) that existed before the mute stays restricted
    after the unmute.  Without a journaled snapshot (a legacy mute) the safe
    fallback lifts ``can_send_messages`` and keeps every other currently
    observed value; it never fabricates broad permissions.

    ``use_independent_chat_permissions=True`` requires every send key to be
    explicit, so the result always includes the complete send set.
    """
    from aiogram import types
    snapshot = permissions_mapping(preserved)
    observed = permissions_mapping(current)
    values: dict[str, bool] = {}
    for name in SEND_PERMISSION_FIELDS:
        if name in snapshot:
            values[name] = bool(snapshot[name])
        elif name == "can_send_messages":
            # Legacy shop mute with no snapshot: the reverse action must still
            # lift the primary message mute.
            values[name] = True
        elif name in observed:
            # Never lift an independent restriction we did not apply.
            values[name] = bool(observed[name])
        else:
            values[name] = False
    return types.ChatPermissions(
        **{name: bool(values.get(name, True))
           for name in SEND_PERMISSION_FIELDS})


def _media_restrict_permissions(preserved: Mapping[str, Any] | None = None,
                                current: Mapping[str, Any] | None = None,
                                restricted_fields: Sequence[str] | None = None):
    """Block only the requested media send fields; preserve everything else.

    Telegram stores one permission set per restricted member, so the current
    non-targeted values are preserved (an independent ``can_send_polls=False``
    or ``can_send_videos=False`` is neither lifted nor broadened).
    ``can_send_messages`` comes from the observed state, never a blanket
    ``True``: applying this during a renewal must not lift a newer mute/ban.
    ``restricted_fields`` is the granular field scope of this restriction; the
    legacy ``None`` means the complete media set.  The ``preserved`` snapshot
    is the pre-restriction state used later by ``media_allow``; it is not the
    source of the restriction itself.
    """
    from aiogram import types
    from services import moderation_interaction as interaction
    observed = permissions_mapping(current)
    snapshot = permissions_mapping(preserved)
    media_fields = set(interaction.MEDIA_SEND_PERMISSION_FIELDS)
    blocked = (set(restricted_fields) & media_fields
               if restricted_fields is not None else media_fields)
    if not blocked:
        blocked = media_fields
    values: dict[str, bool] = {}
    for name in SEND_PERMISSION_FIELDS:
        if name == "can_send_messages":
            if name in observed:
                values[name] = bool(observed[name])
            elif name in snapshot:
                values[name] = bool(snapshot[name])
            else:
                # The executor refuses an unverified text permission before
                # reaching this helper; this default never broadens a mute.
                values[name] = False
        elif name in media_fields:
            if name in blocked:
                values[name] = False
            elif name in observed:
                values[name] = bool(observed[name])
            elif name in snapshot:
                values[name] = bool(snapshot[name])
            else:
                values[name] = True
        elif name in observed:
            values[name] = bool(observed[name])
        elif name in snapshot:
            values[name] = bool(snapshot[name])
        else:
            # Unknown non-media permission is not restricted by this action.
            values[name] = True
    return types.ChatPermissions(
        **{name: bool(values.get(name, True))
           for name in SEND_PERMISSION_FIELDS})


def _media_allow_permissions(preserved: Mapping[str, Any] | None = None,
                             current: Mapping[str, Any] | None = None,
                             restricted_fields: Sequence[str] | None = None):
    """Restore exactly the media fields the shop's restriction removed.

    Only the permission fields recorded as restricted come from the journaled
    pre-restriction snapshot; every other field (including other media kinds
    restricted independently after the shop's action) keeps its currently
    observed value.  A missing snapshot never grants a permission, and a full
    mute/ban is not touched because it is a different action.
    """
    from aiogram import types
    from services import moderation_interaction as interaction
    snapshot = permissions_mapping(preserved)
    observed = permissions_mapping(current)
    media_fields = set(interaction.MEDIA_SEND_PERMISSION_FIELDS)
    restored = (set(restricted_fields) & media_fields
                if restricted_fields is not None else media_fields)
    if not restored:
        restored = media_fields
    values: dict[str, bool] = {}
    for name in SEND_PERMISSION_FIELDS:
        if name in media_fields:
            if name in restored:
                if name in snapshot:
                    values[name] = bool(snapshot[name])
                elif name in observed:
                    # No shop snapshot value: never invent a wider permission,
                    # but keep the value that is already there.
                    values[name] = bool(observed[name])
                else:
                    values[name] = False
            else:
                # Another media kind was not restricted by this shop action:
                # keep its live value and never restore it from the snapshot,
                # otherwise a subset reverse could widen an independent limit.
                values[name] = (bool(observed[name]) if name in observed
                                else False)
        elif name in observed:
            values[name] = bool(observed[name])
        elif name in snapshot:
            values[name] = bool(snapshot[name])
        else:
            values[name] = False
    return types.ChatPermissions(
        **{name: bool(values.get(name, False))
           for name in SEND_PERMISSION_FIELDS})


def _bounded_platform_until(until_ts: int | None,
                            now: float | int | None = None) -> int | None:
    """Bound one Telegram call to the documented ``until_date`` window.

    A logical term may exceed 366 days (the frozen quote/order keeps it), but
    one native restriction call above that window is interpreted by Telegram
    as *permanent*. The durable obligation/terms retain the longer term; this
    per-call bound prevents an accidental permanent restriction.
    """
    if until_ts is None:
        return None
    try:
        value = int(until_ts)
    except (TypeError, ValueError):
        return until_ts
    moment = int(now if now is not None else time.time())
    ceiling = moment + MAX_RESTRICTION_SECONDS
    return min(value, ceiling)


def _conn_of(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


async def _journal_write(db, fn):
    """Run one journal mutation under the canonical writer, commit atomically."""
    if db is None:
        return None
    writer = getattr(db, "write_transaction", None)
    if callable(writer):
        return await writer(fn, op_name="moderation_effect")
    conn = _conn_of(db)
    if conn is None:
        return None
    try:
        result = await fn(conn)
        await conn.commit()
        return result
    except BaseException:
        try:
            await conn.rollback()
        except BaseException:      # pragma: no cover - defensive
            pass
        raise


async def _read_effect(db, effect_key: str) -> dict | None:
    from services import obligation_effects as effects
    conn = _conn_of(db)
    if conn is None:
        return None
    return await effects.get_effect(conn, effect_key)


def execution_resource(chat_id: int, user_id=None, message_id=None) -> str:
    # Ban, mute and their reverses share one conflict unit. Other targets and
    # chats remain independent; no global lock is held across network I/O.
    target = (f"user:{int(user_id)}" if user_id is not None
              else f"message:{int(message_id or 0)}")
    return f"moderation:{int(chat_id)}:{target}:execution"


async def claim_execution(db, *, chat_id: int, user_id=None, message_id=None,
                          operation_key: str, now: int,
                          reclaim_pending: bool = False) -> str | None:
    if _conn_of(db) is None:
        return ""  # legacy embedded caller, no durable store
    from services import obligation_effects as effects
    if not await effects.journal_available(_conn_of(db)):
        return ""  # pre-v62 schema keeps the legacy serialization path
    token = "moderation-claim:" + uuid.uuid4().hex
    resource_key = execution_resource(chat_id, user_id, message_id)

    async def op(conn):
        if reclaim_pending:
            # A reservation left in ``pending`` by a crashed process never
            # crossed the native boundary: ``arm_moderation_resource`` moves
            # it to ``unknown`` immediately before the Telegram call. Reclaim
            # only the SAME logical operation; an armed ``unknown`` row is
            # never stolen on a timer and blocks the insert below.
            await conn.execute(
                "UPDATE obligation_effects SET state='superseded', updated_at=? "
                "WHERE resource_key=? AND effect_kind='moderation_resource' "
                "AND obligation_id=? AND state='pending'",
                (now, resource_key, str(operation_key)))
        return await effects.claim_moderation_resource(
            conn, token=token, resource_key=resource_key,
            operation_key=operation_key, now=now)

    return token if await _journal_write(db, op) else None


async def execution_reservation_states(
        db, *, chat_id: int, user_id=None, message_id=None,
        operation_key: str = "") -> list[str]:
    """Durable reservation states for one target/operation (read-only)."""
    conn = _conn_of(db)
    if conn is None:
        return []
    from services import obligation_effects as effects
    if not await effects.journal_available(conn):
        return []
    resource_key = execution_resource(chat_id, user_id, message_id)
    sql = ("SELECT state FROM obligation_effects "
           "WHERE resource_key=? AND effect_kind='moderation_resource'")
    params: list[Any] = [resource_key]
    if operation_key:
        sql += " AND obligation_id=?"
        params.append(str(operation_key))
    try:
        cursor = await conn.execute(sql, tuple(params))
        rows = await cursor.fetchall()
    except Exception:      # noqa: BLE001 — pre-v62/read failure = unknown
        return ["unknown"]
    states: list[str] = []
    for row in rows:
        try:
            states.append(str(row["state"]))
        except Exception:  # noqa: BLE001
            try:
                states.append(str(row[0]))
            except Exception:  # noqa: BLE001
                continue
    return states


async def release_execution(db, token: str, *, known: bool = False,
                            now: int) -> None:
    if not token:
        return
    conn = _conn_of(db)
    if conn is None:
        return
    from services import obligation_effects as effects
    if not await effects.journal_available(conn):
        return

    async def op(conn):
        # Pending has not crossed the native boundary. Unknown remains held
        # until its actual outcome is proven; elapsed lease time proves nothing.
        await conn.execute(
            "UPDATE obligation_effects SET state='superseded',updated_at=? "
            "WHERE effect_key=? AND effect_kind='moderation_resource' "
            "AND (state='pending' OR (state='unknown' AND ?))",
            (now, token, int(known)))

    await _journal_write(db, op)


_TERMINAL_EFFECT_STATES = (
    "applied", "failed", "superseded", "reverted")


async def finalize_proven_reservations(db, *, now: int,
                                       operation_key: str = "",
                                       chat_id: int | None = None,
                                       user_id=None,
                                       message_id=None) -> int:
    """Release moderation reservations whose operation is proven complete.

    Two forms of evidence feed one SQL finalization:

    * ``operation_key`` - the caller already holds durable proof for exactly
      that operation (a vote durably transitioned to ``executed``);
    * otherwise each held reservation of the target resource (or every held
      reservation when no target is given) is checked against its own effect
      row.  Only ``applied``/``failed``/``superseded``/``reverted`` are proof;
      ``pending``/``unknown``/a missing row stay held.  Elapsed lease time is
      never proof that Telegram did not apply the call, so an uncertain
      reservation is never released blindly.

    Returns the number of reservations actually superseded.
    """
    conn = _conn_of(db)
    if conn is None:
        return 0
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    if not await effects.journal_available(conn):
        return 0
    candidates: list[tuple[str, str]] = []
    if operation_key:
        candidates.append((str(operation_key), ""))
    else:
        sql = ("SELECT effect_key,obligation_id FROM obligation_effects "
               "WHERE effect_kind='moderation_resource' "
               "AND state IN ('pending','unknown')")
        params: tuple = ()
        if chat_id is not None:
            sql += " AND resource_key=?"
            params = (execution_resource(chat_id, user_id, message_id),)
        cursor = await conn.execute(sql, params)
        for row in await cursor.fetchall():
            candidates.append((str(row["obligation_id"] or ""),
                               str(row["effect_key"] or "")))
    finalized = 0
    for owner, token in candidates:
        if not owner and not token:
            continue
        if not operation_key:
            row = await _read_effect(
                db, obligations.effect_key(owner, -1, -1))
            if row is None or str(row.get("state") or "") \
                    not in _TERMINAL_EFFECT_STATES:
                continue

        async def op(conn, owner=owner, token=token):
            if token:
                cursor = await conn.execute(
                    "UPDATE obligation_effects SET state='superseded',"
                    "updated_at=? WHERE effect_key=? "
                    "AND effect_kind='moderation_resource' "
                    "AND state IN ('pending','unknown')", (now, token))
            else:
                cursor = await conn.execute(
                    "UPDATE obligation_effects SET state='superseded',"
                    "updated_at=? WHERE obligation_id=? "
                    "AND effect_kind='moderation_resource' "
                    "AND state IN ('pending','unknown')", (now, owner))
            return int(cursor.rowcount or 0)

        finalized += int(await _journal_write(db, op) or 0)
    return finalized


async def fence_pending_execution(db, operation_key: str, *, now: int) -> None:
    if _conn_of(db) is None:
        return
    conn = _conn_of(db)
    if conn is None:
        return
    from services import obligation_effects as effects
    if not await effects.journal_available(conn):
        return

    async def op(conn):
        await conn.execute(
            "UPDATE obligation_effects SET state='superseded',updated_at=? "
            "WHERE obligation_id=? AND effect_kind='moderation_resource' "
            "AND state='pending'", (now, operation_key))

    await _journal_write(db, op)


async def resolve_own_reservation(db, *, chat_id: int, user_id=None,
                                  message_id=None, operation_key: str,
                                  now: int) -> ExecutionOutcome | None:
    """Answer a retry blocked by its *own* armed reservation, read-only.

    A hard process crash can leave the reservation of this exact operation
    held.  A foreign operation must keep the resource busy, but the same
    logical operation must not be retried blindly.  An armed (``unknown``)
    reservation means the native call may have started, so the journal truth
    is returned without sending and without releasing the reservation.

    A merely ``pending`` reservation never crossed the native boundary and is
    left to the caller's existing fence/recovery path (``None``) instead of
    being guessed here.
    """
    conn = _conn_of(db)
    if conn is None or not operation_key:
        return None
    from services import moderation_interaction as interaction
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    if not await effects.journal_available(conn):
        return None
    cursor = await conn.execute(
        "SELECT state FROM obligation_effects WHERE resource_key=? "
        "AND effect_kind='moderation_resource' AND obligation_id=? "
        "AND state IN ('pending','unknown')",
        (execution_resource(chat_id, user_id, message_id),
         str(operation_key)))
    rows = list(await cursor.fetchall())
    if not rows or any(str(row["state"]) != obligations.EFFECT_UNKNOWN
                       for row in rows):
        return None
    effect_key = obligations.effect_key(operation_key, -1, -1)
    row = await _read_effect(db, effect_key)
    if row is None:
        return None
    state = str(row.get("state") or "")
    decision = interaction.reconcile_effect(
        journal_state=state, consumed=True, has_effect_key=True)
    if decision.action == interaction.RECONCILE_ALREADY_APPLIED:
        return ExecutionOutcome(
            True, ref=str(row.get("provider_receipt") or ""),
            reason="effect_already_applied", effect_state=state,
            outcome=interaction.OUTCOME_ALREADY_APPLIED)
    if decision.action == interaction.RECONCILE_UNKNOWN:
        if state == obligations.EFFECT_PENDING:
            await _settle_effect(db, effect_key, obligations.EFFECT_UNKNOWN,
                                 now=now)
            state = obligations.EFFECT_UNKNOWN
        return ExecutionOutcome(
            False, reason="effect_outcome_unknown", effect_state=state,
            outcome=interaction.OUTCOME_UNKNOWN)
    if decision.action == interaction.RECONCILE_FAILED:
        return ExecutionOutcome(
            False, reason="effect_failed", effect_state=state,
            outcome=interaction.OUTCOME_FAILED)
    if decision.action == interaction.RECONCILE_TERMINAL:
        return ExecutionOutcome(
            False, reason="effect_terminal", effect_state=state,
            outcome=interaction.OUTCOME_INVALID_REPEAT)
    return None


async def reconcile_execution(bot, db, *, operation_key: str, chat_id: int,
                               now: int) -> ExecutionOutcome | None:
    """Prove a lost native response from the stored desired effect.

    A mismatch is ambiguous (an administrator may have intervened), never
    evidence authorizing an automatic retry or refund. Deletes/kicks have no
    read-back proof in Bot API and remain explicitly unresolved.
    """
    from services import obligation_model as obligations
    key = obligations.effect_key(operation_key, -1, -1)
    row = await _read_effect(db, key)
    if not row:
        return None
    desired = json.loads(row.get("desired_json") or "{}")
    capability = str(row.get("effect_kind") or "")
    until = row.get("expected_until")
    if row["state"] in ("pending", "unknown"):
        state = await read_moderation_state(
            bot, chat_id=chat_id, user_id=desired.get("target_user_id"),
            db=db, now=now)
        if state is None:
            return None
        proven = False
        if capability in (CAP_MUTE, CAP_BAN):
            proven = effect_matches_state(
                {**row, "state": "applied"}, state,
                capability=capability, now=now)
        elif capability == CAP_MEDIA_RESTRICT:
            proven = effect_matches_state(
                {**row, "state": "applied"}, state,
                capability=capability, now=now)
        elif capability == CAP_MEDIA_ALLOW:
            baseline = permissions_mapping(
                desired.get("preserved_permissions"))
            fields = _media_fields_from_mapping(desired)
            proven = bool(baseline) and not state.muted \
                and not state.banned and all(
                    name in baseline
                    and state.send_permissions.get(name) == bool(baseline[name])
                    for name in fields)
        elif capability == CAP_UNMUTE:
            baseline = permissions_mapping(desired.get("preserved_permissions"))
            proven = bool(baseline) and not state.banned and all(
                state.send_permissions.get(name) == value
                for name, value in baseline.items())
        elif capability == CAP_UNBAN:
            proven = not state.banned
        elif capability == CAP_KICK:
            stage = str(desired.get("kick_stage") or "")
            if stage == "banned" and state.banned:
                # A ban with a future/foreign term is not our intermediate
                # permanent ban; never lift a newer administrator ban.
                if state.ban_until is not None and int(state.ban_until) > int(now):
                    return None
                try:
                    await bot.unban_chat_member(
                        chat_id=int(chat_id),
                        user_id=int(desired.get("target_user_id")),
                        only_if_banned=True)
                except Exception:
                    return None
                after = await read_moderation_state(
                    bot, chat_id=chat_id,
                    user_id=desired.get("target_user_id"),
                    db=db, now=now)
                proven = bool(after is not None and not after.banned)
            elif stage == "unbanned" or not state.banned:
                proven = not state.banned
        if not proven:
            return None
        await _settle_effect(db, key, obligations.EFFECT_APPLIED,
                             ref=f"reconciled:{capability}:{desired.get('target_user_id')}",
                             until=until, now=now)
        row = await _read_effect(db, key)
    if row["state"] != "applied":
        return None
    await settle_moderation_resource(
        db, chat_id=chat_id, user_id=desired.get("target_user_id"),
        capability=capability, effect_key=key,
        indefinite=bool(desired.get("indefinite")), now=now)
    # Free only the claim belonging to this proven operation, never another
    # executor's reservation. Pending owners are fenced by their token CAS.
    async def release(conn):
        await conn.execute(
            "UPDATE obligation_effects SET state='superseded',updated_at=? "
            "WHERE obligation_id=? AND effect_kind='moderation_resource' "
            "AND state IN ('pending','unknown')", (now, operation_key))
    await _journal_write(db, release)
    return ExecutionOutcome(
        True, ref=str(row.get("provider_receipt") or f"reconciled:{capability}"),
        effect_state="applied", expected_until=until)


async def _directive_owner_sequence(db, directive) -> int:
    """Newest journal settlement sequence of a directive's owning operation.

    ``0`` means a legacy/foreign directive with no journal ownership; such a
    directive predates the current settler and keeps the old cancellation
    behaviour.  The value is read from the immutable journal row; a directive
    is created only after its owning effect was applied, so a newer operation
    always exposes a higher sequence before its continuation exists.
    """
    conn = _conn_of(db)
    if conn is None:
        return 0
    targets = directive.targets if isinstance(directive.targets, Mapping) else {}
    vote_id = str(targets.get("vote_id") or "")
    queries: list[tuple[str, str]] = []
    if vote_id:
        queries.append(("logical_run_key=?",
                        "vote:%s:moderation" % vote_id))
    obligation_id = str(getattr(directive, "obligation_id", "") or "")
    if obligation_id:
        queries.append(("obligation_id=?", obligation_id))
    newest = 0
    for clause, value in queries:
        cursor = await conn.execute(
            "SELECT COALESCE(MAX(resource_seq), 0) FROM obligation_effects "
            "WHERE " + clause, (value,))
        row = await cursor.fetchone()
        try:
            sequence = int(row[0] or 0) if row is not None else 0
        except (TypeError, IndexError):
            sequence = 0
        if sequence > newest:
            newest = sequence
    return newest


def _directive_owned_by_fence(directive, fence: "ModerationFence") -> bool:
    """True when a directive belongs to the exact observed legacy operation."""
    targets = directive.targets if isinstance(directive.targets, Mapping) else {}
    vote_id = str(targets.get("vote_id") or "")
    if vote_id and fence.logical_run_key:
        if "vote:%s:moderation" % vote_id == fence.logical_run_key:
            return True
    obligation = str(getattr(directive, "obligation_id", "") or "")
    return bool(obligation and fence.obligation_id
                and obligation == fence.obligation_id)


async def _newer_target_effect(db, *, effect_key: str, row: Mapping,
                               chat_id: int, user_id: int) -> bool:
    """True when a newer applied/unknown operation owns the same target.

    The journal fences per capability; a newer ``ban`` (or a newer reverse on
    another capability) must still stop an older executor from cancelling its
    obligations.  Legacy rows without ``resource_seq`` keep the old behaviour.
    """
    from services import moderation_interaction as interaction
    seq = int(row.get("resource_seq") or 0)
    conn = _conn_of(db)
    if seq <= 0 or conn is None:
        return False
    prefix = interaction.resource_key(int(chat_id), int(user_id), "")
    cursor = await conn.execute(
        "SELECT 1 FROM obligation_effects "
        "WHERE resource_key LIKE ? AND effect_key<>? "
        "AND state IN ('applied','unknown') "
        "AND COALESCE(resource_seq,0) > ? LIMIT 1",
        (prefix + "%", str(effect_key), seq))
    return await cursor.fetchone() is not None


async def settle_moderation_resource(db, *, chat_id: int, user_id,
                                    capability: str, effect_key: str,
                                    indefinite: bool, now: int) -> None:
    from services import moderation_interaction as interaction
    from services import obligation_model as obligations
    if db is None or user_id is None:
        return
    row = await _read_effect(db, effect_key)
    if row is None or str(row.get("state") or "") != obligations.EFFECT_APPLIED:
        # A stale executor resuming after a newer operation already settled
        # this receipt must not rewrite the newer provenance or its directives.
        return
    if await _newer_target_effect(
            db, effect_key=effect_key, row=row, chat_id=chat_id,
            user_id=int(user_id)):
        # A newer applied/unknown operation owns this target now; the stale
        # executor must not settle older state or cancel its obligations.
        return
    observed = json.loads((row or {}).get("observed_json") or "{}")
    if observed.get("resource_settled"):
        return
    fence = ModerationFence(
        chat_id=int(chat_id), user_id=int(user_id),
        resource_seq=int(row.get("resource_seq") or 0),
        observed_target_seq=int(row.get("resource_seq") or 0),
        effect_key=effect_key, include_owner=False)
    if capability in interaction.FINITE_ACTIONS:
        await _reconcile_moderation_resource(
            db, chat_id=chat_id, user_id=int(user_id), capability=capability,
            target_state=obligations.EFFECT_SUPERSEDED,
            reason=("indefinite_supersedes_finite" if indefinite
                    else "accumulated_into_new_term"), now=now,
            exclude_effect_key=effect_key, include_indefinite=False,
            fence=fence)
    if capability == CAP_BAN:
        await _reconcile_moderation_resource(
            db, chat_id=chat_id, user_id=int(user_id), capability=CAP_MUTE,
            target_state=obligations.EFFECT_SUPERSEDED,
            reason="ban_dominates_mute", now=now,
            exclude_effect_key=effect_key, fence=fence)
        try:
            from services import moderation_deferred
            await moderation_deferred.cancel_deferred_obligations(
                db, chat_id=chat_id, user_id=int(user_id),
                capability=CAP_MUTE, reason="ban_dominates_mute", now=now)
        except Exception:      # noqa: BLE001 — journal outcome stays primary
            logger.warning("[shop-moderation] deferred mute cancel failed",
                           exc_info=True)
    if capability in interaction.REVERSE_ACTIONS:
        lifted = interaction.REVERSE_ACTIONS[capability]
        await _reconcile_moderation_resource(
            db, chat_id=chat_id, user_id=int(user_id),
            capability=lifted,
            target_state=obligations.EFFECT_REVERTED,
            reason="authorized_reverse", now=now, fence=fence)
        try:
            from services import moderation_deferred
            await moderation_deferred.cancel_deferred_obligations(
                db, chat_id=chat_id, user_id=int(user_id),
                capability=lifted, reason="authorized_reverse", now=now)
        except Exception:      # noqa: BLE001 — journal outcome stays primary
            logger.warning("[shop-moderation] deferred reverse cancel failed",
                           exc_info=True)
    async def settled(conn):
        observed["resource_settled"] = True
        await conn.execute(
            "UPDATE obligation_effects SET observed_json=? WHERE effect_key=? AND state='applied'",
            (json.dumps(observed, sort_keys=True), effect_key))
    await _journal_write(db, settled)
    if (capability in interaction.FINITE_ACTIONS
            or capability == CAP_BAN
            or capability in interaction.REVERSE_ACTIONS):
        try:
            from services.shop_vote_lifecycle import (
                resume_deferred_moderation_continuations,
            )
            await resume_deferred_moderation_continuations(db, now=now)
        except Exception:      # noqa: BLE001 — journal outcome stays primary
            logger.warning("[shop-moderation] deferred continuation resume "
                           "failed", exc_info=True)


async def _record_pending(db, *, effect_key: str, authority, intent: Mapping,
                          resource_key: str, expected_until: int | None,
                          now: int) -> None:
    from services import obligation_effects as effects

    async def op(conn):
        await effects.record_pending(
            conn, effect_key=effect_key,
            obligation_id=authority.obligation_id,
            logical_run_key=authority.operation_key,
            effect_kind=str(intent.get("capability") or ""),
            resource_key=resource_key,
            desired={
                "capability": str(intent.get("capability") or ""),
                "target_user_id": intent.get("target_user_id"),
                "message_id": intent.get("message_id"),
                "expected_until": expected_until,
                "plan_hash": str(intent.get("plan_hash") or ""),
                "sub_index": intent.get("sub_index"),
                "preserved_permissions": dict(
                    permissions_mapping(intent.get("preserved_permissions"))),
                "match_media": str(intent.get("match_media") or ""),
                "restricted_fields": [
                    str(name) for name in
                    (intent.get("restricted_fields") or ())],
                "contributions": list(intent.get("contributions") or (effect_key,)),
                "logical_end": intent.get("logical_end"),
                "logical_start": intent.get("logical_start"),
                "indefinite": bool(intent.get("indefinite")),
                "admin_demotion_required": bool(
                    intent.get("admin_demotion_required")),
                "admin_rights_snapshot": {
                    str(key): bool(value)
                    for key, value in (
                        intent.get("admin_rights_snapshot") or {}).items()
                    if isinstance(value, bool)},
            },
            expected_until=expected_until, now=now)
        row = await effects.get_effect(conn, effect_key)
        if row is None and await effects.journal_available(conn):
            raise effects.EffectJournalError(
                "moderation pending marker missing after write")

    await _journal_write(db, op)


async def _record_kick_stage(db, effect_key: str, *, stage: str,
                             now: int) -> None:
    if db is None or not effect_key:
        return
    from services import obligation_effects as effects

    async def op(conn):
        row = await effects.get_effect(conn, effect_key)
        if row is None:
            return
        desired = json.loads(row.get("desired_json") or "{}")
        if not isinstance(desired, dict):
            desired = {}
        desired["kick_stage"] = str(stage)
        desired["kick_stage_at"] = int(now)
        await conn.execute(
            "UPDATE obligation_effects SET desired_json=?, updated_at=? "
            "WHERE effect_key=?",
            (json.dumps(desired, sort_keys=True), int(now), effect_key))
    try:
        await _journal_write(db, op)
    except Exception:
        logger.warning("[shop-moderation] kick stage marker failed | "
                       "effect=%s | stage=%s", effect_key, stage,
                       exc_info=True)


async def _settle_effect(db, effect_key: str, state: str, *,
                         ref: str = "", until: int | None = None,
                         now: int) -> None:
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    if db is None or not effect_key:
        return

    async def op(conn):
        if state == obligations.EFFECT_APPLIED:
            await effects.mark_applied(
                conn, effect_key, observed={"ref": str(ref or ""),
                                            "until": until},
                provider_receipt=str(ref or ""), expected_until=until,
                now=now)
        elif state == obligations.EFFECT_UNKNOWN:
            await effects.mark_unknown(
                conn, effect_key,
                observed={"reason": "telegram_outcome_unknown"},
                reconciled_at=now, now=now)
        elif state == obligations.EFFECT_FAILED:
            await effects.mark_failed(
                conn, effect_key, observed={"reason": "pre_send_failure"},
                now=now)

    await _journal_write(db, op)


def _plan_for_intent(intent: Mapping[str, Any], capability: str, *,
                     until_ts: int | None, now: int):
    """Return the frozen sub-interval plan for a finite logical term."""
    from services import moderation_interaction as interaction
    if capability not in interaction.FINITE_ACTIONS:
        return None
    explicit_start = _positive_int(intent.get("logical_start"))
    explicit_end = _positive_int(intent.get("logical_end"))
    if explicit_start is not None and explicit_end is not None \
            and explicit_end > explicit_start:
        try:
            return interaction.plan_between(explicit_start, explicit_end)
        except ValueError:
            return None
    logical_end = _positive_int(until_ts)
    if logical_end is None:
        return None
    # The state machine computes the accumulated end as
    # ``max(current_until, now) + duration``; the chain must start at the
    # actual execution instant, not at ``logical_end - duration`` (which is
    # the existing remainder and can push the first native window past 366
    # days from now, i.e. Telegram's permanent band).
    logical_start = int(now)
    if logical_end <= logical_start:
        return None
    try:
        return interaction.plan_between(logical_start, int(logical_end))
    except ValueError:
        return None


def _call_end_for(plan, *, until_ts: int | None, sub_index: int, now: int,
                  capability: str) -> tuple[int | None, int, int | None]:
    """(bounded until, used sub index, next sub index) for one native call."""
    from services import moderation_interaction as interaction
    if plan is None or capability not in interaction.FINITE_ACTIONS:
        return (_bounded_platform_until(until_ts, now=now), max(0, sub_index),
                None)
    index = max(0, min(int(sub_index), plan.count - 1))
    # Re-apply the platform ceiling from the actual current time even for a
    # planned interval: an explicit/renewal plan whose start drifted can
    # otherwise hand Telegram a >366d until_date, which it treats as permanent.
    return (_bounded_platform_until(int(plan.sub(index).end), now=now), index,
            index + 1 if plan.has_remaining(index) else None)


def _telegram_retry_after(exc: BaseException) -> int | None:
    """Provider wait for Telegram 429, or None for other failures."""
    raw = getattr(exc, "retry_after", None)
    if raw is None:
        response = getattr(exc, "response", None)
        parameters = getattr(response, "parameters", None)
        raw = getattr(parameters, "retry_after", None)
    if raw is None and (getattr(getattr(exc, "response", None),
                               "status_code", None) == 429):
        raw = 1
    if raw is None:
        return None
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else 1


#: Native failure reasons that cannot be repaired by retrying the same
#: operation; the external request was definitively rejected.  Ambiguous
#: transport outcomes stay ``telegram_failed`` and are reconciled/attention.
PERMANENT_TELEGRAM_FAILURE_REASONS = frozenset({
    "target_not_member", "target_banned", "chat_unavailable",
    "message_already_deleted", "message_not_found", "message_too_old",
    "message_id_invalid", "message_invalid", "message_undeletable",
    "bot_unavailable", "bot_cannot_restrict",
    "bot_cannot_delete", "telegram_rejected",
})


def _normalized_telegram_text(exc: BaseException) -> str:
    message = getattr(exc, "message", None)
    text = str(message if message is not None else exc or "").lower()
    text = (text.replace("_", " ").replace("-", " ")
            .replace("'", "").replace("\u2019", ""))
    return " ".join(text.split())


def _telegram_bad_request_reason(exc: BaseException, capability: str) -> str:
    """Best-effort reason for a definitive Telegram BadRequest.

    The caller treats *every* non-transient ``TelegramBadRequest`` as
    permanent.  These patterns only refine the human/audit reason; an
    unfamiliar permanent rejection falls through to ``telegram_rejected``
    instead of being misclassified as an ambiguous transport failure.
    """
    text = _normalized_telegram_text(exc)
    if re.search(
            r"(chat not found|peer id invalid|chat id is empty|"
            r"migrate to chat id|group chat was upgraded|chat unmigrated|"
            r"chat unavailable)", text):
        return "chat_unavailable"
    if re.search(
            r"(user not found|user is deactivated|user id invalid|"
            r"member not found|user not participant|participant id invalid|"
            r"user not member|\bparticipant\b)", text):
        return "target_not_member"
    if re.search(
            r"(message is too old|message too old|too old to delete)", text):
        return "message_too_old"
    if re.search(r"(message id invalid|message_id_invalid|"
                 r"invalid message id)", text):
        return "message_id_invalid"
    if re.search(r"(message to delete not found|message not found|"
                 r"message does not exist)", text):
        return "message_not_found"
    if re.search(r"(message can ?t be deleted|can ?t delete message|"
                 r"message cannot be deleted)", text):
        return "message_undeletable"
    if re.search(
            r"(not enough rights|chat admin required|not an administrator|"
            r"have no rights|can ?t remove chat owner|can ?t restrict self|"
            r"chat owner|channel owner)", text):
        return ("bot_cannot_delete" if capability == CAP_DELETE_MESSAGE
                else "bot_cannot_restrict")
    return "telegram_rejected"


def classify_telegram_failure(exc: BaseException, capability: str) -> str:
    """Map native Telegram failures to typed permanent/transient reasons.

    Exception classes are the primary boundary: explicit network/server/retry
    classes remain ambiguous/retryable; any definitive ``TelegramBadRequest``
    is permanent (an unfamiliar message becomes ``telegram_rejected`` rather
    than trapping the order in ``effect_unknown`` forever).  Unknown
    non-Telegram exceptions stay ``telegram_failed`` (ambiguous).
    """
    try:
        from aiogram import exceptions as tg
    except Exception:      # pragma: no cover - aiogram is a runtime dependency
        return "telegram_failed"
    if isinstance(exc, (
            getattr(tg, "TelegramRetryAfter", ()),
            getattr(tg, "TelegramNetworkError", ()),
            getattr(tg, "TelegramServerError", ()),
            getattr(tg, "TelegramConflictError", ()))):
        return "telegram_failed"
    if isinstance(exc, getattr(tg, "TelegramUnauthorizedError", ())):
        return "bot_unavailable"
    if isinstance(exc, getattr(tg, "TelegramMigrateToChat", ())):
        return "chat_unavailable"
    if isinstance(exc, getattr(tg, "TelegramForbiddenError", ())):
        return ("bot_cannot_delete" if capability == CAP_DELETE_MESSAGE
                else "bot_cannot_restrict")
    if isinstance(exc, getattr(tg, "TelegramNotFound", ())):
        return "chat_unavailable"
    if isinstance(exc, getattr(tg, "TelegramBadRequest", ())):
        return _telegram_bad_request_reason(exc, capability)
    return "telegram_failed"


#: Capabilities whose successful HTTP response is not accepted as proof; the
#: actual ``getChatMember`` state is read back through the same boundary.
_NATIVE_STATE_CONFIRM_CAPABILITIES = frozenset({
    CAP_BAN, CAP_MUTE, CAP_MEDIA_RESTRICT, CAP_UNBAN, CAP_UNMUTE,
    CAP_MEDIA_ALLOW, CAP_KICK,
})


def _state_confirms_reverse(state, *, capability: str,
                            restricted_fields: list[str] | None = None,
                            preserved: Mapping[str, Any] | None = None) -> bool:
    """True only when Telegram shows the approved lift actually happened."""
    if state is None:
        return False
    capability = str(capability or "")
    if capability == CAP_UNBAN:
        return not bool(state.banned)
    if capability == CAP_KICK:
        # A kick is ban+unban for effect, but its approved observable result is
        # actual absence from the chat.  An HTTP 200 that leaves the target a
        # member/restricted participant did not happen.
        return (not bool(state.banned)
                and not bool(state.member)
                and not bool(state.restricted))
    if capability == CAP_UNMUTE:
        return not bool(state.muted)
    if capability == CAP_MEDIA_ALLOW:
        if not bool(state.restricted):
            return True
        permissions = dict(state.send_permissions or {})
        from services import moderation_interaction as interaction
        fields = [str(name) for name in (restricted_fields or ())
                  if str(name) in interaction.MEDIA_SEND_PERMISSION_FIELDS]
        if not fields:
            fields = list(interaction.MEDIA_SEND_PERMISSION_FIELDS)
        # A reverse restores only the shop's own contribution.  A field the
        # pre-restriction snapshot already had False (for example an
        # independent administrator restriction) must stay False.
        expected = {name: True for name in fields}
        if isinstance(preserved, Mapping):
            for name in fields:
                if preserved.get(name) is False:
                    expected[name] = False
        return all(permissions.get(name) is expected[name]
                   for name in fields)
    return False


async def execute_capability(bot, *, chat_id: int, intent: Mapping[str, Any],
                             until_ts: int | None,
                             authority: Any | None = None, db=None,
                             now: float | int | None = None,
                             consume_authority: bool = True,
                             journal: bool = True,
                             plan: Any | None = None,
                              sub_index: int = 0,
                              resource_key: str = "",
                              schedule_renewal: bool = False,
                              resource_guard: str = "",
                              retryable_occurrence: bool = False,
                              allow_consumed_pending_resume: bool = False,
                              before_send=None,
                              confirm_applied=None) -> ExecutionOutcome:
    """Выполнить ровно утверждённую возможность узким Telegram-вызовом.

    Не расширяет согласованный эффект: мут не становится баном, кик не
    становится ban+revoke, удаление — только конкретный подтверждённый id.

    With an ``AuthorityContext`` the native effect passes the single
    fail-closed ``effect_authority`` boundary and, on the direct (non-directive)
    path, the documented durable order is enforced: ``pending`` journal marker
    -> consume ``action_grant_usages`` -> external Telegram call -> applied/
    failed/unknown.  The existing directive runner already owns the same order
    for a renewal step, so that caller passes ``consume_authority=False`` and
    ``journal=False`` and the runner's journal/gate is the single boundary.
    Without a context (Phase-1 compatibility for the current live caller) the
    previous behaviour is preserved and a typed ``authority_compat_none``
    marker is emitted.
    """
    from services import moderation_interaction as interaction
    from services import obligation_model as obligations
    intent = dict(intent)
    moment = int(now if now is not None else time.time())
    capability = str(intent.get("capability") or "")
    indefinite = bool(intent.get("indefinite"))
    if (not indefinite and until_ts is None
            and intent.get("duration_seconds") in (None, 0)
            and capability in (CAP_MUTE, CAP_BAN)):
        # Production compatibility: a restriction with no until_date is
        # Telegram's real permanent state (mute/ban), not a fabricated date.
        indefinite = True
    user_id = intent.get("target_user_id")
    message_id = intent.get("message_id")
    media_scope_fields: tuple[str, ...] = ()
    if db is not None and _conn_of(db) is not None:
        from services import obligation_effects as effects
        journal_ready = await effects.journal_available(_conn_of(db))
    else:
        journal_ready = False
    claim_key = str(getattr(authority, "operation_key", "") or
                    "direct:" + uuid.uuid4().hex)
    if journal_ready and not resource_guard:
        guard = await claim_execution(
            db, chat_id=chat_id, user_id=user_id, message_id=message_id,
            operation_key=claim_key, now=moment)
        if guard is None:
            # This exact operation may already hold an armed reservation after
            # a crash; answer from its journal instead of blind-retrying or
            # reporting a foreign-operation busy.
            resolved = await resolve_own_reservation(
                db, chat_id=chat_id, user_id=user_id, message_id=message_id,
                operation_key=claim_key, now=moment)
            if resolved is not None:
                return resolved
            return ExecutionOutcome(False, reason="moderation_resource_busy")
        if guard:
            completed = False
            try:
                outcome = await execute_capability(
                    bot, chat_id=chat_id, intent=intent, until_ts=until_ts,
                    authority=authority, db=db, now=now,
                    consume_authority=consume_authority, journal=journal,
                    plan=plan, sub_index=sub_index, resource_key=resource_key,
                    schedule_renewal=schedule_renewal, resource_guard=guard,
                    retryable_occurrence=retryable_occurrence,
                    allow_consumed_pending_resume=(
                        allow_consumed_pending_resume),
                    before_send=before_send,
                    confirm_applied=confirm_applied)
                completed = (outcome.ok
                             or outcome.effect_state == obligations.EFFECT_FAILED
                             or retryable_occurrence)
                return outcome
            finally:
                await release_execution(db, guard, known=completed, now=moment)
        # ``claim_execution`` returned "" because the v62 journal disappeared
        # between the probe and the claim: keep the legacy processed path and
        # never recurse into the guarded branch with the same empty guard.
    if capability in (CAP_MUTE, CAP_UNMUTE) and isinstance(user_id, int) \
            and "preserved_permissions" not in intent:
        observed_state = await read_moderation_state(
            bot, chat_id=int(chat_id), user_id=user_id, db=db, now=moment)
        preserved = await preserved_permissions_for(
            db, chat_id=int(chat_id), user_id=user_id,
            state=observed_state, now=moment) if db else {}
        if not preserved and capability == CAP_MUTE and observed_state:
            preserved = dict(observed_state.send_permissions)
        intent["preserved_permissions"] = preserved
    if capability in (CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW) \
            and isinstance(user_id, int):
        # Always re-read the live state before deciding the exact permission
        # set.  A renewal must not overwrite a newer mute/ban with a broad
        # permission set, even though the original media snapshot is already
        # frozen in the intent.
        observed_state = await read_moderation_state(
            bot, chat_id=int(chat_id), user_id=user_id, db=db, now=moment)
        if capability == CAP_MEDIA_RESTRICT:
            try:
                media_scope_fields = _intent_media_scope_fields(intent)
            except ValueError:
                return ExecutionOutcome(False, reason="intent_invalid")
        elif capability == CAP_MEDIA_ALLOW:
            # The reverse restores only the fields the shop's origin effect
            # actually restricted.  A legacy row without a recorded scope is
            # the old whole-media contract.
            media_scope_fields = tuple(
                interaction.MEDIA_SEND_PERMISSION_FIELDS)
            if db is not None:
                origin = await latest_resource_effect(
                    db, resource_key=interaction.resource_key(
                        int(chat_id), int(user_id), CAP_MEDIA_RESTRICT),
                    effect_kind=CAP_MEDIA_RESTRICT)
                if origin is not None:
                    media_scope_fields = _media_fields_from_mapping(
                        _effect_desired(origin))
        intent["restricted_fields"] = list(media_scope_fields)
        if "preserved_permissions" not in intent:
            preserved = await preserved_permissions_for(
                db, chat_id=int(chat_id), user_id=user_id,
                state=observed_state, now=moment,
                capability=CAP_MEDIA_RESTRICT) if db else {}
            if not preserved and not journal and db is not None:
                # A renewal directive continues an already purchased media
                # term. The native window may have just expired, but the
                # original pre-restriction snapshot is still the authoritative
                # baseline.
                origin = await latest_resource_effect(
                    db, resource_key=interaction.resource_key(
                        int(chat_id), int(user_id), CAP_MEDIA_RESTRICT),
                    effect_kind=CAP_MEDIA_RESTRICT)
                preserved = _effect_snapshot(origin)
            if not preserved and capability == CAP_MEDIA_RESTRICT \
                    and observed_state is not None:
                preserved = dict(observed_state.send_permissions)
            intent["preserved_permissions"] = preserved
    if not resource_key and isinstance(user_id, int) \
            and capability in interaction.FINITE_ACTIONS:
        # The conflict unit is target+capability, not the whole chat/product.
        resource_key = interaction.resource_key(
            int(chat_id), int(user_id), capability)
    if not resource_key and isinstance(user_id, int) \
            and capability in interaction.REVERSE_ACTIONS:
        # A reverse settles the resource of the action it lifts, so its journal
        # row belongs to that action's conflict unit.
        resource_key = interaction.resource_key(
            int(chat_id), int(user_id),
            interaction.REVERSE_ACTIONS[capability])
    if not resource_key and isinstance(message_id, int) \
            and capability == CAP_DELETE_MESSAGE:
        # A concrete message is its own resource: a repeat delete is a
        # no-effect repeat even if the author is the same.
        resource_key = interaction.message_resource_key(
            int(chat_id), int(message_id))
    if indefinite:
        # An indefinite term is one permanent call: no sub-interval plan, no
        # until_date and no fabricated far-future end.
        if capability not in interaction.INDEFINITE_ACTIONS:
            return ExecutionOutcome(
                False, reason=interaction.REASON_INDEFINITE_NOT_AVAILABLE)
        if authority is None or db is None or not journal:
            # A permanent effect requires the approved authority boundary and
            # its durable journal; a finite grant must never authorize it.
            return ExecutionOutcome(
                False,
                reason=interaction.REASON_INDEFINITE_AUTHORITY_REQUIRED)
        authority_target = dict(getattr(authority, "target", {}) or {})
        if not bool(authority_target.get("indefinite")):
            # The server-built authority target must itself carry the frozen
            # indefinite term.  The intent flag alone is not authorization.
            return ExecutionOutcome(
                False,
                reason=interaction.REASON_INDEFINITE_AUTHORITY_REQUIRED)
        plan_obj = None
        call_until = None
        used_index = 0
        next_index = None
        plan_terms = None
        expected_until = None
    else:
        plan_obj = plan if isinstance(plan, interaction.TermPlan) else \
            _plan_for_intent(intent, capability, until_ts=until_ts, now=moment)
        call_until, used_index, next_index = _call_end_for(
            plan_obj, until_ts=until_ts, sub_index=sub_index, now=moment,
            capability=capability)
        plan_terms = plan_obj.terms() if plan_obj is not None else None
        expected_until = (call_until if capability in (
            CAP_MUTE, CAP_BAN, CAP_MEDIA_RESTRICT) else until_ts)
        if capability in interaction.FINITE_ACTIONS and call_until is None:
            frozen_until = _positive_int(until_ts)
            reason = ("term_expired" if frozen_until is not None
                      and frozen_until <= moment
                      else interaction.REASON_INDEFINITE_NOT_AVAILABLE)
            return ExecutionOutcome(False, reason=reason, plan=plan_terms)

    compat = ""
    effect_key = ""
    effect_state = ""
    admin_plan = AdminRemovalPlan()
    ctx = authority
    if ctx is None:
        compat = "authority_compat_none"
        logger.info(
            "[shop-moderation] authority_compat_none | chat=%s | capability=%s "
            "| target=%s", chat_id, capability,
            user_id if isinstance(user_id, int) else "-")
        if (journal and consume_authority
                and capability in ADMIN_DEMOTION_CAPABILITIES
                and isinstance(user_id, int)):
            # A compatibility caller has no durable restoration obligation.
            # Never demote an administrator without that obligation; for an
            # ordinary member this inspection is a no-op.
            admin_guard = await inspect_admin_removal(
                bot, db, chat_id=int(chat_id), user_id=int(user_id),
                capability=capability, authority=None, now=moment)
            if admin_guard.required:
                return ExecutionOutcome(
                    False,
                    reason=(admin_guard.reason
                            or "admin_rights_obligation_unavailable"),
                    compat=compat, plan=plan_terms, sub_index=used_index,
                    expected_until=expected_until)
    else:
        from services import effect_authority as effect_authority
        from services import obligation_effects as effects
        if not isinstance(ctx, effect_authority.AuthorityContext):
            return ExecutionOutcome(
                False, reason=effect_authority.REASON_AUTHORITY_INVALID,
                compat="authority_invalid", plan=plan_terms)
        if db is None:
            return ExecutionOutcome(
                False, reason=effect_authority.REASON_STORE_UNAVAILABLE,
                compat=compat, plan=plan_terms)
        if journal and not journal_ready:
            # No v62 effect journal on this connection.  An authorized external
            # moderation effect cannot be written durably, so fail closed with
            # a typed reason instead of sending without a recoverable marker.
            return ExecutionOutcome(
                False, reason="moderation_journal_unavailable",
                compat=compat, plan=plan_terms)
        effect_key = obligations.effect_key(ctx.operation_key, -1, -1)
        row = await _read_effect(db, effect_key)
        effect_state = str((row or {}).get("state") or "")
        if effect_state:
            # The same pure reconcile classifier used by the tested restart
            # contract is also the production journal decision here; there is
            # no second inline copy to drift.
            reconcile = interaction.reconcile_effect(
                journal_state=effect_state, consumed=False,
                has_effect_key=bool(effect_key))
            if reconcile.action == interaction.RECONCILE_ALREADY_APPLIED:
                return ExecutionOutcome(
                    True, ref=str((row or {}).get("provider_receipt") or ""),
                    reason="effect_already_applied", effect_state=effect_state,
                    outcome=interaction.OUTCOME_ALREADY_APPLIED,
                    plan=plan_terms, sub_index=used_index,
                    next_sub_index=next_index, expected_until=expected_until)
            if reconcile.action == interaction.RECONCILE_UNKNOWN:
                return ExecutionOutcome(
                    False, reason="effect_outcome_unknown",
                    effect_state=effect_state,
                    outcome=interaction.OUTCOME_UNKNOWN, plan=plan_terms,
                    sub_index=used_index, next_sub_index=next_index,
                    expected_until=expected_until)
            if reconcile.action == interaction.RECONCILE_FAILED:
                return ExecutionOutcome(
                    False, reason="effect_failed", effect_state=effect_state,
                    outcome=interaction.OUTCOME_FAILED, plan=plan_terms,
                    sub_index=used_index, expected_until=expected_until)
            if reconcile.action == interaction.RECONCILE_TERMINAL:
                return ExecutionOutcome(
                    False, reason="effect_terminal",
                    effect_state=effect_state, compat=compat,
                    outcome=interaction.OUTCOME_INVALID_REPEAT,
                    plan=plan_terms, sub_index=used_index,
                    expected_until=expected_until)
        # Temporary admin removal is part of the paid effect, but only after
        # the approved authority/journal boundary and before the native call.
        # Its own durable restoration obligation is created first, so a crash
        # can never lose the original rights.
        admin_plan = AdminRemovalPlan()
        if (journal and consume_authority
                and capability in ADMIN_DEMOTION_CAPABILITIES
                and isinstance(user_id, int)):
            admin_plan = await inspect_admin_removal(
                bot, db, chat_id=int(chat_id), user_id=int(user_id),
                capability=capability, authority=ctx, now=moment)
            if admin_plan.required and admin_plan.reason:
                return ExecutionOutcome(
                    False, reason=admin_plan.reason, effect_state=effect_state,
                    compat=compat, plan=plan_terms, sub_index=used_index,
                    expected_until=expected_until)
            if admin_plan.required:
                intent["admin_demotion_required"] = True
                intent["admin_rights_snapshot"] = dict(
                    admin_plan.snapshot or {})
        if journal:
            if capability in interaction.FINITE_ACTIONS:
                previous = await latest_resource_effect(
                    db, resource_key=resource_key, effect_kind=capability)
                observed_state = await read_moderation_state(
                    bot, chat_id=int(chat_id), user_id=user_id, db=db,
                    now=moment)
                lineage = []
                if effect_matches_state(previous, observed_state,
                                        capability=capability, now=moment):
                    desired_previous = _effect_desired(previous)
                    lineage = desired_previous.get("contributions") \
                        or [previous["effect_key"]]
                    if capability == CAP_MEDIA_RESTRICT:
                        previous_fields = _media_fields_from_mapping(
                            desired_previous)
                        requested_fields = tuple(media_scope_fields)
                        union = (set(requested_fields)
                                 | set(previous_fields))
                        media_scope_fields = tuple(
                            name for name in
                            interaction.MEDIA_SEND_PERMISSION_FIELDS
                            if name in union)
                        intent["preserved_permissions"] = (
                            _merge_accumulated_media_snapshot(
                                intent.get("preserved_permissions"),
                                previous_desired=desired_previous,
                                observed_state=observed_state,
                                current_fields=requested_fields))
                intent["contributions"] = list(dict.fromkeys([*lineage, effect_key]))
                intent["logical_end"] = until_ts
                intent["logical_start"] = moment
            if capability in (CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW):
                intent["restricted_fields"] = list(media_scope_fields)
            try:
                await _record_pending(
                    db, effect_key=effect_key, authority=ctx, intent=intent,
                    resource_key=(resource_key or str(
                        intent.get("resource_key") or "")),
                    expected_until=expected_until, now=moment)
            except Exception:
                logger.warning(
                    "[shop-moderation] effect pending marker not durable | "
                    "capability=%s | chat=%s", capability, chat_id,
                    exc_info=True)
                return ExecutionOutcome(
                    False, reason="directive_effect_journal_unavailable",
                    effect_state=effect_state, plan=plan_terms,
                    sub_index=used_index, expected_until=expected_until)
        decision = await (
            effect_authority.consume_effect_authority(
                ctx=ctx, capability=capability, target=ctx.target,
                operation_key=ctx.operation_key, basis=ctx.basis, db=db,
                now=moment)
            if consume_authority else
            effect_authority.require_effect_authority(
                ctx=ctx, capability=capability, target=ctx.target,
                operation_key=ctx.operation_key, basis=ctx.basis, db=db,
                now=moment))
        if not decision.allowed:
            if decision.reason_code == effect_authority.REASON_REPLAYED \
                    and effect_state == obligations.EFFECT_PENDING:
                if allow_consumed_pending_resume:
                    # Recovery proved (via the durable pre-arm reservation)
                    # that this same operation never reached Telegram: its
                    # pending reservation was reclaimed/fenced before this
                    # call and no armed ``unknown`` reservation existed. The
                    # already-consumed usage belongs to this exact operation,
                    # so resuming it once is still at-most-once; a fresh
                    # external effect is sent only after the new guard arms.
                    logger.info(
                        "[shop-moderation] resuming proven pre-send operation "
                        "| capability=%s | chat=%s", capability, chat_id)
                else:
                    # The crash crossed the consumption boundary: the external
                    # call may already have happened. Never repeat it.
                    if journal:
                        try:
                            await _settle_effect(
                                db, effect_key, obligations.EFFECT_UNKNOWN,
                                now=moment)
                        except Exception:
                            logger.warning(
                                "[shop-moderation] effect unknown settle failed "
                                "| capability=%s", capability, exc_info=True)
                    return ExecutionOutcome(
                        False, reason="effect_outcome_unknown",
                        effect_state=obligations.EFFECT_UNKNOWN,
                        outcome=interaction.OUTCOME_UNKNOWN, plan=plan_terms,
                        sub_index=used_index, expected_until=expected_until)
            else:
                return ExecutionOutcome(
                    False,
                    reason=decision.reason_code or "effect_authority_denied",
                    effect_state=effect_state, compat=compat, plan=plan_terms,
                    sub_index=used_index, expected_until=expected_until)

    def _result(ok: bool, ref: str = "", reason: str = "") -> ExecutionOutcome:
        return ExecutionOutcome(
            ok, ref=ref, reason=reason, effect_state=effect_state,
            compat=compat, plan=plan_terms, sub_index=used_index,
            next_sub_index=next_index, expected_until=expected_until,
            admin_rights_snapshot=(
                dict(intent.get("admin_rights_snapshot") or {})
                if admin_plan.required else None))

    async def _pre_send_failure(reason: str) -> ExecutionOutcome:
        """A validation reject is durable ``failed``, never a dangling pending."""
        nonlocal effect_state
        if ctx is not None and journal and effect_key:
            try:
                await _settle_effect(db, effect_key, obligations.EFFECT_FAILED,
                                     now=moment)
                effect_state = obligations.EFFECT_FAILED
            except Exception:
                logger.warning(
                    "[shop-moderation] effect failed settle failed | "
                    "capability=%s", capability, exc_info=True)
        return _result(False, reason=reason)

    if capability in interaction.FINITE_ACTIONS and call_until is not None:
        remaining = int(call_until) - moment
        if remaining <= 0:
            # A renewal that runs after the logical end must not send a past
            # until_date; Telegram would treat it as an invalid/permanent call.
            return await _pre_send_failure("term_expired")
        send_minimum, _, _ = _duration_bounds()
        if remaining < send_minimum:
            # The catalog's sellable minimum (60 s) doubles as the pre-send
            # safety guard: with anything less, quote-to-send latency can push
            # the native until_date below Telegram's 30 s permanent threshold.
            # A frozen legacy term that no longer fits fails closed instead of
            # becoming permanent.
            return await _pre_send_failure("term_too_short")

    # Permission provenance: a mute snapshots what it removes so the reverse
    # restores exactly that contribution, never a blanket "all send = true".
    preserved = permissions_mapping(intent.get("preserved_permissions"))

    if before_send is not None and not await before_send():
        return await _pre_send_failure("moderation_runner_fenced")
    if resource_guard:
        from services import obligation_effects as effects

        async def arm(conn):
            return await effects.arm_moderation_resource(
                conn, resource_guard, now=moment)

        if not await _journal_write(db, arm):
            return await _pre_send_failure("moderation_resource_fenced")

    if admin_plan.required:
        obligation = await ensure_admin_restore_obligation(
            db, authority=ctx, chat_id=int(chat_id), user_id=int(user_id),
            capability=capability, snapshot=admin_plan.snapshot or {},
            now=moment)
        if not obligation.directive_id:
            return await _pre_send_failure(
                obligation.reason or "admin_rights_obligation_unavailable")
        removed, remove_reason = await demote_admin_once(
            bot, chat_id=int(chat_id), user_id=int(user_id),
            snapshot=admin_plan.snapshot or {})
        if not removed:
            return await _pre_send_failure(
                remove_reason or "admin_rights_removal_failed")

    # Fresh applicability check immediately before the external call: an old
    # mute that expired/removed/replaced while the vote was open must not
    # remove a later restriction; a read error must not be treated as absence.
    if (capability in interaction.REVERSE_ACTIONS
            and isinstance(user_id, int)):
        fresh_assessment = await assess_intent_detailed(
            bot, db, chat_id=int(chat_id), intent=intent, now=moment)
        if fresh_assessment.no_action_reason:
            return await _pre_send_failure(fresh_assessment.no_action_reason)
        if fresh_assessment.reason:
            return await _pre_send_failure(fresh_assessment.reason)

    # A reverse lift or a one-shot kick of a participant who is already absent
    # (and carries no native ban/mute/media restriction) is already materially
    # fulfilled: the durable obligation is cancelled by the normal settlement
    # path below and Telegram must not be asked to restrict a non-member.
    # Only an authorized journaled operation may take this path.
    native_satisfied_ref = ""
    if (capability in (*interaction.REVERSE_ACTIONS, CAP_KICK)
            and isinstance(user_id, int) and ctx is not None and journal
            and (capability != CAP_MEDIA_ALLOW or bool(preserved))):
        _pre_state = await read_moderation_state(
            bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
            now=int(moment))
        if (_pre_state is not None and not _pre_state.member
                and not _pre_state.banned and not _pre_state.muted
                and not _pre_state.restricted):
            native_satisfied_ref = f"{capability}-absent:{int(user_id)}"

    deletion_coord_claimed = False
    if capability == CAP_DELETE_MESSAGE and isinstance(message_id, int):
        if intent.get("message_date") is not None:
            msg_date = _positive_int(intent.get("message_date"))
            if msg_date is not None and int(moment) - int(msg_date) >= (
                    48 * 3600):
                return await _pre_send_failure("message_too_old")
        target_thread = _positive_int(intent.get("message_thread_id"))
        request_thread = _positive_int(intent.get("thread_id"))
        if target_thread is not None and request_thread is not None \
                and int(target_thread) != int(request_thread):
            return await _pre_send_failure("thread_mismatch")
        claimed, cstate, creason = await coordinated_claim_deletion(
            db, chat_id=int(chat_id), message_id=int(message_id),
            now=int(moment))
        if not claimed:
            return await _pre_send_failure(
                creason or "message_already_deleted")
        deletion_coord_claimed = True
    try:
        if native_satisfied_ref:
            ref = native_satisfied_ref
        elif indefinite and capability == CAP_MUTE:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            # Bot API: no until_date (or 0) is a permanent restriction.  The
            # same complete send-permission set as the finite mute is used, so
            # unmute can lift exactly these permissions later.
            await bot.restrict_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                permissions=_mute_permissions(),
                use_independent_chat_permissions=True)
            ref = f"mute-permanent:{int(user_id)}"
        elif indefinite and capability == CAP_BAN:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            # UTF: a permanent ban is banChatMember with no until_date.
            await bot.ban_chat_member(chat_id=int(chat_id),
                                      user_id=int(user_id),
                                      revoke_messages=False)
            ref = f"ban-permanent:{int(user_id)}"
        elif capability == CAP_MUTE:
            if not isinstance(user_id, int) or call_until is None:
                return await _pre_send_failure("intent_invalid")
            await bot.restrict_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                permissions=_mute_permissions(), until_date=int(call_until),
                use_independent_chat_permissions=True)
            ref = f"mute:{int(user_id)}:{int(call_until)}"
        elif capability == CAP_UNMUTE:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            current = await _read_member_send_permissions(
                bot, int(chat_id), int(user_id))
            await bot.restrict_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                permissions=_unmute_permissions(preserved=preserved,
                                                current=current),
                use_independent_chat_permissions=True)
            ref = f"unmute:{int(user_id)}"
        elif capability == CAP_MEDIA_RESTRICT:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            if not indefinite and call_until is None:
                return await _pre_send_failure("intent_invalid")
            observed_permissions = dict(
                getattr(observed_state, "send_permissions", {}) or {})
            if observed_state is None or not observed_permissions:
                # Without the live member/chat permission set, applying a
                # full permission snapshot could silently lift an unrelated
                # restriction.
                return await _pre_send_failure("permissions_unverified")
            text_allowed = observed_permissions.get("can_send_messages")
            if text_allowed is None:
                # The text permission must be observed, not inferred: setting
                # it to False would go beyond a media-only restriction.
                return await _pre_send_failure("permissions_unverified")
            if (bool(getattr(observed_state, "muted", False))
                    or bool(getattr(observed_state, "banned", False))
                    or text_allowed is False):
                # A renewal runs after the previous media window, but a newer
                # long mute/ban may own the text permission. Never overwrite
                # that newer restriction with the media action's set.
                return await _pre_send_failure("target_other_restriction")
            current = await _read_member_send_permissions(
                bot, int(chat_id), int(user_id))
            if current.get("can_send_messages") is False:
                return await _pre_send_failure("target_other_restriction")
            permissions = _media_restrict_permissions(
                preserved=preserved, current=observed_permissions,
                restricted_fields=media_scope_fields)
            if indefinite:
                await bot.restrict_chat_member(
                    chat_id=int(chat_id), user_id=int(user_id),
                    permissions=permissions,
                    use_independent_chat_permissions=True)
                ref = f"media-permanent:{int(user_id)}"
            else:
                await bot.restrict_chat_member(
                    chat_id=int(chat_id), user_id=int(user_id),
                    permissions=permissions, until_date=int(call_until),
                    use_independent_chat_permissions=True)
                ref = f"media:{int(user_id)}:{int(call_until)}"
        elif capability == CAP_MEDIA_ALLOW:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            if not preserved:
                # No journaled pre-restriction snapshot: never invent a wider
                # media permission set or lift a foreign restriction.
                return await _pre_send_failure("restriction_provenance_missing")
            current = await _read_member_send_permissions(
                bot, int(chat_id), int(user_id))
            if not current:
                # Restoring media fields without the actual current state could
                # lift an unrelated permission; fail closed before the effect.
                return await _pre_send_failure("permissions_unverified")
            await bot.restrict_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                permissions=_media_allow_permissions(
                    preserved=preserved, current=current,
                    restricted_fields=media_scope_fields),
                use_independent_chat_permissions=True)
            ref = f"media-allow:{int(user_id)}"
        elif capability == CAP_KICK:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            # Одноразовое исключение: ban + немедленный unban. Без revoke и
            # без удаления истории — это не бан.
            await bot.ban_chat_member(chat_id=int(chat_id),
                                      user_id=int(user_id),
                                      revoke_messages=False)
            if journal and effect_key:
                await _record_kick_stage(
                    db, effect_key, stage="banned", now=int(moment))
            await bot.unban_chat_member(chat_id=int(chat_id),
                                        user_id=int(user_id),
                                        only_if_banned=True)
            if journal and effect_key:
                await _record_kick_stage(
                    db, effect_key, stage="unbanned", now=int(moment))
            ref = f"kick:{int(user_id)}"
        elif capability == CAP_BAN:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            await bot.ban_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                revoke_messages=False,
                **({"until_date": int(call_until)} if call_until else {}))
            ref = f"ban:{int(user_id)}:{int(call_until or 0)}"
        elif capability == CAP_UNBAN:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            # Safe unban semantics: only lift an existing ban. Telegram does
            # not return the member to the chat; no such promise is made.
            await bot.unban_chat_member(chat_id=int(chat_id),
                                        user_id=int(user_id),
                                        only_if_banned=True)
            ref = f"unban:{int(user_id)}"
        elif capability == CAP_DELETE_MESSAGE:
            if not isinstance(message_id, int):
                return await _pre_send_failure("intent_invalid")
            await bot.delete_message(chat_id=int(chat_id),
                                     message_id=int(message_id))
            ref = f"delete:{int(message_id)}"
            if deletion_coord_claimed and db is not None:
                await coordinated_settle_deletion(
                    db, chat_id=int(chat_id), message_id=int(message_id),
                    state="applied", reason="deleted", now=int(moment),
                    result={"ref": ref})
        elif capability == CAP_DELETE_NEW:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            ref = f"rule:{int(user_id)}"
        elif capability == CAP_WARN:
            if not isinstance(user_id, int):
                return await _pre_send_failure("intent_invalid")
            ref = f"warn:{int(user_id)}"
        else:
            return await _pre_send_failure("unsupported_capability")
    except Exception as exc:      # noqa: BLE001 — честный типизированный исход
        reason = classify_telegram_failure(exc, capability)
        retry_after = _telegram_retry_after(exc)
        logger.warning("[shop-moderation] capability failed | capability=%s | "
                       "chat=%s | error=%s | reason=%s | retry_after=%s",
                       capability, chat_id, exc.__class__.__name__, reason,
                       retry_after if retry_after is not None else "-")
        reverse_absent_confirmed = False
        if (capability in (*interaction.REVERSE_ACTIONS, CAP_KICK)
                and reason == "target_not_member"
                and isinstance(user_id, int)
                and ctx is not None and journal
                and (capability != CAP_MEDIA_ALLOW or bool(preserved))):
            _post_state = await read_moderation_state(
                bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
                now=int(moment))
            if (_post_state is not None and not _post_state.member
                    and not _post_state.banned and not _post_state.muted
                    and not _post_state.restricted):
                reverse_absent_confirmed = True
                ref = f"{capability}-absent:{int(user_id)}"
        if not reverse_absent_confirmed:
            if retry_after is not None:
                # Explicit Telegram 429 flood-control refusal happened before
                # the effect was applied. Keep the pending effect row (same
                # operation identity) and disarm the armed reservation so
                # recovery can resume it once after the provider delay instead
                # of turning it into a permanent unknown/attention case.
                if ctx is not None and journal and effect_key:
                    async def _disarm(conn):
                        exec_key = execution_resource(
                            chat_id, intent.get("target_user_id"),
                            intent.get("message_id"))
                        op_key = str(getattr(ctx, "operation_key", "") or "")
                        await conn.execute(
                            "UPDATE obligation_effects SET state='superseded',"
                            "updated_at=? WHERE resource_key=? "
                            "AND effect_kind='moderation_resource' "
                            "AND obligation_id=? AND state='unknown'",
                            (moment, exec_key, op_key))
                    try:
                        await _journal_write(db, _disarm)
                    except Exception:
                        logger.warning(
                            "[shop-moderation] retry disarm failed | "
                            "capability=%s", capability, exc_info=True)
                if deletion_coord_claimed and db is not None:
                    await coordinated_settle_deletion(
                        db, chat_id=int(chat_id), message_id=int(message_id),
                        state="retry_after", reason="telegram_retry_after",
                        retry_after_at=int(moment) + int(retry_after),
                        now=int(moment))
                return replace(
                    _result(False, reason="telegram_retry_after"),
                    retry_after=retry_after,
                    effect_state=(obligations.EFFECT_PENDING
                                  if ctx is not None and journal
                                  else effect_state))
            permanent = reason in PERMANENT_TELEGRAM_FAILURE_REASONS
            if ctx is not None and journal and effect_key:
                try:
                    await _settle_effect(
                        db, effect_key,
                        (obligations.EFFECT_FAILED if permanent
                         else obligations.EFFECT_UNKNOWN),
                        now=moment)
                    effect_state = (obligations.EFFECT_FAILED if permanent
                                    else obligations.EFFECT_UNKNOWN)
                except Exception:
                    logger.warning(
                        "[shop-moderation] effect failure settle failed | "
                        "capability=%s", capability, exc_info=True)
            if deletion_coord_claimed and db is not None:
                cstate = "unknown"
                if reason in ("message_not_found", "message_already_deleted"):
                    cstate = "absent"
                elif reason in ("message_id_invalid", "message_invalid"):
                    cstate = "invalid"
                elif reason in ("message_too_old",):
                    cstate = "too_old"
                elif permanent and reason not in ("telegram_failed",):
                    cstate = "failed"
                await coordinated_settle_deletion(
                    db, chat_id=int(chat_id), message_id=int(message_id),
                    state=cstate, reason=reason, now=int(moment))
            return _result(False, reason=reason)
    if confirm_applied is None and isinstance(user_id, int) \
            and capability in _NATIVE_STATE_CONFIRM_CAPABILITIES:
        # Universal boundary: a successful Telegram response alone never
        # proves the approved native state.  Every caller that did not supply
        # its own reader (managed directives, restoration, compatibility
        # paths) still gets the same actual getChatMember verification.
        _confirm_expected_until = expected_until
        _confirm_fields = tuple(
            media_scope_fields or _intent_media_scope_fields(intent))

        async def _confirm_default(*, intent, ref):
            from services import moderation_deferred
            observed = await read_moderation_state(
                bot, chat_id=int(chat_id), user_id=int(user_id), db=db,
                now=int(moment))
            if observed is None:
                return None
            # The executor may narrow the media scope from the live state and
            # the preserved origin snapshot after this closure is created.
            fields = list(intent.get("restricted_fields") or _confirm_fields)
            if capability in (CAP_BAN, CAP_MUTE, CAP_MEDIA_RESTRICT):
                return moderation_deferred._state_confirms(
                    observed, capability=capability,
                    indefinite=bool(indefinite),
                    until_ts=(None if indefinite
                              else _confirm_expected_until),
                    now=int(moment),
                    restricted_fields=fields)
            return _state_confirms_reverse(
                observed, capability=capability,
                restricted_fields=fields,
                preserved=intent.get("preserved_permissions"))

        confirm_applied = _confirm_default
    if confirm_applied is not None and callable(confirm_applied):
        try:
            confirmed = await confirm_applied(intent=intent, ref=ref)
        except Exception:      # noqa: BLE001 — unverified state is not applied
            confirmed = None
        if confirmed is not True:
            # The API returned success but the real Telegram state does not
            # prove the approved effect (for example an absent target whose
            # membership remained ``left``).  Never record this as applied;
            # a proven non-application is a failed pre-effect marker, an
            # unreadable state stays honestly unknown for reconciliation.
            if confirmed is False:
                if ctx is not None and journal and effect_key:
                    await _settle_effect(db, effect_key,
                                         obligations.EFFECT_FAILED, now=moment)
                    effect_state = obligations.EFFECT_FAILED
                return replace(
                    _result(False, reason="target_absent_deferred"),
                    effect_state=(obligations.EFFECT_FAILED
                                  if (ctx is not None and journal and effect_key)
                                  else effect_state))
            if ctx is not None and journal and effect_key:
                await _settle_effect(db, effect_key, obligations.EFFECT_UNKNOWN,
                                     now=moment)
                effect_state = obligations.EFFECT_UNKNOWN
            return replace(
                _result(False, reason="effect_outcome_unknown"),
                effect_state=(obligations.EFFECT_UNKNOWN
                              if (ctx is not None and journal and effect_key)
                              else effect_state),
                outcome=interaction.OUTCOME_UNKNOWN)
    if ctx is not None and journal and effect_key:
        await _settle_effect(db, effect_key, obligations.EFFECT_APPLIED,
                             ref=ref, until=expected_until, now=moment)
        effect_state = obligations.EFFECT_APPLIED
    obligation_reason = ""
    if indefinite and ctx is not None and db is not None:
        obligation_reason = await _ensure_indefinite_obligation(
            db, authority=ctx, intent=intent, now=moment)
    if journal and ctx is not None and db is not None:
        await settle_moderation_resource(
            db, chat_id=int(chat_id), user_id=user_id, capability=capability,
            effect_key=effect_key, indefinite=indefinite, now=moment)
    schedule_reason = ""
    if next_index is not None and schedule_renewal and ctx is not None \
            and db is not None and plan_obj is not None:
        try:
            renewal_authority = ctx
            if capability == CAP_MEDIA_RESTRICT and media_scope_fields:
                renewal_targets = dict(getattr(ctx, "target", {}) or {})
                renewal_targets["restricted_fields"] = list(media_scope_fields)
                renewal_targets["match_media"] = str(
                    intent.get("match_media") or "")
                renewal_authority = replace(
                    ctx, target=renewal_targets)
            scheduled, schedule_reason = await schedule_renewal_directive(
                db, authority=renewal_authority, plan=plan_obj,
                sub_index=next_index, now=moment)
        except Exception:
            scheduled = False
            schedule_reason = "renewal_store_unavailable"
            logger.warning("[shop-moderation] renewal directive raised | "
                           "capability=%s | chat=%s", capability, chat_id,
                           exc_info=True)
        if not scheduled:
            logger.warning(
                "[shop-moderation] renewal directive not scheduled | "
                "capability=%s | chat=%s | sub=%s | reason=%s",
                capability, chat_id, next_index, schedule_reason or "-")
    reason = ""
    if schedule_reason:
        reason = "renewal_schedule_failed"
    elif obligation_reason:
        reason = obligation_reason
    return _result(True, ref=ref, reason=reason)


async def _ensure_indefinite_obligation(db, *, authority, intent: Mapping,
                                        now: int) -> str:
    """Persist the indefinite moderation obligation in the existing store.

    The permanent Telegram call is already applied; this row is the durable
    obligation state (``indefinite=1``, ``expires_at NULL``) that survives a
    restart and is cancelled by an authorized lift/override.  It is an event
    directive with no producer, so the existing runner never loops on it and
    never re-executes the permanent call.
    """
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    from services import obligation_model as obligations
    targets = dict(authority.target or {})
    chat = _int_or_none(targets.get("chat_id"))
    if chat is None:
        scope = str(authority.scope_key or "")
        if scope.startswith("chat:"):
            chat = _int_or_none(scope[len("chat:"):])
    owner = _positive_int(authority.actor_user_id)
    if owner is None:
        owner = _positive_int(targets.get("owner_user_id")) \
            or _positive_int(targets.get("buyer_user_id"))
    capability = str(targets.get("capability")
                     or intent.get("capability") or "")
    target_user_id = _positive_int(targets.get("target_user_id")) \
        or _positive_int(intent.get("target_user_id"))
    if chat is None or owner is None or not capability \
            or target_user_id is None:
        return "indefinite_obligation_scope_missing"
    frozen = dict(targets)
    if capability in (CAP_MEDIA_RESTRICT, CAP_MEDIA_ALLOW):
        if intent.get("restricted_fields"):
            frozen["restricted_fields"] = [
                str(name) for name in (intent.get("restricted_fields") or ())]
        if "match_media" in intent:
            frozen["match_media"] = str(intent.get("match_media") or "")
    if bool(targets.get("deferred_guard")):
        # The active join-triggered deferred obligation is already the
        # durable guard/state for this indefinite effect; no duplicate
        # non-executing state directive is created.
        return ""
    frozen.update({
        "kind": "moderation_indefinite",
        "capability": capability,
        "target_user_id": int(target_user_id),
        "chat_id": int(chat),
        "indefinite": True,
        "resource_key": interaction.resource_key(
            int(chat), int(target_user_id), capability),
        "basis": str(authority.basis or ""),
        "grant_capability": str(authority.capability or ""),
    })
    obligation_id = str(authority.obligation_id
                        or obligations.new_obligation_id())
    try:
        result = await directives.create_directive(
            db, owner_user_id=int(owner), chat_id=int(chat),
            steps=[{"action": "moderation"}],
            # No event producer exists for this key: the row is durable state,
            # not a repeating schedule.  The existing runner therefore never
            # wakes for it and no LLM call is made.
            trigger={"kind": "event",
                     "event": "moderation-indefinite:%s" % obligation_id},
            grant_id=str(authority.grant_id or ""),
            grant_generation=int(authority.grant_generation or 0),
            source_kind=directives.SOURCE_SHOP_ORDER,
            order_id=str(targets.get("order_id") or "") or None,
            targets=frozen, expires_at=None,
            idempotency_key="moderation-indefinite:%s" % obligation_id,
            obligation_id=obligation_id, indefinite=True, now=now)
    except Exception:
        logger.warning("[shop-moderation] indefinite obligation create "
                       "failed | obligation=%s", obligation_id,
                       exc_info=True)
        return "indefinite_obligation_unavailable"
    if not result.ok:
        return str(result.reason_code or "indefinite_obligation_unavailable")
    return ""


async def _reconcile_moderation_resource(
        db, *, chat_id: int, user_id: int, capability: str,
        target_state: str, reason: str, now: int, fence: ModerationFence,
        exclude_effect_key: str = "", include_indefinite: bool = True) -> int:
    """Cancel matching obligations and settle the resource journal rows.

    ``fence`` is mandatory and bounds every mutation: only journal rows and
    directives of the observed operation and older ones may move.  A newer
    operation, a legacy/unknown owner, or a newer target-wide operation keeps
    its journal proof, continuation and grant intact.
    """
    if db is None or not isinstance(fence, ModerationFence):
        return 0
    if not fence.mutations_allowed:
        # Unknown ownership without an exact observed identity: preserve
        # uncertainty instead of mutating an unbounded set.
        return 0
    if fence.chat_id != int(chat_id) or fence.user_id != int(user_id):
        return 0
    if fence.bounded and await _target_has_newer_than(db, fence):
        return 0
    from services import action_grants as grants
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    from services import obligation_effects as effects
    from services import obligation_model as obligations
    scope = grants.scope_key_for(int(chat_id))
    try:
        rows = await directives.list_directives(
            db, scope_key=scope, states=(directives.STATE_ACTIVE,),
            limit=None)
    except Exception:
        rows = []
    if fence.legacy_exact:
        # Legacy owner without a sequence: retire ONLY the exact operation the
        # observation identified.  Other (newer/unknown/legacy) operations keep
        # their effect, continuation and grant.
        if not fence.include_owner \
                or target_state != obligations.EFFECT_SUPERSEDED:
            return 0
        exact_changed = 0
        exact_grants: list[str] = []
        # Write the durable observation proof first: even if the process stops
        # before the directive/grant cleanup, the continuation's origin is no
        # longer applied and the runner cannot resurrect the lifted effect.
        if fence.effect_key:
            async def mark_exact(conn):
                return await effects.transition(
                    conn, fence.effect_key, obligations.EFFECT_SUPERSEDED,
                    provider_receipt=reason or "observed_external_replacement",
                    now=now)
            try:
                if await _journal_write(db, mark_exact):
                    exact_changed += 1
            except Exception:
                logger.warning(
                    "[shop-moderation] exact effect retire failed | "
                    "effect=%s", fence.effect_key, exc_info=True)
        for directive in rows:
            targets = directive.targets if isinstance(directive.targets,
                                                      Mapping) else {}
            if str(targets.get("capability") or "") != str(capability):
                continue
            if _int_or_none(targets.get("target_user_id")) != int(user_id):
                continue
            if not _directive_owned_by_fence(directive, fence):
                continue
            try:
                result = await directives.cancel_directive(
                    db, directive.directive_id,
                    expected_generation=directive.generation,
                    actor_source="system", reason=reason, now=now)
            except Exception:
                logger.warning(
                    "[shop-moderation] exact obligation cancel failed | "
                    "directive=%s", directive.directive_id, exc_info=True)
                continue
            if result.ok:
                exact_changed += 1
                if str(directive.grant_id or ""):
                    exact_grants.append(str(directive.grant_id))
        for grant_id in dict.fromkeys(exact_grants):
            try:
                await grants.revoke_grant(db, grant_id, reason=reason)
            except Exception:
                logger.warning(
                    "[shop-moderation] exact obligation grant revoke failed | "
                    "grant=%s", grant_id, exc_info=True)
        return exact_changed
    cancelled_grants: list[str] = []
    for directive in rows:
        targets = directive.targets if isinstance(directive.targets,
                                                  Mapping) else {}
        if not include_indefinite and bool(directive.indefinite):
            # Keep the newly created indefinite obligation; only stale finite
            # renewal chains are superseded by a same-capability upgrade.
            continue
        if str(targets.get("capability") or "") != str(capability):
            continue
        if _int_or_none(targets.get("target_user_id")) != int(user_id):
            continue
        owner_seq = await _directive_owner_sequence(db, directive)
        if owner_seq <= 0:
            # Legacy/unknown ownership: no proof that this continuation is
            # older than the fence, so preserve it.
            continue
        if owner_seq > int(fence.resource_seq):
            # A newer operation (a paid continuation already published after a
            # previous applied receipt) owns this directive; the stale settler
            # must not cancel it or revoke its grant.
            continue
        if owner_seq == int(fence.resource_seq) and not fence.include_owner:
            # A settler never cancels its own live continuation; an observation
            # cleanup may retire the exact observed owner.
            continue
        try:
            result = await directives.cancel_directive(
                db, directive.directive_id,
                expected_generation=directive.generation,
                actor_source="system", reason=reason, now=now)
        except Exception:
            logger.warning("[shop-moderation] obligation cancel failed | "
                           "directive=%s", directive.directive_id,
                           exc_info=True)
            continue
        if result.ok and str(directive.grant_id or ""):
            # The superseded/reverted obligation's grant must not authorize a
            # stale replay either.
            cancelled_grants.append(str(directive.grant_id))
    for grant_id in dict.fromkeys(cancelled_grants):
        try:
            await grants.revoke_grant(db, grant_id, reason=reason)
        except Exception:
            logger.warning("[shop-moderation] obligation grant revoke failed | "
                           "grant=%s", grant_id, exc_info=True)
    resource_key = interaction.resource_key(int(chat_id), int(user_id),
                                            capability)

    async def op(conn):
        return await effects.reconcile_resource(
            conn, resource_key=resource_key, target_state=target_state,
            reason=reason, exclude_effect_key=exclude_effect_key,
            max_resource_seq=int(fence.resource_seq), now=now)

    try:
        return int(await _journal_write(db, op) or 0)
    except Exception:
        logger.warning("[shop-moderation] resource reconcile failed | "
                       "resource=%s", resource_key, exc_info=True)
        return 0


async def schedule_renewal_directive(db, *, authority, plan, sub_index: int,
                                     now: float | int | None = None
                                     ) -> tuple[bool, str]:
    """Create the next durable sub-interval directive through the runner.

    The existing ``action_directives`` store/runner executes it at the frozen
    start instant; no second scheduler or queue is created. The directive
    carries the immutable plan bounds, the sub index and the authority target,
    so a restart between sub-intervals resumes the exact same ordered chain.
    """
    from services import managed_directives as directives
    from services import moderation_interaction as interaction
    if db is None or authority is None or not isinstance(plan,
                                                         interaction.TermPlan):
        return False, "renewal_unavailable"
    if sub_index < 0 or sub_index >= plan.count:
        return False, "renewal_invalid"
    targets = dict(authority.target)
    chat = _int_or_none(targets.get("chat_id"))
    if chat is None:
        scope = str(authority.scope_key or "")
        if scope.startswith("chat:"):
            chat = _int_or_none(scope[len("chat:"):])
    owner = _positive_int(authority.actor_user_id)
    if owner is None:
        owner = _positive_int(targets.get("owner_user_id")) \
            or _positive_int(targets.get("buyer_user_id"))
    capability = str(targets.get("capability") or "")
    target_user_id = _positive_int(targets.get("target_user_id"))
    if chat is None or owner is None or not capability \
            or target_user_id is None:
        return False, "renewal_scope_missing"
    frozen = dict(targets)
    frozen.update({
        "kind": "moderation_renewal",
        "logical_start": int(plan.logical_start),
        "logical_end": int(plan.logical_end),
        "sub_index": int(sub_index),
        "plan_hash": str(plan.plan_hash),
        "terms_version": int(plan.terms_version),
        "capability": capability,
        "target_user_id": int(target_user_id),
        "basis": str(authority.basis or ""),
        "grant_capability": str(authority.capability or ""),
        # Formal continuation bound for the guard: this call applies only the
        # remaining sub-interval, never the frozen logical duration again.
        "renewal_remaining_seconds": int(plan.sub(sub_index).duration),
    })
    moment = int(now if now is not None else time.time())
    start = plan.sub(sub_index).start
    try:
        result = await directives.create_directive(
            db, owner_user_id=int(owner), chat_id=int(chat),
            steps=[{"action": "moderation"}],
            trigger={"kind": "at", "at": int(start)},
            grant_id=str(authority.grant_id or ""),
            grant_generation=int(authority.grant_generation or 0),
            source_kind=directives.SOURCE_SHOP_ORDER,
            order_id=str(targets.get("order_id") or "") or None,
            targets=frozen, expires_at=int(plan.logical_end),
            idempotency_key=("moderation-renewal:%s:%s" % (
                str(authority.obligation_id or ""), int(sub_index))),
            obligation_id=str(authority.obligation_id or ""),
            now=moment)
    except Exception:
        logger.warning("[shop-moderation] renewal directive create failed | "
                       "obligation=%s | sub=%s", authority.obligation_id,
                       sub_index, exc_info=True)
        return False, "renewal_store_unavailable"
    if not result.ok:
        return False, str(result.reason_code or "renewal_create_failed")
    if result.directive is not None and \
            str(getattr(result.directive, "state", "") or "") \
            not in ("active", "paused"):
        return False, "renewal_directive_terminal"
    return True, ""


def validate_frozen_intent(intent: Mapping[str, Any]) -> IntentDraft:
    """Проверить уже замороженный typed intent (replay/чужой payload)."""
    if not isinstance(intent, Mapping):
        raise IntentError("intent_invalid")
    capability = str(intent.get("capability") or "").strip().lower()
    if capability not in MODERATION_CAPABILITIES:
        raise IntentError("unsupported_capability")
    spec = MODERATION_CAPABILITIES[capability]

    def _opt_int(key: str) -> int | None:
        raw = intent.get(key)
        if raw is None or isinstance(raw, bool):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise IntentError("intent_invalid")

    user_id = _opt_int("target_user_id")
    message_id = _opt_int("message_id")
    duration = _opt_int("duration_seconds")
    indefinite = bool(intent.get("indefinite"))
    cadence_raw = _opt_int("cadence")
    cadence = 1 if cadence_raw is None else cadence_raw
    match_media = str(intent.get("match_media") or "").strip().lower()
    if match_media:
        if spec.key == CAP_DELETE_NEW:
            if match_media not in MATCH_MEDIA_VALUES:
                raise IntentError("condition_invalid")
        elif spec.key == CAP_MEDIA_RESTRICT:
            kinds = _media_restrict_kinds(match_media)
            if kinds is None:
                raise IntentError("condition_invalid")
            match_media = ",".join(kinds)
        else:
            raise IntentError("condition_invalid")
    schedule = _parse_schedule(intent.get("schedule"))
    effect_duration = _positive_int(intent.get("effect_duration_seconds"))
    if schedule:
        if spec.key not in (CAP_MUTE, CAP_BAN) or indefinite:
            raise IntentError("schedule_not_supported")
        if effect_duration is None:
            raise IntentError("effect_duration_required")
        product_min, native_max, _logical_max = _duration_bounds()
        if effect_duration < product_min:
            raise IntentError("effect_duration_too_short")
        if effect_duration > int(native_max):
            raise IntentError("effect_duration_too_long")
        if duration is not None and effect_duration > int(duration):
            raise IntentError("effect_duration_too_long")
    elif effect_duration is not None:
        raise IntentError("schedule_required")
    if spec.needs_target_user and user_id is None:
        raise IntentError("target_required")
    if spec.needs_reply_message and message_id is None:
        raise IntentError("message_required")
    if indefinite:
        if not spec.allows_indefinite:
            raise IntentError("indefinite_not_available")
        if duration is not None or cadence != 1:
            # A live purchase is exactly one term: indefinite cannot be
            # smuggled as a finite duration or a repeating cadence.
            raise IntentError("indefinite_term_invalid")
    elif spec.needs_duration and duration is None:
        raise IntentError("duration_required")
    elif spec.needs_duration and duration < _duration_bounds()[0]:
        # The executable catalog minimum is 60 s (Telegram's 30 s permanent
        # threshold plus the pre-send safety margin). A frozen intent below it
        # is an honest too-short failure before any purchase/effect, while a
        # missing duration stays ``duration_required``.
        raise IntentError("duration_too_short")
    _, _, logical_max = _duration_bounds()
    if duration is not None and duration > logical_max:
        raise IntentError("duration_too_long")
    if spec.allows_cadence and cadence < 1:
        raise IntentError("cadence_invalid")
    if spec.allows_cadence and cadence > MAX_CADENCE:
        raise IntentError("cadence_too_large")
    return IntentDraft(
        capability=capability, target_user_id=user_id,
        target_label=sanitize_target_label(intent.get("target_label")),
        target_username=str(intent.get("target_username") or "").lstrip("@"),
        target_message_id=message_id,
        target_message_date=_opt_int("message_date"),
        target_message_thread_id=_opt_int("message_thread_id"),
        duration_seconds=duration,
        indefinite=indefinite, cadence=cadence, match_media=match_media,
        schedule=schedule, effect_duration_seconds=effect_duration,
        reason=str(intent.get("reason") or ""),
        proposal_text=str(intent.get("proposal_text")
                          or intent.get("proposal") or ""),
        revision=str(intent.get("proposal_revision") or ""),
        admin_demotion_required=bool(intent.get("admin_demotion_required")),
        long_term_mode=str(intent.get("long_term_mode") or ""),
        requested_duration_seconds=_positive_int(
            intent.get("requested_duration_seconds")),
        restriction_expected_until=_opt_int("restriction_expected_until"),
        restriction_expected_indefinite=(
            bool(intent.get("restriction_expected_indefinite"))
            if "restriction_expected_indefinite" in intent
            and intent.get("restriction_expected_indefinite") is not None
            else None),
        restriction_expected_revision=_opt_int(
            "restriction_expected_revision"),
        restriction_expected_effect_key=str(
            intent.get("restriction_expected_effect_key") or ""),
        thread_id=_opt_int("thread_id"),
    )


__all__ = [
    "ADMIN_DEMOTION_CAPABILITIES", "ADMIN_RESTORE_POLL_SECONDS",
    "AdminRemovalPlan",
    "AdminRestoreObligation",
    "CAP_BAN", "CAP_DELETE_MESSAGE", "CAP_DELETE_NEW", "CAP_KICK", "CAP_MUTE",
    "CAP_MEDIA_RESTRICT", "CAP_MEDIA_ALLOW",
    "CAP_UNMUTE", "CAP_UNBAN", "CAP_WARN",
    "ChatDecisionFacts", "ExecutionOutcome", "IntentDraft", "IntentError",
    "MATCH_MEDIA_VALUES", "MAX_CADENCE", "MODERATION_CAPABILITIES",
    "ModerationCapability", "ParsedIntent",
    "ReplyTarget", "TargetFacts", "action_text", "admin_demotion_note",
    "build_intent",
    "build_owner_confirmation_text", "build_personality_owner_confirmation_text",
    "build_question", "build_terms_text", "capability_needs",
    "capability_supports_media_scope",
    "media_filter_phrase", "media_permission_fields_for_match_media",
    "media_restriction_action_label", "media_restriction_phrase",
    "media_restriction_phrase_for", "media_phrase",
    "natural_duration", "preview_target",
    "resolve_schedule", "schedule_phrase",
    "capability_duration", "count_eligible_voters", "execute_capability",
    "execute_admin_restore_step", "inspect_admin_removal",
    "ensure_admin_restore_obligation", "demote_admin_once",
    "native_term_state", "revoke_admin_restore_grant",
    "schedule_renewal_directive",
    "fetch_chat_owner", "inspect_chat_decision", "parse_edit_intent",
    "parse_intent", "parse_llm_intent", "resolve_target",
    "sanitize_target_label", "target_label",
    "validate_frozen_intent", "verify_target",
]
