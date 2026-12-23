"""Epic 24/25 — SmartModule Summary handlers (Sections 33.9 + 34.5/34.6).

summary_observer_router (position 0a): catch-all observer — saves ALL chat
messages to smart_messages, ALWAYS returns UNHANDLED so propagation to the
other routers is guaranteed even on failures. Epic 25 (B9): commands starting
with /summary are NOT saved to memory.

summary_router (position 0b): /summary manual trigger. ALLOWED_SUMMARY_IDS
empty = everyone; non-empty = listed IDs only (silent absorb). Handler never
returns UNHANDLED on its own path (A4) — Slava's catch-all must not fire.
Epic 25: ack before the pipeline (B1), best-effort command deletion (B7), UX
safety net when the generator is not injected (B6), INFO logs for every state
(B8). Epic 29 (D81/D82): команда удаляется СРАЗУ, ДО ack; ack — random.choice
из пула вариаций _UX_ACK_VARIANTS. Epic 31 (D94): SUMMARY_ADMIN_ONLY=true →
доступ только ADMIN_USER_ID (ALLOWED_SUMMARY_IDS игнорируется).
"""
import datetime
import enum
import logging
import random
import time

from aiogram import Bot, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.filters import Command

from config.settings import settings
from services import hot_config as hot
from services import message_identity
from services.media_group_buffer import record_media_group_message
from services.summary_throttling import ThrottlingMiddleware

logger = logging.getLogger(__name__)

summary_observer_router = Router(name="summary_observer")
summary_router = Router(name="summary")

_generator = None
_db = None
_aliases = None
_bot_id = None


def _summary_enabled() -> bool:
    """Мастер-флаг Summary (hot; default из settings).

    F5 (ТЗ §18H(4), архитектура §5.1): роутер 0a/0b зарегистрирован ВСЕГДА
    (bootstrap ≠ фича), флаг проверяется на границе исполнения —
    выключение в UI действует без рестарта."""
    return bool(hot.get("flags.summary_enabled", settings.SUMMARY_ENABLED))


async def _summary_allowed_for_chat(chat_id: int | None) -> bool:
    """B06.1 (ASAP 8 v6.3): гейт /summary — единый per-chat резолвер.

    Emergency env OFF важнее всего; для ГРУПП (chat_id < 0) явный chat
    ON/OFF override важнее global default (локальное OFF глушит только
    этот чат; chat ON при global OFF разрешает); ЛС (F-14 S4) и inherit —
    прежний global-only гейт. Observer (общий сбор сообщений) НЕ меняется —
    его вход нужен бегущему конспекту независимо от периодических сводок."""
    try:
        from services.summary_scheduler import (
            summary_chat_override,
            summary_emergency_disabled,
        )
        if summary_emergency_disabled():
            return False
        if chat_id is not None and int(chat_id) < 0:
            override = await summary_chat_override(int(chat_id))
            if override is not None:
                return bool(override)
    except Exception:            # pragma: no cover - fail-open к global
        pass
    return _summary_enabled()

# B1/D82 (Epic 29): ручной вызов, до пайплайна; random.choice при каждом вызове.
# Канон (D82) — первым элементом; 20 вариаций, полный список — Section 38.2.
_UX_ACK_VARIANTS: tuple[str, ...] = (
    "ща гляну, подожди",                          # канон (D82)
    "секунду, роюсь в истории",
    "погнали, сейчас посчитаю шизов",
    "так, кому тут саммари? ща сделаю",
    "минуту, перечитываю вашу ленту",
    "ща, собираю мысли в кучу",
    "уже бегу по вашим сообщениям",
    "подожди, листаю архив позора",
    "сейчас всё разложу по полочкам, ну или не разложу",
    "одну секунду, вспоминаю кто тут кто",
    "ща посмотрю, кто тут наговорил",
    "минуточку, анализирую вашу дичь",
    "погоди, выжимаю суть из этого балагана",
    "сейчас, кручу ленту назад",
    "терпи, читаю как вы тут живёте",
    "ща, соберу цитатки",
    "секунду, грею нейроны",
    "погоди, вытаскиваю главного шиза",
    "ща, всё посмотрю и расскажу",
    "минутку, ваш саммари уже в печи",
)
_UX_NOT_READY = "не смог сделать саммари"     # B6: страховка вайринга (R13-стиль)

_FORWARD_SOURCE_MAX_CHARS = 100


