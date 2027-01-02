import asyncio
import contextlib
import logging
import os
import signal
import time

import sentry_sdk
from aiogram import Bot, F, types
from aiogram.fsm.storage.memory import MemoryStorage
import uvicorn

from config.settings import settings
from services import hot_config as hot
from services.betterstack_handler import (
    BetterStackHandler,
    token_equals_sentry_public_key,
)
from services.config_cache import ConfigCache
from services.control_service import ControlService
from services.hot_config import set_config_cache
from services.log_ring import SecretMaskFilter as _SecretMaskFilter
from services.log_ring import log_ring as _log_ring_singleton
from services.local_bot_api import (
    build_local_api_session,
    log_bot_api_mode,
    telegram_local_mode_enabled,
)
from services.status_service import status
from services.telegram_update_gate import DurableUpdateDispatcher
from services.uptime_heartbeat import UptimeHeartbeatService
from web.app import create_app
# UI-полировка TMA: Bot для web-api (аватар-прокси / обогащение chat_lore).
from services.web_runtime import set_web_bot
from services.web_runtime import set_summary_generator

# Initialize Sentry error tracking (Better Stack)
sentry_dsn = os.getenv("SENTRY_DSN")
if sentry_dsn:
    sentry_sdk.init(
        dsn=sentry_dsn,
        traces_sample_rate=1.0,
    )
from services.database import DatabaseService
from services import action_grants
from services.scheduler import SchedulerService
from services.media_picker import MediaService
from services.dead_page_relay import DeadPageRelay
from services.common_relay import CommonRelay
from services.mimic_relay import MimicRelay
from services.message_counter import MessageCounterMiddleware

# Handlers
from handlers.kostik import kostik_router
from handlers.alan import alan_router, setup_alan
from handlers.slavik import slavik_router, setup_slavik
from handlers.vasya import vasya_router
from handlers.slava_presence import slava_presence_router, setup_presence
from handlers.alan_greeting import alan_greeting_router
from handlers.dead_page_trigger import dead_page_router, setup_dead_page
from handlers.dead_page_delete import dead_page_delete_router, setup_dead_page_delete
from handlers.war_alert import war_alert_router, setup_war_alert
from handlers.common import common_router, setup_common, setup_common_mimic
from handlers.olya import olya_router, setup_olya
from handlers.admin_commands import admin_commands_router, setup_admin_commands
from handlers.meme_command import meme_command_router, setup_meme_command
from handlers.shop import shop_router, setup_shop
from handlers.shop_avatar import avatar_router, setup_avatar_shop
from handlers.shop_panel import (
    close_legacy_public_windows as _close_legacy_public_windows,
    sweep_shop_windows as _sweep_shop_windows,
    try_pending_session as _try_pending_session,
)
# SHOP-CANCEL-INTENT-01: post-L1 dispatcher. `start` delegates to the existing
# panel checkout; `cancel` stops the buyer's own active session through the
# same effect/directive seam as the panel's active-action stop.
from handlers.shop_service_cancel import (
    execute_service_request as _execute_service_request,
)
from handlers.menu import menu_router
from services.olya_relay import OlyaRelay
from handlers.summary import summary_observer_router, summary_router, setup_summary
from services.llm_client import LLMClient
from services.summary_aliases import (
    AliasResolver,
    LiveAliasView,
    alias_scope_middleware as _alias_scope_middleware,
)
from services.summary_generator import SummaryGenerator
from services.summary_memory import MemoryManager
from services.summary_scheduler import SummarySchedulerService
from services import free_tasks as _free_tasks
from services.memory_backup import MemoryBackupService
from services.memory_maintenance import MemoryMaintenanceService
from services.summary_xml import XmlGroundingBuilder
from services.goodmorning_relay import GoodmorningRelay
from services.goodmorning_scheduler import GoodmorningSchedulerService
from services.bot_commands import setup_bot_commands
from handlers.factcheck import factcheck_router, setup_factcheck
from handlers.search import search_router, setup_search
from services.search_aggregator import SearchAggregator
from services.factcheck_service import FactCheckService
from services.search_service import SearchService
from handlers.youtube import (
    setup_youtube,
    setup_youtube_video_media,
    youtube_router,
)
from handlers.web import web_router, setup_web
from services.web_content_extractor import WebContentExtractor
from services.youtube_transcript_engine import YouTubeTranscriptEngine
from services.youtube_summarizer_service import YoutubeSummarizerService
from services.video_cascade_client import OpenRouterVideoClient
from services.web_summarizer_service import WebSummarizerService
from handlers.checkup import (
    checkup_router,
    setup_checkup,
    setup_checkup_tool_router,
)
from services.checkup_service import CheckupService
from services.system_logs_fetcher import CheckupLogsFetcher
from handlers.direct_chat import direct_chat_router, setup_direct_chat
from services.direct_chat_service import DirectChatService
from services.persistent_throttling import PersistentThrottle
from services.smart_cache import close_smart_cache, get_smart_cache
# B06.1 (ASAP 8 v6.3): per-chat Summary — producer/existence-резолв.
from services.summary_scheduler import (
    summary_any_chat_opted_in,
    summary_emergency_disabled,
)
# ── Epic 66 (D262): локальный Bot API для скачивания >50MB ──
# VISION-DL-FIX: сессия собирается фабрикой `services.local_bot_api`
# (локальная API-база + маппинг пути контейнера на host-каталог bind-mount),
# поэтому прямые импорты AiohttpSession/TelegramAPIServer здесь не нужны.

from handlers.info import info_router, setup_info
from services.info_service import InfoService
from handlers.debug_config import debug_config_router
from tools.video_downloader import VideoDownloader
from handlers.video_download import (
    get_download_cooldown,
    setup_video_download,
    video_download_router,
)

# ── Epic 67: VoiceTranscriber (Section 71) ──
from SmartModule.service import VoiceTranscriber
from handlers.voice_transcription import (
    voice_transcription_router,
    setup_voice_transcription,
)
# ── Раунд 7: Chat Lore v2 (PG-профили чатов) — B5: DI/startup/shutdown ──
from services.chat_lore_store import ChatLoreStore
from services.chat_params_notify import ChatParamsNotify
from services.lore_cache import ChatLoreCache
from services.lore_notify import LoreNotify
from services.lore_runtime import (
    get_lore_cache,
    get_lore_db,
    get_lore_notify,
    get_lore_store,
    set_lore_components,
)
from services.lore_worker import LoreWorker
# ── Раунд 10.23 (F4 dynamic-anticliche-cache, ADR-1023-4): недельный воркер
#    динамического анти-клише кэша (PG-таблица anticliche_cache).
from services.anticliche_worker import (
    AntiClicheWorker,
    set_runtime_worker as set_anticliche_worker,
)
from services import anticliche_cache
from handlers.chat_lifecycle import (chat_lifecycle_router,
                                     chat_profile_fallback_middleware,
                                     setup_chat_lifecycle)
# ── Раунд 9: DreamWorker («сон», beliefs) — вне summary-гейта (T-824/T-825)
from services.dream_worker import DreamWorker
# ── Раунд 9: NostalgiaWorker (слой B ностальгии, T-827/E2)
from services.nostalgia_worker import NostalgiaWorker
# ── Раунд 9 (AGI Memory, T-828/F1, spec §3.6.1/Q2): RelationsService —
#    ленивый пересчёт users_meta + manual-мерж из PG (инжект B4/web-api F2)
from services.user_relations import RelationsService

log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
formatter = logging.Formatter(log_format)

console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)
# Раунд 10.23 (F5, review iter1 Finding 1): маскировка секретов на КОНСОЛЬНОМ
# обработчике (stdout → systemd journald). Раньше sanitize был только в
# LogRing/BetterStack → URL с ключом из httpx-INFO уходил в журнал открытым.
console_handler.addFilter(_SecretMaskFilter())

# ── Раунд 4 (T-706, spec 3.1.6, FR-B5): собственный BetterStackHandler вместо
# logtail-python 0.4.0 (тихие потери: Queue-Full → dropcount без лога, ошибки
# только print в flusher). Чтение токена: строго LOGTAIL_SOURCE_TOKEN — один
# токен общий для BetterStack Errors и Logs. Формат фрейма — logtail-совместимый
# (3.1.2).
# Раунд 10.18 (F1, ADR-1018-1 D2/D3): хост ОБЯЗАТЕЛЕН и берётся из env
# BETTERSTACK_HOST (US-кластер проекта). Неявный EU-дефолт запрещён: без
# хоста хендлер НЕ создаём (fail-safe — лучше без логов, чем 401 в чужой
# регион). BETTERSTACK_SOURCE_TOKEN НЕ читается (устаревшее имя).
# Раунд 10.19 (F1, ADR-1019-1, AMEND ADR-1018-1 D2/D4): ingest-контракт —
# POST https://{host} + Authorization: Bearer (токен НЕ в path). На unified US
# Source Token побайтово совпадает с public key SENTRY_DSN — это НОРМА
# (диагностика ниже — DEBUG, не WARNING).
betterstack_token = os.getenv("LOGTAIL_SOURCE_TOKEN")
betterstack_host = (os.getenv("BETTERSTACK_HOST") or "").strip()
handlers = [console_handler]
if betterstack_token and betterstack_host:
    handlers.append(BetterStackHandler(source_token=betterstack_token,
                                       host=betterstack_host,
                                       level=logging.INFO))

logging.basicConfig(level=logging.INFO, handlers=handlers)

# ── Раунд 4 (T-707, spec FR-B4): aiogram.event логирует КАЖДЫЙ апдейт на INFO
# («Update id=… is/not handled», aiogram 3.31 dispatcher.py:174-185) → спам в
# панели BetterStack. WARNING/ERROR-событий в этом логгере нет — ничего
# полезного не теряется. Уровень root INFO сохраняется.
logging.getLogger("aiogram.event").setLevel(logging.WARNING)
# Раунд 10.23 (F5, review iter1 Finding 1): httpx на INFO печатает полный URL
# запроса (в GET-режиме мог бы содержать ключ) — глушим до WARNING.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# ── Epic 85 (84.11.1, T-628): in-memory ring-buffer логов для /api/status/logs.
# На root-logger рядом с basicConfig; маскировка секретов в emit (R17).
# ВАЖНО (фикс 2026-09-03): подключаем МОДУЛЬНЫЙ синглтон services.log_ring.log_ring
# (routes/status_service читают get_log_ring() — тот же объект); ранее здесь
# создавался НОВЫЙ LogRingHandler(), а API читал пустой синглтон → «логи пустые».
_log_ring_singleton.setLevel(logging.DEBUG)
logging.getLogger().addHandler(_log_ring_singleton)
log_ring_handler = _log_ring_singleton

# ── Раунд 4 (3.1.6/3.1.8, T-706): стартовая диагностика BetterStack. Маркер
# пишется ПОСЛЕ подключения log_ring (выше) — виден и в journald, и в
# /api/status/logs («слушает ли хендлер», аналог T-700). Первым событием маркер
# уходит и в панель BetterStack (live-проверка). Токен НЕ логируется — только
# token_len (R17/NFR-3). Счётчики/журнал ошибок — в самом хендлере.
if betterstack_token and betterstack_host:
    # R17: хост — не секрет; токен НЕ логируется вообще — только длина
    # (R17/NFR-3). Ранее печатались последние 4 символа — противоречило
    # комментарию R17, убрано полностью (D9/R10.18).
    logger.info(
        "[betterstack] attached | host=%s | token_len=%d | "
        "from=LOGTAIL_SOURCE_TOKEN",
        betterstack_host, len(betterstack_token))
    if token_equals_sentry_public_key(betterstack_token,
                                      os.getenv("SENTRY_DSN")):
        # ADR-1019-1 D4 (AMEND ADR-1018-1 D4): на унифицированных US-кластерах
        # Source Token Telemetry побайтово совпадает с Sentry public key — это
        # НОРМА. Тревоги нет: только DEBUG-диагностика (R17: без значений).
        logger.debug(
            "[betterstack] token matches SENTRY_DSN public key "
            "(normal on unified US clusters)")
elif betterstack_token and not betterstack_host:
    # R10.18-6 (fail-safe): хендлер не создан из-за отсутствия хоста —
    # это ЯВНАЯ деградация мониторинга (логи в панель НЕ уходят), а не
    # рядовое событие → ERROR, чтобы потеря была видна в journald/логах.
    logger.error(
        "[betterstack] disabled (no BETTERSTACK_HOST) — логи НЕ отправляются "
        "в панель; задайте US-хост в .env и перезапустите бота")
else:
    logger.warning(
        "[betterstack] disabled (no token/host) — логи НЕ отправляются "
        "в панель")

# P0 voice-transcription recovery (18.11.2026): endpoint Bot API выбирается
# ИНФРАСТРУКТУРНОЙ конфигурацией (`TELEGRAM_LOCAL` — тот же рубильник, что у
# контейнера telegram-bot-api), а НЕ функциональным `flags.download_enabled`.
# Горячее включение/выключение модуля не пересоздаёт `Bot.session` и не может
# молча развести «контейнер local / приложение cloud». Cloud-режим — прежний
# штатный `Bot(token=...)`; расхождение фактической сессии и env фиксируется
# явным WARNING в `log_bot_api_mode`.
if telegram_local_mode_enabled():
    # VISION-DL-FIX (ACCEPTANCE-92C): локальный Bot API отдаёт в getFile
    # АБСОЛЮТНЫЙ путь контейнера (`/var/lib/telegram-bot-api/<token>/…`), а
    # aiogram при is_local=True читает этот путь с ФС ХОСТА → FileNotFoundError
    # (все vision-джобы падали на stage=download). Сессия строится общей
    # фабрикой: локальная API-база + маппинг пути контейнера на host-каталог
    # bind-mount (`TELEGRAM_API_FILES_DIR`) — без облака и без HTTP-скачивания
    # (HTTP-эндпоинт локального сервера в --local не обслуживается: 404).
    from services.local_bot_api import build_local_api_session
    bot = Bot(
        token=settings.API_TOKEN,
        session=build_local_api_session(settings.LOCAL_BOT_API_URL),
    )
else:
    bot = Bot(token=settings.API_TOKEN)
log_bot_api_mode(bot)
dp = DurableUpdateDispatcher(storage=MemoryStorage())

