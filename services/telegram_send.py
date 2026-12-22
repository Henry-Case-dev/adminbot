"""F6 (T-2065, ADR-1022-6 §2.2) — обёртки отправки в Telegram (egress).

Любой модель-сгенерированный текст перед ``send``/``edit`` проходит
``services.outgoing_guard.sanitize_outgoing`` (режет технические теги).
Обёртки — единый chokepoint egress; ``SEND_POINTS`` — реестр точек,
переведённых на обёртки (тест покрытия сверяет реестр со сканом кода).
Caption-точки (``send_caption``/``edit_caption``) — вне контура egress:
подписи к медиа формируются без модели и в реестр/скан не входят.

MAC-S4-172 (egress): перед ``sanitize_outgoing`` текст проходит существующий
R17-санитайзер журнала ``services.log_ring.sanitize`` — тот же, которым
``handlers/youtube.py`` уже чистит текст ошибки провайдера перед показом в
чате. Второго санитайзера нет: чат и лог-канал решают задачу одной функцией
(значения секретов каталога, Bearer/Basic, префиксные ключи, креды в URI).
Порядок важен: маска секрета — ДО вырезания технических тегов, иначе
``sanitize_outgoing`` может разрезать секрет и маска перестанет совпадать.
Структурные точки из ``SEND_ALLOWLIST`` (статические UX-фразы, медиа, ASR,
админ-канон) этот chokepoint не используют — там нет модель-сгенерированного
текста, кроме ``handlers/youtube.py``, который уже вызывает ``sanitize``.

Рубильник ``TELEGRAM_SEND_GUARD_ENABLED`` (env-only, default ON): OFF →
обёртки ведут себя как прямой вызов (байт-в-байт 10.21).
"""
from __future__ import annotations

import contextlib
import contextvars
import html as _html
import logging
import re
from typing import Any

from config.settings import settings
from services.log_ring import sanitize as _sanitize_secrets
from services.outgoing_guard import sanitize_outgoing

logger = logging.getLogger(__name__)

# Раунд 10.23 (F6, ADR-1023-6): id вложения-обложки Article. Используется в
# `InputRichMessageMedia(id=…)` и ссылке `<img src="tg://photo?id=…">`.
SUMMARY_COVER_MEDIA_ID = "summary_cover"

# Структурные маркеры rich-контента (Сценарий Б: Markdown/HTML/таблицы).
_MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+\S", re.MULTILINE)
_MD_FENCE_RE = re.compile(r"^\s*```", re.MULTILINE)
_HTML_BLOCK_RE = re.compile(
    r"<(?:table|thead|tbody|tr|td|th|h[1-6]|ul|ol|li|div|blockquote|pre)\b",
    re.IGNORECASE,
)

# Реестр send-точек, переведённых на обёртки: модуль → имена функций.
# Тест покрытия (`tests/test_outgoing_guard_round1022.py`) сверяет реестр с
# реальными вызовами `send_message`/`edit_text` в исходниках.
SEND_POINTS: dict[str, tuple[str, ...]] = {
    "services/smartmodule_utils.py": ("_send_once",),
    "services/summary_generator.py": (
        "_send_streaming", "_send_chunked", "_send_one_chunk", "_send_ux",
        "send_rich_message",
    ),
}