def _emit_ingest(event_name: str, outcome: str, *, level: str = "INFO",
                 **fields):
    """MCA-17 (`ingestion.live`): fail-open эмиссия контракта §17.1.

    Горячий путь (на каждое сообщение чата): ленивый импорт + молчаливый
    проглат любых ошибок телеметрии (прецедент graphrag_rebuild._emit).
    R17: только id/длительность/коды — тексты сообщений не переносятся."""
    try:
        from services.mca_events import emit_mca_event
        emit_mca_event(event_name, outcome=outcome, level=level,
                       component="ingestion", **fields)
    except Exception:      # контракт не рвёт поток сообщений
        pass


# ── EVOL-015 (30.10.2026): Telegram quote (TextQuote) полный ингест ─────────
# Таксономия диагностики (агрегированная, R17: БЕЗ текстов цитат/сообщений):
#   quote_present            — Telegram прислал quote с непустым text;
#   quote_missing_in_transport — reply есть, quote не доставлен (обычный
#                              reply — нормальный случай; счётчик позволяет
#                              заметить РЕГРЕСС доставки на стороне SDK).
# Источник событий здесь — component="ingestion" (контекстная половина
# таксономии — delivered_to_context/unavailable — живёт в thread_chain).
def _emit_quote_event(code: str, *, level: str = "INFO", **fields):
    """Fail-open эмиссия quote-таксономии (паттерн `_emit_ingest`).

    Код таксономии — в `stage` (`quote_present`/`quote_missing_in_transport`
    /...); `outcome` — только из закрытого словаря mca_events (present →
    success; missing_in_transport → skipped как нормальный случай)."""
    outcome = "skipped" if code == "missing_in_transport" else "success"
    try:
        from services.mca_events import emit_mca_event
        emit_mca_event("quote", outcome=outcome, level=level,
                       component="ingestion", stage=f"quote_{code}",
                       **fields)
    except Exception:      # диагностика не рвёт ingestion
        pass


# Safe-сериализация entities: только скалярные поля MessageEntity; bounded
# (верхняя граница символов; превышение → None = честный unknown).
_QUOTE_ENTITIES_MAX_CHARS = 2000
_QUOTE_ENTITY_FIELDS = ("type", "offset", "length", "url", "language",
                        "custom_emoji_id")


def _serialize_quote_entities(entities) -> str | None:
    """aiogram `MessageEntity`-список → safe JSON (строка) или None.

    Честный unknown по построению: не-список/пусто → None; каждое entity —
    dict только со скалярными полями (`user` схлопывается в user_id);
    ошибка сериализации/переполнение лимита → None (fail-open, без текстов).
    Offset/length НЕ пересчитываются — вербатим из Telegram (UTF-16)."""
    if not isinstance(entities, (list, tuple)) or not entities:
        return None
    out: list[dict] = []
    for ent in entities[:32]:                    # bounded: не более 32 entities
        if ent is None:
            continue
        item: dict = {}
        for field in _QUOTE_ENTITY_FIELDS:
            value = getattr(ent, field, None)
            if value is not None:
                item[field] = value
        user = getattr(ent, "user", None)
        user_id = getattr(user, "id", None) if user is not None else None
        if isinstance(user_id, int) and not isinstance(user_id, bool):
            item["user_id"] = user_id
        if item:
            out.append(item)
    if not out:
        return None
    try:
        import json as _json
        rendered = _json.dumps(out, ensure_ascii=False)
    except Exception:
        return None
    if len(rendered) > _QUOTE_ENTITIES_MAX_CHARS:
        return None
    return rendered


