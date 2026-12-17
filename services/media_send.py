"""Раунд 10.15 (F8, T-1614/ADR-1015-3 §6) — общая отправка медиа-файла.

Тонкий враппер над существующим `handlers/video_download._send_file`
(FSInputFile + supports_streaming=True, реплай, фолбэк на документ) без
импорта хендлера в сервисный слой (риск layering §12). Используется
инструментом `download_media` (tool_router): бэкенд сам шлёт MP4 в Telegram,
а в LLM возвращается фиктивный `tool_response` (модель не «печатает» видео).

Файл НЕ удаляется здесь — очистку делает вызывающий (finally).
"""
import logging
from pathlib import Path

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

logger = logging.getLogger(__name__)

# ── Единое меню качества (T-1679, раунд 10.17 F2; ревью-итер.1 M3) ──────────
# Fast-Track (`handlers/video_download.py`, callback `vd:`) и tool-путь
# (`services/tool_router.py`, callback `tdq:`) ДЕЛЯТ один построитель меню:
# раскладка/подписи/заголовок задаются здесь, поведение двух путей не дрейфует.
QUALITY_ROW_SIZE = 3
_QUALITY_PROMPT = "выбери качество:"


def build_quality_keyboard(qualities,
                           callback_prefix: str) -> InlineKeyboardMarkup:
    """Клавиатура «{h}p» рядами по `QUALITY_ROW_SIZE`.

    Кнопка: `text` = строка качества из probe (напр. `"1080p"`),
    `callback_data` = `f"{callback_prefix}{height}"` (напр. `vd:1080`/`tdq:1080`).
    """
    builder = InlineKeyboardBuilder()
    for quality in qualities:
        text = str(quality)
        builder.button(text=text, callback_data=f"{callback_prefix}{text[:-1]}")
    builder.adjust(QUALITY_ROW_SIZE)
    return builder.as_markup()


def quality_menu_text(title) -> str:
    """Заголовок меню: необязательный title (≤200) + «выбери качество:»."""
    header = f"{str(title)[:200]}\n\n" if title else ""
    return f"{header}{_QUALITY_PROMPT}"


async def send_quality_menu(bot, chat_id: int, *, reply_to, title, qualities,
                            callback_prefix: str) -> None:
    """Отправить меню качества реплаем на триггер (R17: без URL/текстов)."""
    await bot.send_message(
        chat_id,
        quality_menu_text(title),
        reply_markup=build_quality_keyboard(qualities, callback_prefix),
        reply_to_message_id=reply_to,
        disable_web_page_preview=True,
    )


async def send_media(bot, chat_id: int, path: Path,
                     reply_to: int | None = None,
                     caption: str | None = None) -> None:
    """Отправить файл в чат (видео со streaming; фолбэк — документ).

    R17: в логи — только chat_id/имя файла, без URL/подписи.
    """
    file = FSInputFile(str(Path(path).absolute()))
    try:
        if reply_to:
            await bot.send_video(chat_id, file, supports_streaming=True,
                                 caption=caption,
                                 reply_to_message_id=reply_to)
        else:
            await bot.send_video(chat_id, file, supports_streaming=True,
                                 caption=caption)
    except TelegramBadRequest:
        # таргет реплая исчез / тип не видео — шлём документом
        try:
            if reply_to:
                await bot.send_document(
                    chat_id, FSInputFile(str(Path(path).absolute())),
                    reply_to_message_id=reply_to, caption=caption)
            else:
                await bot.send_document(
                    chat_id, FSInputFile(str(Path(path).absolute())),
                    caption=caption)
        except TelegramBadRequest:
            await bot.send_document(chat_id,
                                    FSInputFile(str(Path(path).absolute())))
    logger.info("[media_send] sent | chat=%s", chat_id)


SUPPORTED_MEDIA_KINDS = frozenset({
    "photo", "document", "animation", "sticker", "voice", "video_note",
    "audio", "video",
})


def _infer_media_kind(mime_l: str) -> str:
    """Infer a delivery method from MIME only when explicit kind is absent."""
    if mime_l == "image/gif":
        return "animation"
    if mime_l.startswith("image/"):
        return "photo"
    if mime_l.startswith("video/"):
        return "video"
    if mime_l == "audio/ogg":
        return "voice"
    if mime_l.startswith("audio/"):
        return "audio"
    return "document"