# SmartModule (Epic 24) — module-level refs for on_shutdown
_summary_service = None
_llm_client = None
# Goodmorning (Epic 30) — module-level ref for on_shutdown
_goodmorning_scheduler = None
# SmartModule FactCheck + SmartSearch (Epic 33) — module-level ref for on_shutdown
_search_aggregator = None
# SmartModule YouTube + Web (Epic 37) — module-level ref for on_shutdown
_web_extractor = None
# SmartModule Checkup (Epic 42) — module-level ref for on_shutdown
_checkup_fetcher = None
# Memory backup (Epic 60, Section 64.3, T-464) — module-level ref for on_shutdown
_memory_backup_service = None
# Memory maintenance (Epic 60, Section 66.2/66.11, T-480/T-489) — merge+review
_memory_maintenance_service = None
# Uptime heartbeat (Epic 85, 84.11.3, T-630) — module-level ref for on_shutdown
_uptime_heartbeat = None
# Раунд 3 (T-688): ОБЩИЙ VideoDownloader — создаётся в summary-блоке (0e
# ссылочные ветки НЕ гейтятся flags.download_enabled), переиспользуется
# роутером 4e «скачай» (один глобальный лок скачивания на процесс).
_shared_video_downloader = None
# Раунд 7 (chat-lore-management-v2) — refs for on_shutdown: NOTIFY-слушатель
# и авто-воркер лора чатов (PG-профили; B5).
_lore_notify = None
_lore_worker = None
# Раунд 9 (AGI Memory, T-824/T-825) — refs for on_shutdown: DreamWorker
# («сон», beliefs из повторяющихся фактов; SQLite-состояние).
_dream_worker = None
# Раунд 9 (AGI Memory, T-827/E2) — refs for on_shutdown: NostalgiaWorker
# (слой B ностальгии; SQLite-состояние + bot для отправок).
_nostalgia_worker = None
# Раунд 9 (AGI Memory, T-828/F1) — refs: RelationsService (runtime-компонент
# для web-api relations и инжекта <user_relations>).
_relations_service = None
# Раунд 10.23 (F4) — ref для on_shutdown: недельный воркер анти-клише.
_anticliche_worker = None
# MCA-19 (round 10.43) — ref для on_shutdown: единый vision-планировщик.
_vision_worker = None
# INC-FIX-RESIDUAL (17.10.2026) — ref для on_shutdown: runtime-SQLite
# (`DatabaseService` из `on_startup`). Без явного закрытия его aiosqlite
# worker-thread (не демон) не даёт процессу выйти после graceful-фаз →
# SIGKILL по TimeoutStopSec (см. `_close_runtime_sqlite_db`).
_runtime_sqlite_db = None
# MODERATION-MTPROTO-IDENTITY-01 — supplementary MTProto read source and the
# canonical identity/membership directory (refs for on_shutdown).
_mtproto_identity = None
_participant_directory = None
# F-STALL-01 — ref для on_shutdown: bounded loop-lag watchdog (наблюдаемость;
# продуктовое поведение не меняет, см. `services/loop_lag_watchdog.py`).
_loop_lag_watchdog = None
# EPIC-SHOP-01 — ref на refund-outbox worker (graceful cancel в on_shutdown).
_shop_refund_task = None
_shop_store_ref = None
# SHOP-INTERFACE-LIFECYCLE-01: durable panel checkout drafts (schema v58).
_shop_panel_store_ref = None
# EPIC-SHOP-01 — consumer очереди shop_order_execute (durable effects).
_shop_execute_worker = None
# EPIC-LIVING-PERSONALITY §7/§8.1 — durable native-vote lifecycle.
_shop_vote_worker = None
_shop_vote_store_ref = None
# ── SHOP-AVATAR-SLICE (EPIC-LIVING-PERSONALITY §8.2-8.3) — begin ────────────
# Durable avatar store/restore lifecycle; no second worker or scheduler.
_avatar_store_ref = None
_avatar_lifecycle_ref = None
# ── SHOP-AVATAR-SLICE — end ─────────────────────────────────────────────────


SHOP_REFUND_INTERVAL_SECONDS = 300.0
SHOP_RECONCILE_INTERVAL_SECONDS = 86400.0


async def _shop_worker_loop(store, orders, refund_api, service) -> None:
    """Durable refund-outbox + суточная read-only сверка Stars.

    Цикл не падает наружу: ошибка сети/БД логируется и повторяется на
    следующем интервале; секрет и charge_id в лог не попадают.
    """
    from services.shop_store import reconcile_refunds_async

    last_reconcile: float | None = None
    legacy_windows_closed = False
    while True:
        # Existing registered public windows are closed once at startup; new
        # private/ephemeral deliveries are not touched.
        if not legacy_windows_closed:
            try:
                closed = await _close_legacy_public_windows()
                if closed.get("closed") or closed.get("keyboard_removed"):
                    logger.info("[shop] legacy public windows closed | %s",
                                closed)
            except Exception:      # noqa: BLE001 — maintenance stays alive
                logger.warning("[shop] legacy window close failed",
                               exc_info=True)
            legacy_windows_closed = True
        # ── SHOP-WINDOW-LIFECYCLE-02: idle visual windows are cleaned on the
        # existing maintenance cycle; durable drafts keep their own lifetime.
        try:
            cleaned = await _sweep_shop_windows()
            if cleaned.get("retired") or cleaned.get("deferred") \
                    or cleaned.get("retried") or cleaned.get("done"):
                logger.info("[shop] window cleanup | %s", cleaned)
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.warning("[shop] window cleanup failed", exc_info=True)
        # ── SHOP-AVATAR-SLICE: expiry restore on the existing maintenance
        # cycle (no second scheduler). ──────────────────────────────────────
        lifecycle = _avatar_lifecycle_ref
        if lifecycle is not None:
            try:
                restored = await lifecycle.sweep()
                if restored:
                    logger.info("[avatar] lifecycle restored | results=%s",
                                restored)
            except Exception:      # noqa: BLE001 — maintenance stays alive
                logger.warning("[avatar] lifecycle sweep failed", exc_info=True)
        try:
            results = await reconcile_refunds_async(
                store, orders, refund_api, star_port=service.bot)
            if results:
                logger.info("[shop] refund outbox processed | results=%s",
                            results)
        except Exception:      # noqa: BLE001 — worker не должен умирать
            logger.warning("[shop] refund outbox cycle failed", exc_info=True)
        loop_time = asyncio.get_running_loop().time()
        if (last_reconcile is None
                or loop_time - last_reconcile >= SHOP_RECONCILE_INTERVAL_SECONDS):
            if service.payload_secret is not None:
                try:
                    report = await service.reconcile_star_transactions()
                    logger.info("[shop] star reconciliation | %s",
                                report.summary_text())
                except Exception:      # noqa: BLE001 — диагностика не критична
                    logger.warning("[shop] star reconciliation failed",
                                   exc_info=True)
            last_reconcile = loop_time
        await asyncio.sleep(SHOP_REFUND_INTERVAL_SECONDS)


async def _stop_shop_worker() -> None:
    global _shop_refund_task, _shop_store_ref, _shop_execute_worker
    global _shop_vote_worker, _shop_vote_store_ref, _shop_panel_store_ref
    global _avatar_store_ref, _avatar_lifecycle_ref
    panel_store, _shop_panel_store_ref = _shop_panel_store_ref, None
    if panel_store is not None:
        try:
            panel_store.close()
        except Exception:      # noqa: BLE001 — shutdown не должен падать
            logger.warning("[shop] panel draft store close failed",
                           exc_info=True)
    vote_worker, _shop_vote_worker = _shop_vote_worker, None
    if vote_worker is not None:
        try:
            await vote_worker.stop()
        except Exception:      # noqa: BLE001 — shutdown не должен падать
            logger.warning("[shop] vote lifecycle stop failed", exc_info=True)
    vote_store, _shop_vote_store_ref = _shop_vote_store_ref, None
    if vote_store is not None:
        try:
            vote_store.close()
        except Exception:      # noqa: BLE001 — shutdown не должен падать
            logger.warning("[shop] vote store close failed", exc_info=True)
    worker, _shop_execute_worker = _shop_execute_worker, None
    if worker is not None:
        try:
            await worker.stop()
        except Exception:      # noqa: BLE001 — shutdown не должен падать
            logger.warning("[shop] execute worker stop failed", exc_info=True)
    task, _shop_refund_task = _shop_refund_task, None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    store, _shop_store_ref = _shop_store_ref, None
    if store is not None:
        try:
            store.close()
        except Exception:      # noqa: BLE001 — shutdown не должен падать
            logger.warning("[shop] store close failed", exc_info=True)
    # ── SHOP-AVATAR-SLICE — begin ──────────────────────────────────────────
    _avatar_lifecycle_ref = None
    avatar_store, _avatar_store_ref = _avatar_store_ref, None
    if avatar_store is not None:
        try:
            avatar_store.close()
        except Exception:      # noqa: BLE001
            logger.warning("[avatar] store close failed", exc_info=True)
    # ── SHOP-AVATAR-SLICE — end ────────────────────────────────────────────