# Точки, которые НЕ проходят guard осознанно: статические/UX/медиа-строки без
# модель-сгенерированного текста (allowlist с обоснованием).
SEND_ALLOWLIST: dict[str, str] = {
    "handlers/slava_presence.py": "статичное приветствие участника",
    "handlers/video_download.py": "UX-фразы прогресса и ошибок видео",
    "handlers/summary.py": "UX-фраза busy/ошибки",
    "services/dead_page_relay.py": "реле-текст готового поста (источник: канал)",
    "services/media_send.py": "медиа-отправка без LLM-текста",
    "services/mimic_relay.py": "релей фиксированных фраз мимикрии",
    "services/nostalgia_worker.py": "детерминированная справка ностальгии",
    "services/progress_reporter.py": "UX-прогресс Long Task",
    # Раунд 10.22 (ревью, Low): расширенный скан `_SEND_RE`
    # (`*.reply(`/`*.answer(`) — сервисные/UX-ответы вне Stage-2 System 2.
    "handlers/admin_commands.py": "админ-команды: служебные/реле-ответы",
    "handlers/dead_page_delete.py": "UX-подтверждение удаления dead-page",
    "handlers/debug_config.py": "диагностический вывод конфига (admin-only)",
    "handlers/menu.py": "текст главного WebApp-меню",
    # S10.22-3: обоснование уточнено — здесь не только UX-фразы, но и результат
    # ASR (`_process`): это НЕ текст Stage-2 LLM. Транскрипт экранируется
    # `html.escape` перед отправкой (`parse_mode=HTML`), поэтому raw-теги
    # `<thought>` недостижимы как разметка; латинские ID-маркеры `fact:`/`msg:`
    # в русскоязычном ASR не порождаются.
    "handlers/voice_transcription.py": (
        "UX-фразы + ASR-транскрипт (не Stage-2 LLM; html.escape)"),
    "services/summary_throttling.py": "UX-фраза busy саммари",
    "handlers/alan.py": "персона-триггер: фиксированный реле-текст",
    "handlers/kostik.py": "персона-триггер: фиксированный реле-текст",
    "handlers/slavik.py": "персона-триггер: фиксированный реле-текст",
    "handlers/vasya.py": "персона-триггер: фиксированный реле-текст",
    "handlers/war_alert.py": "персона-триггер: фиксированный реле-текст",
    # Раунд 10.23 (F5, ADR-1023-5 §D6): сгенерированное изображение —
    # байты без LLM-текста (подписи нет), в Telegram не уходит keyed-URL.
    "services/image_generation.py": "сгенерированное изображение, байты без LLM-текста",
    # Раунд 10.23 (F6, ADR-1023-6 §Decision 6): rich-точка `bot.send_rich_message`
    # в Справке — текст админ-канон/PG (не Stage-2 LLM-текст), правится только
    # `/edit_info`; rich-текст саммари идёт через обёртку `send_rich_message`.
    "handlers/info.py": "текст справки — админ-канон/PG, не Stage-2 LLM",
    # MCA-23 (Wave 3, §Delivery Router) + SD172-R1-F01 (review r1): модуль
    # ссылается на send-примитивы ТОЛЬКО через обёртки chokepoint'а —
    # rich-ветка `_tg_send.send_rich_message`, plain/safe-HTML и отложенный
    # resume-ответ (`resume_deferred_evidence`) — `_tg_send.send_text`. В
    # SEND_POINTS не регистрируется: нулевое matches ломает
    # `test_migrated_modules_have_no_bare_sends` (в тексте модуля остаются
    # имена обёрток). Голых send-примитивов быть не должно — это проверяет
    # `SEND_ALLOWLIST_NO_BARE_SENDS` (F01: прежняя формулировка «bare-send'ов
    # нет» была неверной ровно на resume-пути и скрывала bypass).
    "services/direct_chat_service.py": (
        "все отправки — через обёртки chokepoint'а (_tg_send.send_rich_message/"
        "send_text); голых send-примитивов нет — строгий контроль в "
        "SEND_ALLOWLIST_NO_BARE_SENDS"),
}


#: Импорт-алиасы chokepoint'а у потребителей: ``alias.method(`` — это УЖЕ
#: обёртка (egress-контур), а не голый send-примитив aiogram.
WRAPPER_ALIASES: tuple[str, ...] = (
    "telegram_send", "_tg_send", "_telegram_send",
)