def _extract_quote_fields(message) -> dict:
    """EVOL-015: полный quote-блок из aiogram Message (TextQuote).

    Возвращает kwargs для `message_identity.save_live_message`:
    quote_text/quote_author_id (существовавшее поведение) + quote_position
    (verbatim UTF-16 offset, НЕ пересчитывается поиском — повторяющиеся
    подстроки/эмодзи/переносы безопасны по построению), quote_is_manual
    (0/1; None = неизвестно), quote_entities (safe JSON или None).
    Отсутствие quote у reply — норма (обычный ответ на всё сообщение)."""
    fields: dict = {"quote_text": None, "quote_author_id": None,
                    "quote_position": None, "quote_is_manual": None,
                    "quote_entities": None}
    quote = getattr(message, "quote", None)
    if quote is not None:
        # MCA-22 (C1/Q3a, T-4279; ADR-1028-6 D1): автор цитаты — честное
        # значение из Telegram metadata. `TextQuote` автора НЕ содержит:
        # цитата — подсвеченный фрагмент сообщения-ответа, автор цитаты =
        # автор `reply_to_message` (Telegram отдаёт его вместе с quote).
        # Нет reply_to_message → None (честный unknown, не выдумка).
        # Колонки text/author существуют с v16 — это заполнение данных, не
        # schema change и не изменение identity model MCA-03 (spec §10.3).
        reply = getattr(message, "reply_to_message", None)
        if reply is not None:
            quote_user = getattr(reply, "from_user", None)
            fields["quote_author_id"] = getattr(quote_user, "id", None)
        quote_text = getattr(quote, "text", None)
        if isinstance(quote_text, str) and quote_text.strip():
            fields["quote_text"] = quote_text
            position = getattr(quote, "position", None)
            if isinstance(position, int) and not isinstance(position, bool):
                fields["quote_position"] = position
            is_manual = getattr(quote, "is_manual", None)
            if isinstance(is_manual, bool):
                fields["quote_is_manual"] = int(is_manual)
            fields["quote_entities"] = _serialize_quote_entities(
                getattr(quote, "entities", None))
    return fields


def _extract_forward_source(origin) -> str | None:
    """Epic 28 (R28-1): label of the forward origin; None = save as ordinary."""
    if origin is None:
        return None
    try:
        if isinstance(origin, types.MessageOriginChannel):
            chat = getattr(origin, "chat", None)
            title = (getattr(chat, "title", None) or "").strip()
            username = (getattr(chat, "username", None) or "").strip()
            signature = (getattr(origin, "author_signature", None) or "").strip()
            parts = [title] + ([f"@{username}"] if username else []) + ([signature] if signature else [])
            return " ".join(parts) or None
        if isinstance(origin, types.MessageOriginUser):
            sender = getattr(origin, "sender_user", None)
            if sender is None:
                return None
            if _aliases is not None:
                return _aliases.resolve(
                    sender.id,
                    nickname=_build_nickname(sender),
                    username=getattr(sender, "username", None),
                )
            nickname = _build_nickname(sender)
            return nickname or (getattr(sender, "username", None) or str(sender.id)).lstrip("@")
        if isinstance(origin, types.MessageOriginHiddenUser):
            name = getattr(origin, "sender_user_name", None)
            return (name or "").strip() or None
        if isinstance(origin, types.MessageOriginChat):
            chat = getattr(origin, "sender_chat", None)
            title = (getattr(chat, "title", None) or "").strip()
            username = (getattr(chat, "username", None) or "").strip()
            parts = [title] + ([f"@{username}"] if username else [])
            return " ".join(parts) or None
        return None
    except Exception:
        logger.warning("SmartModule observer: forward source extraction failed", exc_info=True)
        return None


def setup_summary(generator, db=None, aliases=None, bot_id=None) -> None:
    """Inject dependencies. Called from bot.py on_startup() (33.9) — ПОСЛЕ
    set_config_cache. Middleware /summary регистрируется ЗДЕСЬ (не на
    module-level): ThrottlingMiddleware создаётся с живым значением из кэша
    (значение из админки), а не бейдится при импорте (N1)."""
    global _generator, _db, _aliases, _bot_id
    _generator = generator
    _db = db
    _aliases = aliases
    _bot_id = bot_id
    # MCA-22 (C2, fix round-1 M-4): default-db для ledger write-path'ов
    # без DI (rich/plain публикация статей). fail-open: db None → скип.
    try:
        from services import bot_output_ledger as _bol
        _bol.bind_default_db(db)
    except Exception:
        logger.warning("setup_summary: ledger default-db bind failed",
                       exc_info=True)
    # N1: регистрация строго один раз (идемпотентный guard — повторный
    # setup_summary не дублирует middleware).
    if not getattr(summary_router.message, "_throttle_registered", False):
        summary_router.message.outer_middleware(ThrottlingMiddleware())
        summary_router.message._throttle_registered = True


def _detect_media_type(message: types.Message) -> str:
    """Map message fields to smart_messages.media_type (33.9)."""
    if getattr(message, "text", None) is not None:
        return "text"
    if getattr(message, "photo", None) is not None:
        return "photo"
    if getattr(message, "video", None) is not None or getattr(message, "video_note", None) is not None:
        return "video"
    if getattr(message, "voice", None) is not None:
        return "voice"
    if getattr(message, "audio", None) is not None:
        return "audio"
    if getattr(message, "animation", None) is not None:
        return "animation"
    if getattr(message, "sticker", None) is not None:
        return "sticker"
    if getattr(message, "document", None) is not None:
        return "document"
    return "other"