async def on_startup():
    """Initialize DB, scheduler, and wire dependencies.

    Возвращает созданный `MemoryManager` — единственный инстанс процесса:
    `main()` передаёт его в web-приложение (гибридный поиск памяти).
    """
    global _runtime_sqlite_db, _loop_lag_watchdog, _shop_refund_task, _shop_store_ref
    global _avatar_store_ref, _avatar_lifecycle_ref
    global _shop_execute_worker, _shop_panel_store_ref
    # ── F-STALL-01: сторож задержек event loop. Только наблюдение: при лаге
    # снимает стеки всех потоков в одну WARNING-запись (антифлуд). Выключен
    # при LOOP_LAG_WARN_S=0; любая ошибка — fail-open, старт не роняем.
    try:
        from services.loop_lag_watchdog import start_from_env
        _loop_lag_watchdog = start_from_env()
    except Exception:
        logger.warning("[loop_lag] watchdog start failed — fail-open",
                       exc_info=True)
    db = DatabaseService(settings.DB_PATH)
    # INC-FIX-RESIDUAL: ref сразу (даже если initialize() упадёт) — соединение
    # обязан закрыть on_shutdown, иначе процесс не выйдет (не-демон-thread).
    _runtime_sqlite_db = db
    await db.initialize()
    try:
        from services import chat_links as _chat_links
        await _chat_links.ensure_schema(db)
    except Exception:
        logger.warning("[chat-links] schema ensure failed — fail-open",
                       exc_info=True)
    logger.info("Database initialized")
    # F8: the action-control (emergency stop) route gets its SQLite database
    # from an explicit binding, not from an unrelated fail-open lore runtime
    # slot. Unbound => the route fails closed (503).
    action_grants.set_control_db(db)

    # ── ASAP-3.2 (T-4198, ADR-1028-5 D5): durable media jobs — SQLite db
    # для `task_jobs` (REUSE v14, ΔDDL=0) + restart recovery (§30): известный
    # provider job ID → resume polling; sync-only → честный
    # `unknown_after_disconnect`; автоматический платный retry запрещён.
    from services import media_execution
    media_execution.bind_db(db)
    try:
        recovery = await media_execution.recover_media_jobs(db)
        logger.info("[media] jobs recovery | %s", recovery)
    except Exception:
        logger.warning("[media] jobs recovery failed — fail-open",
                       exc_info=True)

    # ── mca-10a (ADR-1028-14 D1/D2/D4, T-4968): RandomSource — bind db +
    # один refill/активация при старте (K1–K3 ON, key_present, запас <
    # watermark; singleflight через task_jobs). Fail-open: ошибка не роняет
    # старт; K1 OFF → no-op (паритет 2.58.57, таблицы v27 инертны).
    try:
        from services import mca_random_source
        mca_random_source.bind_db(db)
        _random_state = await mca_random_source.startup()
        logger.info("[random_source] startup | %s", _random_state)
    except Exception:
        logger.warning("[random_source] startup failed — fail-open",
                       exc_info=True)

    # ── ASAP-3.2 (T-4220, ADR-1028-5 D14, §98–§99): seed `Медведь Press` —
    # инвариант установки, НЕ ручное deployment-действие: первый install →
    # создаёт профиль/asset'ы; повторный deploy → no-op; отредактированный
    # владельцем стиль НЕ перезатирается; удалённый владельцем НЕ
    # воскрешается; прерванный seed → `COVER_STYLE_SEED_INCOMPLETE`.
    # Fail-open: PG недоступен → WARNING, старт бота не роняем.
    try:
        _cache = hot.get_config_cache()
        _pg = _cache.pg if _cache is not None else None
        if _pg is not None and getattr(_pg, "pool", None) is not None:
            from services.cover_style_registry import seed_seeded_style
            seeded = await seed_seeded_style(_pg)
            logger.info("[cover_styles] seed ensure | profile=%s",
                        (seeded or {}).get("profile_id", "none"))
    except Exception:
        logger.warning("[cover_styles] seed ensure failed — fail-open",
                       exc_info=True)

    # ── Раунд 5 (3.2.3/4.6.3, T-733): идемпотентный инжект лора чата
    # (экспорт-конференция 2661910336 → runtime chat_id -1002661910336;
    # protected_facts chat-level + graph_facts user_memory + FTS).
    # Миграция v6 уже применена в db.initialize() — инжект после неё безопасен.
    # БЕЗУСЛОВЕН (вне summary-гейта): лор ставится при любом флаге. Fail-open:
    # ошибка → WARNING, старт бота НЕ роняем (вторая гарантия после DevOps T-743).
    from services.chat_lore import ensure_chat_lore
    try:
        result = await ensure_chat_lore(db)
        logger.info("[chat_lore] startup ensure | %s", result)
    except Exception:  # fail-open: старт не роняем
        logger.warning("[chat_lore] startup ensure failed", exc_info=True)

    # ── Раунд 7 (chat-lore-management-v2, T-773/T-774, B3/B4): PG-лор чатов.
    # Store/Cache/NOTIFY-слушатель — ДО summary-блока (инжект direct_chat
    # получает ChatLoreCache из runtime). Fail-open (NFR-2): PG недоступен →
    # WARNING, бот жив на settings-дефолтах; компоненты не установлены →
    # ровно старое поведение (SQLite-легаси-лор).
    global _lore_notify
    pg = hot.get_config_cache()
    pg = pg.pg if pg is not None else None
    if pg is not None and getattr(pg, "dsn", None):
        try:
            lore_store = ChatLoreStore(pg)
            lore_cache = ChatLoreCache(lore_store)
            _lore_notify = LoreNotify(lore_cache, dsn=pg.dsn)
            asyncio.create_task(_lore_notify.start())
            # runtime доступен с этого момента: API-роуты web/api/chat_lore.py
            # и инжект direct_chat (в summary-блоке ниже) читают компоненты
            # из services.lore_runtime (B5).
            set_lore_components(store=lore_store, cache=lore_cache,
                                notify=_lore_notify)
            logger.info(
                "[lore] store/cache/notify initialized (LISTEN lore_updated)")
        except Exception:
            logger.warning(
                "[lore] store/cache/notify init failed — fail-open (старое "
                "поведение инжекта)", exc_info=True)
    else:
        logger.warning(
            "[lore] PostgreSQL недоступен — PG-лор выключен (fail-open, "
            "SQLite-легаси активен)")

    # Раунд 3 (3.1, T-687): ленивая TTL-чистка каталога временных публикаций
    # при старте (NFR-2: каталог не копится). Файлы сами протухнут по mtime,
    # но после долгого простоя остатки убираем сразу.
    from services import media_share
    try:
        await asyncio.to_thread(media_share.cleanup_expired)
    except Exception:
        logger.warning("[media_share] startup cleanup failed", exc_info=True)

    # Create relay and scheduler
    relay = DeadPageRelay(bot, db, MediaService(media_base=hot.get("reactions.dead_page_dir", settings.DEAD_PAGE_DIR)))
    scheduler = SchedulerService(relay=relay, target_user_id=hot.get("reactions.slavik_user_id", settings.SLAVIK_USER_ID))
    logger.info("DeadPageRelay and Scheduler created")

    # Inject dependencies
    setup_presence(db, scheduler)
    setup_dead_page(relay, db)
    setup_alan(db)
    setup_admin_commands(relay)
    setup_war_alert()
    setup_slavik(db)  # F6: Slavic photo counter (Epic 12)
    
    common_relay = CommonRelay(
        bot,
        cooldown_seconds=hot.get("limits.common_cooldown", settings.COMMON_COOLDOWN),
        danger_cooldown_seconds=hot.get("limits.danger_cooldown", settings.DANGER_COOLDOWN),
        selfdev_cooldown_seconds=hot.get("limits.selfdev_cooldown", settings.SELFDEV_COOLDOWN),
        work_cooldown_seconds=hot.get("limits.work_cooldown", settings.WORK_COOLDOWN),
    )
    setup_common(common_relay)
    logger.info("Common Service (Epic 15) initialized")

    mimic_relay = MimicRelay(
        min_words=hot.get("limits.mimic_min_words", settings.MIMIC_MIN_WORDS),
        cooldown_seconds=hot.get("limits.mimic_cooldown", settings.MIMIC_COOLDOWN),
    )
    setup_common_mimic(mimic_relay)
    logger.info("Mimic Service (Epic 18) initialized")
    
    # Attach GIF counter middleware to slavik router
    slavik_router.message.middleware(MessageCounterMiddleware(db))

    # Start background scheduler
    asyncio.create_task(scheduler.run())
    logger.info("Scheduler started")

    # ── SmartModule: общий bootstrap (Epic 24 → ASAP 8 F5, ТЗ §18H(2)) ──
    # LLM-клиент, aliases и память — ОБЩАЯ инфраструктура (Direct/Search/
    # Factcheck/Web/Checkup/YouTube/Voice и фоновые воркеры), а не
    # собственность Summary: инициализируются ВСЕГДА, чтобы старт с
    # выключенным Summary не убивал unrelated-модули (§18H(5)). Summary-
    # собственный контур (генератор + планировщик) — под своим флагом ниже;
    # каждый фича-гейт проверяется на своей границе исполнения (роутеры 0a–0i
    # регистрируются безусловно, runtime-гейты — в handlers).
    global _summary_service, _llm_client
    _llm_client = LLMClient(
        hot.get("models.llm_base_url", settings.LLM_BASE_URL),
        hot.get("keys.llm_api_key", settings.LLM_API_KEY),
        hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
        hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
        # Раунд 10.12 (ADR-1012-1 D1, OD-1): embed-путь развязан от чата.
        embed_base_url=hot.get("models.embedding_base_url",
                               settings.EMBEDDING_BASE_URL),
        embed_api_key=hot.get("keys.embedding_api_key",
                              settings.EMBEDDING_API_KEY),
    )
    try:
        from services.llm_client import set_default_chat_llm
        set_default_chat_llm(_llm_client)
    except Exception:      # pragma: no cover — wire helper must not break startup
        pass
    aliases = AliasResolver(hot.get("limits.summary_aliases", settings.SUMMARY_ALIASES))
    # ASAP 3 Corrective §4.4: стабильный DI-объект делегирует действующему
    # per-chat резолверу хода (contextvar); стартовый снапшот — только
    # fallback нечатовых путей. Live-apply без рестарта и без утечки между
    # параллельными чатами.
    aliases = LiveAliasView(aliases)
    # Epic 60 (66.9, T-487): aliases → MemoryManager (привязка фактов к
    # людям по алиасам: канон-имена в фактах/узлах → карточки /persona).
    memory = MemoryManager(db, _llm_client, aliases=aliases)
    vec_ok = await memory.initialize()
    logger.info(
        "SmartModule: sqlite-vec %s",
        "available" if vec_ok else "UNAVAILABLE — FTS5 fallback (R3)",
    )
    xml_builder = XmlGroundingBuilder()

    # ── INC-SUMMARY-01 (17.10.2026): startup-recovery нетерминальных
    # Summary-ранов (финализатор орфанов убитого/упавшего процесса).
    await _recover_orphan_summary_runs(db)

    # B06.1 (ASAP 8 v6.3): producer стартует при global ON, ИЛИ при
    # выключенном global default, если есть ЯВНЫЙ chat=ON override
    # (per-chat Summary operable). Emergency env-рубильник важнее UI.
    # Условие СОХРАНЯЕТ канон §18H(2): Summary-контур остаётся под своим
    # флагом (flags.summary_enabled в выражении), bootstrap ≠ фича.
    if ((
        hot.get("flags.summary_enabled", settings.SUMMARY_ENABLED)
        and not summary_emergency_disabled()
    ) or (not summary_emergency_disabled()
          and await summary_any_chat_opted_in(pg=pg.pg if pg else None))):
        generator = SummaryGenerator(memory, xml_builder, _llm_client, bot, aliases)
        # S9 (ADR-1026-8 D1): dry-run тест-контур «Тестирование» (§113) берёт
        # генератор из runtime-держателя (read-only окно + run_l1/run_l2).
        set_summary_generator(generator)
        setup_summary(generator, db, aliases, bot.id)
        _summary_service = SummarySchedulerService(generator, db)
        _summary_service.start()  # BEFORE dp.start_polling (RESEARCH §c)
        logger.info("SmartModule Summary (Epic 24) initialized (per-chat local slots 00/06/12/18 via ChatClock, UR-C-SCHED)")
    else:
        logger.info(
            "SmartModule Summary disabled (SUMMARY_ENABLED=False) — "
            "общие сервисы инициализированы (F5: bootstrap ≠ фича)")

    # ── SmartModule: FactCheck + SmartSearch (Epic 33) — общий DI ──
    global _search_aggregator
    _search_aggregator = SearchAggregator()                 # ленивый httpx-клиент
    _search_aggregator.log_config()                         # D104: WARNING-и пустых ключей
    # 10.20 (БЛОК 6.2, ADR-1020-5 п.1, T-1907): setup_factcheck перенесён
    # НИЖЕ сборки _tool_router — FactCheckService получает ToolRouter
    # аддитивным DI-kwarg (только kwargs; порядок роутеров не меняется).
    setup_search(SearchService(_search_aggregator, _llm_client, memory=memory), db)
    logger.info("SmartModule SmartSearch (Epic 33) initialized "
                "(FactCheck — после сборки ToolRouter)")

    # ── SmartModule: YouTube + Web (Epic 37) — общий DI ──
    global _web_extractor
    youtube_engine = YouTubeTranscriptEngine()
    _web_extractor = WebContentExtractor()
    _web_extractor.log_config()                         # WARNING пустых ключей (D104)
    # Bugfix 04.09.2026 (Часть 1): ЕДИНЫЙ инстанс VoiceTranscriber —
    # общий asyncio.Semaphore (D295) для голосовых/кружочков (0i) и
    # нативных TG-видео (медиа-ветка 0e). Инстанс создаётся в общем bootstrap
    # независимо от enable_voice_transcription (ключи пусты → стратегии skip);
    # поведение voice-роутера не меняется. Порядок регистрации роутеров ниже
    # НЕ трогаем.
    voice_service = VoiceTranscriber(
        max_concurrency=hot.get("models.groq_max_concurrency",
                                settings.GROQ_MAX_CONCURRENCY))
    # Раунд 3 (T-688): общий VideoDownloader для ссылочных веток 0e
    # (прямые ссылки/платформы) и роутера 4e «скачай» — лёгкий, клиенты
    # ленивые (D261); лок скачивания один на процесс (гонок нет).
    global _shared_video_downloader
    _shared_video_downloader = VideoDownloader(
        settings.COBALT_API_URL, settings.DOWNLOAD_DIR)
    setup_youtube_video_media(voice_service, db, aliases, memory, bot.id,
                              downloader=_shared_video_downloader)
    # Раунд 3 (3.7/C2, T-697): backfill expires_at существующих
    # bot_direct_reply-фактов без TTL (идемпотентно; NULL-строк больше
    # нет после первого старта). Fail-open.
    try:
        await memory.backfill_direct_reply_ttl()
    except Exception:
        logger.warning("[graphrag] bot_direct_reply backfill skipped",
                       exc_info=True)
    # Эпик 04.09.2026 (3.2): видео-каскад L1/L2 (мультимодальный OpenRouter
    # video_url). Ключ пуст → video_client.available=False → ровно старое
    # поведение (субтитры), WARNING в каскаде.
    # Раунд 10.15 (F8, T-1615): инстанс сохраняется для tool-сета
    # (инструмент summarize_video).
    youtube_service = YoutubeSummarizerService(
        youtube_engine, _llm_client, memory=memory,
        video_client=OpenRouterVideoClient())
    setup_youtube(youtube_service, db)
    setup_web(WebSummarizerService(_web_extractor, _llm_client, memory=memory), db)
    logger.info("SmartModule YouTube + Web (Epic 37) initialized")

    # ── SmartModule: Checkup (Epic 42) — общий DI ──
    # SELF-DIAG-01 D1: источник логов строится по фактической среде процесса
    # (systemd/container/standalone), Better Stack из чекапа удалён.
    global _checkup_fetcher
    _checkup_fetcher = CheckupLogsFetcher(
        unit_override=settings.CHECKUP_LOG_UNIT,
        window_lines=settings.CHECKUP_LOG_WINDOW_LINES,
    )
    logger.info("Checkup log source: %s", _checkup_fetcher.describe_source())
    # Раунд 10.15 (F8, T-1615): инстанс сохраняется для tool-сета
    # (инструмент get_bot_health — тот же путь, что роутер 0g).
    checkup_service = CheckupService(_llm_client, db=db, memory=memory)
    setup_checkup(checkup_service, _checkup_fetcher, db)
    logger.info("SmartModule Checkup (Epic 42) initialized")

    # ── SmartModule: DirectChat (Epic 50, Section 58.4) — общий DI ──
    bot_user = await bot.get_me()
    # The own-bot moderation refusal reads the formal bot identity from the
    # same object the bot already fetched.  aiogram caches getMe only in
    # ``Bot.me()``, while this startup path calls ``get_me()`` directly; keep
    # the already fetched identity available without a second network call.
    if getattr(bot, "_me", None) is None:
        bot._me = bot_user
    # Epic 60 (63.1): рубильник THROTTLE_PERSISTENT_ENABLED → persistent
    # token bucket (throttle_state); false → дефолт DirectChatService
    # строит старый in-memory DirectChatThrottle.
    throttle = None
    if hot.get("flags.throttle_persistent_enabled", settings.THROTTLE_PERSISTENT_ENABLED):
        throttle = PersistentThrottle(
            hot.get("limits.chat_burst_limit", settings.CHAT_BURST_LIMIT), hot.get("limits.chat_cooldown_seconds", settings.CHAT_COOLDOWN_SECONDS),
            "direct_chat", db)
    # Эпик 04.09.2026 (3.3, FR-17): инструменты только в direct_chat —
    # поиск через SearchAggregator, память через MemoryManager.
    # Раунд 10.15 (F8, ADR-1015-3 §5): DI существующих инстансов в ToolDeps
    # (video/downloader/health/db) — порядок роутеров НЕ меняется, только
    # DI-kwargs (инвариант фичи).
    from services.tool_router import ToolDeps, ToolHealthDeps, ToolRouter
    _tool_router = ToolRouter(ToolDeps(
        search=_search_aggregator, memory=memory, aliases=aliases, db=db,
        video=youtube_service, downloader=_shared_video_downloader,
        health=ToolHealthDeps(checkup_service, _checkup_fetcher),
        # R10.15-9: общий download-кулдаун 4e (ленивый провайдер —
        # setup_video_download пересоздаёт трекер позже в on_startup).
        download_cooldown=get_download_cooldown,
        # 10.20 (БЛОК 1, T-1887): LLM для изолированного синтеза истории
        # «Летописца» (compile_lore_story) — тот же клиент, что DirectChat.
        llm=_llm_client,
        # Раунд 10.24 (F14, ADR-1024-15 §2.3): STT-сервис для нативного
        # пути инструмента summarize_video (тот же инстанс, что youtube/0i).
        transcriber=voice_service,
        # Раунд 10.26 (A2, ADR-1026-15 D5): extractor для `fetch_article`
        # (reuse WebContentExtractor — тот же инстанс, что у web-модуля,
        # без дубля сервиса).
        extractor=_web_extractor))
    # SELF-DIAG-01 corrective (§3): тот же ToolRouter обслуживает
    # исследовательский цикл explicit-чекапа (второго роутера/loop нет).
    setup_checkup_tool_router(_tool_router)
    # 10.20 (БЛОК 6.2, ADR-1020-5 п.1, T-1907): тот же ToolRouter получает
    # фактчекер (Full Tool Access: dig_into_lore/compile_lore_story/веб).
    # DI-kwarg, порядок роутеров и setup-последовательность не меняются.
    setup_factcheck(
        FactCheckService(_search_aggregator, _llm_client, memory=memory,
                         tool_router=_tool_router),
        db)
    setup_direct_chat(
        DirectChatService(
            memory, db, _llm_client, aliases,
            throttle=throttle,
            bot_id=bot.id,
            bot_username=(getattr(bot_user, "username", None) or "").lower(),
            # MCA-22 (C7): smart_cache — ТОЛЬКО update-identity маркеры
            # Telegram (response_freshness, 24 h; дедуп событий, не ответов).
            # EVOL-031: replay-кеш direct_dedup удалён.
            cache=get_smart_cache(),
            tool_router=_tool_router,
            # Раунд 7 (T-781/F1): ChatLoreCache — инжект PG-лора в
            # контекст; None (PG down/ранний старт) → старое поведение.
            chat_lore_cache=get_lore_cache(),
            # LP-REQUEST-KIND-01: pre-L1 hook only continues an open checkout
            # session (state); the post-L1 `managed_service` category executes
            # the same shop service. Both look up the shop at call time, so
            # startup order is irrelevant and both are fail-open.
            pending_session=_try_pending_session,
            service_request=_execute_service_request,
            # FREE-TASK-EXECUTION-01: ordinary/deferred free tasks go to the
            # existing durable directive scheduler below (no second queue).
            free_task=_free_tasks.submit_plan,
        ),
        bot.id,
        (getattr(bot_user, "username", None) or "").lower(),
    )
    logger.info("SmartModule DirectChat (Epic 50) initialized")

    # ── EPIC-LIVING-PERSONALITY v0.6 §6: durable managed directives ───────
    # Tick loop over the SAME durable store; tool steps use the SAME
    # ToolRouter/policy/grant hook. No second queue or model-visible tool.
    # Fail-open: a directive wiring error never prevents bot startup.
    _directive_overrides = None
    try:
        from services import managed_directives as _managed_directives
        from services.shop_personality_effect import (
            ChatParamsPersonalityStore as _ChatParamsPersonalityStore,
        )

        _directive_overrides = _ChatParamsPersonalityStore(
            getattr(hot.get_config_cache(), "pg", None))

        class _DirectiveSender:
            """Durable-directive delivery over the existing chunked sender.

            ``with_live_gate`` is the optional sender protocol used by
            ``managed_directives._send_unit``: it hands the step's durable gate
            to ``send_chunked_reply`` so the bounded ``TelegramRetryAfter``
            retry re-checks cancel/stop/grant after the wait instead of
            sending into a stopped directive (``assert_live`` raises to abort).
            """

            def __init__(self, gate=None):
                self._gate = gate

            def with_live_gate(self, gate):
                return _DirectiveSender(gate)

            async def __call__(self, chat_id: int, text: str,
                               reply_to: int | None = None,
                               message_thread_id: int | None = None):
                # Reuse the existing chunked sender: its bounded
                # ``TelegramRetryAfter`` handling (one logged retry) and
                # reply-gone fallback are the project's delivery mechanisms.
                # The directive layer already split over-long parts, so this
                # is one physical message per call; ``sent_ids`` carries its
                # real id back.
                from services.smartmodule_utils import send_chunked_reply
                sent_ids: list[int] = []
                retry_guard = (self._gate.assert_live
                               if self._gate is not None else None)
                await send_chunked_reply(
                    bot, int(chat_id), text, reply_to, sent_ids=sent_ids,
                    retry_guard=retry_guard,
                    message_thread_id=message_thread_id,
                    allow_reply_fallback=not bool(reply_to))
                if sent_ids:
                    return int(sent_ids[0])
                return False

        _directive_sender = _DirectiveSender()
        _directive_executor = _managed_directives.build_tool_executor(
            _tool_router, bot, sender=_directive_sender, db=db,
            llm=_llm_client, overrides=_directive_overrides)
        _managed_directives.start_scheduler(
            db, executor=_directive_executor,
            worker_id="directive-scheduler")
        # FREE-TASK-EXECUTION-01: the SAME store/executor/scheduler executes
        # ordinary/deferred free tasks. No grant, no second queue/scheduler.
        _free_tasks.setup(
            db, executor=_directive_executor, sender=_directive_sender,
            worker_id="free-task-immediate")
        logger.info("[managed-directives] runtime initialized")
    except Exception:
        logger.warning("[managed-directives] runtime init failed — fail-open",
                       exc_info=True)

    # ── VoiceTranscriber (Epic 67, Section 71.6) — сервис зависит от
    # memory/aliases; пустые ключи → стратегии пропустит контроллер ──
    # Epic 79.5 (D295): max_concurrency из настроек для защиты Groq Free Tier.
    # Bugfix 04.09.2026 (Часть 1): инстанс ЕДИНЫЙ с медиа-веткой youtube
    # (создан выше, в общем bootstrap) — здесь только DI роутера 0i.
    # MOD-ACL-UX-01 M2.1 (F7): DI выполняется ВСЕГДА. Глобальный
    # `flags.enable_voice_transcription` — наследуемый дефолт, а не запрет:
    # при GLOBAL OFF + CHAT ON сервис должен быть уже подключён, иначе
    # handler вернёт UNHANDLED. Per-chat решение принимает сам handler; новый
    # сервис не поднимается (используется общий voice_service).
    setup_voice_transcription(voice_service, db, aliases, memory, bot.id)
    logger.info(
        "VoiceTranscriber DI wired (per-chat gate; global default=%s)",
        bool(hot.get("flags.enable_voice_transcription",
                     settings.ENABLE_VOICE_TRANSCRIPTION)),
    )

    # ── Memory backup (Epic 60, Section 64.3, T-464) ──
    # VACUUM INTO-бэкап + текстовый экспорт фактов, daily. Рубильник
    # MEMORY_BACKUP_ENABLED; НЕ на остановленном боте (онлайн).
    global _memory_backup_service
    if hot.get("flags.memory_backup_enabled", settings.MEMORY_BACKUP_ENABLED):
        _memory_backup_service = MemoryBackupService(db)
        _memory_backup_service.start()
        logger.info("MemoryBackup (Epic 60) initialized (daily %s %s)",
                    hot.get("limits.memory_backup_hour", settings.MEMORY_BACKUP_HOUR), hot.get("limits.summary_timezone", settings.SUMMARY_TIMEZONE))
    else:
        logger.info("MemoryBackup disabled (MEMORY_BACKUP_ENABLED=False)")

    # ── Memory maintenance (Epic 60, Section 66.2/66.11, T-480/T-489) ──
    # Слияние эпизодов + периодический пересмотр фактов (MemoryJobStore).
    global _memory_maintenance_service
    _memory_maintenance_service = MemoryMaintenanceService(
        db, memory, _llm_client, bot=bot)
    _memory_maintenance_service.start()
    logger.info("MemoryMaintenance (Epic 60, Фаза D) initialized")

    # ── Раунд 7 (chat-lore-management-v2, T-776/T-775, C2/B5): воркер
    # авто-лора + runtime/handlers-DI. Вне summary-гейта: LLMClient при
    # выключенном summary создаётся свой (ленивый, ключи не проверяет);
    # start() сам решает по flags.lore_worker_enabled (джоб не
    # регистрируется). Fail-open: PG/компонентов нет → WARNING.
    global _lore_worker
    lore_store = get_lore_store()
    if lore_store is not None:
        try:
            lore_llm = _llm_client or LLMClient(
                hot.get("models.llm_base_url", settings.LLM_BASE_URL),
                hot.get("keys.llm_api_key", settings.LLM_API_KEY),
                hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
                hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
                # Раунд 10.12 (ADR-1012-1 D1, OD-1): embed-путь развязан от чата.
                embed_base_url=hot.get("models.embedding_base_url",
                                       settings.EMBEDDING_BASE_URL),
                embed_api_key=hot.get("keys.embedding_api_key",
                                      settings.EMBEDDING_API_KEY),
            )
            _lore_worker = LoreWorker(
                lore_store, cache=get_lore_cache(), db=db,
                llm=lore_llm, bot_id=bot.id, pg=lore_store.pg,
                # F8 (spec §4.1): канонизация target мемов (aliases.canon_name)
                # ASAP3: тот же live-view, что у остальных речевых маршрутов.
                aliases=aliases)
            await _lore_worker.start()
            set_lore_components(
                store=lore_store, cache=get_lore_cache(),
                notify=get_lore_notify(), worker=_lore_worker)
            setup_chat_lifecycle(lore_store, bot_id=bot.id, db=db)
            logger.info("LoreWorker (раунд 7) initialized")
        except Exception:
            logger.warning(
                "[lore] worker init failed — fail-open (PG-лор выключен)",
                exc_info=True)

    # ── Раунд 9 (AGI Memory, spec §3.4.1, T-824/T-825): DreamWorker («сон»).
    # Вне summary-гейта, как LoreWorker: при выключенном summary — свой
    # LLMClient (образец выше), memory=None (beliefs живут текстом+FTS —
    # эмбеддинг деградирует как в бою). F7 (10.18): start() регистрирует джоб
    # ВСЕГДА — гейт Сна резолвится per-chat внутри тика (реактивно, без
    # рестарта); ручной run_once работает всегда.
    # Fail-open: ошибка инициализации → WARNING, бот жив.
    global _dream_worker
    _dream_worker = None
    try:
        dream_llm = _llm_client or LLMClient(
            hot.get("models.llm_base_url", settings.LLM_BASE_URL),
            hot.get("keys.llm_api_key", settings.LLM_API_KEY),
            hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
            hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
            # Раунд 10.12 (ADR-1012-1 D1, OD-1): embed-путь развязан от чата.
            embed_base_url=hot.get("models.embedding_base_url",
                                   settings.EMBEDDING_BASE_URL),
            embed_api_key=hot.get("keys.embedding_api_key",
                                  settings.EMBEDDING_API_KEY),
        )
        if hot.get("flags.summary_enabled", settings.SUMMARY_ENABLED):
            _dream_worker = DreamWorker(db, memory=memory, llm=dream_llm)
        else:
            _dream_worker = DreamWorker(db, memory=None, llm=dream_llm)
        _dream_worker.start()
        logger.info("DreamWorker (раунд 9) initialized")
    except Exception:
        logger.warning(
            "[dream] worker init failed — fail-open (сон выключен)",
            exc_info=True)

    # ── Раунд 9 (AGI Memory, spec §3.5.5, T-827/E2): NostalgiaWorker.
    # ПОСЛЕ DreamWorker, вне summary-гейта; при выключенном summary — свой
    # LLMClient (образец выше); memory=None → слой «золотых» деградирует
    # (остаётся «год назад»). Джоб регистрируется ТОЛЬКО при
    # memory.nostalgia_enabled (default false); ручной run_once работает
    # всегда. Чат-список — активные PG-профили (store из lore_runtime;
    # store отсутствует → воркер жив, чатов нет — no-op Q13). Fail-open.
    global _nostalgia_worker
    _nostalgia_worker = None
    try:
        nostalgia_llm = _llm_client or LLMClient(
            hot.get("models.llm_base_url", settings.LLM_BASE_URL),
            hot.get("keys.llm_api_key", settings.LLM_API_KEY),
            hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
            hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
            # Раунд 10.12 (ADR-1012-1 D1, OD-1): embed-путь развязан от чата.
            embed_base_url=hot.get("models.embedding_base_url",
                                   settings.EMBEDDING_BASE_URL),
            embed_api_key=hot.get("keys.embedding_api_key",
                                  settings.EMBEDDING_API_KEY),
        )
        _nostalgia_worker = NostalgiaWorker(
            db, memory=memory if hot.get("flags.summary_enabled",
                                         settings.SUMMARY_ENABLED) else None,
            store=lore_store, llm=nostalgia_llm, bot=bot, bot_id=bot.id)
        _nostalgia_worker.start()
        logger.info("NostalgiaWorker (раунд 9) initialized")
    except Exception:
        logger.warning(
            "[nostalgia] worker init failed — fail-open (ностальгия "
            "выключена)", exc_info=True)

    # ── Раунд 10.23 (F4, ADR-1023-4 D6): AntiClicheWorker — недельное
    # обновление динамического анти-клише кэша. Вне summary-гейта (как
    # LoreWorker/DreamWorker): при выключенном summary — свой ленивый
    # LLMClient. start() сам решает по env-флагу DYNAMIC_ANTICLICHE_ENABLED
    # (OFF → джоб не регистрируется, работает только захардкоженный детектор).
    # Fail-open: ошибка инициализации → WARNING, бот жив.
    global _anticliche_worker
    _anticliche_worker = None
    try:
        anticliche_llm = _llm_client or LLMClient(
            hot.get("models.llm_base_url", settings.LLM_BASE_URL),
            hot.get("keys.llm_api_key", settings.LLM_API_KEY),
            hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
            hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
            embed_base_url=hot.get("models.embedding_base_url",
                                   settings.EMBEDDING_BASE_URL),
            embed_api_key=hot.get("keys.embedding_api_key",
                                  settings.EMBEDDING_API_KEY),
        )
        _anticliche_worker = AntiClicheWorker(
            llm=anticliche_llm,
            pg=(lore_store.pg if lore_store is not None else None))
        _anticliche_worker.start()
        set_anticliche_worker(_anticliche_worker)
        logger.info("AntiClicheWorker (раунд 10.23 F4) initialized")
    except Exception:
        logger.warning(
            "[anticliche] worker init failed — fail-open", exc_info=True)

    # ── Раунд 9 (AGI Memory, spec §3.6.1/Q2, T-828/F1): db + relations +
    # воркеры в runtime — для web-api (relations-скоры users_meta через
    # get_lore_db(); ручной запуск/логи «сна»/ностальгии через
    # get_dream_worker()/get_nostalgia_worker()). RelationsService: SQLite-
    # часть (users_meta) работает всегда (db инициализирован выше); PG-
    # часть (manual) — через store/cache из runtime (None при PG down →
    # manual пусто, fail-open NFR-4); aliases — из summary-блока (иначе
    # None: имена = uid). Fail-open: ошибка → WARNING, API-части пусты/503.
    global _relations_service
    _relations_service = None
    try:
        relations_aliases = aliases if hot.get(
            "flags.summary_enabled", settings.SUMMARY_ENABLED) else None
        _relations_service = RelationsService(
            db=db, aliases=relations_aliases,
            store=get_lore_store(), cache=get_lore_cache())
        set_lore_components(
            store=get_lore_store(), cache=get_lore_cache(),
            notify=get_lore_notify(), worker=_lore_worker,
            db=db, relations=_relations_service,
            dream=_dream_worker, nostalgia=_nostalgia_worker)
        logger.info(
            "RelationsService + db + dream/nostalgia workers (раунд 9) "
            "initialized")
        # ── Раунд 10.27 (mca-17a, carry-over §94.5 п.4 / §27.5): фоновый
        # контур телеметрии (flush/prune, оба kill-switch уважаются) +
        # watchdog takeover (старт + периодически). Fail-open.
        try:
            from services import mca_events as _mca_events
            from services import mca_watchdog as _mca_watchdog
            from services.task_supervisor import TaskJobStore as _TaskJobStore
            _mca_job_store = _TaskJobStore(db)
            _mca_events.start_telemetry_flusher(db)
            _mca_watchdog.start_watchdog(db, _mca_job_store)
            await _mca_watchdog.startup_check(db, _mca_job_store)
            logger.info("[mca-17a] observability runtime initialized")
        except Exception:
            logger.warning(
                "[mca-17a] observability runtime init failed — fail-open",
                exc_info=True)
    except Exception:
        logger.warning(
            "[relations] runtime init failed — fail-open (SQLite-часть API "
            "пуста, 503 у воркеров)", exc_info=True)

    # ── MOD-ACL-UX-01 observed axis (MAC-S2-AX-05): production-провайдер
    # last_activity_at читает durable mca_events (chat-scoped компоненты
    # capability из module_registry). Ошибка инициализации — fail-open
    # (observed остаётся честным None).
    try:
        from services import chat_params as _chat_params
        from services import mca_events as _mca_events_activity
        _chat_params.set_activity_provider(
            _mca_events_activity.make_activity_provider(db))
        logger.info("[mod-acl] capability activity provider registered")
    except Exception:
        logger.warning(
            "[mod-acl] capability activity provider init failed — fail-open",
            exc_info=True)

    # ── MCA-19 (round 10.43, ADR-1028-19 D18–D20): единый vision-контур —
    # bind SQLite db/bot + ОДИН планировщик (durable task_jobs; K1 OFF →
    # воркер не стартует). Fail-open: ошибка не роняет старт бота.
    try:
        from services import mca_vision as _mca_vision
        _mca_vision.bind_runtime(db=db, bot=bot)
        global _vision_worker
        _vision_worker = _mca_vision.VisionMediaWorker(db, bot)
        _vision_worker.start()
        logger.info("[mca-19] vision media worker initialized")
    except Exception:
        logger.warning("[mca-19] vision worker init failed — fail-open",
                       exc_info=True)

    # ── Goodmorning (Epic 30) — без роутера (D91): чистый планировщик-сервис ──
    # UR-C-SCHED (UR-28.5): GOODMORNING_TIME остаётся часом рассылки; пояс
    # каждого чата берётся из ChatClock (services/chat_clock.py) — отдельного
    # рабочего GOODMORNING_TZ у расписания больше нет (legacy read-only).
    global _goodmorning_scheduler
    goodmorning_relay = GoodmorningRelay(bot=bot, media_dir=hot.get("reactions.goodmorning_media_dir", settings.GOODMORNING_MEDIA_DIR))
    _goodmorning_scheduler = GoodmorningSchedulerService(
        relay=goodmorning_relay,
        time_str=hot.get("reactions.goodmorning_time", settings.GOODMORNING_TIME),
        target_chat_ids=hot.get("reactions.goodmorning_target_chat_ids", settings.GOODMORNING_TARGET_CHAT_IDS),
        db=db,
    )
    _goodmorning_scheduler.start()  # ДО dp.start_polling; пустые targets → WARNING, no-op

    # ── /info + /edit_info (Epic 43, D162) — БЕЗУСЛОВНО (LLM не нужен) ──
    info_service = InfoService(settings.INFO_TEXT_FILE)
    info_service.load()
    setup_info(info_service, db)                 # Epic 60 (63.1): персистентный кулдаун
    logger.info("InfoService (Epic 43) initialized | file=%s", settings.INFO_TEXT_FILE)

    # ── Epic 31 (R31-2): меню команд (setMyCommands) — ДО dp.start_polling ──
    await setup_bot_commands(bot)

    # ═══════════════════════════════════════════════════════════
    # REGISTRATION ORDER (CRITICAL — DO NOT CHANGE)
    # ═══════════════════════════════════════════════════════════

    # 0a. SmartModule observer (Epic 24) — catch-all, saves ALL messages, returns UNHANDLED
    # F5 (ТЗ §18H(3)): роутеры 0a–0i регистрируются ВСЕГДА (порядок — святое,
    # R3); Summary больше не bootstrap-master — фича-гейты проверяются на
    # своих границах исполнения (runtime-гейты в handlers).
    dp.include_router(summary_observer_router)

    # 0b. SmartModule /summary (Epic 24) — BEFORE admin_commands and catch-all 5/6
    dp.include_router(summary_router)

    # 0c. SmartModule FactCheck (Epic 33) — reply с «фактчек»; консьюмит, НЕ-триггеры → UNHANDLED
    dp.include_router(factcheck_router)

    # 0d. SmartModule SmartSearch (Epic 33) — «найди/поищи/загугли»; консьюмит, НЕ-триггеры → UNHANDLED
    dp.include_router(search_router)

    # 0e. SmartModule YouTube (Epic 37) — YT-URL + триггер; консьюмит, НЕ-триггеры → UNHANDLED
    dp.include_router(youtube_router)

    # 0f. SmartModule Web (Epic 37) — веб-URL + триггер; консьюмит, НЕ-триггеры → UNHANDLED
    dp.include_router(web_router)

    # 0g. SmartModule Checkup (Epic 42) — триггер-фразы; консьюмит, НЕ-триггеры → UNHANDLED
    dp.include_router(checkup_router)

    # 0h. SmartModule DirectChat (Epic 50, Section 58.4) — Reply-на-бота/упоминание;
    # позиция ПОСЛЕ 0g checkup, ДО admin_commands. Observer-стиль.
    dp.include_router(direct_chat_router)

    # 0i. Transcription (Epic 67, Section 71.3) — ПОСЛЕ observer 0a; UNHANDLED-стиль
    # F5: AND-гейт bot.py:873 удалён — flags.enable_voice_transcription
    # проверяется в рантайме (handlers/voice_transcription.py); DI-ось —
    # startup-гейт в общем bootstrap выше.
    dp.include_router(voice_transcription_router)

    # 0. Admin test commands (Epic 10) — command-based, no conflict with other filters
    dp.include_router(admin_commands_router)
    # MEME-PIPELINE-REFactor-01 §4: /meme — админская диагностика, в меню не
    # публикуется. Регистрируется рядом с админскими командами, до catch-all.
    setup_meme_command(db, _llm_client, bot)
    dp.include_router(meme_command_router)
    # EPIC-SHOP-01: durable store + Telegram payment handlers. Заводское
    # состояние готовой функции — включено; секрет payload читается из env,
    # при отсутствии денежные операции fail-closed, бот стартует.
    # Release assembly: grants v52 (action_grants) обязан примениться ДО shop
    # v53; shop-only кандидат отдельно не деплоится (startup guard базы).
    try:
        from services.shop_config import (
            ShopConfigResolver as _ShopConfigResolver,
            set_shop_config_resolver as _set_shop_resolver,
        )
        from services.shop_context import (
            BotVotePort as _ShopVotes,
            ClaimContextPort as _ShopClaimSlots,
            GrantsModuleGate as _ShopModuleGate,
            RolesAccessPort as _ShopAccess,
            ShopContextProvider as _ShopContext,
            StoreSlotPort as _ShopSlots,
            TelegramMembershipPort as _ShopMembership,
            TelegramModerationStatePort as _ShopModerationState,
        )
        from services.shop_execution import (
            REASON_TASK_RUNS_INCOMPLETE as _reason_task_runs_incomplete,
            ShopOrderExecuteWorker as _ShopExecuteWorker,
            default_effect_registry as _shop_effect_registry,
        )
        from services.shop_grants import ActionGrantsPort as _ShopGrants
        from services.shop_orders import OrderService as _ShopOrders
        from services.shop_runtime import (
            TaskJobExecutionQueue as _ShopQueue,
        )
        from services.shop_service import (
            ShopPaymentService as _ShopPaymentService,
        )
        from services.shop_store import (
            SQLiteShopStore as _ShopStore,
            TelegramRefundAPI as _ShopRefundAPI,
        )

        _shop_store = await asyncio.to_thread(_ShopStore, settings.DB_PATH)
        _shop_store_ref = _shop_store
        # The same durable vote/rule store is passed to the moderation state
        # port so delete-new free_upto reads the real active standing rule.
        from services.shop_votes import ShopVoteStore as _ShopVoteStore
        _shop_vote_store = await asyncio.to_thread(
            _ShopVoteStore, settings.DB_PATH)
        _shop_vote_store_ref = _shop_vote_store
        # Durable panel checkout drafts: a visible preview survives /shop
        # reopen and bot restart; callbacks resolve by draft token (v58).
        from services.shop_panel_store import (
            SQLitePanelDraftStore as _ShopPanelStore,
        )
        _shop_panel_store = await asyncio.to_thread(
            _ShopPanelStore, settings.DB_PATH)
        _shop_panel_store_ref = _shop_panel_store
        _shop_resolver = _ShopConfigResolver()
        _set_shop_resolver(_shop_resolver)
        _shop_catalog = _shop_resolver.catalog_for(
            _shop_resolver.scope_global())
        _shop_grant_port = _ShopGrants(db)
        _shop_orders = _ShopOrders(_shop_store, _shop_catalog)
        # Реальная доступность: слот из durable-заказов, ACL из roles,
        # голосование из группового чата + send_poll, исполнитель из
        # реестра эффектов. Нет обработчика эффекта — товар не продаётся.
        _shop_effects = _shop_effect_registry()
        # IMAGE-STARS-CREDITS-20261107: первый реальный исполнитель товара.
        # Доступность выводится из этого реестра, поэтому продаётся только
        # товар с настоящим обработчиком; остальные честно недоступны.
        from services.shop_catalog import ProductKey as _ShopProductKey
        from services.shop_execution import register_effect as _shop_register
        from services.shop_image_effect import (
            build_image_generation_handler as _build_image_effect,
        )
        _shop_register(
            _ShopProductKey.IMAGE_GENERATION,
            _build_image_effect(bot=bot, db=db,
                                bot_user_id=getattr(bot, "id", None)))
        # EPIC-LIVING-PERSONALITY §5/§6: real executors for the temporary
        # personality and universal task products.  Personality uses the
        # reviewed durable-directive session + the existing chat_params
        # overlay; task materializes the typed plan through the same directive
        # engine.  No second scheduler/executor is created.
        _shop_pg = getattr(hot.get_config_cache(), "pg", None)
        from services.shop_personality_effect import (
            build_personality_effect as _build_personality_effect,
            set_default_effect as _set_personality_effect,
        )
        from services.shop_task_effect import (
            TASK_EFFECT_TIMEOUT_SECONDS as _TASK_EFFECT_TIMEOUT,
            build_task_effect as _build_task_effect,
            set_default_effect as _set_task_effect,
        )
        from services.shop_task_plan import (
            build_llm_compiler as _build_task_compiler,
        )

        async def _shop_task_tools(chat_id):
            """The same tool catalogue the direct-chat runtime announces."""
            from services import tool_schemas as _tool_schemas
            image_on = False
            try:
                from services import image_generation as _image_generation
                image_on = bool(await _image_generation.resolve_module_enabled(
                    chat_id))
            except Exception:
                image_on = False
            return await _tool_schemas.active_tools_for_chat(
                chat_id, image_generation_enabled=image_on)

        async def _shop_task_roster(chat_id, *, text: str = "", reply=None):
            """Shared addressee resolver seam for purchased task plans.

            The roster receives the same real chat context as moderation: the
            request text, the actual reply target, configured aliases and a
            full canonical identity directory.  A degraded alias/directory
            read is reported as incomplete rather than promoted to proof.
            """
            try:
                from services.addressee_resolution import (
                    build_roster as _build_addressee_roster,
                )
            except ImportError:
                return None
            aliases: dict[str, str] = {}
            alias_ok = False
            try:
                from services.summary_aliases import build_alias_resolver
                resolver = await build_alias_resolver(int(chat_id))
                report = getattr(resolver, "scope_report", None)
                alias_ok = bool(report.get("ok", True)
                                if isinstance(report, dict) else True)
                if alias_ok:
                    aliases = dict(getattr(resolver, "aliases", {}) or {})
            except Exception:
                aliases, alias_ok = {}, False
            return await _build_addressee_roster(
                chat_id=int(chat_id), db=db, bot=bot, reply=reply,
                text=str(text or ""), aliases=aliases, alias_ok=alias_ok,
                full_identity=True)

        # Durable order state is the independent compensation signal: even
        # when the checkpoint rollback cannot persist its marker, a failed
        # order keeps the ACTIVE session selectable by maintenance.  The same
        # store also backs the post-effect order re-read.
        _personality_effect = _build_personality_effect(
            db=db, pg=_shop_pg, order_reader=_shop_orders.store.get,
            order_lookup=_shop_store.get)
        # One planner seat: the paid effect and the pre-payment panel ask
        # compile through the exact same compiler/prompt/tool catalogue.
        _task_compiler = _build_task_compiler(
            _llm_client, tools_provider=_shop_task_tools,
            roster_provider=_shop_task_roster)
        _task_effect = _build_task_effect(
            db=db,
            compiler=_task_compiler,
            overrides=_directive_overrides,
            order_reader=_shop_orders.store.get)
        _set_personality_effect(_personality_effect)
        _set_task_effect(_task_effect)
        _shop_register(_ShopProductKey.PERSONALITY,
                       _personality_effect.handler,
                       cancel=_personality_effect.cancel)
        _shop_register(_ShopProductKey.TASK, _task_effect.handler,
                       timeout_seconds=_TASK_EFFECT_TIMEOUT,
                       cancel=_task_effect.cancel)
        # ── SHOP-AVATAR-SLICE (EPIC-LIVING-PERSONALITY §8.2-8.3) — begin ──
        # One real handler in the existing registry + durable avatar store.
        # The same shop maintenance loop restores the baseline after expiry.
        # A failure here must not disable the rest of the shop: the product is
        # then honestly unavailable via executor_available=False.
        _avatar_store = _avatar_assets = _avatar_profile = None
        try:
            from services.shop_avatar import (
                AvatarAssetStore as _AvatarAssets,
                SQLiteAvatarStore as _AvatarStore,
                TelegramAvatarProfile as _AvatarProfile,
            )
            from services.shop_avatar_effect import (
                build_avatar_effect_handler as _build_avatar_effect,
            )
            _avatar_store = await asyncio.to_thread(
                _AvatarStore, settings.DB_PATH)
            try:
                await asyncio.to_thread(_avatar_store.ensure_schema)
            except Exception:      # noqa: BLE001 — canonical path is migration v56
                logger.warning("[avatar] schema check failed", exc_info=True)
            _avatar_store_ref = _avatar_store
            _avatar_assets = _AvatarAssets()
            _avatar_profile = _AvatarProfile(bot)
            _shop_register(
                _ShopProductKey.AVATAR,
                _build_avatar_effect(store=_avatar_store,
                                     assets=_avatar_assets,
                                     profile=_avatar_profile, db=db,
                                     bot=bot, shop_store=_shop_store))
        except Exception:      # noqa: BLE001 — shop image/products stay usable
            logger.warning("[avatar] wiring unavailable; avatar stays closed",
                           exc_info=True)
            if _avatar_store is not None:
                try:
                    _avatar_store.close()
                except Exception:      # noqa: BLE001
                    pass
                _avatar_store_ref = None
            _avatar_store = _avatar_assets = _avatar_profile = None
        # ── SHOP-AVATAR-SLICE — end ────────────────────────────────────────
        _shop_claim_slots = _ShopClaimSlots(
            _shop_store, legacy=_ShopSlots(_shop_store),
            allow_replacement=True, catalog=_shop_catalog,
            resolver=_shop_resolver)
        _shop_context = _ShopContext(
            catalog=_shop_catalog,
            # ACL ролей + проверка реального членства в запрошенном чате:
            # клиентский X-Chat-Id сам по себе больше не авторизует покупку.
            access_port=_ShopAccess(_ShopMembership(bot)),
            # SHOP-CONFLICT-MODEL-01: claim rows (v59) are authoritative for
            # slot-bearing effects; the legacy order-derived slot stays as the
            # fallback while a resource has no claim yet.
            slot_port=_shop_claim_slots,
            claim_port=_shop_claim_slots,
            vote_port=_ShopVotes(bot),
            effects=_shop_effects,
            module_gate=_ShopModuleGate(_shop_grant_port),
            moderation_state_port=_ShopModerationState(
                bot, db, _shop_store, rule_store=_shop_vote_store),
        )
        _shop_service = _ShopPaymentService(
            order_service=_shop_orders,
            catalog=_shop_catalog,
            resolver=_shop_resolver,
            ledger=_shop_store,
            bot=bot,
            execution_queue=_ShopQueue(db, _shop_grant_port),
            grant_port=_shop_grant_port,
            context_provider=_shop_context,
            # SHOP-PREPAY-CLARIFY-01: compile a task plan (and ask for a
            # missing user parameter) before any draft/quote/invoice.
            task_planner=_task_compiler,
            # SHOP-NATIVE-PANEL: real personal image-credit balance surface.
            image_credits_db=db,
        )
        setup_shop(_shop_service, llm=_llm_client)
        # SHOP-NATIVE-PANEL: primary Telegram surface; the same ShopPaymentService,
        # without a second payment path, catalog or execution scheduler.
        from handlers.shop_panel import setup_shop_panel as _setup_shop_panel
        _setup_shop_panel(_shop_service, store=_shop_panel_store,
                          llm=_llm_client)
        # ── SHOP-AVATAR-SLICE (EPIC-LIVING-PERSONALITY §8.2-8.3) — begin ──
        if _avatar_store is not None and _avatar_assets is not None \
                and _avatar_profile is not None:
            try:
                from services.shop_avatar_effect import (
                    AvatarLifecycle as _AvatarLifecycle,
                    AvatarPurchaseService as _AvatarPurchaseService,
                )
                _avatar_service = _AvatarPurchaseService(
                    shop=_shop_service, store=_avatar_store,
                    assets=_avatar_assets, profile=_avatar_profile,
                    membership_port=_ShopMembership(bot), db=db)
                _shop_service.set_checkout_preflight(
                    _avatar_service.preflight_order)
                # The same product owner releases an unconfirmed checkout:
                # an invoice/free failure must not keep the global avatar slot
                # and its source/baseline files for the retention window.
                _shop_service.set_checkout_abort(
                    _avatar_service.abandon_checkout)
                # The web boundary must resolve media before a draft/quote:
                # the same avatar owner validates file_id/asset_id/media_ref.
                _shop_service.set_checkout_target_validator(
                    _avatar_service.validate_target)
                setup_avatar_shop(_avatar_service)
                _avatar_lifecycle_ref = _AvatarLifecycle(
                    store=_avatar_store, assets=_avatar_assets,
                    profile=_avatar_profile, db=db, orders=_shop_orders)
            except Exception:      # noqa: BLE001 — avatar stays closed
                logger.warning("[avatar] purchase/lifecycle wiring failed",
                               exc_info=True)
                setup_avatar_shop(None)
                _avatar_lifecycle_ref = None
        # ── SHOP-AVATAR-SLICE — end ────────────────────────────────────────
        # Refund-outbox worker: retries durable pending/attention entries;
        # Stars refund вызывается только на полную сумму исходного charge.
        _shop_refund_task = asyncio.create_task(_shop_worker_loop(
            _shop_store, _shop_orders, _ShopRefundAPI(bot, _shop_store),
            _shop_service))
        # Execution consumer of the SAME task_jobs queue the payment flow
        # enqueues; no second scheduler.
        _shop_vote_lifecycle = None

        def _shop_pending_guard(order) -> bool:
            lifecycle = _shop_vote_lifecycle
            return bool(lifecycle is not None
                        and lifecycle.has_pending_vote(order))

        async def _shop_supersede(replacement) -> bool:
            """Mark a displaced effect terminal (SHOP-AUCTION-01 §4.4)."""
            resource = str(getattr(replacement, "resource_key", "") or "")
            handled = False
            if resource.startswith("personality.core:"):
                handler = getattr(_personality_effect,
                                  "supersede_replaced", None)
                if callable(handler):
                    snapshot = getattr(replacement, "snapshot", {}) or {}
                    holder_ref = str(snapshot.get("holder_ref") or "") \
                        if isinstance(snapshot, dict) else ""
                    handled = bool(await handler(
                        replaced_order_id=replacement.replaced_order_id,
                        holder_ref=holder_ref))
            elif resource == "avatar.photo:global" and _avatar_store is not None \
                    and _avatar_assets is not None:
                from services.shop_avatar_effect import (
                    supersede_avatar_session as _supersede_avatar,
                )
                handled = bool(await _supersede_avatar(
                    store=_avatar_store, assets=_avatar_assets,
                    replaced_order_id=replacement.replaced_order_id,
                    new_order_id=replacement.new_order_id))
            return handled

        async def _shop_outcome_notifier(order, kind: str) -> None:
            """Optional personality line next to a shop outcome event.

            The deterministic panel/support report already exists; this only
            adds the in-character line through the dedicated prompt contour.
            It runs as a background task outside the execution transaction, so
            a slow or failed model never changes an order.
            """
            from services import shop_outcome_reaction as _outcome_reaction
            try:
                await _outcome_reaction.react_to_outcome(
                    bot, order, kind, llm=_llm_client)
            except Exception:      # noqa: BLE001 — reaction is optional
                logger.info("[shop] outcome reaction failed | kind=%s",
                            kind, exc_info=True)
            if str(kind) in ("completed", "published", "executed",
                             "delivered"):
                try:
                    from services import action_continuations as _cont
                    chat_id = getattr(order, "chat_id", None)
                    buyer_id = getattr(order, "buyer_user_id", None)
                    order_id = str(getattr(order, "order_id", "") or "")
                    if chat_id is not None and buyer_id is not None:
                        await _cont.resume_for_target(
                            db, chat_id=int(chat_id), user_id=int(buyer_id),
                            router=_tool_router, bot=bot, order_id=order_id,
                            action_result={"order_id": order_id,
                                           "kind": str(kind)})
                except Exception:
                    logger.info("[shop] continuation resume failed | kind=%s",
                                kind, exc_info=True)

        async def _shop_task_failure_notifier(order, *, reason: str,
                                              attention: bool) -> None:
            """Buyer-visible notice: an accepted task failed without delivery.

            P2 invariant: a task is never closed silently. The terminal order
            transition already happened; this only reports it. No retry, no
            second delivery path and no financial action happen here.

            The text names the real money state: an unpaid/free task had
            nothing charged, a paid order whose refund is queued says so, and
            a paid order awaiting manual review (``attention``) is reported as
            under review with the support entry point — never as an automatic
            refund. A partial execution (``REASON_TASK_RUNS_INCOMPLETE``) is
            not described as a task that never ran.
            """
            chat_id = getattr(order, "chat_id", None)
            if chat_id is None:
                return
            try:
                paid = getattr(order, "payment", None) is not None
                partial = str(reason or "") == _reason_task_runs_incomplete
                from services.shop_panel import (
                    task_failure_notice_text as _task_failure_notice_text,
                )
                text = _task_failure_notice_text(
                    paid=paid, attention=bool(attention), partial=partial)
                await bot.send_message(int(chat_id), text)
            except Exception:      # noqa: BLE001 — notice is best-effort
                logger.warning("[shop] task failure notice failed | chat=%s",
                               chat_id, exc_info=True)

        _shop_execute_worker = _ShopExecuteWorker(
            store=_shop_store, orders=_shop_orders,
            grants=_shop_grant_port, effects=_shop_effects, db=db,
            pending_guard=_shop_pending_guard,
            supersede_handler=_shop_supersede,
            notifier=_shop_task_failure_notifier,
            outcome_notifier=_shop_outcome_notifier,
            extra_maintainers=(_personality_effect.maintain,))
        _shop_execute_worker.start()
        # A purchased task's plan is not its delivery. The directive runner
        # reports its real durable outcome here; the same shop worker also
        # reconciles after a restart (no second scheduler/executor).
        try:
            from services import managed_directives as _md_settlement
            _md_settlement.set_settlement_handler(
                _shop_execute_worker.settle_directive)
        except Exception:      # noqa: BLE001 — shop stays usable
            logger.warning("[shop] task settlement wiring failed — fail-open",
                           exc_info=True)
        # ── EPIC-LIVING-PERSONALITY §7/§8.1 ────────────────────────────────
        # Нативные голосования модерации и коллективной личности. Тот же
        # реестр эффектов и та же очередь shop_order_execute; единственный
        # дополнительный цикл только финализирует durable-строки v55.
        from services.shop_vote_lifecycle import (
            ActionGrantsVotePort as _ShopVoteGrants,
            ShopVoteLifecycle as _ShopVoteLifecycle,
            ShopVoteLifecycleWorker as _ShopVoteWorker,
        )
        from services.shop_moderation_intake import (
            ShopModerationIntake as _ShopIntake,
        )
        from services.shop_vote_effects import (
            build_moderation_handler as _build_moderation_effect,
            build_personality_vote_handler as _build_personality_vote_effect,
        )
        from handlers.shop_votes import setup_shop_votes as _setup_shop_votes

        _shop_vote_lifecycle = _ShopVoteLifecycle(
            store=_shop_vote_store, orders=_shop_orders, bot=bot,
            grants=_ShopVoteGrants(db), db=db,
            policy_resolver=_shop_resolver)
        from services.shop_moderation_effect import (
            build_moderation_effect as _build_moderation_lifecycle_effect,
            set_default_effect as _set_moderation_effect,
        )
        _moderation_effect = _build_moderation_lifecycle_effect(
            lifecycle=_shop_vote_lifecycle)
        _set_moderation_effect(_moderation_effect)
        _shop_register(
            _ShopProductKey.MODERATION,
            _build_moderation_effect(
                bot=bot, store=_shop_vote_store,
                lifecycle=_shop_vote_lifecycle, llm=_llm_client,
                on_published=_shop_execute_worker.notify_outcome),
            cancel=_moderation_effect.cancel)
        _shop_register(
            _ShopProductKey.PERSONALITY_VOTE,
            _build_personality_vote_effect(
                bot=bot, store=_shop_vote_store,
                lifecycle=_shop_vote_lifecycle,
                on_published=_shop_execute_worker.notify_outcome))
        _setup_shop_votes(
            intake=_ShopIntake(store=_shop_vote_store,
                               service=_shop_service, llm=_llm_client,
                               db=db, aliases=aliases),
            lifecycle=_shop_vote_lifecycle)
        try:
            from services import event_ingress as _event_ingress
            _event_ingress.configure(db=db, llm=_llm_client, bot=bot,
                                     bot_user_id=getattr(bot, "id", None))
        except Exception:
            logger.warning("[event-ingress] wiring failed — fail-open",
                           exc_info=True)
        _shop_vote_worker = _ShopVoteWorker(_shop_vote_lifecycle)
        _shop_vote_worker.start()
        # ── end §7/§8.1 ────────────────────────────────────────────────────
        if not any(_shop_effects.available(spec.key)
                   for spec in _shop_catalog.products):
            logger.warning("[shop] no effect handlers registered; paid "
                           "checkout stays fail-closed until an executor "
                           "slice registers one")
        logger.info("[shop] durable service ready | migration=53")
    except Exception:
        logger.exception("[shop] durable service unavailable; handlers will "
                         "answer honestly")
    # SHOP-NATIVE-PANEL: bare /shop opens the native panel; legacy /shop buy
    # stays in shop_router. The panel router is registered first on purpose.
    try:
        from handlers.shop_panel import shop_panel_router as _shop_panel_router
        dp.include_router(_shop_panel_router)
    except Exception:
        logger.exception("[shop] native panel router unavailable")
    dp.include_router(shop_router)
    # EPIC-LIVING-PERSONALITY §7/§8.1: свободный текст модерации, inline
    # предпросмотр, ответы нативного опроса и правило удаления новых
    # сообщений. Регистрируется ПОСЛЕ shop_router и возвращает UNHANDLED для
    # не-наших сообщений — штатная пропагация не меняется.
    from handlers.shop_votes import shop_votes_router as _shop_votes_router
    dp.include_router(_shop_votes_router)
    dp.include_router(avatar_router)
    dp.include_router(menu_router)

    # 0a. /debug_config (84.18, T-656) — скрытая диагностика RAM-кэша; DM-only,
    # допуск is_debug_admin (wildcard/action.debug.config/ADMIN_USER_ID-фолбек)
    dp.include_router(debug_config_router)

    # 0h. /info + /edit_info (Epic 43) — БЕЗУСЛОВНО (D162), command-based
    dp.include_router(info_router)

    # 1. Moderation join guard first: it always returns UNHANDLED so the
    # presence/greeting handlers still run, while a returning moderated target
    # is never swallowed by a presence handler that consumed the event.
    try:
        from handlers import moderation_join as _moderation_join
        _moderation_join.setup_moderation_join(db=db, bot=bot)
        dp.include_router(_moderation_join.moderation_join_router)
    except Exception:
        logger.warning("[moderation-join] router wiring failed — fail-open",
                       exc_info=True)

    # 1a. ChatMemberUpdated handler (F1: Slava return detection)
    dp.include_router(slava_presence_router)

    # 1b. ChatMemberUpdated handler (F7: Alan greeting video)
    dp.include_router(alan_greeting_router)

    # 1c. ChatMemberUpdated handler (раунд 7, T-777/T-778): lifecycle чатов —
    # my_chat_member ТОЛЬКО по событиям самого бота (узкий фильтр в
    # handlers/chat_lifecycle.py; чужие → UNHANDLED) + migrate_to_chat_id.
    # Инклуд-добавка рядом с slava_presence; порядок существующих не менять.
    dp.include_router(chat_lifecycle_router)
    # ── ASAP 7 (F5, P7-C-2): fallback-регистрация профиля группового чата
    # по первому сообщению (join-событие пропущено). Outer middleware на
    # dp.update — единая точка входа ДО диспетчеризации; thin/fail-open;
    # гейт CHAT_PROFILE_FALLBACK_ENABLED (env, default ON).
    try:
        from services.event_ingress import update_ingress_middleware as _event_ingress_mw
        dp.update.outer_middleware(_event_ingress_mw)
    except Exception:
        logger.warning("[event-ingress] middleware wiring failed — fail-open",
                       exc_info=True)
    dp.update.outer_middleware(chat_profile_fallback_middleware)
    # ASAP 3 Corrective §4.4 (A4/A5/A13): live-резолвер алиасов на каждый
    # update — handlers/media/tool видят сохранённое значение уже в
    # следующем ходе, без рестарта; contextvar изолирует параллельные чаты.
    dp.update.outer_middleware(_alias_scope_middleware)

    # 2. Kostik router — user ID 350803143
    dp.include_router(kostik_router)

    # 3. Alan router — user ID 138811255 (F6: reply engine, every 10 msgs)
    dp.include_router(alan_router)

    # 4. Dead Page trigger — reposts from @d_pages (NEW in V2)
    dp.include_router(dead_page_router)

    # 4a. Dead Page delete detection (Epic 52 / T-417, Section 61.6.4) — reply/quote
    # на УДАЛЁННЫЙ репост Славика (InaccessibleMessage). Позиция ДО war_alert/common/slavik.
    setup_dead_page_delete(db, bot.id)
    dp.include_router(dead_page_delete_router)

    # 4b. War Words Alert (F5v2) — keyword + channel repost alerts (Epic 10)
    dp.include_router(war_alert_router)

    # 4c. Common Service (Epic 15): otboy "отбой" + danger keywords → random media with quote
    dp.include_router(common_router)

    # 4d. Olya Service (Epic 19) — video from @ole4444444ka → random media (plain send)
    if hot.get("flags.olya_enabled", settings.OLYA_ENABLED):
        olya_relay = OlyaRelay(
            bot=bot,
            cooldown_seconds=hot.get("limits.olya_cooldown", settings.OLYA_COOLDOWN),
            media_base=hot.get("reactions.olya_media_base", settings.OLYA_MEDIA_BASE),
        )
        setup_olya(olya_relay)
        dp.include_router(olya_router)
        logger.info("Olya service enabled (cooldown=%.1fs)", hot.get("limits.olya_cooldown", settings.OLYA_COOLDOWN))
    else:
        logger.info("Olya service disabled (OLYA_ENABLED=False)")

    # 4e. Video Download (Epic 66, Section 70.7) — триггер «скачай <url>»;
    # консьюмит при триггере, НЕ-триггеры → UNHANDLED.
    # R10.15-4: роутер и сервис регистрируются ВСЕГДА (позиция 4e и порядок
    # роутеров НЕ меняются); горячий гейт `flags.download_enabled` перенесён
    # в сам хендлер → рантайм-включение флага не теряет сообщение (воркер
    # «спит» и отдаёт UNHANDLED до штатной пропагации).
    # Раунд 3 (T-688): ОБЩИЙ инстанс со ссылочными ветками 0e (создан в
    # summary-блоке) — один глобальный лок скачивания на процесс.
    downloader = _shared_video_downloader or VideoDownloader(
        settings.COBALT_API_URL, settings.DOWNLOAD_DIR)
    setup_video_download(downloader, db)
    dp.include_router(video_download_router)
    if hot.get("flags.download_enabled", settings.DOWNLOAD_ENABLED):
        logger.info("VideoDownloader enabled (cobalt=%s)",
                    settings.COBALT_API_URL)
    else:
        logger.info("VideoDownloader registered (hot-gated; "
                    "DOWNLOAD_ENABLED=False)")

    # 5. Slava router — user ID 479167456 (F3, F4 + catch-all; F5 moved to 4b)
    dp.include_router(slavik_router)

    # 6. Vasya router — text filters, no user restriction
    dp.include_router(vasya_router)

    logger.info("All routers registered (v2.4.0)")

    # ── Epic 14: Relay channel media group tracker ──
    @dp.channel_post(F.chat.id == hot.get("reactions.dead_page_relay_channel_id", settings.DEAD_PAGE_RELAY_CHANNEL_ID))
    async def track_relay_post(message: types.Message):
        """Track media_group_id for relay channel posts to enable album-aware forwarding."""
        if message.media_group_id:
            await db.save_relay_album_map(message.message_id, message.media_group_id)
            logger.debug(
                f"[relay_tracker] Indexed msg_id={message.message_id} "
                f"media_group_id={message.media_group_id}"
            )
        # Track Rich Messages (Bot API 10.2+) — log for diagnostics
        try:
            rich = message.rich_message
            if rich is not None:
                logger.info(
                    f"[relay_tracker] Rich Message indexed: msg_id={message.message_id}"
                )
        except AttributeError:
            pass
    logger.info("Relay channel media group tracker registered (Epic 14)")

    # ── MODERATION-MTPROTO-IDENTITY-01 (2026-12-07) ────────────────────────
    # Canonical identity/membership directory + supplementary MTProto read
    # source (Telethon, bot_token). Fail-open: missing api_id/api_hash,
    # package or network leaves ordinary chat/memory untouched; Bot API
    # observations still populate the registry.
    global _mtproto_identity, _participant_directory
    try:
        from services import participant_directory
        from services.mtproto_identity import MTProtoIdentityClient

        async def _mtproto_chat_ids():
            ids = set()
            try:
                ids.update(int(c) for c in await db.get_smart_chat_ids()
                           if c is not None)
            except Exception:      # noqa: BLE001
                pass
            try:
                cache = hot.get_config_cache()
                pg = cache.pg if cache is not None else None
                if pg is not None and getattr(pg, "pool", None) is not None:
                    rows = await pg.pool.fetch(
                        "SELECT chat_id FROM chat_profiles WHERE chat_id < 0")
                    ids.update(int(r["chat_id"]) for r in rows)
            except Exception:      # noqa: BLE001 — PG down: local ids only
                logger.info("[identity] PG chat list unavailable — local only")
            return sorted(cid for cid in ids if cid < 0)

        _mtproto_identity = MTProtoIdentityClient(
            db, bot=bot, chat_ids_provider=_mtproto_chat_ids)
        _participant_directory = participant_directory.ParticipantDirectory(
            db, bot=bot, mtproto=_mtproto_identity)
        participant_directory.set_runtime(_participant_directory)
        await _mtproto_identity.start()

        # Bot API observation: one outer middleware on the existing update
        # stream (no second dispatcher/handler chain, no router ordering risk).
        from handlers.participant_sync import ParticipantObservationMiddleware
        dp.update.outer_middleware(ParticipantObservationMiddleware())
        logger.info("[identity] participant directory ready | mtproto=%s",
                    _mtproto_identity.state().get("state"))
    except Exception:
        logger.warning("[identity] participant directory init failed — "
                       "fail-open", exc_info=True)

    # MEM-08-S2: ТОТ ЖЕ экземпляр `MemoryManager` уходит в web-приложение
    # (main() → create_app(memory=...)): гибридный поиск /api/memory/search
    # без него молча теряет векторный канал. Общего состояния/второго
    # инстанса не вводим — передача идёт явным возвращаемым значением.
    return memory


