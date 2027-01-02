"""Epic 33 — SmartSearch handler (R33-4, D106/D107, Section 42.7.2).

Роутер 0d (после 0c factcheck, ДО 0:admin). Observer-стиль (прецедент 0a
summary_observer): не-триггер → return UNHANDLED, любой ответ → консьюм.
Триггер: «найди/поищи/загугли» + регулярка ДОСЛОВНО из ТЗ R33-4
(не «улучшать»; квирки — по ТЗ).

Reply-таргеты (контракт R33-4): ВСЕ ответы (выжимка, 5.1, 5.2, 5.4a, 5.5) —
реплаем на message.message_id. Кулдаун SEARCH_COOLDOWN_SECONDS per (chat, user),
независимый от фактчека (отдельный CooldownTracker, D107).
"""
import logging
import random
import re
import time

from aiogram import Bot, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED

from config.settings import settings
from services import command_prefix
from services import command_registry
from services import feature_gates
from services import hot_config as hot
from services.canonical_context import (
    SpeechProjection,
    emit_speech_projection_event,
)
from services.llm_client import LLMBadResponseError, LLMError
from services.persistent_throttling import (
    cooldown_refresh,
    cooldown_remaining,
    cooldown_touch,
    make_cooldown,
)
from services import search_limits
from services.search_aggregator import AllSearchEnginesFailedException
from services.smartmodule_concurrency import (
    get_smartmodule_concurrency_pool,
    smartmodule_wait_seconds,
)
from services.smartmodule_phrases import (
    LLM_ERROR_PHRASES,
    SEARCH_EMPTY_QUERY_PHRASES,
    SEARCH_ERROR_PHRASES,
    SMARTMODULE_BUSY_PHRASES,
)
from services.smartmodule_throttling import CooldownTracker
from services.smartmodule_utils import (
    _reply,
    react_moai,
    send_chunked_reply,
    throttle_phrase,
)
from services.typing_manager import typing_active

logger = logging.getLogger(__name__)

search_router = Router(name="smartsearch")

_service = None                                   # SearchService (DI)
_db = None                                        # Database (Epic 65: chat_context DI)
_cooldown = CooldownTracker(settings.SEARCH_COOLDOWN_SECONDS)

# Раунд 10.15 (F6, T-1595): обязательный префикс (Имя персоны / «Бот,»).
# Тело ищется уже ПОСЛЕ снятия префикса (см. _parse_search_query).
# ТЗ R33-4: `^(?i)(?:найди|поищи|загугли)(?:[\s,:]+)(?:мне\s+|пожалуйста\s+)?(.+)$`.
# Python 3.12 отвергает inline-флаг `(?i)` после `^` (re.error: global flags not
# at the start) — семантика сохранена переносом флага в re.IGNORECASE
# (применяется ко всему паттерну — эквивалентно (?i)). Не «улучшать»; квирки — по ТЗ:
_SEARCH_QUERY_RE = re.compile(
    r"^(?:найди|поищи|загугли)(?:[\s,:]+)(?:мне\s+|пожалуйста\s+)?(.+)$",
    re.IGNORECASE,
)


async def _speak_template(chat_id: int, template: str, *,
                          instruction: str, situation: str = "") -> str:
    """Short status/error phrase is an exact protected server record."""
    try:
        from services import prompt_composer as _pc
        llm = getattr(_service, "llm", None) if _service is not None else None
        tpl = (template if isinstance(template, _pc.ProtectedText) else
               _pc.ProtectedText(str(template or ""),
                                 protected=(str(template or ""),)))
        return await _pc.authorial_template(
            chat_id=int(chat_id), llm=llm, template=tpl,
            instruction=instruction, situation=situation,
            task_id="search.digest")
    except Exception:
        return template


async def _speak_reply(bot, chat_id: int, template: str, *,
                      instruction: str, situation: str = "",
                      reply_to_message_id: int | None = None) -> None:
    spoken = await _speak_template(
        int(chat_id), template, instruction=instruction,
        situation=situation)
    await _reply(bot, chat_id, spoken, reply_to_message_id)