def _build_nickname(user) -> str | None:
    parts = []
    for attr in ("first_name", "last_name"):
        value = getattr(user, attr, None)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    return " ".join(parts) if parts else None


def _media_ref(message: types.Message, media_type: str) -> str | None:
    """MCA-03 (D3): ссылка на медиа (НЕ байты) — `media_type:file_unique_id`.

    Для media-сообщений берётся последний элемент списка (photo) либо сам
    объект; при отсутствии `file_unique_id` — честный None."""
    if media_type in ("text", "other"):
        return None
    obj = getattr(message, media_type, None)
    if isinstance(obj, (list, tuple)):
        obj = obj[-1] if obj else None
    uid = getattr(obj, "file_unique_id", None)
    return f"{media_type}:{uid}" if isinstance(uid, str) and uid else None


def _sent_at_of(message: types.Message) -> int | None:
    """Дата СОБЫТИЯ (message.date) в unix; None при отсутствии/поломке."""
    try:
        date = message.date
        if isinstance(date, datetime.datetime):
            return int(date.timestamp())
    except (AttributeError, TypeError, OverflowError, OSError, ValueError):
        return None
    return None


def _origin_ts_of(origin) -> int | None:
    """Дата исходной публикации пересылки (origin.date) в unix; None — нет."""
    try:
        date = getattr(origin, "date", None)
        if isinstance(date, datetime.datetime):
            return int(date.timestamp())
    except (AttributeError, TypeError, OverflowError, OSError, ValueError):
        return None
    return None


def _extract_origin_fields(origin) -> dict:
    """MCA-19 (ADR-1028-19 D1/D2, §29.1): структурированный Origin-блок
    MessageOrigin. Отличается от display-строки `_extract_forward_source`
    (остаётся рядом): sender ≠ оригинальный автор ≠ автор текста на
    картинке (D3). Только доступные поля; нет — честный None (не выдумка).
    R17: имена/ID — метаданные Telegram, секретов нет."""
    if origin is None:
        return {}
    # aiogram >= 3.x: `type` — enum MessageOriginType; DDL-канон (v32, D1:
    # CHECK IN ('user','hidden_user','chat','channel')) — это значения
    # `.value`. Старые версии/моки отдают plain str. Значение вне канона →
    # None (честный unknown, не выдумка; CHECK не нарушаем).
    raw_type = getattr(origin, "type", None)
    if isinstance(raw_type, enum.Enum):
        raw_type = raw_type.value
    origin_type = str(raw_type or type(origin).__name__.replace("MessageOrigin", "")
                      .lower() or "")
    if origin_type not in ("user", "hidden_user", "chat", "channel"):
        origin_type = None
    fields: dict = {
        "origin_type": origin_type or None,
        "origin_sent_at": _origin_ts_of(origin),
        "origin_display_name": None,
        "origin_author_signature": None,
        "origin_sender_user_id": None,
        "origin_chat_id": None,
        "origin_message_id": None,
    }
    sender_user = getattr(origin, "sender_user", None)
    if sender_user is not None:
        # MCA-19 Wave 2 (guard): id — только настоящий int, имя — str
        # (тестовые двойники → честный None; прод — реальные объекты).
        sender_user_id = getattr(sender_user, "id", None)
        if isinstance(sender_user_id, int):
            fields["origin_sender_user_id"] = sender_user_id
        display = (_build_nickname(sender_user)
                   or getattr(sender_user, "username", None)
                   or getattr(sender_user, "full_name", None))
        if isinstance(display, str) and display.strip():
            fields["origin_display_name"] = display
    hidden_name = getattr(origin, "sender_user_name", None)
    if isinstance(hidden_name, str) and hidden_name.strip():
        fields["origin_display_name"] = hidden_name.strip()
    sender_chat = getattr(origin, "sender_chat", None)
    origin_chat = getattr(origin, "chat", None)
    chat_obj = sender_chat if sender_chat is not None else origin_chat
    if chat_obj is not None:
        origin_chat_id = getattr(chat_obj, "id", None)
        if isinstance(origin_chat_id, int):
            fields["origin_chat_id"] = origin_chat_id
        if fields["origin_display_name"] is None:
            title = getattr(chat_obj, "title", None)
            if isinstance(title, str) and title.strip():
                fields["origin_display_name"] = title
        if fields["origin_type"] in ("", None):
            fields["origin_type"] = (
                "chat" if sender_chat is not None else "channel")
    signature = getattr(origin, "author_signature", None)
    if isinstance(signature, str) and signature.strip():
        fields["origin_author_signature"] = signature.strip()
    origin_message_id = getattr(origin, "message_id", None)
    if isinstance(origin_message_id, int):
        fields["origin_message_id"] = origin_message_id
    return fields


