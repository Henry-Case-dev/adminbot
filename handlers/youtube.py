"""Epic 37 — YouTube handler (R37-4, Section 46.9.1).
Роутер 0e (после 0d search, ДО 0:admin). Триггер: YT-триггер-фраза
(регистронезависимо, substring) + валидный YouTube-URL (D125-формы).
Reply-таргеты: успех/5.6/5.5 → target.message_id (ЦЕЛЕВОЕ: сценарий А —
message.reply_to_message, сценарий Б — сам message); троттлинг 5.1 →
message.message_id (ВЫЗОВ, D131-прецедент D107).

Bugfix 04.09.2026 (Часть 1, FR-1…FR-10): медиа-ветка — нативные TG-видео
(message.video / document video/* по mime/имени, включая репосты) с
триггером «транскрипт/че за видос/…», но БЕЗ YouTube-URL → VoiceTranscriber
(общий инстанс с voice, 0i) → «транскрипт» = сырой текст, остальные =
LLM-выжимка (канон prompts.youtube_system_prompt) + двойная инъекция памяти
(media_type='video', source_type='video_transcript'). YouTube-URL-ветка
(:85-107 и тело хендлера) — байт-в-байт, НЕ меняется.

Раунд 3 (T-688…T-694, spec 3.2/3.3/3.4/3.6): универсальный маршрутизатор
видео-запроса: (kind: youtube/direct_url/platform_url/native) ×
(mode: summary/transcript). Медиа-ветка получает мультимодальный каскад
L1/L2 по временному опубликованному URL (/media, services.media_share),
«транскрипт» оформляется как у кружков (HTML, 3.3), честная выжимка ТОЛЬКО
по транскрипту ≥ limits.video_summary_min_chars (иначе пул 5.13, БЕЗ RAG),
B8-фолбек отсутствующей строки smart_messages. Прямые ссылки и платформы
(tiktok/instagram/vk/…) — скачивание существующим VideoDownloader
(в тихую, quality 360) → публикация → L1/L2 → STT-фолбек. YouTube-URL-ветка
для mode=summary — байт-в-байт прежняя. Voice/video_note НЕ квалифицируются
(их обслуживает 0i).

Раунд 10.24 (F16, ADR-1024-17): YouTube-URL + mode=summary становится
«скачать видео → мультимодалка по опубликованному файлу → фолбэк субтитры»
(переиспользует native-инфру `_publish_and_cascade`); `summarize_cascade`
теперь L3-only. AMEND архивной границы (только эта ветка); transcript/native/
direct/platform — байт-в-байт.

Раунд 10.24 (F19, ADR-1024-20 §2.3/§4.6): команда «транскрипт» реплаем на
``voice``/``video_note`` принудительно повторяет транскрибацию (классификация
`kind="voice"`; ветка `kind=="voice"` → `voice_transcription.force_repeat_from_reply`).
Порядок роутеров `bot.py` не сдвигается; YouTube/direct/platform/native
`mode=transcript` — байт-в-байт (сырой транскрипт курсивом).
"""
import asyncio
import dataclasses
import logging
import os
import random
import re
import tempfile
from pathlib import Path

from aiogram import Bot, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.exceptions import TelegramBadRequest

from config.settings import settings
from handlers.media_common import (
    _resolve_author_from_user,
    _resolve_transcript_author,
    format_transcript_html,
    set_media_aliases,
    split_transcript_first,
    wrap_media_fact,
)
from services import hot_config as hot
from services import chat_clock
from services import media_share
from services import native_media
from services import command_prefix
from services import command_registry
from services import feature_gates
from services import video_intent
from services.llm_client import LLMBadResponseError, LLMError
from services.media_download import fetch_media_to_tmp
from services.persistent_throttling import (
    cooldown_refresh,
    cooldown_remaining,
    cooldown_touch,
    make_cooldown,
)
from services.smartmodule_concurrency import (
    get_smartmodule_concurrency_pool,
    smartmodule_wait_seconds,
)
from services.log_ring import sanitize as _sanitize_log
from services.smartmodule_phrases import (
    LLM_ERROR_PHRASES,
    COMMAND_NO_TARGET_PHRASES,
    SMARTMODULE_BUSY_PHRASES,
    VIDEO_INTENT_AMBIGUOUS_PHRASES,
    VIDEO_INTENT_EXPIRED_PHRASES,
    VIDEO_MEDIA_EMPTY_PHRASES,
    VIDEO_MEDIA_PROVIDER_TIMEOUT_PHRASES,
    VIDEO_MEDIA_TOO_LONG_PHRASES,
    VIDEO_MEDIA_UNAVAILABLE_PHRASES,
    VIDEO_NO_SPEECH_PHRASES,
    YOUTUBE_AGE_RESTRICTED_PHRASES,
    YOUTUBE_ERROR_PHRASES,
    YOUTUBE_RETRY_PHRASES,   # НОВОЕ (5.8, R41-2)
    video_too_big_phrase,    # round1025 (T-2468): единственный рендер {limit}
)
from services.smartmodule_throttling import CooldownTracker
from services.smartmodule_urls import extract_urls, extract_youtube_video_id
from services.smartmodule_utils import (
    _reply as _reply_raw,
    _send_once,
    react_moai,
    send_chunked_reply,
    throttle_phrase,
)
from services.summary_memory import fire_and_forget
from services.typing_manager import typing_active
from services.video_cascade_client import VideoLevelError
from services.youtube_transcript_engine import (
    YouTubeTranscriptUnavailableException,
)
from tools.video_downloader import (
    DownloadBusyError,
    DownloadError,
    DownloadTooBigError,
    DownloadUnavailableError,
    is_direct_media_url,
    is_platform_url,
)
from SmartModule.service import (
    EmptyTranscript,
    TranscriptionUnavailable,
    VoiceTranscriber,
)

logger = logging.getLogger(__name__)

def _protected_status_template(_pc, template):
    """Explicit source contract for short status/error phrases."""
    if isinstance(template, _pc.ProtectedText):
        return template
    base = str(template or "")
    return _pc.ProtectedText(base, protected=(base,))


async def _speak_template(chat_id: int, template: str, *,
                          instruction: str, situation: str = "") -> str:
    try:
        from services import prompt_composer as _pc
        llm = getattr(_service, "llm", None) if _service is not None else None
        return await _pc.authorial_template(
            chat_id=int(chat_id), llm=llm,
            template=_protected_status_template(_pc, template),
            instruction=instruction, situation=situation,
            task_id="youtube.summary")
    except Exception:
        return template


async def _reply(bot, chat_id: int, text: str,
                 reply_to_message_id: int | None = None) -> None:
    """Send short status/error phrase as an exact protected record."""
    try:
        from services import prompt_composer as _pc
        llm = getattr(_service, "llm", None) if _service is not None else None
        text = await _pc.authorial_template(
            chat_id=chat_id, llm=llm,
            template=_protected_status_template(_pc, text),
            instruction=("Передай короткую реплику в действующей роли, "
                         "сохранив смысл, факты, размеры и причину сообщения."),
            situation=str(text), task_id="youtube.summary")
    except Exception:
        pass
    return await _reply_raw(bot, chat_id, text, reply_to_message_id)


youtube_router = Router(name="youtube")

_service = None                                   # YoutubeSummarizerService (DI)
_cooldown = CooldownTracker(settings.YOUTUBE_COOLDOWN_SECONDS)

# ── Bugfix 04.09.2026 (Часть 1): DI медиа-ветки (общий VoiceTranscriber) ──
_media_transcriber: VoiceTranscriber | None = None   # ОБЩИЙ с voice (0i)
_media_memory = None
_media_db = None
_media_bot_id: int | None = None
# Раунд 3 (T-688): общий VideoDownloader (тот же инстанс, что у 4e «скачай» —
# один глобальный лок скачивания на процесс). Лёгкий, клиенты ленивые (D261).
_media_downloader = None

# Медиа-ветка: бюджет на скачивание TG-файла (NFR-4).
_FETCH_TIMEOUT = 120.0

# ── T-2464/T-2466 (ADR-1025-6 D2/D4): эффективный лимит размера по режиму
#    telegram-bot-api + R17-safe текст исключения для логов ──────────────
# Облачный Bot API отдаёт getFile только до 20 МБ; локальный режим (`--local`)
# — до 2000 МБ. ЕДИНЫЙ рубильник — `TELEGRAM_LOCAL`, и он читается ОБОИМИ
# сторонами из одного `.env`:
#   * контейнер `telegram-bot-api` — compose прокидывает `${TELEGRAM_LOCAL}`
#     (docker-compose.yml), образ транслирует ЛЮБОЕ непустое значение в
#     `--local` (docker-entrypoint.sh: append_flag_from_env);
#   * хостовый процесс бота (systemd admin_bot) — `config/settings`
#     (`load_dotenv`) кладёт `.env` в `os.environ`, а `os.getenv` ниже читается
#     при КАЖДОМ вызове (тесты/reload-friendly, как get_ytdlp_pot_provider).
# Семантика приложения ТОЧНО совпадает с семантикой образа:
#   непустое значение → local; не задано/пусто → cloud (20 МБ).
# ОТКАТ/ПЕРЕХОД В CLOUD (ADR-1025-6 D3): убрать/закомментировать
# `TELEGRAM_LOCAL` в `.env` и перезапустить ОБА (контейнер telegram-bot-api и
# admin_bot). НЕ ставить «0» — образ трактует любое непустое значение как
# `--local`, и приложение, по паритету, тоже уйдёт в local (рассинхрон
# «контейнер local / приложение cloud» исключён by design).
LOCAL_GETFILE_LIMIT_MB = 2000
CLOUD_GETFILE_LIMIT_MB = 20


def telegram_local_mode_enabled() -> bool:
    """True — telegram-bot-api в локальном режиме (getFile до 2000 МБ).

    Паритет с образом `aiogram/telegram-bot-api`: ЛЮБОЕ непустое значение
    `TELEGRAM_LOCAL` → local; не задано/пусто → cloud. Оба режима достижимы
    (мёртвых ветвей нет): env-сигнал единый для контейнера и хоста.

    Источник истины один — `services.local_bot_api.telegram_local_mode_enabled`
    (тот же адаптер использует транспорт медиа и диагностика); обёртка
    сохраняет прежнее публичное имя этого модуля.
    """
    from services.local_bot_api import telegram_local_mode_enabled as _detect
    return _detect()


def video_bot_api_mode() -> str:
    """`local` | `cloud` — режим для логов гейта (T-2464)."""
    return "local" if telegram_local_mode_enabled() else "cloud"