#: Allowlist-модули, в которых ПРЯМЫХ send-примитивов быть НЕ должно.
#:
#: Попадание в ``SEND_ALLOWLIST`` — не индульгенция: модуль может ссылаться
#: на примитивы только через обёртки (``_tg_send.send_text(...)``), и любой
#: голый ``bot.send_message(...)`` — регресс egress. SD172-R1-F01: именно так
#: ``resume_deferred_evidence`` доставлял модель-текст мимо маски, и тест
#: покрытия этого не видел, потому что allowlist глушил весь модуль.
SEND_ALLOWLIST_NO_BARE_SENDS: frozenset[str] = frozenset({
    "services/direct_chat_service.py",
})


#: Delivery provenance channel: structured kind/segments attached by the
#: producer to the delivered text and carried through the existing sender
#: boundary into the transport/test delivery record (no text inference needed).
class DeliveryText(str):
    delivery_meta: dict

    def __new__(cls, value: str, *, delivery_meta: dict | None = None):
        obj = super().__new__(cls, str(value))
        obj.delivery_meta = dict(delivery_meta or {})
        return obj


_CURRENT_DELIVERY_META: contextvars.ContextVar[dict | None] = (
    contextvars.ContextVar("adminbot_delivery_meta", default=None))


def current_delivery_meta() -> dict | None:
    meta = _CURRENT_DELIVERY_META.get()
    return dict(meta) if meta else None


@contextlib.contextmanager
def delivery_meta_scope(meta: dict | None):
    if not meta:
        yield
        return
    token = _CURRENT_DELIVERY_META.set(dict(meta))
    try:
        yield
    finally:
        _CURRENT_DELIVERY_META.reset(token)


def delivery_meta_of(text, explicit: dict | None = None) -> dict | None:
    if explicit:
        return dict(explicit)
    meta = getattr(text, "delivery_meta", None)
    return dict(meta) if meta else None


def slice_delivery_meta(meta: dict | None, start: int, end: int
                        ) -> dict | None:
    """Project full-text delivery spans onto one delivered chunk."""
    if not meta:
        return None
    out = {k: v for k, v in meta.items() if k != "segments"}
    segments = meta.get("segments")
    if not isinstance(segments, (list, tuple)):
        return out
    projected = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        try:
            a = int(seg.get("start"))
            b = int(seg.get("end"))
        except (TypeError, ValueError):
            continue
        lo, hi = max(a, start), min(b, end)
        if hi <= lo:
            continue
        projected.append({
            "kind": str(seg.get("kind") or "authorial"),
            "start": lo - start,
            "end": hi - start,
        })
    out["segments"] = projected
    return out


def _guard_enabled() -> bool:
    return bool(getattr(settings, "TELEGRAM_SEND_GUARD_ENABLED", True))


def _maybe_sanitize(text: str) -> str:
    """R17-маска секретов, затем вырезание технических тегов.

    ``log_ring.sanitize`` никогда не бросает и при отсутствии секретов
    возвращает вход байт-в-байт, поэтому обычный текст не меняется.
    """
    meta = delivery_meta_of(text)
    if not _guard_enabled():
        return text
    clean = sanitize_outgoing(_sanitize_secrets(text))
    if meta and not isinstance(clean, DeliveryText):
        return DeliveryText(clean, delivery_meta=meta)
    return clean


def sanitize_outgoing_text(text: str) -> str:
    """Public egress text guard (secrets + technical tags), same pipeline."""
    return _maybe_sanitize(str(text or ""))


async def send_text(bot, chat_id: int, text: str, *, receipt=None,
                    **kwargs: Any):
    """``sanitize_outgoing`` → ``bot.send_message``.

    ``receipt`` (optional ``SendReceipt`` sink) captures the actual sent
    message id and whether Telegram applied ``reply_to_message_id``.
    """
    from services.outgoing_delivery_links import observe_sent_message
    requested_reply = kwargs.get("reply_to_message_id")
    meta = delivery_meta_of(text)
    with delivery_meta_scope(meta):
        sent = await bot.send_message(chat_id, _maybe_sanitize(text), **kwargs)
    observe_sent_message(receipt, sent,
                         requested_reply_to=requested_reply)
    return sent