# ── 0a. Observer ──────────────────────────────────────────────

@summary_observer_router.message()
async def summary_observer(message: types.Message):
    """Catch-all: save every chat message. ALWAYS returns UNHANDLED.

    F5 (§18H(4)): мастер-флаг — runtime-гейт на входе (роутер всегда
    зарегистрирован; OFF → сообщения не сохраняются, паритет прежней
    startup-оси, но без рестарта)."""
    if not _summary_enabled():
        return UNHANDLED
    try:
        if _db is None or _aliases is None:
            return UNHANDLED
        user = message.from_user
        if user is None:
            return UNHANDLED
        if _bot_id is not None and user.id == _bot_id:
            # ASAP5 (REQ-MEDIA-PIPELINE, шов 1): собственные медиа-выводы
            # бота (например, результат генерации изображений) попадают в
            # канонический реестр/очередь intake ТЕМ ЖЕ путём, что медиа
            # пользователей (register_intake_assets → durable-джобы);
            # новый пайплайн не создаётся. Сообщение бота в контент чата
            # НЕ пишется (прежний дизайн), автор актива — честно бот
            # (from_user.id = bot id в payload job'а). Fail-open: сбой
            # реестра не роняет observer (всегда UNHANDLED).
            if _db is not None:
                try:
                    from services import mca_vision as _mca_vision
                    _bot_assets = await _mca_vision.register_intake_assets(
                        _db, message, message_row_id=None)
                    await _mca_vision.enqueue_intake_jobs(
                        _db, message, _bot_assets)
                except Exception:
                    logger.warning(
                        "SmartModule observer: bot media intake failed "
                        "| chat=%s",
                        getattr(getattr(message, "chat", None), "id", None),
                        exc_info=True,
                    )
            return UNHANDLED
        command_text = message.text or message.caption
        if command_text and command_text.lstrip().startswith("/summary"):
            # B9: команды — не контент чата; в окно LLM не попадают
            return UNHANDLED
        text = command_text
        media_type = _detect_media_type(message)
        if not text and media_type == "other":
            # чистые сервисные (join/pin и т.п.) — не сохраняем
            return UNHANDLED
        try:
            record_media_group_message(message)     # Epic 36 (R36-1, Section 45.1)
        except Exception:
            logger.warning("SmartModule observer: media group buffer fill failed", exc_info=True)
        reply_to_id = (
            message.reply_to_message.message_id if message.reply_to_message else None
        )
        author_name = _aliases.resolve(
            user.id,
            nickname=_build_nickname(user),
            username=getattr(user, "username", None),
        )
        origin = getattr(message, "forward_origin", None)   # getattr-защита (риск 7)
        is_forward = origin is not None
        forward_source = _extract_forward_source(origin) if is_forward else None
        # MCA-03 (ADR-1027-4 D3/D4): дата события ≠ дата записи; роли
        # (адресат ответа/цитируемый/forward-автор) разделены. Значения —
        # честный unknown (None), не выдуманы.
        reply_author_id = None
        if message.reply_to_message is not None:
            reply_user = getattr(message.reply_to_message, "from_user", None)
            reply_author_id = getattr(reply_user, "id", None)
        # EVOL-015 (30.10.2026): полный quote-блок (text/author — прежнее
        # поведение MCA-22; + position/is_manual/entities verbatim из
        # Telegram). Диагностика: quote_present / quote_missing_in_transport
        # (агрегированная, без текстов — R17).
        quote_fields = _extract_quote_fields(message)
        if quote_fields["quote_text"]:
            _emit_quote_event("present", chat_id=message.chat.id,
                              message_id=message.message_id)
        elif message.reply_to_message is not None:
            # Обычный reply без выделения — норма; счётчик делает доставку
            # quote наблюдаемой (регресс SDK виден как рост доли missing).
            _emit_quote_event("missing_in_transport",
                              chat_id=message.chat.id,
                              message_id=message.message_id)
        forward_author_id = None
        if origin is not None:
            fwd_user = getattr(origin, "sender_user", None)
            forward_author_id = getattr(fwd_user, "id", None)
            if not isinstance(forward_author_id, int):
                forward_author_id = None
        # MCA-03 (ADR-1027-4 D3): дата СОБЫТИЯ (`sent_at` = message.date) и
        # дата ЗАПИСИ (`ingested_at` = now) считаются НЕЗАВИСИМО и не
        # приравниваются друг к другу; legacy `timestamp` = время записи.
        # Для «поздно доставленного» сообщения sent_at < ingested_at.
        sent_at = _sent_at_of(message)
        ingested_at = int(time.time())
        # MCA-19 (ADR-1028-19 D1/D2): Origin-блок + thread/альбом; время
        # события не переписывается — только честные значения Telegram.
        # Fail-open (контракт observer, R28-1-стиль): сбой экстракции
        # метаданных не роняет сохранение сообщения.
        try:
            origin_fields = _extract_origin_fields(origin)
        except Exception:
            logger.warning(
                "SmartModule observer: origin fields extraction failed",
                exc_info=True)
            origin_fields = {}
        sender_chat_id = getattr(getattr(message, "sender_chat", None),
                                 "id", None)
        thread_id = getattr(message, "message_thread_id", None)
        media_group_id = getattr(message, "media_group_id", None)
        # MCA-19 Wave 2 (guard): идентификаторы — только настоящие int/str;
        # MagicMock-атрибуты (тестовые двойники сообщений) → честный None,
        # не мусор в SQL-binding (прод-сообщения — реальные aiogram-
        # объекты, поведение байт-в-байт).
        if not isinstance(sender_chat_id, int):
            sender_chat_id = None
        if not isinstance(thread_id, int):
            thread_id = None
        if not isinstance(media_group_id, str) or not media_group_id:
            media_group_id = None
        persist_started = time.monotonic()
        try:
            await message_identity.save_live_message(
                _db,
                user_id=user.id,
                chat_id=message.chat.id,
                text=text,
                caption=message.caption,
                timestamp=ingested_at,          # legacy-колонка = время записи
                sent_at=sent_at,                # дата события (Telegram)
                ingested_at=ingested_at,        # независимый write-clock
                media_type=media_type,
                author_name=author_name,
                is_forward=is_forward,
                forward_source=(forward_source or "")[:_FORWARD_SOURCE_MAX_CHARS],
                tg_message_id=message.message_id,   # Epic 50 (58.7)
                media_ref=_media_ref(message, media_type),
                reply_to_id=reply_to_id,
                reply_to_author_id=reply_author_id,
                quote_text=quote_fields["quote_text"],
                quote_author_id=quote_fields["quote_author_id"],
                quote_position=quote_fields["quote_position"],
                quote_is_manual=quote_fields["quote_is_manual"],
                quote_entities=quote_fields["quote_entities"],
                forward_author_id=forward_author_id,
                sender_chat_id=sender_chat_id,
                thread_id=thread_id,
                media_group_id=media_group_id,
                **origin_fields,
            )
        except Exception:
            logger.warning(
                "SmartModule observer: save failed | chat=%s user=%s",
                message.chat.id, user.id, exc_info=True,
            )
            # MCA-17 (`ingestion.live`): терминальный failed persist.
            # R17: только id/длительность; тексты сообщений не переносятся.
            _emit_ingest(
                "ingestion_live", "failed", level="WARN",
                chat_id=message.chat.id, message_id=message.message_id,
                duration_ms=int((time.monotonic() - persist_started) * 1000))
        else:
            # MCA-17 (`ingestion.live`): ровно 1 терминальный emit на
            # сообщение ПОСЛЕ успешного persist (fail-open, дешёвый).
            _emit_ingest(
                "ingestion_live", "success",
                chat_id=message.chat.id, message_id=message.message_id,
                duration_ms=int((time.monotonic() - persist_started) * 1000))
            # QND-NONDET §2 (owner corrective 2026-11-10): событийный сигнал
            # ТОЧКИ ЖИВОГО СООБЩЕНИЯ. Это не сканер текста и не второй
            # Observer: durable-метка `scan_requested_at` + немедленный запуск
            # СУЩЕСТВУЮЩЕГО observe_tick(trigger="event", only_chat=…).
            # Fail-open: приём сообщений не зависит от инициативы.
            try:
                from services import semantic_schedule as _sched
                await _sched.request_event(
                    _db, chat_id=message.chat.id, reason="live_message",
                    now=ingested_at)
            except Exception:
                logger.warning(
                    "SmartModule observer: event signal failed | chat=%s",
                    message.chat.id, exc_info=True)
        # MCA-19 (блок A): канонический реестр активов входящих изображений
        # (фото/документ-изображение/стикер; альбом — каждый item + общая
        # media_group_id). Гейт — env-мастер K1; fail-open (не роняет приём).
        # MCA-19 Wave 2 (блок C, D18): ПОСЛЕ реестра/записи сообщения —
        # durable-джобы автоочереди (порядок инверсии недопустим). Гейты
        # enqueue — K1+K2+requested; fail-open.
        try:
            from services import mca_vision
            _asset_ids = await mca_vision.register_intake_assets(
                _db, message, message_row_id=None)
            await mca_vision.enqueue_intake_jobs(_db, message, _asset_ids)
        except Exception:
            logger.warning(
                "SmartModule observer: intake assets failed | chat=%s",
                message.chat.id, exc_info=True,
            )
    except Exception:
        logger.warning("SmartModule observer: unexpected error", exc_info=True)
    return UNHANDLED