async def on_shutdown():
    """Cleanup resources on bot shutdown.

    MCA-01 §5.2 (T-3743): каждый closer выполняется НЕЗАВИСИМО — ошибка
    одного не мешает закрыть остальные (раньше первое исключение рвало всю
    цепочку и часть ресурсов оставалась незакрытой)."""
    logger.info("Bot shutting down...")
    # ── INC-SUMMARY-01 (17.10.2026): фаза Summary идёт ПЕРВОЙ — пока живы
    # БД/LLM, чтобы терминал in-flight прогона гарантированно записался.
    await _drain_summary_runs()

    async def _safe(name: str, closer) -> None:
        if closer is None:
            return
        # L-MCA01-2: CancelledError — это BaseException, а не Exception; без
        # её отдельного перехвата отмена в одном closer прервала бы цепочку и
        # остальные ресурсы не закрылись бы. Ловим BaseException, чтобы
        # гарантировать независимое закрытие каждого ресурса (spec §5.2).
        try:
            await closer()
        except BaseException:       # noqa: BLE001 — независимость closers
            logger.warning("[shutdown] closer failed | resource=%s", name,
                           exc_info=True)

    # F-STALL-01: снять loop-lag таймер до closers, чтобы штатная остановка
    # не давала ложных срабатываний на синхронных shutdown-операциях.
    await _safe("loop_lag_watchdog",
                _loop_lag_watchdog.shutdown if _loop_lag_watchdog else None)
    # MODERATION-MTPROTO-IDENTITY-01: close the supplementary MTProto client
    # before the SQLite database closer; the session lock is released too.
    await _safe("mtproto_identity",
                _mtproto_identity.stop if _mtproto_identity else None)
    await _safe("shop_refund_worker", _stop_shop_worker)
    await _safe("nostalgia_worker",
                _nostalgia_worker.stop if _nostalgia_worker else None)
    await _safe("anticliche_worker",
                _anticliche_worker.stop if _anticliche_worker else None)
    # MCA-19 (round 10.43): единый vision-планировщик — graceful shutdown.
    await _safe("vision_worker",
                _vision_worker.shutdown if _vision_worker else None)
    await _safe("dream_worker",
                _dream_worker.stop if _dream_worker else None)
    await _safe("lore_worker",
                _lore_worker.stop if _lore_worker else None)
    await _safe("lore_notify",
                _lore_notify.stop if _lore_notify else None)
    # F7/T-1764 (S10.18-7): lifecycle-остановка LISTEN-слушателя chat_params
    # (конвенция LoreNotify.stop(); отменяет фоновые invalidate-задачи).
    await _safe("chat_params_notify",
                _chat_params_notify.stop if _chat_params_notify else None)
    await _safe("uptime_heartbeat",
                _uptime_heartbeat.shutdown if _uptime_heartbeat else None)
    await _safe("goodmorning_scheduler",
                _goodmorning_scheduler.shutdown if _goodmorning_scheduler else None)
    try:
        from services import managed_directives as _managed_directives
        _managed_directives.set_settlement_handler(None)
        await _safe("managed_directives", _managed_directives.stop_scheduler)
    except Exception:
        logger.warning("[shutdown] managed_directives closer unavailable",
                       exc_info=True)
    try:
        from services import browser_use as _browser_use
        await _safe("browser_use", _browser_use.shutdown)
    except Exception:
        logger.warning("[shutdown] browser closer unavailable",
                       exc_info=True)
    await _safe("summary_service",
                _summary_service.shutdown if _summary_service else None)
    await _safe("memory_backup_service",
                _memory_backup_service.shutdown if _memory_backup_service else None)
    await _safe("memory_maintenance_service",
                _memory_maintenance_service.shutdown if _memory_maintenance_service else None)
    # ── Раунд 10.27 (mca-17a): фоновый контур телеметрии + watchdog
    # (финальный flush на shutdown; fail-open, каждый независимо).
    try:
        from services import mca_events as _mca_events
        from services import mca_watchdog as _mca_watchdog
        await _safe("mca_watchdog", _mca_watchdog.stop_watchdog)
        await _safe("mca_telemetry_flusher",
                    lambda: _mca_events.stop_telemetry_flusher(get_lore_db()))
    except Exception:
        logger.warning("[shutdown] mca observability stop failed",
                       exc_info=True)
    try:
        from services.llm_client import set_default_chat_llm
        set_default_chat_llm(None)
    except Exception:
        pass
    await _safe("llm_client",
                _llm_client.close if _llm_client else None)
    await _safe("search_aggregator",
                _search_aggregator.close if _search_aggregator else None)
    await _safe("web_extractor",
                _web_extractor.close if _web_extractor else None)
    await _safe("checkup_fetcher",
                _checkup_fetcher.close if _checkup_fetcher else None)
    await _safe("smart_cache", close_smart_cache)
    # ── INC-FIX-RESIDUAL (17.10.2026): runtime-SQLite закрывается ПОСЛЕДНИМ —
    # его пишут все closers выше (телеметрия/воркеры/кэш), а открытый
    # aiosqlite-коннект держит процесс на выходе (см. helper'ы ниже).
    await _safe("sqlite_db", _close_runtime_sqlite_db)


