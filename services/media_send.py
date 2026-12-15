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


async def send_media_asset(bot, chat_id: int, *, content: bytes | None = None,
                           path: Path | None = None, mime: str = "",
                           kind: str = "", filename: str = "",
                           reply_to: int | None = None,
                           caption: str | None = None):
    """Отправить произвольный медиа-файл через канонический Bot API-контур.

    Возвращает ответ транспорта (aiogram ``Message``/аналог). Тип выбирается
    по фактическому mime/kind; видео идёт со streaming и фолбэком в документ.
    Текст подписи проходит единый egress-санитайзер ``telegram_send``.
    """
    from aiogram.types import BufferedInputFile, FSInputFile
    from services import telegram_send as _tg_send

    if content is not None:
        source = BufferedInputFile(bytes(content),
                                   filename=filename or "file")
    elif path is not None:
        source = FSInputFile(str(Path(path)))
    else:
        raise ValueError("media content or path is required")
    mime_l = str(mime or "").strip().lower()
    kind_l = str(kind or "").strip().lower()
    kwargs = {}
    if reply_to:
        kwargs["reply_to_message_id"] = int(reply_to)
    if caption:
        clean_caption = _tg_send.sanitize_outgoing_text(caption)
        if clean_caption:
            kwargs["caption"] = clean_caption
    if kind_l == "photo" or mime_l.startswith("image/"):
        return await bot.send_photo(chat_id, source, **kwargs)
    if kind_l == "voice":
        return await bot.send_voice(chat_id, source, **kwargs)
    if kind_l == "video_note":
        sender = getattr(bot, "send_video_note", None)
        if callable(sender):
            try:
                note_kwargs = {}
                if reply_to:
                    note_kwargs["reply_to_message_id"] = int(reply_to)
                return await sender(chat_id, source, **note_kwargs)
            except TelegramBadRequest:
                pass
    if kind_l in ("video", "video_note") or mime_l.startswith("video/"):
        try:
            return await bot.send_video(chat_id, source,
                                        supports_streaming=True, **kwargs)
        except TelegramBadRequest:
            if content is not None:
                source = BufferedInputFile(bytes(content),
                                           filename=filename or "file")
            elif path is not None:
                source = FSInputFile(str(Path(path)))
            return await bot.send_document(chat_id, source, **kwargs)
    if kind_l == "animation" or mime_l == "image/gif":
        return await bot.send_animation(chat_id, source, **kwargs)
    if kind_l == "audio" or mime_l.startswith("audio/"):
        audio_kwargs = dict(kwargs)
        return await bot.send_audio(chat_id, source, **audio_kwargs)
    return await bot.send_document(chat_id, source, **kwargs)