async def edit_text_safe(message, text: str, **kwargs: Any):
    """``sanitize_outgoing`` → ``message.edit_text``."""
    meta = delivery_meta_of(text)
    with delivery_meta_scope(meta):
        return await message.edit_text(_maybe_sanitize(text), **kwargs)


async def send_photo(bot, chat_id: int, photo, **kwargs: Any):
    """Раунд 10.23 (F5, ADR-1023-5 §D6) — отправка изображения-файла.

    Тонкая обёртка egress для сгенерированного изображения: подписи нет
    (LLM-текст в ``sendPhoto`` не уходит), поэтому guard не применяется —
    точка зарегистрирована в ``SEND_ALLOWLIST`` с обоснованием. ``photo`` —
    ``BufferedInputFile`` (байты из памяти): keyed-URL провайдера в Telegram
    не передаётся.
    """
    return await bot.send_photo(chat_id, photo, **kwargs)


def media_message_id(message) -> int | None:
    """Реальный ``message_id`` медиа-отправки (без выдуманного id).

    Транспорт отдаёт aiogram ``Message``; тестовые/простые транспорты могут
    отдать int или dict. Нераспознанное — ``None`` (честный unknown, а не 0).
    """
    if isinstance(message, bool):
        return None
    if isinstance(message, int):
        return message if message > 0 else None
    if isinstance(message, dict):
        value = message.get("message_id")
    else:
        value = getattr(message, "message_id", None)
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


async def send_photo_with_id(bot, chat_id: int, photo, **kwargs: Any
                             ) -> int | None:
    """Медиа-отправка, возвращающая РЕАЛЬНЫЙ ``message_id``.

    Обёртка над тем же ``send_photo`` (единый egress-контур); сбой отправки
    пробрасывается как раньше. ``None`` — транспорт не подтвердил id.
    """
    return media_message_id(await send_photo(bot, chat_id, photo, **kwargs))


# ── Раунд 10.23 (F6, ADR-1023-6 §Decision 4): Article (sendRichMessage) ─────

def looks_rich(text: str) -> bool:
    """Есть ли структурная rich-разметка (Markdown/HTML/таблицы).

    Публичный детектор: используется и оркестратором саммари для решения о
    даунгрейде rich→plain при фолбэке (review iter1, Medium-2)."""
    return _looks_rich(text)


def _looks_rich(text: str) -> bool:
    """Внутренний детектор структурной rich-разметки."""
    source = str(text or "")
    if not source:
        return False
    if (_HTML_BLOCK_RE.search(source) or _MD_HEADING_RE.search(source)
            or _MD_FENCE_RE.search(source)):
        return True
    try:                                  # единый детектор таблиц (F3)
        from services.negative_constraints import detect_plain_tables
        return detect_plain_tables(source)
    except Exception:                     # pragma: no cover - defensive
        return False


def _paragraphs_html(text: str) -> str:
    """Plain → ``<p>``-абзацы (``html.escape`` ПОСЛЕ sanitize)."""
    blocks = [block.strip() for block in str(text or "").split("\n\n")
              if block.strip()]
    return "".join("<p>{}</p>".format(_html.escape(block)) for block in blocks)


def build_cover_article_html(text: str, *,
                             cover_id: str = SUMMARY_COVER_MEDIA_ID) -> str:
    """Собрать HTML Article: обложка-ссылка + plain-абзацы.

    Порядок обязателен (инвариант 3): ``sanitize_outgoing`` ДО ``html.escape``,
    иначе технические теги станут сущностями и не вырежутся. Обложка
    ссылается как ``<img src="tg://photo?id=…">`` (резолвится через
    ``InputRichMessage.media``).
    """
    clean = _maybe_sanitize(text)
    body = _paragraphs_html(clean)
    if cover_id:
        return '<img src="tg://photo?id={}">'.format(cover_id) + body
    return body