def _configured_video_max_size_mb() -> int:
    """Настроенный лимит STT-загрузки (МБ) — `limits.video_transcribe_max_size_mb`
    (дефолт 50). Применяется к ссылочным веткам (yt-dlp/cobalt — файл уже
    локальный, потолок задаёт STT-провайдер, а не Bot API getFile)."""
    return int(hot.get("limits.video_transcribe_max_size_mb",
                       settings.VIDEO_TRANSCRIBE_MAX_SIZE_MB))


def effective_video_max_size_mb() -> int:
    """Эффективный потолок размера НАТИВНОГО TG-файла (МБ) по режиму Bot API.

    local → конфиг (дефолт 50), но не выше LOCAL_GETFILE_LIMIT_MB; cloud → не
    выше CLOUD_GETFILE_LIMIT_MB (20). Для ссылочных веток — настроенный лимит
    (`_configured_video_max_size_mb`), Bot API там ни при чём.
    """
    ceiling = (LOCAL_GETFILE_LIMIT_MB if telegram_local_mode_enabled()
               else CLOUD_GETFILE_LIMIT_MB)
    return min(_configured_video_max_size_mb(), ceiling)


def _too_big_phrase(limit_mb: int) -> str:
    """Фраза 5.10 с ФАКТИЧЕСКИМ лимитом; тонкая обёртка над единственным
    рендером `video_too_big_phrase` (T-2468: литерал {limit} не утекает)."""
    return video_too_big_phrase(limit_mb)


def _safe_exc_text(exc: BaseException, *, limit: int = 200) -> str:
    """R17-safe текст исключения для логов (T-2466): str → repr при пустом
    (httpx.ReadTimeout: str пуст), маскировка секретов log_ring.sanitize,
    однострочно, с обрезкой. Никогда не бросает."""
    try:
        raw = str(exc) or repr(exc)
    except Exception:            # pragma: no cover — str/repr не должны падать
        return type(exc).__name__
    try:
        raw = _sanitize_log(raw)
    except Exception:            # pragma: no cover — sanitize уже не бросает
        pass
    raw = raw.replace("\n", " ").replace("\r", " ").strip()
    return raw[:limit] or type(exc).__name__


# Раунд 3 (3.2, T-690): субтитры YouTube для mode=transcript отдаются
# ЦЕЛИКОМ (SXR-C2: искусственный cap 20000 удалён; Telegram-чанкинг —
# существующий `_send_transcript_reply`/`send_chunked_reply`).
# Ссылочные ветки качают «в тихую» в 360p (без probe-меню 4e).
_URL_QUALITY = "360"
# Лейблы в мультимодальном запросе (R17: URL/подпись в логах НЕ светятся).
_LABEL_TG_FILE = "tg-file"
_LABEL_DIRECT = "direct-url"
_LABEL_PLATFORM = "platform-url"
# Раунд 10.24 (F16, ADR-1024-17): youtube+summary — файл, скачанный yt-dlp.
_LABEL_YT_URL = "youtube-file"

# §4.4 (review-fix F2): честная пометка к выжимке, построенной ТОЛЬКО по
# транскрипту (STT/аудио-дорожка). Без неё аудиоразбор выглядел как
# просмотренное видео. Одна строка, без имитации визуального анализа.
TRANSCRIPT_ONLY_NOTE = "разбор по аудиодорожке — визуально видео не смотрел"


# ── Раунд 10.24 (F16): «скачать → мультимодалка → фолбэк субтитры» ─────

def _yt_multimodal_enabled() -> bool:
    """Kill-switch env-only (default ON). OFF → A/B пропускаются, сразу L3."""
    return bool(getattr(settings, "YOUTUBE_MULTIMODAL_DOWNLOAD_ENABLED", True))


def _yt_multimodal_timeout() -> float:
    """Бюджет скачивания ветки (env-only, default 240с, clamp ≥ 30)."""
    raw = getattr(settings, "YOUTUBE_MULTIMODAL_DOWNLOAD_TIMEOUT_SECONDS", 240.0)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 240.0
    return max(value, 30.0)


def _yt_multimodal_allowed(chat_id: int) -> bool:
    """Поэтапная раскатка (env-allowlist): пусто = все чаты."""
    raw = str(getattr(settings, "YOUTUBE_MULTIMODAL_DOWNLOAD_CHAT_IDS", "") or "")
    if not raw.strip():
        return True
    allowed = {part.strip() for part in raw.split(",") if part.strip()}
    return str(chat_id) in allowed


def _yt_credentialed_enabled() -> bool:
    """Credentialed-уровень (UPD5): cookies/POT/resident-proxy разрешены."""
    return bool(getattr(settings, "YOUTUBE_CREDENTIALED_LEVEL_ENABLED", True))


def _log_yt_credentials_presence() -> None:
    """R17: только presence (set|empty) cookies/POT/proxy, без значений."""
    from config.settings import get_ytdlp_pot_provider
    cookies = str(getattr(settings, "YOUTUBE_COOKIES_FILE", "") or "").strip()
    proxy = str(getattr(settings, "YOUTUBE_TRANSCRIPT_PROXY_URL", "") or "").strip()
    pot = get_ytdlp_pot_provider()
    logger.info(
        "[youtube] credentialed level | enabled=%s | cookies=%s | pot=%s "
        "| proxy=%s",
        _yt_credentialed_enabled(),
        "set" if cookies else "empty",
        "set" if pot else "empty",
        "set" if proxy else "empty")