def setup_search(service, db=None) -> None:
    """DI: SearchService. Вызывается из bot.py on_startup (42.8).
    Epic 60 (63.1): db + THROTTLE_PERSISTENT_ENABLED → персистентный кулдаун
    (throttle_state, scope='search'). Epic 65: db → окно chat_context."""
    global _service, _cooldown, _db
    _service = service
    _db = db
    _cooldown = make_cooldown("search", settings.SEARCH_COOLDOWN_SECONDS, db)


async def _fetch_chat_context(
    chat_id: int,
    limit: int | None,
    *,
    query: str = "",
    mode=None,
    trigger_message_id: int | None = None,
) -> str:
    """Adaptive (auto) or explicit-manual chat context for SmartSearch.

    * ``auto``: uses the shared context composer policy
      (``direct_context_composer.fresh_tail_min_messages``) and relevance
      selection instead of the legacy fixed last-N value; the builder keeps
      its existing character budget and media/readiness behavior.
    * ``manual`` / ``legacy_manual``: uses the explicit saved
      ``limits.search_context_messages`` value.

    Fail-open: database errors → '' (same as before)."""
    from services.chat_context import build_chat_context     # локальный импорт — без циклов
    if _db is None:
        return ""
    resolved_mode = ""
    try:
        if mode is not None:
            resolved_mode = str(getattr(mode, "mode", "") or "")
    except Exception:
        resolved_mode = ""
    if resolved_mode not in ("manual", "legacy_manual"):
        # Adaptive auto context: existing shared composer tail policy + query-
        # relevance ordering, not a fixed six-message window.
        try:
            from services import direct_context_composer as _dcc
            pool = max(1, int(_dcc.fresh_tail_min_messages()))
        except Exception:
            pool = 20
        relevant = True
    else:
        if limit is None:
            limit = 0
        try:
            pool = int(limit)
        except (TypeError, ValueError):
            pool = 0
        relevant = False
    if pool <= 0:
        return ""
    try:
        rows = await _db.get_recent_messages(chat_id, pool)
        if relevant and rows and query:
            try:
                from services import direct_context_composer as _dcc
                rows = _dcc.select_middle(
                    list(rows), query=str(query), chain_tg_ids=set(),
                    participant_ids=set(), top_k=0)
            except Exception:
                pass
        # Rework R1 (H-2): прод-шов renderer'а D9 (гейт внутри — OFF →
        # байт-в-байт прежний контекст).
        # ASAP-VISION-SYNC-01 §4.6 (review-fix2, P2): поиск идёт по ВСЕЙ
        # публикации — фото с подписью тоже получает содержимое картинки
        # (OCR/описание или честный статус), иначе ответ строится по подписи.
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§9.3 п.3 «ответы по инструментам
        # и поиску»): окно поиска — речевая поверхность, поэтому строки идут
        # через ОБЩУЮ проекцию этого запроса (метки/автор/«Переслано:» вместо
        # `tg:`/uid); рубильник OFF → прежний сырой канон байт-в-байт.
        projection = SpeechProjection(
            run_id=f"search:{int(chat_id)}:{int(time.time())}")
        block = await build_chat_context(
            _db, rows, chat_id=chat_id,
            trigger_message_id=trigger_message_id,
            media_for_captioned=True,
            projection=projection)
        # Обратная карта прогона (§4.2 п.5): у поиска нет run-манифеста
        # композера, поэтому единственный носитель пар «метка → ID» —
        # защищённое событие трассы (только ID/счётчики, без текстов).
        emit_speech_projection_event(projection, chat_id=chat_id,
                                     run_id=projection.run_id)
        return block
    except Exception:
        logger.warning("[smartsearch] chat context fetch failed | chat=%s",
                       chat_id, exc_info=True)
        return ""