@summary_observer_router.edited_message()
async def summary_observer_edited(message: types.Message):
    """MCA-03 (T-3788, ADR-1027-4 D5): правка сообщения человеком → новая
    версия. Kill-switch OFF (`MCA_MESSAGE_REVISION_TRACKING_ENABLED=false`) →
    no-op (паритет baseline: версий нет). Всегда UNHANDLED — не перехватываем
    чужие edited-хендлеры (напр. bot_replies в direct_chat).
    F5 (§18H(4)): мастер-флаг Summary — runtime-гейт на входе."""
    if not _summary_enabled():
        return UNHANDLED
    try:
        if _db is None or message.from_user is None:
            return UNHANDLED
        if _bot_id is not None and message.from_user.id == _bot_id:
            return UNHANDLED
        text = message.text or message.caption
        if text and text.lstrip().startswith("/summary"):
            return UNHANDLED
        edited_at = None
        try:
            if isinstance(message.edit_date, datetime.datetime):
                edited_at = int(message.edit_date.timestamp())
        except (AttributeError, OverflowError, OSError, ValueError):
            edited_at = None
        await message_identity.record_edit(
            _db, chat_id=message.chat.id, tg_message_id=message.message_id,
            text=text, caption=message.caption, edited_at=edited_at)
    except Exception:
        logger.warning("SmartModule observer: edited handler error",
                       exc_info=True)
    return UNHANDLED