# ── INC-FIX-RESIDUAL (17.10.2026): почему процесс не выходил после `bye` ────
# Прод-факт 2.58.82: все graceful-фазы и `bye | elapsed_ms=523` отрабатывали,
# `[betterstack] shutdown flush` печатался — и дальше тишина до SIGKILL через
# 60 с (`State 'stop-sigterm' timed out`). Причина НЕ в сигналах (их фикс
# INC-SUMMARY-01 отработал) и НЕ в планировщике: у процесса оставался
# НЕзакрытый aiosqlite-коннект основного `DatabaseService` (создаётся в
# `on_startup`), а worker-thread aiosqlite (`core.py` — `Thread(...)` без
# `daemon=True`) НЕ демон: интерпретатор на `threading._shutdown()` ждёт его
# вечно, systemd добивает процесс по `TimeoutStopSec`. Закрытие коннекта шлёт
# воркеру stop-сигнал, поток завершается, процесс выходит сам.


async def _close_runtime_sqlite_db() -> None:
    """Закрыть runtime-SQLite (`DatabaseService` из `on_startup`).

    Вызывается из `on_shutdown` последним closer'ом: до этого момента SQLite
    пишут телеметрия, воркеры и кэш. Ref — явный владелец (`_runtime_sqlite_db`
    из `on_startup`), а не `lore_runtime`: та регистрация идёт в fail-open
    блоке и могла не случиться. Fail-open: ошибка закрытия логируется `_safe`,
    остановка не рвётся (диагностика остатка — `_leftover_sqlite_connections`)."""
    db = _runtime_sqlite_db
    if db is None:
        return
    await db.close()
    logger.info("[shutdown] runtime sqlite closed")