def _parse_search_query(raw: str) -> str | None:
    """None = не триггер → UNHANDLED; "" = триггер без тела → 5.2; иначе — тело запроса.

    Раунд 10.15 (F6): сначала снимается обязательный префикс (Имя/«Бот,»);
    нет префикса → None (bare-триггеры больше не работают). Триггер и тело
    ищутся в ОСТАТКЕ по search-группе канонического реестра."""
    tok, text = command_prefix.split_prefix(str(raw or "").strip())
    if tok is None:
        return None
    text = text.strip()
    m = _SEARCH_QUERY_RE.match(text)
    if m:
        return m.group(1).strip()
    return "" if command_registry.matches_group("search", text) else None


async def _delegate_full_goal_to_direct(message, bot, query: str) -> bool:
    """Hand an addressed search turn to the full semantic Direct runtime.

    The early search shortcut may finish only if the whole user goal is a
    search.  When the canonical Direct service is present, it receives the
    complete original message (not the stripped search remainder) so the
    existing adaptive planner can combine search with any other available
    operation; the simple command path remains the fallback when that runtime
    is not wired (standalone module/tests).
    """
    if not str(query or "").strip():
        return False
    try:
        from handlers import direct_chat as _direct_chat
        service = getattr(_direct_chat, "_service", None)
        user = getattr(message, "from_user", None)
        if service is None or user is None \
                or not callable(getattr(service, "handle", None)):
            return False
        await service.handle(bot, message, user)
        return True
    except Exception as exc:      # noqa: BLE001 — fall back to fast path
        logger.warning("[smartsearch] direct full-goal delegation failed | "
                       "chat=%s | error=%s",
                       getattr(getattr(message, "chat", None), "id", None),
                       type(exc).__name__)
        return False


async def _run_search_fast_path(message: types.Message, bot: Bot, query: str) -> None:
    """Execute the existing fast SmartSearch command path for a parsed query."""
    user_id = message.from_user.id if message.from_user else 0
    logger.info("[smartsearch] triggered | chat=%s user=%s", message.chat.id, user_id)
    if not query:                              # 5.2 → БЕЗ обращения к поисковикам
        # Empty query never consumes cooldown (S6 mode contract).
        _empty_text = await _speak_template(
            message.chat.id, random.choice(SEARCH_EMPTY_QUERY_PHRASES),
            instruction=("Коротко попроси в действующей роли уточнить, что "
                         "именно нужно найти. Не выдумывай запрос."))
        await _reply(bot, message.chat.id, _empty_text,
                     message.message_id)
        return
    cooldown_res = await search_limits.resolve_cooldown_mode(message.chat.id)
    manual_cooldown = search_limits.cooldown_seconds_from_resolution(
        cooldown_res)
    if manual_cooldown is not None:
        cooldown_refresh(_cooldown, manual_cooldown)
        remaining = await cooldown_remaining(
            _cooldown, message.chat.id, user_id)
        if remaining > 0:                      # 5.1 → message.message_id
            await _speak_reply(
                bot, message.chat.id, throttle_phrase(remaining),
                instruction=("Коротко передай в действующей роли, что поиск "
                             "слишком частый и нужно подождать указанное "
                             "время."),
                reply_to_message_id=message.message_id)
            return
    # EVOL-031 (30.10.2026): Exact Match Cache готовых ответов удалён —
    # каждый запрос проходит живой путь (поиск + LLM) с текущим контекстом.
    # Раунд N (T-841): слот пула per-chat перед LLM-вызовом research.
    # Таймаут → SMARTMODULE_BUSY_PHRASES.
    pool = get_smartmodule_concurrency_pool()
    permit = await pool.try_acquire(message.chat.id,
                                    timeout=smartmodule_wait_seconds())
    if permit is None:
        logger.warning("[smartsearch] concurrency slot timeout | chat=%s",
                       message.chat.id)
        await _speak_reply(
            bot, message.chat.id, random.choice(SMARTMODULE_BUSY_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что сейчас "
                         "слишком много одновременных запросов и поиск не "
                         "запущен."),
            reply_to_message_id=message.message_id)
        return
    try:
        context_res = await search_limits.resolve_context_mode(
            message.chat.id)
        context_limit = search_limits.context_messages_from_resolution(
            context_res)
        # Epic 60 (65.7, T-475): «печатает…» от контекста в ИИ до отправки.
        async with typing_active(bot, message.chat.id):
            chat_context = await _fetch_chat_context(
                message.chat.id, context_limit, query=query,
                mode=context_res,
                trigger_message_id=message.message_id)
            summary = await _service.research(query, chat_id=message.chat.id,
                                              chat_context=chat_context or None)
            # Cooldown is consumed only by an accepted non-empty search that
            # completed successfully — never by empty/failed attempts.
            if manual_cooldown is not None:
                await cooldown_touch(_cooldown, message.chat.id, user_id)
            await send_chunked_reply(bot, message.chat.id, summary, message.message_id)
        logger.info("[smartsearch] summary sent | chat=%s", message.chat.id)
    except LLMBadResponseError as exc:
        # Epic 60 (65.1, T-469): пустой ответ модели → молчание + 🗿 (НЕ R13).
        logger.warning("[smartsearch] empty answer — silence | chat=%s | error=%s",
                       message.chat.id, exc)
        await react_moai(bot, message.chat.id, message.message_id)
    except AllSearchEnginesFailedException:
        logger.exception("[smartsearch] search failed | chat=%s", message.chat.id)
        _search_err = await _speak_template(
            message.chat.id, random.choice(SEARCH_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что поиск "
                         "сейчас недоступен и найти ничего не удалось. Не "
                         "выдумывай результат поиска."),
            situation="Поисковые сервисы недоступны.")
        await _reply(bot, message.chat.id, _search_err,     # 5.4a
                     message.message_id)
    except LLMError as exc:
        logger.warning("[smartsearch] LLM failed | chat=%s | error=%s",   # Epic 47 (D190): WARNING без traceback
                       message.chat.id, exc)
        await _speak_reply(
            bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),  # 5.5
            instruction=("Коротко сообщи в действующей роли, что поиск не "
                         "завершился из-за сбоя модели. Не выдумывай "
                         "результат поиска."),
            reply_to_message_id=message.message_id)
    except Exception:
        logger.exception("[smartsearch] unexpected error | chat=%s", message.chat.id)
        await _speak_reply(
            bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что поиск "
                         "сорвался по технической причине. Не выдумывай "
                         "результат поиска."),
            reply_to_message_id=message.message_id)
    finally:
        permit.release()