# ── 0b. /summary command ─────────────────────────────────────

async def _safe_send(bot: Bot | None, chat_id: int, text: str) -> None:
    """B6: UX-отправка; отказ не должен ронять хендлер.

    Bot берётся из DI хендлера (не из _generator.bot) — работает и при
    _generator is None (замечание PM к T-193). Authorial/protected contract
    comes only from the source object (ProtectedText metadata), never from
    matching the text against the phrase pool.
    """
    if bot is None:
        logger.warning("[/summary] no bot available to send | chat_id=%s", chat_id)
        return
    try:
        try:
            from services import prompt_composer as _pc
            protected = tuple(getattr(text, "protected", ()) or ())
            text = await _pc.authorial_template(
                chat_id=chat_id, template=text,
                instruction=("Передай короткую реплику о саммари в "
                             "действующей роли, сохранив смысл."),
                situation=str(text), protected=protected,
                task_id="summary.l2")
        except Exception:
            pass
        await bot.send_message(chat_id, text)
    except Exception:
        logger.exception("[/summary] failed to send | chat_id=%s", chat_id)


async def _delete_command(message: types.Message) -> None:
    """B7: удалить команду из чата. Отказ (нет delete_messages в группе) — WARNING, не падение."""
    try:
        await message.delete()
        logger.info(
            "[/summary] command deleted | chat=%s msg=%s",
            message.chat.id, message.message_id,
        )
    except Exception as exc:
        # Epic 64: без exc_info — трейсбек aiogram в лог не нужен,
        # причина детерминирована (нет прав / старше 48ч).
        logger.warning(
            "[/summary] command delete failed (%s) | chat=%s msg=%s",
            type(exc).__name__, message.chat.id, message.message_id,
        )


def _summary_user_denial(user_id: int) -> str:
    """D94 viewer gate shared by handler and capability truth.

    Returns ``""`` when allowed, ``"admin_only"`` or ``"allowlist"``
    (same order/semantics as the original cmd_summary checks).
    """
    admin_only = bool(hot.get("flags.summary_admin_only",
                              settings.SUMMARY_ADMIN_ONLY))
    if admin_only and int(user_id) != int(settings.ADMIN_USER_ID):
        return "admin_only"
    allowed = hot.get("reactions.allowed_summary_ids",
                      settings.ALLOWED_SUMMARY_IDS)
    if not admin_only and allowed and int(user_id) not in {
            int(x) for x in allowed}:
        return "allowlist"
    return ""