def _leftover_sqlite_connections() -> int:
    """Диагностика: сколько aiosqlite-соединений осталось ОТКРЫТЫМИ.

    Read-only (ничего не закрывает: соединением владеет его владелец, и
    «добор» за чужие коннекты — не дело остановки). Каждый открытый коннект
    держит НЕ-демон worker-thread (`aiosqlite/core.py`) → процесс не выйдет и
    получит SIGKILL; раньше это было НЕВИДИМО (60 с тишины в журнале после
    `bye`). Строка ниже делает причину явной, если дефект вернётся."""
    import gc
    try:
        import aiosqlite
    except Exception:            # pragma: no cover - зависимость есть всегда
        return 0
    alive = 0
    for obj in gc.get_objects():
        try:
            if isinstance(obj, aiosqlite.Connection) \
                    and getattr(obj, "_running", False):
                alive += 1
        except Exception:        # pragma: no cover - диагностика не бросает
            continue
    return alive


async def _stop_polling_task(dp, polling, *, budget: float = 5.0) -> bool:
    """Остановить aiogram-polling ШТАТНО (bounded), не только отменой таски.

    INC-FIX-RESIDUAL: `polling.cancel()` отменял внешнюю таску
    (`Dispatcher.start_polling`), а его ВНУТРЕННЯЯ таска `Dispatcher._polling`
    оставалась живой — продолжала ходить в Telegram и обрабатывать апдейты
    уже ПОСЛЕ фазы `stopping`, а гасилась лишь в cleanup `asyncio.run` (в
    прод-журнале — «Polling stopped for bot …» через 0.36 с ПОСЛЕ `bye`).
    Штатный путь aiogram — `dp.stop_polling()`: выставляет stop-сигнал, сам
    снимает внутренние таски, закрывает сессию и проставляет `_stopped_signal`.

    Бюджет ограничен: не стартовал/упал/не уложился — возвращаем False, и
    вызывающий идёт прежним путём (`cancel()`). Ничего не бросает."""
    started = time.monotonic()
    graceful = False
    try:
        if polling.done():
            graceful = True      # уже остановлен/упал — гасить нечего
        else:
            await asyncio.wait_for(dp.stop_polling(), timeout=budget)
            graceful = True
    except Exception as exc:
        logger.warning(
            "[shutdown] graceful polling stop unavailable (%s: %s) — "
            "fallback cancel", type(exc).__name__, exc)
    logger.info("[shutdown] polling stop | graceful=%s | elapsed_ms=%d",
                graceful, int((time.monotonic() - started) * 1000))
    return graceful