async def _download_youtube_silent(url: str, timeout: float) -> Path | None:
    """Тихое скачивание 360p для youtube+summary. None = не скачалось
    (WARNING, R17-safe: класс исключения + safe-reason, без URL). Юзеру
    фраз на этом шаге НЕ шлём — деградация на субтитровый фолбэк."""
    if _media_downloader is None:
        return None
    _log_yt_credentials_presence()
    try:
        return await asyncio.wait_for(
            _media_downloader.download(url, _URL_QUALITY), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("[youtube] multimodal download timeout (%.0fs)", timeout)
    except DownloadError as exc:
        # R17: только класс + safe-reason (никогда str(exc)/URL).
        logger.warning("[youtube] multimodal download failed | error=%s "
                       "reason=%s", type(exc).__name__,
                       getattr(exc, "reason", "-"))
    except Exception as exc:                       # неожиданное — тоже тихо
        logger.warning("[youtube] multimodal download unexpected | error=%s",
                       type(exc).__name__)
    return None



def setup_youtube(service, db=None) -> None:
    """DI: YoutubeSummarizerService. Вызывается из bot.py on_startup (46.10).
    Epic 60 (63.1): db + THROTTLE_PERSISTENT_ENABLED → персистентный кулдаун
    (throttle_state, scope='youtube')."""
    global _service, _cooldown
    _service = service
    _cooldown = make_cooldown(
        "youtube", settings.YOUTUBE_COOLDOWN_SECONDS, db)


def setup_youtube_video_media(transcriber, db=None, aliases=None,
                              memory=None, bot_id=None, downloader=None) -> None:
    """Bugfix 04.09.2026 (Часть 1): DI медиа-ветки (нативные TG-видео).
    transcriber — ОБЩИЙ инстанс VoiceTranscriber (общий семафор D295:
    голосовые/кружочки и видео не устраивают гонку за Groq Free Tier).
    Раунд 3 (T-688): downloader — общий VideoDownloader (создаётся в
    summary-блоке bot.py рядом с voice_service; ссылочные ветки 0e НЕ гейтятся
    flags.download_enabled — скачивание по ссылке для пересказа часть
    summary-функционала). Вызывается из bot.py on_startup ВНУТРИ summary-блока,
    порядок регистрации роутеров не меняется."""
    global _media_transcriber, _media_db, _media_memory, _media_bot_id
    global _media_downloader
    _media_transcriber = transcriber
    _media_db = db
    _media_memory = memory
    _media_bot_id = bot_id
    _media_downloader = downloader
    set_media_aliases(aliases)


def _has_video_target(text: str) -> bool:
    """URL, реально обслуживаемый видео-ветками (R10.15-11): YouTube-URL /
    прямая медиа-ссылка / известная платформа (тот же набор, что у
    `_classify_video_request`). Обычная веб-ссылка (напр. статья) целью
    youtube НЕ считается — иначе речь «…транскрипт…» с такой ссылкой
    консьюмится с ложным «а ссылку-то приложить?»."""
    for url in extract_urls(text):
        if extract_youtube_video_id(url) is not None:
            return True
        if is_direct_media_url(url):
            return True
        if is_platform_url(url):
            return True
    return False


def _command_body(message: types.Message) -> str | None:
    """Раунд 10.15 (F6, T-1595): остаток сообщения ПОСЛЕ обязательного префикса.

    None — префикса нет (bare-триггеры больше не работают → UNHANDLED)."""
    text = (message.text or message.caption or "").strip()
    tok, body = command_prefix.split_prefix(text)
    if tok is None:
        return None
    return body


def _triggered_body(message: types.Message) -> str | None:
    """САМОСТОЯТЕЛЬНАЯ youtube-команда; иначе None (НЕ консьюм).

    FINAL CONTRACT (owner, 2026-11-10): команда — это ВСЁ сообщение после
    обращения: обращение в начале + канонический триггер реестра в начале
    остатка (реестр уже сужен до ``транскрипт`` / ``че за видос``). Аргумент
    после триггера — ссылка (существующий путь ``_parse``).

    Удалены прежние послабления: триггер «в любом месте остатка» и
    «ссылка-первой» с обращением в середине строки. Они позволяли словам
    внутри прозы/цитаты выполнять команду, а наличие ссылки — запускать
    обработчик без явного поручения. Обычная речь с этими словами уходит в
    L1 (R10.15-3, P0-B §2/§7)."""
    # Пересланное/цитируемое — ЧУЖАЯ речь: тело пересланного сообщения не
    # выполняет команду (FINAL CONTRACT: «никогда как слова внутри прозы,
    # цитаты или пересланного сообщения»). Собственная ПОДПИСЬ к пересланному
    # медиа — слова отправителя, поэтому она командой остаётся.
    # `type` проверяется как строка: у настоящего forward_origin это литерал
    # ("channel"/"user"/…), а не произвольный объект-двойник.
    origin = getattr(message, "forward_origin", None)
    if isinstance(getattr(origin, "type", None), str) \
            and str(message.text or "").strip():
        return None
    body = _command_body(message)
    if body is None:
        return None
    if command_registry.matches_group("youtube", body):
        return body
    return None


def _make_retry_notifier(bot, chat_id, target_message_id):
    """R41-2/D156 + D298 (Epic 79): on_retry-замыкание для движка —
    токсичная фраза из 5.8 реплаем на ЦЕЛЕВОЕ сообщение (target.message_id),
    прецедент Reply-To 5.6/5.5. Антиспам: озвучиваем ТОЛЬКО первую
    промежуточную попытку (attempt=1); 2..4 молчат — итоговые успех/провал
    приходят одним сообщением и так.
    Best-effort: если таргет исчез (_reply бросит MessageToReplyNotFound) —
    каскад НЕ падает: движок глушит колбэк logger.exception (50.3)."""
    async def on_retry(attempt: int, max_attempts: int) -> None:
        if attempt > 1:
            return
        await _reply(bot, chat_id, random.choice(YOUTUBE_RETRY_PHRASES),
                     target_message_id)
    return on_retry


def _parse(message: types.Message) -> tuple[types.Message | None, str | None]:
    """→ (reply_target, video_id) | (None, None).
    Сценарий А: reply на сообщение с YT-URL → (reply_to_message, video_id);
    D126 (Q2): в replied-сообщении URL нет → fallback на URL в остатке вызова
    → (message, video_id) = сценарий Б; URL нигде нет → НЕ триггер.
    Сценарий Б: URL+триггер в остатке вызова (любой порядок/позиция).
    Раунд 10.15 (F6): обязательный префикс снимается ДО матча (bare → UNHANDLED)."""
    body = _triggered_body(message)
    if body is None:
        return None, None
    reply_target = message.reply_to_message
    if reply_target is not None:
        target_text = (reply_target.text or reply_target.caption or "")
        video_id = extract_youtube_video_id(target_text)
        if video_id is not None:
            return reply_target, video_id
        video_id = extract_youtube_video_id(body)   # D126: fallback на Б
        if video_id is not None:
            return message, video_id
        return None, None
    video_id = extract_youtube_video_id(body)
    if video_id is None:
        return None, None
    return message, video_id


# Раунд 10.24 (F14, ADR-1024-15 §2.3): ``_VideoMedia`` — алиас на общий
# ``native_media.NativeMedia`` (те же поля source/media/kind); квалификация и
# суффикс делегированы в ``services.native_media`` (семантика байт-в-байт).
_VideoMedia = native_media.NativeMedia
_document_is_video = native_media.document_is_video
_video_suffix = native_media.media_suffix


def _resolve_video_media(message: types.Message) -> _VideoMedia | None:
    """Триггер есть (substring, тот же _has_trigger) + НЕТ YouTube-URL (по
    классификатору это уже гарантировано вызывающим) + медиа «видео» на
    message ИЛИ reply_to_message → NativeMedia. ВАЖНО: voice/video_note/audio
    НИКОГДА не квалифицируются (0i их обслуживает). Собственное медиа вызова
    приоритетнее медиа реплая. Любое исключение → None (не ронять роутер).
    Форварды: aiogram кладёт вложение в те же поля (message.video +
    forward_origin) — репосты работают через ту же квалификацию.

    Раунд 10.24 (F14): семантика **байт-в-байт** прежней (без `_has_file_id`,
    без per-candidate catch) — строгий `resolve_reply_video` используется
    Fast-Track/эмиссией F13; здесь сохранён регресс-паритет ревизии ADR-15 §2.3.
    Квалификация документа делегирована `native_media.document_is_video`."""
    try:
        body = _triggered_body(message)
        if body is None:
            return None
        for candidate in (message, getattr(message, "reply_to_message", None)):
            if candidate is None:
                continue
            video = getattr(candidate, "video", None)
            if video is not None:
                return native_media.NativeMedia(
                    source=candidate, media=video, kind="video")
            document = getattr(candidate, "document", None)
            if document is not None and native_media.document_is_video(document):
                return native_media.NativeMedia(
                    source=candidate, media=document, kind="document")
        return None
    except Exception:
        logger.warning("[youtube] media resolve failed — UNHANDLED", exc_info=True)
        return None


def _resolve_voice_media(message: types.Message):
    """F19 (ADR-1024-20 §2.3/§4.6): сообщение-носитель ``voice``/``video_note``
    (своё приоритетнее реплая) либо None. Единый хелпер
    ``native_media.voice_media_message`` (тот же порядок использует
    ``voice_transcription.force_repeat_from_reply``)."""
    return native_media.voice_media_message(message)


def _media_transcribe_enabled() -> bool:
    """F19 kill-switch ``MEDIA_TRANSCRIBE_TOOL_ENABLED`` (env-only, default ON):
    инструмент ``transcribe_video`` + командный форс-повтор ГС/кружка."""
    return bool(getattr(settings, "MEDIA_TRANSCRIBE_TOOL_ENABLED", True))


async def _handle_voice_command(bot, message: types.Message) -> None:
    """F19 (ADR-1024-20 §2.3): «транскрипт» по voice/video_note — принудительный
    повтор STT. OFF-флаг или отсутствие цели → прежний нейтральный ответ
    ``COMMAND_NO_TARGET_PHRASES`` (порядок роутеров bot.py не сдвигается)."""
    if not _media_transcribe_enabled():
        await _reply(bot, message.chat.id,
                     random.choice(COMMAND_NO_TARGET_PHRASES),
                     message.message_id)
        return
    # Импорт на уровне функции — избегаем цикла youtube ↔ voice_transcription.
    from handlers.voice_transcription import (
        FORCE_REPEAT_NO_TARGET,
        force_repeat_from_reply,
    )
    try:
        result = await force_repeat_from_reply(bot, message)
    except Exception:
        logger.warning("[youtube] voice transcript repeat failed", exc_info=True)
        result = FORCE_REPEAT_NO_TARGET
    # Нейтральный ответ — ТОЛЬКО когда цели/сервиса не было. Деградация ASR
    # (result == handled) уже отправила свою фразу — второй ответ не шлём.
    if result == FORCE_REPEAT_NO_TARGET:
        await _reply(bot, message.chat.id,
                     random.choice(COMMAND_NO_TARGET_PHRASES),
                     message.message_id)


def _resolve_author(message: types.Message) -> str:
    """Автор лейбла расшифровки видео (форвард → источник, иначе from_user)."""
    return _resolve_transcript_author(message)


def _request_author(message: types.Message) -> str:
    """Раунд 3 (3.3): автор запроса для ссылочных kind (youtube/direct_url/
    platform_url) — каскад AliasResolver от from_user, БЕЗ «(переслал)»."""
    return _resolve_author_from_user(message.from_user)


# ── Раунд 3 (3.2, T-688): классификация видео-запроса ─────────────────

@dataclasses.dataclass(frozen=True)
class _VideoRequest:
    """Матрица kind × mode (FR-B3/FR-B4)."""
    kind: str            # "youtube" | "direct_url" | "platform_url" | "native" | "voice"
    mode: str            # "summary" | "transcript"
    url: str | None      # исходный URL для url-кидов
    video_id: str | None # youtube-ветка (каскад работает по id)
    media: _VideoMedia | None
    source: types.Message   # сообщение, на которое реплаим/с которого читаем
    # EVOL §4.4: ключ идемпотентности (чат + стабильная ссылка + операция) и
    # correlation_id для наблюдаемости. Заполняются `_with_meta`.
    source_ref: str = ""
    correlation_id: str = ""
    intent: str = ""

    @property
    def operation(self) -> str:
        """Операция работы: транскрипт отдельно от анализа-выжимки."""
        if self.intent:
            return video_intent.operation_of(self.intent)
        return "transcript" if self.mode == "transcript" else "summary"


def _request_mode(message: types.Message) -> str:
    text = str(message.text or message.caption or "")
    return "transcript" if "транскрипт" in text.lower() else "summary"


def _request_intent(message: types.Message, mode: str) -> str:
    """Намерение запроса (§4.2): транскрипт/выжимка/описание; иначе по mode."""
    detected = video_intent.detect_intent(
        str(message.text or message.caption or ""))
    if detected in video_intent.ANALYSIS_INTENTS:
        return detected
    return video_intent.TRANSCRIPT if mode == "transcript" else video_intent.SUMMARY


def _request_source_ref(request: _VideoRequest) -> str:
    """Стабильная ссылка на источник для ключа идемпотентности (§4.4)."""
    if request.kind == "youtube" and request.video_id:
        return f"yt:{request.video_id}"
    if request.url:
        return video_intent.url_ref(request.url)
    media = getattr(request.media, "media", None)
    if media is not None:
        return video_intent.media_ref(media)
    return ""


def _with_meta(request: _VideoRequest, message: types.Message) -> _VideoRequest:
    """Дополнить запрос ключом идемпотентности и correlation_id (R17-безопасно)."""
    chat_id = getattr(getattr(message, "chat", None), "id", 0)
    message_id = getattr(message, "message_id", None)
    return dataclasses.replace(
        request,
        source_ref=request.source_ref or _request_source_ref(request),
        correlation_id=request.correlation_id or video_intent.new_correlation_id(
            chat_id if isinstance(chat_id, int) else 0,
            message_id if isinstance(message_id, int) else None),
        intent=request.intent or _request_intent(message, request.mode))


def _classify_video_request(message: types.Message) -> _VideoRequest | None:
    """Классификация (FR-B3) + EVOL §4.4 метаданные (ref/correlation/intent)."""
    request = _classify_video_request_raw(message)
    if request is None:
        return None
    try:
        return _with_meta(request, message)
    except Exception:                              # pragma: no cover — защита
        logger.warning("[youtube] request meta failed", exc_info=True)
        return request


def _classify_video_request_raw(message: types.Message) -> _VideoRequest | None:
    """Классификация (FR-B3): триггер есть (substring); приоритеты:
    (1) YouTube-URL (reply-таргет приоритетнее вызова, D126-семантика);
    (2) прямая медиа-ссылка; (3) известная платформа (НЕ youtube, НЕ direct);
    (4) нативное медиа video/document;
    (5) F19 (ADR-1024-20 §4.6) voice/video_note реплая/своего сообщения →
    ``kind="voice"``; mode — «транскрипт» substring текста вызова (FR-B4), иначе
    выжимка (для голосового/кружка это честный STT-фолбэк, §4.4);
    (6) ничего → None (UNHANDLED → пропагация живёт). Никогда не бросает."""
    try:
        body = _triggered_body(message)
        if body is None:
            return None
        mode = _request_mode(message)
        # (1) YouTube-URL: reply-таргет → текст вызова (D126)
        target, video_id = _parse(message)
        if video_id is not None:
            return _VideoRequest(kind="youtube", mode=mode,
                                 url=None, video_id=video_id,
                                 media=None, source=target or message)
        # (2)/(3) НЕ-youtube URL: сначала остаток вызова, затем reply-таргет
        reply = getattr(message, "reply_to_message", None)
        for src_text in (body,
                         (reply.text or reply.caption or "") if reply else ""):
            for url in extract_urls(src_text):
                if is_direct_media_url(url):
                    return _VideoRequest(kind="direct_url", mode=mode,
                                         url=url, video_id=None,
                                         media=None, source=message)
                if is_platform_url(url):
                    return _VideoRequest(kind="platform_url", mode=mode,
                                         url=url, video_id=None,
                                         media=None, source=message)
        # (4) нативное медиа (своё приоритетнее reply) — Часть 1
        media = _resolve_video_media(message)
        if media is not None:
            return _VideoRequest(kind="native", mode=mode, url=None,
                                 video_id=None, media=media,
                                 source=media.source)
        # (5) F19 (ADR-1024-20 §4.6): voice/video_note (реплая или своего
        # сообщения). «транскрипт» — принудительный повтор STT; выжимка по
        # кружку/голосовому — честный фолбэк (STT → выжимка, §4.4).
        voice_message = _resolve_voice_media(message)
        if voice_message is not None:
            voice_media = native_media.resolve_reply_video(voice_message)
            return _VideoRequest(kind="voice", mode=mode, url=None,
                                 video_id=None, media=voice_media,
                                 source=voice_message)
        return None
    except Exception:
        logger.warning("[youtube] classify failed — UNHANDLED", exc_info=True)
        return None


# ── EVOL §4: единое разрешение намерения/источника ───────────────────


def _has_foreign_url(text: str) -> bool:
    """Есть ссылка, но НИ ОДНА не видео-цель (статья/обычная веб-страница).

    Такая ссылка — цель веб-ветки 0f, а не видео-анализа: перехватывать её
    ожиданием нельзя (иначе «Бот, сделай выжимку <статья>» уходит в pending,
    не получает ответа и после TTL просит ролик вместо выжимки статьи)."""
    if not extract_urls(str(text or "")):
        return False
    return not _has_video_target(text)


def _request_from_intent(vintent: "video_intent.VideoIntent",
                         message: types.Message) -> _VideoRequest:
    """``VideoIntent`` → существующий ``_VideoRequest`` (без второго пайплайна)."""
    mode = ("transcript" if vintent.intent == video_intent.TRANSCRIPT
            else "summary")
    media = vintent.media
    if media is not None:
        return _VideoRequest(kind="native", mode=mode, url=None, video_id=None,
                             media=media, source=media.source,
                             source_ref=vintent.source_ref or "",
                             correlation_id=vintent.correlation_id,
                             intent=vintent.intent)
    url = vintent.url or ""
    source = vintent.media_message or message
    yt_id = extract_youtube_video_id(url) if url else None
    if yt_id is not None:
        kind = "youtube"
    elif url and is_direct_media_url(url):
        kind = "direct_url"
    else:
        kind = "platform_url"
    return _VideoRequest(kind=kind, mode=mode, url=url or None, video_id=yt_id,
                         media=None, source=source,
                         source_ref=vintent.source_ref or "",
                         correlation_id=vintent.correlation_id,
                         intent=vintent.intent)


def _pending_notifier(bot):
    """Один ограниченный ответ по истёкшему ожиданию (§4.3)."""
    async def _notify(entry) -> None:
        await _reply(bot, entry.vintent.chat_id,
                     random.choice(VIDEO_INTENT_EXPIRED_PHRASES),
                     entry.vintent.request_tg_message_id)
    return _notify


async def _observe_and_bind_pending(bot, message: types.Message,
                                    own_operation: str) -> bool:
    """Записать медиа/ссылку в окно чата и привязать ожидающие запросы.

    Возвращает True, если этот путь уже запустил анализ и сообщение
    потреблено (дальше по цепочке роутеров оно не идёт)."""
    user = getattr(message, "from_user", None)
    if (user is not None and _media_bot_id is not None
            and getattr(user, "id", None) == _media_bot_id):
        return False                       # свои публикации бота — не источник
    try:
        bound = video_intent.observe(message)
    except Exception:
        logger.warning("[youtube] video intent observe failed", exc_info=True)
        return False
    if not bound:
        return False
    ran = False
    for entry in bound:
        if own_operation != video_intent.UNKNOWN and \
                own_operation == entry.vintent.operation:
            # тот же ролик и та же операция уже будут разобраны обычным путём
            # запроса — single-flight даст ОДИН анализ и ОДИН ответ.
            video_intent.emit_for(entry.vintent, "media_matched",
                                  video_intent.REASON_OWN_REQUEST)
            continue
        await _run_bound_intent(bot, entry)
        ran = True
    return ran


async def _run_bound_intent(bot, entry) -> None:
    """Запустить анализ по ожиданию, которое закрыло пришедшее медиа."""
    vintent = entry.vintent
    source = vintent.media_message
    if source is None:
        logger.info("[youtube] bound intent without carrier — skip | "
                    "corr=%s", vintent.correlation_id)
        video_intent.emit_for(vintent, "failed", video_intent.REASON_NO_SOURCE)
        return
    request = _request_from_intent(vintent, source)
    video_intent.emit_for(vintent, "request_seen", vintent.reason_code)
    await _dispatch_video_request(bot, source, request,
                                  request_user_id=vintent.request_user_id)


async def _handle_unclassified(bot, message: types.Message):
    """Только зарегистрированная команда; обычная речь — к L1.

    Возвращает UNHANDLED, если сообщение не наше, ``None`` — если потреблено
    (анализ/ожидание/уточнение).

    P0-B (FINAL CONTRACT, owner 2026-11-10): единственное основание
    детерминированного разбора — САМОСТОЯТЕЛЬНАЯ зарегистрированная команда
    (``_triggered_body`` → ``services.command_registry`` /
    ``services.command_prefix``). В youtube-группе остались только
    ``транскрипт`` и ``че за видос``; разговорные «о чем видео» и «поясни за
    видос» из реестра удалены. Упоминание «видео/ролика» или ссылка НЕ
    является подтверждённым намерением: задачу выбирает L1, а reply/своё
    медиа остаются свидетельством.

    Объект команды: reply/своё медиа/ссылка в самой команде; окно соседних
    медиа НЕ используется. Без цели — существующее ограниченное ожидание
    (``register_pending``), чей TTL-ответ и есть существующее «нет цели».

    Прежнее поведение: лексический ``detect_intent`` + окно соседних медиа
    превращали обычный вопрос в задачу анализа ролика. «Бот, что происходит
    в чате» ловилось подстрокой «что происходит»
    (``video_intent._DESCRIBE_RE``), объект брался из окна («последнее видео
    рядом»), при двух кандидатах отдавался ``AMBIGUOUS``-вопрос «какой из
    двух роликов» — ровно оба симптома инцидента.
    """
    if _triggered_body(message) is None:
        # Не команда → не наша ветка: смысл решает L1 (direct chat 0h).
        return UNHANDLED
    text = str(message.text or message.caption or "")
    intent = video_intent.detect_intent(text)
    if intent == video_intent.DOWNLOAD:
        # «скачай» — отдельная просьба о файле (4e), НЕ анализ (§4.4).
        return UNHANDLED
    if intent not in video_intent.ANALYSIS_INTENTS:
        # Команда без цели и без видео-намерения — прежний нейтральный ответ
        # (не уходит в LLM обычного ответа).
        await _reply(bot, message.chat.id,
                     random.choice(COMMAND_NO_TARGET_PHRASES),
                     message.message_id)
        return None
    # Объект для ЯВНОЙ команды: reply/своё медиа/ссылка в самой команде.
    # Окно соседних медиа НЕ используется (FINAL CONTRACT: «не выбирать
    # соседний ролик»); два кандидата сразу в команде → один уточняющий
    # вопрос (случайная подстановка запрещена §4.2), иначе — существующее
    # ограниченное ожидание присланного ролика.
    vintent = video_intent.resolve_request(message, intent, allow_window=False)
    if vintent.resolution == video_intent.RESOLVED:
        video_intent.emit_for(vintent, "request_seen", vintent.reason_code)
        video_intent.emit_for(vintent, "media_matched", vintent.reason_code)
        request = _request_from_intent(vintent, message)
        return await _dispatch_video_request(bot, message, request,
                                             request_user_id=vintent.request_user_id)
    if vintent.resolution == video_intent.AMBIGUOUS:
        video_intent.emit_for(vintent, "request_seen")
        video_intent.emit_for(vintent, "media_ambiguous", vintent.reason_code)
        await _reply(bot, message.chat.id,
                     random.choice(VIDEO_INTENT_AMBIGUOUS_PHRASES),
                     message.message_id)
        return None
    if _has_foreign_url(text):
        # Ссылка-статья — цель 0f, не видео (§4.5 #3).
        return UNHANDLED
    # WAITING: не отвечаем мгновенно «видео нет» (§4.3) — задача названа
    # текущим сообщением, объект придёт отдельным.
    video_intent.emit_for(vintent, "request_seen", vintent.reason_code)
    video_intent.register_pending(vintent, notify=_pending_notifier(bot))
    return None


# ── Раунд 3 (3.5, T-692): STT-хелперы ────────────────────────────────

def _stt_timeout() -> float:
    """Таймаут STT видео (limits.video_stt_timeout_seconds, дефолт 120).
    fix-round 04.09 (m5): явный 0/пусто в PG НЕ даёт timeout=0 (мгновенный
    TimeoutError) — кламп настройкой-дефолтом."""
    return float(hot.get("limits.video_stt_timeout_seconds",
                         settings.VIDEO_STT_TIMEOUT_SECONDS)
                 or settings.VIDEO_STT_TIMEOUT_SECONDS)


def _summary_min_chars() -> int:
    return int(hot.get("limits.video_summary_min_chars",
                       settings.VIDEO_SUMMARY_MIN_CHARS) or 0)


def _media_share_ttl() -> int:
    return int(hot.get("limits.media_share_ttl_seconds",
                       settings.MEDIA_SHARE_TTL_SECONDS) or 0)


async def _transcribe_video_file(path: str) -> str:
    """STT видео-файла с видео-таймаутом (EmptyTranscript/
    TranscriptionUnavailable — наружу, фразы выбирает вызывающий)."""
    if _media_transcriber is None:
        raise TranscriptionUnavailable(path)
    return await _media_transcriber.transcribe_voice(
        path, "mp4", timeout=_stt_timeout())


async def _stt_or_phrase(bot, chat_id: int, path: str,
                         target_message_id: int) -> str | None:
    """STT видео-файла: успех → текст; EmptyTranscript → пул 5.12;
    TranscriptionUnavailable → пул 5.11 (реплай на target). None — фраза
    уже отправлена (деградация, поток жив)."""
    try:
        return await _transcribe_video_file(path)
    except EmptyTranscript:
        logger.info("[youtube] video-file empty transcript | chat=%s", chat_id)
        await _reply(bot, chat_id, random.choice(VIDEO_MEDIA_EMPTY_PHRASES),
                     target_message_id)
        return None
    except TranscriptionUnavailable as exc:
        logger.warning("[youtube] video-file stt unavailable | chat=%s | %s",
                       chat_id, exc)
        await _reply(bot, chat_id,
                     random.choice(VIDEO_MEDIA_UNAVAILABLE_PHRASES),
                     target_message_id)
        return None


# ── Раунд 3 (3.3, T-690): выдача «транскрипт» как у кружков ──────────

async def _send_transcript_reply(bot, chat_id: int, target_message_id: int,
                                 name: str, text: str,
                                 forwarder: str | None = None) -> None:
    """HTML-первая часть реплаем на целевое сообщение (лейбл + <i>-текст
    первого чанка) + plain-чанки остатка (send_chunked_reply, reply только
    у первой части). Эскейп ПОСЛЕ резки — стыки разметку не рвут (3.3)."""
    first, rest = split_transcript_first(text)
    html_part = format_transcript_html(name, first, forwarder)
    try:
        await _send_once(bot, chat_id, html_part, target_message_id, "HTML")
    except TelegramBadRequest as exc:
        # Страховка: битая разметка/удалённый таргет вне _send_once-фолбэка —
        # падаем на plain-отправку первой части (формат-якорь «🗣:» цел).
        logger.warning("[youtube] transcript html send failed (%s) — plain "
                       "fallback | chat=%s", type(exc).__name__, chat_id)
        try:
            await _send_once(bot, chat_id, f"{name} 🗣:\n{first}",
                             target_message_id)
        except Exception:
            pass
    if rest:
        await send_chunked_reply(bot, chat_id, rest, None)


# ── Раунд 3 (3.6/B8, T-694): инъекции памяти ─────────────────────────

def _reply_to_id(source) -> int | None:
    reply = getattr(source, "reply_to_message", None)
    return getattr(reply, "message_id", None) if reply is not None else None


async def _ensure_smart_message_row(source, chat_id: int, transcript: str) -> None:
    """B8 (T-694): строки smart_messages нет (бот-репост / канал / строка
    ушла из L1-окна/сжата). Создаём ТОЛЬКО если сообщение принадлежит
    реальному юзеру (не боту): контент юзера должен оставаться FTS-искомым
    (прецедент D267). Бот-медиа → INFO-skip. Никаких молчаливых падений."""
    user = getattr(source, "from_user", None)
    if user is None or (_media_bot_id is not None and user.id == _media_bot_id):
        logger.info("[youtube] smart_message row not found (bot/canal media) "
                    "— skip L1 | chat=%s msg=%s", chat_id, source.message_id)
        return
    origin = getattr(source, "forward_origin", None)
    forward_source = None
    if origin is not None:
        from handlers.summary import _extract_forward_source
        forward_source = _extract_forward_source(origin)
    author_name = _resolve_author_from_user(user)
    timestamp = int(getattr(getattr(source, "date", None), "timestamp", None)()) \
        if getattr(getattr(source, "date", None), "timestamp", None) is not None \
        else None
    if timestamp is None:
        timestamp = 0
    try:
        await _media_db.save_smart_message(
            user_id=user.id, chat_id=chat_id, text=transcript,
            reply_to_id=_reply_to_id(source), timestamp=timestamp,
            media_type="video", author_name=author_name,
            is_forward=origin is not None,
            forward_source=(forward_source or ""),
            message_id=source.message_id)
        logger.info("[youtube] smart_message row created (missing) | chat=%s "
                    "msg=%s", chat_id, source.message_id)
    except Exception:
        logger.warning("[youtube] smart_message row create failed | chat=%s",
                       chat_id, exc_info=True)


async def _inject_video_memory(media: _VideoMedia, author: str,
                               transcript: str) -> None:
    """Двойная инъекция (как voice 0i, D267): L2-строка сообщения → текст
    расшифровки + GraphRAG-факт source_type='video_transcript'. Обе —
    best-effort: сбой → WARNING, ответ юзеру уже отправлен. B8 (T-694):
    отсутствующая строка → создаётся для юзер-медиа (бот/канал → INFO-skip)."""
    source = media.source
    chat_id = source.chat.id
    if _media_db is not None:
        try:
            updated = await _media_db.update_smart_message_text(
                chat_id, source.message_id, transcript)
            if not updated:
                logger.info("[youtube] smart_message row not found | chat=%s "
                            "msg=%s", chat_id, source.message_id)
                await _ensure_smart_message_row(source, chat_id, transcript)
        except Exception:
            logger.warning("[youtube] smart_message text update failed | chat=%s",
                           chat_id, exc_info=True)
    if _media_memory is None:
        return
    origin = getattr(source, "forward_origin", None)
    forward_source = None
    if origin is not None:
        from handlers.summary import _extract_forward_source
        forward_source = _extract_forward_source(origin)
    wrapped = wrap_media_fact("video", author, transcript,
                              forward_source=forward_source)
    fire_and_forget(
        _media_memory.memorize_facts(chat_id, wrapped,
                                     source_type="video_transcript"),
        "video_transcript")


async def _inject_url_memory(message: types.Message, author: str,
                             transcript: str) -> None:
    """URL-режимы (FR-B7): только GraphRAG-факт (текст запроса — не
    плейсхолдер → L1-обновления нет, INFO). Сбой → WARNING, поток жив."""
    chat_id = message.chat.id
    if _media_db is not None:
        logger.info("[youtube] url video memory: L1 update skipped (no "
                    "placeholder row) | chat=%s", chat_id)
    if _media_memory is None:
        return
    wrapped = wrap_media_fact("video", author, transcript)
    fire_and_forget(
        _media_memory.memorize_facts(chat_id, wrapped,
                                     source_type="video_transcript"),
        "video_transcript")


# ── Раунд 3 (3.4, T-691): честная выжимка и отправка ответа ──────────

async def _clock_snapshot(chat_id: int):
    """Единственный ChatClock-снапшот на границе хендлера (UR-26.6/26.7).

    Снапшот резолвится ЗДЕСЬ и передаётся в сервис явным аргументом: сервис
    время сам не выдумывает (нет «магического» дефолта), а tool-путь
    (`tool_router`) снапшот не передаёт → в tool-результате блока нет.
    Недоступность часов не рвёт маршрут — маршрут остаётся без блока."""
    try:
        return await chat_clock.snapshot(chat_id)
    except Exception:      # pragma: no cover - fail-open honest
        logger.warning("[youtube] clock snapshot unavailable | chat=%s",
                       chat_id, exc_info=True)
        return None


async def _summarize_and_send(bot, chat_id: int, transcript: str,
                              target_message_id: int,
                              note: str | None = None) -> bool:
    """«Честная выжимка»: транскрипт < limits.video_summary_min_chars →
    фраза пула 5.13 (БЕЗ RAG-памяти, поведение 02:45 исключено); иначе
    summarize_transcript (без RAG) → отправка. LLMBadResponseError → 🗿,
    LLMError/неожиданное → LLM_ERROR_PHRASES. False = выжимка не построена
    (память-инъекцию НЕ вызывать). ``note`` — честная пометка под выжимкой
    (STT-ветка: визуально видео не смотрели), мультимодалка её не получает."""
    if len(str(transcript or "").strip()) < _summary_min_chars():
        logger.info("[youtube] video-file speech too short — honest phrase | "
                    "chat=%s chars=%d", chat_id, len(str(transcript or "").strip()))
        await _reply(bot, chat_id, random.choice(VIDEO_NO_SPEECH_PHRASES),
                     target_message_id)
        return False
    try:
        text_out = await _service.summarize_transcript(
            chat_id=chat_id, transcript=transcript,
            snapshot=await _clock_snapshot(chat_id))
    except LLMBadResponseError:
        # Пустой ответ модели → 🗿-молчание (прецедент URL-ветки 65.1).
        logger.warning("[youtube] video-file empty answer — silence | chat=%s",
                       chat_id)
        await react_moai(bot, chat_id, target_message_id)
        return False
    except LLMError as exc:
        logger.warning("[youtube] video-file LLM failed | chat=%s | error=%s",
                       chat_id, exc)
        await _reply(bot, chat_id, random.choice(LLM_ERROR_PHRASES),
                     target_message_id)
        return False
    except Exception:
        logger.exception("[youtube] video-file unexpected error | chat=%s",
                         chat_id)
        await _reply(bot, chat_id, random.choice(LLM_ERROR_PHRASES),
                     target_message_id)
        return False
    if not (text_out or "").strip():
        await react_moai(bot, chat_id, target_message_id)
        return False
    if note:
        text_out = f"{text_out.rstrip()}\n\n{note}"
    await send_chunked_reply(bot, chat_id, text_out, target_message_id)
    return True


async def _send_plain_answer(bot, chat_id: int, text_out: str,
                             target_message_id: int) -> None:
    """Отправка обычного текстового ответа (чанки, reply на target)."""
    await send_chunked_reply(bot, chat_id, text_out, target_message_id)


# ── Раунд 3 (3.2, T-689): мультимодалка опубликованного файла ─────────

async def _publish_and_cascade(bot, chat_id: int, path: str,
                               label: str, snapshot=None
                               ) -> tuple[object | None, str | None]:
    """Публикация tmp-файла → L1/L2 на /media abs_url → ticket.
    Публикация выключена/файл не опубликован → (None, None) — уровни L1/L2
    пропускаются сразу (лог, без таймаутов 120с×2). Провал обеих моделей →
    (ticket, None) (STT/субтитровый фолбек — вызывающий). Успех →
    (ticket, text); ticket уже удалён в finally (владелец lifecycle —
    эта функция; TTL — страховка). R17: URL/подпись не логируются
    (label-хвост). ``snapshot`` — clock-снапшот пользовательского хода,
    резолвится вызывающим хендлером и передаётся явно (tool-путь его не
    передаёт)."""
    if not media_share.enabled():
        logger.info("[video cascade] file publish unavailable — skip L1/L2 | "
                    "chat=%s label=%s", chat_id, label)
        return None, None
    ticket = await media_share.publish_media_file(path, _media_share_ttl())
    if ticket is None:
        logger.info("[video cascade] file publish failed — skip L1/L2 | "
                    "chat=%s label=%s", chat_id, label)
        return None, None
    try:
        try:
            text_out = await _service.summarize_media_url(
                chat_id=chat_id, video_url=ticket.abs_url, label=label,
                snapshot=snapshot)
        except VideoLevelError as exc:
            logger.warning("[video cascade] file L1/L2 unavailable — STT "
                           "fallback | label=%s | reason=%s", label, exc)
            return ticket, None
        except Exception:
            logger.exception("[video cascade] file cascade unexpected — STT "
                             "fallback | label=%s", label)
            return ticket, None
        if not (text_out or "").strip():
            return ticket, None
        return ticket, text_out
    finally:
        await media_share.delete_file(ticket.file_id)


# ── Раунд 3 (3.2): скачивание ссылок «в тихую» ───────────────────────

def _downloaded_too_big(path) -> bool:
    """Скачанный файл больше гейта STT (50 МБ по умолчанию) — STT невозможен."""
    try:
        size_mb = os.path.getsize(path) / (1024 * 1024)
    except OSError:
        return False
    limit_mb = hot.get("limits.video_transcribe_max_size_mb",
                       settings.VIDEO_TRANSCRIBE_MAX_SIZE_MB)
    return size_mb > int(limit_mb or 0)


async def _download_url(url: str) -> Path:
    """Скачивание ссылочного источника (direct-стрим/yt-dlp/cobalt, quality
    360) под глобальным локом downloader'а. DownloadBusyError — лок занят
    («скачай»/другой пересказ) — наружу (фраза 5.11)."""
    if _media_downloader is None:
        raise DownloadUnavailableError("0e downloader not configured")
    if _media_downloader.busy:
        raise DownloadBusyError("another download is running")
    return await _media_downloader.download(url, _URL_QUALITY)


async def _download_or_phrase(bot, chat_id: int, url: str,
                              target_message_id: int) -> Path | None:
    """_download_url + фразовая деградация (пул 5.11, NFR-1: юзеру без
    трейсбеков). None — фраза уже отправлена."""
    try:
        return await _download_url(url)
    except DownloadTooBigError as exc:
        # R17: только класс + safe-reason (никогда str(exc)/URL).
        logger.warning("[youtube] download too big | chat=%s | error=%s "
                       "reason=%s", chat_id, type(exc).__name__,
                       getattr(exc, "reason", "-"))
        await _reply(bot, chat_id, _too_big_phrase(
            _configured_video_max_size_mb()), target_message_id)
        return None
    except DownloadError as exc:
        # R17: только класс + safe-reason (никогда str(exc)/URL).
        logger.warning("[youtube] download failed | chat=%s | error=%s "
                       "reason=%s", chat_id, type(exc).__name__,
                       getattr(exc, "reason", "-"))
        await _reply(bot, chat_id,
                     random.choice(VIDEO_MEDIA_UNAVAILABLE_PHRASES),
                     target_message_id)
        return None


# ── Раунд 3 (3.2): ссылочные потоки (direct_url / platform_url) ───────

async def _process_url_media(bot, message: types.Message,
                             request: _VideoRequest) -> None:
    """direct_url+platform_url × summary/transcript (матрица B5). Консьюм на
    100% путей; временный скачанный файл удаляется в finally."""
    chat_id = message.chat.id
    target_message_id = message.message_id
    url = request.url
    mode = request.mode
    author = _request_author(message)
    label = _LABEL_DIRECT if request.kind == "direct_url" else _LABEL_PLATFORM
    path: Path | None = None
    ticket = None
    try:
        if mode == "transcript":
            # direct/platform+transcript: скачать → STT → текст кружков
            path = await _download_or_phrase(bot, chat_id, url,
                                             target_message_id)
            if path is None:
                _emit_req(request, "failed", "download_unavailable",
                          chat_id=chat_id, message_id=target_message_id)
                return
            if _downloaded_too_big(path):          # 5.10 (проверка по st_size)
                logger.info("[youtube] downloaded file too big for STT | "
                            "chat=%s", chat_id)
                await _reply(bot, chat_id, _too_big_phrase(
                    _configured_video_max_size_mb()), target_message_id)
                return
            transcript = await _stt_or_phrase(bot, chat_id, str(path),
                                              target_message_id)
            if transcript is None:
                return
            await _send_transcript_reply(bot, chat_id, target_message_id,
                                         author, transcript)
            await _inject_url_memory(message, author, transcript)
            _emit_req(request, "delivered", chat_id=chat_id,
                      message_id=target_message_id)
            logger.info("[youtube] url-file transcript OK | chat=%s kind=%s "
                        "chars=%d", chat_id, request.kind, len(transcript))
            return
        # ── mode=summary ──
        text_out = None
        if request.kind == "direct_url":
            # 1) мультимодалка L1/L2 напрямую по внешней ссылке
            if _service.video_client is not None and \
                    _service.video_client.available:
                try:
                    text_out = await _service.summarize_media_url(
                        chat_id=chat_id, video_url=url,
                        label=_LABEL_DIRECT,
                        snapshot=await _clock_snapshot(chat_id))
                except VideoLevelError as exc:
                    logger.warning(
                        "[video cascade] direct-url L1/L2 failed → download | "
                        "chat=%s | reason=%s", chat_id, exc)
                    text_out = None
                except Exception:
                    logger.exception(
                        "[video cascade] direct-url cascade unexpected → "
                        "download | chat=%s", chat_id)
                    text_out = None
            else:
                logger.info(
                    "[video cascade] direct-url L1/L2 disabled (no key) → "
                    "download | chat=%s", chat_id)
            if text_out:
                await _send_plain_answer(bot, chat_id, text_out,
                                         target_message_id)
                _emit_req(request, "multimodal_success", chat_id=chat_id,
                          message_id=target_message_id)
                _emit_req(request, "delivered", chat_id=chat_id,
                          message_id=target_message_id)
                logger.info("[youtube] direct-url cascade OK | chat=%s",
                            chat_id)
                return
        # 2) скачать → опубликовать → L1/L2 на /media URL. fix-round 04.09
        # (M2): гейт STT (50МБ) НЕ применяем к мультимодалке — потолок
        # публикации (200МБ) уже внутри publish_media_file, поэтому файл
        # 50–200МБ тоже получает L1/L2; STT-фолбек для него невозможен
        # (гейт ниже) → при пустоте мультимодалки — фраза.
        path = await _download_or_phrase(bot, chat_id, url, target_message_id)
        if path is None:
            _emit_req(request, "failed", "download_unavailable",
                      chat_id=chat_id, message_id=target_message_id)
            return
        ticket, text_out = await _publish_and_cascade(
            bot, chat_id, str(path), label,
            snapshot=await _clock_snapshot(chat_id))
        if text_out:
            await _send_plain_answer(bot, chat_id, text_out,
                                     target_message_id)
            _emit_req(request, "multimodal_success", chat_id=chat_id,
                      message_id=target_message_id)
            _emit_req(request, "delivered", chat_id=chat_id,
                      message_id=target_message_id)
            logger.info("[youtube] published cascade OK | chat=%s kind=%s",
                        chat_id, request.kind)
            return
        # 3) STT → честная выжимка/фраза (файл ≤ гейта STT)
        if _downloaded_too_big(path):
            # >50МБ: STT структурно невозможен; мультимодалка /media уже
            # пробована выше (no-op при >200МБ/без секрета) — фраза 5.11
            await _reply(bot, chat_id,
                         random.choice(VIDEO_MEDIA_UNAVAILABLE_PHRASES),
                         target_message_id)
            return
        _emit_req(request, "transcript_fallback",
                  video_intent.REASON_TRANSCRIPT_ONLY, chat_id=chat_id,
                  message_id=target_message_id)
        transcript = await _stt_or_phrase(bot, chat_id, str(path),
                                          target_message_id)
        if transcript is None:
            _emit_req(request, "failed", "stt_unavailable", chat_id=chat_id,
                      message_id=target_message_id)
            return
        if await _summarize_and_send(bot, chat_id, transcript,
                                     target_message_id,
                                     note=TRANSCRIPT_ONLY_NOTE):
            await _inject_url_memory(message, author, transcript)
            _emit_req(request, "delivered", chat_id=chat_id,
                      message_id=target_message_id)
        else:
            _emit_req(request, "failed", "summary_failed", chat_id=chat_id,
                      message_id=target_message_id)
    finally:
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                pass
        if ticket is not None:
            await media_share.delete_file(ticket.file_id)


# ── Раунд 3 (3.2): youtube+transcript (субтитры-текст) ────────────────

async def _process_youtube_transcript(bot, message: types.Message,
                                      request: _VideoRequest) -> None:
    """«транскрипт <yt-url>»: субтитры текстом без искусственного cap — ЗАМЕНА
    прежней «каскад-выжимки» (отметить юзеру, T-699). Субтитры недоступны →
    скачивание (yt-dlp/cobalt, 360) → STT (timeout 120) → текст кружков.
    STT пуст/недоступен → пул 5.11. Память (FR-B7): только факт;
    ответный кеш не существует (EVOL-031) — результат не воспроизводится."""
    chat_id = message.chat.id
    target_message_id = message.message_id
    video_id = request.video_id
    author = _request_author(message)
    transcript = None
    path: Path | None = None
    try:
        try:
            async with typing_active(bot, chat_id):
                transcript = await _service.engine.fetch_transcript(
                    video_id, on_retry=None)
        except Exception:
            # Движок исчерпан (нет субтитров/приватность/сеть) → скачать → STT
            logger.warning(
                "[youtube] yt subtitles unavailable — download+STT | "
                "video_id=%r", video_id, exc_info=True)
            transcript = None
        if transcript:
            await _send_transcript_reply(bot, chat_id, target_message_id,
                                         author, transcript)
            await _inject_url_memory(message, author, transcript)
            _emit_req(request, "delivered", "subtitles", chat_id=chat_id,
                      message_id=target_message_id)
            logger.info("[youtube] yt transcript sent | video_id=%r chars=%d",
                        video_id, len(transcript))
            return
        url = f"https://www.youtube.com/watch?v={video_id}"
        path = await _download_or_phrase(bot, chat_id, url, target_message_id)
        if path is None:
            _emit_req(request, "failed", "download_failed", chat_id=chat_id,
                      message_id=target_message_id)
            return
        if _downloaded_too_big(path):              # 5.10 (проверка по st_size)
            _emit_req(request, "failed", "video_too_big", chat_id=chat_id,
                      message_id=target_message_id)
            await _reply(bot, chat_id, _too_big_phrase(
                _configured_video_max_size_mb()), target_message_id)
            return
        transcript = await _stt_or_phrase(bot, chat_id, str(path),
                                          target_message_id)
        if transcript is None:
            _emit_req(request, "failed", "stt_unavailable", chat_id=chat_id,
                      message_id=target_message_id)
            return
        await _send_transcript_reply(bot, chat_id, target_message_id,
                                     author, transcript)
        await _inject_url_memory(message, author, transcript)
        _emit_req(request, "delivered", "stt", chat_id=chat_id,
                  message_id=target_message_id)
        logger.info("[youtube] yt download+STT transcript sent | "
                    "video_id=%r chars=%d", video_id, len(transcript))
    finally:
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                pass


# ── Bugfix 04.09.2026 (Часть 1) + Раунд 3: нативная медиа-ветка ───────

async def _process_video_media(bot, message: types.Message,
                               request: _VideoRequest) -> None:
    """native × summary/transcript (матрица B5): лимиты ДО скачивания →
    fetch → (summary: публикация → L1/L2 на /media → фолбек STT → честная
    выжимка/фраза; transcript: STT → HTML-текст кружков) → память (B8).
    Консьюм (None) на 100% путей."""
    media = request.media
    mode = request.mode
    chat_id = media.source.chat.id
    target_message_id = media.source.message_id
    # T-2464 (ADR-1025-6 D2): эффективный лимит по режиму Bot API —
    # local (--local) до 2000 МБ / конфиг; cloud-fallback → 20 МБ.
    size_mb = effective_video_max_size_mb()
    dur_limit = hot.get("limits.video_transcribe_max_duration_seconds",
                        settings.VIDEO_TRANSCRIBE_MAX_DURATION_SECONDS)
    file_size = getattr(media.media, "file_size", None)
    if isinstance(file_size, int) and file_size > size_mb * 1024 * 1024:
        _emit_req(request, "failed", "video_too_big", chat_id=chat_id,
                  message_id=target_message_id)
        await _reply(bot, chat_id, _too_big_phrase(size_mb), target_message_id)
        logger.info("[youtube] video-file too big | chat=%s bytes=%d "
                    "limit_mb=%d mode=%s", chat_id, file_size, size_mb,
                    video_bot_api_mode())
        return
    duration = getattr(media.media, "duration", None)   # Video: int; Document: нет
    if isinstance(duration, int) and duration > 0 and duration > dur_limit:
        _emit_req(request, "failed", "video_too_long", chat_id=chat_id,
                  message_id=target_message_id)
        await _reply(bot, chat_id, random.choice(VIDEO_MEDIA_TOO_LONG_PHRASES),
                     target_message_id)
        logger.info("[youtube] video-file too long | chat=%s dur=%d",
                    chat_id, duration)
        return
    path = None
    ticket = None
    try:
        async with typing_active(bot, chat_id):
            fd, path = tempfile.mkstemp(prefix="yv_",
                                        suffix=_video_suffix(media))
            os.close(fd)
            try:
                await asyncio.wait_for(
                    fetch_media_to_tmp(bot, media.media, path),
                    timeout=_FETCH_TIMEOUT)
            except (asyncio.TimeoutError, TimeoutError) as exc:
                # T-2466/T-2468: «провайдер/сервис не ответил» — отдельная
                # честная причина (не путать с «файл слишком большой» и
                # «сервис недоступен»). Текст причины — R17-safe.
                logger.warning(
                    "[youtube] video-file fetch timeout | chat=%s | %s | %s",
                    chat_id, type(exc).__name__, _safe_exc_text(exc))
                await _reply(bot, chat_id, random.choice(
                    VIDEO_MEDIA_PROVIDER_TIMEOUT_PHRASES), target_message_id)
                return
            except Exception as exc:
                # T-2466 (ADR-1025-6 D4): логируем ТЕКСТ причины (R17-safe),
                # не только класс исключения.
                logger.warning(
                    "[youtube] video-file fetch failed | chat=%s | %s | %s",
                    chat_id, type(exc).__name__, _safe_exc_text(exc))
                await _reply(bot, chat_id, random.choice(
                    VIDEO_MEDIA_UNAVAILABLE_PHRASES), target_message_id)
                return
            if mode == "transcript":
                # native+transcript: STT → HTML-текст кружков (3.3)
                if _media_transcriber is None:
                    logger.warning(
                        "[youtube] media branch without transcriber | chat=%s",
                        chat_id)
                    _emit_req(request, "failed", "transcriber_unavailable",
                              chat_id=chat_id, message_id=target_message_id)
                    await _reply(bot, chat_id,
                                 random.choice(VIDEO_MEDIA_UNAVAILABLE_PHRASES),
                                 target_message_id)
                    return
                transcript = await _stt_or_phrase(bot, chat_id, path,
                                                  target_message_id)
                if transcript is None:
                    _emit_req(request, "failed", "stt_unavailable",
                              chat_id=chat_id, message_id=target_message_id)
                    return
                author = _resolve_author(media.source)
                origin = getattr(media.source, "forward_origin", None)
                forwarder = None
                if origin is not None:
                    forwarder = _resolve_author_from_user(
                        media.source.from_user)
                await _send_transcript_reply(bot, chat_id, target_message_id,
                                             author, transcript,
                                             forwarder=forwarder)
                await _inject_video_memory(media, author, transcript)
                _emit_req(request, "delivered", chat_id=chat_id,
                          message_id=target_message_id)
                logger.info("[youtube] video-file transcript OK | chat=%s "
                            "kind=%s chars=%d", chat_id, media.kind,
                            len(transcript))
                return
            # ── mode=summary: публикация → L1/L2 → STT-фолбек ──
            if _service.video_client is not None and \
                    _service.video_client.available:
                ticket, text_out = await _publish_and_cascade(
                    bot, chat_id, path, _LABEL_TG_FILE,
                    snapshot=await _clock_snapshot(chat_id))
                if text_out:
                    await _send_plain_answer(bot, chat_id, text_out,
                                             target_message_id)
                    _emit_req(request, "multimodal_success", chat_id=chat_id,
                              message_id=target_message_id)
                    _emit_req(request, "delivered", chat_id=chat_id,
                              message_id=target_message_id)
                    logger.info(
                        "[youtube] video-file cascade OK | chat=%s kind=%s",
                        chat_id, media.kind)
                    return
            else:
                logger.info("[video cascade] file L1/L2 disabled (no key) — "
                            "STT path | chat=%s", chat_id)
            # STT-фолбек (публикация недоступна / каскад пуст / нет ключа).
            # §4.4: транскрипция НЕ выдаётся за просмотренное видео — событие
            # transcript_fallback фиксирует честную ветку.
            if _media_transcriber is None:
                logger.warning(
                    "[youtube] media branch without transcriber | chat=%s",
                    chat_id)
                _emit_req(request, "failed", "transcriber_unavailable",
                          chat_id=chat_id, message_id=target_message_id)
                await _reply(bot, chat_id,
                             random.choice(VIDEO_MEDIA_UNAVAILABLE_PHRASES),
                             target_message_id)
                return
            audio_only = media.kind in ("voice", "video_note")
            _emit_req(request, "transcript_fallback",
                      video_intent.REASON_AUDIO_ONLY if audio_only
                      else video_intent.REASON_TRANSCRIPT_ONLY,
                      chat_id=chat_id, message_id=target_message_id)
            transcript = await _stt_or_phrase(bot, chat_id, path,
                                              target_message_id)
            if transcript is None:
                _emit_req(request, "failed", "stt_unavailable",
                          chat_id=chat_id, message_id=target_message_id)
                return
            if await _summarize_and_send(bot, chat_id, transcript,
                                         target_message_id,
                                         note=TRANSCRIPT_ONLY_NOTE):
                author = _resolve_author(media.source)
                await _inject_video_memory(media, author, transcript)
                _emit_req(request, "delivered", chat_id=chat_id,
                          message_id=target_message_id)
            else:
                _emit_req(request, "failed", "summary_failed",
                          chat_id=chat_id, message_id=target_message_id)
            logger.info("[youtube] video-file OK | chat=%s kind=%s chars=%d",
                        chat_id, media.kind, len(transcript))
    finally:
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                pass
        if ticket is not None:
            await media_share.delete_file(ticket.file_id)


# ── youtube+summary: URL-ветка Части 1 (байт-в-байт) ──────────────────

def _emit_summary(correlation_id: str, event: str, message: types.Message,
                  target: types.Message, reason_code: str = "") -> None:
    """Наблюдаемость youtube+summary по correlation_id (§4.5)."""
    if not correlation_id:
        return
    video_intent.emit(event, correlation_id=correlation_id,
                      reason_code=reason_code, chat_id=message.chat.id,
                      message_id=getattr(target, "message_id", None),
                      intent=video_intent.SUMMARY)


async def _process_youtube_summary(bot, message: types.Message,
                                   target: types.Message,
                                   video_id: str,
                                   correlation_id: str = "") -> None:
    """URL-ветка 0e для mode=summary. Раунд 10.24 (F16, ADR-1024-17):
    A) скачать видео (тихо, 360p, бюджет) → B) опубликовать (media_share) и
    дать мультимодалке РЕАЛЬНЫЙ файл (`summarize_media_url`) → C) фолбэк на
    субтитры (`summarize_cascade`, L3-only). При флаге OFF / выключенной
    публикации / без downloader / без доступного видео-клиента — сразу C
    (совместимость с прежним путём).
    Слот пула, on_retry, 🗿 и фразы сохранены."""
    text = (message.text or message.caption or "")
    # EVOL-031 (30.10.2026): Exact Match Cache готовых ответов удалён —
    # каждое видео пересказывается заново (мультимодалка/субтитры).
    # Раунд N (T-841): слот пула per-chat перед LLM-каскадом. Таймаут →
    # busy-фраза на ВЫЗОВ.
    pool = get_smartmodule_concurrency_pool()
    permit = await pool.try_acquire(message.chat.id,
                                    timeout=smartmodule_wait_seconds())
    if permit is None:
        logger.warning("[youtube] concurrency slot timeout | chat=%s "
                       "video_id=%r", message.chat.id, video_id)
        await _reply(bot, message.chat.id,
                     random.choice(SMARTMODULE_BUSY_PHRASES),
                     message.message_id)
        return
    path: Path | None = None
    try:
        # Epic 60 (65.7, T-475): «печатает…» от контекста в ИИ до отправки.
        async with typing_active(bot, message.chat.id):
            # ── Шаг A+B (F16): скачать → опубликовать → мультимодалка ──
            # Парность с native/direct: при недоступном мультимодальном
            # клиенте скачивание бессмысленно (субтитровый фолбэк файл НЕ
            # использует) — не тратим до 240с и копию на диск, сразу шаг C.
            if (_yt_multimodal_enabled()
                    and _service.video_client is not None
                    and _service.video_client.available
                    and media_share.enabled()
                    and _media_downloader is not None
                    and _yt_multimodal_allowed(message.chat.id)):
                url = f"https://www.youtube.com/watch?v={video_id}"
                path = await _download_youtube_silent(url, _yt_multimodal_timeout())
                if path is not None:
                    try:
                        # ticket удаляется внутри _publish_and_cascade (finally);
                        # хендлеру он не нужен — владелец lifecycle там.
                        _, text_out = await _publish_and_cascade(
                            bot, message.chat.id, str(path), _LABEL_YT_URL,
                            snapshot=await _clock_snapshot(message.chat.id))
                    except Exception as exc:
                        # spec §3.3: сбой публикации/каскада — тихий WARNING,
                        # юзеру НЕ показываем LLM-фразу; идём на субтитры (C).
                        logger.warning(
                            "[youtube] multimodal publish/cascade unexpected "
                            "| error=%s", type(exc).__name__)
                        text_out = None
                    if text_out:
                        await send_chunked_reply(bot, message.chat.id, text_out,
                                                 target.message_id)
                        _emit_summary(correlation_id, "multimodal_success",
                                      message, target)
                        _emit_summary(correlation_id, "delivered",
                                      message, target)
                        logger.info(                                # R41-5
                            "[youtube] multimodal summary sent | chat=%s "
                            "video_id=%r", message.chat.id, video_id)
                        return
            # ── Шаг C: субтитровый фолбэк (L3-only) ──
            text_out = await _service.summarize_cascade(
                video_id,
                on_retry=_make_retry_notifier(bot, message.chat.id,
                                              target.message_id),
                chat_id=message.chat.id,
                rag_query=text,
                snapshot=await _clock_snapshot(message.chat.id),
            )
            await send_chunked_reply(bot, message.chat.id, text_out,
                                     target.message_id)
            _emit_summary(correlation_id, "delivered", message, target,
                          reason_code="subtitle_fallback")
        logger.info("[youtube] summary sent | chat=%s video_id=%r",      # R41-5
                    message.chat.id, video_id)
    except LLMBadResponseError as exc:
        # Epic 60 (65.1, T-469): пустой ответ модели → молчание + 🗿 (НЕ R13).
        logger.warning("[youtube] empty answer — silence | chat=%s video_id=%r | error=%s",
                       message.chat.id, video_id, exc)
        _emit_summary(correlation_id, "failed", message, target,
                      reason_code="empty_answer")
        await react_moai(bot, message.chat.id, target.message_id)
    except YouTubeTranscriptUnavailableException as exc:
        # F16: age_restricted → отдельный понятный пул (не ложная 5.6).
        reason = getattr(exc, "reason", "unavailable")
        phrases = (YOUTUBE_AGE_RESTRICTED_PHRASES if reason == "age_restricted"
                   else YOUTUBE_ERROR_PHRASES)
        logger.exception("[youtube] transcript failed | chat=%s video_id=%r "
                         "| reason=%s", message.chat.id, video_id, reason)  # R41-5
        _emit_summary(correlation_id, "failed", message, target,
                      reason_code=str(reason))
        await _reply(bot, message.chat.id, random.choice(phrases),  # 5.6/5.6-age
                     target.message_id)
    except LLMError as exc:
        logger.warning("[youtube] LLM failed | chat=%s video_id=%r | error=%s",  # Epic 47 (D190): WARNING
                       message.chat.id, video_id, exc)
        _emit_summary(correlation_id, "failed", message, target,
                      reason_code="llm_error")
        await _reply(bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),       # 5.5 → ЦЕЛЕВОЕ
                     target.message_id)
    except Exception:
        logger.exception("[youtube] unexpected error | chat=%s video_id=%r",
                         message.chat.id, video_id)                       # R41-5
        _emit_summary(correlation_id, "failed", message, target,
                      reason_code="unexpected")
        await _reply(bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),
                     target.message_id)
    finally:
        if path is not None:
            try:
                os.unlink(path)
            except OSError:
                pass
        permit.release()