async def command_available(chat_id=None, viewer_user_id=None):
    """Canonical /summary gate for the capability projection."""
    if chat_id is None:
        return False, "chat_missing", ""
    if not await _summary_allowed_for_chat(int(chat_id)):
        return False, "summary_disabled", "summary_gate_closed"
    if viewer_user_id is not None:
        denial = _summary_user_denial(int(viewer_user_id))
        if denial == "admin_only":
            return False, "summary_admin_only", "viewer_not_admin"
        if denial == "allowlist":
            return False, "summary_not_allowed", "viewer_not_in_allowlist"
    if _generator is None:
        return (False, "summary_generator_unavailable",
                "generator_not_initialized")
    return True, "", ""


@summary_router.message(Command("summary"))
async def cmd_summary(message: types.Message, bot: Bot = None):
    """Manual summary trigger (R9/D62). Delete → ack → pipeline (D81/B1/B2).

    F5 (§18H(4)): мастер-флаг — runtime-гейт ДО admin-проверок; OFF →
    UNHANDLED (паритет «роутер не зарегистрирован»: пропагация живёт).
    B06.1: гейт per-chat (emergency → explicit chat override для групп →
    global default)."""
    if not await _summary_allowed_for_chat(message.chat.id):
        return UNHANDLED
    user_id = message.from_user.id if message.from_user else 0
    # D94 (Epic 31): порядок проверок — SUMMARY_ADMIN_ONLY → ALLOWED_SUMMARY_IDS.
    # true  → разрешён ТОЛЬКО ADMIN_USER_ID (ALLOWED_SUMMARY_IDS игнорируется);
    # false → старая логика: пусто = всем, список = только перечисленным.
    # Denied — silent absorb (R9/D62): не удаляем, не отвечаем, только INFO-лог.
    denial = _summary_user_denial(user_id)
    if denial == "admin_only":
        logger.info("[/summary] denied | user=%s (SUMMARY_ADMIN_ONLY)", user_id)
        return
    if denial == "allowlist":
        logger.info("[/summary] denied | user=%s not in ALLOWED_SUMMARY_IDS", user_id)
        return
    if _generator is None:
        # B6: страховка вайринга — пользователь должен получить ответ
        logger.warning("[/summary] SummaryGenerator not initialized — skipping")
        from services.prompt_composer import ProtectedText as _PT
        await _safe_send(bot, message.chat.id, _PT(
            _UX_NOT_READY, protected=(_UX_NOT_READY,)))
        return
    logger.info("[/summary] triggered | chat=%s user=%s", message.chat.id, user_id)
    # Epic 65: «/summary про X» → фокус-тема (до 200 симв.), None = обычное саммари.
    focus = None
    raw_text = (message.text or "").strip()
    if raw_text.lower().startswith("/summary"):
        rest = raw_text[len("/summary"):]
        if rest.startswith("@"):                       # /summary@botname …
            _, _, rest = rest.partition(" ")
        rest = rest.strip()
        if rest:
            focus = rest[:200]
            logger.info("[/summary] focus | chat=%s | len=%d", message.chat.id, len(focus))
    await _delete_command(message)                                 # D81: удалить СРАЗУ, ДО ack
    from services.prompt_composer import ProtectedText as _PT
    await _safe_send(bot, message.chat.id, _PT(
        random.choice(_UX_ACK_VARIANTS), authorial=True))   # B1/D82: ack из пула
    logger.info("[/summary] ack sent | chat=%s", message.chat.id)
    # Раунд 10.23 (F1, ADR-1023-1; R1023F1-04): Telegram id команды передаётся
    # в контракт для симметрии. ВАЖНО: команда `/summary` observer'ом НЕ
    # сохраняется (B9: команды — не контент чата), поэтому её tg_message_id
    # никогда не совпадёт с smart_messages.tg_message_id → для саммари маркер
    # НЕДОСТИЖИМ (всегда legacy-путь, без маркера). Это известное ограничение
    # зафиксировано в spec §9; отдельный носитель триггера саммари — вне F1.
    await _generator.generate_and_send(
        message.chat.id, manual=True, focus=focus,
        trigger_message_id=message.message_id)  # B2
    return