async def _recover_orphan_summary_runs(db) -> None:
    """INC-SUMMARY-01 (startup-recovery, 17.10.2026): терминал для
    нетерминальных Summary-ранов убитого/упавшего процесса.

    Процесс, убитый SIGKILL'ом (рестарт деплоя) или упавший, оставлял run-row
    без терминала: `finally` корутины не исполнялся, а финализатора не было
    (watchdog репает только `task_jobs`) → UI/Oversight вечно выводил
    «running» из start-события без DONE (прод-инцидент 17.10).

    На старте живых владельцев нет по определению: ран БЕЗ durable окна
    закрывается FAILED/reason (reuse stale-closer — без дубля логики), ран
    С окном НЕ трогается (докатывается по контракту resume §21). Свежий ран
    (младше grace-окна) не трогается — это может быть ран другого живого
    процесса. Fail-open; OFF `SUMMARY_PREGEN_BOUNDS_ENABLED` → прежнее
    поведение (как у stale-closer'а полосы)."""
    try:
        from services import mca_gates as _mca_gates
        if not _mca_gates.summary_pregen_bounds_enabled():
            return
        from services import summary_run_store as _srs
        orphans = await _srs.close_orphan_runs(db)
        if orphans:
            logger.warning(
                "[shutdown] startup recovery: закрыто %d нетерминальных "
                "Summary-ранов без живого владельца | run_ids=%s",
                len(orphans), [o.get("run_id") for o in orphans])
        else:
            logger.info(
                "[shutdown] startup recovery: нетерминальных Summary-ранов "
                "без живого владельца нет")
    except Exception:            # pragma: no cover - fail-open
        logger.warning("[shutdown] startup recovery failed — fail-open",
                       exc_info=True)


async def _drain_summary_runs() -> None:
    """INC-SUMMARY-01 (17.10.2026): грациозная остановка Summary.

    Фазы (по одной честной строке в журнале): ``stopping`` — планировщик
    снят, новые прогоны не принимаются; ``draining N`` — in-flight прогоны
    отменены; ``finalized M`` — терминал записан. Бюджет дренажа — env-ось
    `SUMMARY_SHUTDOWN_DRAIN_SECONDS` (default 20 с, заметно меньше systemd
    `TimeoutStopSec=60 с`). Публикация/идемпотентность не трогаются:
    повторной отправки не бывает, данные памяти не удаляются."""
    if _summary_service is None:
        return
    try:
        await _summary_service.stop_accepting()
    except Exception:            # pragma: no cover - fail-open
        logger.warning("[shutdown] summary stop-accepting failed — fail-open",
                       exc_info=True)
    try:
        stats = await _summary_service.drain_runs()
        logger.info(
            "[shutdown] summary drain done | in_flight=%s | cancelled=%s | "
            "finalized=%s | left=%s | elapsed_ms=%s",
            stats.get("in_flight"), stats.get("cancelled"),
            stats.get("finalized"), stats.get("left"),
            int(float(stats.get("elapsed_s") or 0.0) * 1000))
    except Exception:            # pragma: no cover - fail-open
        logger.warning("[shutdown] summary drain failed — fail-open",
                       exc_info=True)


# ── Раунд 10.18 (F7 settings-worker-sync, T-1764, ADR-1018-7 D6):
# LISTEN chat_params_updated → инвалидация ChatParamsCache. Закрывает
# кросс-процессный рассинхрон (web-процесс пишет слой чата → бот-процесс
# видит изменение немедленно, а не по TTL 120с). Фикс R10.18-1: слушаем на
# ОТДЕЛЬНОМ прямом соединении (`ChatParamsNotify` → asyncpg.connect + backoff),
# а не на пуле — у `asyncpg.Pool` нет `add_listener` (asyncpg 0.31.0).
# Fail-open: нет DSN/ошибка LISTEN → WARNING, бот живёт на TTL.
_chat_params_notify: ChatParamsNotify | None = None
_chat_params_listener_task: asyncio.Task | None = None


async def _start_chat_params_listener(pg) -> asyncio.Task | None:
    """Поднять фоновую LISTEN-таску (None — PG/DSN недоступен, TTL-фолбэк)."""
    global _chat_params_notify
    dsn = getattr(pg, "dsn", None) if pg is not None else None
    if not dsn:
        logger.warning(
            "[chat_params] listen unavailable — TTL fallback (120s)")
        return None
    _chat_params_notify = ChatParamsNotify(dsn)
    return asyncio.create_task(_chat_params_notify.start())


# ── INC-SUMMARY-01 (17.10.2026): SIGTERM/SIGINT → shutdown процесса ─────────
# Прод-инцидент: каждый рестарт с 12.10 заканчивался SIGKILL через 60 с
# (`State 'stop-sigterm' timed out`), `on_shutdown` не исполнялся вовсе.
# Причина: SIGTERM-хендлер переустанавливал aiogram (`start_polling` →
# `handle_signals=True` → `loop.add_signal_handler` ПОСЛЕ uvicorn'а), поэтому
# `server.should_exit` не выставлялся, `main()` навсегда оставался в
# `server.serve()`, а `stop_event` никто не ожидал (watcher-таска была
# создана, но не использовалась). Фикс: aiogram не трогает сигналы
# (`handle_signals=False`), хендлером становится `request_shutdown` (тот же
# путь, что у dev-stop: stop_event + server.should_exit), а `stop_event`
# получил реального потребителя (watcher).
# ВНИМАНИЕ (пин T-5150): в комментариях не писать литералы старт-порядка
# (serve/on_startup/uvicorn.Server) — `src.index(...)` в
# `test_t5150_startup_migrations_round1046` берёт ПЕРВОЕ вхождение и по нему
# проверяет порядок запуска.
_SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)


def _install_signal_handlers(loop, request_shutdown) -> tuple[int, ...]:
    """SIGTERM/SIGINT → ``request_shutdown`` (идемпотентный graceful-stop).

    POSIX — ``loop.add_signal_handler``; Windows-дев — ``signal.signal`` +
    ``call_soon_threadsafe`` (там ``add_signal_handler`` не поддерживается).
    Fail-open: ничего не установилось → пустой кортеж (прежнее поведение,
    Ctrl+C обрабатывается как раньше)."""
    installed: list[int] = []
    for sig in _SHUTDOWN_SIGNALS:
        try:
            loop.add_signal_handler(sig, request_shutdown)
            installed.append(int(sig))
            continue
        except (NotImplementedError, ValueError, RuntimeError, OSError):
            pass
        try:
            signal.signal(
                sig,
                lambda *_a: loop.call_soon_threadsafe(request_shutdown))
            installed.append(int(sig))
        except (ValueError, OSError, RuntimeError):
            pass
    return tuple(installed)