_DELIVERY_EXT = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "video/mp4": ".mp4", "video/webm": ".webm",
    "audio/ogg": ".ogg", "audio/mpeg": ".mp3",
}


def _delivery_filename(filename: str, mime: str, delivery: str,
                       *, fallback: str = "") -> str:
    raw = Path(str(filename or fallback or "")).name.strip()
    if delivery not in ("photo", "animation", "video", "audio", "voice"):
        return raw
    expected = _DELIVERY_EXT.get(str(mime or "").strip().lower(), "")
    if not expected:
        return raw
    suffix = Path(raw).suffix.lower()
    accepted = {expected}
    if expected == ".jpg":
        accepted.update({".jpeg", ".jpg"})
    if not raw:
        return "media" + expected
    if suffix not in accepted:
        stem = Path(raw).stem or "media"
        return stem + expected
    return raw


async def send_media_asset(bot, chat_id: int, *, content: bytes | None = None,
                           path: Path | None = None, mime: str = "",
                           kind: str = "", filename: str = "",
                           reply_to: int | None = None,
                           caption: str | None = None):
    """Отправить произвольный медиа-файл через канонический Bot API-контур.

    Возвращает ответ транспорта (aiogram ``Message``/аналог). Явно заданный
    ``kind`` имеет приоритет над MIME (документ-картинка, GIF-анимация, стикер
    и аудио/видео-документ не переклассифицируются). MIME используется только
    когда ``kind`` отсутствует; неизвестный MIME отправляется документом.
    Неизвестный явный kind — честная ошибка, а не подмена типа. Видео идёт со
    streaming и фолбэком в документ. Текст подписи проходит единый egress-
    санитайзер ``telegram_send`` (у sticker/video_note Telegram caption не
    поддерживает).
    """
    from aiogram.types import BufferedInputFile, FSInputFile
    from services import telegram_send as _tg_send

    mime_l = str(mime or "").strip().lower()
    kind_l = str(kind or "").strip().lower()
    if kind_l and kind_l not in SUPPORTED_MEDIA_KINDS:
        raise ValueError(f"unsupported media kind: {kind_l}")
    delivery = kind_l or _infer_media_kind(mime_l)
    display_name = _delivery_filename(filename, mime_l, delivery,
                                      fallback=(Path(path).name
                                                if path is not None else ""))

    def _source():
        if content is not None:
            return BufferedInputFile(bytes(content),
                                     filename=display_name or "file")
        if path is not None:
            return FSInputFile(str(Path(path)),
                               filename=display_name or None)
        raise ValueError("media content or path is required")
    kwargs = {}
    if reply_to:
        kwargs["reply_to_message_id"] = int(reply_to)
    if caption:
        clean_caption = _tg_send.sanitize_outgoing_text(caption)
        if clean_caption:
            kwargs["caption"] = clean_caption
    if delivery == "photo":
        return await bot.send_photo(chat_id, _source(), **kwargs)
    if delivery == "document":
        return await bot.send_document(chat_id, _source(), **kwargs)
    if delivery == "animation":
        return await bot.send_animation(chat_id, _source(), **kwargs)
    if delivery == "voice":
        return await bot.send_voice(chat_id, _source(), **kwargs)
    if delivery == "audio":
        return await bot.send_audio(chat_id, _source(), **kwargs)
    if delivery == "sticker":
        sticker_kwargs = {key: value for key, value in kwargs.items()
                          if key != "caption"}
        return await bot.send_sticker(chat_id, _source(), **sticker_kwargs)
    if delivery == "video_note":
        note_kwargs = {key: value for key, value in kwargs.items()
                       if key != "caption"}
        try:
            return await bot.send_video_note(chat_id, _source(),
                                             **note_kwargs)
        except TelegramBadRequest:
            # Основной Bot API-метод недоступен для этого файла/чата:
            # честный фолбэк документом с сохранением подписи.
            return await bot.send_document(chat_id, _source(), **kwargs)
    # delivery == "video"
    try:
        return await bot.send_video(chat_id, _source(),
                                    supports_streaming=True, **kwargs)
    except TelegramBadRequest:
        return await bot.send_document(chat_id, _source(), **kwargs)