def _request_operation(request) -> str:
    """Операция запроса (устойчиво к тест-двойникам без поля operation)."""
    op = getattr(request, "operation", None)
    if isinstance(op, str) and op:
        return op
    return "transcript" if getattr(request, "mode", "") == "transcript" \
        else "summary"


def _emit_req(request: _VideoRequest | None, event: str, reason_code: str = "",
              chat_id: int | None = None, message_id: int | None = None) -> None:
    """Наблюдаемость §4.5 по correlation_id запроса (no-op без него)."""
    correlation = getattr(request, "correlation_id", "") if request else ""
    if not correlation:
        return
    video_intent.emit(event, correlation_id=correlation,
                      reason_code=reason_code, chat_id=chat_id,
                      message_id=message_id, intent=getattr(request, "intent", ""),
                      source_ref=getattr(request, "source_ref", ""))


async def _dispatch_video_request(bot, message: types.Message,
                                  request: _VideoRequest,
                                  *, request_user_id: int | None = None):
    """ЕДИНАЯ точка исполнения видео-запроса (§4.4).

    Порядок: voice-команда → master-флаг → single-flight (join не платит
    кулдаун и не получает второй ответ) → кулдаун новой работы → ветка."""
    if getattr(request, "kind", None) == "voice" and (
            getattr(request, "mode", "") == "transcript"
            or getattr(request, "media", None) is None):
        # F19 (ADR-1024-20 §2.3/§4.6): «транскрипт» по voice/video_note —
        # принудительный повтор STT через слой 0i, ДО кулдауна.
        await _handle_voice_command(bot, message)
        return None
    # Раунд 10.6 (T-1201/A1): master-флаг «Выжимка видео» гейтит ТОЛЬКО
    # summary-ветки (YouTube+media); «транскрипт» продолжает работать.
    # MOD-ACL-UX-01 M2.1: флаг решается per chat (GLOBAL-дефолт →
    # CHAT-override) через канонический резолвер.
    if getattr(request, "mode", "") == "summary" and \
            not await feature_gates.module_enabled(
                message.chat.id, key="flags.video_summary_enabled",
                default=settings.VIDEO_SUMMARY_ENABLED):
        return UNHANDLED
    chat_id = message.chat.id
    user_id = (request_user_id if isinstance(request_user_id, int)
               else (message.from_user.id if message.from_user else 0))
    # §4.4: ключ идемпотентности chat_id + стабильная ссылка + операция.
    # Почти одновременные запросы к тому же ролику дают ОДИН анализ.
    operation = _request_operation(request)
    source_ref = getattr(request, "source_ref", "") or ""
    correlation = getattr(request, "correlation_id", "") or ""
    job = video_intent.job_key(chat_id, source_ref, operation)
    if not video_intent.try_begin(job):
        _emit_req(request, "joined_existing_job", video_intent.REASON_JOINED,
                  chat_id=chat_id, message_id=message.message_id)
        logger.info("[youtube] joined existing job | chat=%s op=%s ref=%s",
                    chat_id, operation, video_intent.ref_hash(source_ref))
        return None
    try:
        logger.info("[youtube] triggered | chat=%s user=%s kind=%s op=%s "
                    "video_id=%r corr=%s", chat_id, user_id,
                    getattr(request, "kind", None), operation,
                    getattr(request, "video_id", None), correlation)
        # T-619: кулдаун — горячая точка (ConfigCache → settings-фолбек)
        cooldown_refresh(_cooldown, hot.get("limits.youtube_cooldown_seconds",
                                            settings.YOUTUBE_COOLDOWN_SECONDS))
        remaining = await cooldown_remaining(_cooldown, chat_id, user_id)
        if remaining > 0:                      # 5.1 → РЕПЛАЙ НА ВЫЗОВ (D131/D107)
            await _reply(bot, chat_id, throttle_phrase(remaining),
                         message.message_id)
            return None                        # консьюм
        await cooldown_touch(_cooldown, chat_id, user_id)
        _emit_req(request, "analysis_started", chat_id=chat_id,
                  message_id=message.message_id)
        if getattr(request, "kind", None) == "youtube" and \
                getattr(request, "mode", "") == "summary":
            # URL-ветка Части 1 — байт-в-байт (T-688); слот пула — внутри
            # _process_youtube_summary ПОСЛЕ cache-check (быстрый путь без пула).
            await _process_youtube_summary(
                bot, message, getattr(request, "source", message),
                getattr(request, "video_id", None),
                correlation_id=correlation)
            return None
        # Раунд N (T-841): url/native-ветки mode=summary несут LLM-каскад
        # (L1/L2 + выжимка) — весь поток под слотом пула per-chat; транскрипт-
        # ветки (субтитры/STT, без LLM) пул НЕ используют (STT-семафор свой).
        permit = None
        if getattr(request, "mode", "") == "summary":
            pool = get_smartmodule_concurrency_pool()
            permit = await pool.try_acquire(chat_id,
                                            timeout=smartmodule_wait_seconds())
            if permit is None:
                logger.warning("[youtube] concurrency slot timeout | chat=%s "
                               "kind=%s", chat_id,
                               getattr(request, "kind", None))
                await _reply(bot, chat_id,
                             random.choice(SMARTMODULE_BUSY_PHRASES),
                             message.message_id)
                return None
        try:
            if getattr(request, "kind", None) == "youtube":
                await _process_youtube_transcript(bot, message, request)
                return None
            if getattr(request, "kind", None) in ("native", "voice"):
                # Медиа-ветка (консьюм; ответный кеш отсутствует (EVOL-031) —
                # у файла нет стабильного канонического ключа, FR-10; кулдаун
                # общий уже touch'нут).
                await _process_video_media(bot, message, request)
                return None
            await _process_url_media(bot, message, request)
            return None
        finally:
            if permit is not None:
                permit.release()
    finally:
        video_intent.finish(job)