def build_cover_media(photo_source, *,
                      cover_id: str = SUMMARY_COVER_MEDIA_ID):
    """Вложение Article из локального файла/байтов (F5 ``generate_image`` → путь).

    В Telegram уходят БАЙТЫ (``BufferedInputFile``), а не URL провайдера —
    keyed-URL не покидает сервер (R17)."""
    from aiogram.types import (
        BufferedInputFile,
        InputMediaPhoto,
        InputRichMessageMedia,
    )
    if isinstance(photo_source, (bytes, bytearray)):
        data = bytes(photo_source)
    else:
        with open(photo_source, "rb") as handle:
            data = handle.read()
    return InputRichMessageMedia(
        id=cover_id,
        media=InputMediaPhoto(
            media=BufferedInputFile(data, filename="summary_cover.jpg")))


async def send_rich_message(bot, chat_id: int, text: str, *, media=None,
                            cover_id: str | None = None,
                            content_format: str = "auto", receipt=None,
                            **kwargs: Any):
    """Egress-обёртка rich-канала (``sendRichMessage``, Bot API 10.1+).

    ``content_format="auto"`` (default) — прежнее поведение байт-в-байт:
    plain-источник проходит ``sanitize_outgoing`` ДО сборки HTML (инвариант 3),
    plain-текст → ``InputRichMessage(html=…, media=…)`` с ``<p>``-абзацами и
    обложкой; rich-контент (Markdown/HTML/таблицы) → ``InputRichMessage(
    markdown=…)``. ``content_format="html"`` (S5/ADR-1026-7 D2) — источник есть
    УЖЕ готовый Rich HTML серверного форматтера (``summary_article_formatter``):
    отправляется как ``html`` без авто-детектора ``_looks_rich`` (который принял
    бы ``<h1`` за markdown). Заполняется РОВНО одно из ``html``/``markdown``.

    ``content_format="markdown"`` (SMART P0 checkup, 16.11.2026) — аддитивная
    ветка: источник уже Markdown (отчёт чекапа). Авто-детектор и HTML-сборка
    не применяются, markdown-движка/converter'а нет — та же sanitize-граница.
    """
    from aiogram.types import InputRichMessage
    clean = _maybe_sanitize(text)
    media_list = list(media) if media else None
    if content_format == "html":
        rich = InputRichMessage(html=clean, media=media_list)
    elif content_format == "markdown":
        body = clean
        if cover_id:
            body = '![summary cover](tg://photo?id={})\n\n{}'.format(
                cover_id, body)
        rich = InputRichMessage(markdown=body, media=media_list)
    elif _looks_rich(clean):
        # review iter1 (High-1): в markdown-режиме обложка — Markdown-ссылка
        # на вложение (`![alt](tg://photo?id=…)`), а НЕ сырой HTML `<img>`:
        # HTML-форма документирована только для `html`-режима.
        body = clean
        if cover_id:
            body = '![summary cover](tg://photo?id={})\n\n{}'.format(
                cover_id, body)
        rich = InputRichMessage(markdown=body, media=media_list)
    else:
        html = build_cover_article_html(clean, cover_id=cover_id or "")
        rich = InputRichMessage(html=html, media=media_list)
    requested_reply = kwargs.get("reply_to_message_id")
    meta = delivery_meta_of(text)
    with delivery_meta_scope(meta):
        sent = await bot.send_rich_message(chat_id, rich, **kwargs)
    from services.outgoing_delivery_links import (
        mark_channel_without_reply, observe_sent_message,
    )
    if receipt is not None:
        if receipt.channel is None or receipt.channel == "":
            receipt.channel = "rich"
        if requested_reply is not None:
            observe_sent_message(receipt, sent,
                                 requested_reply_to=requested_reply)
        else:
            mark_channel_without_reply(
                receipt,
                "rich_no_reply" if receipt.requested_reply_to else "")
    return sent