async def main():
    # ── Epic 85 (84.15.4): флаг-файл stop. Обнаружен → удаляем (F12: обычный
    # ручной старт чистит следы прошлого stop) → мгновенный exit 0 — страховка
    # от рестарт-петли Restart=always (exit 0 = успех, systemd НЕ ретраит).
    if ControlService.flag_file_exists():
        logger.warning("[control] flag-file %s обнаружен — удалён, "
                       "мгновенный exit 0", ControlService.FLAG_FILE_NAME)
        ControlService().remove_flag_file()
        return

    # ── Epic 85 (84.11.2): started_at — первая строка main().
    status.mark_started()

    # ── Epic 85 (84.4): ConfigCache ДО on_startup — горячие точки (T-619)
    # видят кэш; PG down → WARNING, бот работает на settings-дефолтах (R6).
    cache = ConfigCache()
    await cache.init()
    set_config_cache(cache)
    # ── Раунд 10 (F-7 §4.3): per-chat слой chat_params (кэш + NOTIFY). ──
    # Рядом с ConfigCache; PG down → кэш fail-open (пустой), бот жив.
    from services.chat_params import ChatParamsCache, set_chat_params_cache
    set_chat_params_cache(ChatParamsCache(cache.pg))
    # F7/T-1764: подписчик NOTIFY chat_params_updated (fail-open, нет пула →
    # WARNING + TTL 120с как осознанная граница).
    global _chat_params_listener_task
    _chat_params_listener_task = await _start_chat_params_listener(cache.pg)
    # ── Раунд 10 (F-10 §5): runtime-PG для worker_budget (воркеры/API). ──
    from services.worker_budget import set_worker_budget_pg
    set_worker_budget_pg(cache.pg)

    # ── Раунд 10.23 (F4, ADR-1023-4 D3): runtime-PG + прогрев in-process
    # правил динамического анти-клише кэша. Fail-open: PG down/битый JSON →
    # пустой набор (детектор работает на захардкоженном списке).
    anticliche_cache.set_runtime_pg(cache.pg)
    try:
        await anticliche_cache.load_rules(cache.pg)
    except Exception:
        logger.warning("[anticliche] cache warm failed — fail-open",
                       exc_info=True)

    # ── Раунд 10.14 (F2 persona-storage-core, spec §3.3/T-1493): прогрев
    # in-memory кэша глобального имени бота (sync-триггер обращения).
    # Fail-open: PG down → пустое имя, бот работает как раньше.
    from services.bot_persona import load_global_cache
    await load_global_cache()

    # ── EVOL-016/012 (30.10.2026): релизная политика промптов — делегатор.
    # Активацию решает автомат по метке заводской ревизии + печати
    # (prompt_release_policy.apply_release); строковые лестницы канонов и
    # барьер «кастом юзера НЕ трогаем» сняты (решение владельца 29.10.2026).
    # PG down → skip с INFO (активация из констант запрещена).
    from services.prompt_migrations import migrate_prompt_canons
    await migrate_prompt_canons(cache)

    # ── F2 sleep-manual-cascade-badges (spec §4.1, T-1714/T-1769): ослабление
    # порогов дистилляции Сна. Идемпотентно: заменяем PG-значение ТОЛЬКО если
    # оно равно прежнему дефолту (3/12/5/5/30/60000/30); кастом владельца не
    # трогаем (WARNING); PG down → skip. Отдельный модуль config_migrations —
    # prompt_migrations не трогаем (канон промптов Личности не меняется).
    from services.config_migrations import migrate_dream_thresholds
    await migrate_dream_thresholds(cache)

    # ── S10.19-8 (F3/ADR-1019-2 D5): новые глобальные дефолты бюджетов не
    # доезжали до прода (сид `ON CONFLICT DO NOTHING`). Идемпотентная миграция:
    # меняем только значения, равные прежним дефолтам (25/100000, 35/100000).
    from services.config_migrations import migrate_global_budget_defaults
    await migrate_global_budget_defaults(cache)

    # ── F4 (10.19, ADR-1019-4 D3): расширение дефолтов контекста
    # (1000/500/4000 → 5000/3000/16000). Идемпотентно: только значения,
    # равные прежнему дефолту; кастом — WARNING; null/нет ключа → skip.
    from services.config_migrations import migrate_context_limit_defaults
    await migrate_context_limit_defaults(cache)

    # ── P0 SMART transport (2.58.206): дефолты транспорта LLM — таймаут
    # одного HTTP-ответа 30 → 180с, предел одной основной попытки 60 → 360с.
    # Идемпотентно: нет ключа → запись нового дефолта; == прежнему дефолту →
    # обновление; кастом владельца сохраняется; PG down → skip. Выполняется
    # ДО создания LLMClient (клиент читает эти ключи при создании и на входе
    # каждого вызова).
    from services.config_migrations import migrate_llm_guard_defaults
    await migrate_llm_guard_defaults(cache)

    # ── F2 (10.23, ADR-1023-2 §3.1): legacy-ключ окна фактчека
    # (`limits.factcheck_context_messages`) → одноразовый перенос значения в
    # `limits.factcheck_context_before`. Идемпотентно, кастом before не трогает,
    # legacy-значение сохраняется (обратимость), PG down → skip. Δ каталога: +2.
    from services.config_migrations import migrate_factcheck_context_defaults
    await migrate_factcheck_context_defaults(cache)

    # ── Решение владельца 25.10.2026: широкий контекст фактчека включён по
    # умолчанию. Одноразово поднимаем сохранённый false (наследство прежнего
    # дефолта); маркер не даёт рестартам перетирать ручное выключение.
    # PG down → skip без маркера.
    from services.config_migrations import (
        migrate_factcheck_wide_context_default,
    )
    await migrate_factcheck_wide_context_default(cache)

    # ── F5 (10.23, ADR-1023-5 §D1/§D3): дефолтный провайдер генерации
    # изображений (Pollinations, flux, POST). Идемпотентно: пишем только
    # отсутствующие/пустые ключи, кастом не трогаем, ключ-секрет НЕ
    # записывается (только .env/UI). PG down → skip.
    from services.config_migrations import migrate_image_provider_defaults
    await migrate_image_provider_defaults(cache)

    # ── F4 (10.21, ADR-1021-4 §3.3): принудительное снижение порога глубокого
    # сна при ветке B аудита. По умолчанию ВЫКЛЮЧЕНО (ветка A: флаги OFF) —
    # env-only рубильник DEEP_SLEEP_THRESHOLD_MIGRATION_ENABLED. Идемпотентно,
    # кастом не трогает, PG down → skip; Δ каталога = 0.
    from services.config_migrations import migrate_deep_sleep_thresholds
    await migrate_deep_sleep_thresholds(cache)

    # ── F3 (10.19, ADR-1019-8 D4): сид настроек чатов — эксклюзивные per-chat настройки
    # из config/chat_settings_seed.json (retention 0=вечно, бюджеты/контекст −1).
    # Идемпотентно (повторный прогон — no-op), fail-open: PG down/нет файла →
    # WARNING, бот жив. Id чата — только в данных сида (не в бизнес-логике).
    try:
        from services.chat_settings_seed import apply_chat_settings_seed
        await apply_chat_settings_seed(cache.pg)
    except Exception:
        logger.warning("[chat_settings_seed] применение не удалось — fail-open",
                       exc_info=True)

    # ── Раунд 3 (3.7/C2, T-697): легаси-NULL TTL bot_direct_reply в PG → 30
    # (сид поставит 30, если ключа нет; 0/число — явный выбор, не трогаем).
    from services.summary_memory import migrate_direct_reply_ttl_default
    await migrate_direct_reply_ttl_default(cache)

    # SHOP-CHAT-CONFIG-CORE-01: one-time atomic pricing migration (chat-scoped
    # main-chat tariffs + global free + marker). Fail-closed on fingerprint
    # mismatch; startup continues, but affected products are not sellable.
    try:
        from services.shop_config_migrations import (
            run_shop_pricing_migration as _run_shop_pricing_migration,
        )
        _shop_migration_report = await _run_shop_pricing_migration(cache)
        logger.info("[shop-migration] startup report | state=%s",
                    _shop_migration_report.get("state"))
    except Exception:
        logger.warning("[shop-migration] startup migration failed — shop "
                       "pricing stays fail-closed for unmarked legacy",
                       exc_info=True)

    # MODERATION-PRICING-ARCH-01 §17: migrate the 2026-12-05 commercial rows
    # to the final per-action schema (one shared grid, four long-action modes,
    # explicit one-shot prices, no separate permanent-ban price source).
    try:
        from services.shop_config_migrations import (
            run_moderation_pricing_migration
            as _run_moderation_pricing_migration,
        )
        _moderation_pricing_report = await \
            _run_moderation_pricing_migration(cache)
        logger.info("[moderation-pricing-migration] startup report | state=%s",
                    _moderation_pricing_report.get("state"))
    except Exception:
        logger.warning("[moderation-pricing-migration] startup migration "
                       "failed — moderation pricing stays fail-closed",
                       exc_info=True)

    # P0-C (2026-12-16): read-only capability validation of configured chat
    # routes before the runtime serves traffic. Rejected legs are logged with
    # category/reason (no config writes, no secrets); runtime re-validates on
    # every call so hot fixes apply without restart.
    try:
        from services.model_slots import log_chat_route_validation
        log_chat_route_validation()
    except Exception:
        logger.warning("[provider-routing] startup validation failed — "
                       "fail-open", exc_info=True)

    # MEM-08-S2: on_startup() отдаёт ЕДИНСТВЕННЫЙ MemoryManager процесса —
    # он же уходит в web-приложение для гибридного поиска (второй инстанс
    # не создаётся, общего глобального состояния не вводим).
    memory = await on_startup()
    logger.info("Bot started, listening for messages...")
    print("Бот запущен и слушает чат...")

    # ── Epic 85 (84.11.3, T-630): heartbeat аптайма (60с) + автоочистка.
    global _uptime_heartbeat
    _uptime_heartbeat = UptimeHeartbeatService(pg=cache.pg)
    _uptime_heartbeat.start()

    # ── Epic 85 (84.4, T-615): ОДИН event loop — uvicorn.server.serve() +
    # polling-таска. uvicorn.run() и потоки ЗАПРЕЩЕНЫ (R2).
    stop_event = asyncio.Event()
    server_holder: list[uvicorn.Server | None] = [None]

    def request_shutdown() -> None:
        """F1 (84.15.4): dev restart/stop = graceful exit — должен ОСТАНАВЛИВАТЬ
        и polling, и uvicorn: stop_event (watcher) + server.should_exit
        (иначе serve() живёт вечно и колбэк никого не останавливает)."""
        stop_event.set()
        if server_holder[0] is not None:
            server_holder[0].should_exit = True

    control = ControlService(request_shutdown=request_shutdown)
    # UI-полировка TMA: web-api ходит в Bot API через единый runtime-держатель
    # (аватар-прокси /api/avatar/* и обогащение /api/chat_lore title/username).
    set_web_bot(bot)
    # MEM-08-S2: тот же MemoryManager (из on_startup) уходит в web-приложение —
    # гибридный поиск /api/memory/search без него молчит.
    app = create_app(cache, control=control, memory=memory)
    web_port = int(os.getenv("WEB_PORT", "8000"))
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=web_port,
        loop="auto",            # R3: asyncio на Windows-деве, uvloop на проде
        log_level="warning",
        log_config=None,        # hotfix 30.08.2026: НЕ запускать дефолтный
        # dictConfig uvicorn — его _clearExistingHandlers → logging.shutdown()
        # закрывает BetterStackHandler и его фоновый флашер (прод-инцидент
        # Epic 85: процесс «active», но polling/webapp/heartbeat не стартуют).
    ))
    server_holder[0] = server
    # INC-SUMMARY-01: `handle_signals=False` — SIGTERM/SIGINT обрабатывает
    # ТОЛЬКО наш хендлер ниже. Иначе aiogram (handle_signals=True, default)
    # переустанавливает хендлер последним и `server.should_exit` не
    # выставляется → serve() не завершается → graceful shutdown не наступает
    # (прод: SIGKILL через 60 с, фантом `running` у Summary-прогона).
    # MODERATION-MTPROTO-IDENTITY-01: keep every existing update type and
    # explicitly subscribe to chat_member/my_chat_member so membership changes
    # reach the canonical directory; ordinary updates are not dropped.
    allowed_updates = None
    try:
        allowed_updates = list(dp.resolve_used_update_types())
    except Exception:      # noqa: BLE001 — aiogram resolves its own defaults
        allowed_updates = None
    if allowed_updates is not None:
        for _update_type in ("chat_member", "my_chat_member",
                             "chat_join_request"):
            if _update_type not in allowed_updates:
                allowed_updates.append(_update_type)
    polling = asyncio.create_task(dp.start_polling(
        bot, handle_signals=False, allowed_updates=allowed_updates))
    status.set_polling_state("polling")

    def _watch_polling(task: asyncio.Task) -> None:
        """84.11.2: state polling_error — задача polling done() с exception."""
        if task.cancelled():
            status.set_polling_state("stopped")   # штатная остановка (SIGTERM)
            return
        exc = task.exception()
        status.set_polling_state("polling_error" if exc is not None
                                 else "stopped")
        if exc is not None:
            logger.error("polling task crashed", exc_info=exc)

    polling.add_done_callback(_watch_polling)

    # ── Graceful shutdown (84.15.5/T-642): SIGTERM/SIGINT → корректная
    # остановка ≤10с (polling.cancel + on_shutdown + PG-пул).
    # INC-SUMMARY-01: хендлер — `request_shutdown` (stop_event + should_exit);
    # раньше здесь стоял только `stop_event.set`, который ничего не
    # останавливал (watcher никто не ожидал) → процесс жил до SIGKILL.
    loop = asyncio.get_running_loop()
    installed_signals = _install_signal_handlers(loop, request_shutdown)
    logger.info("[shutdown] signal handlers installed | signals=%s",
                installed_signals or "none (KeyboardInterrupt only)")

    async def _watch_stop_event() -> None:
        """stop_event → request_shutdown: единственный потребитель события
        (раньше таска создавалась и отменялась, не влияя ни на что)."""
        await stop_event.wait()
        request_shutdown()

    watcher = asyncio.create_task(_watch_stop_event())

    try:
        await server.serve()
    finally:
        shutdown_started = time.monotonic()
        stop_event.set()
        # ── INC-SUMMARY-01: фаза `stopping` ДО отмены polling — новые тики
        # крона не стартуют (планировщик снят), генератор не принимает новые
        # прогоны. Drain/терминал in-flight прогонов — в `on_shutdown`.
        try:
            if _summary_service is not None:
                await _summary_service.stop_accepting()
        except Exception:        # pragma: no cover - fail-open
            logger.warning("[shutdown] summary stop-accepting failed — "
                           "fail-open", exc_info=True)
        # INC-FIX-RESIDUAL: сначала ШТАТНАЯ остановка polling (bounded, снимает
        # внутренние таски aiogram — см. `_stop_polling_task`), затем прежний
        # `cancel()` как страховка (no-op, если таска уже завершена).
        await _stop_polling_task(dp, polling)
        polling.cancel()
        watcher.cancel()
        try:
            await polling
        except asyncio.CancelledError:
            pass
        except Exception:
            # polling уже упал ДО остановки — не роняем main (state
            # polling_error выставлен в _watch_polling, R6: бот отдаёт статус)
            logger.error("polling finished with error during shutdown",
                         exc_info=True)
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
        server.should_exit = True
        # F7/T-1764: снять LISTEN-таску до закрытия PG-пула (fail-open);
        # полноценный lifecycle — `_chat_params_notify.stop()` в on_shutdown.
        if _chat_params_listener_task is not None:
            _chat_params_listener_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await _chat_params_listener_task
        await on_shutdown()
        await cache.close()
        # INC-FIX-RESIDUAL: если после всех closers остались ОТКРЫТЫЕ
        # aiosqlite-соединения — процесс не выйдет (их worker-thread не демон)
        # и получит SIGKILL. Причина теперь видна в журнале, а не «тишиной».
        leftovers = _leftover_sqlite_connections()
        if leftovers:
            logger.warning(
                "SUMMARY_SHUTDOWN_SQLITE_LEFTOVER | open=%d — worker-thread "
                "aiosqlite не демон: процесс не выйдет сам и получит SIGKILL "
                "(владелец соединения обязан закрыть его своим closer'ом)",
                leftovers)
        logger.info("[shutdown] bye | elapsed_ms=%d",
                    int((time.monotonic() - shutdown_started) * 1000))
        # ── Раунд 4 (3.1.6/3.1.4, FR-B3): мягкое закрытие логов — САМЫЙ конец
        # процесса (после on_shutdown/cache.close, в финальном finally):
        # logging.shutdown() делает close() всех хендлеров → BetterStackHandler
        # досылает остаток буфера (≤2000 событий; SIGKILL/TimeoutStopSec —
        # документированная потеря буфера, как было с logtail).
        logger.info("[betterstack] shutdown flush")
        try:
            logging.shutdown()
        except Exception:
            pass


if __name__ == '__main__':
    asyncio.run(main())