@youtube_router.message()
async def youtube_handler(message: types.Message, bot: Bot = None) -> None:
    if _service is None or bot is None:
        return UNHANDLED
    # EVOL §4: единая классификация ДО любых media-tool.
    request = _classify_video_request(message)
    own_operation = (_request_operation(request) if request is not None
                     else video_intent.UNKNOWN)
    # §4.3: наблюдение медиа/ссылок чата и привязка ОЖИДАЮЩИХ запросов. Медиа,
    # закрывшее ожидание, потребляется этим путём (один анализ, один ответ).
    if await _observe_and_bind_pending(bot, message, own_operation):
        return None
    if request is not None:
        # §4.5: цепочка канонического запроса тоже начинается с
        # request_seen/media_matched (раньше — сразу analysis_started).
        reply = getattr(message, "reply_to_message", None)
        source = getattr(request, "source", None)
        reason = (video_intent.REASON_REPLY_MEDIA
                  if reply is not None and source is reply
                  else video_intent.REASON_OWN_MEDIA)
        _emit_req(request, "request_seen", reason, chat_id=message.chat.id,
                  message_id=message.message_id)
        _emit_req(request, "media_matched", reason, chat_id=message.chat.id,
                  message_id=message.message_id)
        return await _dispatch_video_request(bot, message, request)
    # Раунд 10.15 (F6, T-1595): нет канонического триггера → решает намерение
    # (§4.2): анализ по окну/ожиданию, «скачай» — не наша ветка (4e).
    return await _handle_unclassified(bot, message)
