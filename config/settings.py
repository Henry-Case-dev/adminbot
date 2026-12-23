import logging
import os
from dataclasses import dataclass
from typing import ClassVar
from dotenv import load_dotenv

# Тесты/CI не должны видеть боевой .env: корневой conftest.py ставит
# ADMINBOT_SKIP_DOTENV=1 до импорта настроек → load_dotenv пропускается.
if os.getenv("ADMINBOT_SKIP_DOTENV") != "1":
    load_dotenv()


def _env_int(key: str, default: int) -> int:
    val = os.getenv(key, str(default))
    return int(val)


def _env_float(key: str, default: float) -> float:
    val = os.getenv(key, str(default))
    return float(val)


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_str(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_int_tuple(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    val = os.getenv(name)
    if val is None:
        return default
    parts = val.split(",")
    result: list[int] = []
    for p in parts:
        p = p.strip()
        if p:
            result.append(int(p))
    return tuple(result)


def _parse_duration(value: str) -> float:
    """Parse a duration string like '1s', '1m', '1h', '1d' to seconds.

    Also accepts bare integers as seconds for backward compatibility.
    '0' or '0s' returns 0.0 (disabled).
    """
    value = str(value).strip().lower()
    if not value:
        return 0.0

    if value.isdigit():
        return float(value)

    if value.endswith("s"):
        return float(value[:-1])
    elif value.endswith("m"):
        return float(value[:-1]) * 60
    elif value.endswith("h"):
        return float(value[:-1]) * 3600
    elif value.endswith("d"):
        return float(value[:-1]) * 86400
    else:
        try:
            return float(value)
        except ValueError:
            raise ValueError(
                f"Invalid duration format: '{value}'. "
                f"Use format like '1s', '1m', '1h', '1d', or a plain number of seconds."
            )


def _env_duration(key: str, default: str) -> float:
    """Read a duration env var and parse it. Falls back to default on parse error."""
    raw = os.getenv(key, default)
    try:
        return _parse_duration(raw)
    except ValueError:
        import logging
        logging.getLogger(__name__).warning(
            f"Invalid duration for {key}='{raw}', using default '{default}' = {_parse_duration(default)}s"
        )
        return _parse_duration(default)


# ── Kostik reply phrases (раунд 10.12, ADR-1012-1 D4) ──────────────────────
# Код-дефолт редактируемого списка фраз Костика (reactions.kostik_replies).
# 4 фразы владельца (дословно) + 10 в том же духе (18+, adult-to-adult —
# без minor-coded формулировок). Читается через hot.get(pg_key, KOSTIK_REPLIES).
DEFAULT_KOSTIK_REPLIES: tuple[str, ...] = (
    "Папочка, только не в попочку",
    "Папа Костя, только не там",
    "Папа Костя, можно хотя бы сегодня без конфетки?",
    "Daddy, i'm scared, убери это пожалуйста",
    "Папа Костя, ты хоть смазку купил или опять по-сухому?",
    "Папочка, а можно не в рот, я подавлюсь",
    "Папа Костя, мама узнает — нам обоим влетит",
    "Daddy, please, не по бутылке, я же просил",
    "Папа Костя, ты обещал без наручников в этот раз",
    "Папочка, я всё сделаю, только не при друзьях",
    "Папа Костя, а презерватив ты тоже „забыл“?",
    "Daddy, not the belt, я же взрослый мужик",
    "Папа Костя, у меня после прошлого раза сесть больно",
    "Папочка, ты сказал „последний раз“, а вон опять",
)


def _env_int_min(key: str, default: int, min_value: int) -> int:
    """Int из env; кривой формат или значение < min_value → WARNING + default (D104)."""
    raw = os.getenv(key, str(default))
    try:
        val = int(raw)
    except ValueError:
        logging.getLogger(__name__).warning(
            f"Invalid int for {key}='{raw}', using default {default} (D104)"
        )
        return default
    if val < min_value:
        logging.getLogger(__name__).warning(
            f"{key}={val} < {min_value}, using default {default} (D104)"
        )
        return default
    return val


def _env_int_optional(key: str, default: int | None) -> int | None:
    """Int из env; пустая строка/отсутствие → default (None); кривой формат →
    WARNING + default (58.3)."""
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        logging.getLogger(__name__).warning(
            f"Invalid int for {key}='{raw}', using default {default} (58.3)"
        )
        return default


def _env_float_optional(key: str, default: float | None) -> float | None:
    """Float из env; пустая строка/отсутствие → default (None); кривой формат →
    WARNING + default (прецедент `_env_int_optional`, 58.3)."""
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        logging.getLogger(__name__).warning(
            f"Invalid float for {key}='{raw}', using default {default} (58.3)"
        )
        return default


def _env_float_min(key: str, default: float, min_value: float) -> float:
    """Float из env; кривой формат или значение < min_value → WARNING + default (D104)."""
    raw = os.getenv(key, str(default))
    try:
        val = float(raw)
    except ValueError:
        logging.getLogger(__name__).warning(
            f"Invalid float for {key}='{raw}', using default {default} (D104)"
        )
        return default
    if val < min_value:
        logging.getLogger(__name__).warning(
            f"{key}={val} < {min_value}, using default {default} (D104)"
        )
        return default
    return val


# ── RLR-05-ADMIN (REMOVE-LEGACY-REPHRASING v2.0 §6.2/§6.4, 05.11.2026) ─────
# Ключи снятого rephrasing-пути. `SYSTEM2_DIRECT_ENABLED` остаётся читаемым
# для старых .env (совместимость конфигурации), но больше НЕ является
# gateway к двойному Writer: эффективное значение всегда False при любом
# сыром значении (true/false/0/null). Значения ключа никогда не мигрировали
# в PG (env-only ClassVar), поэтому историю/ревизии он не затрагивает.
# Полная классификация — plans/features/remove-legacy-rephrasing/
# migration-manifest.json (строится из services.param_catalog).
LEGACY_REPHRASING_DEPRECATED_ENV: frozenset[str] = frozenset({
    "SYSTEM2_DIRECT_ENABLED",
})


def resolve_legacy_rephrasing_env_flag(name: str, raw_value) -> bool:
    """Эффективный флаг параметра снятого rephrasing-пути.

    `deprecated_compat`-ключи не активируют старую архитектуру ни при каком
    сыром значении (False/0/None/true → False). Прочие имена сюда не
    попадают и не меняют своё обычное поведение.
    """
    if name in LEGACY_REPHRASING_DEPRECATED_ENV:
        return False
    if isinstance(raw_value, str):
        return raw_value.strip().lower() in (
            "1", "true", "on", "yes", "enabled")
    return bool(raw_value)


@dataclass(frozen=True)
class Settings:
    API_TOKEN: str = os.getenv("API_TOKEN", "")
    DB_PATH: str = os.getenv("DB_PATH", "local_database.db")
    MEDIA_BASE: str = os.getenv("MEDIA_BASE", "media")

    # Задание B (2026-09-03): URL Telegram Mini App — команда /menu открывает
    # его кнопкой WebApp. Прод: https://admin-bot.duckdns.org/web/ (Caddy).
    WEBAPP_URL: str = os.getenv("WEBAPP_URL",
                                "https://admin-bot.duckdns.org/web/")

    MINI_APP_DEEP_LINK_MODE: str = os.getenv("MINI_APP_DEEP_LINK_MODE", "")
    MINI_APP_REGISTRATION_CONFIRMED: bool = _env_bool(
        "MINI_APP_REGISTRATION_CONFIRMED", False
    )
    MINI_APP_SHORT_NAME: str = os.getenv("MINI_APP_SHORT_NAME", "")

    # User IDs (now configurable via env)
    SLAVIK_USER_ID: int = _env_int("SLAVIK_USER_ID", 479167456)
    KOSTIK_USER_ID: int = _env_int("KOSTIK_USER_ID", 350803143)
    ALAN_USER_ID: int = _env_int("ALAN_USER_ID", 138811255)

    # Леха (ранее «Алан», код-идентификаторы не переименовывались) — reply interval
    ALAN_REPLY_INTERVAL: int = _env_int("ALAN_REPLY_INTERVAL", 10)

    # Epic 52 (T-408): выключатель reply-блока Лехи. false → reply молчит,
    # счётчик продолжает инкрементиться, F7v2 silence greeting работает БЕЗУСЛОВНО.
    ALAN_REPLIES_ENABLED: bool = _env_bool("ALAN_REPLIES_ENABLED", True)

    # Kostik reply probability — 0.0 (never) to 1.0 (always, legacy default)
    KOSTIK_REPLY_PROBABILITY: float = _env_float("KOSTIK_REPLY_PROBABILITY", 1.0)

    # ── Раунд 10.12 (T-1398, ADR-1012-1 D4): фразы Костика — редактируемый
    # список (reactions.kostik_replies, widget=list). Код-дефолт 14 фраз;
    # пустой список → безопасное молчание. env-ключа НЕТ (только каталог).
    KOSTIK_REPLIES: tuple[str, ...] = DEFAULT_KOSTIK_REPLIES
    # ── Раунд 10.12 (T-1400, ADR-1012-1 D3): под-флаг owner-блока «Костик»
    # (flags.kostik_enabled). Дефолт True — поведение Костика не меняется.
    KOSTIK_ENABLED: bool = _env_bool("KOSTIK_ENABLED", True)

    # Dead Page V2 — Repost-triggered
    DEAD_PAGE_SOURCE_CHANNEL_USERNAME: str = os.getenv("DEAD_PAGE_SOURCE_CHANNEL_USERNAME", "d_pages")
    DEAD_PAGE_SOURCE_CHANNEL_ID: int = _env_int("DEAD_PAGE_SOURCE_CHANNEL_ID", 0)

    # Relay channel (private bot channel for forwarding)
    DEAD_PAGE_RELAY_CHANNEL_ID: int = _env_int("DEAD_PAGE_RELAY_CHANNEL_ID", 4228645624)

    # Max caption characters for fallback sendPhoto (channel limit 4096)
    DEAD_PAGE_CAPTION_MAX_CHARS: int = _env_int("DEAD_PAGE_CAPTION_MAX_CHARS", 1024)

    # Anti-spam: minimum seconds between dead pages in same chat
    DEAD_PAGE_COOLDOWN: float = _env_duration("DEAD_PAGE_COOLDOWN", "10s")

    # Keep join trigger? (Epic 22 / D53: default off — join → only «ДОЛБОЕБ ВЕРНУЛСЯ»)
    DEAD_PAGE_POST_ON_JOIN: bool = _env_bool("DEAD_PAGE_POST_ON_JOIN", False)

    # Max retries for random post picking
    DEAD_PAGE_MAX_FORWARD_RETRIES: int = _env_int("DEAD_PAGE_MAX_FORWARD_RETRIES", 5)

    # GIF counter
    GIF_INTERVAL: int = _env_int("GIF_INTERVAL", 5)
    GIF_PATH: str = os.getenv("GIF_PATH", "media/slavik/slavic_chlen.mp4")

    # Dead page media directory
    DEAD_PAGE_DIR: str = os.getenv("DEAD_PAGE_DIR", "media/dead_page")

    # Alan greeting video (F7) — код-идентификатор сохранён (совместимость).
    ALAN_USERNAME: str = os.getenv("ALAN_USERNAME", "@Alan_Z")
    ALAN_GREETING_DIR: str = os.getenv("ALAN_GREETING_DIR", "media/leha_greeting")
    ALAN_GREETING_COOLDOWN: int = _env_int("ALAN_GREETING_COOLDOWN", 10)

    # Alan silence greeting — Леха молчит >= N часов → видео-приветствие
    # (0.0 = выключено).
    ALAN_SILENCE_GREETING_HOURS: float = _env_float("ALAN_SILENCE_GREETING_HOURS", 6.0)

    # Admin test commands (Epic 10)
    ADMIN_USER_ID: int = _env_int("ADMIN_USER_ID", 5885953495)

    # EPIC-SHOP-01: HMAC-секрет invoice payload. Значение никогда не
    # логируется; отсутствие/короткое значение — fail closed для оплаты
    # (см. services.shop_service), а не пустой ключ.
    SHOP_PAYLOAD_SECRET: str = os.getenv("SHOP_PAYLOAD_SECRET", "")

    # ── War Words Alert (F5v2 / Epic 10) ──
    # Comma-separated channel IDs for repost detection
    # Default: "1654872411" (ЧП Пермь / Радар по всей России | БПЛА)
    WAR_CHANNEL_IDS: str = os.getenv("WAR_CHANNEL_IDS", "1654872411")

    # Comma-separated channel usernames (without @) for repost detection
    WAR_CHANNEL_USERNAMES: str = os.getenv("WAR_CHANNEL_USERNAMES", "")

    # Comma-separated reply phrases (random choice). Empty = use built-in defaults.
    WAR_REPLIES: str = os.getenv("WAR_REPLIES", "")

    # ── Slavic Photo (Epic 12) ──
    # Every N "пошёл нахуй" replies → send random media from SLAVIC_RANDOM_DIR
    SLAVIC_PHOTO_INTERVAL: int = _env_int("SLAVIC_PHOTO_INTERVAL", 10)
    SLAVIC_RANDOM_DIR: str = os.getenv("SLAVIC_RANDOM_DIR", "media/slavik/slavik_random")
    # Deprecated — kept for backward compatibility as fallback
    SLAVIC_PHOTO_PATH: str = os.getenv("SLAVIC_PHOTO_PATH", "media/slavic_na_litso.jpg")

    # ── Common Service (Epic 15) ──
    # Cooldown between media sends in the same chat (shared across otboy + danger).
    # 0 = no cooldown (every trigger sends media).
    COMMON_COOLDOWN: float = _env_duration("COMMON_COOLDOWN", "0")

    # Base directory for common media (contains otboy/ and danger/ subdirs).
    COMMON_MEDIA_BASE: str = os.getenv("COMMON_MEDIA_BASE", "media/common")

    # Danger-specific cooldown (Epic 18). Additional restriction on top of shared.
    # Danger sends are blocked if EITHER shared OR danger cooldown is active.
    # 0 = no additional danger restriction (default: 60.0 = 1 minute).
    DANGER_COOLDOWN: float = _env_duration("DANGER_COOLDOWN", "60s")

    # ── Common Service: selfdev/work (Epic 30) ──
    # Пер-сабдир анти-спам (time-format): блокирует только свой сабдир,
    # поверх общего COMMON_COOLDOWN.
    SELFDEV_COOLDOWN: float = _env_duration("SELFDEV_COOLDOWN", "5m")
    WORK_COOLDOWN: float = _env_duration("WORK_COOLDOWN", "5m")

    # ── Epic 52 (T-409, D213): выключатели common-медиа ──
    # Точечный: work-подсервис (media/common/work). false → work_handler
    # возвращает UNHANDLED, триггеры WorkWordFilter остаются зарегистрированными.
    # Прод: false (требование пользователя, T-416).
    COMMON_WORK_MEDIA_ENABLED: bool = _env_bool("COMMON_WORK_MEDIA_ENABLED", True)
    # Глобальный рубильник ВСЕХ common-медиа (otboy/danger/selfdev/work)
    # в единой точке CommonRelay.send_common. На проде НЕ выставляется.
    COMMON_MEDIA_ENABLED: bool = _env_bool("COMMON_MEDIA_ENABLED", True)

    # ── Goodmorning (Epic 30) ──
    GOODMORNING_TIME: str = os.getenv("GOODMORNING_TIME", "07:00")           # HH:MM
    GOODMORNING_TZ: str = os.getenv("GOODMORNING_TZ", "Asia/Yekaterinburg")
    # Пусто = рассылка выключена (планировщик не стартует, WARNING в лог).
    GOODMORNING_TARGET_CHAT_IDS: tuple[int, ...] = _env_int_tuple("GOODMORNING_TARGET_CHAT_IDS", ())
    GOODMORNING_MEDIA_DIR: str = os.getenv("GOODMORNING_MEDIA_DIR", "media/common/goodmorning")

    # Comma-separated danger keywords (case-insensitive, Cyrillic word boundaries).
    # Leave empty to use built-in defaults (135+ words from filters/word_lists.py).
    DANGER_WORDS: str = os.getenv("DANGER_WORDS", "")

    # ── Mimic Feature (common service, §3.1) ──
    # Comma-separated list of user IDs whose messages will be mimicked.
    # Empty or "0" = feature disabled.
    MIMIC_VICTIM_USER_IDS: str = os.getenv("MIMIC_VICTIM_USER_IDS", "138811255")

    # Minimum word count to trigger mimic (strict > N words).
    MIMIC_MIN_WORDS: int = _env_int("MIMIC_MIN_WORDS", 5)

    # Cooldown in seconds between mimic replies per (chat, user).
    MIMIC_COOLDOWN: float = _env_duration("MIMIC_COOLDOWN", "1h")

    # Мимикрировать только обычные сообщения; репосты пропускать (Epic 22 / D52).
    # True = передразнивать и репосты тоже.
    MIMIC_FORWARDS_ENABLED: bool = _env_bool("MIMIC_FORWARDS_ENABLED", False)

    # ── Slavik Mimic (§3.2 — replacement for "пошёл нахуй") ──
    # Minimum word count in Slava's message to use mimic instead of default reply.
    # Set to -1 to disable Slavik mimic entirely.
    SLAVIK_MIMIC_MIN_WORDS: int = _env_int("SLAVIK_MIMIC_MIN_WORDS", 5)

    # Cooldown in seconds between Slavik mimic replies (per chat).
    SLAVIK_MIMIC_COOLDOWN: float = _env_duration("SLAVIK_MIMIC_COOLDOWN", "60s")

    # ── Реакции-тумблеры (эпик 04.09.2026, default false — безопасный деплой) ──
    # «Вася → АДМИН / админ → ВАСЯ» (handlers/vasya.py).
    VASYA_ENABLED: bool = _env_bool("VASYA_ENABLED", False)
    # «куча → ДАЛБАЕБ» (handlers/slavik.py kucha_handler).
    KUCHA_ENABLED: bool = _env_bool("KUCHA_ENABLED", False)
    # Глобальный рубильник мимикрии common (НЕ трогает славячий mimic в slavik.py).
    MIMIC_ENABLED: bool = _env_bool("MIMIC_ENABLED", False)
    # Дополнительное разрешение мимикрии именно на Леху (нужны оба флага).
    ALAN_MIMIC_ENABLED: bool = _env_bool("ALAN_MIMIC_ENABLED", False)

    # ── Olya service (Epic 19) ──────────────────────────────────────────
    OLYA_ENABLED: bool = _env_bool("OLYA_ENABLED", True)
    OLYA_USER_ID: int = _env_int("OLYA_USER_ID", 834424825)
    OLYA_COOLDOWN: float = _env_duration("OLYA_COOLDOWN", "60s")
    OLYA_MEDIA_BASE: str = _env_str("OLYA_MEDIA_BASE", "media/olya/cringe")
    # Канальные ID SaveAsBot (репосты MessageOriginChannel). Пусто = каналы не матчим.
    # (523131145 — ID юзера, а не канала: дефолт сменён с (523131145,) на () в Epic 32)
    OLYA_SAVEASBOT_CHANNEL_IDS: tuple[int, ...] = _env_int_tuple("OLYA_SAVEASBOT_CHANNEL_IDS", ())
    OLYA_CAPTION_ENABLED: bool = _env_bool("OLYA_CAPTION_ENABLED", True)
    OLYA_CAPTION_TEXT: str = _env_str("OLYA_CAPTION_TEXT", "Спасибо, что пользуетесь - @SaveAsBot'ом")
    OLYA_REPOST_ENABLED: bool = _env_bool("OLYA_REPOST_ENABLED", True)
    OLYA_MEDIA_TYPE: str = _env_str("OLYA_MEDIA_TYPE", "video")
    OLYA_ALWAYS_SEND: bool = _env_bool("OLYA_ALWAYS_SEND", False)

    # ── Olya service (Epic 32: D100/D101) ──
    # ID юзера/бота SaveAsBot (репосты MessageOriginUser)
    OLYA_SAVEASBOT_USER_IDS: tuple[int, ...] = _env_int_tuple("OLYA_SAVEASBOT_USER_IDS", (523131145,))
    # Доп. триггер: упоминание @SaveAsBot в caption (регистронезависимо)
    OLYA_CAPTION_MENTION_ENABLED: bool = _env_bool("OLYA_CAPTION_MENTION_ENABLED", True)

    # ── SmartModule: Summary (Epic 24) ────────────────────────────
    # LLM provider — OpenAI-compatible API.
    # Раунд 10.12 (ADR-1012-1 D1): direct-чат и эмбеддинги РАЗВЯЗАНЫ.
    #   * LLM_BASE_URL — direct answers (nano-gpt.com по умолчанию);
    #   * EMBEDDING_BASE_URL — primary-эмбеддинги (apinet.cloud по умолчанию);
    #   * EMBEDDING_API_KEY — отдельный ключ эмбеддингов (OD-1); пусто →
    #     используется keys.llm_api_key (полная обратная совместимость).
    # Значения ниже — только code-default для пустой БД; реальные значения
    # правятся в мини-аппе («LLM Провайдеры» → «Эмбеддинги»). R17: ключи
    # не логируются.
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")                            # R5/D64
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://nano-gpt.com/api/v1")
    LLM_MODEL_NAME: str = os.getenv("LLM_MODEL_NAME", "deepseek-v4-flash")
    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "https://apinet.cloud/v1")
    EMBEDDING_API_KEY: str = os.getenv("EMBEDDING_API_KEY", "")   # OD-1 (раунд 10.12)
    EMBEDDING_MODEL_NAME: str = os.getenv("EMBEDDING_MODEL_NAME", "gemini-embedding-001")
    # ── Раунд 10.9 (ADR-109-1): кастомные имена моделей для админки ──
    # 7 глобальных полей (models.*_display_name): единый источник для форм
    # провайдеров и блока «Доступность ключей». Пусто → админка показывает
    # адрес/роль по умолчанию. R17: не секреты.
    LLM_DISPLAY_NAME: str = _env_str("LLM_DISPLAY_NAME", "")
    LLM_FALLBACK_DISPLAY_NAME: str = _env_str("LLM_FALLBACK_DISPLAY_NAME", "")
    GROQ_DISPLAY_NAME: str = _env_str("GROQ_DISPLAY_NAME", "")
    OPENROUTER_DISPLAY_NAME: str = _env_str("OPENROUTER_DISPLAY_NAME", "")
    # Раунд 10.12 (ADR-1012-1 D5): отдельный display-name для STT-фолбэка
    # OpenRouter (не путать с видео-блоком; base_url/ключ остаются общими).
    OPENROUTER_TRANSCRIBE_DISPLAY_NAME: str = _env_str(
        "OPENROUTER_TRANSCRIBE_DISPLAY_NAME", "")
    EMBEDDING_DISPLAY_NAME: str = _env_str("EMBEDDING_DISPLAY_NAME", "")
    EMBEDDING_FALLBACK_DISPLAY_NAME: str = _env_str(
        "EMBEDDING_FALLBACK_DISPLAY_NAME", "")
    EMBEDDING_FALLBACK2_DISPLAY_NAME: str = _env_str(
        "EMBEDDING_FALLBACK2_DISPLAY_NAME", "")
    # Таймаут ОДНОГО HTTP-ответа провайдера, сек (P0 SMART transport,
    # 2.58.206): 30 → 180. Это НЕ дедлайн исследования и НЕ бюджет попытки:
    # медленная reasoning-модель может отдавать ответ заметно дольше 30с.
    # Применяется к следующему вызову без перезапуска (hot-apply в LLMClient).
    LLM_TIMEOUT: float = _env_float("LLM_TIMEOUT", 180.0)
    # LLM_MAX_RETRIES сохраняется (default 2): число повторов, попыток = retries + 1 = 3.
    LLM_MAX_RETRIES: int = _env_int("LLM_MAX_RETRIES", 2)
    EMBEDDING_DIM: int = _env_int("EMBEDDING_DIM", 3072)   # Epic 46 (D177): gemini-embedding-001 = 3072
    # ── Embed-фоллбэк (Google AI Studio OpenAI-совместимый /v1beta/openai) ──
    # Включается, когда основной LLM-провайдер не отдаёт /embeddings
    # (403-квоты и пр.). Активен ТОЛЬКО при заданных base_url + api_key
    # (пустая модель → EMBEDDING_MODEL_NAME). Раунд 10.11 (ADR-1011-2):
    # BASE_URL/MODEL/API_KEY/API_KEY_2 — редактируются в мини-аппе
    # («LLM Провайдеры» → «Эмбеддинги»); значения ниже — только code-default
    # (fallback, когда в PG пусто). R17: ключи не логируются (только факт
    # configured); легаси-env GEMINI_FALLBACK_API_KEY(_2) остаётся алиасом.
    EMBEDDING_FALLBACK_BASE_URL: str = _env_str(
        "EMBEDDING_FALLBACK_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai")
    EMBEDDING_FALLBACK_API_KEY: str = (
        os.getenv("EMBEDDING_FALLBACK_API_KEY")
        or os.getenv("GEMINI_FALLBACK_API_KEY", ""))
    # Задача 1 (2026-09-05): ВТОРОЙ запасной ключ embed-фоллбэка (Google AI
    # Studio, запасной аккаунт — тот же endpoint/модель). Каскад пробует ключи
    # по очереди. Легаси-алиас: GEMINI_FALLBACK_API_KEY_2.
    EMBEDDING_FALLBACK_API_KEY_2: str = (
        os.getenv("EMBEDDING_FALLBACK_API_KEY_2")
        or os.getenv("GEMINI_FALLBACK_API_KEY_2", ""))
    EMBEDDING_FALLBACK_MODEL: str = _env_str("EMBEDDING_FALLBACK_MODEL", "")
    EMBEDDING_FALLBACK_TIMEOUT_SECONDS: float = _env_float_min(
        "EMBEDDING_FALLBACK_TIMEOUT_SECONDS", 60.0, 1.0)
    EMBEDDING_FALLBACK_MAX_RETRIES: int = _env_int_min(
        "EMBEDDING_FALLBACK_MAX_RETRIES", 1, 0)
    # ── LLM resilience (Epic 47, Section 56, D191) ──
    LLM_RETRY_BACKOFF_BASE: float = _env_float_min("LLM_RETRY_BACKOFF_BASE", 1.0, 0.0)
    LLM_RETRY_BACKOFF_CAP: float = _env_float_min("LLM_RETRY_BACKOFF_CAP", 8.0, 0.0)
    LLM_RETRY_JITTER_MAX: float = _env_float_min("LLM_RETRY_JITTER_MAX", 2.0, 0.0)
    # Предел ОДНОЙ основной попытки (все retry + backoff-паузы вместе),
    # asyncio.timeout вокруг _post (56.4). P0 SMART transport (2.58.206):
    # 60 → 360. Это НЕ дедлайн исследования: многошаговые сценарии состоят
    # из нескольких попыток, и каждая ограничена этим пределом. Hot-apply на
    # следующем вызове; Summary supervisor передаёт собственный per-call
    # бюджет и этот ключ не использует.
    LLM_TOTAL_BUDGET: float = _env_float_min("LLM_TOTAL_BUDGET", 360.0, 1.0)
    # Интерактивный предел семантического разбора модерации чата
    # (`shop_moderation_intent.parse_intent`/`parse_edit_intent`). Это UX-граница
    # ОДНОГО интерактивного вызова, а не продуктовый лимит и не транспортный
    # бюджет: по её истечении пользователь получает предсказуемый
    # `llm_unavailable`. Таймаут одного HTTP-ответа, общий бюджет одной попытки,
    # backoff и число повторов остаются за политикой транспорта
    # (LLM_TIMEOUT/LLM_TOTAL_BUDGET/LLM_MAX_RETRIES). Фоновые вызовы и
    # планировщик эту настройку не используют. 20 с — прежний UX-предел,
    # сохранённый как задокументированный дефолт, а не как скрытая константа.
    SHOP_MODERATION_INTENT_DEADLINE_SECONDS: float = _env_float_min(
        "SHOP_MODERATION_INTENT_DEADLINE_SECONDS", 20.0, 1.0)
    # ── LLM Circuit Breaker + Fallback (Epic 53, Section 62.6) ──
    # CB: скоуп ТОЛЬКО direct_chat (обёртка в direct_chat_service; llm_client
    # о CB не знает). Порог транзиентных фейлов подряд (5xx/транспорт/таймаут)
    # до OPEN; <1 → дефолт 3 (WARNING).
    LLM_CB_ENABLED: bool = _env_bool("LLM_CB_ENABLED", True)
    LLM_CB_FAILURE_THRESHOLD: int = _env_int_min("LLM_CB_FAILURE_THRESHOLD", 3, 1)
    # Кулдаун OPEN→HALF_OPEN в СЕКУНДАХ (float; прецедент SEARCH_COOLDOWN_SECONDS
    # — НЕ duration). <0 → дефолт 300.0 (WARNING).
    LLM_CB_COOLDOWN_SECONDS: float = _env_float_min("LLM_CB_COOLDOWN_SECONDS", 300.0, 0.0)
    # Фоллбэк-провайдер (опциональный): активен ТОЛЬКО если заданы ВСЕ ТРИ
    # (пусто = выключен — ровно старое поведение). R17: ключ — только в .env,
    # значение НИКОГДА не логируется (только факт configured).
    LLM_FALLBACK_BASE_URL: str = _env_str("LLM_FALLBACK_BASE_URL", "")
    LLM_FALLBACK_MODEL: str = _env_str("LLM_FALLBACK_MODEL", "")
    LLM_FALLBACK_API_KEY: str = _env_str("LLM_FALLBACK_API_KEY", "")
    # ── Раунд 10.13 (F4, ADR-1013-1 §2.1): выделенные LLM для Интеллекта ──
    # Две роли: historical-память (Вехи/Лор) и фоновые проверки (оценка
    # важности). PG-ключи `models.intel_<role>_*` / `keys.intel_<role>_api_key`
    # (role ∈ history|bg), settings-дефолт "" — только code-fallback. Пустые
    # поля → рантайм-фоллбэк на основную модель (F3, LLMClient.generate_worker).
    # R17: ключи не логируются. Реальные значения — через мини-апп
    # («LLM Провайдеры» → два новых блока подключения).
    INTEL_HISTORY_BASE_URL: str = _env_str("INTEL_HISTORY_BASE_URL", "")
    INTEL_HISTORY_MODEL_NAME: str = _env_str("INTEL_HISTORY_MODEL_NAME", "")
    INTEL_HISTORY_DISPLAY_NAME: str = _env_str("INTEL_HISTORY_DISPLAY_NAME", "")
    INTEL_HISTORY_API_KEY: str = _env_str("INTEL_HISTORY_API_KEY", "")
    INTEL_BG_BASE_URL: str = _env_str("INTEL_BG_BASE_URL", "")
    INTEL_BG_MODEL_NAME: str = _env_str("INTEL_BG_MODEL_NAME", "")
    INTEL_BG_DISPLAY_NAME: str = _env_str("INTEL_BG_DISPLAY_NAME", "")
    INTEL_BG_API_KEY: str = _env_str("INTEL_BG_API_KEY", "")
    # ── Раунд 10.14 (F8, UPD п.3, ADR-1013-1 §2.1): третье выделенное
    # подключение — LLM для саморефлексии (Экстрактор сути). PG-ключи
    # `models.intel_reflection_*` / `keys.intel_reflection_api_key`; settings-
    # дефолт "" — только code-fallback. Пустые поля → рантайм-фоллбэк на
    # основную модель (LLMClient.generate_worker('reflection')). R17: ключ
    # не логируется. Значения — через мини-апп («LLM Провайдеры»).
    INTEL_REFLECTION_BASE_URL: str = _env_str("INTEL_REFLECTION_BASE_URL", "")
    INTEL_REFLECTION_MODEL_NAME: str = _env_str("INTEL_REFLECTION_MODEL_NAME", "")
    INTEL_REFLECTION_DISPLAY_NAME: str = _env_str("INTEL_REFLECTION_DISPLAY_NAME", "")
    INTEL_REFLECTION_API_KEY: str = _env_str("INTEL_REFLECTION_API_KEY", "")
    # ── GraphRAG memorize (Epic 47, Section 56.5) ──
    GRAPH_MEMORIZE_MAX_BATCH_RETRIES: int = _env_int_min("GRAPH_MEMORIZE_MAX_BATCH_RETRIES", 2, 0)
    GRAPH_MEMORIZE_BATCH_RETRY_BACKOFF: float = _env_float_min("GRAPH_MEMORIZE_BATCH_RETRY_BACKOFF", 2.0, 0.0)
    # ── SummaryGenerator (Epic 47, Section 56.6) ──
    SUMMARY_RETRY_ONCE_PAUSE: float = _env_float_min("SUMMARY_RETRY_ONCE_PAUSE", 5.0, 0.0)
    # Feature switch: False = routers not registered, бот работает как раньше.
    SUMMARY_ENABLED: bool = _env_bool("SUMMARY_ENABLED", True)
    # ── Раунд 10.6 (T-1201, A1/D1): 5 master-флагов модулей, default ON ──
    # Гейтят выполнение в своих handler-точках (spec §5.3); ON = прежнее
    # поведение байт-в-байт. Группы: см. services/param_catalog.py _FLAGS.
    # ── Раунд 10.44 (MCA-20, ADR-1028-20 D13/§7.2): группа temporal_factcheck
    # (категория temporal, вкладка mod_factcheck) — migratable-настройки
    # владельца. Дефолты: contextual / ON. (FC-06C §6.3, 28.10.2026: мёртвые
    # TTL-настройки кеша готовых вердиктов TEMPORAL_FRESHNESS_* удалены
    # вместе с кешем; сохранённые PG-значения игнорируются config_cache.)
    TEMPORAL_DEFAULT_MODE: str = _env_str("TEMPORAL_DEFAULT_MODE", "contextual")
    TEMPORAL_TOOL_ENABLED: bool = _env_bool("TEMPORAL_TOOL_ENABLED", True)
    FACTCHECK_ENABLED: bool = _env_bool("FACTCHECK_ENABLED", True)
    SEARCH_ENABLED: bool = _env_bool("SEARCH_ENABLED", True)
    VIDEO_SUMMARY_ENABLED: bool = _env_bool("VIDEO_SUMMARY_ENABLED", True)
    WEBPAGE_ENABLED: bool = _env_bool("WEBPAGE_ENABLED", True)
    CHECKUP_ENABLED: bool = _env_bool("CHECKUP_ENABLED", True)
    # L1: окно генерации (часы).
    SUMMARY_WINDOW_HOURS: float = _env_float("SUMMARY_WINDOW_HOURS", 6.0)
    # L2: хранение сырых сообщений (дни), дальше — сжатие в L3.
    FULL_MEMORY_RETENTION_DAYS: int = _env_int("FULL_MEMORY_RETENTION_DAYS", 30)
    # L3: срок жизни архивных фактов (дни).
    ARCHIVE_MEMORY_RETENTION_DAYS: int = _env_int("ARCHIVE_MEMORY_RETENTION_DAYS", 90)
    # ── F3 (budget-settings-section, ADR-1019-8 D2): срок хранения
    # ИМПОРТИРОВАННОЙ истории. Sentinel-семейство retention (НЕ бюджет!):
    # 0 = вечно (purge импорта категорически запрещён), >0 = хранить N дней,
    # <0 = невалидно → fallback на глобальный дефолт + WARNING (F7). Каталог-Δ:
    # +1 (REGISTRY/Settings/categorized), группа limits_memory.
    IMPORT_HISTORY_RETENTION_DAYS: int = _env_int(
        "IMPORT_HISTORY_RETENTION_DAYS", 180)
    # ── F7 (10.19, ADR-1019-6 D2, D-2 ревью Батча E): ГЕЙТ деструктивного
    # purge импортированной истории. env-only инфра (ClassVar → НЕ
    # dataclass-поле, каталог-Δ не растёт). Оба дефолта безопасны:
    # ENABLED=False → крон-шаг не запускается; DRY_RUN=True → даже при
    # включении первый прогон только считает. Реальный purge требует ЯВНО
    # IMPORT_RETENTION_ENABLED=true И IMPORT_RETENTION_DRY_RUN=false.
    IMPORT_RETENTION_ENABLED: ClassVar[bool] = _env_bool(
        "IMPORT_RETENTION_ENABLED", False)
    IMPORT_RETENTION_DRY_RUN: ClassVar[bool] = _env_bool(
        "IMPORT_RETENTION_DRY_RUN", True)
    # (в) UPD4 п.3: подтверждение СОЗДАННОГО и ПРОВЕРЕННОГО бэкапа БД. Пока
    # `false` (дефолт) — авто-крон делает только dry-run + WARNING, даже при
    # `IMPORT_RETENTION_ENABLED=true`/`DRY_RUN=false`. Реальный DELETE авто-крона
    # требует ЯВНО всех трёх: ENABLED=true, DRY_RUN=false, BACKUP_CONFIRMED=true.
    IMPORT_RETENTION_BACKUP_CONFIRMED: ClassVar[bool] = _env_bool(
        "IMPORT_RETENTION_BACKUP_CONFIRMED", False)
    # ── F1 (multilayer-memory-extraction-round1021, ADR-1021-1, UPD): аварийный
    # env-only ClassVar kill-switch двухслойного пайплайна памяти (Слой А →
    # фильтр → Слой Б). Default ON (UPD владельца, строка 117): пайплайн
    # включён безусловно, раскатки нет. ClassVar → НЕ dataclass-поле, в
    # `param_catalog` не регистрируется → Δ каталога = 0. При `false` воркер
    # досье возвращается ровно на путь 10.20 (байт-совместимость).
    MULTILAYER_EXTRACTION_ENABLED: ClassVar[bool] = _env_bool(
        "MULTILAYER_EXTRACTION_ENABLED", True)
    # ── ASAP-EVIDENCE-ROUTING-01 v3 (§8.2, review fix): env-only ClassVar
    # kill-switch ДИНАМИЧЕСКОГО окна evidence (`auto_budget.resolve_evidence_
    # tool_window` → `model_capacity.evidence_window_dynamic_enabled`). Default
    # ON: окно выводится per-call из auto_budget/model_capacity (доля 20%,
    # clamp ≤200k), а не из фиксированных 4000/8000. При `false` — прежнее
    # legacy-поведение байт-в-байт. ClassVar → НЕ dataclass-поле, каталог-Δ=0.
    EVIDENCE_WINDOW_DYNAMIC_ENABLED: ClassVar[bool] = _env_bool(
        "EVIDENCE_WINDOW_DYNAMIC_ENABLED", True)
    # ── F4 (paradigm-thresholds-consolidation-round1021, ADR-1021-4 §3.3/§5):
    # env-only ClassVar рубильник идемпотентной PG-миграции порогов глубокого
    # сна. Default OFF: аудит (T-1972) — ветка A (флаги DREAM_*/DEEP_SLEEP_*
    # OFF), пороги не при чём; правку дефолтов оператор включает явно при
    # ветке B/C. ClassVar → НЕ dataclass-поле, вне каталога → Δ каталога = 0
    # (прецедент MULTILAYER_EXTRACTION_ENABLED).
    DEEP_SLEEP_THRESHOLD_MIGRATION_ENABLED: ClassVar[bool] = _env_bool(
        "DEEP_SLEEP_THRESHOLD_MIGRATION_ENABLED", False)
    # ── F4 (direct-context-limit-expansion, ADR-1019-8 D3): практический
    # потолок безлимитного контекста (`-1`). env-only инфра: ClassVar →
    # НЕ dataclass-поле (в каталог не входит, Settings 407 не растёт).
    CHAT_CONTEXT_UNLIMITED_CEILING_TOKENS: ClassVar[int] = _env_int_min(
        "CHAT_CONTEXT_UNLIMITED_CEILING_TOKENS", 32000, 1000)
    # ── Раунд 10.22 (F6, ADR-1022-6): env-only ClassVar рубильники egress.
    # Оба default ON (UPD3 Д-5), Δ каталога = 0 (в param_catalog не входят).
    #   * TELEGRAM_SEND_GUARD_ENABLED — regex-предохранитель отправки
    #     (`services/outgoing_guard.sanitize_outgoing` через
    #     `services/telegram_send`): тихо режет только технические теги
    #     (`<thought>`-семейство, `fact:\d+`, `msg:\d+`); клише НЕ режет.
    #   * SYSTEM2_VALIDATOR_LOOP_ENABLED — детектор ИИ-клише + петля возврата
    #     Вербализатору (`services/negative_constraints.verbalize_validated`).
    TELEGRAM_SEND_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "TELEGRAM_SEND_GUARD_ENABLED", True)
    SYSTEM2_VALIDATOR_LOOP_ENABLED: ClassVar[bool] = _env_bool(
        "SYSTEM2_VALIDATOR_LOOP_ENABLED", True)
    # ── Раунд 10.22 (F3/F4/F5, ADR-1022-3/4/5): env-only ClassVar kill-switch
    # двухвызовных пайплайнов System 2 (Слой-1 → Слой-2). default ON, Δ
    # каталога = 0. OFF → ровно одиночный путь 10.21 (байт-в-байт).
    # RLR-05-ADMIN (05.11.2026): FACTCHECK/SUMMARY остаются специализированными
    # пайплайнами; DIRECT переведён в `deprecated_compat` — ключ читается для
    # старых .env, но эффективно всегда False (двойной Writer недостижим).
    SYSTEM2_FACTCHECK_ENABLED: ClassVar[bool] = _env_bool(
        "SYSTEM2_FACTCHECK_ENABLED", True)
    SYSTEM2_SUMMARY_ENABLED: ClassVar[bool] = _env_bool(
        "SYSTEM2_SUMMARY_ENABLED", True)
    # RLR-02 (REMOVE-LEGACY-REPHRASING v2.0, §4/§6.4): DEPRECATED_COMPAT.
    # Ключ намеренно остаётся ЧИТАЕМЫМ (старые .env/значения БД не ломают
    # старт) и не имеет потребителя в активном графе: legacy-цепочка
    # «Синтезатор → Вербализатор» для Direct удалена физически.
    # RLR-05: резолвер делает ЛЮБОЕ значение (true/1/on/false/0/null) False.
    SYSTEM2_DIRECT_ENABLED: ClassVar[bool] = resolve_legacy_rephrasing_env_flag(
        "SYSTEM2_DIRECT_ENABLED", _env_bool("SYSTEM2_DIRECT_ENABLED", True))
    # ── Раунд 10.23 (F3, ADR-1023-3): env-only ClassVar kill-switch умного
    # Вербализатора (3 режима: casual/serious/deep_research) + канальных
    # форматных блоков. default ON, Δ каталога = 0 (в param_catalog не входит).
    # OFF → единый прежний Вербализатор (пре-режимные PREV-константы).
    SMART_VERBALIZER_MODES_ENABLED: ClassVar[bool] = _env_bool(
        "SMART_VERBALIZER_MODES_ENABLED", True)
    # ── P0-DELTA (26.10.2026, дефект 1 аудита p0-delta-analysis): env-only
    # ClassVar kill-switch гейта интента на подмену ответа готовой lore-
    # историей. default ON; OFF → прежнее поведение байт-в-байт (любой
    # успешный compile_lore_story заменяет ответ Writer). Δ каталога = 0
    # (прецедент SYSTEM2_DIRECT_ENABLED / SMART_VERBALIZER_MODES_ENABLED).
    LORE_STORY_INTENT_GATE_ENABLED: ClassVar[bool] = _env_bool(
        "LORE_STORY_INTENT_GATE_ENABLED", True)
    # ── Раунд 10.26 (A1, ADR-1026-14 D6/D7): env-only ClassVar kill-switch
    # Координатора инструментов (программный слой решения о действии ВНУТРИ
    # существующего Синтезатора direct-чата). default ON, Δ каталога = 0 (в
    # param_catalog НЕ входит; новых PG-ключей/Settings нет). Резолв per-call
    # (не кэшируется). OFF → точный legacy-путь direct-чата байт-в-байт
    # (координатор не строится, лишних логов нет).
    DIRECT_COORDINATOR_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_COORDINATOR_ENABLED", True)
    # ── Раунд 10.26 (A7, ADR-1026-20 D7): env-only ClassVar kill-switch
    # «Принятия решений» direct-чата (программная политика §42–§45:
    # reply/react/silent/tool, контекст §47, 3 тумблера §48). default ON,
    # Δ каталога = 0 (в param_catalog НЕ входит). Резолв per-call. OFF →
    # точный A1-baseline: политика не строится (`action` ∈ {tool,reply}),
    # `CHAT_SILENCE_*`/legacy-фолбэки как сегодня.
    DIRECT_DECISION_MAKING_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_DECISION_MAKING_ENABLED", True)
    # ── ASAP 7 (F5, P7-C-2): env-only ClassVar kill-switch fallback-
    # регистрации профиля группового чата по первому сообщению (outer-
    # middleware в bot.py + handlers/chat_lifecycle.maybe_ensure_group_
    # profile). default ON, Δ каталога = 0. OFF → профили создаются только
    # join-хендлерами (chat_member/my_chat_member) — прежнее поведение
    # message-роутинга байт-в-байт.
    CHAT_PROFILE_FALLBACK_ENABLED: ClassVar[bool] = _env_bool(
        "CHAT_PROFILE_FALLBACK_ENABLED", True)
    # ══ [F1-REGION-START] ASAP 7 (F1, architecture.md §1.6 + D-2) ══════════
    # env-only ClassVar (Δ каталога = 0; каталог-ключи flags.direct_l1_* /
    # limits.direct_l1_* / models.direct_l1_* добавляет F2 — код читает их
    # через hot.get с этими env-фолбэками, дублей нет).
    #   DIRECT_L1_ENABLED — emergency kill-switch L1-линии Direct (default
    #     ON; §4.3 AND-семантика с product-флагом flags.direct_l1_enabled).
    #     OFF → байт-в-байт прежний pipeline (fused Decision Task + System2).
    #   DIRECT_L1_CONTEXT_TOKENS / DIRECT_L1_TIMEOUT_SECONDS /
    #     DIRECT_L1_MAX_OUTPUT_TOKENS — код-дефолты каталог-ключей
    #     limits.direct_l1_context_tokens (1600, §1.5) / _timeout_seconds
    #     (15) / _max_output_tokens (512, JSON-бюджет).
    DIRECT_L1_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_L1_ENABLED", True)
    DIRECT_L1_CONTEXT_TOKENS: ClassVar[int] = _env_int_min(
        "DIRECT_L1_CONTEXT_TOKENS", 1600, 200)
    DIRECT_L1_TIMEOUT_SECONDS: ClassVar[int] = _env_int_min(
        "DIRECT_L1_TIMEOUT_SECONDS", 15, 1)
    DIRECT_L1_MAX_OUTPUT_TOKENS: ClassVar[int] = _env_int_min(
        "DIRECT_L1_MAX_OUTPUT_TOKENS", 512, 64)
    # ── D-2 фикс (обязательный, F1): заявленные env kill-switch'и Direct-
    # планов читаются response_extent.py через getattr(settings, ...), но не
    # были объявлены — env не влиял, rollback-контракт был мёртв. Объявлены
    # по паттерну SYSTEM2_DIRECT_ENABLED (:562).
    DIRECT_RESPONSE_PLAN_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_RESPONSE_PLAN_ENABLED", True)
    DIRECT_RICH_DELIVERY_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_RICH_DELIVERY_ENABLED", True)
    DIRECT_LONGFORM_MAX_OUTPUT_TOKENS: ClassVar[int] = _env_int_min(
        "DIRECT_LONGFORM_MAX_OUTPUT_TOKENS", 4096, 1)
    # ══ [F1-REGION-END] ════════════════════════════════════════════════════
    # ── ASAP-3.1 (round 1028, ADR-1028-3): env-only ClassVar kill-switch
    # реестра новых механизмов (default ON, резолв per-call, Δ каталога = 0).
    # Каждый OFF = байт-в-байт прежнее поведение (spec 10.2, паритет-тесты).
    #   MODEL_CAPACITY_RESOLVER_ENABLED — структурированный Model Capacity
    #     Resolver (precedence proven_limit → override → runtime →
    #     provider_catalog → exact registry → 1M estimated); OFF → прежний
    #     путь: карта MODEL_CONTEXT_WINDOWS + env CHAT_MODEL_CONTEXT_WINDOW
    #     + 1M estimated для неизвестной модели (не 16384).
    #   AUTO_BUDGET_RESOLVER_ENABLED — единый stage auto budget resolver
    #     поверх capacity; OFF → прежние per-stage бюджеты (Direct D2,
    #     Summary static hybrid 30000-путь).
    #   SUMMARY_COVERAGE_CHUNKING_ENABLED — lossless chunking + coverage
    #     метрики Summary L1; OFF → прежний single-pass pack (семантика
    #     «L1 truncated … skipped=…»).
    #   DIRECT_LLM_REACTION_ENABLED — выбор реакции LLM в Stage-1; OFF →
    #     детерминированные A8-наборы (текущее поведение) без LLM-вызова.
    #   UI_BUDGETS_SPLIT_ENABLED — разводка тумблера «Безлимит»/«Без суточных
    #     квот» в Miniapp; OFF → прежний объединённый toggle байт-в-байт.
    #   ANALYTICS_CONTEXT_BUDGETS_ENABLED — endpoint /api/analytics/
    #     context-budgets + блок «Автобюджеты» в Аналитике; OFF → endpoint
    #     скрыт (404), блок не рендерится, остальная страница без изменений.
    #   CONFIG_MIGRATION_INFO_LOGGING_ENABLED — штатное сохранение custom
    #     владельца логируется INFO; OFF → прежнее WARNING-логирование.
    MODEL_CAPACITY_RESOLVER_ENABLED: ClassVar[bool] = _env_bool(
        "MODEL_CAPACITY_RESOLVER_ENABLED", True)
    AUTO_BUDGET_RESOLVER_ENABLED: ClassVar[bool] = _env_bool(
        "AUTO_BUDGET_RESOLVER_ENABLED", True)
    # UR-21.18 (UR-C cluster C): model-aware output reserve для стадий
    # `direct.primary`/`direct.fallback`. ON — резерв считается от
    # физического `max_output` модели: max(1024, min(model_max, target+256)),
    # где target = явный потолок ответа стадии. OFF — точная прежняя
    # ratio-формула (rollback, byte-parity). env-only, без UI и без новой
    # per-chat настройки; значение ratio/override не сбрасывается.
    DIRECT_RESERVE_MODEL_AWARE_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_RESERVE_MODEL_AWARE_ENABLED", True)
    SUMMARY_COVERAGE_CHUNKING_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_COVERAGE_CHUNKING_ENABLED", True)
    DIRECT_LLM_REACTION_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_LLM_REACTION_ENABLED", True)
    UI_BUDGETS_SPLIT_ENABLED: ClassVar[bool] = _env_bool(
        "UI_BUDGETS_SPLIT_ENABLED", True)
    ANALYTICS_CONTEXT_BUDGETS_ENABLED: ClassVar[bool] = _env_bool(
        "ANALYTICS_CONTEXT_BUDGETS_ENABLED", True)
    CONFIG_MIGRATION_INFO_LOGGING_ENABLED: ClassVar[bool] = _env_bool(
        "CONFIG_MIGRATION_INFO_LOGGING_ENABLED", True)
    # ── ASAP-3.2 (round 1029, ADR-1028-5) — env-only kill-switch'и ────────
    #   DIRECT_LLM_DECISION_ENABLED (D11, §47–§52/§80) — REPLY/REACT/SILENT
    #     решает LLM в Stage-1 Decision Task; OFF (откат линии «LLM-driven
    #     autonomous decision») → прежний алгоритмический decision
    #     (матрица + Reaction_Task ASAP-3.1) байт-в-байт.
    #   SUMMARY_SEMANTIC_REDUCTION_ENABLED (D8/D9, §37–§43) — hierarchical
    #     semantic reduction + paged L2 вместо позиционного усечения
    #     FactPackage; OFF → прежний каскад caps/budget (ASAP-2/3.1).
    DIRECT_LLM_DECISION_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_LLM_DECISION_ENABLED", True)
    SUMMARY_SEMANTIC_REDUCTION_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_SEMANTIC_REDUCTION_ENABLED", True)
    # ADR-1028-3 (spec Q9): TTL кэша capacity. Remote catalogs (класс
    # OpenRouter) — 24 ч; локальные runtime-адаптеры (llama.cpp /props,
    # Ollama) — жёсткий потолок 300 с. Env-only, в каталог/обычный UI НЕ
    # попадает (§20: «не нужен пользователю»); в Advanced — read-only
    # source/age/fallback.
    MODEL_CAPACITY_CACHE_TTL_SECONDS: ClassVar[int] = _env_int_min(
        "MODEL_CAPACITY_CACHE_TTL_SECONDS", 86400, 1)
    # ── ASAP-3 (round 1028, ADR-1028-2 D1/D3/D10): env-only ClassVar
    # kill-switch единого Direct Context Composer + модель-aware capacity.
    # default ON, Δ каталога = 0 (в param_catalog НЕ входят; резолв per-call).
    # OFF → байт-в-байт прежний контекст-путь direct-чата (self-truncation
    # билдеров + старый `_apply_context_budget`; без новых событий/счётчиков).
    DIRECT_CONTEXT_COMPOSER_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_CONTEXT_COMPOSER_ENABLED", True)
    # ADR-1028-2 D1 (до ASAP-3.1) / ADR-1028-3 §39 (после): физическое окно
    # модели. ASAP-3.1 семантика: 0/None = Auto (developer override НЕ задан);
    # >0 = Developer override (приоритет 1 резолвера); -1 никогда не capacity
    # (только policy Unlimited). Каталог-ключ `models.chat_context_window_override`
    # (int, группа models_llm) читает ЭТО поле как env-дефолт (hot-first).
    CHAT_MODEL_CONTEXT_WINDOW: ClassVar[int | None] = _env_int_optional(
        "CHAT_MODEL_CONTEXT_WINDOW", None)
    # SMART-EXECUTION-RELIABILITY-01 (stage D1, owner 14.11.2026):
    # заводское окно НЕИЗВЕСТНОЙ модели — 1 000 000 токенов, планировочная
    # оценка (НЕ подтверждённая ёмкость провайдера). Прежний аварийный
    # 16384 как универсальный fallback удалён: он молча занижал реальные
    # 128K/1M-модели. Значение остаётся env-настройкой для конкретного
    # деплоя; намеренно заданные реальные лимиты известных моделей
    # (`MODEL_CONTEXT_WINDOWS`/каталог провайдера) оно не переопределяет.
    CHAT_UNKNOWN_MODEL_WINDOW: ClassVar[int] = _env_int_min(
        "CHAT_UNKNOWN_MODEL_WINDOW", 1_000_000, 1024)
    # ADR-1028-2 D4/D5/D6/D7: границы composer-эвристик (env-only ClassVar).
    CHAT_EPISODE_GAP_SECONDS: ClassVar[int] = _env_int_min(
        "CHAT_EPISODE_GAP_SECONDS", 300, 1)
    CHAT_EPISODE_MAX_MESSAGES: ClassVar[int] = _env_int_min(
        "CHAT_EPISODE_MAX_MESSAGES", 40, 1)
    CHAT_EPISODE_MAX_COUNT: ClassVar[int] = _env_int_min(
        "CHAT_EPISODE_MAX_COUNT", 2, 1)
    CHAT_FRESH_TAIL_MIN_MESSAGES: ClassVar[int] = _env_int_min(
        "CHAT_FRESH_TAIL_MIN_MESSAGES", 20, 1)
    CHAT_MIDDLE_MAX_MESSAGES: ClassVar[int] = _env_int_min(
        "CHAT_MIDDLE_MAX_MESSAGES", 60, 1)
    CHAT_THREAD_WALK_MAX: ClassVar[int] = _env_int_min(
        "CHAT_THREAD_WALK_MAX", 40, 1)
    # ADR-1028-2 D8: окно независимого признака «бот недавно отвечал»
    # (сек; больше НЕ приравнивается к reply_to_bot — фикс §23).
    CHAT_BOT_REPLIED_RECENTLY_SECONDS: ClassVar[int] = _env_int_min(
        "CHAT_BOT_REPLIED_RECENTLY_SECONDS", 600, 0)
    # ── ASAP-3 (round 1028, ADR-1028-2 D9): env-only ClassVar kill-switch
    # Silent-подтверждения 🗿 (intentional direct silence). default ON,
    # Δ каталога = 0 (per-chat-тумблер — отдельный каталог-ключ
    # `flags.chat_silent_ack_enabled`). OFF → тишина без 🗿 (паритет).
    DIRECT_SILENT_ACK_ENABLED: ClassVar[bool] = _env_bool(
        "DIRECT_SILENT_ACK_ENABLED", True)
    # ── Раунд 10.26 (A8, ADR-1026-21 D10): env-only ClassVar kill-switch
    # механики исполнения реакции (§41: доступность/детерминированная
    # альтернатива/отказ, контекстный стандартный эмодзи, no-text-on-error).
    # default ON, Δ каталога = 0 (в param_catalog НЕ входит). Резолв per-call.
    # OFF → точный legacy: фиксированная 🗿, одиночная best-effort-попытка,
    # без fallback/таксономии (hot-откат к pre-A8).
    REACTION_MECHANICS_ENABLED: ClassVar[bool] = _env_bool(
        "REACTION_MECHANICS_ENABLED", True)
    # ── Раунд 10.26 (A9, ADR-1026-22 D3): env-only ClassVar kill-switch
    # эмиссии диагностических событий §49 (децisions/tools/reaction/image) в
    # существующий ExecutionGraph. default ON, Δ каталога = 0 (в param_catalog
    # НЕ входит; новых PG-ключей/Settings нет). Резолв per-call. OFF → 0
    # событий/узлов, поведение и логи baseline (паритет; hot-откат).
    AGENTIC_EVENTS_ENABLED: ClassVar[bool] = _env_bool(
        "AGENTIC_EVENTS_ENABLED", True)
    # ── Раунд 10.23 (F4, ADR-1023-4 D3/D6): env-only ClassVar kill-switch
    # динамического анти-клише кэша. default ON, Δ каталога = 0 (в
    # param_catalog не входит). OFF → `anticliche_cache.get_rules()` = (),
    # недельный воркер НЕ регистрируется → работает только захардкоженный
    # детектор (байт-в-байт 10.22). Промпты/scrubber фича не трогает.
    DYNAMIC_ANTICLICHE_ENABLED: ClassVar[bool] = _env_bool(
        "DYNAMIC_ANTICLICHE_ENABLED", True)
    # ── Раунд 10.24 (F7, ADR-1024-3 D1/D2): потолок динамических клише и
    # задержка первого прогона крона после деплоя.
    #   * ANTICLICHE_MAX_PATTERNS — регулируемый лимит (каталог
    #     `limits.anticliche_max_patterns`, default 200). Резолв — через
    #     `anticliche_cache.max_patterns()` (hot → этот дефолт → clamp 1..1000).
    #   * ANTICLICHE_FIRST_RUN_DELAY_MINUTES — env-only ClassVar (default 5,
    #     Δ каталога = 0): первый тик недельного воркера планируется вскоре
    #     после старта, далее IntervalTrigger(days=7, jitter=3600).
    ANTICLICHE_MAX_PATTERNS: int = _env_int("ANTICLICHE_MAX_PATTERNS", 200)
    ANTICLICHE_FIRST_RUN_DELAY_MINUTES: ClassVar[int] = _env_int(
        "ANTICLICHE_FIRST_RUN_DELAY_MINUTES", 5)
    # ── Раунд 10.23 (F5, ADR-1023-5 §D1/D6): env-only ClassVar-рубильники
    # генерации изображений. Δ каталога = 0 (в param_catalog НЕ входят).
    # IMAGE_GENERATION_ENABLED — мастер-килсвитч фичи (default ON); вместе с
    # каталоговым тумблером `flags.image_generation_module_enabled` гейтит
    # 9-й инструмент `generate_image` и ключевик-пре-гейт. OFF (любой из двух)
    # → прямой чат байт-в-байт прежний.
    # IMAGE_REQUEST_TIMEOUT_SECONDS / IMAGE_MAX_BYTES — таймаут запроса к
    # провайдеру (default 90 c) и потолок скачиваемых байтов (default 9 MB,
    # ниже лимита Telegram sendPhoto 10 MB). Секретов здесь нет.
    IMAGE_GENERATION_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_GENERATION_ENABLED", True)
    IMAGE_REQUEST_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "IMAGE_REQUEST_TIMEOUT_SECONDS", 90.0)
    IMAGE_MAX_BYTES: ClassVar[int] = _env_int(
        "IMAGE_MAX_BYTES", 9 * 1024 * 1024)
    # ── Раунд 10.23 (F6, ADR-1023-6 §Decision 10): env-only ClassVar kill-switch
    # обложек/Article саммари. default ON, Δ каталога = 0 (в param_catalog НЕ
    # входит). OFF → обычное текстовое саммари: ни генерации обложки, ни
    # `sendRichMessage` (Article-ветка пропускается).
    SUMMARY_COVER_ARTICLE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_COVER_ARTICLE_ENABLED", True)
    # ── Хотфикс-3 (round10.25, ADR-1025-7 D1): env-only ClassVar kill-switch
    # обложки на FALLBACK-пути саммари. default ON, Δ каталога = 0 (в
    # param_catalog НЕ входит). ON → при фолбэке Stage-1 («Редактор») саммари
    # НЕ теряет обложку: visual-промпт выводится из текста и уходит rich
    # (прежний `SUMMARY_COVER_ARTICLE_ENABLED`-путь). OFF → plain-фолбэк
    # байт-в-байт как до хотфикса (обратимость без `git revert`).
    SUMMARY_COVER_FALLBACK_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_COVER_FALLBACK_ENABLED", True)
    # ── Хотфикс-5 (round10.25): env-only ClassVar окна/ретраев генерации
    # обложки. Δ каталога = 0 (в param_catalog НЕ входят).
    # Почему окно 180 c, а не прежние 90: замеры успешных генераций nano-gpt
    # давали ~83 c — окно 90 c было «впритык» и таймаутило на провайдерском
    # джиттере (ReadTimeout в авто-прогоне 07:00). 180 c ≈ 2× наблюдаемого
    # p-max + запас. Суммарный бюджет строго ограничен: ретраятся только
    # транзиентные отказы (timeout/сеть/http_429/502/503/504), внутренний
    # HTTP-ретрай на период обложки отключён, а каждая попытка обёрнута реальным
    # дедлайном (POST+скачивание вместе) → worst-case = attempts × окно +
    # backoff = 2×180 + 2 = 362 c. `IMAGE_REQUEST_TIMEOUT_SECONDS` (90) остаётся
    # (диагностика `probe` и default генерации) — прежние настройки не ломаются.
    # Резолверы клампят: окно (≤0 → 180, cap 600), attempts [1, 5], backoff [0, 30].
    IMAGE_ATTEMPT_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "IMAGE_ATTEMPT_TIMEOUT_SECONDS", 180.0)
    IMAGE_GENERATION_MAX_ATTEMPTS: ClassVar[int] = _env_int(
        "IMAGE_GENERATION_MAX_ATTEMPTS", 2)
    IMAGE_GENERATION_RETRY_BACKOFF_SECONDS: ClassVar[float] = _env_float(
        "IMAGE_GENERATION_RETRY_BACKOFF_SECONDS", 2.0)
    # ── ASAP-3.2 (round1029, ADR-1028-5 D4/D5) — MediaExecutionPolicy.
    # Единый resolver `provider+model+operation` вместо трёх независимых
    # env-истин 90/180/240 (§22/§27). Env-окна выше (и
    # COVER_STYLE_EDIT_TIMEOUT_SECONDS) остаются как migration evidence —
    # становятся cold-start-дефолтами политики. Все ключи env-only
    # (developer-level, НЕ UI knobs, Δ каталога = 0). Kill-switch OFF →
    # байт-в-байт прежние окна (rollback §80).
    MEDIA_EXECUTION_POLICY_ENABLED: ClassVar[bool] = _env_bool(
        "MEDIA_EXECUTION_POLICY_ENABLED", True)
    MEDIA_COLD_DEADLINE_GENERATE_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_COLD_DEADLINE_GENERATE_SECONDS", 180.0)
    MEDIA_COLD_DEADLINE_EDIT_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_COLD_DEADLINE_EDIT_SECONDS", 240.0)
    MEDIA_COLD_DEADLINE_PREVIEW_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_COLD_DEADLINE_PREVIEW_SECONDS", 240.0)
    MEDIA_MIN_DEADLINE_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_MIN_DEADLINE_SECONDS", 60.0)
    MEDIA_HARD_SAFETY_CEILING_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_HARD_SAFETY_CEILING_SECONDS", 900.0)
    MEDIA_ADAPTIVE_SAFETY_FACTOR: ClassVar[float] = _env_float(
        "MEDIA_ADAPTIVE_SAFETY_FACTOR", 1.5)
    MEDIA_ADAPTIVE_MIN_SAMPLES: ClassVar[int] = _env_int(
        "MEDIA_ADAPTIVE_MIN_SAMPLES", 5)
    # §28: connect / read-inactivity / poll-request / total deadline —
    # различные окна. read-inactivity применяется К ОТДЕЛЬНОМУ запросу
    # (poll/stream); для sync-only провайдеров (remote_progress=none, ответ
    # приходит только в конце) read-окно = total deadline (сокет молчит до
    # готовности — это НЕ признак смерти).
    MEDIA_CONNECT_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_CONNECT_TIMEOUT_SECONDS", 15.0)
    MEDIA_INACTIVITY_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_INACTIVITY_TIMEOUT_SECONDS", 60.0)
    MEDIA_POLL_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "MEDIA_POLL_TIMEOUT_SECONDS", 30.0)
    # §31: image fallback (terminal primary failure → fallback provider/
    # model). Пустые значения (default) → fallback не настроен, поведение
    # прежнее. НЕ UI-настройка.
    IMAGE_FALLBACK_BASE_URL: ClassVar[str] = os.getenv(
        "IMAGE_FALLBACK_BASE_URL", "")
    IMAGE_FALLBACK_MODEL: ClassVar[str] = os.getenv("IMAGE_FALLBACK_MODEL", "")
    # ── ASAP-3.2 (ADR-1028-5 D1/D2) — GraphRAG shadow rebuild. Δ SQLite DDL
    # = 0 (shadow — идемпотентный CREATE VIRTUAL TABLE IF NOT EXISTS; v19 не
    # меняется, v20-бронь `mca-04b` не занимаем). Все ключи env-only.
    GRAPHRAG_SHADOW_REBUILD_ENABLED: ClassVar[bool] = _env_bool(
        "GRAPHRAG_SHADOW_REBUILD_ENABLED", True)
    GRAPHRAG_REBUILD_BATCH: ClassVar[int] = _env_int(
        "GRAPHRAG_REBUILD_BATCH", 50)
    GRAPHRAG_REBUILD_SLEEP_SECONDS: ClassVar[float] = _env_float(
        "GRAPHRAG_REBUILD_SLEEP_SECONDS", 0.5)
    # §8/§67: cooldown повторного WARNING «not serviceable» при НЕИЗМЕННОМ
    # состоянии (первое появление/смена состояния — WARNING всегда).
    GRAPHRAG_GEN_WARN_COOLDOWN_SECONDS: ClassVar[float] = _env_float(
        "GRAPHRAG_GEN_WARN_COOLDOWN_SECONDS", 300.0)
    # ── ASAP-4 волна A (ADR-1028-7 D1/AM-1, spec §1/§8.2) — Embedding
    # Control Plane. Все ключи env-only; default ON, OFF = бит-в-бит прежний
    # контур (21-аттемпный каскад llm_client+summary_memory, honest-terminal
    # rebuild). Единственный default-OFF — EMBED_ASYNC_BATCH_ENABLED.
    EMBED_CONTROL_PLANE_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_CONTROL_PLANE_ENABLED", True)
    EMBED_QUOTA_GROUP_COOLDOWN_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_QUOTA_GROUP_COOLDOWN_ENABLED", True)
    EMBED_PRIORITY_SCHEDULER_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_PRIORITY_SCHEDULER_ENABLED", True)
    EMBED_ADAPTIVE_CONCURRENCY_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_ADAPTIVE_CONCURRENCY_ENABLED", True)
    EMBED_ASYNC_BATCH_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_ASYNC_BATCH_ENABLED", False)   # gated; live-верификация ДО включения (§16)
    # Developer bounds (§19/§20/§33 — advanced-настройки, обычному админу
    # менять не нужно; AIMD живёт внутри них):
    EMBED_CONCURRENCY_MIN: ClassVar[int] = _env_int_min(
        "EMBED_CONCURRENCY_MIN", 1, 1)
    EMBED_CONCURRENCY_MAX: ClassVar[int] = _env_int_min(
        "EMBED_CONCURRENCY_MAX", 4, 1)
    EMBED_BATCH_MIN: ClassVar[int] = _env_int_min("EMBED_BATCH_MIN", 8, 1)
    EMBED_BATCH_MAX: ClassVar[int] = _env_int_min("EMBED_BATCH_MAX", 50, 1)
    # ADR-1028-7 AM-1: bounded retry horizon (wall-clock pause-циклов) —
    # исчерпание → terminal failed (критерий §25).
    EMBED_RETRY_HORIZON_HOURS: ClassVar[float] = _env_float_min(
        "EMBED_RETRY_HORIZON_HOURS", 24.0, 0.1)
    # Spec A.2: честный Retry-After — hard safety ceiling (НЕ min(30, 8)).
    EMBED_RETRY_AFTER_CEILING_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_RETRY_AFTER_CEILING_SECONDS", 300.0, 1.0)
    # Провайдер часто не отдаёт Retry-After (прод-факт Q4) — дефолт-кулдаун
    # для RPM/unknown-класса; developer bound, не магический процент.
    EMBED_RATE_LIMIT_DEFAULT_COOLDOWN_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_RATE_LIMIT_DEFAULT_COOLDOWN_SECONDS", 20.0, 1.0)
    # §21: граница burst-pressure vs quota-unavailable (429 + RA > порога
    # или daily/spend-класс → group exhausted, не лечится concurrency).
    EMBED_BURST_PRESSURE_MAX_RA_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_BURST_PRESSURE_MAX_RA_SECONDS", 60.0, 1.0)
    # ── Corrective pass T-4503 (design-fix D1/D2/D5): kind-aware парковка
    # spend/daily-группы при 429 БЕЗ Retry-After + нелинейный resume-backoff.
    # env-only, default ON; OFF = бит-в-бит 2.58.45. ΔDDL = 0.
    EMBED_QUOTA_KIND_PARKING_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_QUOTA_KIND_PARKING_ENABLED", True)
    # D1: парковка до оценки reset — конец суток UTC + safety-margin (прод-
    # кейс Gemini: 429 spend без Retry-After; точный reset провайдера НЕ
    # asserting — note/панель честно помечают оценку).
    EMBED_QUOTA_RESET_MARGIN_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_QUOTA_RESET_MARGIN_SECONDS", 300.0, 0.0)
    # D1: env-оверрайд оценки reset (>0 → фиксированный горизонт вместо
    # utc-day-end, если владельцу эмпирически известен реальный reset).
    EMBED_QUOTA_RESET_HORIZON_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_QUOTA_RESET_HORIZON_SECONDS", 0.0, 0.0)
    # D1: верхний cap длительности парковки (не бесконечный горизонт).
    EMBED_QUOTA_PARK_MAX_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_QUOTA_PARK_MAX_SECONDS", 86400.0, 1.0)
    # D2: нелинейный backoff auto-resume (×2 за подряд-exhausted-паузу,
    # потолок ниже, джиттер ≤25%); OFF → дефолт-кулдаун без нелинейности.
    EMBED_RESUME_BACKOFF_ENABLED: ClassVar[bool] = _env_bool(
        "EMBED_RESUME_BACKOFF_ENABLED", True)
    EMBED_RESUME_BACKOFF_MAX_SECONDS: ClassVar[float] = _env_float_min(
        "EMBED_RESUME_BACKOFF_MAX_SECONDS", 3600.0, 1.0)
    # §12: произвольный пул credentials БЕЗ новых env-переменных на ключ —
    # добавочные ключи списком (запятая/точка-с-запятой; R17: значения не
    # логируются). Три нынешних ключа остаются entries (primary + fallback1/2).
    EMBEDDING_EXTRA_API_KEYS: ClassVar[str] = _env_str(
        "EMBEDDING_EXTRA_API_KEYS", "")
    # §5 лестница, шаг 3: явный developer-label квота-групп по алиасам
    # («primary:g1,fallback_1:g1,fallback_2:g2»). Без labels все ключи
    # остаются `unknown` = ОДНА общая группа (safe default, прод-факт Q1).
    EMBEDDING_QUOTA_GROUP_LABELS: ClassVar[str] = _env_str(
        "EMBEDDING_QUOTA_GROUP_LABELS", "")
    # Gemini-факт (§14): input ≤ 2048 token/item — lossless сегментация до
    # embed (silent truncation запрещён). Значение — capability адаптера,
    # здесь только дефолт для OpenAI-compatible без метаданных.
    EMBED_DEFAULT_TOKEN_LIMIT_PER_ITEM: ClassVar[int] = _env_int_min(
        "EMBED_DEFAULT_TOKEN_LIMIT_PER_ITEM", 2048, 128)
    # ── ASAP-4 волна B (ADR-1028-7 D6, spec §2/§8.2) — Cover Style
    # production path. env-only, default ON; OFF = бит-в-бит прежний контур:
    # без selection snapshot/COVER_STYLE_SELECTION и без видимых fail-open
    # выходов (SKIPPED/distinct reason codes/provenance-on-skip) — события
    # COVER_* и порядок вызовов ровно как до волны B (parity-тест).
    COVER_STYLE_SNAPSHOT_ENABLED: ClassVar[bool] = _env_bool(
        "COVER_STYLE_SNAPSHOT_ENABLED", True)
    # ── ASAP-4 волна C (ADR-1028-7 D7, spec §3/§8.2) — Summary full-window.
    # env-only, default ON; OFF = бит-в-бит прежний контур:
    #   * SUMMARY_L1_CAPACITY_GUARD_ENABLED — OFF: too_many_facts → invalid →
    #     fallback package (прод-кейс Q17: 31+ фактов гильотинили весь L1);
    #   * SUMMARY_QUOTE_REPAIR_ENABLED — OFF: прежняя validator-матрица
    #     (§50.20: именная цитата reject даже при найденном тексте);
    #   * SUMMARY_LEGACY_FULL_WINDOW_ENABLED — OFF: тихий XML 50k hard stop
    #     (прод: 307/688 сообщений молча).
    SUMMARY_L1_CAPACITY_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L1_CAPACITY_GUARD_ENABLED", True)
    SUMMARY_QUOTE_REPAIR_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_QUOTE_REPAIR_ENABLED", True)
    SUMMARY_LEGACY_FULL_WINDOW_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LEGACY_FULL_WINDOW_ENABLED", True)
    # ── ASAP-4 волна D (ADR-1028-7 D3/D5, spec §4/§8.2) — Hybrid L2
    # Writer/Reviewer bounded revision (SUPERSEDE «L2 correction retry НЕ
    # вводится»). env-only, default ON; OFF = бит-в-бит прежний контур:
    #   * SUMMARY_L2_REVIEW_ENABLED — master: OFF → L2 без Reviewer/Revision
    #     (invalid → Legacy немедленно, single-call; old prompt живёт как
    #     legacy-вариант миграции PREV_*_R1028_ASAP4);
    #   * SUMMARY_REVISION_PATCH_ENABLED — OFF → revision полным документом
    #     (если master ON; деградация НЕ до Legacy, обе ветки bounded).
    SUMMARY_L2_REVIEW_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L2_REVIEW_ENABLED", True)
    SUMMARY_REVISION_PATCH_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_REVISION_PATCH_ENABLED", True)
    # ── ASAP-4 волна E (ADR-1028-7 D8, spec §5 E.1/§8.2) — Pipeline
    # Analytics. env-only, default ON; OFF → стадийные события пайплайна
    # Саммари не эмитятся в mca_events, Run Inspector строит вид из
    # state-проекций (in-memory снапшоты прогона + события COVER_* волны B).
    # Δ каталога = 0 (env-only ClassVar, как соседние флаги волн).
    SUMMARY_PIPELINE_EVENTS_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_PIPELINE_EVENTS_ENABLED", True)
    # ── ASAP 4.1 (round 1030, epик asap-4-1-durable-whole-window-summary,
    # spec §1 A.1–A.3 + §11.1, ADR-1028-8 D1/D2) — env-only kill-switches
    # зоны A. default ON; OFF = бит-в-бит контур 2.58.46 (parity-тест).
    # Δ каталога = 0 (в param_catalog НЕ входят; резолв per-call).
    #   SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED — per-run durable snapshot
    #     окна в SQLite `summary_source_windows` (v24); OFF → snapshot не
    #     пишется (in-memory rows) — бит-в-бит 2.58.46.
    #   SUMMARY_WHOLE_WINDOW_FIRST_ENABLED — master whole-window-first:
    #     режим входа L1 решает capacity engine по фактическому serialized
    #     prompt (цепочка приоритетов §5 владельца); OFF → прежний
    #     planning-estimate sharding/статические бюджеты байт-в-бит.
    #   SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED — CoverageLedger в режиме
    #     CAPACITY_OVERFLOW (XOR-покрытие, восстановление сегмента, честный
    #     degraded); OFF → прежний lossless-chunking без ledger-семантики.
    SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED", True)
    SUMMARY_WHOLE_WINDOW_FIRST_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_WHOLE_WINDOW_FIRST_ENABLED", True)
    SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED", True)
    # Retention durable snapshot'ов SourceWindow (TTL-очистка только новым
    # cleanup'ом; env-only, Δ каталога = 0).
    SUMMARY_SOURCE_WINDOW_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "SUMMARY_SOURCE_WINDOW_RETENTION_DAYS", 7, 1)
    # ── ASAP 4.1 волна 3 (round 1030, spec §2 B.1–B.4 + §3, §11.1; ADR-1028-8
    # D3/D4) — env-only kill-switches зоны B/C. default ON; OFF = бит-в-бит
    # контур 2.58.46 (parity-тест). Δ каталога = 0 (в param_catalog НЕ входят;
    # резолв per-call; прецедент summary_l1_capacity.capacity_guard_enabled).
    #   SUMMARY_L1_SEMANTIC_MAP_ENABLED — L1 выходной контракт semantic map v1
    #     (B.1); OFF → L1 держит §95-v2 с too_many_facts-валидацией.
    #   SUMMARY_WRITER_SOURCE_INPUT_ENABLED — Writer получает Full SourceWindow
    #     первоклассно (B.3; AM-4); OFF → FactPackage-центричный вход.
    #   SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED — Legacy от SourceWindow +
    #     capacity-aware ветка (зона C); OFF → контур Legacy full-window
    #     2.58.46, включая действующие капы окна.
    #   SUMMARY_L1_HINT_MAX_CHARS / SUMMARY_L1_MAP_MAX_TOKENS — output-бюджеты
    #     semantic map (developer deep, spec §8.1; D9).
    SUMMARY_L1_SEMANTIC_MAP_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L1_SEMANTIC_MAP_ENABLED", True)
    SUMMARY_WRITER_SOURCE_INPUT_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_WRITER_SOURCE_INPUT_ENABLED", True)
    SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED", True)
    SUMMARY_L1_HINT_MAX_CHARS: ClassVar[int] = _env_int_min(
        "SUMMARY_L1_HINT_MAX_CHARS", 160, 1)
    SUMMARY_L1_MAP_MAX_TOKENS: ClassVar[int] = _env_int_min(
        "SUMMARY_L1_MAP_MAX_TOKENS", 6000, 1)
    # ── ASAP 4.2 (round 1031, epик asap-4-2-summary-surgical-reliability,
    # spec §1 + §6; ADR-1028-10 D1) — env-only kill-switches зоны D1.
    # default ON; OFF = бит-в-бит контур 2.58.47 (parity-тест). Δ каталога
    # = 0 (в param_catalog НЕ входят; резолв per-call).
    #   SUMMARY_SOURCE_ANCHORS_ENABLED — self-validating source anchors +
    #     SourceAnchorMap + L1 map v2 + code-unassigned (AM-1).
    #   SUMMARY_L1_ANCHOR_REPAIR_ENABLED — local L1 anchor repair вместо
    #     invalidate (R8-B).
    #   SUMMARY_L2_EVIDENCE_REPAIR_ENABLED — L2 evidence repair не убивает
    #     document (R8-C).
    #   SUMMARY_L2_TARGETED_REVISION_ENABLED — structured Reviewer verdict +
    #     targeted Writer revision (R8-D).
    SUMMARY_SOURCE_ANCHORS_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_SOURCE_ANCHORS_ENABLED", True)
    SUMMARY_L1_ANCHOR_REPAIR_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L1_ANCHOR_REPAIR_ENABLED", True)
    SUMMARY_L2_EVIDENCE_REPAIR_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L2_EVIDENCE_REPAIR_ENABLED", True)
    SUMMARY_L2_TARGETED_REVISION_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L2_TARGETED_REVISION_ENABLED", True)
    #   ASAP 4.2 Step 2c-1 (spec §3–§4 + §6; ADR-1028-10 D3/D4) — env-only
    #   kill-switches зоны D3/D4. default ON; OFF = бит-в-бит контур 2.58.47
    #   (parity-тест каждой зоны). Δ каталога = 0 (в param_catalog НЕ входят;
    #   резолв per-call).
    #     SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED — capacity precedence
    #       override(уровень 1) → live provider/model metadata → live route
    #       metadata → fresh provider cache → internal registry → unknown
    #       (AMEND ADR-1028-8 D2).
    #     SUMMARY_OUTPUT_RESERVE_CAPABILITY_ENABLED — capability-aware output
    #       reserve (effective_context/max_output/target_output/safety_margin)
    #       вместо вечного 4000; ratio-floor только при unknown max_output.
    SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED", True)
    SUMMARY_OUTPUT_RESERVE_CAPABILITY_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_OUTPUT_RESERVE_CAPABILITY_ENABLED", True)
    #     COVER_STYLE_PROVIDER_ROUTES_ENABLED — provider-specific image edit
    #       routes (Image API `input_references` ИЛИ Image Edits
    #       `imageDataUrl(s)`/multipart) по discovered endpoint-metadata;
    #       OFF → прежний `{base_url}/images` + `input_references`.
    #     IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED — dynamic prompt-limit discovery/
    #       cache (override→live model→live route→verified registry→cached
    #       runtime→unknown); НИКАКОГО hardcode 800.
    #     IMAGE_PROMPT_SEMANTIC_COMPRESSION_ENABLED — P0–P3 compiler с
    #       семантическим сжатием (P0+P1 не режутся, без `[:N]`).
    COVER_STYLE_PROVIDER_ROUTES_ENABLED: ClassVar[bool] = _env_bool(
        "COVER_STYLE_PROVIDER_ROUTES_ENABLED", True)
    IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_PROMPT_LIMIT_DYNAMIC_ENABLED", True)
    IMAGE_PROMPT_SEMANTIC_COMPRESSION_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_PROMPT_SEMANTIC_COMPRESSION_ENABLED", True)
    # ── ASAP 4.1 волна 4 (round 1030, spec §4 зона D, §11.1; ADR-1028-8 D5)
    # — env-only kill-switches/цифры LLMExecutionSupervisor. default ON
    # (кроме Mode A/B слотов — честная база OFF до live-верификации
    # провайдеров, прецедент EMBED_ASYNC_BATCH_ENABLED); OFF = бит-в-бит
    # контур 2.58.46. Δ каталога = 0 (в param_catalog НЕ входят; developer
    # deep — spec §8.1/D9; резолв per-call; клампы — на чтении в
    # summary_llm_supervisor, прецедент media_execution._f).
    #   SUMMARY_LLM_SUPERVISOR_ENABLED — Supervisor: единый владелец
    #     retry/fallback/deadline для Summary-пайплайна (L1/L2/Writer/
    #     Reviewer/Revision/Legacy); attempt-потолок ≤4 HTTP на логический
    #     вызов (1 primary + ≤1 transport-retry + ≤1 fallback + ≤1 fallback
    #     transport-retry); вложенные retry-циклы демонтированы. Прочие
    #     потребители llm_client (Direct/STT/image/embeddings) НЕ тронуты.
    #   SUMMARY_LLM_HARD_DEADLINE_SECONDS — hard fuse (последняя аварийная
    #     защита, clamp [600, 7200]; НЕ health-метрика).
    #   SUMMARY_LLM_INACTIVITY_SECONDS — порог неактивности watchdog'а
    #     (adaptive поверх телеметрии; clamp [60, 900]).
    #   SUMMARY_LLM_COLD_{TTFA,GENERATION}_{SYNC,ASYNC,STREAM}_SECONDS —
    #     cold defaults watchdog'а per execution mode (spec D.4).
    #   SUMMARY_LLM_{ASYNC,STREAMING}_MODE_ENABLED — контрактные слоты Mode
    #     A (async job) / Mode B (streaming); ON активирует слот ТОЛЬКО при
    #     верифицированном провайдер-адаптере (сейчас нет → декларации
    #     честные: opaque_sync_only=True, mode = C).
    SUMMARY_LLM_SUPERVISOR_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LLM_SUPERVISOR_ENABLED", True)
    SUMMARY_LLM_HARD_DEADLINE_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_HARD_DEADLINE_SECONDS", 3600.0)
    SUMMARY_LLM_INACTIVITY_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_INACTIVITY_SECONDS", 300.0)
    SUMMARY_LLM_COLD_TTFA_SYNC_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_TTFA_SYNC_SECONDS", 120.0)
    SUMMARY_LLM_COLD_GENERATION_SYNC_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_GENERATION_SYNC_SECONDS", 900.0)
    SUMMARY_LLM_COLD_TTFA_ASYNC_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_TTFA_ASYNC_SECONDS", 60.0)
    SUMMARY_LLM_COLD_GENERATION_ASYNC_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_GENERATION_ASYNC_SECONDS", 1200.0)
    SUMMARY_LLM_COLD_TTFA_STREAM_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_TTFA_STREAM_SECONDS", 60.0)
    SUMMARY_LLM_COLD_GENERATION_STREAM_SECONDS: ClassVar[float] = _env_float(
        "SUMMARY_LLM_COLD_GENERATION_STREAM_SECONDS", 1800.0)
    SUMMARY_LLM_ADAPTIVE_MIN_SAMPLES: ClassVar[int] = _env_int_min(
        "SUMMARY_LLM_ADAPTIVE_MIN_SAMPLES", 3, 1)
    SUMMARY_LLM_ADAPTIVE_SAFETY_FACTOR: ClassVar[float] = _env_float(
        "SUMMARY_LLM_ADAPTIVE_SAFETY_FACTOR", 1.5)
    SUMMARY_LLM_ASYNC_MODE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LLM_ASYNC_MODE_ENABLED", False)
    SUMMARY_LLM_STREAMING_MODE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LLM_STREAMING_MODE_ENABLED", False)
    # ── ASAP 4.1 волна 5 (round 1030, spec §5 зона E + §11.1; ADR-1028-8
    # D6) — env-only kill-switch durable SummaryRun. default ON; OFF =
    # бит-в-бит контур 2.58.46 (runs не персистятся, resume/идемпотентность
    # публикации выключены). Δ каталога = 0 (в param_catalog НЕ входит;
    # резолв per-call).
    SUMMARY_RUN_DURABLE_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_RUN_DURABLE_ENABLED", True)
    # ── ASAP 4.1 волна 6 (round 1030, spec §6 F.2 + §11.1; ADR-1028-8 D7.2)
    # — env-only kill-switch лестницы наследования Style-слота (Medved
    # Press fix §35): профиль «По умолчанию (глобальная настройка)» →
    # global default image-edit provider+model. default ON; OFF → текущий
    # resolver байт-в-бит. Δ каталога = 0 (в param_catalog НЕ входит).
    SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED", True)
    # Developer bounds планировщика L1 (§52: source size/messages/reply
    # density/expected facts/output reserve). Δ каталога = 0 (env-only).
    SUMMARY_L1_TARGET_FACTS_PER_CHUNK: ClassVar[int] = _env_int_min(
        "SUMMARY_L1_TARGET_FACTS_PER_CHUNK", 24, 4)
    SUMMARY_L1_FACT_DENSITY_MESSAGES_PER_FACT: ClassVar[int] = _env_int_min(
        "SUMMARY_L1_FACT_DENSITY_MESSAGES_PER_FACT", 12, 1)
    # ── Раунд 10.24 (F12, ADR-1024-4 D1/D2): env-only ClassVar-рубильники
    # универсального payload изображений и капа промпта обложки. Δ каталога = 0.
    #   * IMAGE_MODEL_COMPAT_ENABLED — ON: POST-тело строго
    #     `{prompt, model, n:1}` (любая OpenAI-совместимая модель, без
    #     `size`/`response_format`); OFF → прежнее тело (byte-identical,
    #     откат). ВНИМАНИЕ: область действия — ВСЯ генерация изображений
    #     (обложка саммари, tool `generate_image`, пре-гейт прямого чата), а
    #     не только обложка (L1 review iter1).
    #   * SUMMARY_COVER_PROMPT_MAX_CHARS / SUMMARY_COVER_STYLE_MAX_CHARS —
    #     общий кап финального промпта (стиль+visual) и отдельный кап стиля;
    #     стиль сохраняется приоритетно, при переполнении режется visual.
    #     (Эти два — действительно только про обложку саммари.)
    IMAGE_MODEL_COMPAT_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_MODEL_COMPAT_ENABLED", True)
    # ── IMG-SIM-01 (owner 05.12.2026): изолированный симулятор ВНЕШНЕГО
    # провайдера изображений для инженерной/живой приёмки. Заводское значение
    # — OFF (production-маршрут и провайдер не меняются). Включается только
    # доверенной серверной конфигурацией; обычный пользователь не может
    # активировать его текстом/callback/API. STATE — путь durable-маркера
    # доверенного тестового контекста (переживает рестарт; без него контекст
    # только in-process и потеря = fail-closed без платного вызова).
    IMAGE_PROVIDER_SIMULATION_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_PROVIDER_SIMULATION_ENABLED", False)
    IMAGE_PROVIDER_SIMULATION_STATE: ClassVar[str] = _env_str(
        "IMAGE_PROVIDER_SIMULATION_STATE", "")
    SUMMARY_COVER_PROMPT_MAX_CHARS: ClassVar[int] = _env_int(
        "SUMMARY_COVER_PROMPT_MAX_CHARS", 1000)
    SUMMARY_COVER_STYLE_MAX_CHARS: ClassVar[int] = _env_int(
        "SUMMARY_COVER_STYLE_MAX_CHARS", 500)
    # ── ASAP 7 (F6, epik asap7-cognitive-direct-pipeline, §2.1): env-only
    # ClassVar отката порядка строки Base-промпта обложки. Δ каталога = 0.
    #   * SUMMARY_COVER_PROMPT_ORDER — `story_first` (default, канон:
    #     STORY_SCENE → SUMMARY_CONTEXT → BASE_STYLE; summary-specific хвост
    #     не теряется у провайдеров с silent-trim) | `style_first` (legacy
    #     порядок байт-в-байт, откат). Неизвестное значение → story_first.
    SUMMARY_COVER_PROMPT_ORDER: ClassVar[str] = _env_str(
        "SUMMARY_COVER_PROMPT_ORDER", "story_first")
    # ── Раунд 10.23 (F7, ADR-1023-7 D6): env-only ClassVar-рубильники
    # аналитики токенов. Δ каталога = 0 (в param_catalog НЕ входят).
    #   * TOKEN_ANALYTICS_ENABLED — мастер-килсвитч телеметрии (default ON).
    #     OFF → запись событий и дашборд выключены, бюджетный учёт
    #     (`chat_usage`/`worker_budget`, source='global') байт-в-байт прежний.
    #   * TOKEN_ANALYTICS_RETENTION_DAYS — горизонт хранения событий
    #     (default 90 дней), opportunistic-очистка fail-open.
    TOKEN_ANALYTICS_ENABLED: ClassVar[bool] = _env_bool(
        "TOKEN_ANALYTICS_ENABLED", True)
    TOKEN_ANALYTICS_RETENTION_DAYS: ClassVar[int] = _env_int(
        "TOKEN_ANALYTICS_RETENTION_DAYS", 90)
    # ── Раунд 10.24 (F3, ADR-1024-7/13): env-only ClassVar kill-switch
    # визуального дерева вызовов (Node Flow) в разделе «Сводка». default ON,
    # Δ каталога = 0 (в param_catalog НЕ входит). Доставка — через
    # `GET /api/me.ui_flags` (ADR-1024-13). OFF → прежние плоские бейджи
    # 10.23 байт-в-байт (computed `tokenFlowNodes()` остаётся живым).
    TOKEN_FLOW_NODEFLOW_ENABLED: ClassVar[bool] = _env_bool(
        "TOKEN_FLOW_NODEFLOW_ENABLED", True)
    # ── Раунд 10.24 (F5, ADR-1024-9 D6 / ADR-1024-13): env-only ClassVar
    # kill-switch карточки «Генерация изображений» в разделе «Модули».
    # default ON, Δ каталога = 0 (в param_catalog НЕ входит). Доставка — через
    # `GET /api/me.ui_flags`. OFF → карточка скрыта и вкладка `mod_images`
    # недоступна (диплинк `#/mod_images` редиректится на `#/modules`).
    # Группа `flags_module_images` живёт ровно на одной вкладке
    # (`mod_images`), поэтому при OFF главный тумблер модуля в UI недостижим;
    # возврат ручки — env-флаг ON или `git revert`.
    IMAGE_MODULE_CARD_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_MODULE_CARD_ENABLED", True)
    # ── Раунд 10.24 (F6, ADR-1024-10 D5 / ADR-1024-13): env-only ClassVar
    # kill-switch новой раскладки вкладки «Промпты» (плоский grid без
    # аккордеонов, табы режимов внутри карточек модулей, fallback-дропдаун
    # один раз в шапке). default ON, Δ каталога = 0. Доставка — через
    # `GET /api/me.ui_flags`. OFF → прежняя раскладка 10.23 байт-в-байт
    # (аккордеоны + отдельная карточка режимов, код-дефолт `serious`).
    PROMPTS_UI_V2_ENABLED: ClassVar[bool] = _env_bool(
        "PROMPTS_UI_V2_ENABLED", True)
    # ── Раунд 10.24 (F11, ADR-1024-12 D6 / ADR-1024-13): env-only ClassVar
    # kill-switch безопасного пути сохранения ГЛОБАЛЬНОГО ключа изображений
    # через `/api/config/keys/own` (scope=global). default ON, Δ каталога = 0.
    # Доставка во фронт — `GET /api/me.ui_flags`. OFF → allowlist глобальных
    # секретов пуст, global-ветка выключена (прежнее поведение с 422);
    # возврат ручки — env-флаг ON или `git revert`.
    BYOK_IMAGE_KEY_ENABLED: ClassVar[bool] = _env_bool(
        "BYOK_IMAGE_KEY_ENABLED", True)
    # ── Раунд 10.24 (F4, ADR-1024-8 D5 / ADR-1024-13): env-only ClassVar
    # kill-switch «Живой ленты досье». default ON, Δ каталога = 0 (в
    # param_catalog НЕ входит). Доставка — `GET /api/me.ui_flags`. OFF →
    # прежний горизонтальный тикер 42s и некликабельные строки
    # (байт-в-байт 10.20/ADR-1022-8).
    DOSSIER_LIVE_FEED_ENABLED: ClassVar[bool] = _env_bool(
        "DOSSIER_LIVE_FEED_ENABLED", True)
    # ── Раунд 10.24 (F10, ADR-1024-11 D5 / ADR-1024-13): env-only ClassVar
    # kill-switch реального data-binding KV-редактора алиасов (deep-watch по
    # item + :key). default ON, Δ каталога = 0 (в param_catalog НЕ входит).
    # Доставка — `GET /api/me.ui_flags`. OFF → прежний (сломанный) watcher
    # по пути 'item.value' (только аварийное сопоставление); возврат ручки —
    # env-флаг ON или `git revert`.
    ALIASES_KEYSVALUE_RENDER_ENABLED: ClassVar[bool] = _env_bool(
        "ALIASES_KEYSVALUE_RENDER_ENABLED", True)
    # ── Раунд 10.25 (F7, ADR-1025-20 D7): env-only ClassVar kill-switch
    # per-chat блок-гейтов «Общие реакции»/«Расписания». default ON,
    # Δ каталога = 0 (в param_catalog НЕ входит). Доставка — `GET
    # /api/me.ui_flags` (ADR-1024-13), наружу только bool. OFF → baseline:
    # `block_enabled` всегда True (новые гейты не влияют на хендлеры),
    # goodmorning без per-chat проверки, новые блок-тумблеры — честный
    # read-only. Возврат ручки — env-флаг ON или `git revert`.
    PERMSOC_BLOCK_GATES_ENABLED: ClassVar[bool] = _env_bool(
        "PERMSOC_BLOCK_GATES_ENABLED", True)
    # ── Раунд 10.25 (F1, ADR-1025-1 D5): env-only ClassVar kill-switch новой
    # IA/app-shell. default ON, Δ каталога = 0 (в param_catalog НЕ входит).
    # Доставка — `GET /api/me.ui_flags` (ADR-1024-13), наружу только bool.
    # OFF → прежний navbar (6 пунктов) байт-в-байт. Возврат ручки — env
    # IA_V2_ENABLED=true или `git revert`. ВРЕМЕННЫЙ механизм отката
    # (UPD §9.5) — не постоянная вторая архитектура (техдолг post-Epic-1).
    IA_V2_ENABLED: ClassVar[bool] = _env_bool("IA_V2_ENABLED", True)
    # ── Хотфикс-6 (10.25, ADR-1025-12 D6): env-only ClassVar-флаги четырёх
    # областей A/B/C/D. Δ каталога = 0 (в param_catalog НЕ входят). Доставка —
    # `GET /api/me.ui_flags` (ADR-1024-13). Каждый — независимый откат своей
    # области без редеплоя кода:
    #   * UI_GLASS_TIER_OVERRIDE ∈ {auto,a,b,c} — принудительный tier стекла
    #     (диагностика/откат A→B/C); default auto.
    #   * UI_HEARTBEAT_CANVAS_ENABLED — OFF → прежний SVG-виджет сердебиения
    #     байт-в-байт (мягкий откат C2); default ON.
    #   * UI_HEADER_COMPACT_V2 — OFF → прежняя компоновка шапки (откат D),
    #     действует только в IA v2; default ON.
    #   * UI_LENS_MAX_NODES — рефракция (линза) НЕ ограничивается этим флагом:
    #     TIERA-STRONG (приказ владельца 2026-10-16) — линза на ВСЕХ стеклянных
    #     поверхностях (массовые карточки/панели/навигация), флаг остался
    #     hero-капом U08.3d ТОЛЬКО для узлов с декларацией data-glass="a"
    #     (rest → честный Tier B по причине «budget»); в app.js дополнительно
    #     жёсткий clamp min(env, 3); min 1. Полное аварийное отключение
    #     рефракции — UI_GLASS_TIER_OVERRIDE=b (не этот флаг).
    UI_GLASS_TIER_OVERRIDE: ClassVar[str] = _env_str(
        "UI_GLASS_TIER_OVERRIDE", "auto")
    UI_HEARTBEAT_CANVAS_ENABLED: ClassVar[bool] = _env_bool(
        "UI_HEARTBEAT_CANVAS_ENABLED", True)
    UI_HEADER_COMPACT_V2: ClassVar[bool] = _env_bool(
        "UI_HEADER_COMPACT_V2", True)
    UI_LENS_MAX_NODES: ClassVar[int] = _env_int_min(
        "UI_LENS_MAX_NODES", 3, 1)
    # ── Хотфикс-7 (10.25, ADR-1025-13 D5.3): env-only ClassVar-флаги трёх
    # областей (layout/fullscreen, glass-shell, premium-heartbeat). Δ каталога = 0
    # (в param_catalog НЕ входят). Доставка — `GET /api/me.ui_flags`
    # (ADR-1024-13), наружу только bool. Каждый — независимый откат своей
    # области без редеплоя (default ON = штатное новое поведение):
    #   * UI_SHELL_GLASS_V2 — OFF → shell-панели возвращаются к общим
    #     карточным токенам `--glass-*` (поведение до HOTFIX7).
    #   * UI_HEARTBEAT_PREMIUM — OFF → прежний canvas-рендер (синусоида +
    #     импульс) для мягкого отката D2; `UI_HEARTBEAT_CANVAS_ENABLED=OFF`
    #     по-прежнему даёт legacy SVG.
    #   * UI_SHELL_LAYOUT_V2 — OFF → прежняя геометрия высот/выравнивания
    #     (откат самого рискованного, не воспроизводимого headless изменения).
    UI_SHELL_GLASS_V2: ClassVar[bool] = _env_bool("UI_SHELL_GLASS_V2", True)
    UI_HEARTBEAT_PREMIUM: ClassVar[bool] = _env_bool(
        "UI_HEARTBEAT_PREMIUM", True)
    UI_SHELL_LAYOUT_V2: ClassVar[bool] = _env_bool(
        "UI_SHELL_LAYOUT_V2", True)
    # ── Хотфикс-8 (10.25, ADR-1025-16 D5): env-only ClassVar-флаги двух
    # областей — shell v3 (§4, графитовый glass без цветной линзы) и
    # aurora/mesh фон (D3). Δ каталога = 0 (в param_catalog НЕ входят).
    # Доставка — `GET /api/me.ui_flags` (ADR-1024-13), наружу только bool.
    # Default ON = штатное новое поведение; OFF → прежнее:
    #   * UI_SHELL_V3 — OFF → класс `.app-shell.shell-v3-off` (hotfix8-токены).
    #     С hotfix9 сохранён как legacy-алиас `UI_SHELL_GRAPHITE_V3`
    #     (L-H9S-2: OFF любого из двух даёт soft-откат); цветная линза НЕ
    #     возвращается (её снятие — часть исправления §1.2, а не настройка).
    #   * UI_AURORA_BG_ENABLED — OFF → прежний conic page-wash `body::before`
    #     (класс `html.bg-wash-legacy`).
    UI_SHELL_V3: ClassVar[bool] = _env_bool("UI_SHELL_V3", True)
    UI_AURORA_BG_ENABLED: ClassVar[bool] = _env_bool(
        "UI_AURORA_BG_ENABLED", True)
    # ── Хотфикс-9 (10.25, ADR-1025-17 D1/D4/D5/D6): env-only ClassVar-флаги
    # четырёх областей — flex-геометрия, графитовый shell, Liquid Glass,
    # Dark Aurora Flow. Δ каталога = 0 (в param_catalog НЕ входят). Доставка —
    # `GET /api/me.ui_flags` (ADR-1024-13), наружу только bool. Default ON =
    # штатное новое поведение; OFF → прежнее без редеплоя:
    #   * UI_SHELL_FLEX_V3 — OFF → прежняя геометрия высот/fixed nav
    #     (`.shell-layout-legacy`).
    #   * UI_SHELL_GRAPHITE_V3 — OFF → значения `--shell-*` hotfix8
    #     (`.shell-v3-off`); диагональная текстура НЕ возвращается.
    #   * UI_LIQUID_GLASS_LIB — OFF → только frost-fallback (без библиотеки).
    #   * UI_AURORA_FLOW_V2 — OFF → прежний CSS-aurora (hotfix8).
    # HOTFIX10 (10.25, ADR-1025-18 D1): default → OFF. Эксперимент hotfix9
    # монтировал библиотеку напрямую на функциональные Vue-компоненты
    # (белые непрозрачные прямоугольники). Теперь библиотека применяется
    # ТОЛЬКО к изолированному декоративному `[data-glass-surface]`; флаг
    # сохранён как env-only kill-switch (без редеплоя).
    UI_SHELL_FLEX_V3: ClassVar[bool] = _env_bool("UI_SHELL_FLEX_V3", True)
    UI_SHELL_GRAPHITE_V3: ClassVar[bool] = _env_bool(
        "UI_SHELL_GRAPHITE_V3", True)
    UI_LIQUID_GLASS_LIB: ClassVar[bool] = _env_bool(
        "UI_LIQUID_GLASS_LIB", False)
    UI_AURORA_FLOW_V2: ClassVar[bool] = _env_bool(
        "UI_AURORA_FLOW_V2", True)
    # ── round 10.26 (ADR-1026-3 D2/D3): env-only kill-switch полигонального
    # фона (Canvas 2D + Delaunator 5.0.0, `web/static/polygon-background.js`).
    # Default ON = штатный новый фон; OFF → мягкий откат к Dark Aurora Flow
    # (далее по UI_AURORA_FLOW_V2 / UI_AURORA_BG_ENABLED) без редеплоя.
    # Δ каталога = 0 (прецедент UI_AURORA_FLOW_V2/UI_LIQUID_GLASS_LIB),
    # Δ DDL = 0; `aurora-flow.js` остаётся в поставке (откатный путь).
    UI_POLYGON_BG_ENABLED: ClassVar[bool] = _env_bool(
        "UI_POLYGON_BG_ENABLED", True)
    # ── Раунд 10.25 (F11, ADR-1025-23 D6): env-only kill-switch композиции
    # витрины «Статус» (§12: 12-колоночная сетка, Hero/метрики, сон, факты,
    # бюджеты, счётчики §20). Default ON; OFF → одноколоночный безопасный
    # режим (`.status-grid--legacy`), НЕ byte-identical legacy-DOM (M-F11S-1)
    # без редеплоя. Δ каталога = 0 (в param_catalog не входит; прецедент
    # ADR-1025-14 §D8 / ADR-1025-20 D7).
    UI_STATUS_GRID_V2: ClassVar[bool] = _env_bool(
        "UI_STATUS_GRID_V2", True)
    # ── Раунд 10.22 (F8, ADR-1022-8): env-only ClassVar-рубильники
    # асинхронной пересборки досье из мини-аппа. Δ каталога = 0 (в
    # param_catalog не входят; прецедент MULTILAYER_EXTRACTION_ENABLED).
    #   * DOSSIER_REBUILD_UI_ENABLED — kill-switch: OFF → rebuild-эндпоинты
    #     404 (в т.ч. `latest`), по 404 фронт скрывает блок «Пересборка досье»;
    #     остальной функционал досье не затронут.
    #   * DOSSIER_REBUILD_CHUNK_SIZE — размер чанка окна для прогресса «X/Y».
    #   * DOSSIER_REBUILD_LOCK_TTL_SECONDS — TTL кросс-процессного file-lock
    #     (против одновременного CLI-прогона F1).
    DOSSIER_REBUILD_UI_ENABLED: ClassVar[bool] = _env_bool(
        "DOSSIER_REBUILD_UI_ENABLED", True)
    DOSSIER_REBUILD_CHUNK_SIZE: ClassVar[int] = _env_int(
        "DOSSIER_REBUILD_CHUNK_SIZE", 40)
    DOSSIER_REBUILD_LOCK_TTL_SECONDS: ClassVar[int] = _env_int(
        "DOSSIER_REBUILD_LOCK_TTL_SECONDS", 6 * 3600)
    # ── Раунд 10.24 (F2, ADR-1024-1): env-only ClassVar-рубильники единого
    # R17-safe логирования внешних API/пайплайнов. Δ каталога = 0 (в
    # param_catalog не входят). Default ON.
    #   * EXTERNAL_API_LOGGING_ENABLED — kill-switch тел/URL: OFF → хелпер
    #     печатает только provider/status/reason (наблюдаемость не теряется).
    #   * EXTERNAL_API_LOG_BODY_CHARS — лимит длины тела ответа (default 1024).
    #   * EXTERNAL_API_LOG_URL_QUERY — логировать query (с маскировкой
    #     секрето-подобных параметров); default OFF → URL без query.
    EXTERNAL_API_LOGGING_ENABLED: ClassVar[bool] = _env_bool(
        "EXTERNAL_API_LOGGING_ENABLED", True)
    EXTERNAL_API_LOG_BODY_CHARS: ClassVar[int] = _env_int(
        "EXTERNAL_API_LOG_BODY_CHARS", 1024)
    EXTERNAL_API_LOG_URL_QUERY: ClassVar[bool] = _env_bool(
        "EXTERNAL_API_LOG_URL_QUERY", False)
    # ── Раунд 10.24 (F8, ADR-1024-5 D1): env-only ClassVar kill-switch
    # декаплинга traits от paradigm-ветки «Глубокого сна». Δ каталога = 0 (в
    # param_catalog НЕ входит). Default ON: traits исполняются сразу после
    # гейтов cooldown/лимитов, независимо от `no_anchors`/`unchanged`. OFF →
    # байт-в-байт прежняя последовательность (traits в конце, только при
    # успешной записи парадигм).
    DEEP_SLEEP_EXTRACT_FIX_ENABLED: ClassVar[bool] = _env_bool(
        "DEEP_SLEEP_EXTRACT_FIX_ENABLED", True)
    # ── Раунд 10.24 (F13, ADR-1024-14 D5): env-only ClassVar kill-switch
    # медиа-маркера нативного медиа в контексте реплая (thread_chain /
    # chat_context / <Current_Question>). Δ каталога = 0 (в param_catalog НЕ
    # входит). Default ON. OFF → медиа-строки снова скипаются, три рендера
    # дают байт-в-байт прежний вывод.
    NATIVE_REPLY_MEDIA_CONTEXT_ENABLED: ClassVar[bool] = _env_bool(
        "NATIVE_REPLY_MEDIA_CONTEXT_ENABLED", True)
    # ── Раунд 10.24 (F14, ADR-1024-15 §2.5): env-only ClassVar kill-switch
    # native-first маршрутизации Fast-Track (4e) и нативного резолва в
    # tool_router. Δ каталога = 0 (в param_catalog НЕ входит). Default ON.
    # OFF → байт-в-байт прежнее: urls-first, инструменты требуют url.
    NATIVE_MEDIA_TOOLS_ENABLED: ClassVar[bool] = _env_bool(
        "NATIVE_MEDIA_TOOLS_ENABLED", True)
    # ── Раунд 10.24 (F16, ADR-1024-17 §Решение/§9): env-only ClassVar-рубильники
    # YouTube+summary «скачать → мультимодалка → фолбэк субтитры». Δ каталога = 0
    # (в param_catalog НЕ входят). Все — опциональная инфра, значения секретов
    # (cookies/POT/proxy) живут ТОЛЬКО в .env и не логируются (R17/R18).
    #   * YOUTUBE_MULTIMODAL_DOWNLOAD_ENABLED — мастер kill-switch (default ON):
    #     OFF → шаги A/B пропускаются, сразу субтитровый L3 (без скачивания).
    #   * YOUTUBE_MULTIMODAL_DOWNLOAD_TIMEOUT_SECONDS — бюджет скачивания
    #     (default 240; хендлер клампит ≥ 30).
    #   * YOUTUBE_MULTIMODAL_DOWNLOAD_CHAT_IDS — CSV chat_id для поэтапной
    #     раскатки; пусто = все чаты.
    #   * YOUTUBE_CREDENTIALED_LEVEL_ENABLED — UPD5: разрешает credentialed-
    #     уровень (cookies/POT/resident-proxy) для age-restricted; default ON.
    #     OFF → только публичные ресурсы (honest-фолбэк).
    YOUTUBE_MULTIMODAL_DOWNLOAD_ENABLED: ClassVar[bool] = _env_bool(
        "YOUTUBE_MULTIMODAL_DOWNLOAD_ENABLED", True)
    YOUTUBE_MULTIMODAL_DOWNLOAD_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "YOUTUBE_MULTIMODAL_DOWNLOAD_TIMEOUT_SECONDS", 240.0)
    YOUTUBE_MULTIMODAL_DOWNLOAD_CHAT_IDS: ClassVar[str] = os.getenv(
        "YOUTUBE_MULTIMODAL_DOWNLOAD_CHAT_IDS", "")
    YOUTUBE_CREDENTIALED_LEVEL_ENABLED: ClassVar[bool] = _env_bool(
        "YOUTUBE_CREDENTIALED_LEVEL_ENABLED", True)
    # ── Раунд 10.24 (F19, ADR-1024-20 §2.4): env-only ClassVar kill-switch
    # инструмента `transcribe_video` (сырая транскрибация) и командного
    # форс-повтора ГС/кружка по команде «транскрипт». Δ каталога = 0 (в
    # param_catalog НЕ входит). Default ON. OFF → LLM видит 9 инструментов
    # (без `transcribe_video`), «транскрипт» по ГС/кружку даёт прежний
    # нейтральный ответ; авто-транскрибация и видео-команды — как до F19.
    # Наличие схемы `TOOL_TRANSCRIBE_VIDEO` и канон `TOOL_CALLING_TOOLS == 10`
    # флагом НЕ гейтятся (безусловная ревизия канона, прецедент 8→9).
    MEDIA_TRANSCRIBE_TOOL_ENABLED: ClassVar[bool] = _env_bool(
        "MEDIA_TRANSCRIBE_TOOL_ENABLED", True)
    # ── Раунд 10.26 (A2, ADR-1026-15 D3/D5): env-only ClassVar kill-switch'и
    # цепочек инструментов (`tool_loop`). Δ каталога = 0 (в param_catalog НЕ
    # входят). Default ON.
    #   * TOOL_CHAIN_LIMITS_ENABLED — OFF → §17-лимиты (суммарный cap 6,
    #     мягкий тайм-аут 360 c, дедуп ≤2, лимит платных 4) НЕ применяются;
    #     поведение цикла — baseline. Envelope остаётся out-of-band и
    #     модельно-видимый контур не затрагивает.
    #   * ARTICLE_TOOL_ENABLED — OFF → инструмент `fetch_article` не
    #     объявляется LLM (эффективный канон 10); схема/канон безусловны.
    TOOL_CHAIN_LIMITS_ENABLED: ClassVar[bool] = _env_bool(
        "TOOL_CHAIN_LIMITS_ENABLED", True)
    ARTICLE_TOOL_ENABLED: ClassVar[bool] = _env_bool(
        "ARTICLE_TOOL_ENABLED", True)
    # ── EVOL-SRC-READER (W6, `arch/source-reader-contract.md` §4/§6):
    # env-only ClassVar'ы проверенного чтения исходников. Δ каталога = 0
    # (в param_catalog НЕ входят: сетевой модуль, не owner-настройка).
    #   * SOURCE_READ_ENABLED (default ON) — kill-switch инструмента
    #     `read_source_code`: OFF → инструмент не объявлен, lookup не идёт.
    #   * SOURCE_READ_MAX_FILES — файлов за одно исследование (3, потолок 6);
    #   * SOURCE_READ_MAX_DEPTH — глубина обхода смежных классов (1, потолок 2);
    #   * SOURCE_READ_MAX_REQUESTS — жёсткий предохранитель сетевых вызовов
    #     против ретрай-петли (8, потолок 16);
    #   * SOURCE_READ_MAX_FILE_BYTES — предел байтов одного файла (2 МБ);
    #   * SOURCE_READ_GITHUB_TOKEN — опциональная авторизация (пусто =
    #     анонимно; значение никогда не логируется/не попадает в payload).
    SOURCE_READ_ENABLED: ClassVar[bool] = _env_bool(
        "SOURCE_READ_ENABLED", True)
    SOURCE_READ_MAX_FILES: ClassVar[int] = _env_int_min(
        "SOURCE_READ_MAX_FILES", 3, 1)
    SOURCE_READ_MAX_DEPTH: ClassVar[int] = _env_int_min(
        "SOURCE_READ_MAX_DEPTH", 1, 0)
    SOURCE_READ_MAX_REQUESTS: ClassVar[int] = _env_int_min(
        "SOURCE_READ_MAX_REQUESTS", 8, 1)
    SOURCE_READ_MAX_FILE_BYTES: ClassVar[int] = _env_int_min(
        "SOURCE_READ_MAX_FILE_BYTES", 2_000_000, 1_024)
    SOURCE_READ_GITHUB_TOKEN: ClassVar[str] = _env_str(
        "SOURCE_READ_GITHUB_TOKEN", "")
    # SELF-DIAG-01 / D4-B: корень локального read-only snapshot для чтения
    # собственного кода (contract §3.1). Пусто (заводское значение) —
    # локальный провайдер не активирован, поведение = только GitHub.
    # Это ClassVar (env-only, Δ dataclass.fields = 0), путь хоста наружу
    # (в payload/трейсы/записи identity) не попадает.
    SELF_DIAG_LOCAL_REPO_ROOT: ClassVar[str] = _env_str(
        "SELF_DIAG_LOCAL_REPO_ROOT", "")
    # ── Раунд 10.37 (MCA-11, ADR-1028-13 D2/D7): env-only ClassVar'ы
    # ToolResult-контракта и лимитов исполнения. Δ каталога = 0 (в
    # param_catalog НЕ входят; F8 NOT_APPLICABLE).
    #   * MCA_TOOL_RESULT_ENABLED (K1, default ON) — ON: канонический
    #     envelope (7 статусов + аддитивные поля); OFF → envelope 2.58.56
    #     байт-в-байт (legacy ok/error/skipped, прежние ключи).
    #   * MCA_TOOL_DELIVERY_GUARD_ENABLED (K2, default ON) — ON: idempotency
    #     key side effects + маркировка delivery_unknown из контура
    #     инструментов; OFF → без новой деривации ключа/маркировки
    #     (mca-22/mca_trace как есть).
    #   * MCA_COST_ACCOUNTING_ENABLED (K3, default ON) — ON: новые точки
    #     записи расходов (embeddings) + usage-детализация; OFF → без новых
    #     точек записи/usage_json (существующая аналитика как есть).
    #   * Числа §3 D2 — env-only; enforcement остаётся в tool_loop, master
    #     TOOL_CHAIN_LIMITS_ENABLED не дублируется.
    # SMART-EXECUTION-RELIABILITY-01 (owner 2026-11-14 §A2/B3): числа 4/2/6/4
    # больше НЕ заводские пределы исследования. `0` (заводское значение) =
    # «политика не задана» → ограничений нет; явное `>0` — операторская
    # политика и применяется ТОЛЬКО при effective `flags.budgets_enabled=true`.
    # При budgets OFF значения не действуют (см. services/tool_loop.py).
    MCA_TOOL_RESULT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TOOL_RESULT_ENABLED", True)
    MCA_TOOL_DELIVERY_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TOOL_DELIVERY_GUARD_ENABLED", True)
    MCA_COST_ACCOUNTING_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_COST_ACCOUNTING_ENABLED", True)
    MCA_TOOL_MAX_TOTAL_CALLS: ClassVar[int] = _env_int(
        "MCA_TOOL_MAX_TOTAL_CALLS", 0)
    MCA_TOOL_MAX_METERED_CALLS: ClassVar[int] = _env_int(
        "MCA_TOOL_MAX_METERED_CALLS", 0)
    MCA_TOOL_MAX_SAME_CALL: ClassVar[int] = _env_int(
        "MCA_TOOL_MAX_SAME_CALL", 0)
    # SMART-EXECUTION-RELIABILITY-01 (§B1): 0.0 = аварийный предохранитель НЕ
    # задан (заводское значение). Универсального продуктового дедлайна 360 c
    # больше нет; `>0` — явный операторский fuse (проверка на границах
    # раундов, in-flight не отменяется, накопленное evidence сохраняется).
    MCA_TOOL_CHAIN_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "MCA_TOOL_CHAIN_TIMEOUT_SECONDS", 0.0)
    MCA_TOOL_TRANSIENT_RETRIES_MAX: ClassVar[int] = _env_int(
        "MCA_TOOL_TRANSIENT_RETRIES_MAX", 2)
    #   * MCA_TOOL_CHAIN_STAGES_ENABLED (K4, default ON) — ON: стадийные
    #     события `tools.chain` v2 (execute/deliver/account, notable-only);
    #     OFF → без стадийных событий, реестр честно disabled/not_run.
    # ── Раунд 10.37 (MCA-11, ADR-1028-13 D5/D7): новый механизм денежных
    # лимитов — `enabled=false` (owner §20.2; санкционированное исключение из
    # default-ON). Отдельные scope direct/autonomous/maintenance для будущего
    # включения; НЕ смешивается с token/context-бюджетами и НЕ стирает
    # существующие явные финансовые настройки владельца (unit/вызовные лимиты
    # image/worker/chat — как есть; показ различия — `effective_state()`).
    #   * MCA_MONEY_LIMITS_ENABLED (K5, default OFF) — feature-гейт: OFF →
    #     поведение 2.58.56 байт-в-байт (модуль не влияет ни на один вызов);
    #     ON → активируется инертная семантика (резерв/overshoot/reconcile).
    #   * MCA_MONEY_LIMIT_{DIRECT,AUTONOMOUS,MAINTENANCE}_USD — env-only,
    #     БЕЗ числовых дефолтов (скрытого «рекомендованного бюджета» нет):
    #     не задан → лимита нет; `0` → запрет; `<0` → безлимит; `>0` → cap USD
    #     (sentinel-семантика REUSE `services/budget_limits.py`).
    MCA_TOOL_CHAIN_STAGES_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TOOL_CHAIN_STAGES_ENABLED", True)
    MCA_MONEY_LIMITS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_MONEY_LIMITS_ENABLED", False)
    MCA_MONEY_LIMIT_DIRECT_USD: ClassVar[float | None] = _env_float_optional(
        "MCA_MONEY_LIMIT_DIRECT_USD", None)
    MCA_MONEY_LIMIT_AUTONOMOUS_USD: ClassVar[float | None] = \
        _env_float_optional("MCA_MONEY_LIMIT_AUTONOMOUS_USD", None)
    MCA_MONEY_LIMIT_MAINTENANCE_USD: ClassVar[float | None] = \
        _env_float_optional("MCA_MONEY_LIMIT_MAINTENANCE_USD", None)
    # ── Раунд 10.37 (MCA-10a, ADR-1028-14 D11): kill-switches RandomSource ──
    # env-only ClassVar, default ON, per-call, не бросают. OFF = байт-в-бит
    # 2.58.57 для соответствующего пути (K1 master → dream default_source;
    # K2 → ANU-запросов нет; K3 → refill не запускается; K4 → политика
    # возвращает primary без probability-draw). Fallback — пользовательская
    # настройка `memory.random_fallback_to_pseudorandom`, НЕ kill-switch.
    # Δ каталога = 0 (в param_catalog НЕ входят).
    MCA_RANDOM_SOURCE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RANDOM_SOURCE_ENABLED", True)
    MCA_RANDOM_QUANTUM_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RANDOM_QUANTUM_ENABLED", True)
    MCA_RANDOM_REFILL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RANDOM_REFILL_ENABLED", True)
    MCA_RANDOM_EXPLORATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RANDOM_EXPLORATION_ENABLED", True)
    # Env-only технические лимиты (не каталог; ADR-1028-14 D11).
    MCA_RANDOM_CIRCUIT_FAILS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_CIRCUIT_FAILS", 3, 1)
    MCA_RANDOM_CIRCUIT_COOLDOWN_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_CIRCUIT_COOLDOWN_SECONDS", 60, 1)
    MCA_RANDOM_MIN_REQUEST_INTERVAL_SECONDS: ClassVar[float] = _env_float(
        "MCA_RANDOM_MIN_REQUEST_INTERVAL_SECONDS", 1.0)
    # QRNG P1 (G14): окно cooldown ручных проверок; 0 = окно выключено.
    MCA_RANDOM_MANUAL_CHECK_COOLDOWN_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_MANUAL_CHECK_COOLDOWN_SECONDS", 10, 0)
    MCA_RANDOM_DRAW_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_DRAW_RETENTION_DAYS", 90, 1)
    MCA_RANDOM_DRAW_MAX_ROWS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_DRAW_MAX_ROWS", 10000, 1)
    MCA_RANDOM_ANU_TRIAL_MONTHLY_LIMIT: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_ANU_TRIAL_MONTHLY_LIMIT", 100, 1)
    MCA_RANDOM_ANU_TRIAL_RPS: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_ANU_TRIAL_RPS", 1, 1)
    MCA_RANDOM_QUANTUM_HEX_BLOCK_SIZE: ClassVar[int] = _env_int_min(
        "MCA_RANDOM_QUANTUM_HEX_BLOCK_SIZE", 4, 1)
    # ── Раунд 10.41 (MCA-10b, ADR-1028-17 D13, санкция spec §13.3): master
    # kill-switch применений случайности — env-only ClassVar, default ON,
    # резолв per-call (`services/mca_gates.py`), никогда не бросает.
    # OFF → вся 10b-поверхность не выполняется (честный `disabled`/`not_run`),
    # бит-в-бит 2.58.60: 10a-политика, mca-06 сон, mca-09 Decision — как в
    # базлайне. Ровно ОДИН новый kill-switch фичи; per-purpose env-дубликатов
    # НЕТ (аварийное отключение per-use — каталог `random.uses.*`, блок E;
    # рантайм до каталога читает `memory.random_uses_*` через существующий
    # read-path с fail-open дефолтом True). В param_catalog НЕ добавляется.
    MCA_RANDOM_USES_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RANDOM_USES_ENABLED", True)
    # ── Раунд 10.39 (MCA-16, ADR-1028-15 D11): kill-switches банка опыта ────
    # env-only ClassVar, default ON, резолв per-call (`services/mca_gates.py`),
    # никогда не бросают; OFF = байт-в-бит 2.58.58 для соответствующего пути
    # (K1 master → модуль инертен; K2 → feedback-контур кроме technical;
    # K3 → review/propose/validate/activate/recheck не выполняются; K4 →
    # уроки не отбираются/не включаются/не применяются). В param_catalog НЕ
    # добавляются (Δ каталога = 0).
    MCA_EXPERIENCE_LESSONS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EXPERIENCE_LESSONS_ENABLED", True)
    MCA_EXPERIENCE_FEEDBACK_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EXPERIENCE_FEEDBACK_ENABLED", True)
    MCA_EXPERIENCE_REVIEW_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EXPERIENCE_REVIEW_ENABLED", True)
    MCA_EXPERIENCE_CONTEXT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EXPERIENCE_CONTEXT_ENABLED", True)
    # Env-only технические лимиты/пороги (не каталог; ADR-1028-15 D11):
    # инженерные стартовые значения (GEN-R27), не научный оптимум.
    MCA_EXPERIENCE_REVIEW_BATCH_MAX: ClassVar[int] = _env_int_min(
        "MCA_EXPERIENCE_REVIEW_BATCH_MAX", 100, 1)
    MCA_EXPERIENCE_EPISODE_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "MCA_EXPERIENCE_EPISODE_RETENTION_DAYS", 90, 1)
    MCA_EXPERIENCE_FEEDBACK_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "MCA_EXPERIENCE_FEEDBACK_RETENTION_DAYS", 180, 1)
    MCA_LESSON_APPLICATION_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "MCA_LESSON_APPLICATION_RETENTION_DAYS", 180, 1)
    MCA_LESSON_BLOCK_MAX_ITEMS: ClassVar[int] = _env_int_min(
        "MCA_LESSON_BLOCK_MAX_ITEMS", 5, 1)
    MCA_LESSON_BLOCK_MAX_TOKENS: ClassVar[int] = _env_int_min(
        "MCA_LESSON_BLOCK_MAX_TOKENS", 600, 1)
    MCA_LESSON_MIN_INDEPENDENT_EPISODES: ClassVar[int] = _env_int_min(
        "MCA_LESSON_MIN_INDEPENDENT_EPISODES", 3, 1)
    MCA_LESSON_RELEVANCE_MIN_SCORE: ClassVar[float] = _env_float_min(
        "MCA_LESSON_RELEVANCE_MIN_SCORE", 0.34, 0.0)
    MCA_EXPERIENCE_BOOTSTRAP_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EXPERIENCE_BOOTSTRAP_ENABLED", True)
    # ── Раунд 10.40 (MCA-09, ADR-1028-16 D10): kill-switches Intent/инициативы ─
    # env-only ClassVar, default ON, резолв per-call (`services/mca_gates.py`),
    # никогда не бросают; OFF = бит-в-бит 2.58.59 для соответствующего пути
    # (K1 master → v29/тик/кандидаты/события инертны, nostalgia legacy;
    # K2 → due-тик не работает; K3 → инициативные решения/делегирование
    # nostalgia не выполняются; K4 → новый recheck-слой не выполняется).
    # ASAP 7 (F3, §3.2): эти же имена стали каталоговыми product-осями
    # (группы flags_intent/limits_intent, вкладка mod_initiative, pg_id
    # flags.initiative_enabled…); ClassVar остаётся env-осью AND-гейта
    # (§3.3: effective = env AND product; новые Settings-поля НЕ вводились).
    MCA_INTENTS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_INTENTS_ENABLED", True)
    MCA_INTENT_HEARTBEAT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_INTENT_HEARTBEAT_ENABLED", True)
    MCA_INTENT_DECISION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_INTENT_DECISION_ENABLED", True)
    MCA_SEND_RECHECK_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_SEND_RECHECK_ENABLED", True)
    # Env-only технические лимиты (не каталог; ADR-1028-16 D10). Тик — код-
    # константа 300 с; `MCA_INTENT_DEFER_BACKOFF_SECONDS` — bounded backoff
    # «не тот момент» (не nag-таймер).
    MCA_INTENT_HEARTBEAT_BATCH_MAX: ClassVar[int] = _env_int_min(
        "MCA_INTENT_HEARTBEAT_BATCH_MAX", 20, 1)
    MCA_INTENT_MAX_ATTEMPTS: ClassVar[int] = _env_int_min(
        "MCA_INTENT_MAX_ATTEMPTS", 3, 1)
    MCA_INTENT_CANDIDATES_MAX: ClassVar[int] = _env_int_min(
        "MCA_INTENT_CANDIDATES_MAX", 8, 1)
    MCA_INTENT_RETENTION_DAYS: ClassVar[int] = _env_int_min(
        "MCA_INTENT_RETENTION_DAYS", 180, 1)
    MCA_INTENT_DEFER_BACKOFF_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_INTENT_DEFER_BACKOFF_SECONDS", 1800, 60)
    # ── ASAP 8 v6.3 (B01, W1-CHAT-INTEL): наблюдатель инициативы в обычных
    # групповых чатах. settings-ось — дефолты каталоговых ключей INITIATIVE_*
    # (pg seed читает getattr без default) + аварийные env для двух флагов;
    # product-оси — per-chat каталоговые ключи (hot, без рестарта,
    # services/initiative_observer.py). Дефолты лимитов = профиль «normal».
    INITIATIVE_OBSERVER_ENABLED: ClassVar[bool] = _env_bool(
        "INITIATIVE_OBSERVER_ENABLED", True)
    INITIATIVE_ENABLED: ClassVar[bool] = _env_bool(
        "INITIATIVE_ENABLED", True)
    INITIATIVE_FREQUENCY_PROFILE: ClassVar[str] = _env_str(
        "INITIATIVE_FREQUENCY_PROFILE", "normal")
    INITIATIVE_MIN_GAP_SECONDS: ClassVar[int] = _env_int_min(
        "INITIATIVE_MIN_GAP_SECONDS", 7200, 0)
    INITIATIVE_MAX_REPLIES_PER_DAY: ClassVar[int] = _env_int_min(
        "INITIATIVE_MAX_REPLIES_PER_DAY", 6, 0)
    INITIATIVE_DAY_WINDOW_SECONDS: ClassVar[int] = _env_int_min(
        "INITIATIVE_DAY_WINDOW_SECONDS", 86400, 0)
    INITIATIVE_MAX_REPLIES_PER_TOPIC: ClassVar[int] = _env_int_min(
        "INITIATIVE_MAX_REPLIES_PER_TOPIC", 1, 1)
    INITIATIVE_EVAL_MIN_MESSAGES: ClassVar[int] = _env_int_min(
        "INITIATIVE_EVAL_MIN_MESSAGES", 8, 1)
    INITIATIVE_EVAL_MIN_INTERVAL_SECONDS: ClassVar[int] = _env_int_min(
        "INITIATIVE_EVAL_MIN_INTERVAL_SECONDS", 2700, 0)
    INITIATIVE_EVAL_LLM_BUDGET_PER_DAY: ClassVar[int] = _env_int_min(
        "INITIATIVE_EVAL_LLM_BUDGET_PER_DAY", 12, 0)
    # ── Раунд 10.42 (MCA-18, ADR-1028-18 §8.3): kill-switches SelfModel ─────
    # env-only ClassVar, default ON, резолв per-call (`services/mca_gates.py`),
    # никогда не бросают; OFF = бит-в-бит 2.58.61 для соответствующего пути
    # (K1 master → snapshot/resolve/frame/сборка не выполняются, legacy-путь
    # `build_persona_prompt_block` как 2.58.61; K2 → lifecycle
    # TraitObservation/BehaviorRule + анти-самоусиление + гарды, v31-таблицы
    # инертны; K3 → фоновый разбор `persona_traits` не запускается).
    # В param_catalog НЕ добавляются (Δ каталога = 0, ре-санкция errata).
    MCA_SELF_MODEL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_SELF_MODEL_ENABLED", True)
    MCA_TRAIT_RULES_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TRAIT_RULES_ENABLED", True)
    MCA_LEGACY_TRAITS_MIGRATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_LEGACY_TRAITS_MIGRATION_ENABLED", True)
    # Env-only пороги устойчивости (spec §8.5; GEN-R27 — инженерные дефолты,
    # не научный оптимум): шаг черты ≤0.1/цикл и ≤0.2/24 ч; TTL настроения
    # (ч; обратимая поправка с `valid_to`); TTL fallback last-known-good
    # snapshot (сек; 0 = без устаревания).
    MCA_TRAIT_MAX_STEP_PER_CYCLE: ClassVar[float] = _env_float_min(
        "MCA_TRAIT_MAX_STEP_PER_CYCLE", 0.1, 0.0)
    MCA_TRAIT_MAX_STEP_24H: ClassVar[float] = _env_float_min(
        "MCA_TRAIT_MAX_STEP_24H", 0.2, 0.0)
    # M-2 (rework): ClassVar отсутствовал → env `MCA_MOOD_TTL_HOURS`
    # игнорировался (всегда 6 ч). Δ каталога = 0 (env-only, ClassVar).
    MCA_MOOD_TTL_HOURS: ClassVar[int] = _env_int_min(
        "MCA_MOOD_TTL_HOURS", 6, 1)
    MCA_SELF_MODEL_FALLBACK_TTL_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_SELF_MODEL_FALLBACK_TTL_SECONDS", 600, 0)
    # ── Раунд 10.43 (MCA-19, ADR-1028-19 §8.3/D13): kill-switches Vision ────
    # env-only ClassVar, default ON, резолв per-call (`services/mca_gates.py`),
    # никогда не бросают; OFF = бит-в-бит 2.58.62 (модуль не существует).
    # K1 master (весь модуль) → K2/K3/K4 инертны при OFF. Каталоговый тумблер
    # владельца — отдельно (VISION_ENABLED, flags.vision_enabled).
    # В param_catalog НЕ добавляются (Δ каталога = 0 для рубильников).
    MCA_VISION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_VISION_ENABLED", True)
    MCA_VISION_AUTO_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_VISION_AUTO_ENABLED", True)
    MCA_VISION_BACKFILL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_VISION_BACKFILL_ENABLED", True)
    MCA_VISION_TOOL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_VISION_TOOL_ENABLED", True)
    # POSTGEN-DIAG (19.10.2026): env-only рубильник и потолок bounded
    # декод-фоллбэка/нормализации изображения (`services/image_normalize.py`).
    #   OFF → прежнее поведение (сниффер + честный отказ; без фоллбэка).
    #   MAX_DIMENSION — НЕОБЯЗАТЕЛЬНЫЙ потолок большей стороны
    #   подготовленной копии; 0 = без потолка (КОРР №2: без жёсткого 1024).
    MCA_VISION_NORMALIZE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_VISION_NORMALIZE_ENABLED", True)
    MCA_VISION_NORMALIZE_MAX_DIMENSION: ClassVar[int] = _env_int(
        "MCA_VISION_NORMALIZE_MAX_DIMENSION", 0)
    # ── VISION-ADAPT (19.10.2026, КОРР №2): единый поэтапный preprocessing ──
    # Решение об оптимизации — ТОЛЬКО от MIME/размера/пикселей/фактического
    # payload/лимитов/ответа API (никакой классификации контента и формы).
    #   REQUEST_MAX_BYTES — бюджет СЫРЫХ байт одного запроса (base64 ≈ ×4/3);
    #   0 = лимит НЕИЗВЕСТЕН → отправляем оригинал и адаптируемся по
    #   фактическому ответу (retry ≤1 только на подтверждённый size/format);
    #   PREP_MAX_PIXELS — мягкий потолок пикселей подготовленной копии;
    #   ADAPT_BUDGET_SECONDS — общий bounded-бюджет адаптивного анализа.
    # Фрагментация (`segment_plan`/`plan_segments`/`merge_segment_analyses`/
    # `dedup_lines`) — НЕ-дефолтные утилиты (в обычном пути не вызываются);
    # их параметры: SEGMENT_MAX / SEGMENT_OVERLAP_RATIO.
    MCA_VISION_REQUEST_MAX_BYTES: ClassVar[int] = _env_int(
        "MCA_VISION_REQUEST_MAX_BYTES", 700_000)
    MCA_VISION_PREP_MAX_PIXELS: ClassVar[int] = _env_int_min(
        "MCA_VISION_PREP_MAX_PIXELS", 4_000_000, 65_536)
    MCA_VISION_SEGMENT_MAX: ClassVar[int] = _env_int_min(
        "MCA_VISION_SEGMENT_MAX", 8, 1)
    MCA_VISION_SEGMENT_OVERLAP_RATIO: ClassVar[float] = _env_float_min(
        "MCA_VISION_SEGMENT_OVERLAP_RATIO", 0.12, 0.10)
    MCA_VISION_ADAPT_BUDGET_SECONDS: ClassVar[float] = _env_float_min(
        "MCA_VISION_ADAPT_BUDGET_SECONDS", 90.0, 5.0)
    # Env-only аварийные потолки (не каталог; ADR D13): клампят владельческие
    # значения каталога limits_vision (spec §8.4). MAX_BYTES/MAX_PIXELS —
    # decompression-bomb protection (TH-4); DOWNLOAD_CONCURRENCY — лимит
    # одновременных загрузок; DEFERRED_TTL — срок отложенных заданий;
    # CAPABILITY_TTL — TTL кеша capabilities (provider/endpoint/model/
    # config_revision); REOCR_BUDGET — бюджет повторных чтений фрагмента.
    MCA_VISION_MAX_BYTES: ClassVar[int] = _env_int_min(
        "MCA_VISION_MAX_BYTES", 20 * 1024 * 1024, 1)
    MCA_VISION_MAX_PIXELS: ClassVar[int] = _env_int_min(
        "MCA_VISION_MAX_PIXELS", 25_000_000, 1)
    MCA_VISION_DOWNLOAD_CONCURRENCY: ClassVar[int] = _env_int_min(
        "MCA_VISION_DOWNLOAD_CONCURRENCY", 4, 1)
    MCA_VISION_DEFERRED_TTL_HOURS: ClassVar[int] = _env_int_min(
        "MCA_VISION_DEFERRED_TTL_HOURS", 24, 1)
    MCA_VISION_CAPABILITY_TTL_HOURS: ClassVar[int] = _env_int_min(
        "MCA_VISION_CAPABILITY_TTL_HOURS", 6, 1)
    MCA_VISION_REOCR_BUDGET: ClassVar[int] = _env_int_min(
        "MCA_VISION_REOCR_BUDGET", 2, 0)
    # ── ASAP-VISION-SYNC-01 §5/§watchdog: env-дефолты выходного контракта
    # Vision и жизненного цикла медиа-задач. Значения — ФОЛБЭК для горячей
    # конфигурации: владелец правит их в каталоге (PG-only ключи
    # `models.vision_max_output_tokens`, `models.vision_reasoning`,
    # `models.vision_structured_output`, `limits.vision_*`); env остаётся
    # аварийной осью и источником заводских значений.
    #   * VISION_MAX_OUTPUT_TOKENS — предел ВЫВОДА модели (0 = по классу
    #     маршрута: 4096 для обычной VLM, 16384 для reasoning);
    #   * READINESS_WAIT_SECONDS — интерактивное ожидание готовности (не
    #     отменяет Vision; запрос уходит в pending/defer);
    #   * ASSOCIATION_WINDOW_SECONDS — окно слабых связей «фото рядом»;
    #   * PENDING_INTENT_TTL_SECONDS — срок жизни ожидающего запроса;
    #   * JOB_* — lease/очередь/общий срок жизни операции/попытки/backoff
    #     watchdog'а (терминальный исход гарантирован).
    VISION_MAX_OUTPUT_TOKENS: ClassVar[int] = _env_int_min(
        "VISION_MAX_OUTPUT_TOKENS", 0, 0)
    MCA_VISION_READINESS_WAIT_SECONDS: ClassVar[float] = _env_float_min(
        "MCA_VISION_READINESS_WAIT_SECONDS", 20.0, 0.0)
    MCA_VISION_ASSOCIATION_WINDOW_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_ASSOCIATION_WINDOW_SECONDS", 900, 1)
    MCA_VISION_PENDING_INTENT_TTL_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_PENDING_INTENT_TTL_SECONDS", 1800, 1)
    MCA_VISION_JOB_LEASE_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_JOB_LEASE_SECONDS", 180, 1)
    MCA_VISION_QUEUE_WAIT_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_QUEUE_WAIT_SECONDS", 300, 1)
    MCA_VISION_JOB_LIFETIME_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_JOB_LIFETIME_SECONDS", 1800, 1)
    MCA_VISION_JOB_MAX_RECOVERIES: ClassVar[int] = _env_int_min(
        "MCA_VISION_JOB_MAX_RECOVERIES", 3, 0)
    MCA_VISION_JOB_BACKOFF_BASE_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_JOB_BACKOFF_BASE_SECONDS", 30, 1)
    MCA_VISION_JOB_BACKOFF_MAX_SECONDS: ClassVar[int] = _env_int_min(
        "MCA_VISION_JOB_BACKOFF_MAX_SECONDS", 300, 1)
    # ── Раунд 10.44 (MCA-20, ADR-1028-20 §8.3/D13): kill-switches Temporal
    # Factcheck ─ рубильники фичи (FC-06C §6.3, 28.10.2026: 83→82 — K3 кеш
    # готовых вердиктов удалён вместе с кешем); env-only ClassVar, default
    # ON, резолв per-call (`services/mca_gates.py`), никогда не бросают;
    # OFF = бит-в-бит d298f1f/2.58.63. K1 master (ON-путь envelope-пайплайна;
    # OFF → легаси-путь хендлера с легаси-кеш-слагом `factcheck`); K2 — tool
    # `fact_check` (OFF — скрытие + серверная проверка, defence in depth).
    # В param_catalog НЕ добавляются (Δ каталога = 0 для рубильников).
    MCA_TEMPORAL_FACTCHECK_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TEMPORAL_FACTCHECK_ENABLED", True)
    MCA_TEMPORAL_FACTCHECK_TOOL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TEMPORAL_FACTCHECK_TOOL_ENABLED", True)
    # Env-only аварийные потолки/лимиты (не каталог; ADR D13): клампят
    # владельческие значения каталога temporal_factcheck. MAX_RUNS_LIST —
    # потолок выборки runs для виджета «Аналитики»; MAX_EVIDENCE_PER_RUN —
    # потолок evidence-строк на прогон (защита от раздувания v33).
    MCA_TEMPORAL_MAX_RUNS_LIST: ClassVar[int] = _env_int_min(
        "MCA_TEMPORAL_MAX_RUNS_LIST", 50, 1)
    MCA_TEMPORAL_MAX_EVIDENCE_PER_RUN: ClassVar[int] = _env_int_min(
        "MCA_TEMPORAL_MAX_EVIDENCE_PER_RUN", 20, 1)
    # ── Раунд 10.46 (MCA-12, ADR-1028-21 §8.3/D13, санкция T-5154): kill-
    # switches Stories UI — ровно 2 рубильника фичи (83→85); env-only ClassVar,
    # default ON, резолв per-call (`services/mca_gates.py`), никогда не бросают.
    # Гейты НЕЗАВИСИМЫ по осям (прецедент mca-07): K1 — мастер витринного
    # контура (блок «Истории чата» + read-API `/api/stories*` + витрины
    # T-5169); K2 — мутационный контур (POST /api/stories/{id}/action).
    # OFF = паритет по своей оси (блок скрыт/мутации закрыты, честный
    # disabled; фасад mca-05 не выключается — его жизненный цикл
    # `MCA_EPISODES_ENABLED`). В param_catalog НЕ добавляются (Δ каталога = 0).
    MCA_STORIES_VITRINA_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_STORIES_VITRINA_ENABLED", True)
    MCA_STORIES_MANAGE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_STORIES_MANAGE_ENABLED", True)
    # ── Раунд 10.37 (MCA-10a, ADR-1028-14 D8, spec §9 / ТЗ §14.4): поля
    # группы «Случайность» — 13 migratable-настроек (Settings + bot_settings;
    # env-имена = именам полей). Секрет `RANDOM_QUANTUM_API_KEY` — пусто =
    # «не настроен» (сырое значение наружу не отдаётся: только маска).
    # `memory.random_*` — per-chat (chat_params); `keys.random_quantum_*` —
    # глобальные (вкладка LLM Провайдеры). `plan` — только описание, покупки
    # нет; endpoint — owner-only, runtime origin-guard (только ANU HTTPS).
    # Дефолты: quantum / fallback ON / 0.05 / 0.05 / ANU / 1024 uint16 /
    # timeout 5 / watermark 256 / buffer 2048.
    RANDOM_SOURCE: str = _env_str("RANDOM_SOURCE", "quantum")
    # QRNG P3/F3 (arch D6): заводской дефолт явного PRNG-отката — выключен
    # для новых установок. Существующая сохранённая строка владельца (true в
    # проде) не перезаписывается: сид идёт ON CONFLICT DO NOTHING, рантайм
    # читает значение из настроек, а не из этого дефолта.
    RANDOM_FALLBACK_TO_PSEUDORANDOM: bool = _env_bool(
        "RANDOM_FALLBACK_TO_PSEUDORANDOM", False)
    RANDOM_EXPLORATION_PROBABILITY: float = _env_float(
        "RANDOM_EXPLORATION_PROBABILITY", 0.05)
    RANDOM_SLEEP_EXPLORATION_PROBABILITY: float = _env_float(
        "RANDOM_SLEEP_EXPLORATION_PROBABILITY", 0.05)
    RANDOM_QUANTUM_PROVIDER: str = _env_str(
        "RANDOM_QUANTUM_PROVIDER", "ANU Quantum Numbers")
    RANDOM_QUANTUM_ENDPOINT: str = _env_str(
        "RANDOM_QUANTUM_ENDPOINT", "https://api.quantumnumbers.anu.edu.au")
    RANDOM_QUANTUM_API_KEY: str = os.getenv("RANDOM_QUANTUM_API_KEY", "")
    RANDOM_QUANTUM_PLAN: str = _env_str("RANDOM_QUANTUM_PLAN", "Trial")
    RANDOM_QUANTUM_BATCH_LENGTH: int = _env_int(
        "RANDOM_QUANTUM_BATCH_LENGTH", 1024)
    RANDOM_QUANTUM_DATA_TYPE: str = _env_str(
        "RANDOM_QUANTUM_DATA_TYPE", "uint16")
    RANDOM_QUANTUM_REQUEST_TIMEOUT_SECONDS: int = _env_int_min(
        "RANDOM_QUANTUM_REQUEST_TIMEOUT_SECONDS", 5, 1)
    RANDOM_QUANTUM_REFILL_LOW_WATERMARK: int = _env_int_min(
        "RANDOM_QUANTUM_REFILL_LOW_WATERMARK", 256, 1)
    RANDOM_QUANTUM_BUFFER_MAX_VALUES: int = _env_int_min(
        "RANDOM_QUANTUM_BUFFER_MAX_VALUES", 2048, 256)
    # QRNG P5 (QAN-REC-IBM-01): IBM Quantum Platform — отдельные защищённые
    # поля key/CRN (маска, global admin) и несекретные instance/region/
    # channel. Env-слой — только fallback: действующие значения читаются из
    # bot_settings (global), чатовый override не поддерживается.
    RANDOM_IBM_API_KEY: str = os.getenv("RANDOM_IBM_API_KEY", "")
    RANDOM_IBM_CRN: str = os.getenv("RANDOM_IBM_CRN", "")
    RANDOM_IBM_INSTANCE: str = _env_str(
        "RANDOM_IBM_INSTANCE", "open-instance")
    RANDOM_IBM_REGION: str = _env_str("RANDOM_IBM_REGION", "us-east")
    RANDOM_IBM_CHANNEL: str = _env_str(
        "RANDOM_IBM_CHANNEL", "ibm_quantum_platform")
    # ── Раунд 10.39 (MCA-16, ADR-1028-15 D9): «Опыт и уроки» — 2 migratable-
    # настройки (Settings + bot_settings; env-имена = именам полей).
    # `memory.experience_learning_enabled` — UI-гейт НОВОГО обучения
    # (пакетный review); уже выученные уроки продолжают действовать.
    # `memory.experience_review_cadence` — каденция review (hourly/daily/
    # weekly; default daily). Читаются hot на каждом тике — без рестарта.
    # Kill-switches K1–K4 остаются env-only ClassVar (выше) — не дублируются.
    EXPERIENCE_LEARNING_ENABLED: bool = _env_bool(
        "EXPERIENCE_LEARNING_ENABLED", True)
    EXPERIENCE_REVIEW_CADENCE: str = _env_str(
        "EXPERIENCE_REVIEW_CADENCE", "daily")
    # ── Раунд 10.26 (A6, ADR-1026-18 D1/D10): env-only ClassVar kill-switch
    # инструмента `get_user_context` (structured memory lookup поверх
    # существующего досье/RAG). Δ каталога = 0 (в param_catalog НЕ входит,
    # прецедент ARTICLE_TOOL_ENABLED). Default ON.
    #   MEMORY_LOOKUP_ENABLED — OFF → инструмент не объявляется LLM
    #   (`active_tools`); наличие схемы `TOOL_GET_USER_CONTEXT` и канон
    #   `TOOL_CALLING_TOOLS == 12` — безусловны; первые 11 имён — байт-в-байт.
    MEMORY_LOOKUP_ENABLED: ClassVar[bool] = _env_bool(
        "MEMORY_LOOKUP_ENABLED", True)
    # ── Раунд 10.26 (A3, ADR-1026-16 D6): env-only ClassVar киль-свитч
    # единого ImageRequest (§18–§21). Δ каталога = 0 (в param_catalog НЕ
    # входит). Default ON.
    #   UNIFIED_IMAGE_REQUEST_ENABLED — OFF → legacy-путь: пре-гейт ключевика
    #   строит вызов напрямую (как в baseline), tool-путь не проверяет маркер
    #   прогона (нет skipped/already_handled), описание `generate_image` —
    #   байт-в-байт прежний текст (tool_schemas.py D4/D6).
    UNIFIED_IMAGE_REQUEST_ENABLED: ClassVar[bool] = _env_bool(
        "UNIFIED_IMAGE_REQUEST_ENABLED", True)
    # Максимальное число Telegram sendMessage-частей, на которые можно
    # разбить LONG legacy-саммари (~4000 симв./часть): prompt-бюджет
    # parts×4000−200 + send-time кап чанков (_send_chunked/…_publish_plain_
    # document из legacy-контура). ТОЛЬКО Legacy-контур (ASAP-2 §1): на
    # Hybrid Article не влияет.
    MAX_SUMMARY_PARTS: int = _env_int("MAX_SUMMARY_PARTS", 1)
    SUMMARY_TIMEZONE: str = os.getenv("SUMMARY_TIMEZONE", "Asia/Yekaterinburg")
    # ── 10.20 (БЛОК 5.1, О4 FINAL, ADR-1020-3): «Часовой пояс чата» —
    # НОВЫЙ per-chat ключ (limits.chat_timezone) для Time Injection
    # (`build_messages`, первым user-блоком). Пусто → фолбэк на
    # SUMMARY_TIMEZONE (расписания воркеров НЕ трогаем).
    CHAT_TIMEZONE: str = os.getenv("CHAT_TIMEZONE", "")
    # ── Раунд 10 (F-10 §5.1): локальная таймзона дня бюджетов фона ──
    WORKER_BUDGET_TZ: str = os.getenv("WORKER_BUDGET_TZ", "Asia/Yekaterinburg")
    # ── Раунд 10 (F-7 §5.2): суточные бюджеты глобального ключа на чат ──
    # Раунд 10.19 (F2, ADR-1019-2 D5): консервативный предохранитель —
    # 100 вызовов / 500 000 токенов. Безлимит (`-1`) — ТОЛЬКО per-chat override
    # (сид настроек чатов/UI), НЕ глобальный дефолт (UPD3 п.2).
    CHAT_GLOBAL_KEY_BUDGET_TOKENS: int = _env_int(
        "CHAT_GLOBAL_KEY_BUDGET_TOKENS", 500000)
    CHAT_GLOBAL_KEY_BUDGET_REQUESTS: int = _env_int(
        "CHAT_GLOBAL_KEY_BUDGET_REQUESTS", 100)
    # ── Раунд 10 (F-10 §5.2): суточные бюджеты фоновых воркеров ──
    WORKER_DAILY_LLM_CALLS_GLOBAL: int = _env_int(
        "WORKER_DAILY_LLM_CALLS_GLOBAL", 200)
    WORKER_DAILY_LLM_TOKENS_GLOBAL: int = _env_int(
        "WORKER_DAILY_LLM_TOKENS_GLOBAL", 500000)
    # Раунд 10.19 (F2, ADR-1019-2 D5): фон per-chat — консервативный
    # предохранитель 60 / 300 000 (глобальный фон 200/500k НЕ меняется).
    WORKER_DAILY_LLM_CALLS_PER_CHAT: int = _env_int(
        "WORKER_DAILY_LLM_CALLS_PER_CHAT", 60)
    WORKER_DAILY_LLM_TOKENS_PER_CHAT: int = _env_int(
        "WORKER_DAILY_LLM_TOKENS_PER_CHAT", 300000)
    # ── Хотфикс-5 (round10.25): отдельный (env-only ClassVar, вне каталога →
    # Δ каталога = 0) суточный лимит генерации изображений. Прежде метрика
    # `image_calls` реюзала `WORKER_DAILY_LLM_*` и обложка саммари конкурировала
    # с обычными LLM-вызовами чата (`reason=budget`). Теперь — собственная
    # ветка `worker_budget._metric_limit(METRIC_IMAGE_CALLS)`; лимит резолвится
    # из этих env-значений без обращения к каталогу. Семантика sentinel та же
    # (`0` = запрет, `<0` = безлимит).
    WORKER_DAILY_IMAGE_CALLS_PER_CHAT: ClassVar[int] = _env_int(
        "WORKER_DAILY_IMAGE_CALLS_PER_CHAT", 60)
    WORKER_DAILY_IMAGE_CALLS_GLOBAL: ClassVar[int] = _env_int(
        "WORKER_DAILY_IMAGE_CALLS_GLOBAL", 200)
    # ── Раунд 10.26 (A5, ADR-1026-17 D4/D11): env-only ClassVar киль-свитч
    # атомарного резерва дневного лимита изображений (kill-switch, default ON).
    # Δ каталога = 0 (sam флаг В param_catalog НЕ входит; каталожный ключ —
    # отдельный `limits.image_daily_limit`, ParamSpec IMAGE_DAILY_LIMIT).
    #   IMAGE_DAILY_LIMIT_ENABLED — OFF → legacy `consume`-путь (байт-в-байт
    #   поведение baseline hotfix-5: без резерва/журнала/commit-release).
    IMAGE_DAILY_LIMIT_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_DAILY_LIMIT_ENABLED", True)
    # ── Раунд 10.26 (A4, ADR-1026-19 D7/D4): env-only киль-свитч памяти в
    # image-пути (§22–§25) + image-специфичные капы визуального среза.
    # Δ каталога = 0 (в param_catalog НЕ входят; ClassVar — не dataclass-поля).
    #   IMAGE_CONTEXT_MEMORY_ENABLED — OFF → режим A3: память не читается,
    #   `context_required=False`, промпт = `extract_prompt` (байт-в-байт).
    #   Капы строже A6 и в его потолках (A6 appearance 10/20, slice 5/10,
    #   result 4000). Hard-потолки — код-константы в helper-модуле.
    IMAGE_CONTEXT_MEMORY_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_CONTEXT_MEMORY_ENABLED", True)
    IMAGE_CONTEXT_FACTS_MAX: ClassVar[int] = _env_int(
        "IMAGE_CONTEXT_FACTS_MAX", 8)
    IMAGE_CONTEXT_FACT_MAX_CHARS: ClassVar[int] = _env_int(
        "IMAGE_CONTEXT_FACT_MAX_CHARS", 160)
    IMAGE_CONTEXT_SLICE_MAX: ClassVar[int] = _env_int(
        "IMAGE_CONTEXT_SLICE_MAX", 3)
    IMAGE_CONTEXT_SLICE_MAX_CHARS: ClassVar[int] = _env_int(
        "IMAGE_CONTEXT_SLICE_MAX_CHARS", 200)
    IMAGE_CONTEXT_TOTAL_MAX_CHARS: ClassVar[int] = _env_int(
        "IMAGE_CONTEXT_TOTAL_MAX_CHARS", 1200)
    # Retention журнала резейвов (ledger `image_reservation`, PG-only):
    # env-only, дней; opportunistic-purge ≤1/сутки/процесс (ADR-1026-17 D3).
    IMAGE_RESERVATION_RETENTION_DAYS: ClassVar[int] = _env_int(
        "IMAGE_RESERVATION_RETENTION_DAYS", 30)
    # ── ADD-TR.4 (ADTR-POSTGEN, 19.10.2026): env-only киль-свитч и бюджет
    # пост-генерационного Vision-анализа ФАКТИЧЕСКОГО отправленного файла
    # (`services/postgen_vision.py`). Δ каталога = 0 (ClassVar — не
    # dataclass-поля, в param_catalog НЕ входят).
    #   IMAGE_POSTGEN_VISION_ENABLED — OFF → контур не выполняется вовсе:
    #   блок `<image_result>`/JSON `generate_image` байт-в-байт прежние
    #   (откат без остаточных полей/вызовов).
    #   IMAGE_POSTGEN_VISION_TIMEOUT_SECONDS — bounded-бюджет ожидания
    #   (проба capability + вызов анализатора): исчерпание → честный
    #   `pending`, доставка и ответ не блокируются.
    IMAGE_POSTGEN_VISION_ENABLED: ClassVar[bool] = _env_bool(
        "IMAGE_POSTGEN_VISION_ENABLED", True)
    IMAGE_POSTGEN_VISION_TIMEOUT_SECONDS: ClassVar[float] = _env_float_min(
        "IMAGE_POSTGEN_VISION_TIMEOUT_SECONDS", 20.0, 0.05)
    WORKER_PRIORITY_ORDER: str = os.getenv(
        "WORKER_PRIORITY_ORDER", "nostalgia,lore,dream")
    WORKER_BUDGET_JITTER_MINUTES: int = _env_int(
        "WORKER_BUDGET_JITTER_MINUTES", 5)
    # ── Раунд 10 (F-9 §3): мастер-тумблер «Функции PERMsoc» (дефолт FALSE) ──
    PERMSOC_ENABLED: bool = _env_bool("PERMSOC_ENABLED", False)
    # ── Раунд 10.9 (ADR-109-4): независимый тумблер Славика (дефолт TRUE) ──
    # Untouched → True → поведение байт-в-байт; OFF → только триггеры Славика
    # молчат (Костя/Леха/Оля/мимикрия не затронуты).
    SLAVIK_ENABLED: bool = _env_bool("SLAVIK_ENABLED", True)
    # SHOP-UNIVERSAL-PARAMS-01: отдельный канонический тумблер дефолтного
    # ответа Славика «пошёл нахуй» (Branch 3 handlers/slavik.py). Не
    # затрагивает остальные реакции Славика (гифка/фото/мимикрия/куча).
    # Дефолт True — поведение не меняется.
    SLAVIK_CATCHALL_ENABLED: bool = _env_bool("SLAVIK_CATCHALL_ENABLED", True)
    # Пусто = /summary разрешена всем (R9/D62).
    ALLOWED_SUMMARY_IDS: tuple[int, ...] = _env_int_tuple("ALLOWED_SUMMARY_IDS", ())
    # Epic 31 (D94): true = /summary только для ADMIN_USER_ID (ALLOWED_SUMMARY_IDS
    # игнорируется); false = всем/по списку (старое поведение).
    SUMMARY_ADMIN_ONLY: bool = _env_bool("SUMMARY_ADMIN_ONLY", False)
    # JSON-словарь алиасов {"<user_id>": "<alias>"} (R7/D61).
    SUMMARY_ALIASES: str = os.getenv("SUMMARY_ALIASES", "")
    SUMMARY_THROTTLE_SECONDS: float = _env_float("SUMMARY_THROTTLE_SECONDS", 60.0)
    SUMMARY_CHUNK_DELAY: float = _env_float("SUMMARY_CHUNK_DELAY", 2.0)
    # Пусто = все чаты, в которых есть сообщения.
    SUMMARY_TARGET_CHAT_IDS: tuple[int, ...] = _env_int_tuple("SUMMARY_TARGET_CHAT_IDS", ())
    SUMMARY_MAX_WINDOW_MESSAGES: int = _env_int("SUMMARY_MAX_WINDOW_MESSAGES", 500)
    SUMMARY_MAX_MESSAGE_CHARS: int = _env_int("SUMMARY_MAX_MESSAGE_CHARS", 2000)
    SUMMARY_MAX_CONTEXT_CHARS: int = _env_int("SUMMARY_MAX_CONTEXT_CHARS", 120000)
    SUMMARY_RAG_L2_LIMIT: int = _env_int("SUMMARY_RAG_L2_LIMIT", 10)
    SUMMARY_RAG_L3_LIMIT: int = _env_int("SUMMARY_RAG_L3_LIMIT", 10)
    SUMMARY_COMPRESS_BATCH: int = _env_int("SUMMARY_COMPRESS_BATCH", 100)
    # ── ASAP-2.1 (ADR-1028-1 D1, §5:2965): env-слой S1-констант удалён вместе
    # с префильтром (удаление сущности, не «выключатель»). Прежние PG/env-
    # значения `summary_filter_*` могут оставаться в БД/.env — читателей нет,
    # `hot_config._coerce` возвращает raw-значение при отсутствии spec;
    # startup не валидирует каталог против БД и не ломается (откат-безопасно).
    # ── Эпик 2 / S3 round1026 (ADR-1026-5 D4): слот модели summary L1 (§82).
    # Env ClassVar = дефолтный слой; с ASAP-2 round1027 (ADR-1027-10 D11/§13)
    # ключи КАТАЛОГИЗИРОВАНЫ как PG-only `models.summary_l1_base_url`/
    # `models.summary_l1_model_name`/`keys.summary_l1_api_key` (secret) —
    # рантайм резолвит hot-first, пусто → глобальная основная модель
    # (наследование ≠ аварийное резервирование: ошибка dedicated уходит в
    # существующую политику LLM_FALLBACK_*). Секрет не логируется (R17).
    SUMMARY_L1_BASE_URL: ClassVar[str] = _env_str("SUMMARY_L1_BASE_URL", "")
    SUMMARY_L1_MODEL_NAME: ClassVar[str] = _env_str("SUMMARY_L1_MODEL_NAME", "")
    SUMMARY_L1_API_KEY: ClassVar[str] = _env_str("SUMMARY_L1_API_KEY", "")
    # ── Эпик 2 / S5 round1026 (ADR-1026-7 D3): слот модели summary L2 «Писатель»
    # (§82) — env-only ClassVar (НЕ dataclass-поля → вне каталога, Δ каталога = 0;
    # UI-слот/каталог — S6 при врезке). Пусто → глобальная основная модель
    # (наследование ≠ аварийное резервирование). Резолвер L2 читает hot-first
    # (`models.summary_l2_*`/`keys.summary_l2_api_key`) — forward-compatible.
    # Секрет не логируется (R17).
    SUMMARY_L2_BASE_URL: ClassVar[str] = _env_str("SUMMARY_L2_BASE_URL", "")
    SUMMARY_L2_MODEL_NAME: ClassVar[str] = _env_str("SUMMARY_L2_MODEL_NAME", "")
    SUMMARY_L2_API_KEY: ClassVar[str] = _env_str("SUMMARY_L2_API_KEY", "")
    # ── Эпик 2 / S5 round1026 (ADR-1026-7 D3/D5) — AMEND ADR-1026-12 D2 (S10):
    # режим генерации Саммари гибридным L2-путём (L1 → пакет → L2). env-only
    # ClassVar (Δ каталога = 0, F8 не переиздаётся). Default ON (§107/ADR-1026-12
    # D2): после деплоя новый пайплайн — основной во всех чатах БЕЗ ручного
    # действия; `_run` резолвит `hybrid=True` и уходит в `_run_hybrid_l2` (ровно
    # 2 LLM-вызова). Резолв-цепочка `per-chat → hot → env/default` сохранена
    # байт-в-байт и работает как АВАРИЙНЫЙ kill-switch: явный `false` (env +
    # рестарт либо non-catalog `flags.summary_hybrid_l2_enabled=false`)
    # возвращает прежний `_generate_two_call`. «Ручная активация» (ON-действие/
    # UI-селектор Legacy↔Hybrid) не требуется и запрещена (§107).
    SUMMARY_HYBRID_L2_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_HYBRID_L2_ENABLED", True)
    # ── Эпик 2 / S9 round1026 (ADR-1026-8 D1/D8): флаг тест-контура «Тестирование»
    # (§113) — env-only ClassVar (НЕ dataclass-поле → вне каталога, Δ каталога=0).
    # Default ON: это тумблер доступности UI/API (dry-run 0/0/0, только global
    # admin), а НЕ гейт публикации. OFF — hot-OFF `SUMMARY_TEST_UI_ENABLED=false`
    # → вкладка UI скрыта + API 404. Живой пайплайн/публикация не затрагиваются.
    SUMMARY_TEST_UI_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_TEST_UI_ENABLED", True)
    # ── ASAP-2 round1027 (mca-asap2-summary-pipeline, ADR-1027-10): слой
    # настроек Hybrid-контура. Каждый ключ — hot-ключ PG-каталога
    # (`limits.summary_hybrid_*`, §13/§14), env ClassVar — дефолтный слой
    # (резолв hot-first; per-chat для limits-класса — существующий паттерн).
    # Trim-костыль 2.58.32 (`SUMMARY_L2_TRIM_ENABLED`) УДАЛЁН по §16:2536–2545
    # (параграфы Hybrid-статьи не режутся и не бракуются ни одним капом).
    # `limits.max_summary_parts` здесь НЕ наследуется: он выведен из Hybrid
    # полностью и остался строго Legacy-контуру (prompt-бюджет parts×4000−200
    # + send-кап plain-чанков, контракт (d)/§1/D5).
    # Режим статьи (casual|serious|deep_research), default serious (§2:2011).
    SUMMARY_HYBRID_RESPONSE_MODE: ClassVar[str] = _env_str(
        "SUMMARY_HYBRID_RESPONSE_MODE", "serious")
    # Мягкие цели длины статьи: 0 — по пресету (casual 4000/5,
    # serious 6500/8, deep_research 11000/14 — spec Q4); явное >0 побеждает
    # пресет. Это TARGETS (инструкция в L2-промпте), НЕ валидатор и НЕ ножницы.
    SUMMARY_HYBRID_TARGET_CHARS: ClassVar[int] = _env_int(
        "SUMMARY_HYBRID_TARGET_CHARS", 0)
    SUMMARY_HYBRID_TARGET_PARAGRAPHS: ClassVar[int] = _env_int(
        "SUMMARY_HYBRID_TARGET_PARAGRAPHS", 0)
    # Широкий safety ceiling НАБЛЮДЕНИЯ (default 24000 = 0.75×RICH_MAX_CHARS):
    # 24000<chars≤32000 → публикуем + WARN `L2_OVER_SOFT_CEILING`; chars>32000
    # → технический fail-closed `too_long` (§99) → LEVEL-3 Legacy. Никогда не
    # механическая обрезка (spec Q4/T-3939).
    SUMMARY_HYBRID_MAX_CHARS: ClassVar[int] = _env_int(
        "SUMMARY_HYBRID_MAX_CHARS", 24000)
    # ── §11/D7: РАЗДЕЛЬНЫЕ бюджеты контекста. Hybrid читает ТОЛЬКО эти
    # ключи (`limits.summary_hybrid_context_*`); Legacy — только старые
    # `limits.summary_max_context_*`. Масштаб дефолтов паритетен общим
    # (30000 токенов / 120000 симв.), но ключи независимы (§11:2353–2356).
    SUMMARY_HYBRID_CONTEXT_TOKENS: ClassVar[int | None] = _env_int_optional(
        "SUMMARY_HYBRID_CONTEXT_TOKENS", None)   # None → 30000 (резолвер)
    SUMMARY_HYBRID_CONTEXT_CHARS: ClassVar[int] = _env_int(
        "SUMMARY_HYBRID_CONTEXT_CHARS", 120000)
    # Output reserve (env-only ClassVar, Δ каталога = 0 — инфраструктурная
    # защита окна ответа, не пользовательская настройка; spec Q5): из бюджета
    # L1/L2-входа вычитаются до упаковки/сборки пакета.
    SUMMARY_L1_OUTPUT_RESERVE_TOKENS: ClassVar[int] = _env_int(
        "SUMMARY_L1_OUTPUT_RESERVE_TOKENS", 4000)
    SUMMARY_L2_OUTPUT_RESERVE_TOKENS: ClassVar[int] = _env_int(
        "SUMMARY_L2_OUTPUT_RESERVE_TOKENS", 6000)
    # ── §15/§8/§9: Recovery-тумблеры — hot-ключи каталога + env-слой
    # (резолв hot-first, kill-switch'и аварийного режима; spec Q6):
    # ON (default): детерминированный локальный ремонт ответа L1 между parse и
    # validate (unknown-id → удалить, evidence→membership расширить, пустые
    # fact/topic → снять; `services/summary_l1_repair.py`, 0 LLM). OFF →
    # строгий валидатор v2 без ремонта (unknown id → fatal).
    SUMMARY_L1_REPAIR_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L1_REPAIR_ENABLED", True)
    # ON (default): РОВНО одна исправляющая повторная LLM-попытка в run_l1 при
    # невалидном ответе ПОСЛЕ deterministic repair (reason в user-контенте,
    # §15:2508–2520; НЕ same-prompt). НЕ ретраятся: транспорт
    # (LLMError/LLMTimeoutError) и переполнение контракта too_many_*.
    # Hot-слой: `flags.summary_hybrid_l1_retry_enabled`. OFF → single-shot.
    SUMMARY_L1_RETRY_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_L1_RETRY_ENABLED", True)
    # ON (default): LEVEL-3 — при недоведении Hybrid-контура до публикации
    # выполняется полный Legacy-пайплайн (`_run_legacy_pipeline`, System2
    # two-call/single по SYSTEM2_SUMMARY_ENABLED, чанки ≤ MAX_SUMMARY_PARTS).
    # Hot-слой: `flags.summary_legacy_fallback_enabled`. OFF → hybrid-провал
    # терминален (осознанный аварийный режим, §9/ADR-1027-10 D8).
    SUMMARY_LEGACY_FALLBACK_ENABLED: ClassVar[bool] = _env_bool(
        "SUMMARY_LEGACY_FALLBACK_ENABLED", True)

    # ── GraphRAG (Epic 26) ─────────────────────────────────────────
    # False = extraction-вызов при архивации не делается (ровно старое поведение)
    GRAPH_RAG_ENABLED: bool = _env_bool("GRAPH_RAG_ENABLED", True)
    # Инкремент веса ребра при повторном упоминании связи (D70)
    GRAPH_EDGE_WEIGHT_INCREMENT: int = _env_int("GRAPH_EDGE_WEIGHT_INCREMENT", 1)
    # Сколько рёбер-справок подмешивать в /summary (35.5)
    GRAPH_TOP_EDGES_LIMIT: int = _env_int("GRAPH_TOP_EDGES_LIMIT", 5)
    # Максимум триплетов, сохраняемых за один extraction-вызов (35.4)
    GRAPH_EXTRACT_MAX_TRIPLETS: int = _env_int("GRAPH_EXTRACT_MAX_TRIPLETS", 50)

    # ── Раунд 10.24 (F1, ADR-1024-6): устойчивость фонового graph-extract ──
    # env-only ClassVar (НЕ dataclass-поля → вне каталога, Δ каталога = 0).
    # Kill-switch: False → прежний одиночный вызов generate() (без чанков и
    # отдельного дедлайна — байт-в-байт старое поведение).
    GRAPH_EXTRACT_RETRY_ENABLED: ClassVar[bool] = _env_bool(
        "GRAPH_EXTRACT_RETRY_ENABLED", True)
    # Окно промпта на один фоновый вызов и потолок чанков на батч.
    GRAPH_EXTRACT_CHUNK_CHARS: ClassVar[int] = _env_int(
        "GRAPH_EXTRACT_CHUNK_CHARS", 4000)
    GRAPH_EXTRACT_MAX_CHUNKS: ClassVar[int] = _env_int(
        "GRAPH_EXTRACT_MAX_CHUNKS", 3)
    # Отдельный дедлайн и bounded retry фонового канала (вне общего generate).
    GRAPH_EXTRACT_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "GRAPH_EXTRACT_TIMEOUT_SECONDS", 120.0)
    GRAPH_EXTRACT_MAX_ATTEMPTS: ClassVar[int] = _env_int(
        "GRAPH_EXTRACT_MAX_ATTEMPTS", 2)
    # Порог последовательных полных фейлов батча → явный drop (не молча).
    GRAPH_EXTRACT_MAX_BATCH_FAILURES: ClassVar[int] = _env_int(
        "GRAPH_EXTRACT_MAX_BATCH_FAILURES", 3)

    # ── GraphRAG v2 (Epic 46) ─────────────────────────────────────
    # TTL фактов (search_fact/youtube_content/web_content), дней; отдельно от
    # FULL_MEMORY_RETENTION_DAYS=30 / ARCHIVE_MEMORY_RETENTION_DAYS=90 (D175).
    # chat_history-факты — expires_at NULL (вечно).
    GRAPH_FACT_TTL_DAYS: int = _env_int("GRAPH_FACT_TTL_DAYS", 14)
    # Гибридный RAG (55.6): top-K фактов в контекст.
    GRAPH_RAG_FACTS_LIMIT: int = _env_int("GRAPH_RAG_FACTS_LIMIT", 10)
    # Жёсткий потолок символов XML-контекста RAG (truncate с WARNING).
    GRAPH_RAG_CONTEXT_MAX_CHARS: int = _env_int("GRAPH_RAG_CONTEXT_MAX_CHARS", 2000)
    # F1/T-1419 (spec §3.2, ТЗ §1): порог «устаревания» факта RAG, дней.
    # Возраст факта СТРОГО больше порога → пометка «(Внимание: возможно
    # устарело)»; ровно порог — не устарел. Дефолт 180 (≈6 мес). Управляется
    # через limits.rag_stale_after_days (категория limits, per-chat).
    RAG_STALE_AFTER_DAYS: int = _env_int("RAG_STALE_AFTER_DAYS", 180)

    # ── Раунд 4 (T-715, FR-D5): память-команды «запомни/забудь» для участников ──
    # False = команды работают только у админа/модератора (юзеру — фраза-отказ).
    MEMORY_COMMANDS_USER_ENABLED: bool = _env_bool("MEMORY_COMMANDS_USER_ENABLED", False)
    # Срок «запомни» (origin user_memory), дней; 0 = вечно (экспирация выключена).
    MEMORY_COMMANDS_REMEMBER_TTL_DAYS: int = _env_int("MEMORY_COMMANDS_REMEMBER_TTL_DAYS", 365)

    # ── Фаза 2 (импорт истории, T-755): бессрочное хранение памяти ──────────
    # True = все TTL/retention-очистки памяти пропускаются (сырьё и факты не
    # удаляются и не сжимаются по сроку годности — для исторического импорта).
    # Управляется админкой (memory.infinite_retention, категория memory);
    # env нужен для сида каталога/тестов полноты (env_name обязан совпадать).
    INFINITE_RETENTION: bool = _env_bool("INFINITE_RETENTION", False)

    # ── SmartModule: FactCheck + SmartSearch (Epic 33, D104) ─────
    # Ключи поисковиков. Пусто = уровень каскада отключён (WARNING при старте).
    # Секреты — ТОЛЬКО в .env (R17): не в коде, не в .env.example.
    TAVILY_API_KEY: str = _env_str("TAVILY_API_KEY", "")
    EXA_API_KEY: str = _env_str("EXA_API_KEY", "")
    # Длина LLM-ответа, символы; <100 → дефолт 4000 (WARNING).
    SEARCH_MAX_SYMBOLS: int = _env_int_min("SEARCH_MAX_SYMBOLS", 4000, 100)
    FACTCHECK_MAX_SYMBOLS: int = _env_int_min("FACTCHECK_MAX_SYMBOLS", 4000, 100)
    # Кулдауны per (chat, user) в СЕКУНДАХ (float; прецедент SUMMARY_THROTTLE_SECONDS —
    # НЕ time-format). <0 → дефолт 300.0 (WARNING). 0 = кулдаун выключен.
    SEARCH_COOLDOWN_SECONDS: float = _env_float_min("SEARCH_COOLDOWN_SECONDS", 300.0, 0.0)
    FACTCHECK_COOLDOWN_SECONDS: float = _env_float_min("FACTCHECK_COOLDOWN_SECONDS", 300.0, 0.0)

    # ── SmartModule: YouTube + Web (Epic 37) ──────────────────
    # Длина LLM-ответа И лимит контекста (транскрипт/страница), символы;
    # <100 → дефолт 4000 (WARNING). Прецедент SEARCH_MAX_SYMBOLS (двойное назначение).
    YOUTUBE_MAX_SYMBOLS: int = _env_int_min("YOUTUBE_MAX_SYMBOLS", 4000, 100)
    WEBPAGE_MAX_SYMBOLS: int = _env_int_min("WEBPAGE_MAX_SYMBOLS", 4000, 100)
    # Кулдауны per (chat, user) в СЕКУНДАХ (float; прецедент SEARCH_COOLDOWN_SECONDS —
    # НЕ time-format). <0 → дефолт 300.0 (WARNING). 0 = кулдаун выключен.
    # Раздельные трекеры → троттлинг YouTube и Web НЕЗАВИСИМ (46.9).
    YOUTUBE_COOLDOWN_SECONDS: float = _env_float_min("YOUTUBE_COOLDOWN_SECONDS", 300.0, 0.0)
    WEBPAGE_COOLDOWN_SECONDS: float = _env_float_min("WEBPAGE_COOLDOWN_SECONDS", 300.0, 0.0)

    # ── SmartModule: YouTube engine failover (Epic 39, D142/D144) ──
    # Прокси для ОБОИХ движков (yt-dlp опция proxy; transcript-api proxies
    # {"http": u, "https": u}). Пусто = без прокси. R17: значение НЕ логируется.
    YOUTUBE_TRANSCRIPT_PROXY_URL: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_URL", "")
    # Путь к Netscape-файлу cookies (yt-dlp cookiefile; transcript-api cookies=).
    # Пусто = без cookies. R17: значение НЕ логируется.
    YOUTUBE_COOKIES_FILE: str = _env_str("YOUTUBE_COOKIES_FILE", "")
    # Epic 81 (Section 82, D313): resident-прокси Webshare для transcript-api.
    # Пара «Proxy Username/Password» из dashboard.webshare.io (НЕ аккаунтные
    # логин/пароль). R17: значения НИКОГДА не логируются (только факт configured).
    YOUTUBE_TRANSCRIPT_PROXY_USERNAME: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_USERNAME", "")
    YOUTUBE_TRANSCRIPT_PROXY_PASSWORD: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_PASSWORD", "")
    # CSV-коды стран (напр. "de,us") → Webshare filter_ip_locations. Пусто = без фильтра.
    YOUTUBE_TRANSCRIPT_PROXY_LOCATIONS: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_LOCATIONS", "")
    # Не-Webshare оверрайды (GenericProxyConfig http://domain:port). Пусто = не используются.
    YOUTUBE_TRANSCRIPT_PROXY_DOMAIN: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_DOMAIN", "")
    YOUTUBE_TRANSCRIPT_PROXY_PORT: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_PORT", "")
    # Webshare retries_when_blocked (int). Пусто = дефолт библиотеки.
    YOUTUBE_TRANSCRIPT_PROXY_RETRIES: str = _env_str("YOUTUBE_TRANSCRIPT_PROXY_RETRIES", "")

    # ── SmartModule: Checkup (Epic 42) ────────────────────────────
    # Кулдаун per-chat в СЕКУНДАХ (float; прецедент SEARCH_COOLDOWN_SECONDS —
    # НЕ time-format). <0 → дефолт 300.0 (WARNING). 0 = выключен.
    CHECKUP_COOLDOWN_SECONDS: float = _env_float_min("CHECKUP_COOLDOWN_SECONDS", 300.0, 0.0)
    # Лимит ОТВЕТА LLM, символы; <100 → дефолт 3000 (WARNING).
    # SMART-CORRECTIVE-01 §7 (S3B-INPUT): это ЖЕЛАЕМЫЙ объём пользовательского
    # отчёта (`{max_symbols}` промпта). Он не ограничивает сбор данных,
    # payload и исследование — раньше, позже и сейчас это разные лимиты.
    CHECKUP_MAX_SYMBOLS: int = _env_int_min("CHECKUP_MAX_SYMBOLS", 3000, 100)
    # ── Checkup 400 (Epic 49, Section 57.5) ──
    # ОПЕРАТОРСКИЙ потолок user-входа (<system_logs>), символы; <1000 → 12000
    # (WARNING). SMART-CORRECTIVE-01 §7 (S3B-INPUT): действует только при
    # effective `flags.budgets_enabled=true`; при OFF доказательства не режутся
    # по старому лимиту. Всегда дополнительно действует физическая ёмкость
    # модели (`services/model_capacity`), а при переполнении сохраняются
    # существенные факты и честно называется доступный остаток. Сохранённые
    # значения владельца не перезаписываются.
    CHECKUP_MAX_INPUT_SYMBOLS: int = _env_int_min("CHECKUP_MAX_INPUT_SYMBOLS", 12000, 1000)
    # ── SELF-DIAG-01 D1: локальный источник логов чекапа ──
    # Окно чтения журнала (строк); <10 → дефолт 300.
    CHECKUP_LOG_WINDOW_LINES: int = _env_int_min("CHECKUP_LOG_WINDOW_LINES", 300, 10)
    # Необязательный пин systemd-юнита. Пусто = unit определяется из
    # собственного /proc/self/cgroup; значение принимается только при
    # совпадении с живым cgroup (устаревшее имя не даёт ложное «ошибок нет»).
    CHECKUP_LOG_UNIT: str = _env_str("CHECKUP_LOG_UNIT", "")

    # ── /info + /edit_info (Epic 43) ────────────────────────────
    # Кулдаун /info per-chat в СЕКУНДАХ (float; прецедент SEARCH_COOLDOWN_SECONDS).
    # <0 → дефолт 300.0 (WARNING). 0 = выключен.
    INFO_COOLDOWN_SECONDS: float = _env_float_min("INFO_COOLDOWN_SECONDS", 300.0, 0.0)
    # Путь к справке: CWD-относительный или абсолютный; UTF-8 (52.1 #2)
    INFO_TEXT_FILE: str = _env_str("INFO_TEXT_FILE", "info_text.md")

    # ── DirectChat (Epic 50, Section 58) ───────────────────────
    # Epic 52 (T-411, R52-4): keyword-триггер «бот»/«ботохуета»/«ботина»/
    # «ботяра»/«ботик»/«ботохуйня» с word-boundary. false = keyword-ветка молчит
    # (reply на бота и mention работают как раньше).
    DIRECT_CHAT_BOTWORD_ENABLED: bool = _env_bool("DIRECT_CHAT_BOTWORD_ENABLED", True)
    # Epic 60 Фаза E (67.2, T-492, правило п.49): keyword-regex «бот»-семьи —
    # КОНФИГ, не код. Дефолт байт-в-байт равен старому литералу
    # handlers/direct_chat.py (тесты 61.5 зелёные без правок); невалидный
    # regex → WARNING + дефолт при импорте хендлера (бот не падает).
    CHAT_BOTWORD_PATTERN: str = _env_str(
        "CHAT_BOTWORD_PATTERN",
        r"(?i)(?<![0-9a-zа-яё_./])бот(?:ина|яра|ик|охуета|охуйня)?(?![0-9a-zа-яё_])")
    # Последние сообщений чата для фона <Global_Context> (58.6).
    CHAT_GLOBAL_CONTEXT_LIMIT: int = _env_int("CHAT_GLOBAL_CONTEXT_LIMIT", 100)
    # Token Bucket: обращений подряд до кулдауна; <1 → дефолт 3 (WARNING).
    CHAT_BURST_LIMIT: int = _env_int_min("CHAT_BURST_LIMIT", 3, 1)
    # Полное восстановление зарядов после последнего допущенного обращения, сек.
    CHAT_COOLDOWN_SECONDS: float = _env_float_min("CHAT_COOLDOWN_SECONDS", 300.0, 0.0)
    # TTL памяти bot_direct_reply-фактов, дней; пусто/отсутствие → 30 (кодовый
    # дефолт раунда 3, FR-C2); явный 0 = expires_at NULL (вечное, по ТЗ).
    CHAT_DIRECT_REPLY_TTL_DAYS: int | None = _env_int_optional("CHAT_DIRECT_REPLY_TTL_DAYS", 30)
    # Потолок символов <Global_Context>; <500 → дефолт 4000 (WARNING).
    CHAT_GLOBAL_CONTEXT_MAX_CHARS: int = _env_int_min("CHAT_GLOBAL_CONTEXT_MAX_CHARS", 4000, 500)
    # Глубина рекурсии <Conversation_Thread> (reply-цепочка); <1 → дефолт 6.
    CHAT_THREAD_MAX_DEPTH: int = _env_int_min("CHAT_THREAD_MAX_DEPTH", 6, 1)
    # Потолок символов <Conversation_Thread>; <500 → дефолт 2000 (WARNING).
    CHAT_THREAD_MAX_CHARS: int = _env_int_min("CHAT_THREAD_MAX_CHARS", 2000, 500)

    # ── Smart Cache (Epic 51 → EVOL-031) ───────────────────────
    # EVOL-031 (30.10.2026): Exact Match Cache готовых LLM-ответов удалён
    # (handlers search/web/youtube + direct_dedup + UI «Умный кэш»).
    # SMART_CACHE_ENABLED и SMART_CACHE_TTL_SECONDS больше НЕ читаются
    # кодом: включить replay через эти ключи невозможно. Поля оставлены
    # аддитивно (совместимость старых .env; никакого эффекта).
    SMART_CACHE_ENABLED: bool = _env_bool("SMART_CACHE_ENABLED", False)
    SMART_CACHE_TTL_SECONDS: int = _env_int_min("SMART_CACHE_TTL_SECONDS", 1800, 60)
    # Потолок строк ОБЩЕЙ таблицы smart_cache (теперь только технические
    # маркеры: update-identity 24 h + wide-context срезы фактчека); <100 →
    # дефолт 1000 (WARNING). Активен.
    SMART_CACHE_MAX_ROWS: int = _env_int_min("SMART_CACHE_MAX_ROWS", 1000, 100)
    # F17 (раунд 10.24, ADR-1024-18): kill-switch устойчивости smart_cache к
    # `database is locked` — паритет PRAGMA (WAL/busy_timeout/synchronous),
    # bounded retry на `locked`, структурный WARNING при исчерпании.
    # env-only ClassVar → в param_catalog НЕ добавляется (Δ каталога = 0).
    # ON (default) = новое поведение; OFF = байт-в-байт прежнее (без PRAGMA/retry).
    SMART_CACHE_LOCK_RESILIENCE_ENABLED: ClassVar[bool] = _env_bool(
        "SMART_CACHE_LOCK_RESILIENCE_ENABLED", True)

    # F0.5 (раунд 10.25, ADR-1025-5 — AMEND ADR-1024-18): kill-switch
    # устойчивости main write-path (`services/database.py`, summary_memory,
    # persistent_throttling) к `database is locked` — single-writer
    # (`Database.write_transaction`) + bounded retry на `locked` +
    # структурный WARNING/счётчик при исчерпании. env-only ClassVar → в
    # param_catalog НЕ добавляется (Δ каталога = 0). ON (default) = новое
    # поведение; OFF = байт-в-байт прежнее (без сериализации/повторов).
    DB_LOCK_RESILIENCE_ENABLED: ClassVar[bool] = _env_bool(
        "DB_LOCK_RESILIENCE_ENABLED", True)

    # ── Раунд 10.27 (MCA Wave 0, ADR-1027-3 D9 / ADR-1027-1 D7) ────────────
    # Единая политика kill-switch волны 0: env-only ClassVar, default ON,
    # резолв per-call, никогда не бросает; OFF = точный паритет baseline
    # (без новых записей/эффектов). В param_catalog НЕ добавляются
    # (Δ каталога = 0). Существующий DB_LOCK_RESILIENCE_ENABLED уважается.
    # `MCA_TX_OWNERSHIP_ENABLED` (default ON; OFF → прежний write_transaction,
    # как в baseline: rollback вне lock).
    MCA_TX_OWNERSHIP_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TX_OWNERSHIP_ENABLED", True)
    # `MCA_TASK_SUPERVISOR_ENABLED` (default ON; OFF → без реестра/durable/
    # coalescing). Объявлен/резолвится уже сейчас; durable `task_jobs` — v14.
    MCA_TASK_SUPERVISOR_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TASK_SUPERVISOR_ENABLED", True)
    # `MCA_SCHEMA_MIGRATIONS_ENABLED` (default ON; OFF → legacy-путь миграций
    # без нового runner/backup-обвязки, паритет baseline).
    MCA_SCHEMA_MIGRATIONS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_SCHEMA_MIGRATIONS_ENABLED", True)
    # `MCA_EVENT_CONTRACT_ENABLED` (default ON; OFF → события как в baseline:
    # `emit_agentic_event` без start/outcome/durable). ADR-1027-2 D10.
    MCA_EVENT_CONTRACT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EVENT_CONTRACT_ENABLED", True)
    # `MCA_TELEMETRY_STORE_ENABLED` (default ON; OFF → только структурный лог,
    # без durable-персистенции `mca_events`). ADR-1027-2 D10.
    MCA_TELEMETRY_STORE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TELEMETRY_STORE_ENABLED", True)
    # Ретенция MCA-13 (env-only ClassVar, Δ каталога=0): подробные строки —
    # 14 суток, терминальные события — 90 суток (ADR-1027-2 D4; §17.3).
    MCA_DETAILED_LOG_RETENTION_DAYS: ClassVar[int] = _env_int(
        "MCA_DETAILED_LOG_RETENTION_DAYS", 14)
    MCA_TERMINAL_EVENT_RETENTION_DAYS: ClassVar[int] = _env_int(
        "MCA_TERMINAL_EVENT_RETENTION_DAYS", 90)
    # ── Раунд 10.27 (MCA Wave 1, `mca-03-message-identity`, ADR-1027-4 D9) ──
    # env-only ClassVar, default ON, резолв per-call, Δ каталога = 0.
    # `MCA_MESSAGE_IDENTITY_ENABLED` (OFF → legacy ingestion/импорт без
    # канонической идентичности/source records; паритет baseline 7165ff7).
    MCA_MESSAGE_IDENTITY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_MESSAGE_IDENTITY_ENABLED", True)
    # `MCA_MESSAGE_REVISION_TRACKING_ENABLED` (OFF → редакции без
    # версионирования; текущее поведение baseline).
    MCA_MESSAGE_REVISION_TRACKING_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_MESSAGE_REVISION_TRACKING_ENABLED", True)
    # ── Раунд 10.27 (MCA Wave 1, `mca-02-safe-fetch-cookies`, ADR-1027-5 D12) ──
    # env-only ClassVar, default ON, резолв per-call, Δ каталога = 0.
    # `MCA_SAFE_FETCH_ENABLED` (OFF → legacy-путь загрузки: без SSRF/лимитов).
    MCA_SAFE_FETCH_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_SAFE_FETCH_ENABLED", True)
    # `MCA_EGRESS_GUARD_ENABLED` (OFF → без loopback egress-контроля для
    # медиа-подпроцессов/yt-dlp/прокси; паритет baseline).
    MCA_EGRESS_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EGRESS_GUARD_ENABLED", True)
    # Отдельная env-only конфигурация доверенных API/локальных служб (D4):
    # приватные/loopback-цели допустимы ТОЛЬКО для этих хостов/портов и
    # НИКОГДА для пользовательских URL. Пусто → дефолт localhost/loopback.
    SAFE_FETCH_TRUSTED_HOSTS: ClassVar[str] = _env_str(
        "SAFE_FETCH_TRUSTED_HOSTS", "")
    SAFE_FETCH_TRUSTED_PORTS: ClassVar[str] = _env_str(
        "SAFE_FETCH_TRUSTED_PORTS", "9000,11434,8081,5432,4416")
    # Опциональный upstream-прокси для egress-guard (гео/резидентный доступ).
    SAFE_FETCH_UPSTREAM_PROXY: ClassVar[str] = _env_str(
        "SAFE_FETCH_UPSTREAM_PROXY", "")
    # Лимиты SafeFetcher (env-only, Δ каталога = 0).
    SAFE_FETCH_HTML_MAX_BYTES: ClassVar[int] = _env_int(
        "SAFE_FETCH_HTML_MAX_BYTES", 5 * 1024 * 1024)
    SAFE_FETCH_HTML_MAX_DECOMPRESSED_BYTES: ClassVar[int] = _env_int(
        "SAFE_FETCH_HTML_MAX_DECOMPRESSED_BYTES", 8 * 1024 * 1024)
    SAFE_FETCH_HTML_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "SAFE_FETCH_HTML_TIMEOUT_SECONDS", 10.0)
    SAFE_FETCH_IMAGE_MAX_BYTES: ClassVar[int] = _env_int(
        "SAFE_FETCH_IMAGE_MAX_BYTES", 25 * 1024 * 1024)
    SAFE_FETCH_VIDEO_MAX_BYTES: ClassVar[int] = _env_int(
        "SAFE_FETCH_VIDEO_MAX_BYTES", 2_000_000_000)
    SAFE_FETCH_VIDEO_MAX_DECOMPRESSED_BYTES: ClassVar[int] = _env_int(
        "SAFE_FETCH_VIDEO_MAX_DECOMPRESSED_BYTES", 2_000_000_000)
    SAFE_FETCH_VIDEO_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "SAFE_FETCH_VIDEO_TIMEOUT_SECONDS", 240.0)
    # ── Раунд 10.27 (MCA Wave 1, `mca-04a-provenance-contract`, ADR-1027-6 D11) ─
    # Единая политика kill-switch 04a: env-only ClassVar, default ON, резолв
    # per-call, никогда не бросает; OFF = точный паритет baseline; в
    # `param_catalog` НЕ добавляются (Δ каталога = 0; F8 NOT_APPLICABLE).
    # `MCA_PROVENANCE_ENABLED` (OFF → legacy-путь без типизированных
    # SourceRef/EvidenceLink/статусов; новые записи/связи не создаются).
    MCA_PROVENANCE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_PROVENANCE_ENABLED", True)
    # `MCA_FACT_ATTRIBUTION_ENABLED` (OFF → legacy-атрибуция фактов: target=asker,
    # name-scope читатели, Layer B person_facts не сохраняются). Инертен при
    # `MCA_PROVENANCE_ENABLED=OFF`.
    MCA_FACT_ATTRIBUTION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_FACT_ATTRIBUTION_ENABLED", True)
    # `MCA_EVIDENCE_RECONSTRUCTION_ENABLED` (OFF → восстановление старых
    # записей не запускается; прямо сохранённое происхождение фиксируется).
    # Инертен при `MCA_PROVENANCE_ENABLED=OFF`.
    MCA_EVIDENCE_RECONSTRUCTION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EVIDENCE_RECONSTRUCTION_ENABLED", True)
    # ── Раунд 10.27 (MCA Wave 1, `mca-07-retrieval-context`, ADR-1027-7 D12) ─
    # Единая политика kill-switch mca-07: env-only ClassVar, default ON,
    # резолв per-call, никогда не бросает; OFF = точный паритет baseline; в
    # `param_catalog` НЕ добавляются (Δ каталога = 0; F8 NOT_APPLICABLE).
    # ON (default) = новые политики mca-07; OFF = байт-в-байт прежний путь.
    # `MCA_RETRIEVAL_CONTEXT_ENABLED` — ON: единый retrieval-контракт
    # (комбинация каналов + эпизоды-первыми) и embedding-identity-политика;
    # OFF: legacy-путь retrieval/embedding (без объединённого контракта).
    MCA_RETRIEVAL_CONTEXT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RETRIEVAL_CONTEXT_ENABLED", True)
    # `MCA_EVIDENCE_BUNDLE_ENABLED` — ON: единый in-memory EvidenceBundle;
    # OFF: legacy-сборка контекста без bundle.
    MCA_EVIDENCE_BUNDLE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EVIDENCE_BUNDLE_ENABLED", True)
    # `MCA_ADAPTIVE_CONTEXT_BUDGET_ENABLED` — ON: полный учёт payload +
    # адаптивность + protected spans + pre-flight; OFF: прежний
    # `_apply_context_budget` (паритет baseline).
    MCA_ADAPTIVE_CONTEXT_BUDGET_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_ADAPTIVE_CONTEXT_BUDGET_ENABLED", True)
    # `MCA_TYPED_RERANKER_ENABLED` — ON: типизированный список ID + отдельный
    # статус/детерминированный bounded fallback; OFF: прежний reranker.
    MCA_TYPED_RERANKER_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TYPED_RERANKER_ENABLED", True)
    # `MCA_SUMMARY_SINGLEFLIGHT_ENABLED` — ON: singleflight/coalescing +
    # high-watermark/CAS сводок; OFF: прежний fire-and-forget/HWM-less upsert.
    MCA_SUMMARY_SINGLEFLIGHT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_SUMMARY_SINGLEFLIGHT_ENABLED", True)
    # `MCA_CONTEXT_ANSWER_CACHE_ENABLED` — ON (default): активна MCA-07
    # context-keyed политика (legacy text-replay по одному нормализованному
    # query/chat/user для контекстных ответов ОТКЛЮЧЁН; update-дедуп по
    # (chat_id, tg_message_id) сохранён). OFF: прежний ответный кеш (baseline).
    MCA_CONTEXT_ANSWER_CACHE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CONTEXT_ANSWER_CACHE_ENABLED", True)
    # ── Раунд 10.27 (MCA Wave 0 — остаток, `mca-17a-observability-core`, ADR-1027-8 D12) ─
    # Ядро наблюдаемости: реестр процессов/trace-span/lifecycle/watchdog/
    # инциденты/телеметрия. Единая политика kill-switch: env-only ClassVar,
    # default ON, резолв per-call, никогда не бросает; OFF = точный паритет
    # baseline. В `param_catalog` НЕ добавляются (Δ каталога = 0; F8
    # NOT_APPLICABLE).
    # Мастер: OFF → паритет baseline целиком (без реестра/span/lifecycle/
    # watchdog/инцидентов; `emit_mca_event`/ExecutionGraph как есть).
    MCA_OBSERVABILITY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_OBSERVABILITY_ENABLED", True)
    # OFF → реестр процессов не публикуется/не регистрируется.
    MCA_PROCESS_REGISTRY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_PROCESS_REGISTRY_ENABLED", True)
    # OFF → события без расширенных span-полей (только контракт MCA-13).
    MCA_TRACE_SPAN_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TRACE_SPAN_ENABLED", True)
    # OFF → lifecycle/`partial`/`degraded`/linked job не вычисляются.
    MCA_JOB_LIFECYCLE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_JOB_LIFECYCLE_ENABLED", True)
    # OFF → нет watchdog/takeover/stale-детекта (heartbeat только как данные).
    MCA_HEARTBEAT_WATCHDOG_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_HEARTBEAT_WATCHDOG_ENABLED", True)
    # OFF → инциденты не группируются/не ведутся.
    MCA_INCIDENTS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_INCIDENTS_ENABLED", True)
    # OFF → доставка в миниапп выключена (нет push/polling-выдачи инцидентов).
    MCA_INCIDENT_PUSH_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_INCIDENT_PUSH_ENABLED", True)
    # OFF → нет дискового spool/degraded-счётчика (только structural fallback).
    MCA_TELEMETRY_SPOOL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_TELEMETRY_SPOOL_ENABLED", True)
    # Fault injection — default OFF, dev/test-only, НЕ product-функция/виджет,
    # вне effective-state §20.2 (ADR-1027-8 D6/§5.5).
    MCA_FAULT_INJECTION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_FAULT_INJECTION_ENABLED", False)
    # Пороги/лимиты (env-only): heartbeat 15s / stale 60s / progress-stall по
    # типу стадии / push ≤10s / spool-потолок (ADR-1027-8 D7/D10/D11).
    MCA_JOB_HEARTBEAT_SECONDS: ClassVar[int] = _env_int(
        "MCA_JOB_HEARTBEAT_SECONDS", 15)
    MCA_JOB_STALE_SECONDS: ClassVar[int] = _env_int(
        "MCA_JOB_STALE_SECONDS", 60)
    MCA_INCIDENT_PUSH_INTERVAL_SECONDS: ClassVar[int] = _env_int(
        "MCA_INCIDENT_PUSH_INTERVAL_SECONDS", 10)
    MCA_TELEMETRY_SPOOL_MAX_EVENTS: ClassVar[int] = _env_int(
        "MCA_TELEMETRY_SPOOL_MAX_EVENTS", 2000)
    MCA_PROGRESS_STALL_DEFAULT_SECONDS: ClassVar[int] = _env_int(
        "MCA_PROGRESS_STALL_DEFAULT_SECONDS", 600)
    MCA_PROGRESS_STALL_LLM_SECONDS: ClassVar[int] = _env_int(
        "MCA_PROGRESS_STALL_LLM_SECONDS", 300)
    MCA_PROGRESS_STALL_VIDEO_SECONDS: ClassVar[int] = _env_int(
        "MCA_PROGRESS_STALL_VIDEO_SECONDS", 1800)
    MCA_PROGRESS_STALL_ARCHIVE_SECONDS: ClassVar[int] = _env_int(
        "MCA_PROGRESS_STALL_ARCHIVE_SECONDS", 3600)

    # ── Раунд 10.27 (MCA Wave 2, `mca-04b-dossier-rebuild`, ADR-1027-9 D13) ──
    # Kill-switch пересборки досье: env-only ClassVar, default ON, резолв
    # per-call (services/mca_gates.py), никогда не бросает; OFF = точный
    # паритет baseline (legacy `run_dossier_rebuild` без нового контракта/
    # состояний). В `param_catalog` НЕ добавляются (Δ каталога = 0; F8
    # NOT_APPLICABLE). `MCA_DOSSIER_*` инертны при OFF нижележащих гейтов
    # (`MCA_TASK_SUPERVISOR_ENABLED`/`MCA_PROVENANCE_ENABLED`/
    # `MCA_EVIDENCE_RECONSTRUCTION_ENABLED`/`MCA_FACT_ATTRIBUTION_ENABLED`/
    # `MCA_OBSERVABILITY_ENABLED`).
    # Мастер full rebuild: OFF → legacy-путь как сейчас (без нового контракта).
    MCA_DOSSIER_REBUILD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_REBUILD_ENABLED", True)
    # OFF → фоновый проход по архиву не запускается.
    MCA_DOSSIER_BACKGROUND_PASS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_BACKGROUND_PASS_ENABLED", True)
    # OFF → read-time восстановление происхождения не запускается (инертен
    # при `MCA_EVIDENCE_RECONSTRUCTION_ENABLED=OFF` — не дублируется).
    MCA_DOSSIER_READ_RECONSTRUCTION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_READ_RECONSTRUCTION_ENABLED", True)
    # OFF → безопасная реклассификация накопленных данных не выполняется.
    MCA_DOSSIER_RECLASSIFY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_RECLASSIFY_ENABLED", True)
    # OFF → прямая запись как сейчас (без staging/generation).
    MCA_DOSSIER_STAGING_ACTIVATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_STAGING_ACTIVATION_ENABLED", True)
    # OFF → gate mca-07 FTS-only как сейчас (активация поколения не
    # выполняется; `ensure_embedding_generation` остаётся no-op при active).
    MCA_EMBEDDING_GENERATION_ACTIVATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EMBEDDING_GENERATION_ACTIVATION_ENABLED", True)
    # OFF → прежний namespace-отпечаток импорта (`import:<export_id>:<digest>`,
    # `legacy_import_v1` не переприсваивается).
    MCA_DOSSIER_NAMESPACE_FINGERPRINT_V2_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_NAMESPACE_FINGERPRINT_V2_ENABLED", True)
    # Env-only лимиты (не каталог): размер ПОРЦИИ обработки в сообщениях
    # (не токен-бюджет; ADR D14 — standalone env-only, без Model Capacity
    # Resolver); приоритет прямых ответов (direct-flow не блокируется).
    MCA_DOSSIER_BATCH_MAX_MESSAGES: ClassVar[int] = _env_int_min(
        "MCA_DOSSIER_BATCH_MAX_MESSAGES", 500, 1)
    MCA_DOSSIER_DIRECT_PRIORITY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DOSSIER_DIRECT_PRIORITY_ENABLED", True)

    # ── Раунд 10.27 (MCA Wave 2, `mca-05-episodes-stories`, ADR-1027-12 D13) ──
    # Kill-switch эпизодов/историй: env-only ClassVar, default ON, резолв
    # per-call (services/mca_gates.py), никогда не бросает; OFF = точный
    # паритет baseline (`lore_stories`/компилятор/mca-07 канал работают как
    # сегодня). В `param_catalog` НЕ добавляются (Δ каталога = 0; F8
    # NOT_APPLICABLE). `MCA_EPISODES_*` инертны при OFF мастер-гейта.
    # Мастер: OFF → новые пути неактивны целиком (пайплайн/backfill/
    # фасад/канал — legacy-поведение).
    MCA_EPISODES_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EPISODES_ENABLED", True)
    # OFF → фоновый backfill по архиву не запускается.
    MCA_EPISODES_BACKFILL_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EPISODES_BACKFILL_ENABLED", True)
    # OFF → кандидаты/подтверждения продолжений не строятся (склейка
    # историй — только вручную подтверждённые связи; OFF = без новых склеек).
    MCA_EPISODES_CONTINUATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EPISODES_CONTINUATION_ENABLED", True)
    # OFF → компилятор/mca-07 episode-канал работают как сегодня (legacy
    # `lore_stories` без фасада нового store).
    MCA_EPISODES_COMPILER_FACADE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EPISODES_COMPILER_FACADE_ENABLED", True)
    # Env-only лимиты (не каталог; прецедент ADR-1027-9 D14 — standalone,
    # без Model Capacity Resolver): размер ПОРЦИИ обработки в сообщениях
    # (не токен-бюджет); приоритет прямых ответов (direct-flow не блокируется).
    MCA_EPISODES_BATCH_MAX_MESSAGES: ClassVar[int] = _env_int_min(
        "MCA_EPISODES_BATCH_MAX_MESSAGES", 500, 1)
    MCA_EPISODES_DIRECT_PRIORITY_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_EPISODES_DIRECT_PRIORITY_ENABLED", True)

    # ── Раунд 10.27 (MCA-22 FINAL INTEGRATION, spec §4.2 / ADR-1028-6 D10) ──
    # Ровно 4 kill-switch фичи: env-only ClassVar, default ON, резолв
    # per-call (services/mca_gates.py), никогда не бросает; OFF = точный
    # паритет baseline. В `param_catalog` НЕ добавляются (Δ каталога = 0;
    # F8 NOT_APPLICABLE). В админ-UI не выносятся (§32). Существующие
    # рубильники (`MCA_CONTEXT_ANSWER_CACHE_ENABLED`, `MCA_EVIDENCE_BUNDLE_
    # ENABLED`, `MCA_PROVENANCE_ENABLED`, …) уважаются и не дублируются.
    # Мастер canonical-attribution: OFF → canonical envelope/projection,
    # quote resolver, claim envelope, speaker≠subject, producer-validator,
    # GraphRAG provenance enforcement и retrieval attribution недостижимы
    # (потребители читают/пишут как сегодня).
    MCA_CANONICAL_ATTRIBUTION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CANONICAL_ATTRIBUTION_ENABLED", True)
    # OFF → ledger `mca_bot_outputs` не пишется/не читается; `bot_replies`
    # остаётся как сегодня; quote-priority 5 недоступна (лестница → 6/7).
    MCA_BOT_OUTPUT_LEDGER_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_BOT_OUTPUT_LEDGER_ENABLED", True)
    # OFF → фразы-триггеры коррекции обрабатываются как обычный диалог;
    # существующие статусы не меняются.
    MCA_CORRECTION_REVALIDATION_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CORRECTION_REVALIDATION_ENABLED", True)
    # OFF → update-dedup/no-replay/duplicate guard/freshness retry/lineage
    # события неактивны; текущее поведение (legacy text-dedup живёт под
    # собственной политикой `MCA_CONTEXT_ANSWER_CACHE_ENABLED`).
    MCA_RESPONSE_FRESHNESS_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_RESPONSE_FRESHNESS_GUARD_ENABLED", True)

    # ── mca-06-sleep-paradigms (Wave 2, ADR-1028-9 D1–D12) ──────────────────
    # 7 kill-switch'ей фичи: env-only ClassVar, default ON, резолв per-call,
    # никогда не бросают; OFF = бит-в-бит 2.58.49. В param_catalog НЕ
    # добавляются (Δ каталога = 0; прецедент ASAP-4.1). В админ-UI не
    # выносятся — soft-откат слоя.
    #   GATE_RESOLVER        → resolver + точные причины в API/UI (§3);
    #   HISTORICAL_PROFILE   → профиль поиска, возраст ДО top_k, пакеты,
    #                          enrichment, возраст от message_timestamp (§4);
    #   EVIDENCE_TYPING      → независимость/мост/типизация/scope (§5, §8.1,
    #                          §8.6) — блок D/E;
    #   QUOTAS_SPLIT         → per-chat квоты + cooldown/backoff (§6) — F;
    #   RUN_REPORTS          → mca-17a-регистрация + отчёты (§7.2, §8.5) — G;
    #   REVISION_QUEUE       → очередь пересмотра (§8.4) — E;
    #   RANDOM_EXPLORE       → исследование случайных периодов (§8.7) — H.
    MCA_DREAM_GATE_RESOLVER_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_GATE_RESOLVER_ENABLED", True)
    MCA_DREAM_HISTORICAL_PROFILE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_HISTORICAL_PROFILE_ENABLED", True)
    MCA_DREAM_EVIDENCE_TYPING_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_EVIDENCE_TYPING_ENABLED", True)
    MCA_DREAM_QUOTAS_SPLIT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_QUOTAS_SPLIT_ENABLED", True)
    MCA_DREAM_RUN_REPORTS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_RUN_REPORTS_ENABLED", True)
    MCA_DREAM_REVISION_QUEUE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_REVISION_QUEUE_ENABLED", True)
    MCA_DREAM_RANDOM_EXPLORE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_DREAM_RANDOM_EXPLORE_ENABLED", True)
    # env-only константы исторического профиля (§4.2/§4.4; вне каталога):
    # pre-limit = factor × top_k (≥ 4×), cap тематических пакетов, границы
    # bounded resumable enrichment, backoff-база/потолок (§6.2).
    MCA_DREAM_HISTORICAL_PRELIMIT_FACTOR: ClassVar[int] = _env_int(
        "MCA_DREAM_HISTORICAL_PRELIMIT_FACTOR", 4)
    MCA_DREAM_MAX_TOPIC_PACKETS: ClassVar[int] = _env_int(
        "MCA_DREAM_MAX_TOPIC_PACKETS", 3)
    MCA_DREAM_ENRICH_MAX_ROUNDS: ClassVar[int] = _env_int(
        "MCA_DREAM_ENRICH_MAX_ROUNDS", 2)
    MCA_DREAM_ENRICH_BATCH_MESSAGES: ClassVar[int] = _env_int(
        "MCA_DREAM_ENRICH_BATCH_MESSAGES", 50)
    MCA_DREAM_BACKOFF_BASE_SECONDS: ClassVar[int] = _env_int(
        "MCA_DREAM_BACKOFF_BASE_SECONDS", 3600)
    MCA_DREAM_BACKOFF_CAP_SECONDS: ClassVar[int] = _env_int(
        "MCA_DREAM_BACKOFF_CAP_SECONDS", 86400)
    # cap очереди пересмотра зависимых выводов (§8.4; env-only, вне каталога).
    MCA_DREAM_REVISION_QUEUE_CAP: ClassVar[int] = _env_int(
        "MCA_DREAM_REVISION_QUEUE_CAP", 20)
    # mca-06 T-4723 (spec §6.1, D9): две границы ресурсов.
    #   PER_CHAT — суточная доступность конкретного чата (per-chat count);
    #   GLOBAL   — общая защита ресурсов по всей базе (count без chat_id).
    # Обе env-only, вне каталога (Δ каталога = 0). `GLOBAL` намеренно выше
    # `PER_CHAT`: одна неудача чата не блокирует остальные (A93/О3).
    MCA_DREAM_PER_CHAT_ATTEMPTS_LIMIT: ClassVar[int] = _env_int(
        "MCA_DREAM_PER_CHAT_ATTEMPTS_LIMIT", 1)
    MCA_DREAM_GLOBAL_ATTEMPTS_LIMIT: ClassVar[int] = _env_int(
        "MCA_DREAM_GLOBAL_ATTEMPTS_LIMIT", 30)

    # ── mca-08-character-speech (Wave 2, ADR-1028-11 D10) ───────────────────
    # K1/K2 блоков A+B: env-only ClassVar, default ON, резолв per-call
    # (`services/mca_gates.py`), никогда не бросают; OFF = байт-в-бит
    # 2.58.54. В param_catalog НЕ добавляются (Δ каталога = 0). K3/K4
    # добавляет Builder блоков C/D.
    #   CHARACTER_LAYERS → read-контекст слоёв + <Character_Rules> +
    #                      character_block у compose_verbalizer_system;
    #   CHARACTER_SPEECH → SpeechUnderstanding/<Speech_Understanding>/clarify.
    MCA_CHARACTER_LAYERS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CHARACTER_LAYERS_ENABLED", True)
    MCA_CHARACTER_SPEECH_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CHARACTER_SPEECH_ENABLED", True)
    # K3/K4 блоков C/D (ADR-1028-11 D3–D5/D8): scoped-просьбы по стилю/темам
    # и постпроцессор «форма только» (+form-гарды/fallback).
    #   STYLE_SCOPE → ingestion/права/резолв/<Style_Requests>/скрытая /style;
    #   POSTPROCESS_FORM_GUARD → form_contract-гарды G1–G3 + ≤1 повтор +
    #                             fallback у verbalize_validated.
    MCA_STYLE_SCOPE_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_STYLE_SCOPE_ENABLED", True)
    MCA_POSTPROCESS_FORM_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_POSTPROCESS_FORM_GUARD_ENABLED", True)
    # env-only TTL scoped-просьб (spec §5.4; не kill-switch, вне каталога):
    # participant — без срока (до сброса/supersede), chat — 7 дней, topic — 30.
    MCA_STYLE_SCOPE_CHAT_TTL_DAYS: ClassVar[int] = _env_int(
        "MCA_STYLE_SCOPE_CHAT_TTL_DAYS", 7)
    MCA_STYLE_SCOPE_TOPIC_TTL_DAYS: ClassVar[int] = _env_int(
        "MCA_STYLE_SCOPE_TOPIC_TTL_DAYS", 30)

    # ── mca-15-chat-statistics (Wave 2, ADR-1028-12 D8) ─────────────────────
    # K1/K2/K3: env-only ClassVar, default ON, резолв per-call
    # (`services/mca_gates.py`), никогда не бросают; OFF = байт-в-бит
    # 2.58.55. В param_catalog НЕ добавляются (Δ каталога = 0).
    #   CHAT_STATISTICS → stats-режим/measurement/MetricResult + FIX
    #                      измерительных путей (ярлыки/статусы/truncation);
    #   NUMERIC_CLAIM_GUARD → numeric-гард на путях отправки (блоки C/D);
    #   STATS_INTENT → классификатор намерения/хинт/reason-коды.
    MCA_CHAT_STATISTICS_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_CHAT_STATISTICS_ENABLED", True)
    MCA_NUMERIC_CLAIM_GUARD_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_NUMERIC_CLAIM_GUARD_ENABLED", True)
    MCA_STATS_INTENT_ENABLED: ClassVar[bool] = _env_bool(
        "MCA_STATS_INTENT_ENABLED", True)
    # env-only лимиты измерения (не kill-switch, вне каталога):
    # кап bounded-скана occurrences (строк) и кап примеров в результате.
    MCA_CHAT_STATS_OCCURRENCE_MAX_ROWS: ClassVar[int] = _env_int(
        "MCA_CHAT_STATS_OCCURRENCE_MAX_ROWS", 20000)
    MCA_CHAT_STATS_EXAMPLES_MAX: ClassVar[int] = _env_int(
        "MCA_CHAT_STATS_EXAMPLES_MAX", 20)

    # F0.3 (раунд 10.25, ADR-1025-3): размер ПАРТИИ паттернов анти-клише за
    # один LLM-вызов (в пределах выходного лимита модели) — отдельно от
    # ВМЕСТИМОСТИ `limits.anticliche_max_patterns` (200). env-only ClassVar →
    # в param_catalog НЕ добавляется (Δ каталога = 0). <1 → дефолт 40.
    ANTICLICHE_MAX_PATTERNS_PER_RUN: ClassVar[int] = _env_int_min(
        "ANTICLICHE_MAX_PATTERNS_PER_RUN", 40, 1)
    # F0.3 (ADR-1025-3 D2): лимит раундов пакетного добора за один прогон
    # (bounded; env-only ClassVar, default 3; <1 → 1). Δ каталога = 0.
    ANTICLICHE_MAX_ROUNDS: ClassVar[int] = _env_int_min(
        "ANTICLICHE_MAX_ROUNDS", 3, 1)

    # ── Epic 60 Фаза A (Section 63.5, R60-1/R60-2) ─────────────
    # Персистентный троттлинг (throttle_state/bot_replies, 63.1). false →
    # ровно старые in-memory инстансы (аварийный рубильник, прецедент
    # SMART_CACHE_ENABLED). Прод .env: не ставим (63.5).
    THROTTLE_PERSISTENT_ENABLED: bool = _env_bool("THROTTLE_PERSISTENT_ENABLED", True)
    # Таймаут ожидания per-chat замка генерации direct_chat (63.2), СЕКУНДЫ
    # (float; прецедент SEARCH_COOLDOWN_SECONDS — не duration). <0 → дефолт
    # 60.0 (WARNING). Таймаут → CHAT_LOCK_BUSY_PHRASES.
    CHAT_LOCK_WAIT_SECONDS: float = _env_float_min("CHAT_LOCK_WAIT_SECONDS", 60.0, 0.0)
    # Потолок словаря per-chat замков (ленивая чистка незалоченных); <16 →
    # дефолт 256 (WARNING).
    CHAT_LOCK_MAX_ENTRIES: int = _env_int_min("CHAT_LOCK_MAX_ENTRIES", 256, 16)
    # Параллельность LLM-генераций smart module на чат (замена per-chat замка
    # direct_chat и глобального лока summary на per-chat пул семафоров);
    # <1 → дефолт 3 (WARNING). 1 = строгая очередь (как раньше).
    SMARTMODULE_CONCURRENCY_PER_CHAT: int = _env_int_min(
        "SMARTMODULE_CONCURRENCY_PER_CHAT", 3, 1)
    # Таймаут ожидания слота пула в хендлерах smart module (search/factcheck/
    # youtube/web/checkup), СЕКУНДЫ (float). Таймаут → SMARTMODULE_BUSY_PHRASES.
    # direct_chat продолжает использовать CHAT_LOCK_WAIT_SECONDS.
    SMARTMODULE_CONCURRENCY_WAIT_SECONDS: float = _env_float_min(
        "SMARTMODULE_CONCURRENCY_WAIT_SECONDS", 60.0, 0.0)

    # ── Epic 60 Фаза B (Section 64.8, R60-3…R60-9) ─────────────
    # Дедуп фактов при записи (64.1): cosine ≥ HIGH → noop (+подтверждение),
    # [LOW, HIGH) → supersede (старый инвалидируется, новый unconfirmed),
    # < LOW → add. Канон порогов — T-459 тема 6. false → ровно старое поведение.
    GRAPH_DEDUP_ENABLED: bool = _env_bool("GRAPH_DEDUP_ENABLED", True)
    GRAPH_DEDUP_SIMILARITY_HIGH: float = _env_float("GRAPH_DEDUP_SIMILARITY_HIGH", 0.95)
    GRAPH_DEDUP_SIMILARITY_LOW: float = _env_float("GRAPH_DEDUP_SIMILARITY_LOW", 0.85)
    # Бонус веса при noop-подтверждении (64.1.2): weight+bonus, cap 1.0, floor 0.1.
    GRAPH_DEDUP_WEIGHT_BONUS: float = _env_float("GRAPH_DEDUP_WEIGHT_BONUS", 0.1)
    # Антиотравление (64.2): unconfirmed-факты старше N дней выбросит ленивый
    # фоновый пересмотр (66.11); в фазе B — только фильтр выдачи status='confirmed'.
    GRAPH_UNCONFIRMED_RETENTION_DAYS: int = _env_int("GRAPH_UNCONFIRMED_RETENTION_DAYS", 14)
    # Бэкап БД раз в день + текстовый экспорт фактов (64.3). false → джоб не стартует.
    MEMORY_BACKUP_ENABLED: bool = _env_bool("MEMORY_BACKUP_ENABLED", True)
    MEMORY_BACKUP_DIR: str = _env_str("MEMORY_BACKUP_DIR", "backups")
    # Legacy (не действует с F9/ADR-1024-2 и 2026-12-15 §8): хранится один
    # постоянный проверенный current snapshot. Значение парсится для
    # совместимости, но ротацией игнорируется.
    MEMORY_BACKUP_KEEP: int = _env_int_min("MEMORY_BACKUP_KEEP", 1, 1)
    MEMORY_BACKUP_HOUR: str = _env_str("MEMORY_BACKUP_HOUR", "05:00")
    # ── Раунд 10.24 (F9, ADR-1024-2): env-only ClassVar-рубильники retention
    # диска (services/disk_retention.py). Δ каталога = 0 (в param_catalog НЕ
    # входят; прецедент TOKEN_ANALYTICS_ENABLED).
    #   * DISK_RETENTION_ENABLED — kill-switch авто-ротации (default ON).
    #   * DB_BACKUP_KEEP — guard: ровно 1 последний бэкап БД (оба префикса);
    #     значения < 1 или > 1 игнорируются кодом (политика владельца UPD3 №5).
    #   * JSONL_NONHISTORY_RETENTION_DAYS — окно не-history JSONL (180 дней).
    #   * LOG_RETENTION_DAYS — окно логов journald (7 дней; применяет @DevOps).
    #   * HISTORY_JSONL_IMMUTABLE — hard-инвариант: архивы истории сообщений
    #     НЕ удаляются никогда (значение false игнорируется).
    DISK_RETENTION_ENABLED: ClassVar[bool] = _env_bool(
        "DISK_RETENTION_ENABLED", True)
    DB_BACKUP_KEEP: ClassVar[int] = _env_int("DB_BACKUP_KEEP", 1)
    JSONL_NONHISTORY_RETENTION_DAYS: ClassVar[int] = _env_int(
        "JSONL_NONHISTORY_RETENTION_DAYS", 180)
    LOG_RETENTION_DAYS: ClassVar[int] = _env_int("LOG_RETENTION_DAYS", 7)
    HISTORY_JSONL_IMMUTABLE: ClassVar[bool] = _env_bool(
        "HISTORY_JSONL_IMMUTABLE", True)
    # Кэш эмбеддингов (64.4): SHA-256-ключ, TTL дней, LRU-cap строк, ленивый
    # last_used_at (≥60с, без write-per-read). false → ровно старое поведение.
    EMBED_CACHE_ENABLED: bool = _env_bool("EMBED_CACHE_ENABLED", True)
    EMBED_CACHE_TTL_DAYS: int = _env_int_min("EMBED_CACHE_TTL_DAYS", 30, 1)
    # Epic 64: 50000 строк × ~6.5 КБ (float16 BLOB) ≈ стационар ~130 МБ;
    # было 50000 × ~46 КБ (JSON) ≈ 2.3 ГБ — источник взрывного роста БД.
    EMBED_CACHE_MAX_ROWS: int = _env_int_min("EMBED_CACHE_MAX_ROWS", 20000, 100)

    # ── Epic 64: ретраи фоллбэка + обслуживание БД ────────────────
    # Фоллбэк-чат: до N повторов транзиентных отказов (429/5xx/транспорт);
    # общий бюджет одной фоллбэк-цепочки (было жёстко 30с — мало при 15с/запрос).
    LLM_FALLBACK_MAX_RETRIES: int = _env_int_min("LLM_FALLBACK_MAX_RETRIES", 2, 0)
    # Хотфикс-3 (T-2500, ADR-1025-7 D4, ревью M-2): fail-fast — таймаут ОДНОЙ
    # попытки фоллбэка 120 → 60с (`asyncio.timeout` вокруг одного POST; НЕ
    # суммарный бюджет цепочки). Число ретраев (до 3 попыток) не менялось;
    # значение каталогово/ENV-переопределяемо.
    LLM_FALLBACK_TIMEOUT_SECONDS: float = _env_float_min(
        "LLM_FALLBACK_TIMEOUT_SECONDS", 60.0, 1.0)
    # Периодический SQLite WAL-checkpoint(TRUNCATE) — удержание -wal
    # (наблюдался рост до 18 МБ без чекпоинта).
    DB_WAL_CHECKPOINT_ENABLED: bool = _env_bool("DB_WAL_CHECKPOINT_ENABLED", True)
    DB_WAL_CHECKPOINT_HOURS: int = _env_int_min("DB_WAL_CHECKPOINT_HOURS", 6, 1)

    # ── Epic 65: обогащение контекста + реранкинг поиска ──────────
    # Окно последних сообщений чата вокруг цели (NAACL'22: +10 п.т.; SIGIR'26:
    # большой контекст вредит → окно маленькое, блок маркирован НЕ-доказательства).
    FACTCHECK_CONTEXT_MESSAGES: int = _env_int_min("FACTCHECK_CONTEXT_MESSAGES", 6, 0)
    # 10.23 (F2, ADR-1023-2): двунаправленное окно фактчека — N сообщений
    # ДО целевого и N ПОСЛЕ (defaults 6/6). Legacy-ключ выше — только источник
    # одноразовой миграции значения в BEFORE, активный код читает эти два.
    FACTCHECK_CONTEXT_BEFORE: int = _env_int_min("FACTCHECK_CONTEXT_BEFORE", 6, 0)
    FACTCHECK_CONTEXT_AFTER: int = _env_int_min("FACTCHECK_CONTEXT_AFTER", 6, 0)
    # SXR-C2-01 (SMART-EXECUTION-RELIABILITY-01 C2): жёсткий суммарный
    # код-кап FACTCHECK_CONTEXT_TOTAL_CAP=40 удалён — окно задаётся только
    # операторскими before/after; реальное переполнение окна модели режет
    # ёмкостный фид фактчека, а не скрытая константа.
    # CFG-06 W1 (06I.2): широкий адаптивный контекст фактчека 200–500.
    # Решение владельца 25.10.2026: default ON (пустая цель ОБЯЗАНА смотреть
    # окружение; флаг — откат без рестарта). Hot-ключ отката:
    # flags.factcheck_wide_context.
    FACTCHECK_WIDE_CONTEXT_ENABLED: bool = _env_bool(
        "FACTCHECK_WIDE_CONTEXT_ENABLED", True)
    # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§4.2/§6.2, review-fix B3): ЕДИНЫЙ
    # рубильник речевой проекции контекста. Default ON (дефолт = исправленное
    # поведение); OFF — откат к сырому канону (`tg:`/числовой uid). ClassVar +
    # hot-ключ `flags.context_speech_projection` по действующей конвенции
    # kill-switch этого репозитория («Δ каталога = 0 для рубильников»,
    # прецедент SUMMARY_WRITER_SOURCE_INPUT_ENABLED /
    # SUMMARY_L1_SEMANTIC_MAP_ENABLED): значение читается на КАЖДОМ рендере
    # (`services/canonical_context.speech_projection_enabled`), без кэша в шве,
    # поэтому изменение живого ConfigCache действует со следующего payload без
    # рестарта. Ключ НЕ зарегистрирован в `param_catalog` намеренно (рост
    # каталога потребовал бы переиздания инвентаря и ~50 пинов) — админ-
    # тумблера в Mini App нет, `PUT /api/config` его отвергает; откат —
    # значением в `bot_settings` (подхватывается при загрузке/записи кэша)
    # либо env-флагом с рестартом.
    CONTEXT_SPEECH_PROJECTION_ENABLED: ClassVar[bool] = _env_bool(
        "CONTEXT_SPEECH_PROJECTION_ENABLED", True)
    # CFG-06 W2 (06B/06J): suitability gate до платного поиска — гейт
    # отката, default OFF; активен только вместе с широким контекстом.
    # Hot-ключ отката: flags.factcheck_suitability_gate.
    FACTCHECK_SUITABILITY_GATE_ENABLED: bool = _env_bool(
        "FACTCHECK_SUITABILITY_GATE_ENABLED", False)
    # CFG-06 W3 (06H): единый оркестратор run_factcheck. FCT-S6 U3 (28.11.2026,
    # правило проекта 09.11.2026): готовый v2-путь включён заводским
    # значением ON при первом выкладе; существующие пользовательские/PG/hot
    # настройки не сбрасываются (ConfigCache: PG → hot → env → factory).
    # Hot-ключ отката: flags.factcheck_pipeline_v2.
    FACTCHECK_PIPELINE_V2_ENABLED: bool = _env_bool(
        "FACTCHECK_PIPELINE_V2_ENABLED", True)
    SEARCH_CONTEXT_MESSAGES: int = _env_int_min("SEARCH_CONTEXT_MESSAGES", 6, 0)
    # LLM-реранкинг выдачи (Anthropic Contextual Retrieval: rerank до −67% промахов).
    SEARCH_RERANK_ENABLED: bool = _env_bool("SEARCH_RERANK_ENABLED", True)
    # Метрики здоровья памяти в чекап (64.5): data-секция <memory_health> в
    # user-контенте; CHECKUP_SYSTEM_PROMPT (R42-6) НЕ меняется.
    CHECKUP_MEMORY_METRICS_ENABLED: bool = _env_bool("CHECKUP_MEMORY_METRICS_ENABLED", True)
    # Бегущий конспект (64.6): триггер при CHAT_CONTEXT_FILL_RATIO ×
    # SUMMARY_MAX_WINDOW_MESSAGES; хвост CHAT_RUNNING_SUMMARY_TAIL дословно;
    # TTL RUNNING_SUMMARY_TTL_MINUTES (быстрее окна 6ч — не консервирует контекст).
    CHAT_RUNNING_SUMMARY_ENABLED: bool = _env_bool("CHAT_RUNNING_SUMMARY_ENABLED", True)
    CHAT_CONTEXT_FILL_RATIO: float = _env_float("CHAT_CONTEXT_FILL_RATIO", 0.8)
    CHAT_RUNNING_SUMMARY_TAIL: int = _env_int_min("CHAT_RUNNING_SUMMARY_TAIL", 30, 1)
    RUNNING_SUMMARY_TTL_MINUTES: int = _env_int_min("RUNNING_SUMMARY_TTL_MINUTES", 60, 1)
    # Токены tiktoken (64.7): упреждающий тримминг ТОЛЬКО 3 лимитов сборки
    # direct_chat/summary; фактические лимиты — usage из API-ответа. Пустой
    # токенный при заданном chars → АВАРИЙНЫЙ chars-fallback (debug). См.
    # services/token_counter.py (resolve_chat_limit / resolve_context_tokens).
    # F4 (10.19, ADR-1019-4 D3): дефолты — предохранитель (5000/3000) вместо
    # прежних None→1000/500 (обрезка «до 869» из-за code-дефолта 1000).
    # Sentinel контекста: -1 = безлимит (потолок безопасности), 0 = не задано.
    TOKENIZER_ENCODING: str = _env_str("TOKENIZER_ENCODING", "o200k_base")
    TOKEN_SAFETY_MULTIPLIER: float = _env_float_min("TOKEN_SAFETY_MULTIPLIER", 1.15, 1.0)
    CHAT_GLOBAL_CONTEXT_MAX_TOKENS: int | None = _env_int_optional("CHAT_GLOBAL_CONTEXT_MAX_TOKENS", 5000)
    CHAT_THREAD_MAX_TOKENS: int | None = _env_int_optional("CHAT_THREAD_MAX_TOKENS", 3000)
    SUMMARY_MAX_CONTEXT_TOKENS: int | None = _env_int_optional("SUMMARY_MAX_CONTEXT_TOKENS", None)

    # ── Epic 60 Фаза C (Section 65.11, R60-10…R60-19) ─────────
    # Стачка кулдаунов direct_chat (65.3): N кулдаунов подряд → молчание без
    # фразы. false → стачка не считается (ровно старое поведение).
    CHAT_SILENCE_ENABLED: bool = _env_bool("CHAT_SILENCE_ENABLED", True)
    # Кулдаунов подряд до молчания; <1 → дефолт 5 (WARNING).
    CHAT_SILENCE_AFTER_COOLDOWNS: int = _env_int_min("CHAT_SILENCE_AFTER_COOLDOWNS", 5, 1)
    # ── Раунд 10.26 (A7, ADR-1026-20 D6/§48): 3 тумблера секции
    # «Принятие решений» (Модули → Ответы в чате → Принятие решений),
    # категория flags, default ON, per-chat override→global→default.
    # Один параметр — один источник (§50); «десятки коэффициентов» запрещены.
    CHAT_DECISION_IGNORE_TRIVIAL_ENABLED: bool = _env_bool(
        "CHAT_DECISION_IGNORE_TRIVIAL_ENABLED", True)
    CHAT_DECISION_REACTIONS_ENABLED: bool = _env_bool(
        "CHAT_DECISION_REACTIONS_ENABLED", True)
    CHAT_DECISION_IMAGE_REACTIONS_ENABLED: bool = _env_bool(
        "CHAT_DECISION_IMAGE_REACTIONS_ENABLED", True)
    # ── ASAP-3 (round 1028, ADR-1028-2 D8/D10): per-chat-тумблер автономных
    # ответов на reply боту (`flags.chat_autonomous_reply_enabled`, группа
    # «Принятие решений»). Default ON. OFF → reply-to-bot в этом чате всегда
    # текстовый ответ (decision-матрица к нему не применяется). Sанкция
    # каталога: +1 Settings-поле (F8 422 → 423).
    CHAT_AUTONOMOUS_REPLY_ENABLED: bool = _env_bool(
        "CHAT_AUTONOMOUS_REPLY_ENABLED", True)
    # Стилевые якоря (65.4): секция <style_anchors> с последними ответами
    # бота из bot_replies. false → секция не строится.
    CHAT_STYLE_ANCHORS_ENABLED: bool = _env_bool("CHAT_STYLE_ANCHORS_ENABLED", True)
    # Сколько последних ответов; <1 → дефолт 3 (WARNING).
    CHAT_STYLE_ANCHORS_COUNT: int = _env_int_min("CHAT_STYLE_ANCHORS_COUNT", 3, 1)
    # Обрезка одного якоря, символов; <1 → дефолт 400 (WARNING).
    CHAT_STYLE_ANCHOR_MAX_CHARS: int = _env_int_min("CHAT_STYLE_ANCHOR_MAX_CHARS", 400, 1)
    # Настроение собеседника (65.9): эвристика по словам → user-блок <mood>
    # ПОСЛЕ <Target_User>. Системный промпт R50-4 НЕ меняется. Списки слов —
    # comma-separated env (правило п.49).
    CHAT_MOOD_ENABLED: bool = _env_bool("CHAT_MOOD_ENABLED", True)
    CHAT_MOOD_NEGATIVE_WORDS: str = _env_str(
        "CHAT_MOOD_NEGATIVE_WORDS",
        "бля,нахуй,заебал,сука,бесит,пидор,гандон,тупой",
    )
    CHAT_MOOD_POSITIVE_WORDS: str = _env_str(
        "CHAT_MOOD_POSITIVE_WORDS",
        "спс,спасибо,класс,топ,кайф,красава,супер",
    )
    # Стриминг саммари (65.6): placeholder «…» → edit-чанки с троттлингом.
    # false — ровно старая отправка (тест-режим, D238). Темп: приват/группа.
    SUMMARY_STREAMING_ENABLED: bool = _env_bool("SUMMARY_STREAMING_ENABLED", False)
    SUMMARY_STREAM_EDIT_INTERVAL_PRIVATE: float = _env_float_min(
        "SUMMARY_STREAM_EDIT_INTERVAL_PRIVATE", 1.0, 0.0)
    SUMMARY_STREAM_EDIT_INTERVAL_GROUP: float = _env_float_min(
        "SUMMARY_STREAM_EDIT_INTERVAL_GROUP", 3.0, 0.0)
    # Индикатор «печатает…» (65.7): ChatActionSender.typing вокруг LLM-точек,
    # без искусственной паузы; гаснет сам (≤5с / при отправке сообщения).
    TYPING_INDICATOR_ENABLED: bool = _env_bool("TYPING_INDICATOR_ENABLED", True)
    TYPING_INTERVAL_SECONDS: float = _env_float("TYPING_INTERVAL_SECONDS", 5.0)
    # Temperature-пресеты (65.8): точный/сбалансированный/болтливый →
    # precise/balanced/chatty. Передаётся только direct_chat (другие
    # пайплайны — дефолт провайдера, ключ в payload НЕ добавляется).
    CHAT_TEMPERATURE_PRECISE: float = _env_float("CHAT_TEMPERATURE_PRECISE", 0.0)
    CHAT_TEMPERATURE_BALANCED: float = _env_float("CHAT_TEMPERATURE_BALANCED", 0.7)
    CHAT_TEMPERATURE_CHATTY: float = _env_float("CHAT_TEMPERATURE_CHATTY", 1.0)
    CHAT_TEMPERATURE_PRESET_DEFAULT: str = _env_str("CHAT_TEMPERATURE_PRESET_DEFAULT", "balanced")

    # ── Epic 60 Фаза D (Section 66.13, R60-20…R60-31) ─────────
    # Веса значимости (66.1): стартовый вес по origin (chat_history — 0.5
    # фиксированный канон); подтверждение — GRAPH_DEDUP_WEIGHT_BONUS (64.1);
    # вес влияет на TTL: expires_at = now + TTL × (0.5 + weight).
    GRAPH_FACT_WEIGHT_DIRECT: float = _env_float("GRAPH_FACT_WEIGHT_DIRECT", 0.7)
    GRAPH_FACT_WEIGHT_ARCHIVE: float = _env_float("GRAPH_FACT_WEIGHT_ARCHIVE", 0.4)
    # ── Раунд 10.14 (F1 anti-echo-self-reply, ADR-1014-2 D3/D8) ──
    # Вес собственных высказываний бота — занижен против пользовательских
    # 0.7 (бот всегда может «передумать»). Флаг механики самоосознания —
    # ON по умолчанию для всех чатов (прямое требование владельца, UPD п.2).
    GRAPH_FACT_WEIGHT_BOT: float = _env_float("GRAPH_FACT_WEIGHT_BOT", 0.2)
    BOT_SELF_AWARENESS_ENABLED: bool = _env_bool("BOT_SELF_AWARENESS_ENABLED", True)
    # Cap длины сути self-факта: код-константа (без каталога, spec §5).
    SELF_ESSENCE_MAX_CHARS: ClassVar[int] = 300
    # ── Раунд 10.14 (F2 persona-storage-core, ADR-1014-1) ──
    # Личность бота (PG personas/persona_traits) — ON по умолчанию (UPD п.2).
    # PERSONA_TRAITS_MAX/PERSONA_TRAIT_MAX_CHARS — код-константы (ClassVar,
    # инфраструктура; в каталог не входят — осознанное исключение F5, spec §2.4).
    PERSONA_ENABLED: bool = _env_bool("PERSONA_ENABLED", True)
    PERSONA_TRAITS_MAX: ClassVar[int] = _env_int("PERSONA_TRAITS_MAX", 50)
    PERSONA_TRAIT_MAX_CHARS: ClassVar[int] = _env_int(
        "PERSONA_TRAIT_MAX_CHARS", 200)
    # Слияние повторяющихся эпизодов (66.2): фоновая задача раз в N дней;
    # пачка кластеров за прогон; потолок фактов в кластере. False = джоб молчит.
    GRAPH_EPISODE_MERGE_ENABLED: bool = _env_bool("GRAPH_EPISODE_MERGE_ENABLED", True)
    GRAPH_EPISODE_MERGE_INTERVAL_DAYS: int = _env_int_min(
        "GRAPH_EPISODE_MERGE_INTERVAL_DAYS", 7, 1)
    GRAPH_EPISODE_MERGE_BATCH: int = _env_int_min("GRAPH_EPISODE_MERGE_BATCH", 20, 1)
    GRAPH_EPISODE_MERGE_MAX_FACTS_PER_CLUSTER: int = _env_int_min(
        "GRAPH_EPISODE_MERGE_MAX_FACTS_PER_CLUSTER", 5, 2)
    # Time-decay (66.3): w_eff = weight × 0.5^(Δдней/half_life) от
    # last_confirmed_at; ТОЛЬКО множитель ранга при чтении (не удаление);
    # floor — факт не выпадает из ранга полностью.
    GRAPH_TIME_DECAY_ENABLED: bool = _env_bool("GRAPH_TIME_DECAY_ENABLED", True)
    GRAPH_TIME_DECAY_HALF_LIFE_DAYS: float = _env_float_min(
        "GRAPH_TIME_DECAY_HALF_LIFE_DAYS", 60.0, 1.0)
    GRAPH_TIME_DECAY_FLOOR: float = _env_float_min("GRAPH_TIME_DECAY_FLOOR", 0.1, 0.0)
    # ── VMQ-MEM-TIME (§1/§3/§4, уточнение владельца 10.11.2026) ─────────────
    # Полураспад/пол выше — ТОЛЬКО оперативная политика («что действует
    # сейчас»). Для исторического и автоматического чтения возраст не
    # множитель значимости: остаётся ограниченный tie-break свежести
    # (≤ GRAPH_HIST_FRESH_TIEBREAK — 5 %, чего мало, чтобы перевесить
    # разницу смысловой значимости ≥10 %). HORIZON — горизонт, за которым
    # tie-break насыщается; SIGNIFICANCE (H) возраст вообще не содержит.
    GRAPH_HIST_FRESH_TIEBREAK: float = _env_float_min(
        "GRAPH_HIST_FRESH_TIEBREAK", 0.05, 0.0)
    GRAPH_HIST_HORIZON_DAYS: int = _env_int_min(
        "GRAPH_HIST_HORIZON_DAYS", 1825, 1)
    # Адаптивный подбор доказательств (§4): исторический кандидат получает
    # слот в `historical` только при H ≥ floor × max(H по действующим), в
    # `auto` — только если он не слабее вытесняемого. max_share — техническая
    # страховка от вытеснения актуального состояния, НЕ квота свежести.
    GRAPH_HIST_REL_FLOOR: float = _env_float("GRAPH_HIST_REL_FLOOR", 0.75)
    GRAPH_HIST_MAX_SHARE: float = _env_float("GRAPH_HIST_MAX_SHARE", 0.5)
    # Оверфетч пула для исторического/автоматического чтения (архивные факты
    # участвуют наравне; квота 50 остаётся оперативным набором и НЕ растёт).
    GRAPH_MMR_FETCH_K_HISTORICAL: int = _env_int_min(
        "GRAPH_MMR_FETCH_K_HISTORICAL", 30, 1)
    # Квота памяти на человека (66.4): лимит прямых фактов (target_user NOT
    # NULL); сверх квоты вытесняется самый лёгкий и старый (weight/(age+1)).
    # 0 = лимит выключен. False = квота не считается.
    GRAPH_USER_QUOTA_ENABLED: bool = _env_bool("GRAPH_USER_QUOTA_ENABLED", True)
    GRAPH_FACTS_PER_USER_QUOTA: int = _env_int_min("GRAPH_FACTS_PER_USER_QUOTA", 50, 0)
    # TTL+LRU touch (66.5): RAG-hit факта продлевает expires_at на N дней,
    # cap — created_at + 2 × базовый TTL (вечное протухание невозможно).
    GRAPH_FACT_TOUCH_ENABLED: bool = _env_bool("GRAPH_FACT_TOUCH_ENABLED", True)
    GRAPH_FACT_TOUCH_EXTEND_DAYS: int = _env_int_min("GRAPH_FACT_TOUCH_EXTEND_DAYS", 7, 1)
    # Сжатие векторов (66.6): int8-колонка для грубого KNN + float-канон с
    # реранком (двухпроходный поиск); backfill = rebuild из кэша эмбеддингов.
    # False → float-only схема (ровно старое поведение).
    VEC_INT8_ENABLED: bool = _env_bool("VEC_INT8_ENABLED", True)
    # MMR-разнообразие (66.8): кандидаты GRAPH_MMR_FETCH_K → greedy MMR
    # λ=GRAPH_MMR_LAMBDA → GRAPH_RAG_FACTS_LIMIT. Только vec-путь; FTS — rank.
    GRAPH_MMR_ENABLED: bool = _env_bool("GRAPH_MMR_ENABLED", True)
    GRAPH_MMR_LAMBDA: float = _env_float("GRAPH_MMR_LAMBDA", 0.6)
    GRAPH_MMR_FETCH_K: int = _env_int_min("GRAPH_MMR_FETCH_K", 20, 1)
    # Периодический пересмотр (66.11): склейка дублей, выброс истёкших/
    # unconfirmed, усечение лога сжатий. False = джоб молчит.
    GRAPH_REVIEW_ENABLED: bool = _env_bool("GRAPH_REVIEW_ENABLED", True)
    GRAPH_REVIEW_INTERVAL_DAYS: int = _env_int_min("GRAPH_REVIEW_INTERVAL_DAYS", 3, 1)
    GRAPH_COMPRESSION_LOG_RETENTION_DAYS: int = _env_int_min(
        "GRAPH_COMPRESSION_LOG_RETENTION_DAYS", 90, 1)
    # Бюджеты контекста direct_chat (66.12): доли от CHAT_CONTEXT_BUDGET_TOKENS
    # (system ~5% не управляется; ответ/запас — рекомендации). False → старые
    # MAX_CHARS/токен-потолки секций (64.7).
    # F4 (10.19, ADR-1019-4 D3): 4000 → 16000 — общий бюджет должен быть НЕ
    # меньше суммы per-block потолков (Global 5000 + Thread 3000 + fixed), иначе
    # блоки режутся дважды (global-доля 0.30×16000=4800 ≥ 4347). Sentinel: -1 =
    # безлимит → агрегатное усечение _apply_context_budget не применяется.
    CHAT_CONTEXT_BUDGETS_ENABLED: bool = _env_bool("CHAT_CONTEXT_BUDGETS_ENABLED", True)
    # F21 (10.24, ADR-1024-22 D2): master-рубильник бюджетов (каталоговый
    # `flags.budgets_enabled`, default ON). OFF = enforcement (direct/фон/
    # усечение контекста) прекращается, учёт статистики ведётся.
    BUDGETS_ENABLED: bool = _env_bool("BUDGETS_ENABLED", True)
    CHAT_CONTEXT_BUDGET_TOKENS: int = _env_int_min("CHAT_CONTEXT_BUDGET_TOKENS", 16000, 100)
    CHAT_BUDGET_MAP_RATIO: float = _env_float("CHAT_BUDGET_MAP_RATIO", 0.05)
    CHAT_BUDGET_GLOBAL_RATIO: float = _env_float("CHAT_BUDGET_GLOBAL_RATIO", 0.30)
    CHAT_BUDGET_THREAD_RATIO: float = _env_float("CHAT_BUDGET_THREAD_RATIO", 0.20)
    CHAT_BUDGET_RAG_RATIO: float = _env_float("CHAT_BUDGET_RAG_RATIO", 0.15)
    CHAT_BUDGET_TARGET_RATIO: float = _env_float("CHAT_BUDGET_TARGET_RATIO", 0.05)
    CHAT_BUDGET_ANCHORS_RATIO: float = _env_float("CHAT_BUDGET_ANCHORS_RATIO", 0.05)
    CHAT_BUDGET_RESPONSE_RATIO: float = _env_float("CHAT_BUDGET_RESPONSE_RATIO", 0.20)
    CHAT_BUDGET_RESERVE_RATIO: float = _env_float("CHAT_BUDGET_RESERVE_RATIO", 0.10)

    # ── Раунд 8 (Context-Layer X-Features, spec §3.G2, T-793…T-810) ──
    # Карта участников по активности (C2): период агрегата и cap карты.
    CHAT_MAP_PARTICIPANTS_HOURS: int = _env_int("CHAT_MAP_PARTICIPANTS_HOURS", 24)
    CHAT_MAP_PARTICIPANTS_CAP: int = _env_int("CHAT_MAP_PARTICIPANTS_CAP", 150)
    # Ходы в <Conversation_Branch> (D4, без LLM).
    CHAT_BRANCH_CONTEXT_HOPS: int = _env_int("CHAT_BRANCH_CONTEXT_HOPS", 3)
    # Кап <Current_Question> по символам (D1, защита от спама).
    CHAT_CURRENT_QUESTION_MAX_CHARS: int = _env_int("CHAT_CURRENT_QUESTION_MAX_CHARS", 800)
    # Доля бюджета <Conversation_Branch> (B2).
    CHAT_BUDGET_BRANCH_RATIO: float = _env_float("CHAT_BUDGET_BRANCH_RATIO", 0.03)
    # Importance-удержание verbatim (E1): строки с маркерами важности
    # (имя из карты / «бот» / кавычки / число / «?» / ≥3 слов) при урезании
    # Global_Context не режутся первыми. false → ровно старое поведение.
    CHAT_IMPORTANCE_KEEP_ENABLED: bool = _env_bool("CHAT_IMPORTANCE_KEEP_ENABLED", True)
    # Уровни конспекта (E2, T-804): порог raw_count prev-L1 для сжатия L1→L2
    # (progressive summarization) и кап инжекта L2 в Global_Context, символов.
    CHAT_LEVEL2_MIN_RAW_COUNT: int = _env_int("CHAT_LEVEL2_MIN_RAW_COUNT", 250)
    CHAT_LEVEL2_MAX_CHARS: int = _env_int("CHAT_LEVEL2_MAX_CHARS", 1500)
    # Дедуп RAG ↔ Global_Context (F2, T-808): доля токенов факта, найденных в
    # одной строке фона/конспекта, при которой факт считается дублем.
    CHAT_RAG_DEDUP_OVERLAP_RATIO: float = _env_float("CHAT_RAG_DEDUP_OVERLAP_RATIO", 0.8)
    # Purge-гейты (E3, T-805): TTL-purge не удаляет факт, если его вес ≥
    # порога ИЛИ последнее подтверждение (last_confirmed_at) свежее N дней;
    # expires_at NULL (вечные) не удаляются и так.
    GRAPH_PURGE_PROTECT_WEIGHT: float = _env_float("GRAPH_PURGE_PROTECT_WEIGHT", 0.8)
    GRAPH_PURGE_PROTECT_DAYS: int = _env_int("GRAPH_PURGE_PROTECT_DAYS", 3)
    # LLM-реранк top-k RAG в direct (F4, T-810): default ON — это то условие,
    # в котором измерялся приём памяти (15 вопросов) и защита периодического
    # добора (VMQ-MEM-TIME: протектор живёт ВНУТРИ ветки флага). Флаг off →
    # 0 лишних LLM-вызовов, но фильтр релевантности и протектор добора спят.
    CHAT_RAG_RERANK_ENABLED: bool = _env_bool("CHAT_RAG_RERANK_ENABLED", True)

    # ── Epic 60 Фаза E (Section 67.4) → EVOL-031 ──────────────────
    # EVOL-031 (30.10.2026): replay-ветка direct_dedup удалена вместе с
    # кешем готовых ответов (slug direct_dedup). CHAT_DEDUP_ENABLED и
    # CHAT_DEDUP_TTL_SECONDS больше НЕ читаются кодом: включить replay
    # через эти ключи невозможно. Поля оставлены аддитивно (совместимость
    # старых .env; никакого эффекта). Дедуп Telegram-update (идентичность
    # (chat, tg, revision), MCA-22) — отдельный механизм, не зависит от
    # этих ключей. Троттлинг — первый барьер (D237), не затронут.
    CHAT_DEDUP_ENABLED: bool = _env_bool("CHAT_DEDUP_ENABLED", True)
    CHAT_DEDUP_TTL_SECONDS: int = _env_int_min("CHAT_DEDUP_TTL_SECONDS", 300, 1)

    # ── Epic 66: Cobalt Downloader (Section 70) ──
    # Рубильник фичи «скачай <url>». False = ровно v2.45.0 (облачная сессия,
    # роутер не зарегистрирован). Прод: false, пока Docker не поднят (T-523).
    DOWNLOAD_ENABLED: bool = _env_bool("DOWNLOAD_ENABLED", False)
    # Кулдаун per-(chat,user), time-format s/m/h/d (D264; дефолт 5m с
    # v2.47.2 — Section 75/D278).
    DOWNLOAD_COOLDOWN: float = _env_duration("DOWNLOAD_COOLDOWN", "5m")
    # Self-hosted cobalt (docker-compose, Section 70.2).
    COBALT_API_URL: str = _env_str("COBALT_API_URL", "http://localhost:9000/")
    # Локальный telegram-bot-api (docker-compose). Только при DOWNLOAD_ENABLED=True.
    LOCAL_BOT_API_URL: str = _env_str("LOCAL_BOT_API_URL", "http://localhost:8081")
    # Epic 78 (T-578/D291): хост-путь data-dir локального telegram-bot-api
    # (compose volume ./docker/telegram-bot-api:/var/lib/telegram-bot-api).
    TELEGRAM_API_FILES_DIR: str = _env_str(
        "TELEGRAM_API_FILES_DIR", "docker/telegram-bot-api")
    # Папка скачанных файлов на хосте (чистится автоматически после отправки).
    DOWNLOAD_DIR: str = _env_str("DOWNLOAD_DIR", "media/downloads")
    # Epic 77 (T-574): true = YouTube качаем локальным yt-dlp (+PO Token
    # провайдер :4416); false = возврат на cobalt для всего.
    YTDLP_FOR_YOUTUBE: bool = _env_bool("YTDLP_FOR_YOUTUBE", True)

    # ── Epic 67: VoiceTranscriber (Section 71) ──
    # Рубильник транскрипции voice/video_note. False = роутер не регистрируется.
    ENABLE_VOICE_TRANSCRIPTION: bool = _env_bool("ENABLE_VOICE_TRANSCRIPTION", True)
    # Лимит длительности, сек; больше → TOO_LONG-фраза без скачивания файла.
    VOICE_MAX_DURATION_SECONDS: int = _env_int("VOICE_MAX_DURATION_SECONDS", 600)

    # ── Расшифровка нативных TG-видео (04.09.2026, Часть 1) ──
    # Мягкие дефолты; перед деплоем Builder сверяет фактические лимиты
    # Groq whisper upload / OpenRouter input_audio (см. Открытые вопросы).
    VIDEO_TRANSCRIBE_MAX_SIZE_MB: int = _env_int("VIDEO_TRANSCRIBE_MAX_SIZE_MB", 50)
    VIDEO_TRANSCRIBE_MAX_DURATION_SECONDS: int = _env_int(
        "VIDEO_TRANSCRIBE_MAX_DURATION_SECONDS", 600)
    # Каскад Groq → OpenRouter. Секреты ТОЛЬКО в прод .env (R17): значение не
    # логируется; пустой ключ = стратегия пропускается контроллером.
    GROQ_API_KEY: str = _env_str("GROQ_API_KEY", "")
    GROQ_TIMEOUT: float = _env_float("GROQ_TIMEOUT", 10.0)
    # Epic 79.5 (D295): rate limiting для Groq Free Tier (30 RPM = 1 req/2s,
    # whisper 20 RPM). MAX_CONCURRENCY очередь через asyncio.Semaphore;
    # MIN_INTERVAL минимальный интервал между запросами к Groq (сек);
    # MAX_RETRIES попыток с экспоненциальным backoff (2s→4s→8s) + honor
    # Retry-After header для 429.
    GROQ_MAX_CONCURRENCY: int = _env_int("GROQ_MAX_CONCURRENCY", 1)
    GROQ_MIN_INTERVAL: float = _env_float("GROQ_MIN_INTERVAL", 2.0)
    GROQ_MAX_RETRIES: int = _env_int("GROQ_MAX_RETRIES", 3)
    OPENROUTER_API_KEY: str = _env_str("OPENROUTER_API_KEY", "")
    OPENROUTER_TIMEOUT: float = _env_float("OPENROUTER_TIMEOUT", 15.0)

    # ── Видео-выжимка (каскад OpenRouter video_url, эпик 04.09.2026) ──
    # Модели, которые «смотрят» сам ролик: L1 первичная, L2 запасная,
    # затем — старый путь субтитров (L3). Раунд 4 (T-710): дефолты по живому
    # каталогу OR (04.09.2026) — nemotron единственная free с audio+video;
    # minimax-m3 видит кадры (контекст 1M); gemma-4-31b AI Studio не берёт
    # прямые .mp4 — остаётся доступной как hot-значение (код/роуты не удалены).
    VIDEO_PRIMARY_MODEL: str = _env_str("VIDEO_PRIMARY_MODEL", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free")
    VIDEO_FALLBACK_MODEL: str = _env_str("VIDEO_FALLBACK_MODEL", "minimax/minimax-m3:free")
    # Таймаут ОДНОГО мультимодального запроса видео (скачивание ролика +
    # инференс free-моделью заметно дольше обычного чата; прецедент
    # LLM_FALLBACK_TIMEOUT_SECONDS).
    VIDEO_TIMEOUT_SECONDS: float = _env_float_min("VIDEO_TIMEOUT_SECONDS", 120.0, 5.0)

    # ── Публикация временных медиа для мультимодалки (раунд 3, T-687) ──
    # Секрет подписи /media-URL. ПУСТО = публикация ОТКЛЮЧЕНА (fallback на STT).
    # Отдельный env (R17): НЕ деривим от API_TOKEN/LLM-ключей.
    MEDIA_SHARE_SECRET: str = os.getenv("MEDIA_SHARE_SECRET", "")
    MEDIA_SHARE_DIR: str = os.getenv("MEDIA_SHARE_DIR", "media/share")
    # TTL опубликованного файла, сек; <60 → дефолт 900 (WARNING).
    MEDIA_SHARE_TTL_SECONDS: int = _env_int_min("MEDIA_SHARE_TTL_SECONDS", 900, 60)
    # Внешний базовый URL для сборки абсолютного video_url (отдаёт Caddy → FastAPI).
    MEDIA_PUBLIC_BASE_URL: str = _env_str("MEDIA_PUBLIC_BASE_URL",
                                           "https://admin-bot.duckdns.org")
    # Потолок публикации: файл больше → не публикуем (WARNING; fallback STT/фраза).
    MEDIA_SHARE_MAX_MB: int = _env_int("MEDIA_SHARE_MAX_MB", 200)

    # ── Видео-выжимка и STT (раунд 3, T-689/T-691/T-692) ──
    # Таймаут ОДНОЙ STT-стратегии для видео-файлов (перекрывает groq/openrouter
    # таймауты на вызов; голосовые НЕ трогают).
    VIDEO_STT_TIMEOUT_SECONDS: float = _env_float_min("VIDEO_STT_TIMEOUT_SECONDS", 120.0, 5.0)
    # Мин. длина транскрипта для «честной выжимки» (иначе фраза «нет речи»).
    VIDEO_SUMMARY_MIN_CHARS: int = _env_int_min("VIDEO_SUMMARY_MIN_CHARS", 100, 1)
    # ── EVOL §4: единое видео-намерение (services/video_intent.py) ──
    # Общая конфигурация ожидания/окна соседства (НЕ скрытые константы):
    # hot.get("limits.video_intent_*", settings.VIDEO_INTENT_*) на каждом вызове.
    # TTL ожидания медиа после запроса («сделай выжимку» → пересланный ролик).
    VIDEO_INTENT_PENDING_TTL_SECONDS: float = _env_float_min(
        "VIDEO_INTENT_PENDING_TTL_SECONDS", 90.0, 5.0)
    # Сколько последних сообщений чата держим как окно соседства.
    VIDEO_INTENT_WINDOW_MESSAGES: int = _env_int_min(
        "VIDEO_INTENT_WINDOW_MESSAGES", 12, 1)
    # Максимальный возраст соседнего медиа в окне (сек).
    VIDEO_INTENT_WINDOW_MAX_AGE_SECONDS: float = _env_float_min(
        "VIDEO_INTENT_WINDOW_MAX_AGE_SECONDS", 900.0, 10.0)
    # Размерные гейты STT-провайдеров (Builder сверяет с фактическими лимитами
    # ДО деплоя): Groq upload ~25МБ; OpenRouter input_audio base64 — консервативно 20МБ.
    STT_GROQ_MAX_UPLOAD_MB: int = _env_int("STT_GROQ_MAX_UPLOAD_MB", 25)
    STT_OPENROUTER_MAX_UPLOAD_MB: int = _env_int("STT_OPENROUTER_MAX_UPLOAD_MB", 20)
    # ── Хотфикс-3 (round10.25, ADR-1025-7 D3): env-only ClassVar kill-switch
    # сжатия/извлечения аудио перед STT. default ON, Δ каталога = 0 (в
    # param_catalog НЕ входит). ON → файл > лимитов провайдеров сжимается
    # (ffmpeg ogg/opus mono 16 kHz) до гейта, при необходимости — чанкинг;
    # OFF → прежний размерный гейт байт-в-байт.
    STT_AUDIO_COMPRESS_ENABLED: ClassVar[bool] = _env_bool(
        "STT_AUDIO_COMPRESS_ENABLED", True)

    # ── Раунд 7 (chat-lore-management-v2, T-776): авто-лор чатов ──────────
    # Парные поля Settings для REGISTRY-записей limits.lore_*/flags.lore_*
    # (spec §3.11): дефолты сидятся в bot_settings при pg.init(); env-чтение
    # дефолтами не ломает (.env.example НЕ меняем — I1, новых env нет).
    # Воркер планирует тик-цикл; hot.get(key, settings.<FIELD>) везде.
    LORE_WORKER_ENABLED: bool = _env_bool("LORE_WORKER_ENABLED", True)
    LORE_AUTO_ENABLED: bool = _env_bool("LORE_AUTO_ENABLED", True)
    LORE_INJECT_ENABLED: bool = _env_bool("LORE_INJECT_ENABLED", True)
    LORE_MIN_MESSAGES: int = _env_int("LORE_MIN_MESSAGES", 15)
    LORE_MIN_MESSAGE_CHARS: int = _env_int("LORE_MIN_MESSAGE_CHARS", 20)
    LORE_WINDOW_MAX_MESSAGES: int = _env_int("LORE_WINDOW_MAX_MESSAGES", 300)
    LORE_WINDOW_MAX_CHARS: int = _env_int("LORE_WINDOW_MAX_CHARS", 20000)
    LORE_MAX_WORDS: int = _env_int("LORE_MAX_WORDS", 150)
    LORE_INJECT_MAX_CHARS: int = _env_int("LORE_INJECT_MAX_CHARS", 3000)
    LORE_TICK_MINUTES: int = _env_int("LORE_TICK_MINUTES", 30)
    LORE_GENERATE_COOLDOWN: int = _env_int("LORE_GENERATE_COOLDOWN", 60)

    # ── F8 (cognition-irony-dossier-round1013, spec §8): иронический фильтр ──
    # Глобальный рубильник классификации досье (мемы vs реальные факты) и
    # двухблочного рендера досье. Дефолт FALSE: при OFF поведение 10.12
    # байт-в-байт (spec §9). Парное поле Settings для REGISTRY-записи
    # flags.irony_filter_enabled (группа flags_relations).
    IRONY_FILTER_ENABLED: bool = _env_bool("IRONY_FILTER_ENABLED", False)

    # ── Раунд 9 (AGI Memory, spec §3.6.4/Q12, T-816/T-817): отношения ─────
    # Парные поля Settings для REGISTRY-записей limits.relations_*/flags
    # (группа limits_relations/flags_relations): дефолты сидятся в
    # bot_settings при pg.init(); env-чтение дефолтами не ломает.
    # relations_tone_enabled — ГЛОБАЛЬНЫЙ рубильник тона по стадиям
    # (default FALSE, Q12); per-chat тумблер — колонка PG relations_enabled.
    RELATIONS_TONE_ENABLED: bool = _env_bool("RELATIONS_TONE_ENABLED", False)
    RELATIONS_ACQUAINTANCE_MIN_MSG: int = _env_int(
        "RELATIONS_ACQUAINTANCE_MIN_MSG", 10)
    RELATIONS_ACQUAINTANCE_MIN_DAYS: int = _env_int(
        "RELATIONS_ACQUAINTANCE_MIN_DAYS", 7)
    RELATIONS_REGULAR_MIN_MSG: int = _env_int("RELATIONS_REGULAR_MIN_MSG", 200)
    RELATIONS_REGULAR_MIN_DAYS: int = _env_int(
        "RELATIONS_REGULAR_MIN_DAYS", 90)
    RELATIONS_VETERAN_MIN_MSG: int = _env_int(
        "RELATIONS_VETERAN_MIN_MSG", 1000)
    RELATIONS_VETERAN_MIN_DAYS: int = _env_int(
        "RELATIONS_VETERAN_MIN_DAYS", 365)
    RELATIONS_HOLD_ABSENT_DAYS: int = _env_int("RELATIONS_HOLD_ABSENT_DAYS", 60)
    RELATIONS_STAGE_CHANGE_MIN_DAYS: int = _env_int(
        "RELATIONS_STAGE_CHANGE_MIN_DAYS", 30)
    RELATIONS_DOWNGRADE_MSG_30D: int = _env_int(
        "RELATIONS_DOWNGRADE_MSG_30D", 10)
    RELATIONS_DECAY_HALF_LIFE_DAYS: int = _env_int(
        "RELATIONS_DECAY_HALF_LIFE_DAYS", 14)
    RELATIONS_RECALC_TTL_MINUTES: int = _env_int(
        "RELATIONS_RECALC_TTL_MINUTES", 5)
    RELATIONS_SCAN_MAX_ROWS: int = _env_int("RELATIONS_SCAN_MAX_ROWS", 50000)
    RELATIONS_INJECT_MAX_CHARS: int = _env_int(
        "RELATIONS_INJECT_MAX_CHARS", 600)
    RELATIONS_API_MAX_USERS: int = _env_int("RELATIONS_API_MAX_USERS", 150)

    # ── Раунд 9 (AGI Memory, spec §3.6.4/Q11, фикс-раунд): dig_into_lore ────
    # Парные Settings-поля REGISTRY-записей flags.dig_*/limits.dig_*
    # (группы flags_memory/limits_memory — вкладка «Память и RAG»): дефолты
    # сидятся в bot_settings при pg.init(); env-чтение дефолтами не ломает
    # (.env.example НЕ меняем — I1, новых env нет; прецедент LORE_*/RELATIONS_*).
    # DIG_ENABLED — тул доступен модели (default true, Q12/D-11: раунды
    # тратит только по вызову); лимиты — потолки выдачи
    # (сниппеты/факты/символы), глубина граф-обхода имён, окно «N лет назад».
    DIG_ENABLED: bool = _env_bool("DIG_ENABLED", True)
    # DIG_PRE_GATE_ENABLED: поле СОХРАНЕНО ради совместимости конфигурации
    # (env/PG-строка flags.dig_pre_gate_enabled не удаляется, миграции нет),
    # но НЕ читается: лексический пре-гейт исторического поиска снят
    # (P1 semantic-routing 2026-11-10, owner corrective §6/§7 — упоминание
    # прошлого само по себе не запускает поиск; решает модель через
    # инструмент dig_into_lore).
    DIG_PRE_GATE_ENABLED: bool = _env_bool("DIG_PRE_GATE_ENABLED", False)
    # Раунд 10.20 (БЛОК 1/О3, ADR-1020-4 п.5): `flags.lore_compiler_enabled` —
    # простой тумблер ВКЛ/ВЫКЛ 8-го инструмента compile_lore_story. ДЕФОЛТ ON
    # (О3 FINAL), поэтапная раскатка отменена. Откат — тумблер OFF без
    # редеплоя (тул недоступен, остальные 7 работают).
    LORE_COMPILER_ENABLED: bool = _env_bool("LORE_COMPILER_ENABLED", True)
    DIG_MAX_SNIPPETS: int = _env_int("DIG_MAX_SNIPPETS", 8)
    DIG_MAX_FACTS: int = _env_int("DIG_MAX_FACTS", 3)
    DIG_MAX_SYMBOLS: int = _env_int("DIG_MAX_SYMBOLS", 3500)
    DIG_GRAPH_HOP_DEPTH: int = _env_int("DIG_GRAPH_HOP_DEPTH", 2)
    DIG_YEAR_BACK_WINDOW_DAYS: int = _env_int(
        "DIG_YEAR_BACK_WINDOW_DAYS", 2)

    # ── Раунд 10.23 (F5, ADR-1023-5 §D1/D3/D5): генерация изображений ───────
    # Каталоговые поля (models_images/keys_images/flags_module_images).
    # IMAGE_BASE_URL/IMAGE_MODEL/IMAGE_GET_MODE — провайдер по умолчанию
    # (Pollinations, flux, POST-режим); IMAGE_API_KEY — секрет (default пуст,
    # НИКОГДА не коммитится: .env `IMAGE_API_KEY` или PG-настройка из UI);
    # IMAGE_GENERATION_MODULE_ENABLED — каталоговый тумблер модуля (default ON).
    # Сид-миграция `migrate_image_provider_defaults` пишет только URL/модель/
    # GET-флаг, ключ не трогает.
    IMAGE_BASE_URL: str = _env_str(
        "IMAGE_BASE_URL", "https://gen.pollinations.ai/v1")
    IMAGE_MODEL: str = _env_str("IMAGE_MODEL", "flux")
    IMAGE_GET_MODE: bool = _env_bool("IMAGE_GET_MODE", False)
    IMAGE_API_KEY: str = os.getenv("IMAGE_API_KEY", "")
    IMAGE_GENERATION_MODULE_ENABLED: bool = _env_bool(
        "IMAGE_GENERATION_MODULE_ENABLED", True)
    # Раунд 10.26 (A5, ADR-1026-17 D4): каталожное поле дневного лимита
    # изображений `limits.image_daily_limit` (группа limits_images, вкладка
    # mod_images) — «глобальный лимит по умолчанию» с per-chat override через
    # существующее наследование (ADR-1018-7 D1). Дефолт 60 ==
    # `WORKER_DAILY_IMAGE_CALLS_PER_CHAT`; sentinel `0`=запрет/<0`=безлимит/
    # `>0`=cap (ADR-1019-8 D2). Shared-квота `WORKER_DAILY_IMAGE_CALLS_GLOBAL`
    # остаётся env-only — НЕ смешивается с этим «дефолтом» (§30).
    IMAGE_DAILY_LIMIT: int = _env_int("IMAGE_DAILY_LIMIT", 60)
    # ── CFG-02B (§02B.1/§02B.2/§02B.3, ADR-1031-1): частотный лимит
    # генераций изображений (burst + пауза) — 4 каталожных поля группы
    # `limits_images` (вкладка mod_images), per-chat через существующее
    # наследование. Заводской `IMAGE_FREQ_LIMIT_ENABLED=False` (§02B.1):
    # при OFF ограничение не запрещает и не замедляет генерации, суточная
    # квота действует независимо; сохранённые burst/пауза/режим применяются
    # ТОЛЬКО при ON. Режим счёта (§02B.3): `per_user` (индивидуальный счётчик
    # `(chat_id, user_id)`, заводской выбор) | `per_chat` (один запас на чат).
    IMAGE_FREQ_LIMIT_ENABLED: bool = _env_bool(
        "IMAGE_FREQ_LIMIT_ENABLED", False)
    IMAGE_FREQ_LIMIT_BURST: int = _env_int_min(
        "IMAGE_FREQ_LIMIT_BURST", 3, 1)
    IMAGE_FREQ_LIMIT_COOLDOWN_SECONDS: float = _env_float_min(
        "IMAGE_FREQ_LIMIT_COOLDOWN_SECONDS", 300.0, 0.0)
    IMAGE_FREQ_LIMIT_MODE: str = _env_str(
        "IMAGE_FREQ_LIMIT_MODE", "per_user")

    # ── Раунд 10.43 (MCA-19, ADR-1028-19 D5/D13): «Распознавание
    # изображений» — 9 каталоговых полей (groups flags_module_vision /
    # models_vision / keys_vision / limits_vision). VISION_ENABLED —
    # ЗАПРОШЕННЫЙ тумблер владельца (default OFF: без явного согласия
    # владельца модуль не тратит vision-токены; emergency-рубильники —
    # отдельные env-only MCA_VISION_*). VISION_API_BASE_URL/MODEL пусто →
    # маршрут наследует основную диалоговую модель (D5: отдельное → основная
    # → честная авто-деактивация). VISION_API_KEY — секрет (маска; наружу
    # не отдаётся). Лимиты — владельческие значения; env-потолки MCA_VISION_*
    # клампят (spec §8.4). Формат rate-полей — «N/мин+burst»: "10/10".
    VISION_ENABLED: bool = _env_bool("VISION_ENABLED", False)
    VISION_API_BASE_URL: str = _env_str("VISION_API_BASE_URL", "")
    VISION_API_TYPE: str = _env_str("VISION_API_TYPE", "openai_compatible")
    VISION_MODEL: str = _env_str("VISION_MODEL", "")
    VISION_API_KEY: str = os.getenv("VISION_API_KEY", "")
    VISION_IMAGE_MAX_DIMENSION: int = _env_int(
        "VISION_IMAGE_MAX_DIMENSION", 1600)
    VISION_QUEUE_CAPACITY: int = _env_int("VISION_QUEUE_CAPACITY", 100)
    VISION_USER_RATE: str = _env_str("VISION_USER_RATE", "10/10")
    VISION_CHAT_RATE: str = _env_str("VISION_CHAT_RATE", "60/30")
    # ── ASAP5 §22 (REQ-ADMIN-TYPES): «Типы медиа» — заводские значения
    # ВКЛЮЧЕНЫ при включённом основном модуле распознавания изображений;
    # главный переключатель Vision сохраняет приоритет (AND-семантика гейта
    # enqueue в services/mca_vision). Флаги типов НЕ отключают запись
    # канонического реестра активов — только авто-разбор (enqueue).
    VISION_MEDIA_PHOTO_DOCS: bool = _env_bool("VISION_MEDIA_PHOTO_DOCS", True)
    VISION_MEDIA_STATIC_STICKERS: bool = _env_bool(
        "VISION_MEDIA_STATIC_STICKERS", True)
    VISION_MEDIA_GIF_ANIMATIONS: bool = _env_bool(
        "VISION_MEDIA_GIF_ANIMATIONS", True)
    VISION_MEDIA_ANIMATED_STICKERS: bool = _env_bool(
        "VISION_MEDIA_ANIMATED_STICKERS", True)
    VISION_MEDIA_VIDEO_PREVIEWS: bool = _env_bool(
        "VISION_MEDIA_VIDEO_PREVIEWS", True)

    # ── EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D3/D11;
    # spec §4.1): слот «Обработка стилей обложки» — отдельные base URL/модель
    # от базовой генерации (могут быть другой провайдер/модель). API-ключ —
    # секрет (`keys.image_style_api_key`, только Connections, R17); пусто →
    # слот не настроен, Style stage деградирует на base (не блокирует base).
    # Kill-switch `COVER_STYLES_ENABLED` — env-only ClassVar, default ON
    # (Δ каталога = 0, spec §13/D11).
    IMAGE_STYLE_BASE_URL: str = _env_str("IMAGE_STYLE_BASE_URL", "")
    IMAGE_STYLE_MODEL: str = _env_str("IMAGE_STYLE_MODEL", "")
    IMAGE_STYLE_API_KEY: str = os.getenv("IMAGE_STYLE_API_KEY", "")
    COVER_STYLES_ENABLED: ClassVar[bool] = _env_bool(
        "COVER_STYLES_ENABLED", True)

    # ── EXTRA Pass 2 (block F, spec §3.11/§39–§41/§46/§69/§92) — ОТДЕЛЬНАЯ
    # execution policy image edit (Style stage): generation ~≥1 мин, edit ~≥2
    # мин; короткий общий text-LLM timeout НЕ является единственной границей
    # (§39/§69). Все значения env-only (Δ каталога = 0), с клампами в
    # `services/cover_style_jobs.py` (случайный env не растянет фон без предела).
    # ``COVER_STYLE_EDIT_TIMEOUT_SECONDS`` — окно одной попытки edit (default
    # 240 c, кламп [30, 900]); ``COVER_STYLE_EDIT_MAX_ATTEMPTS`` — попытки
    # (default 1, кламп [1, 3]; повтор дорогой генерации по §41);
    # ``COVER_STYLE_HEARTBEAT_SECONDS`` — период heartbeat-лога долгой стадии
    # (§46; без спама, default 30 c, кламп [5, 120]);
    # ``COVER_STYLE_METRICS_ENABLED`` — process-local latency/cost метрики (§68/§92).
    COVER_STYLE_EDIT_TIMEOUT_SECONDS: ClassVar[float] = _env_float(
        "COVER_STYLE_EDIT_TIMEOUT_SECONDS", 240.0)
    COVER_STYLE_EDIT_MAX_ATTEMPTS: ClassVar[int] = _env_int(
        "COVER_STYLE_EDIT_MAX_ATTEMPTS", 1)
    COVER_STYLE_EDIT_RETRY_BACKOFF_SECONDS: ClassVar[float] = _env_float(
        "COVER_STYLE_EDIT_RETRY_BACKOFF_SECONDS", 5.0)
    COVER_STYLE_HEARTBEAT_SECONDS: ClassVar[float] = _env_float(
        "COVER_STYLE_HEARTBEAT_SECONDS", 30.0)
    COVER_STYLE_METRICS_ENABLED: ClassVar[bool] = _env_bool(
        "COVER_STYLE_METRICS_ENABLED", True)
    # §50/§51/§95: degraded-режим «RichMessage без обложки» при падении base
    # generation. Default ON; OFF → baseline-паритет (plain, §95/§90), отдельный
    # rollback-переключатель изменения публикационного контура (T-4145).
    COVER_RICH_DEGRADED_ENABLED: ClassVar[bool] = _env_bool(
        "COVER_RICH_DEGRADED_ENABLED", True)
    # Async-провайдеры (§40): текущий image-контракт synchronous, поэтому
    # async-путь capability-gated и включается ТОЛЬКО при явно заданных
    # endpoint-шаблонах (не хардкодим provider contract без подтверждения).
    # ``{task_id}`` подставляется в status-шаблон.
    COVER_STYLE_ASYNC_SUBMIT_URL: ClassVar[str] = _env_str(
        "COVER_STYLE_ASYNC_SUBMIT_URL", "")
    COVER_STYLE_ASYNC_STATUS_URL: ClassVar[str] = _env_str(
        "COVER_STYLE_ASYNC_STATUS_URL", "")
    COVER_STYLE_ASYNC_POLL_SECONDS: ClassVar[float] = _env_float(
        "COVER_STYLE_ASYNC_POLL_SECONDS", 5.0)
    COVER_STYLE_ASYNC_DEADLINE_SECONDS: ClassVar[float] = _env_float(
        "COVER_STYLE_ASYNC_DEADLINE_SECONDS", 600.0)

    # ── Раунд 9 (AGI Memory, spec §3.6.4/Q12, T-824/T-825): «сон» ──────────
    # Парные Settings-поля для REGISTRY-записей категории memory (группа
    # memory_dream; dotted-ключи memory.dream_* — прецедент
    # memory.infinite_retention). DREAM_ENABLED — рубильник DreamWorker
    # (default FALSE, Q12: боевые подфичи off); остальные — лимиты тика:
    # окно сна [dream_window_start_hour, dream_window_end_hour) local,
    # окно прогрева первого «сна» dream_initial_window_hours, «не пик»
    # dream_quiet_check_minutes, пороги кластеров/бюджеты в сутки
    # (дистилляции и токены = денежный лимит, §3.4.4).
    # Фикс-раунд (D-20): период тика — МИНУТЫ (dream_tick_minutes=60, часовой
    # тик): дистилляции происходят при первом тике внутри окна [4, 6) local,
    # старт воркера в любое время суток больше не пропускает «сон» на 24ч.
    DREAM_ENABLED: bool = _env_bool("DREAM_ENABLED", False)
    DREAM_TICK_MINUTES: int = _env_int("DREAM_TICK_MINUTES", 60)
    DREAM_WINDOW_START_HOUR: int = _env_int("DREAM_WINDOW_START_HOUR", 4)
    DREAM_WINDOW_END_HOUR: int = _env_int("DREAM_WINDOW_END_HOUR", 6)
    # F2 sleep-manual-cascade-badges (spec §4.1, T-1714/T-1769): пороги
    # «снятия паранойи по токенам» — прежние дефолты (5/30/3/12/5/30/60000)
    # ослаблены до 2/10/2/8/10/60/300000, чтобы факты доходили до дистилляции.
    # PG-значения мигрируются идемпотентно (migrate_dream_thresholds).
    DREAM_INITIAL_WINDOW_HOURS: int = _env_int("DREAM_INITIAL_WINDOW_HOURS", 168)
    DREAM_MIN_NEW_FACTS_PER_CHAT: int = _env_int(
        "DREAM_MIN_NEW_FACTS_PER_CHAT", 2)
    DREAM_MAX_CHATS_PER_RUN: int = _env_int("DREAM_MAX_CHATS_PER_RUN", 10)
    DREAM_QUIET_CHECK_MINUTES: int = _env_int("DREAM_QUIET_CHECK_MINUTES", 10)
    DREAM_CLUSTER_OVERLAP_TOKENS: int = _env_int(
        "DREAM_CLUSTER_OVERLAP_TOKENS", 2)
    DREAM_REPEAT_THRESHOLD: int = _env_int("DREAM_REPEAT_THRESHOLD", 2)
    DREAM_IMPORTANCE_SUM_THRESHOLD: int = _env_int(
        "DREAM_IMPORTANCE_SUM_THRESHOLD", 8)
    DREAM_MAX_CLUSTERS_PER_RUN: int = _env_int("DREAM_MAX_CLUSTERS_PER_RUN", 10)
    DREAM_DISTILLATIONS_PER_DAY: int = _env_int(
        "DREAM_DISTILLATIONS_PER_DAY", 60)
    DREAM_TOKENS_PER_DAY: int = _env_int("DREAM_TOKENS_PER_DAY", 300000)

    # ── Раунд 10.13 (F2 cognition-belief-decay, spec §7): охлаждение
    #    убеждений + воскрешение ─────────────────────────────────────────────
    # Парные Settings-поля для REGISTRY-записей категории memory/limits/flags.
    # BELIEF_DECAY_ENABLED — рубильник всей подфичи (default FALSE: бэкенд-фаза,
    # §8; при OFF поведение 10.12 без изменений). Остальные — параметры декаю
    # (неподкреплённость/шаг/порог архива) и векторного резонанса
    # (пенальти к score / порог косинусного сходства для воскрешения).
    BELIEF_DECAY_ENABLED: bool = _env_bool("BELIEF_DECAY_ENABLED", False)
    BELIEF_INACTIVITY_DAYS: int = _env_int("BELIEF_INACTIVITY_DAYS", 180)
    BELIEF_DECAY_PER_MONTH: float = _env_float("BELIEF_DECAY_PER_MONTH", 0.1)
    BELIEF_ARCHIVE_THRESHOLD: float = _env_float(
        "BELIEF_ARCHIVE_THRESHOLD", 0.3)
    BELIEF_RESONANCE_PENALTY: float = _env_float(
        "BELIEF_RESONANCE_PENALTY", 0.3)
    BELIEF_RESONANCE_THRESHOLD: float = _env_float(
        "BELIEF_RESONANCE_THRESHOLD", 0.78)

    # ── Раунд 10.13 (F3 cognition-deep-sleep, spec §7): «глубокий сон» ──────
    # Парные Settings-поля для REGISTRY-записей категорий flags/memory/limits.
    # DEEP_SLEEP_ENABLED — рубильник всей подфичи (default FALSE: бэкенд-фаза,
    # spec §8; при OFF воркер не стартует, поведение 10.12 без изменений).
    # Триггер по умолчанию — СРАЗУ после успешного обычного сна
    # (memory.deep_sleep_trigger='after_sleep'); альтернатива 'fixed' +
    # memory.deep_sleep_hour (local TZ WORKER_BUDGET_TZ).
    DEEP_SLEEP_ENABLED: bool = _env_bool("DEEP_SLEEP_ENABLED", False)
    DEEP_SLEEP_TRIGGER: str = _env_str("DEEP_SLEEP_TRIGGER", "after_sleep")
    DEEP_SLEEP_HOUR: int = _env_int("DEEP_SLEEP_HOUR", 7)
    # Ограничение стоимости RAG «по всей базе» (spec §4/F3-Q3):
    # top-k кандидатов, потолок парадигм на прогон и суточный токен-кап.
    DEEP_SLEEP_TOP_K: int = _env_int("DEEP_SLEEP_TOP_K", 20)
    DEEP_SLEEP_MAX_PARADIGMS: int = _env_int("DEEP_SLEEP_MAX_PARADIGMS", 3)
    DEEP_SLEEP_TOKENS_PER_DAY: int = _env_int(
        "DEEP_SLEEP_TOKENS_PER_DAY", 40000)

    # ── Раунд 9 (AGI Memory, spec §3.6.4/Q12, T-826/T-827): ностальгия ──
    # Парные Settings-поля для REGISTRY-записей категории memory (группа
    # memory_nostalgia; dotted-ключи memory.nostalgia_* — тот же прецедент,
    # что memory.dream_*). NOSTALGIA_ENABLED — рубильник слоя B
    # (NostalgiaWorker), NOSTALGIA_LAYER_A_ENABLED — слоя A (маркер «золотых»
    # при ответе); оба default FALSE (Q12: боевые подфичи off). Остальные —
    # лимиты тика: тишина/quiet hours/cooldown/пауза/дневной лимит,
    # порог «золотых» (давность/importance) и агрессивность (0..1 — порог
    # срабатывания 0.3 + aggressiveness*0.5, §3.5.2).
    NOSTALGIA_ENABLED: bool = _env_bool("NOSTALGIA_ENABLED", False)
    NOSTALGIA_LAYER_A_ENABLED: bool = _env_bool(
        "NOSTALGIA_LAYER_A_ENABLED", False)
    NOSTALGIA_TICK_MINUTES: int = _env_int("NOSTALGIA_TICK_MINUTES", 60)
    NOSTALGIA_MIN_SILENCE_MINUTES: int = _env_int(
        "NOSTALGIA_MIN_SILENCE_MINUTES", 45)
    NOSTALGIA_QUIET_START_HOUR: int = _env_int(
        "NOSTALGIA_QUIET_START_HOUR", 23)
    NOSTALGIA_QUIET_END_HOUR: int = _env_int("NOSTALGIA_QUIET_END_HOUR", 8)
    NOSTALGIA_COOLDOWN_HOURS: int = _env_int("NOSTALGIA_COOLDOWN_HOURS", 12)
    NOSTALGIA_PAUSE_HOURS: int = _env_int("NOSTALGIA_PAUSE_HOURS", 24)
    NOSTALGIA_UNANSWERED_MAX: int = _env_int("NOSTALGIA_UNANSWERED_MAX", 2)
    NOSTALGIA_MAX_PER_DAY: int = _env_int("NOSTALGIA_MAX_PER_DAY", 3)
    NOSTALGIA_GOLDEN_MIN_DAYS: int = _env_int(
        "NOSTALGIA_GOLDEN_MIN_DAYS", 60)
    NOSTALGIA_GOLDEN_MIN_IMPORTANCE: int = _env_int(
        "NOSTALGIA_GOLDEN_MIN_IMPORTANCE", 5)
    NOSTALGIA_LAYER_A_MAX_HINTS: int = _env_int(
        "NOSTALGIA_LAYER_A_MAX_HINTS", 1)
    NOSTALGIA_HINT_MAX_CHARS: int = _env_int(
        "NOSTALGIA_HINT_MAX_CHARS", 300)
    NOSTALGIA_YEAR_BACK_DAYS_WINDOW: int = _env_int(
        "NOSTALGIA_YEAR_BACK_DAYS_WINDOW", 10)
    # P0 NOSTALGIA REWORK W2 (NOST-12): необязательное ограничение глубины
    # исторического поиска (0 = весь доступный архив чата; >0 = последние
    # N лет). По умолчанию глубина определяется фактическими границами
    # данных конкретного чата (NOST-02.1).
    NOSTALGIA_HISTORY_DEPTH_YEARS: int = _env_int(
        "NOSTALGIA_HISTORY_DEPTH_YEARS", 0)
    NOSTALGIA_AGGRESSIVENESS: float = _env_float(
        "NOSTALGIA_AGGRESSIVENESS", 0.3)

    # ── 65.8/65.5: словарь пресетов (канон D247). Определяется ПОСЛЕ
    # класса (dataclass не терпит mutable-полей по умолчанию). ───
    def _normalize_tone_key(self, preset_key: str | None) -> str:
        key = str(preset_key or "").strip().lower()
        if not key:
            key = str(self.CHAT_TEMPERATURE_PRESET_DEFAULT or "balanced").strip().lower()
        return key

    def tone_temperature(self, preset_key: str | None) -> float:
        """65.8: temperature для пресета юзера (пусто → дефолт-пресет)."""
        mapping = {
            "precise": self.CHAT_TEMPERATURE_PRECISE,
            "balanced": self.CHAT_TEMPERATURE_BALANCED,
            "chatty": self.CHAT_TEMPERATURE_CHATTY,
        }
        return mapping.get(self._normalize_tone_key(preset_key),
                           self.CHAT_TEMPERATURE_BALANCED)

    def tone_display_name(self, preset_key: str | None) -> str:
        """65.5: пресет → русское имя для фраз (/tone, /persona)."""
        return Settings._TONE_WORD_BY_KEY.get(
            self._normalize_tone_key(preset_key), "сбалансированный")

    @classmethod
    def tone_preset_key(cls, word: str) -> str | None:
        """65.5: русское слово тона → ключ пресета; None — неизвестный."""
        return Settings._TONE_KEY_BY_WORD.get(str(word or "").strip().lower())


Settings._TONE_KEY_BY_WORD = {
    "точный": "precise",
    "сбалансированный": "balanced",
    "болтливый": "chatty",
}
Settings._TONE_WORD_BY_KEY = {v: k for k, v in Settings._TONE_KEY_BY_WORD.items()}


settings = Settings()

# Epic 85 (84.11.2, T-629): версия приложения для /api/status (синхронизировать
# с changelog MEMORY.md при релизах).
# round 10.26 (ADR-1026-3 D8): bump 2.58.18 → 2.58.19 — cache-bust ассетов
# эпика `polygonal-luminescence-round1026` (polygon-background.js,
# vendor/delaunator.5.0.0.min.js, app.js, app.css, index.html). Δ DDL=0.
# Правка владельца (v2.58.20): «мерцание свечения» фона замедлено ×2
# (PULSE_SPEED_*/GLOW_SHIMMER_SPEED в polygon-background.js) — cache-bust ассета.
# S4 (10.26, ADR-1026-6 D1–D6): bump 2.58.22 → 2.58.23 — новый рантайм-модуль
# `services/summary_fact_package.py` (детерминированный «пакет фактов §96»,
# 0 LLM-вызовов; Δ каталога=0, Δ DDL=0; в живой путь НЕ врезан — GATED S5/S6).
APP_VERSION = "2.58.385"   # (23.12.2026): 2.58.385 - VMQ-ONTO-01 Q-05/Q-06 dedicated durable IBM bit pool with atomic full-range claims, additive schema migration v66->v67 (ibm_bit_pool_v67: mca_ibm_bit_pool/mca_ibm_bit_claims), and IBM direct-path purity/replay/source_kind, integrated with combined owner audit 23.12, R06 2.58.382 closure, VMQ Q-02/Q-03/QAN consumer influence and updated AGENTS architecture principles; preserves combined audit contracts (addressee/roles/active-history, unmute truth, private windows/links/Message classification, durable event ingress, search->chart/image, deletion coordination, moderation compatibility/reentry/presence, chat_links, TypedOutputs/render_chart/send_media+deliver.media, tool canon 34 with old 32 order preserved), R06 closure and VMQ Q-02/Q-03/QAN behavior; Q-05/Q-06 remain REVIEW (live/preprod evidence pending; map counts 27 VERIFIED / 16 REVIEW / 7 READY_FOR_LIVE / 22 PENDING); Q-02/Q-03 remain PENDING; external IBM/QPU Q-04/QM-08 blocked; no owner prompt/personality/Style/settings/PERMsoc changes; v67 additive migration (schema constants 67/56/55), factory 7a703acc0b6b, seal empty; independent Q-05/Q-06 review PASS (704e39416/61376bbcc) and independent integration review PASS (262da40c2, merge d7dc027f5); live real Telegram/Stars/real LLM/TMA semantic checks not run, R06 72-sample behavioral blocked_no_product_llm; version 2.58.385 metadata/docs/evidence/version fixtures, product runtime identical to reviewed candidate 262da40c2. Prior (23.12.2026): 2.58.384 - VMQ-ONTO-01 Q-02/Q-03 truthful fallback/IBM demand events and QAN consumer influence I-01..I-06/Q-09 (nostalgia/archive/sleep/deep/initiative/meme/status, no-change truthful, changed draw real output) integrated with combined owner audit 23.12 and R06 2.58.382 closure and updated AGENTS architecture principles; preserves combined audit contracts (addressee/roles/active-history, unmute truth, private windows/links/Message classification, durable event ingress, search->chart/image, deletion coordination, moderation compatibility/reentry/presence, chat_links, TypedOutputs/render_chart), R06 closure and VMQ Q-02/Q-03 behavior; Q-02/Q-03 remain PENDING pending live provider evidence; I-01..I-06/Q-09 remain REVIEW (map counts 14 REVIEW / 28 VERIFIED / 7 READY_FOR_LIVE / 24 PENDING); external IBM/QPU Q-04/QM-08 blocked; no owner prompt/personality/Style/settings/PERMsoc changes; no schema migration (v66/56/55), factory 7a703acc0b6b, seal empty; independent integration review PASS (0d4dddf6) and VMQ consumer review PASS (deb5874d3/797786ef8); live real Telegram/Stars/real LLM/TMA semantic checks not run, R06 72-sample behavioral blocked_no_product_llm; version 2.58.384 metadata/docs/evidence/version fixtures, product runtime identical to reviewed candidate 0d4dddf6. Prior (23.12.2026): 2.58.383 - combined owner audit 23.12 (addressee/unmute/private/directives/cooperative moderation/action-router addendum) integrated with R06 closure 2.58.382 and owner-updated AGENTS architecture principles: unified target/roles/active-history gate, unmute truth, private windows/links/Message classification, durable event ingress/exact count/event-photo tasks, ordinary vs paid/composite search->verified chart/image, single/auto deletion coordination/indefinite/retry/cancel, moderation compatibility/reentry/presence, chat_links runtime/API/UI/revoke, TypedOutputs/render_chart/send_media+deliver.media, tool canon 34 with old 32 order preserved; preserves R06 2.58.382 closure (ProtectedText authorial source contract, protected facts, free_tasks metadata, role snapshot/actual task, judge identity), 2.58.381 VMQ Q-02/Q-03, 2.58.380 self-diag, 2.58.379 shop audit, R06 2.58.378, P0 factcheck 2.58.376, R04/R05/R05B and all protected behavior; owner AGENTS updated architecture principles applied exactly; no owner prompt/personality/Style/settings/purchase/initiative/PERMsoc changes; no schema migration (v66/56/55), factory 7a703acc0b6b (shop.task_plan/shop.moderation.intent labels/seals updated by reviewed combined candidate; seal empty), seal empty; independent integration review PASS round2 (candidate 671ff6151 / tree 8b606373d), prior combined audit rounds PASS (candidate 399406308) and R06 round4 PASS; live real Telegram/Stars/real LLM/TMA semantic checks not run, R06 72-sample behavioral blocked_no_product_llm, VMQ I-02 deferred); version 2.58.383 metadata/evidence/version fixtures, product runtime identical to reviewed candidate 671ff6151. Prior (23.12.2026): 2.58.382 - R06 audit 23.12 closure release on deployed production 2.58.381 (f04fb2cd1, release ref ef156bd5): explicit ProtectedText(authorial=True) source contract with zero-model plain/non-authorial/partial spans, protected dates/times/sums/commands/quotes/statuses/negations without prepended/appended unmute claims, free_tasks ProtectedText metadata, persona_short_reply/factcheck actual task+snapshot, behavioral evaluator actual known model/provider/fallback identity with unknown/custom diagnostic; preserves 2.58.381 VMQ Q-02/Q-03, 2.58.380 self-diag continuation, 2.58.379 shop audit, R06 2.58.378 unified temporary personality, P0 factcheck 2.58.376, R04/R05/R05B and all protected behavior; owner Action Router addendum no-fit constraint preserved; no owner prompt/personality/Style/settings/purchase/initiative/PERMsoc changes; no schema migration (v66/56/55), factory 0926fa66c65f, seal empty; independent review PASS round4 (candidate e263ebcb0 / code ae192a8ec); live product/judge model behavioral 72 samples blocked_no_product_llm; version 2.58.382 metadata/evidence/version fixtures, product runtime identical to reviewed candidate e263ebcb0. Prior (23.12.2026): 2.58.381 - VMQ-ONTO-01 Q-02/Q-03 local slice release on deployed production 2.58.380 (ea59aa85e, release ref 535b38f5): truthful concurrent provider fallback/PRNG selection events, IBM demand-first decision events including auto_refill_disabled production path, build_dream_source provider failover transition; preserves 2.58.380 self-diag continuation (checkup commit metadata + real log-backend identity), 2.58.379 shop audit (personal windows/private delivery/truthful copy/addressee §2.4/duration §2.5), R06 2.58.378 unified temporary personality, P0 factcheck 2.58.376, R04/R05/R05B and P0/R05/R06/shop/selfdiag behavior; no owner prompt/personality/Style/settings/purchase/initiative/PERMsoc changes; no schema migration (v66/56/55), factory 0926fa66c65f, seal empty; independent reviews PASS (round2 candidate cd4116b38 / code fix 1b4f1590d); Q-02/Q-03 remain PENDING pending live evidence, external IBM/QPU remains blocked; version 2.58.381 metadata/evidence/version fixtures, product runtime identical to reviewed candidate cd4116b38. Prior (23.12.2026): 2.58.380 - self-diag continuation release on deployed production 2.58.379 (d6704b5c1, release ref 0c62a5d3b): checkup retains real bounded commit metadata (recent_commits limit=5 with timeout, structured facts/redaction, honest not_checked) through the existing deploy.identity probe; /api/status/self-diagnosis exposes real local log-backend identity separately from GitHub code-check state, and Overview shows «Лог-бэкенд» and «Проверка кода» separately; preserves 2.58.379 shop audit (personal windows/private delivery/truthful copy/addressee §2.4/duration §2.5), R06 2.58.378 unified temporary personality, P0 factcheck 2.58.376, R04/R05/R05B and P0/R05/R06/shop behavior; no owner prompt/personality/Style/settings/purchase/initiative/PERMsoc changes; no schema migration (v66/56/55), factory 0926fa66c65f, seal empty; independent reviews PASS (2dd98332b round1, 0799a74e2 round2); version 2.58.380 metadata/evidence/version fixtures, product runtime identical to reviewed candidate 429e8bdc4. Prior (23.12.2026): 2.58.379 - shop private-window/audit release on deployed production 2.58.378 R06 (a793ed63f, release ref 607474712): personal owner/admin-observer windows and private delivery without personal steps in the group, admin observer read-only copy without buttons or payment data, removal of charge/debit disclaimers across Telegram/Direct/web/moderation/service texts, single truthful clarification/offer by missing fields with canonical server price and fixed/tier-grid web checkout, universal P0 section 2.4 addressee ambiguity resolution preserving parameters and typed-handle conflicts without hardcoded names, 365-day and >366-day truthful mode selection with exact renewal, private invoice re-open, safe IDs/generations/lifecycle cleanup, legacy public-window closure and additive schema migration v65->v66 (shop_panel_deliveries/shop_panel_links); R06 2.58.378 unified temporary personality contract preserved; no owner prompt/personality/Style/settings/purchase/initiative/PERMsoc changes; shop.task_plan/shop.moderation.intent labels/seals changed by reviewed candidate (FACTORY_SET_SHA256_12 0926fa66c65f, seal empty); independent integration reviews PASS (4f4681e10 + notice-key fix 3be32bd00); version 2.58.379 metadata/evidence/version fixtures, product runtime identical to reviewed candidate 3be32bd00. Prior (22.12.2026): 2.58.378 - R06 release on deployed production 2.58.377 (605893148, release ref 08a7af46d): unified temporary chat personality across all visible bot authorial replies (Direct replies/continuations, initiative, nostalgia and authorial genres, summaries incl. L2/correction/review, factcheck including HTML-to-plain fallback provenance, checkup, shop outcome reactions and safe templates, short/mixed/fallback replies) with exact deterministic statuses/commands/numbers/links/sources preserved; single chat snapshot and pinned-turn truth, base-Core switch independence, whole-read settings timeout, finite-expiry validation for compound holders, manifest-driven request reuse and structural delivery provenance; owner audit 23.12 section 7 R06 items closed; PERMsoc plugin remains excluded; shop private-window/addressee work separate and not included; no owner prompt/personality/Style/initiative-decision changes; schema 65/56/55, factory f2fcbcef6056, seal empty; independent review PASS round4-recheck5; version 2.58.378 metadata/evidence/version fixtures, product runtime identical to reviewed candidate 566b41423 (code 8bd5c8da7). Prior (22.12.2026): 2.58.377 - R05B release on deployed production 2.58.376 (c9d4e8de6, release ref e0fbb84d5): continuous Particle Scroll whole-card/graphics coverage and anchored card-bound motion with compact raster surface and deferred budgets; Particle Select all-type opening/selection; seamless live-field background/VHS/hatch/fallback; Layout/Status/Heartbeat/text transitions; QRNG automatic fallback for saved empty orders, per-provider/available reserves, primary-change preview/confirm, truthful IBM access diagnostics and scheduled-status states; preserves all P0 2.58.376 factcheck/AGENTS rules and R04/R05 behavior; no R06, no schema/personality/authorial/Law14/settings/prompt changes: schema 65/56/55, factory f2fcbcef6056, seal empty; version 2.58.377 metadata/evidence. Prior (22.12.2026): 2.58.376 - P0 factcheck release on deployed production 2.58.375 (4e6dc4b04, release ref 5d97fe208): factual factcheck output from source availability and structured semantic contracts instead of heuristic shell/status drops; single structural claim verdict/evidence merge across service/temporal/renderer without placeholder or free-text basis overrides; exact numeric/unit comparison, explicit precision/rounding and percent/pp separation; any-script Writer content preserved; opened-material dates and model-declared origin-chain independence per claim; permanent AGENTS assignment/return/review/handover rules; no R05B/AI-UI/asset/product-logic changes beyond factcheck mechanism and release metadata; schema 65/56/55, owner-authored prompts/personality/Style/settings unchanged, technical factcheck service prompt contracts updated (factory f2fcbcef6056, seal empty); version 2.58.376 metadata/evidence. Prior (21.12.2026): 2.58.375 - R05 integration release on deployed production 2.58.374 (96797a6dc): FC-01..05 factcheck planner/orchestrator/service/renderer — claim boundaries/dedupe/modal polarity, per-claim opened passages/evidence roles/query allocation, strict Ru/En dates, validated final Writer text with inline source and honest partial/chunking; ROUTE R-01/R-02 effective endpoint purposes/effective_slots snapshot, explicit saved chat reserve on shared endpoint while embedding-only/inherited/denied stay blocked, purpose-scoped health cache/epoch stale-probe fencing, status UI result/expandable reason/assignment link and connection purpose editor; PERF P-01/P-02 early ghost/shell/preflight/deferred status loaders/effects, reserved brain 320x280 poster/canvas, separate summary/full/attempt state with one-line stale and local detail error/retry, refresh/view-task preservation, leave/auth/scope cancellation; FX-01/FX-02 indexed Particle Scroll cache/prewarm/masks/theme invalidation and Particle Select passive surface-only scope mirror anchored to real panel/rows with stable focus key; UX-01/UX-02 flat brain frame, status top alignment/quick links/models table with copy/responsive labeled rows, availability object/period/details, heartbeat load/sample truthfulness, map zero reasons, AI models answer/internal tasks/human labels/compact provider rows/editor focus-save draft retention, modules adaptive grid/group scope-time/tri-state; preserved R04-01..06 fixes incl. R04-05 early versioned immutable vis preload + ensureVisNetwork reuse and R04-04 summary isolation/deferred/immediate LfDR; vendor canvas-ui/ascii-rest combined provenance/byte-identical esbuild 0.28.2 bundles; version 2.58.375 metadata/evidence/provenance; no schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0. Prior (20.12.2026): 2.58.374 - ADMIN-UI-R2-CORRECTIVE-04 live-fix on deployed production 2.58.373 (090e3257d): R04-05 cold cognitive map asset delay fixed after production live FAIL (cold Status map core ready 14.2-20.1 s > 8 s because lazy unversioned/no-store /static/vendor/vis-network/vis-network.min.js was delayed 12-19 s behind the ~20 s full /api/status): HTML now emits an early <link rel="preload" as="script" data-cog-vis-preload> in <head> before app.css/app.js for the self-host vis-network asset, transformed by the existing _fingerprint_html/cache pipeline into ?v=2.58.374&h=<content-hash> immutable URL; ensureVisNetwork reuses the exact preload href and in-flight promise (no duplicate request) with honest renderer_failed/no-canvas message when vis fails; map core/full strict subset/load-more, R04-04 summary isolation/deferred, R04-01..03/R04-06 and all 2.58.371-2.58.373 fixes preserved; R04-06 integration/release metadata, combined probe/evidence and provenance; no schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0. Prior (20.12.2026): 2.58.373 - ADMIN-UI-R2-CORRECTIVE-04 live-fix on deployed production 2.58.372 (5db1a45e0): R04-04 live 2.58.372 summary stalls fixed after production live FAIL: RandomStore.last_check_events now bounds random_check lookups to chat_id IS NULL AND component='random' using existing idx_mca_events_chat_component (production 2.4-4.4 ms vs idx_ts scan 5050 ms cold), and /api/status/summary random snapshot reads durable random state through a per-request isolated read-only SQLite WAL connection (mode=ro, query_only, busy_timeout) instead of the shared main DatabaseService queue, with read helpers accepting isolated store/db and fallback to shared store only on connect failure; heavy random field/uses diagnostics are explicitly deferred in summary (diagnostics_deferred:true, field.state='deferred', uses.deferred:true) while full /api/status keeps real field/uses; UI shows honest deferred field/uses text and preserves confirmed same-scope full values across summary refresh without cross-scope leakage; cold Random/scope reliability and summary checks; R04-06 integration/release metadata, combined probe/evidence and provenance; no schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0. Prior (20.12.2026): 2.58.372 - ADMIN-UI-R2-CORRECTIVE-04 live-fix on deployed production 2.58.371 (cc53e3ebc): R04-04 cold Random now loads from the lightweight read-only random block in /api/status/summary without waiting for slow full /api/status (summary-only on Random/Sleep lazy entry; honest loading/error/retry; full status remains for other pages), and the first LfDR check result is applied immediately to statusData.random and every badge/state/row/card/last-check while the background summary refresh is pending, with durable reload and unchanged pools/refills/config; R04-05 cognitive map uses an isolated read-only SQLite connection, per-scope singleflight/detail cache, initial detail=core strictly derived as an order-preserving prefix subset of full with honest totals/truncated/full_available and 'Показать больше' loading detail=full adding only (marker data-cog-core-map), preserving summary/error/abort/lifecycle behavior; R04-06 integration/release metadata, combined probe/evidence and provenance; no schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (20.12.2026): 2.58.371 - ADMIN-UI-R2-CORRECTIVE-04 on deployed production 2.58.370: integrated corrective release of the Neural Console admin UI and QRNG/cognitive-map paths per owner spec 04: R04-01 Particle Scroll content-shaped raster without rectangular backing/clipping, transparent gaps/rounded corners, glyph-only suppression, native controls and stale-capture guards; R04-02 heartbeat wide/compact geometry fitted to measured width/metrics (metric probe includes text-rendering/font-variant-emoji), self-hosted mono subset, separated number/heart, single badge and generator-synchronized pulse with honest states/tooltip; R04-03 Particle Select passive overlay anchored to the real scope list/rows in a fixed portal, stable IDs, relayout on search/keyboard/orientation/scroll and shared native-select edge/relayout fixes; R04-04 QRNG diagnostics/selection clarity, working LfDR checks via /api/random/test, fallback reason attribution, config-fingerprint-bound checks and mode=inherit reset; R04-05 cognitive map SQL graph_snapshot optimization and scoped 15s cache, immediate independent map start, abort/local error/retry without toast and independent summary/log counters; R04-06 integration/release evidence and combined rendered probe; no schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (20.12.2026): 2.58.370 - ADMIN-UI-R2-CORRECTIVE-03 live-fix on deployed production 2.58.369: corrective release of the Neural Console admin UI fixing production live Telegram Web K defects: Help page horizontal overflow/clipping and 11.9px text (grid minmax(0,1fr)/min-width:0/wrapping, fixed table/pre wrapping, 12px floor, desktop sticky TOC preserved); narrow 320/195px Oversight bar value truncation and full label preservation (progress-bar formatter allocates full label/value/unit first, widens or wraps/stacks labels and values without slicing or ellipsis, rebuilt ascii-rest bundle, updated provenance, measured floors and full Контекст label); scrolled-navigation Decrypt cancellation race (programmatic route scroll reset/restore coordinated with NeuralScene, matching event shortened to 120ms handoff with 0.5px exact-target tolerance, dispose clears timer/flag, real user scroll still clears Decrypt synchronously); heartbeat compact columns sized from the measured .hb-ascii container width/cell width; no backend/API/schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (20.12.2026): 2.58.369 - ADMIN-UI-R2-CORRECTIVE-03 on production 2.58.368: corrective release of the Neural Console admin UI per owner spec 03: truthful 72x15 ascii.rest heartbeat with full real CPU ECG trace, real values/phase/states/tooltip/mobile reflow; unified segmented ASCII progress standard replacing all legacy/duplicate bars with raw over-limit values (>100), accessible metric names for missing/stale states, single loading indicator and container-measured bar fit on 320/390 mobile (no clipped 18/100 or 24000/120000); Particle Scroll real content-shaped safe html2canvas snapshots with live-DOM fallback, transparent sensitive/input/canvas holes, bounded cache <=14 blocks/3.6M px enforced on every path, idle-only cancelled prewarm and clean eviction/cancel listeners; Decrypt Reveal whole-section one-composition coverage including Shop storefront (10 targets), model connection modal top-layer z20000 with native input holes, synchronous scroll ownership handoff clearing active decrypt masks, and viewport-clipped long table/form targets; opaque panel composition, stable listeners/rAF/WebGL lifecycle, reduced motion, boot ghost/error/retry and 12px/touch/overflow responsiveness; no backend/API/schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (19.12.2026): 2.58.368 - ADMIN-UI-R2-EFFECT-FIDELITY-CORRECTIVE-02 on production 2.58.367: corrective release of the Neural Console admin UI restoring original Canvas UI VHS/Particle Scroll/Decrypt Reveal/Particle Select effects with live safe sources, local semantic targets, input holes and clean settle, automatic maximum available effect profiles without a user effect selector (per-layer budgets/hysteresis/recovery, preserved reduced/static/hidden lifecycle), first-screen Prisma Brain poster plus regenerated 64-frame ice-blue atlas with zero opaque-black pixels and fine cold noise, preserved Thread light, original ascii.rest heartbeat/boot ghost/spinners/skeleton/gauge/uptime-bar on real telemetry with capped real-time base, 12px typography floor, responsive 320-1440/1920 layouts, and truthful cognitive-map timeout/abort/network/scope handling; no backend/API/schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (18.12.2026): 2.58.367 - ADMIN-UI-R2-CORRECTIVE-01 on production 2.58.366: corrective release of the Neural Console admin UI (boot/splash/ready integrity, cached fast /api/status/summary projection with strict /api/status contract preserved, lifecycle/RAF/performance, permanent procedural VHS, 64-frame Prisma Brain atlas/static fallback, local reveal/scroll/select transitions, ASCII recipes/12px typography floor/responsive/Dead Space frames/health strip/table containment; no toggle; no backend/API/schema/personality/authorial/Law14/prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0). Prior (18.12.2026): 2.58.366 - combined release of ADMIN-UI-R2-FULL-MIGRATION-01 (full real Vue admin Neural Console migration preserving all admin functions/API/RBAC, shop §11.4 save/timeout/reconcile/conflict recovery, Particle Select/320px/contrast review fixes) with production 2.58.365 BROWSER-USE-CAPABILITY-01 preserved via clean merge of 4baeedbfd; no schema/personality/authorial/Law14 or prompt changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0. Prior (18.12.2026): 2.58.365 - BROWSER-USE-CAPABILITY-01 on production 2.58.364: universal headless-Chromium browsing capability integrated through the existing capability_catalog/universal_capabilities/direct_execution/action runtime: one lazily-shared Playwright Chromium process with per-chat incognito context and existing EgressGuard/SafeFetcher network isolation, operations open/text/elements/scroll/click/fill/press/screenshot(viewport/full-page/element PNG/JPEG)/analyze/close, web_screenshot media_artifacts origin, existing send_media delivery and shared Vision analyze_image_bytes, honest runtime unavailability when Playwright/Chromium executable is missing; no new browser agent/planner/registry/scheduler, no schema/personality/authorial/Law14 changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 410/96/94/2/0. Prior (18.12.2026): 2.58.364 - final LP incident fixes on production 2.58.363: canonical user_id-first identity/social role separation and media validation/source grounding (identity/media incident: speaker vs reply-parent never swapped, valid images delivered by content not extension, HTML/JSON/corrupt payloads rejected honestly and never sent as successful documents, external search never silently substitutes unrelated history media while intentional history resend stays), plus removal of mechanical 400-char nostalgia/output truncation (obsolete nostalgia send-char setting removed, full paragraphs/format preserved, existing l2_continuation and Telegram chunker used, no replacement cap). No schema/personality/authorial/Law14 changes: schema 65/56/55, factory 1ade908a92cc, seal empty, audit 409/96/94/2/0. Prior (17.12.2026): 2.58.363 - DIRECT-CHAT-ADDRESSEE-SOCIAL-01 on production 2.58.362: one canonical social/participant semantics across TurnRequest/SocialFrame/DirectTurnContext: trusted structured msg refs for the current turn and its direct reply-parent independent of history window, L1 distinguishes speaker / reply-parent author / quoted author / discussed person / tool-or-moderation target / semantic speech addressee / reply message (no invented ids, no reply-to-neighbour), explicit lossless delivery decision (reply/chat/reaction/silence classification with one-shot repair only for unresolved intent, no mandatory reply or lexical heuristics), outgoing receipts record only the actually applied Telegram reply in history/bot_replies/bot_reply_parents/ledger with truthful effective delivery and failure reason, Writer receives resolved addressee/role/delivery context; new turn_delivery modules chat_delivery_decision/outgoing_delivery_links/turn_message_refs; functional L1 role-separation instruction only; no schema/personality/style/authorial/Law14 changes, factory 1ade908a92cc seal empty audit 409/96/94/2/0. Prior (17.12.2026): 2.58.362 - LP semantic E2E defects: plain moderation target correction arriving from L1 as relation=continue now routes to the open target editor without resetting the durable intake (DEF-1); structured free_task capabilities (parameters_write/behavior_modules_write) are no longer executed in the immediate prompt tool phase outside the durable task-scope context, preventing spurious permission_denied/false failure for ordinary members (DEF-2); no schema/prompt/Law14 changes. Prior (16.12.2026): 2.58.361 - combined Telegram shop release on production 2.58.360: owner-reference Telegram shop copy/navigation (main menu, personality/tasks/moderation/avatar/generations screens, dynamic current-chat tariffs with canonical star, owner actual free, single short unavailable reason, hidden disabled/unavailable options, active chat services vs personal purchases/history, clarifications/confirmations/cancel/wait/complete, no template/technical copy, business logic/auth/payment/votes/timers/persistence/Law14 unchanged) + shop payment-mode simplification (global/per-service/chat free/inherit/paid modes, saved tariffs preserved, arbitrary supported free durations/indefinite without tariff grid, unified canonical effective price across web/Telegram/natural paths and owner simple «Бесплатно», aligned free validation rejecting corrupt/negative; historical orders/payments/votes/obligations preserved). Prior (16.12.2026): 2.58.360 - модерация: настройка «Приоритет над администраторами» (default ON, глобально и для чата, в разделе «Полномочия» рядом с «Разрешить модерацию администраторов», независимо от неё) сохраняет действующие авторизованные обязательства при ручном изменении/снятии ограничения администратором Telegram; существующий chat_member/obligation/DirectiveRunner восстанавливает точный эффект и исходный срок без продления, новых заказов/оплаты/голосований/LLM/guard/планировщика, не снимает дополнительные ограничения администраторов, не реагирует на собственные события и учитывает Retry-After/временную потерю прав; OFF сохраняет прежнее принятие ручного изменения и штатную отмену с согласованием состояния; reconciliation запускается при старте и после включения настройки; schema/prompt/Law14 не меняются. Prior (16.12.2026): 2.58.359 - P0 context explosion, SQLite lock leak and natural moderation entry: media references are scoped to the actual conversation window (registry media outside the visible window no longer enters L1/Writer prompts; production-sized 21,708 assets -> 203 window candidates), L1 context-overflow rebuilds once under the model_capacity proven provider limit (with budget fit of the media section) and L2 overflow uses the resolved stage budget when the provider hides its numeric limit, write_transaction rolls back no-op commit_if=False transactions so SQLite write locks cannot leak from touch_graph_facts/archive_graph_fact_for_quota, and a fresh structured L1 moderation reply opens the canonical checkout/intake without a second specialized parser call; no schema/prompt/Law14 changes. Prior (16.12.2026): 2.58.358 - P0 durable moderation re-entry: active authorized guards re-apply after membership row overwrite/member and delayed new_chat_members cannot overwrite confirmed kick; explicit cancellation/reverse/expiry remains authoritative; no schema/prompt/Law14 changes; prior 2.58.356 - final LP owner-facing UI copy and legacy admin debt cleanup on production 2.58.355 base (product 04a1bab1a / ref d41a29229): shop avatar admin upload/save labels and admin/free checkout footer use human next-state wording while the API asset_id contract stays internal; canonical star glyph U+2605 (★) across Telegram panel/commercial-display/intake/avatar/vote labels and web price/card/button surfaces while stored/legacy U+2B50 (⭐) remains parsed/normalized; admin prompt history header constrains long titles and keeps close visible, mobile sleep-history filter stacks without horizontal overflow, legacy skipped budget_skip rows with cluster_id NULL are labeled as old gate-disabled skips (row API exposes skip_origin; DB not rewritten), raw kind/chat-id/ok fields are humanized with raw diagnostics expanders, and unused oversightDeepReasonLabel is removed; ordinary-member boot skips admin config requests and admin-only status loaders (adjacent vitrines/dossier/activity), eliminating false 403 toasts while retaining admin screens/errors. No schema change (global user_version 65, shop schema 56, votes 55), no prompt/Law14/functional behavior changes (factory 1ade908a92cc, seal empty, audit 405/96/94/2/0); code-only rollback to 2.58.355 baseline product 04a1bab1a / ref d41a2922981147a808890fb1bec5e9128fe4cc87 after writer quiesce. Prior (16.12.2026): 2.58.355 - urgent shop write-gate deadlock hotfix on production 2.58.354 (product c14067c2d / ref eb41c177e): shop maintenance sweep offloads every synchronous session-store/SQLite read/write (expire_due_drafts, tier/tariff/panel/window/draft/stale/done readers, claims/detach/snapshot) through asyncio.to_thread/store.run_async so the event loop stays responsive; canonical WriteGate.acquire_sync fails fast with SyncGateEventLoopBlockedError when contended from a running event-loop thread (safe key/owner diagnostics) while worker-thread waiting and reentrancy remain unchanged; no schema change (global user_version 65, shop schema 56, votes 55), no prompt/Law14 changes (factory 1ade908a92cc, seal empty, audit 405/96/94/2/0); code-only rollback to 2.58.354 baseline product c14067c2d / ref eb41c177e after writer quiesce. Prior: 2.58.354 - combined release of the LP candidate (universal tasks/agency/scope/media/events/params/self-code/residual limits; shop checkout lifecycle/UX, active services and T01 durable closes_at vote deadline; prompt library inheritance/checkup and F01 payload-bound operation_id/HTTP 409 conflict; P0D original authorial CHAT_ERROR_PHRASES restored on both error branches with Law 14 and preserved P0D technical fixes; sound fail-closed vote reconciliation with write-ahead durable spool+fsync and polling ack gate; self-close durable_capture/pre-marker fail-closed incomplete_ballots and terminal execution-failure consistency; memory archive/history cap OFF when budgets disabled; backup single-copy, watchdog, vision, dream, model-latency, checkup-tools and sqlite-lock fixes; prompt identity FACTORY_SET_SHA256_12 1ade908a92cc, seal_integrity empty, shop-moderation-intent-10/edit-06 preserved; prompt audit 405/96/94/2/0; additive global PRAGMA user_version 64->65 mca_incidents.job_evidence_json and additive shop schema 56 preserved) with the deployed 2.58.353 urgent moderation durable-enforcement hotfix: actual Telegram getChatMember confirmation on the shared execution boundary for every restriction and reverse action (present/absent, finite/indefinite, ban/mute/media_restrict/unban/unmute/media_allow/kick), absent-target approved actions preserved as authorized deferred obligations in existing action_directives/obligation_effects/DirectiveRunner, join handlers chat_member/chat_join_request/new_chat_members with router before presence and missed-join reconciliation, bounded long-finite windows/renewal ownership/event dedupe/canonical obligation identity, generic audited restoration API/CLI with strictly read-only dry-run and original finite end preserved, kick confirmed by actual absence, truthful deferred/unconfirmed messages and no second charge/order/vote; no production ids hardcoded. Systemic moderation/membership fixes (review-approved): unified durable join guards for ban/mute/media_restrict including applied and legacy indefinite/renewal, absence-preserving terms and reverse cancellation, absent-target publication protection, honest kick/delete/warn/reverse absent handling, long-finite renewal/periodic occurrence window and transient-rights recovery, durable off-loop member-join evidence with joined_after_start tally exclusion, canonical deferred-obligation facts. Deferred live: real Telegram live check and production ban verification, active production P0 vote outcome follow-up, real Telegram/Stars/providers, production backup adopt/cleanup, combined rendered visual acceptance. Current production baseline is 2.58.353 moderation durable hotfix product 3962dfa1b / ref 61a764dac (on 2.58.352); code-only rollback to that 2.58.353 baseline after writer quiesce is schema-safe because additive v65 is ignored by old code (old 2.58.353 code never reads mca_incidents.job_evidence_json or additive shop objects), but do not restore DB over accepted votes/orders and do not roll back vote/moderation state without forward-fix — use forward-fix; 2.58.351 remains older history only. Prior (16.12.2026): 2.58.353 - urgent moderation durable-enforcement hotfix on 2.58.352: approved ban/mute/media actions are attempted for absent targets and verified by the real Telegram member state; when Telegram cannot prove an applied permanent ban yet, the existing action_directives/obligation_effects machinery persists an authorized deferred obligation and the existing runner executes it on chat_member/chat_join_request/new_chat_members with restart/offline reconciliation, expiry/unban/cancel fencing and no second charge/order/vote; a generic audited restoration reopens the existing approved failed/cancelled order/vote, reconciles an actually observed ChatMemberBanned without re-banning or creates the active deferred duty, preserves failed/cancelled audit, and sends one truthful clarification; ports the self-close durable_capture fail-closed incomplete_ballots and permanent execution-failure grant/order/public-result consistency from the 2.58.353 LP candidate; no production ids are hardcoded; global schema user_version stays 64, shop schema 56; prompt seals intent-10/edit-06 and FACTORY_SET_SHA256_12 487057e586e7 unchanged. Prior (16.12.2026): 2.58.352 - urgent vote-integrity hotfix on production 2.58.351: native poll totals and option counts persisted with closed snapshots and durable spool, write-ahead ballot/closed-poll spool with file+directory fsync and polling acknowledgement gate for poll_answer/poll updates; after any native/durable mismatch adversarial feasible-set fail-closed reconciliation (strict-majority positive native yes -> honest VOTE_FAILED incomplete_ballots without effect/ban; native yes=0 -> reliable reject without invented numbers; legacy quorum/threshold mismatch and malformed native data fail closed; exact match keeps normal tally). No schema change (PRAGMA user_version 64, shop schema 56); prompt seals intent-10/edit-06 and FACTORY_SET_SHA256_12 487057e586e7 preserved. Prior (16.12.2026): 2.58.351 - P0 production recovery and durable moderation release: real merges of approved P0AB (durable vote lifecycle: lock-safe durable ballot/closed-poll spool and replay, atomic ballot/deadline/duplicate semantics, durable execution recovery/reconciliation with explicit permanent/ambiguous/retryable outcomes, independent poll_cleanup outbox, truthful refund/attention resolution, indefinite ban without fabricated TTL, bounded keyset shop reconciliation off the event loop with additive shop schema 56 shop_runtime_cursors + idx_shop_orders_status_order, no age cut), P0C provider routing recovery (capability-aware route validation, APINet embedding-only rejects chat/reserve/status probes with zero HTTP, classified 402 balance/403 quota/429 Retry-After/auth/transient taxonomy, route circuits with controlled probe recovery, semantic durable retry and 4608 contract output budget), P0D reply duplication quality (model-outage fallback introduced at 2.58.351 and restored to the authorial CHAT_ERROR_PHRASES pool in 2.58.354, atomic update claim and fallback delivery dedup/identity), P0E experience/vision recovery (measured fresh/history lag split, fresh-first processing with bounded durable history budget and provider retry recovery, vision 429 transient cooldown/retry never marked incapable, honest unavailable media status) and P0A vote preflight/backup evidence onto deployed 2.58.350 with ALL 2.58.350/349 behavior preserved. P0 release preserved intent-10/edit-06; combined candidate retains approved residual prompt revisions and prompt-library addendum: FACTORY_SET_SHA256_12 1ade908a92cc, seal_integrity empty (P0 base value was 487057e586e7). P0 release adds no global DDL (PRAGMA user_version stays 64); LP-COMBINED-INTEGRATION-01 candidate additionally includes the approved additive watchdog migration v65 (mca_incidents.job_evidence_json) while keeping additive shop schema 56 (old code ignores new column/table/index). Code-only rollback to 2.58.350 960994a0 after quiesce is schema-safe, but no DB restore over accepted votes/orders (forward-fix); deployment gate and live outcome follow-up required. Prior (15.12.2026): 2.58.350 - combined release of approved group checkout continuation fix b1fc8d697 (plain description or reply to the shop prompt in a populated group continues the buyer's active checkout draft through L1 managed_service relation=continue/edit; non-forum reply-chain message_thread_id is no longer mistaken for a forum topic; pre-L1 continuation runs after the update marker under the per-chat slot; canonical product prompts and scope for all products; unrelated buyer turns and other participants stay ordinary; no keyword/prompt heuristics) and approved price/tariff contract fix 35c847d4a+b9e6360e8+a48715b03 (canonical shop_commercial_display projection: real effective public prices stay visible with compact «Для вас бесплатно» and payable 0; moderation action conditions and disabled products come from live server config; preview/checkout fingerprint includes public/base tariff; unbuyable free moderation action and stale public tariff consent are rejected; purchase history keeps the frozen quote snapshot; admin chat image save omits resume_pending) onto deployed 2.58.349 with ALL moderation/retention/numeric/avatar/media-scope fixes preserved. Prompt seals intent-10/edit-06 and FACTORY_SET_SHA256_12 487057e586e7 preserved. No new DDL: global PRAGMA user_version stays 64, shop schema stays 55; code-only rollback to 2.58.349 f7d736db. Live Telegram group personality check deferred/unavailable; price real Telegram/Stars not live. Prior (15.12.2026): 2.58.349 - moderation release: real merges of approved media-scope fix 9b25333a9+ae9d681db (granular media_restrict subset scope preserved in intent/preview/result; per-field admin snapshot merge on accumulation and generic media_allow restoring only origin-owned fields; prompt seals intent-10/edit-06 and FACTORY_SET_SHA256_12 487057e586e7), numeric-target continuation 47c75fefd (plain numeric id continues target checkout), tiered avatar first-confirm 19aa819fb (resolved offer tier/term persisted before render and hashed in confirmation fingerprint) and ops retention fix 40553fdcc (pre_migration_*.db joins common deploy rollback pool keep=2, live migration backup defaults to canonical backups/ and prunes immediately, sidecars dropped with copy). No unrelated product delta since 2.58.348; no new DDL: global PRAGMA user_version stays 64, shop schema stays 55. Price-display and personality group-checkout critical fixes intentionally not part of this release. Prior (14.12.2026): 2.58.348 - combined release: real merges of approved MODERATION-PRICING-01 r6 532b4c25 (target-scoped clarification clearing in describe/intake/panel keeps reply provenance separate from the established target; typed source-unavailable pending target retained honestly; no UI/callback/template/limits changes), SHOP-TASK-EVENT-CONTEXT-01 10067a255 (matched event content/provenance persisted on action_directive_events.content_json and projected into the executor loop/LLM with the canonical media marker; additive guarded migration v64; old rows keep {}; global PRAGMA user_version 63->64, shop schema stays 55), OWNER-LIMITS-REMOVAL-01 1cd61431 (removed artificial adaptive step/token/call ceilings, L1 local output/call/repair caps and request-budget history deadline; distinct corrections and planner repairs are progress-bounded; free interval without repeat is a durable indefinite obligation; admin L1 copy states real defaults; operator policies, ACL, payment, idempotency preserved) and shop-panel architectural extraction 4980d28f (pure tier-wait/preview predicates moved to services/shop_panel.py with handler aliases, behavior unchanged). No owner/Writer/Personality/Style prompt touched; L1 free-task addendum is part of the approved limits removal. Migration v64 is additive; code-only rollback to 2.58.347 aa245e0ca after quiesce leaves the unread content_json column safe (old rows keep default). Prior (14.12.2026): 2.58.347 - combined release: real merges of approved MODERATION-FINAL-ACCEPT-01 r3 74fcbadc (a reply to another buyer's moderation card now carries the model's explicit action_named fact: a parameter-only reply inherits the card action, so target and duration edits keep it, while an explicitly named other action - mute or reverse - cancels the disposable draft and stays an ordinary L1/Writer turn; typed missing-target codes keep the card action; a failed handoff cancels both draft halves; intent seal shop-moderation-intent-09 984370f97238, factory pin e6ba78788034), SHOP-TASK-SHORTFALL-R11 95f95842 (a failed/unknown last run after a real delivery settles as failed + refund_attention with one credit and one attention row instead of delivered/stars_paid; the durable executed-run counter spends max_runs, the delivered counter counts only complete runs) and SHOP-UI-REBUILD-01 8b55a0d1 (Mini App 320 bottom navigation keeps whole labels and counters, the admin free intake run goes through the real server preview/admin_bypass, 320/390 settings scope chip wraps, the active tab is a truthful allow-list without refund/expired and stops printing an end date outside active, and the 320 admin status row wraps instead of clipping) onto 2.58.346 (base web/auction/avatar/calendar/preview line). No owner/Writer/Personality/Style prompt touched; no product behavior beyond those three approved fixes. NO NEW DDL: global PRAGMA user_version stays 63, shop schema revision 55 (the additive reservation table is already deployed by 2.58.346). Rollback to 255a8d14 (2.58.346) is code-only. Prior (12.12.2026): 2.58.346 - combined Living Personality release: real merge of the approved owner-free R7 line (free operations never mention Stars/payment/refund in cards, statuses, stale/error alerts or vote outcomes; owner-free/bearer moderation, personality, avatar and vote paths keep the real payable-zero behavior; canonical «Начать голосование»; material vote rules follow the effective selected timer with one scoped-policy snapshot; typed projected-timer failures; the client preview carries no internal material/rules/previous payload; a real change names what changed and an edit already shown on the card says so), web/Mini App R5 free/paid UX (neutral free errors, paid no-debit and paid execution status, stale-confirm refresh, exact buyer/initiator attribution, honest emergency-stop state), panel continuation/target provenance/stale-callback fencing and forum-topic scoping, purchased-personality paid Core lineage/finite expiry/atomic cancel-clear/compensation recovery, agentic task event scope/semantic trigger/deadline provenance, calendar accepted-charge/replay fencing, spaced/compound/underscore media-kind normalization, per-order moderation reservation contributions (additive shop schema revision 55; global PRAGMA user_version stays 63), stale vote-timer preview fencing and admin/Mini App visual polish. NO NEW GLOBAL DDL beyond the approved additive reservation table. Rollback to d9cb8af (2.58.345) is code-only after CLEAN STOP/quiesce of shop writers; the additive reservation tables remain safe and unread by old code. Prior (12.12.2026): 2.58.345 - combined release: real merge of approved moderation fix 42cdb6dec (build_intent accepts an L1 media filter on the media_restrict capability instead of ending the turn with condition_not_applicable: the whole-media restriction already blocks every named media kind while keeping ordinary text, so the filter is honoured and has no field to store; a finite media-narrowed mute is resolved to media_restrict so text stays allowed and the filter is not silently dropped; a filter naming text or an unknown token is still refused with condition_not_applicable; the specialized intent parser is unchanged). No product behavior beyond that media-condition fix; no prompts touched; no new DDL: global PRAGMA user_version stays 63, shop schema revision 54; code-only rollback to c8465e442 (2.58.344). Prior (11.12.2026): 2.58.344 - correction release: trustworthy moderation/shop lease identity via /proc/<pid>/stat starttime (a live lock holder is no longer mistaken for a dead process; zombie pids are rejected; legacy create_time records stay supported, so leases written by the previous release remain honoured); DatabaseService.initialize() closes the previous connection before opening a new one, so a repeated initialization no longer leaks an aiosqlite connection and its thread; test-only shop acceptance matrix and acceptance evidence, no product behavior beyond lease identity and DB re-initialization. NO NEW DDL: global PRAGMA user_version stays 63, shop schema revision 54. Rollback to 73c812605 (2.58.343) is code-only. Prior (11.12.2026): 2.58.343 - combined release: real merge of approved moderation completion (free_upto pricing for every long action; real media_restrict/media_allow with native permissions, durable effect, timer, admin demotion/restore and poll text; delete_new free_upto reads the real shop_moderation_rules; accepted-order reservation; target edit without a reply and on the bot's reply card; inline preview/layout/storefront/save UI; prompt seals intent-07/edit-05 and FACTORY_SET_SHA256_12 a2142f7b565c). Tests: 1837 passed broad (2 known unrelated; the stale param-registry version pin is repaired by this bump), 14 Law 13, 11 342-regressions, independent UI. NO NEW DDL: existing tables only - global PRAGMA user_version stays 63, shop schema revision 54. Rollback to c3605f163 is code-only. Prior (10.12.2026): 2.58.342 - combined release: real merges of approved pricing daa3401fe (one shared moderation pricing architecture: one grid, four modes, one-shot fixed prices, permanent-ban variant, config migration, admin UI, expected_price/authorization, enabled/reservation/voting fixes), admin-rights 006c799a5 (per-chat admin moderation with real Telegram rights, dedicated restore grant decoupled from the paid grant, capability checks and durable restore duty), free-task 80bec542a (report only a terminal record as history, never the live row; targeted cancel; never cancel an unrelated live obligation on a bare cancel) and state-answer e540f30c0 (bound the history-segment loop by the existing LLM_TOTAL_BUDGET hang guard when the operator chain fuse is unset) onto 2.58.341; no prompts touched, FACTORY_SET_SHA256_12 unchanged; NEW ADDITIVE DDL: `shop_moderation_pricing_reservations` (per-target moderation pricing reservation) created by the shop store's additive schema reconcile; shop schema revision 54; global `PRAGMA user_version` stays 63 (no new migration step). Rollback to 2.58.341 is code-only and leaves the empty table safe/ignored because old code never reads it. Prior: 2.58.341 - combined release: real merges of approved F1 139eb393b (moderation natural target resolution: full chat-scoped identity directory + live membership, unresolved!=absent, typed unavailable, target-edit stage keeps the target editor, priority) and D2 b46f57168 (direct-chat semantic P0: recheck only own-subject correction frames, reply-to-human no state read, neutral reply-to-bot reads get_current_state(include_history) with the frame hidden, ledger extension) and free-task 0a6fb1508 (dedupe identical deliver steps to exactly N, ambiguous recurring plan clarified, targeted cancel + already_cancelled, structured nothing-to-cancel) onto 2.58.340; no prompts touched, FACTORY_SET_SHA256_12 unchanged; no new DDL (schema 63). Prior: 2.58.340 - combined release: real merges of approved 566bf776c (direct-chat own judgment/continuation instead of recap/repeat: new intent-update edition, exact WRITER_FOCUS_DIRECTIVE_TEXT), afc2ab689 (shop outcome reaction: one reaction per publication plus fact fixes), 817cb5827 (floating shop window isolation + final UX overhaul) and 6fd5e6c8 (own-bot target preserved and refused as target_own_bot, full-roster identity, natural paid-service offer, reverse-label, F1 edit-stage fix) onto 2.58.339; R1 removes the contradicting L1 self-mention instruction from the effective canon while keeping the own-bot target refusal; FACTORY_SET_SHA256_12 03514272a87c; no new DDL (schema 63). Prior: 2.58.339 - combined release: real merges of approved 42e69b6a (owner single voting rule F1-F5: one deterministic majority for every chat size, legacy owner previews normalized to the poll contract) and 6dc6e190 (D1 long-lore fallback no raw Markdown; D2 self-correction recheck sees own full-range deliveries) onto 2.58.338; no new DDL (schema 63). Prior: 2.58.338 - combined corrective release: real merges of approved 2361d444 (shop admin-free authorization shows the real lifecycle status «Бесплатный запуск» instead of an owner role label; the actual price stays separate via order_price_text), c19e8106 (moderation result facts are built from the execution-confirmed action, target and term; an applied effect end/duration prefers execution facts and the original request stays historical material) and 3f73ffcd (simple_tools executes the planned read-only get_current_state through the existing router/authorization path) onto 2.58.337; no new DDL (schema 63); audit 391. Prior: 2.58.337 - combined release: real merge of approved shop defe2fae (SHOP-INTERFACE-LIFECYCLE-01 rev37: 30 s editable tier window starts at actual warning delivery, stale `sp:ifd` warning callbacks fenced by `tier_resolving`, one retained one-shot wake handle per token with dedupe/rearm/cancel and startup rearm; owner-free technical/privilege wording removed, actual price stays `Бесплатно`) and state 696de4bd (CURRENT-STATE-AWARENESS-01 read-only `get_current_state` as the 20th tool over existing effects/votes/obligations/services/personality plus actual Telegram member state, compact state block into L1+Writer, trusted-viewer privacy, unavailable != empty; marker-aware periodic result recovery and truthful result roles/effect facts) onto 2.58.336; no new DDL (schema 63); audit 391. Prior: 2.58.336 - combined release: real merges of approved 43745c48 (native-pin-only vote notification: mass mentions/Rich/blockquote/settings/API/UI/outbox removed; poll pinned once with disable_notification=False; exact-vote unpin preserves other pins; registry/adaptive retained) and 3505eccc (moderation identity: aiogram-bound Bot no longer classified as bot; authority-ordered is_bot/source; real bool only; equal/higher self-heal) onto 2.58.335; no new DDL (schema 63); retired shop_vote_notifications table unread/unwritten. Prior: 2.58.335 - shop interface lifecycle release (approved 3fc388ef; merge parent 8d723b5c): real merge of 3fc388ef (rev20 intake ambiguity + forum-topic resend + cancel, rev14/rev8 nearest-term, one-window/TTL, admin menu behavior) onto 2.58.334 (rich notifications + electorate/cancel); duplicate exact tiers keep the real chooser with its tier_id and never preselect, new-vote preview stays quorum-free, owner sees the actual ?????????, forum-topic resend keeps its thread, window/TTL/cancel intact; no new DDL (schema 63). Prior: 2.58.334 - combined release (approved aa6b192c rich notifications + f0ce1ca7 electorate/cancel): two-mode rich notifications pin_only/pin_and_mentions with owner ACL, plan CAS/freshness, terminal dispatch settle/fence and closed-details mentions; new quorum-free votes use deterministic majority with scoped microgroup policy and fail-closed unavailable-scope (no electorate/adaptive/profile), legacy frozen rows preserved; stable order id, quote-material equality, submitting edit refusal and cancel history preservation; no new DDL (schema 63). Prior: 2.58.333 - LP-VOTING-ENGINE-01 rev97 notify/grant/sanitize release (approved e3ac1518): no mention entities or @username anywhere in vote paths (native pin only), dead notifier module and visible notify settings removed; grant revoked on reject/tie/no_votes/cancel with structured reasons while approve stays intact; target labels sanitized; self-close/decision/identity/timers from 2.58.332 retained; L2 0de153f1c652; FACTORY d4410e69287b; no new DDL (schema 63). Prior: 2.58.332 - LP-VOTING-ENGINE-01 rev68 combined release (approved 46e40933 + 7bf2a4bf): self-closed poll finalizes from period-counted ballots without native wait, late answers excluded, identity target guard; admin timers editor, inheritance/preview/votes/history, hidden dead legacy vote controls; seals L2 0de153f1c652 / FACTORY d4410e69287b; no new DDL (schema 63). Prior: 2.58.331 - LP-VOTING-ENGINE-01 rev45 voting-rights release (approved 372a3862): typed bot rights across availability/intake/preview/confirm (unknown recoverable, real aiogram member types); no-quorum admin settings/API with legacy frozen completion; reply rendered-card no-progress, durable restore CAS and Writer boundary retained; L2 0de153f1c652; FACTORY d4410e69287b; no new DDL (schema 63). Prior: 2.58.330 - MODERATION-INTERACTION-CORE-01 rev240 reply/durable-restore release (approved c06a30cb): rendered-card no-progress, durable snapshot/restore CAS, Writer boundary on resolved/final system, earlier pending outcomes; L2 0de153f1c652; FACTORY d4410e69287b; no new DDL (schema 63). Prior: 2.58.329 - LP-VOTING-ENGINE-01 voting release (approved 04540ea0/c810c83f): quorum-free majority/timers/pin gate/result/refunds/periodic/planner-removal/SQLite contention + reply no-progress/prefix; L2 0de153f1c652; FACTORY d4410e69287b; no new DDL (schema 63). Prior: 2.58.328 - rev191 moderation interaction core live corrective (approved a651fbc1): a reply to a durable own bot output (mca_bot_outputs) counts as the same explicit reply intent when the update has no usable bot author, so an old/panel bot message reaches the honest Direct path (live msg866); the L2 Writer gains a semantic service/panel context boundary so an unrelated ordinary turn does not continue or mention an open checkout's action, target, term, price or status (live msg875; label l2-writer-service-context-boundary, seal 0de153f1c652; prev 998c53543505; FACTORY 36ca79830a3f); and the pre-L1 pending router returns the real delivery result, raising SkipHandler when no visible panel update was delivered, so a failed/stale panel edit no longer swallows the turn (live msg863). L1 c94bc771c346; intent 1072c7ff323d; edit e052392db016; SC19 6b081e4303a2 / SC18 2b0537682e71 / SC17 cf262e9d6386 / SC16 9805eca91e32; audit 94/92/2/0. No new schema: the additive tg_chat_membership.generation is already deployed from 2.58.325; PRAGMA user_version stays 63; 2.58.328 adds no migration/DDL. Rollback to ad50acb9 code-only only after CLEAN STOP / quiesce ALL writers; data preserved. Prior (08.12.2026): 2.58.327 - rev168 D1/D2/D3 moderation live corrective (approved 7c44491e): L1 `l1-planner-self-mention-relation` (seal c94bc771c346) names the real bot as addressee (not a target) and makes an ordinary/new turn relation="new" so it never resumes an unrelated open checkout; moderation intent/edit prompts state the same; ShopVoteStore uses a dedicated WAL read connection (`_read_conn` + `_read_lock`) so reads never wait on a blocked `BEGIN IMMEDIATE`, and vote-store writes run in `asyncio.to_thread` with typed busy error. SC19 rollback bytes 6b081e4303a2 (2.58.326); FACTORY 23c491b0d881; audit 93/91/2/0. No new schema: additive `tg_chat_membership.generation` (default 0) is already deployed from 2.58.325, `PRAGMA user_version` stays 63, and 2.58.327 adds no migration/DDL. Rollback to aa566cb5 only after CLEAN STOP / quiesce ALL writers (mixed old/new generation writers unsafe); column/data preserved. Prior (08.12.2026): 2.58.326 - moderation interaction live corrective (approved 60a99b33): model-owned L1 `service_params.relation` (new/continue/edit) applied by the server to the durable intake (live label l1-planner-intake-relation, seal 6b081e4303a2; SC18 rollback bytes 2b0537682e71; FACTORY e0cf321d063b); panel draft store is nonblocking via asyncio.to_thread plus a dedicated WAL read connection, typed busy/create/save retry with durable intake reattach, real server-priced day-labelled duration buttons. No new schema: the additive `tg_chat_membership.generation` (default 0) is already deployed from 2.58.325, `PRAGMA user_version` stays 63, and 2.58.326 adds no migration/DDL beyond that. Rollback to 96897125 only after CLEAN STOP / quiesce ALL writers (mixed old/new generation writers unsafe); column/data preserved. Prior (07.12.2026): 2.58.325 - FINAL combined moderation/semantic release: 2.58.324 speech (SC16 moderation service_params + SC17 references/topic_ranking/exact per-day counts/bounded coverage) + commerce owner-free price-only / fixed actions / chat-global-action inherit + identity membership generation CAS (fresh current facts, partial/auth/retry, typed storage error) + approved fresh-identity vote composition 33a1880e. MIGRATION TRUTH: additive `tg_chat_membership.generation INTEGER NOT NULL DEFAULT 0` (idempotent self-guard on initialize + initialize_existing; `PRAGMA user_version` stays 63; old rows generation 0 -> 1 without data reset) - this IS DDL, not 0. Deploy/rollback only after CLEAN STOP / quiesce ALL writers; mixed old+new writers are unsafe because the old writer does not increment generation. Prior (07.12.2026): 2.58.324 - SPEECH SEM-P0 corrective merged into the 2.58.323 moderation live-fix base: L1 clears genuinely ambiguous participant/event references through the existing needs_clarification field and gains an optional topic_ranking flag that selects the existing chat_memory per-topic counter (label l1-planner-ambiguity-topic-counter, seal 2b0537682e71); L2 uses exact per-day counts from a complete history page, treats empty provider output as an honest empty_output refusal, and bounds absence claims by actual coverage (label l2-writer-exact-counts-coverage, seal 998c53543505); moderation service_params/identity/pending contracts are byte-identical to 2.58.323; FACTORY_SET_SHA256_12 725aa2d7517d, seal_integrity() empty; DDL/migrations/flags/endpoints 0, schema v63. Prior (07.12.2026): 2.58.323 - MODERATION-LIVE-FIXES-01 (live 2.58.321): read path `shop_panel_store.get/peek/by_token*` no longer runs `_expire_due` UPDATE+COMMIT (logical expiry on read; durable sweep only in `create`), so a concurrent writer cannot turn message routing into `database is locked` and drop the update; `ShopPaymentService.authorize_free` resolves the scoped catalog before `atomic()` so BEGIN IMMEDIATE is never held across an await (event-loop freeze / tick busy-timeout removed); notification tick runs its synchronous SQLite work via `asyncio.to_thread` (loop lag) while outbox at-most-once/idempotency is unchanged; moderation identity keeps a typed `source_unavailable` (`target_source_unavailable`) and does not re-query the same @username, so an unavailable source is never reported as «участник не найден». DDL/migrations/flags/endpoints 0, schema v63. Prior (27.11.2026): 2.58.254 - MAC-S4-172 (egress, MOD-ACL-UX-01 M1): секреты не уходят ни в чат, ни в телеметрию - все исходящие тексты Direct, включая отложенный resume-ответ модели, проходят единый chokepoint services/telegram_send (маска секретов до Bot API), обычный текст остаётся байт-идентичным; телеметрия уже безопасна и заперта тестами; allowlist-модуль direct_chat_service закреплён строгим стражем «ни одного голого send-примитива»; DDL/миграции/флаги/эндпоинты 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r2 443a1eb76), code-only rollback 54546ab5b. Prior (26.11.2026): 2.58.253 - SELF-DIAG-01 AC-11/D6-12 (postdeploy): GET /api/config без X-Chat-Id больше не отдаёт текст промпта роли без гранта - глобальный скоуп решает та же ресурсная матрица (prompt_access.global_resources, дефолт + DB-override, без чатовых перекрытий), non-prompt настройки и поверхность /api/speech/* не сужены; /api/status/self-diagnosis отдаёт типизированный uptime (StatusService.started_at_dt, одна точка разбора ISO/UTC), а не null из TypeError. Только web/api/routes.py, web/api/prompt_access.py, services/status_service.py + тест/evidence; DDL/миграции/флаги/эндпоинты 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (ac11 review-r1 8816dc1d1), code-only rollback b5bb71c7a. Prior (26.11.2026): 2.58.252 - MOD-ACL-UX-01 M1-C (MAC-S10-13, MAC-S4-171): текст промпта и его история в чатовом скоупе отдаются только по действующей матрице ресурса - единая точка принуждения services/prompt_text покрывает prompt_registry/prompt_composer/prompt_release_policy/chat_params/prompt_factory/style_policy/mca_expression/capability_registry, speech и витрина мемов решают доступ через web/api/prompt_access, кэш собранного текста и снимок/кольцо инспектора не обходят матрицу; UI различает 401/403/404/503 и не печатает payload ответа в DOM/консоль; DDL/миграции/флаги/значения промптов 0, новых endpoints 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r6 681bf976d), code-only rollback ffdc6eadf. Prior (26.11.2026): 2.58.251 - MOD-ACL-UX-01 M1-B (MAC-S4-174): единый предикат «глобальный админ» в чате - services/chat_access.is_admin делегирует канонной services.roles.is_effective_global_admin_role (role_type=global_admin | wildcard | legacy admin) плюс намеренный owner-фолбэк ADMIN_USER_ID, поэтому потребители direct_chat_service.privilege и mca_style_scope больше не считают глобального админа обычным пользователем; web/API-сторона (deps.py, roles.py) байт-идентична базе, паритет сторон закреплён тестом и подтверждён мутациями; DDL/миграции/флаги/промпты/endpoints 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r1 b070382b1), code-only rollback a64ecb89b. Prior (26.11.2026): 2.58.250 - UR-G/UR-B (unified-reply UR-RES-01, UR-30.2, UR-07.3, UR-17.7, UR-17.8): инициативные ответы теперь записывают фактическую стадию доставки в turn trace - терминальные пути (персональный чат, allowlist/scope, ручной trigger, тихие часы, функция выключена) честно фиксируют initiative-стадии, а не только успешную отправку; добавлены acceptance-доказательства строк UR-G/UR-B и направленные тесты инициативных/поисковых контуров; DDL/миграции/флаги/промпты 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r2 8929f04cb), code-only rollback af8de2ac6. Prior (26.11.2026): 2.58.249 - UR-F (unified-reply UR-21/22/29, UR-RES-07): применимость полей настроек «Ответов в чате» определяется только бэкендом - limits.chat_context_fill_ratio и limits.chat_current_question_max_chars выведены из пользовательского редактирования и честно помечены как недействующие (значение остаётся читаемым по PG-ключу), добавлена ось eff.readonly для тех же compat-капов/долей, бейдж режима берёт статус из effective-meta backend-гейта (env-ось MCA_INTENTS_ENABLED), клиентский список UI21_ITEM_UI удалён; рантайм-поведение бэкенда не менялось, DDL/миграции/флаги/промпты 0, схема v48, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r2 55cd1b4b3), code-only rollback b01138b55. Prior (25.11.2026): 2.58.248 - P0-корректива ответа/памяти/цели (три среза): программные пользовательские реплики и «частичный результат» из технических данных удалены — по уже доставленному артефакту ход закрывается как отвеченный, пустой финал честно помечается молчанием, «Летописец» публикуется только при явной story-интенции; память ищется по корректному автору/периоду/роли (originals-слой, bounded author window, zero-facts payload), конечная цель хода едет в L1-плане и до Writer (final_goal), правило 7 различает продукт и материал, download_media ограничен и медиа-ответ не запускает медиа-опы; без новых DDL/миграций/флагов/промптов (один канон L1: EVR6->P0GM, ce6931304b24/10efa51a8dae), схема v48/DDL 0, Reviewer APPROVED_FOR_RELEASE_PREPARATION (A r2 3148dbd8, B r3 af33081c, C r2 c7f259b3), code-only rollback 78abc866c. Prior (25.11.2026): 2.58.246 - E-LAG scheduler + UR-28.4 (slices: smart-execution-reliability-01 EXP-E, unified-reply UR-C-SCHED): проход проверки опыта планируется по измеренному лагу и просроченному retry вместо жесткого расписания (EXP-E-LAG-01/EXP-E-TRUNC-01), а в модуле саммари владелец чата видит следующий плановый запуск в локальном времени чата с явным состоянием ЛС/без чата (UR-C-SCHED 7/7, B-1); сборка двух независимо проверенных срезов, без новых DDL/миграций/флагов/промптов, схема v48/DDL 0, Reviewer APPROVED_FOR_RELEASE_PREPARATION (sched-fix-r1 f8949c5b, ur-28-4-r2 8231d641), code-only rollback e3467ccb7. Prior (25.11.2026): 2.58.245 - MODEL-SWAP-01..05 (embed-identity-compat): смена модели эмбеддингов ведётся штатным потоком вместо ручной пересборки — предупреждение с фактической новой размерностью (реальная проба провайдера либо явный ввод), фоновая теневая пересборка на существующих generation/task_jobs с прогрессом, отменой и возобновлением после сбоя, живой индекс и сохранённый конфиг переключаются только после готовности всех целевых индексов, изменение провайдера/URL/ключа не прерывает пересборку, реальная смена пространства модели (модель+размерность) прерывает её честным source_space_changed; без новых DDL/миграций/флагов/промптов, схема v48/DDL 0, Reviewer APPROVED_FOR_RELEASE_PREPARATION (r2, tip f2a4b6426), code-only rollback 5621bda8d. Prior (25.11.2026): 2.58.244 - QRNG UX simplify (QAN-REC-UI-08..10): «Случайность» — одна рабочая поверхность (провайдер/состояние/резерв/диагностика), ключи, журнал/использования/расширенные убраны в collapsibles; сохранённый fallback_order действует и при унаследованном primary (явный пустой порядок = без резерва), статусы провайдеров из одного источника, truthful absent-vs-saved labels, детерминированная проверка порядка без сети; API/DTO/флаги/DDL не менялись, схема v48/DDL 0, code-only rollback 10f7c0f5e. Prior (25.11.2026): 2.58.243 - VMQ-MEM RC1-RC7 (VMQ-ONTO-01): episodes/retrieval/memory read-path closure - RC1 legacy reserve before episode facade cap + redirect exclusion, RC2/RC3 explicit-year ranked message window and period slots (capacity, not quota), RC4 short-stem/stopword and explicit-year token filter, RC5a subject-ref personal facts kept out of world_knowledge, RC6a persona-card facts_meta + alias-canon links, RC7 new-story bridge to canonical message anchors; 31 focused RC tests; DDL 0 (schema v48), no new flags, code-only rollback ff226ca0a. Prior (25.11.2026): 2.58.242 - QRNG IBM P5A+P5B (QAN-REC-IBM-01..03): реальный адаптер IBM Quantum Platform (qiskit-ibm-runtime), durable QPU jobs, read-only/hardware check, admin key/CRN, background refill и fallback; P5A r8 + P5B r3 APPROVED_FOR_RELEASE_PREPARATION; схема v48/DDL 0. Prior (24.11.2026): 2.58.241 - EMBED-SIMPLIFY (SIMPL-01..07): provider/endpoint/key/alias/PCI/quota change is not an embedding-space change - the model name is canonicalized once for MSI, the probe and the legacy ACTIVE-row comparison, credential health is per key value with a 900 s TTL, the embedding-cache gate uses MSI instead of provider identity, the compat probe no longer pauses the rebuild (dead pause helpers removed), reads stay open on insufficient+ACTIVE+equal dims while writes remain text-only, and response validation is extended (count/empty/ragged/NaN/inf/non-numeric); DDL 0, no new flags/tables/identity systems, stored vectors and history untouched; code-only rollback f7e20e15d. Prior 2.58.240 - UNIFIED-REPLY UR-C-CLOCK: single ChatClock resolver for the chat's effective timezone (tool_router._local_epoch, meme_initiative.resolve_timezone and worker_budget._chat_tz_name delegate to chat_clock; no second active-tz algorithm), D4 user-facing Chat_Time_Context on search digest/web summary/youtube transcript-video-L1-L2, D5 clock observability on summary supervisor sync/stream/dedicated + youtube, D6 summary window_utc/window_local with per-instant offsets, sealed block kept whole in the L2 fallback adapter; DDL 0, schema 48, UI 0, no new flags, code-only rollback 6123a1469; Prior 2.58.239 - UNIFIED-REPLY UR-C: model-aware Direct reserve (capacity max_output; ratio only fallback, env rollback DIRECT_RESERVE_MODEL_AWARE_ENABLED=0), read-only repetition diagnostics (context-diagnostics + CONTEXT_CAPACITY), legacy reason card from existing reason_code; includes UR-A/B/C and QRNG UI-06/07 (web/tests/evidence only); DDL 0, SQLite 48, PG DDL 0; Prior 2.58.238 - MOD-ACL-UX-01 M5A 3 REVIEW closure + M5B shared review (MAC-EXP-08): M5A — API stage telemetry (semantic_stage_status/partial/reasons), 3-candidate scenario, durable hypotheses, 3 REVIEW rows closed → VERIFIED; M5B — shared review при GLOBAL OFF + CHAT ON, per-chat gates P1/P2/P3/resume/validate-activate defense-in-depth, durable candidates сохраняются, MAC-EXP-08 REVIEW/RFL, MAC-M5-01 PENDING; DDL/schema: none (SQLite 48, PG DDL 0), code-only rollback f40402660; тесты: M5A 24/24, M5B 11/11, combined 68, related 312/1 deselected, version-pins 856/4 (same 4 base-pre-existing); Reviewer M5A 86dc3f32e APPROVED, M5B e13249472 APPROVED. Prior 2.58.237 - EXPERIENCE M5A semantic stage status: completed review-job больше не означает полное обучение — durable semantic_stage_status (completed/partial/unavailable), semantic_partial и semantic_partial_reasons (llm_unavailable, discover/read/parse/write/budget, непокрытая truncated, deferred) видны в payload и semantic_progress; при llm_unavailable cursor не двигается, детерминированные стадии работают, следующий job догоняет. EXP-FIX-01..07/09/10 и E-TRUNC/E-LAG (heartbeat/fencing, per-attempt counters, bounded retry, fresh lane) сохранены; 11 M5A rows VERIFIED, 3 REVIEW, MAC-M5-01 PENDING (M5B/M5C). DDL/schema: none (SQLite 48, PG DDL 0), code-only deploy/rollback. Тесты: M5A 22/22, block A/B/C 49/49, related 299 passed/1 deselected, version-pins 856/4 те же base-pre-existing; Reviewer 8238a33eb APPROVED. Prior 2.58.236 - EXPERIENCE B03 postdeploy fix (2.58.235 worker_lost): длинный catch-up больше не теряет lease и счётчики — периодический fencing-heartbeat идёт всё время семантического прохода (existing heartbeat_period_seconds, clamp 0.2–60с), при False job немедленно останавливается без checkpoint/finish; базовый payload пишется сразу после mark_running, counters/truncation state — после КАЖДОЙ LLM-попытки, поэтому terminal failed/worker_lost не оставляет COUNTERS={}. Бюджет проверяется до первого батча, перед повтором и после батча; retry ограничен 2 вызовами (initial + 8192), первый отказ durable уменьшает row_limit/attempts/backoff, второй не дробит окно повторно; tail semantic_retry наследуется max(attempts)/max(retry_at)/min(row_limit)/reason, fresh B02-состояние раздельно. DDL/schema: none (SQLite 48, PG DDL 0), code-only deploy/rollback. Тесты: amendment 17/17, релевантные 296 passed/1 deselected, version-pins 856/4 те же base-pre-existing; Reviewer e91c9ccfc APPROVED_FOR_RELEASE_PREPARATION (N01 fencing _fence=0 — nonblocking backlog; точный worker_lost trigger — RFL). Prior 2.58.235 - EXPERIENCE E-TRUNC/E-LAG (SMART-EXECUTION-RELIABILITY-01 amendment): reasoning-only/finish_reason=length больше не теряет окно — универсальный SEMANTIC_BATCH_MAX_TOKENS=1500 удалён, output-бюджет считается по JSON-контракту, фактическому размеру окна и capability модели (max_output/reasoning/контекст), при обрезке bounded retry с большим бюджетом, затем durable row_limit/attempts/backoff (fresh и tail раздельно, наследуются между job'ами); принимается только валидный контент, typed parse/SourceRef/record_feedback-идемпотентность сохранены. E-LAG: head-of-line снят fresh-полосой в том же job/экстракторе (durable boundary/cursor, слияние без потерь/дублей), один LLM-вызов ≤120 строк, bounded catch-up 36 батчей/600с при измеренном lag>5000, discovery catch-up, next_retry_at; lag остаётся измеренным COUNT, история не удаляется, курсор не двигается фиктивно. DDL/schema: none (SQLite 48, PG DDL 0), code-only deploy/rollback. Тесты: amendment 13/13, релевантные 292 passed/1 deselected, py_compile/diff-check OK; Reviewer r3 55aafa79f APPROVED_FOR_RELEASE_PREPARATION (B01/N01/B02 закрыты; RFL: production lag, модель на 8192, archive re-anchor). Prior 2.58.234 - MOD-ACL-UX-01 M4C C3 «Запись, 409, audit, recheck»: durable ACL-audit в существующей chat_lore_history (field='access', DDL 1 = расширение CHECK; SQLite schema 48, новых таблиц/колонок/индексов нет; chat_id=0 глобально; append-only, без purge; только metadata/диффы прав, без значений/prompt/last4), audit в одной транзакции с мутацией (fail-closed → 503); revision (pure sha256) в GET /api/roles + expected_revision/create_only → 409 role_exists/role_absent/revision_mismatch (удалённая роль не пересоздаётся), токены у DELETE/rename; per-item updated_at в глобальной матрице + expected_updated_at/expect_absent (CAS 409), DELETE с токеном; атомарный чатовый override set_perm_override (FOR UPDATE+CAS+NOTIFY+audit) + новый DELETE «в наследование», 404 chat_profile_absent/override_absent; новый GET /api/access/audit (global admin, scope global/chat, entity, limit≤200, cursor, malformed:true, metadata only); recheck прав перед recovery/второй записью _write_chat_overrides_with_retry (POST /api/config chat + meme-settings; 403/503, без второй записи); lore/oversight исключают field='access'; legacy read-only inventory tools/acl_legacy_inventory.py (legacy не удаляется); DDL 1/schema v48; C1/C2-инварианты сохранены (access_preview.py байт-идентичен), route-set не менялся (F11 re-pin 71d837c2, B07 469775c2); Prior 2.58.233 - MOD-ACL-UX-01 M4C ACL-hardening S1/S2/S3: мутации ролей и глобальных админов разрешены только effective global admin (role_type=global_admin | wildcard | legacy admin) на 5 write-маршрутах, чтение ролей/админов/дерева остаётся section.access; lockout-инварианты по назначенным админам (последний wildcard/global admin, блокировка только перехода >0→0) на upsert/remove/снятии wildcard с роли, per-app asyncio.Lock вокруг снимок→guard→запись→reload (single-process precondition, иначе эскалация Architect); admins-модалка честно read-only для non-global, consumers preview обновлены по фактическим guard'ам; без DDL/флагов/промптов/миграций, схема v48/DDL 0; Python: hardening 63/63, C1 17/17, C2 124/124, route-pins 53/53, focused 334/2 pre-existing, pin-guard 856/4 same 4 pre-existing; node 9/9 rc=0; Playwright e2e hardening-admins/C1/C2 PASS 0 failures, B1 138/0, B2 92/0, B3 131/131; routes re-pin 453e17f8a1cd29d5 (Δ routes=0); Reviewer APPROVED_FOR_RELEASE_PREPARATION (M4C-HARD-R1-N01 backlog-only; single-process preflight и live TMA — release/RFL). База: 462568ed7 (2.58.232). Prior 2.58.232 - MOD-ACL-UX-01 M4C C2: read-only эффективный доступ и предпросмотр «Проверить доступ» в «Фактических гейтах» по существующим ACL-владельцам (строгие чтения roles.access_for/permissions/chat_params/param_permissions) без второго ACL/store и новых write-путей: 3 аддитивных GET; при недоступности БД честный 503 вместо ложного deny; значения/промпты/hidden-ключи не раскрываются; покрытие секций/param/key сверено с реальными deps (section.access — role+ceiling guard, section.limits/content — coverage через can_edit_param, chat/DM section.access — not_applicable), non-admin actor — только self, смена actor/scope/ресурса инвалидирует in-flight ответы, noActor — только после успешной загрузки назначений; без DDL/флагов/промптов/миграций, схема v48/DDL 0; Python 124/124, C1 17/17, focused 334/2 pre-existing, node C2/C1 PASS (sweep 3 pre-existing), e2e C2/C1 0 failures, B1 138/0, B2 92/0, B3 131/131, pin-guard 856/4 same pre-existing, Browser Use 1440/1280/390/320; Reviewer APPROVED_FOR_RELEASE_PREPARATION (C2-R1-5/6 backlog-only; C3/S8-523/S8-505 и live non-global TMA — вне C2; SCN-01 RFL). База: 7a4d5724d (2.58.231). Prior 2.58.231 - P0-EMBED-503-FAILOVER postdeploy: 5xx/timeout-нога паркуется как deferrable только когда альтернативы реально непригодны (per-operation exclusion, без cross-operation spin; single-credential — честный transport-failure), добавлен bounded P2-probe spend/daily-групп (не чаще 900 с, успех снимает park, 429/5xx остаётся parked, P0/P1/P3 cooldown не обходится); без DDL/флагов/endpoint'ов/config/model/indexes, схема v48/DDL 0, APP_VERSION 2.58.231, тесты failover 19/19, release-профиль 667 passed, MSI 10/10, RED на базе 11F/8P; Reviewer APPROVED_FOR_RELEASE_PREPARATION (N01/N02 nonblocking; apinet 503 и Google 429 — внешние, не объявлены исправленными). База: d86bf66d4 (2.58.230). Prior 2.58.230 - P0-EMBED-503-FAILOVER: восстановлен 5xx/timeout-failover между независимыми embedding-ногами — per-operation exclusion не даёт повторно выбирать упавшую ногу, парковка только реально упавшей credential/quota-group на 60 с с probe-recovery (без второго глобального breaker), single-leg сохраняет bounded retry ≤4; 401/403 не выводят независимые слоты, 429 уважает group cooldown, отсутствие ключей — один legacy-отказ; write-path пишет fallback-вектор только при serviceable+compatible от существующего resolve_index_compat (иначе text-only + FTS, кэш под configured identity не загрязняется), route-aware допуск применён к graph/archive и backfill; диагностика alias/provider/cooldown без ключей; новых флагов/endpoint'ов/DDL нет, схема v48/DDL 0, config/handlers/web/model/indexes не изменены; новый файл 10/10, профиль 585/585, RED на 2.58.228 6F/4P, 3 мутации убиты; Reviewer APPROVED_FOR_RELEASE_PREPARATION (E503-R1-N01/N02 backlog-only; live failover, admission Google PCI и backlog — после деплоя; apinet 503 внешний, не объявлен исправленным). База: 94e227a2c (2.58.229). Prior 2.58.229 - MOD-ACL-UX-01 M4C C1: «Доступы → Роли» на существующем admin-API (`GET /api/roles/tree`, `/api/roles`, `/api/admins`, `/api/access/param_permissions`) — без новых endpoint'ов/полей/флагов/DDL, схема v48/DDL 0; счётчики ролей и матрицы прав честные: при loading/error/non-global печатается «—»/«...» и текст отказа, а измеренный ноль не выдаётся за отказ и отказ не выдаётся за ноль («0 из 0» больше не появляется); удаление custom-роли заблокировано при любом использовании / неизвестном числе назначений / недоступном списке админов (переименование доступно, серверный DELETE 409 не ослаблен, суперпользователь read-only); 403/503/404 названы по-разному, 404 списка даёт primary «Повторить список» с реальным повтором, 404 дерева — secondary retry без потери выбранной роли; редактор сохраняет объект роли целиком — пустая секция больше не стирает wildcard/section.access/chat_lore (исправление дефекта данных 2.58.228); Playwright e2e 7 viewport + 401/403/404/503 PASS, node 128/131 и Python 320/1 (pre-existing), B1 138/0, B2 92/0, B3 131/131; 18 строк C1 VERIFIED-eligible после независимого ревью (addendum APPROVED_FOR_RELEASE_PREPARATION, F01–F03 resolved), SCN-01 RFL, C2/C3 вне scope. База: 374dc6060 (2.58.228). Prior 2.58.228 - MOD-ACL-UX-01 M4B B3: <Память> - компактная сводка памяти (5 смысловых плиток: активные факты с 24ч/7д окнами, требуют перепроверки, просрочены, убеждения, последнее обновление; техсчётчики в details), QRNG «последний квантовый батч»/«последний откат»/«—» без слова «успех» при откате, 5 ключевых стадий + «Развернуть цепочку →» с полной 8-стадийной цепочкой в аналитике «Опыта»; <Лента опыта/уроков> - живая лента experience/lessons по существующему GET /api/memory/lessons с честными состояниями idle/loading/empty/unavailable, фильтром Всё/Опыт/Уроки, временем последнего успешного ответа и серверным applied; <Уроки> - B3-R1-01: при 503/loading дорожка не утверждает «Уроков пока нет» (неизвестно/загружается + последний успешный ответ), «Уроков пока нет» только после успешного пустого ответа; EB-1: полный timestamp «Последнее обновление» доступен в title/aria; только web/app.js/index.html/app.css + аддитивные facts_* в read-only GET /api/memory/expired-overview + тесты/evidence/tools, без backend/DDL/флагов/маршрутов/storage, схема v48/DDL 0; Reviewer APPROVED_FOR_RELEASE_PREPARATION (B3-R1-01 resolved; 14 строк candidate-bound REVIEW, SCN-01 RFL). База: c8cf54c1a (2.58.227). Prior 2.58.227 - LVS L1 discovery (LVS-L1-07/08/10): частичная карточка каталога NanoGPT без context_length, но с max_output/capabilities/output-полем больше не отбрасывается — реальные поля доезжают до CapacityResult/ModelCapability (аддитивный max_output_source), окно остаётся exact registry либо честной planning-оценкой estimated_unknown, 1M не выдаётся за verified, маршрут L1 остаётся usable без подмены и отключения модели, а полная карточка с окном по-прежнему приоритетнее; без DDL/миграций/флагов/промптов/hot-config/web/handlers, схема v48/DDL 0; Reviewer APPROVED_FOR_RELEASE_PREPARATION (RED 2/5 на базе, GREEN 7/7, mandatory 339/339, смежные capacity 135/135, 5 pre-existing fallback-падений воспроизведены на базе). База: 1cc019ad5 (2.58.226). Prior 2.58.226 - P0-корректива P0-HC (history coverage/temporal evidence/Telegram egress): обычный Direct-вопрос о периоде больше не теряет хронологию — closed-грамматика окна (длительность, вчера/сегодня, локальные день/интервал, даты, bare-единицы) резолвится от turn_as_of в IANA-поясе чата с DST, get_recent_history идёт range-first с точными from/to/available/processed/remaining/has_next/incomplete и честным empty/unresolved без FTS-подмены; в контекст и Writer доезжают реальные sent_at/edited_at/reply-edge с единой UTC-шкалой и легендой, а не created_at; обычный Direct-ответ получает безопасный Telegram-egress: literal-текст остаётся plain, структурный Markdown уходит safe-HTML (escape, link, tag-safe chunking, plain-fallback одного чанка) без второго send-path; без DDL/миграций/флагов/промптов/второго retrieval; схема v48/DDL 0; Reviewer APPROVED_FOR_RELEASE_PREPARATION (delta). База: 1b7d43333 (2.58.225). Prior 2.58.225 - MOD-ACL-UX-01 M4B B2: «Статус» — обзор без псевдо-воронки (6 независимых KPI с окном/scope/снимком), топ-5 причин, последние решения и полный ledger, «Почему сейчас ничего не опубликовано?» с D3-explain двух сущностей и проверка инициативы mock/real; «Последний вызов» — компактный ok/empty/unavailable с latency/error/finish, честной ценой и отдельным image-only; D1 /api/analytics/usage/latest и D3 /api/memory/intel-funnels — аддитивные read-only поля, только web/app.js/index.html/app.css + web/api + тесты/evidence/tools, без backend/DDL/флагов/промптов/storage, схема v48/DDL 0; Reviewer APPROVED_FOR_RELEASE_PREPARATION. Prior 2.58.224 - MOD-ACL-UX-01 M4B B1: «Статус» — пять живых лент в одном виджете (факты/убеждения/парадигмы/эволюция/досье), «Досье» — person-центричная проекция существующего /api/oversight/dossier_feed (не 1:1 дубль), нижняя карточка/тикер, их CSS и мёртвая модель удалены; сетка 3+2 при ≥1280, 2+2+1 при 768–1279, одна лента + tablist ≤767; scroll/pause/resume/detail/provenance общие, aria-selected/roving tabindex/touch 44, смена чата на любой вкладке сбрасывает общий снимок досье/фактов (generation-защита от stale in-flight); только web/app.js/index.html/app.css + тесты/evidence/tools, без backend/API/DDL/флагов/промптов/storage, схема v48/DDL 0; Reviewer APPROVED_FOR_RELEASE_PREPARATION. Prior 2.58.223 - W3/F-1 (MAC-S10-16): журнал различает 503 и disabled — отдельное состояние unavailable с текстом «временно недоступен (503)» и повтором, disabled остаётся off без 503; только web/app.js/index.html + тесты/evidence, без backend/API/DDL/флагов/промптов/storage, схема v48/DDL 0; Reviewer addendum APPROVED_FOR_RELEASE_PREPARATION. Prior 2.58.222 - MOD-ACL-UX-01 M4A W2c + card-height corrective: каталог/страницы модулей — parent chip/owner link, deep links, реальные ширины 1440/1000, opt-in 8/12+4/12 (коллапс 768–1199), touch ≥44, единая подпись «Расширенные системные»; после rollback 2.58.221 — однострочный clamp заголовка карточки (:title сохраняет полный текст), чтобы карточки оставались 132–164 при production-длинах; только web/app.js/index.html/app.css + тесты/evidence, без backend/API/DDL/флагов/промптов/storage, схема v48/DDL 0. База: d03027b1 (2.58.220, content 8e05e9a4). Prior 2.58.220 - Память (VMQ-TIME-03): естественная память без календарного приоритета — старый материал ищется по смыслу и доказательствам, а не по году; base/current anchors не вытесняют старые эпизоды, обоснованный multi-year эпизод может дать третий span, для явного текущего вопроса bounded current-fact leg добирает действующие факты вне top-10 (status/TTL, без recency и календарной квоты), векторная нога остаётся вторичной; без новых store/DDL/флагов/LLM, схема v48/DDL 0. База: 0fce97a14 (2.58.219, content f80cba08). Prior 2.58.219 - Память (VMQ-TIME-09): Статус и Аналитика показывают покрытие годов и исключения по КАЖДОМУ ходу на существующем read-only GET /api/direct/turn-diagnostics — аддитивная проекция уже сохраняемой трассы: `selection.blocks[].years` + `years_present`, `selection.memory_period`, bounded `retrieval[]` (≤6 вызовов по времени без `period_selection`) и `stages.retrieval`; `RetrievalRequest.trace_id` протянут через `_rag_retrieve`/`_build_rag_block`/`_build_old_episodes`, поэтому retrieval-события связываются с ходом; в Статусе — секция «Покрытие годов» после «Здоровья памяти», карточка хода между «Циклом памяти» и «Embeddings», в Аналитике — строки прогонов с Writer-фактами, причинами исключений и списком `retrieve()` с деталями; измеренный ноль (`years_present=true, years=null` → «нет фактов») отличается от отсутствия данных («нет данных»), `excluded_present=false` честно говорит «нет данных», «последний ход» подписан только для хода 1, выбранный ход — «ход N из M», при смене хода старые числа скрываются до ответа (`aria-busy`), кнопки 44 px, 320/390/1280 без overflow; новых endpoint'ов/store/DDL/флагов/промптов/LLM-вызовов нет, `@api_router` 76/63 не менялся (осознанный re-pin L-F11S-1), app.css/app.py/handlers байт-идентичны, aggregate `/api/memory/retrieval-coverage` не вызывается. Схема не меняется (v48, DDL=0), каталог параметров 648/121/119/23, Settings 472. База: e6239230 (2.58.218). Prior 2.58.218 - QRNG-RECOVERY-01, корректива F-01: self-check активации расходует только явно зачисленную партию — reserve_chunk получил аддитивный keyword-only фильтр batch_id (None сохраняет прежний выбор для refill/dream chunk; пустой/потерянный id даёт пустой предикат, а не «любую» партию), _confirm_activation подтверждает активацию только значением из запрошенной партии и отвергает чужую (contract guard), а mca_random_state.activation_batch_id и журнал называют фактически израсходованную партию; при отсутствии значения в целевой партии — честный отказ validation_failed/deposited=false без расхода чужой партии и без ложной активации. Схема не меняется (v48, DDL=0), новых флагов/эндпоинтов/промптов/моделей/агентов/планировщиков нет, каталог параметров 648/121/119/23, Settings 472. База: f68e7631d (2.58.217). Prior 2.58.217 - QRNG-RECOVERY-01: «Случайность» снова честный квантовый источник — партии привязаны к отпечатку действующей конфигурации провайдера (v48: две аддитивные nullable-колонки config_fingerprint/external_ref, идемпотентная миграция 47→48; PostgreSQL DDL 0), резерв не смешивает конфигурации, ручная проверка draft-ключа ничего не зачисляет в рабочий резерв (deposited=false), /api/status сравнивает config_matches вместо утечки отпечатка, проверка/запись ключей — только global admin с cooldown; добавлен публичный LfDR-адаптер (https://lfdr.de/qrng_api/qrng, strict origin, HEX→uint8, независимый breaker, без ключа); селектор провайдера глобальный (random.primary_provider по умолчанию ibm_quantum, random.fallback_enabled, random.fallback_order), детерминированный переход primary→fallback с ограниченным failover и честным deferred без скрытого PRNG (заводской PRNG-откат OFF, снятые значения нормализуются в requires_resolution), per-chat override отклоняется 422, legacy keys.random_quantum_provider скрыт из UI без удаления значения; страница «Модули → Случайность» показывает только ibm_quantum/anu/lfdr, эффективное состояние, резерв, статус, ключи и диагностику, draft-подсказка прямо говорит, что проверка тратит квоту провайдера и не зачисляется в резерв; IBM paid jobs остаются 0 (внешнее ожидание). Схема v48 (PG DDL 0; SQLite 47→48 аддитивно), каталог параметров 648/121/119/23, Settings 472; новых моделей/агентов/планировщиков нет. База: 5046090c7 (2.58.216). Prior 2.58.216 - VOICE-TRANSCRIPTION-RECOVERY-01: расшифровка голосовых и кружков больше не зависает в pending — локальный Bot API и штатный aiogram-транспорт выбираются по фактическому режиму сессии (TELEGRAM_LOCAL сверяется отдельно, расхождение видно WARNING'ом, а не угадывается по функциональному флагу), отказ скачивания несёт стадию и класс (get_file|local_read|cloud_download) и доезжает до терминального failed с сохранением прежнего текста и без повторного pending, пустой облачный файл считается повторяемым обрывом, а протухший pending чекапа назван stale_pending вместо «идёт»; страница «Статус» показывает фактический режим endpoint'а отдельным полем от flags.download_enabled; Writer получает тот же текст идемпотентно (revision не растёт, повтор не пишет память). Схема не меняется (v47, DDL=0); каталог параметров 645, Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, composer не менялся. База: f20645f13 (2.58.215). Prior 2.58.215 - P0-поезд надёжности (L1/Vision/Планировщик): планировщик хода L1 больше не зависит от прежней модели и её скрытых констант — маршрут ноги рассчитывается один раз и неизменно (модель, провайдер, хост endpoint, слот ключа, поле и бюджеты ответа, транспортные таймауты, окно контекста и его уверенность, поддержка reasoning), dedicated-ключ не уходит на чужой endpoint, а окно 1M помечается оценкой, пока предел не подтверждён каталогом; пустой/обрезанный ответ и reasoning-only не выдаются за валидный план — единый нормализатор ответа различает finish_reason, reasoning-only, пустой content и ошибку внутри HTTP 200, бюджет выводится из контракта JSON-плана и возможностей модели с резервом на reasoning (скрытые 15 с/512 больше не универсальный fallback; пустые owner-значения означают наследование политики), за ногу не больше первичной попытки и двух РАЗНЫХ коррекций (бюджет/поле ответа/температура/JSON-ремонт), а 429/5xx/timeout/auth/context не повторяются; итог хода назван одной категорией success|compatibility_repaired|retry_success|provider_fallback|deterministic_fallback|failed и доезжает до существующих plan_meta/Inspector полями finish_reason/provider/endpoint_host/key_slot (R17: только коды/числа/хост). Vision download: единый bytes-транспорт вместо двух копий — локальный Bot API (относительный/контейнерный/host-абсолютный путь с bounded-retry), штатный aiogram-транспорт и облачный fallback под MEDIA_DOWNLOAD_CLOUD_FALLBACK, при этом отказ больше не чёрная дыра: MediaDownloadError несёт стадию (get_file|local_read|cloud_download) и класс (invalid_file_id|missing_local_file|oversized|timeout|network|…), класс доезжает до vision_media-события (error_json), очереди (error_code) и чекапа, временный отказ снова считается breaker-streak, а контентный остаётся стадией validate; облачные запросы не выполняют redirect (3xx = redirect_refused, токен в пути не уходит на чужой хост), TLS-verify не ослабляется, полный путь в WARNING заменён хвостом. Планировщик: блокирующие store-вызовы (claim слота, precheck/acquire/begin_sending/release публикаций) переведены с event loop в worker-thread — измеренный gap цикла на чужом write-lock падает с ~546 мс до ~16 мс при неизменных слотах и CAS; у периодических джоб явный misfire_grace_time вместо заводской 1 с, для hot-настраиваемых интервалов grace клампится к фактическому интервалу (max(1, min(constant, interval))), а summary сначала клеймит все due-чаты и только затем генерирует, поэтому поздний чат не получает ложный missed. Схема не меняется (v47, DDL=0); каталог параметров 645→645 (только описания limits.direct_l1_timeout_seconds/max_output_tokens), Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, composer не менялся. База: ea9f760f (2.58.214). Prior 2.58.214 - MOD-ACL-UX-01 M4A W2b B3: «История» Сводок и Источника случайности на существующем oversight-API (GET /api/oversight/runs?pipeline_type=…&limit=20, global admin; новых API, таблиц и полей нет): прогоны summary / random.uses приходят в тот же presentation-map источника (реальный тип прогонов Summary — summary, строки с pipeline_run_id; компонентные события окна summary.window без pipeline_run_id вкладку не создают; неизвестный source — ни запроса, ни вкладки), строки хранятся по источнику (сводки и случайность не делят стор), одно состояние на scopeKey+moduleId (403 → denied, 503/available:false/enabled:false → off, сеть/парс → error), вкладка рендерится только при ready+rows, 30-с кэш помечен scope+epoch (поздний ответ чужой области не применяется), один существующий лоадер на источник без поллера, деталь строки — существующий deep link #/oversight?view=runs&run_id= только при наличии run_id, «Обзор» без дублей — «Сейчас» + 3–5 событий своего журнала, deep link #/modules/<slug>/history однократно уводит на bare при empty/denied/off, не-владелец получает честный denied без запроса, history никогда не дефолт. Схема не меняется (v47, DDL=0); каталог параметров 645→645, Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, backend/ACL/composer не менялись. База: 34c25d09 (2.58.213). Prior 2.58.213 - MOD-ACL-UX-01 M4A W2b B2: «История» фактчека и «Опыта» на существующих журналах factcheck.temporal.runs / memory.lessons (новых API, таблиц и полей нет): тот же presentation-map источника (неизвестный source — ни запроса, ни вкладки), одно состояние на scopeKey+moduleId (403 → denied, 503/available:false/enabled:false → off, сеть/парс → error), вкладка рендерится только при ready+rows, конверт уроков печатает «уроков: N / state», детали прогона открываются существующей модалкой только по run_id, «Обзор» без дублей — «Сейчас» + 3–5 событий своего источника, deep link #/modules/<slug>/history однократно уводит на bare при empty/denied/off, один существующий лоадер на источник без нового поллера, не-владелец получает честный denied без запроса. Схема не меняется (v47, DDL=0); каталог параметров 645→645, Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, backend/ACL/composer не менялись. База: e070c229 (2.58.212). Prior 2.58.212 - MOD-ACL-UX-01 M4A W2b B1: у «Сна» и «Ностальгии» появилась вкладка «История» на существующих журналах memory.dream.log / memory.nostalgia.log (новых API, таблиц и полей нет): presentation-map источника fail-closed (неизвестный source — ни запроса, ни вкладки), одно состояние на scopeKey+moduleId (idle|loading|ready|empty|denied|off|error; 403 → denied, 503/available:false → off, сеть/парс → error; «0 событий» вместо отказа не печатается), вкладка рендерится только при ready+rows, а 403/503/пусто дают компактный блок «Последние события» в Обзоре; deep link #/modules/<slug>/history показывает «Загружаем историю…» и при empty/denied/off однократно уводит на bare без цикла; память вкладок не теряет history в pending и не выбирает её дефолтом; Обзор без дубля ряда чипов — «Сейчас» + 3–5 событий без повтора строки «Сейчас», «Проверено:» и адресные ссылки; клиентский фильтр по статусу сбрасывается при смене module/tab; смена чата сбрасывает loading-мету покинутого scope и восстанавливает вкладку/refresh без второго поллера; строка журнала ровно 12px на обеих поверхностях (var(--tx-tiny)). Схема не меняется (v47, DDL=0); каталог параметров 645→645, Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, backend/ACL/composer не менялись. База: 9de44231 (2.58.211). Prior 2.58.211 - MOD-ACL-UX-01 M4A W2a: вкладки страницы модуля перестали быть безусловной прокладкой — bare `#/modules/<slug>` открывает запомненную вкладку (память по scope global|chat, только id в одном ключе localStorage, лимит 60, try/catch), иначе живой Обзор (direct/initiative/sleep/experience/vision), иначе «Основные настройки», иначе первый содержательный, иначе Обзор; явный `#/modules/<slug>/<tab>` всегда побеждает и не канонизируется в URL; память пишут ровно три осознанные точки (клик таба/ссылка Обзора, валидный deep link, смена чата — пин текущей вкладки в НОВЫЙ scope, чужие модули не копируются, дефолт не записывается); полоса вкладок доступна с клавиатуры — role=tablist, roving tabindex, ArrowLeft/Right без wrap, Home/End, preventDefault только обработанных клавиш, фокус на активном табе, высота 40 и ровно один aria-current сохранены; «свежесть ≠ активность»: единый helper даёт «Проверено: <checked_at>» в шапке страницы, Обзоре и футере карточки каталога (каталог и страница совпадают), «Последняя активность» — только из last_activity_at провайдера, observed_at нигде не выдаётся за активность, observed=null печатает честное «Измерение не подтверждено». Схема не меняется (v47, DDL=0); каталог параметров 645→645, Settings 472, новых флагов, миграций, промптов, моделей, агентов, эндпоинтов и планировщиков нет, backend/ACL/composer не менялись. База: 4f8d7007 (2.58.210). Prior 2.58.210 - MOD-ACL-UX-01 M4A wave 1: каталог модулей и экраны управления собраны из серверного DTO — 21 видимая карточка (1 скрытая) в пяти группах, единый источник прав/осей/гейтов, карточка пишет только свою область (GLOBAL-тумблер либо CHAT tri-state «Наследовать/Включить/Выключить»); 409-конфликт в карточке — честная строка «Настройка изменилась» с переходом к diff и выбору в workspace, без повторного POST и без ложного «Сохранено»; неизвестное состояние не выдаётся за OFF, тач-цели и полные подписи на 390/320, сетка 4/3/2/1 без потери карточек. Схема не меняется (v47, DDL=0); каталог параметров 645→645, Settings 472, новых флагов, миграций, промптов, моделей, агентов и планировщиков нет. База: 37f6c76f (2.58.209). Prior 2.58.209 - MOD-ACL-UX-01 M2.1: per-chat адаптеры 12 потребителей модулей (checkup, factcheck, search, video_download, voice_transcription, web, youtube, stories, direct chat, initiative) читают существующий канонический per-chat слой (GLOBAL default → CHAT override), продуктовый мастер-AND снят, доступность инструмента в capability и announce совпадает с runtime; инициатива: единый входной гейт `initiative_chat_enabled` (GLOBAL `flags.initiative_enabled` → CHAT `initiative.enabled`, env emergency отдельно), публикация, force-repeat и персона решаются по чату; входной OFF даёт ровно один терминальный исход `initiative_publication_cancelled` (stage=capability:entry, capability_off) без решения и без изменения publish_guard; закрыт тестовый долг, добавлен коммитнутый per-chat due-scan тест. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, миграций, промптов, моделей, агентов и планировщиков нет. База: a3262403 (2.58.208). Prior 2.58.208 - Память (VMQ/MEM-TIME): у get_recent_history появилось явное окно времени time_window (since/until ISO-8601 UTC или last_seconds; последние 2 часа → last_seconds=7200) — период передаётся структурой, а не фразой в query; окно валидируется общим parse_time_window, слишком широкое/кривое отклоняется явно (unsupported), хронология периода читается существующей страницей истории (filter-before-limit), FTS-совпадения фильтруются в SQL до limit, статусы ok|empty_window|no_match|error названы явно, cursor v3 сохраняет окно через страницы, метки времени сообщений рендерятся в одной шкале с явным UTC. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, миграций, промптов, моделей, агентов и планировщиков нет. База: 8e68e48b (2.58.207). Prior 2.58.207 - Корректива SMART-CORRECTIVE-01: чекап (S1-S6, S8) больше не выдаёт транспортную ошибку round-0 за «провайдер не умеет инструменты» — ограниченное продолжение исследования, явный план, приоритет сохранённого промпта чата, rich-Markdown доставка и честный runtime note (F1/F1b/F2); ответ на доставленный отчёт (S7) не теряется молча, частичный запрос считается запросом пользователя, пустые результаты инструментов не выдаются за подтверждённые данные, грант чтения кода выдаётся до телеметрии; транспорт LLM (P0): hot-apply политики без перезапуска, явные model/base приоритетнее неизменённого hot config, заводские 180с на один HTTP-ответ и 360с на одну основную попытку (не дедлайн исследования), видимая группа «Время ответа и защита»; кастомные значения настроек сохраняются. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, миграций, моделей, агентов и планировщиков нет. База: 6a878fec (2.58.206). Prior 2.58.206 - Продакшн-гигиена (P0-PROD-DISK-01): у деплойных бэкапов появился реально исполняемый lifecycle — пул deploy_backup keep=2 (текущий rollback + предыдущий релиз), паттерны pre_deploy_*/predeploy-*/pre_t* покрывают фактические имена, WAL/SHM-компаньоны снимаются вместе со своей копией, пул включён в `manage.py disk cleanup` (dry-run/--apply) и в ежедневный `memory_backup._rotate`; fail-closed при отсутствии свежего daily/safety-бэкапа сохранён. Страница «Статус» классифицирует СУЩЕСТВУЮЩУЮ телеметрию диска порогами 85/90: жёлтый/красный бар, текстовая строка role=status/aria-live, unknown при отсутствии данных. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: bca18c1e (2.58.205). Prior 2.58.205 - Память (VMQ-MEM/TIME Slice D): авторитет «настоящее vs историческое» — только решение L1 (`memory_scope`) и структурный `PeriodIntent.source`; словарная формулировка больше не замещает текущий срез, под `auto` старый материал не вытесняет текущие строки, полный и тонкий срез не режется, историческая выдача доступна через `historical`/`historical_recall`/явный год; трасса несёт policy/replace_allowed/period_skipped/intent_source, L1-карточка — memory_scope; tool-биография добирает свободный конверт (резерв — пол); паритет обычного вопроса удалён (N3 закрыт по построению). Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: 2b419aa2 (2.58.204). Prior 2.58.204 - Память (VMQ-ONTO-01): типизированная семантическая проекция (тип сущности, идентичность UID-first, роль, время смысла) и типизированные отношения (направление, автор, время, provenance, конфликты определений) читаются через существующих владельцев без второго контура, без DDL и без второго поиска; единый retrieval отдаёт bounded-обзор покрытия (независимые периоды, контрпримеры, ограничения, семантические подсказки) только по явному запросу вызывающего, и тот же результат доезжает до живого Writer-bundle и person-overview инструмента; периодный вопрос сохраняет целевой год (строка другого года не занимает слот, отсев назван кодами out_of_target_year/unknown_year), историческая квота ограничена слотами, честный вектор не выдаёт пустую выдачу за покрытие; субъектная хронология и проекция отношений не подмешивают чужого автора и не превращают автора в догадку; M2-обзор включается существующим структурным PeriodIntent (явный год, план historical_recall, историческая политика), а не новым списком слов, и вопрос о текущем состоянии обычного пути не меняет.. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: c97c06e4 (2.58.203). Prior 2.58.203 - Корректива надёжности (SMART-CORRECTIVE-01), дополнение 2: заводская редакция чекапа S6-ACTIVATION фактически доезжает до чатов — метка блока поднята, поэтому новая редакция выпускается под своим отпечатком, а не считается уже применённой и не отбрасывается как повтор; ручной текст чата по-прежнему не перетирается. Фактчек: запросы частей предмета несут предметный анкер материала, поэтому части проверяются по реальному предмету, а не по общим формулировкам. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: 0beed63d (2.58.202). Prior 2.58.202 - Корректива надёжности (SMART-CORRECTIVE-01), дополнение S6: сохранённая ручная редакция чата больше не перетирается заводским cutover — если у адресата есть живая (не retired) ручная ревизия, новая заводская версия записывается в историю, действующий текст чата сохраняется, а причина названа отдельным кодом factory_superseded_manual; заводской override не выдумывается, текст и метки заводских промптов не меняются. Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: 409f4e8a (2.58.201). Prior 2.58.201 - Корректива надёжности (SMART-CORRECTIVE-01): чтение собственного кода продолжается по реальному дереву и не теряет целостность источника (S1/S2); исследование чекапа получает явный план, существенные факты собираются по ёмкости модели, а сохранённый промпт выдаётся по приоритету чата из реестра (S3/S3B/S4/S6); сторож (S5A-S5D): идентичность takeover по задаче и отпечатку вид+задача, наблюдаемость событий и честные счётчики проходов, отказ регистрации инцидента виден явно, область восстановления не расширяется молча; фактчек: склеенный запрос пользователя получает собственный claim-юнит и собственный запрос (SFC-12-09). Схема не меняется (v47, DDL=0); каталог параметров 645→645, новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: 13884daa (2.58.200). Prior 2.58.200 - Надёжность исполнения (SMART-EXECUTION-RELIABILITY-01): единый контракт бюджетов OFF — канонический predicate `budget_gate` и ни один env/legacy/внутренний лимит не включает enforcement при effective OFF; один общий tool-loop без второго цикла; заводские пределы исследования 4/2/6/4/360 сняты (0 = политика не задана), явная операторская политика применяется только при `flags.budgets_enabled=true`; результаты инструментов, памяти, расшифровок, vision, reply/claim и контекста больше не режутся искусственными симв./JSON/legacy-окнами (`FACTCHECK_CONTEXT_TOTAL_CAP=40` удалён); ёмкость неизвестной модели — 1 000 000 как планировочная оценка (прежний аварийный 16384 занижал реальные 128K/1M-модели), подтверждённая ёмкость каталога провайдера приоритетнее; local-first чтение собственного кода и GitHub через существующий SafeFetcher с несколькими A-записями DNS (ложный `destination_blocked` при ротации edge устранён); двухфазная финализация исследования с явным evidence и честной деградацией; остаток SELF-DIAG H1–H5; production-дефекты I1–I6 (события/опыт/инциденты, свежие строки fresh-stream, unmapped reason codes, KNN chat-scope); FACTCHECK-REQUEST-INTEGRITY S13–S17 (предмет фактчека, ресурсы, финализация, доказательства). Схема не меняется (v47, DDL=0); каталог параметров 644→645 (только служебный промпт `prompts.factcheck_subject_system_prompt`, сохранённые настройки не сбрасываются); новых моделей, агентов, планировщиков и флагов нет. База: d20a7f73 (2.58.199). Prior 2.58.199 - Самодиагностика (SELF-DIAG-01), корректива: чекап при провале проверки проводит ограниченное исследование по разрешённым источникам и пишет структурированный diagnostic_research; решение передаётся типизированным diagnostic_decision, продолжение к L2 Writer получает контекст, при недоступности L2 — честная деградация L1 без выдуманного результата; исправлена цепочка adaptive_tool_chain. Продюсер релизного манифеста (.deploy/release.json) и семантика identity: verified только при реальном совпадении deployed SHA с release, иначе честный статус; счётчики journal-errors/Telegram/STT возвращают null/not_checked при отсутствии наблюдений, а не ноль. Память (VMQ): M1 — контракт эпизодов/периодов, ограниченная пересборка и честная водяная метка; NEXT-02 — section-2 period-only FTS и тайминги NEXT-05 (§B исключён). Схема не меняется (v47, DDL=0); новых флагов, настроек, промптов, моделей, агентов и планировщиков нет. База: 23477658 (2.58.198). Prior 2.58.198 - Самодиагностика (SELF-DIAG-01): на СУЩЕСТВУЮЩЕЙ странице «Статус» один read-only снимок фактического состояния процесса/хоста и аналитика существующего события inspect_runtime_called (триггеры, вызовы, доли частичных, стадии, p50/p95, последний успех) — где источника нет, печатается null/measured=false, а не ноль; покрытие измеренного output-enforcement по типам доставки, а не «общий счётчик >= всего»; identity деплоя (release/checkout/upstream/локальная верификация — verified не выдумывается) и одобренный read-only git-коллектор (закрытые наборы команд, shell=False); локальное чтение собственного checkout только при точном совпадении owner/name; секрет-политика и маскирование в чекапе; инструмент prompt_readback — чтение эффективного промпта без правок и без записи, с честным отказом по RBAC; золотой детерминированный набор самопроверки. Схема не меняется (v47, DDL=0); новых промптов, моделей, страниц, агентов и планировщиков нет; каталог параметров 643→644 (flags.self_diag_repo_origin, заводское значение, сохранённые настройки не сбрасываются), добавлены только env-only пределы проб SELF_DIAG_PROBE_* и необязательный ADMINBOT_DEPLOYED_SHA. База: 454727ed (кандидат self-diag/final, docs 8797cd83). Prior 2.58.197 - Инициатива/мемы: в режиме корреляции Inspector отдаёт только запись in-memory кольца композера или честное «не записано» (без предпросмотра, чужого текста и выдуманных этапов); терминальная строка журнала попытки несёт идентичность LLM-вызова (провайдер/модель/слот с причиной или custom_step_hook), источник/редакцию/sha12 промпта и статус/формат/байты Image API без текста; снятие ручного приоритета мем-маркера дописывается в ту же терминальную строку существующего журнала; обзор называет способ попытки по реальному attempt_mode терминальной записи, включая записанное значение automatic (2.58.196 откачен из-за подписи «способ не записан»; исправление — нормализация automatic→auto в обзоре, бэкенд не менялся); гейт image-модуля показан всегда как общий слой; матрица отказа без дублей попыток и RBAC/маскирование проверены. Схема не меняется (v47, DDL=0), новых флагов, настроек, эндпоинтов и промптов нет. База: 6f63e1a6 (2.58.195). Prior 2.58.195 - Инициатива/мемы: терминальная строка попытки удерживается и не теряется, если не записал ни один из двух носителей, и переносится любым экземпляром того же журнала; обзор честно различает устаревшие данные и отсутствие данных, считает вызовы модели и генерации отдельными величинами, печатает длительность шага и ID запроса только из записи (иначе null с причиной); «сгенерировано» считается по доказанной картинке, а не по этапу публикации; публикации получили фильтры по дням/типу/режиму/исходу/причине, пагинацию limit/offset и хранение не более 90 дней. Схема не меняется (v47, DDL=0), новых флагов, настроек, эндпоинтов и промптов нет. База: 6c11fc08 (2.58.194). Prior 2.58.194 - Инициатива/мемы: оплаченное изображение больше не выбрасывается, если в этом процессе нет отправляющего бота (publisher_not_bound) - результат уходит в существующую durable-очередь и доставляется первым штатным проходом с привязанным ботом, а если сохранить не удалось - это сказано прямо (preserved=false); ось доставки называет закрытую без отправки попытку отдельным состоянием "не доставлено" с точной причиной, суточная квота показывает "израсходовано" и "реально отправлено" разными фактами. Время событий обзора печатается в поясе чата, пояс приходит из ответа сервера вместе со своим слоем (чат / общий / заводское значение), штамп снимка помечен как серверный, слои решения каждого гейта названы по отдельности, а живой приоритет ручного /meme сравнивается только с серверным штампом проверки. Схема не меняется (v47, DDL=0), новых флагов и настроек нет. База: 7a7cd0ce (2.58.193). Prior 2.58.193 - Инициатива/мемы: ручной /meme снимает маркер приоритета на всех терминальных путях, метка уникальна для запуска (два /meme в одну секунду не гасят друг друга), отмена даёт одно честное уведомление только при реальном прерывании, а терминальная строка журнала несёт реальный message_id доставленной попытки; шапка обзора инициативы называет настоящее последнее действие из уже загруженных осей (включая случай available:false) и печатает «нет данных» только при подлинной пустоте. Схема не меняется (v47, DDL=0), новых флагов и настроек нет. База: bcc090a3 (2.58.192). Prior 2.58.192 - Инициатива/мемы: связная трасса попытки (12.11.2026): в «Публикациях» и «Диагностике» попытка раскрывается по шагам от выбора механизма до фактической отправки, с остановкой на первом невыполненном этапе; свёрнутая строка журнала печатает только читаемый текст (без служебных кодов), раскрытая трасса показывает коды и причины, длинный текст переносится вместо обрезки, а трасса больше не рисует выдуманные этапы и не принимает ответ чужого чата. Следующая проверка, полученная расчётом (не назначенное расписание), больше не показывается как время запуска; пропуск по суточному лимиту не получает ни времени следующей проверки, ни ярлыка кулдауна. Новых флагов и настроек нет, схема БД остаётся v47 (DDL=0, миграций нет). Откат: a6884ad7 (2.58.191), схема и данные не меняются.

def get_ytdlp_pot_provider() -> str:
    """Прод-хотфикс 30.08.2026: ЕДИНЫЙ источник POT-провайдера
    (bgutil-ytdlp-pot-provider, docker :4416), напр. "bgutil:http".
    Читается из окружения при КАЖДОМ вызове (тесты/reload-friendly).
    Пусто → extractor_args не добавляются. R17: значение НЕ логируется;
    в presence-диагностике используется только факт непустоты.
    Функция, а не поле Settings, чтобы не менять каталог-инвариант
    (435/406/411/90/88/19, Δ=0)."""
    return os.getenv("YTDLP_POT_PROVIDER", "").strip()


def build_ytdlp_base_opts() -> dict:
    """Epic 72 (Section 74.A): общие yt-dlp опции прокси/cookies — ЕДИНЫЙ
    источник для services/youtube_transcript_engine.py и tools/video_downloader.py.
    Пустые настройки → ключи отсутствуют (поведение «без прокси», D142).
    R17: значения НЕ логируются.

    Прод-хотфикс 30.08.2026: POT-провайдер (bgutil-ytdlp-pot-provider, docker
    :4416). Настройка YTDLP_POT_PROVIDER (напр. 'bgutil:http') — при заданной
    в extractor_args youtube добавляются pot_provider + pot_token_background
    (фоновые токены off — блокирующие, чтобы не пропустить бот-чек).
    При отсутствии настройки — ключи НЕ добавляются (старое поведение)."""
    opts: dict = {}
    # 84.23 (D303): HTTP-кэш yt-dlp отключаем — прогресс-бар и ретраи
    # клиентов без него (кэш только копит диск/память; зависимостей нет).
    opts["cachedir"] = False
    # Раунд 10.24 (F16, ADR-1024-17 §9): credentialed-уровень OFF → только
    # публичные ресурсы (cookies/POT/proxy НЕ пробрасываются). Default ON →
    # поведение байт-в-байт прежнее. Значения кредов — только .env (R17).
    if not getattr(settings, "YOUTUBE_CREDENTIALED_LEVEL_ENABLED", True):
        return opts
    proxy = (settings.YOUTUBE_TRANSCRIPT_PROXY_URL or "").strip()
    if proxy:
        opts["proxy"] = proxy
    cookies = (settings.YOUTUBE_COOKIES_FILE or "").strip()
    if cookies:
        opts["cookiefile"] = cookies
    pot = get_ytdlp_pot_provider()
    if pot:
        opts["extractor_args"] = {
            "youtube": {
                "pot_provider": [pot],
                "pot_token_background": ["false"],
            }
        }
    return opts