async def run_fast_search(message: types.Message, bot: Bot) -> bool:
    """Run the fast SmartSearch path for a simple addressed search command.

    Called by the Direct runtime after semantic planning leaves the whole goal
    as a search.  Keeps the early search route's cooldown, concurrency,
    context, ProtectedText phrases and role-aware SearchService digest; the
    Direct adapter remains the owner of planning and full composite goals.
    """
    if _service is None or bot is None:
        return False
    # MOD-ACL-UX-01 M2.1: master-флаг модуля решается per chat (GLOBAL-дефолт
    # → явный CHAT-override) через канонический резолвер, а не глобальным
    # `hot.get` (раньше override этого чата не действовал).
    if not await feature_gates.module_enabled(
            message.chat.id, key="flags.search_enabled",
            default=settings.SEARCH_ENABLED):
        return False
    query = _parse_search_query(message.text or message.caption or "")
    if query is None:
        return False                           # не триггер
    await _run_search_fast_path(message, bot, query)
    return True


@search_router.message()
async def smartsearch_handler(message: types.Message, bot: Bot = None) -> None:
    if _service is None or bot is None:
        return UNHANDLED
    # MOD-ACL-UX-01 M2.1: master-флаг модуля решается per chat (GLOBAL-дефолт
    # → явный CHAT-override) через канонический резолвер, а не глобальным
    # `hot.get` (раньше override этого чата не действовал).
    if not await feature_gates.module_enabled(
            message.chat.id, key="flags.search_enabled",
            default=settings.SEARCH_ENABLED):
        return UNHANDLED
    query = _parse_search_query(message.text or message.caption or "")
    if query is None:
        return UNHANDLED                       # не триггер
    if await _delegate_full_goal_to_direct(message, bot, query):
        return
    await _run_search_fast_path(message, bot, query)
