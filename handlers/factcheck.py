"""Epic 33 — FactCheck handler (R33-3, D106/D107, Section 42.7.1).

Роутер 0c (после 0b summary, ДО 0:admin). Observer-стиль (прецедент 0a
summary_observer): не-триггер → return UNHANDLED (пропагация живёт), любой
ответ → консьюм. Триггер: reply/репост, текст вызова начинается со слова
«фактчек» (регистронезависимо, граница слова — «фактчекинг» НЕ матчится).

Reply-таргеты (контракт R33-3): вердикт, 5.3 (пустой контекст), 5.4b
(ошибка поиска), 5.5 (ошибка LLM) → reply на target.message_id (ЦЕЛЕВОЕ);
троттлинг 5.1 → reply на message.message_id (ВЫЗОВ, D107). Кулдаун
FACTCHECK_COOLDOWN_SECONDS per (chat, user), независимый (CooldownTracker).
"""
import asyncio
import contextvars
import dataclasses
import logging
import random
import re
from types import SimpleNamespace

from aiogram import Bot, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED

from config.settings import settings
from handlers.summary import _extract_forward_source
from handlers.voice_transcription import _is_transcription_target
from services import feature_gates
from services import hot_config as hot
from services.chat_params import get_chat_param as _cp_g
from services.llm_client import LLMBadResponseError, LLMError
from services.media_group_buffer import get_media_group_caption
from services.persistent_throttling import (
    cooldown_claim,
    cooldown_refresh,
    make_cooldown,
)
from services.search_aggregator import AllSearchEnginesFailedException
from services.smart_cache import get_smart_cache
from services.smartmodule_concurrency import (
    get_smartmodule_concurrency_pool,
    smartmodule_wait_seconds,
)
from services.smartmodule_phrases import (
    FACTCHECK_CLARIFY_PHRASES,
    FACTCHECK_CONTEXT_EMPTY_PHRASES,
    FACTCHECK_CONTEXT_ERROR_PHRASES,
    FACTCHECK_EMPTY_CONTEXT_PHRASES,
    FACTCHECK_ERROR_PHRASES,
    FACTCHECK_IMAGE_NO_CLAIM_PHRASES,
    FACTCHECK_IMAGE_PENDING_AUTO_PHRASES,
    FACTCHECK_IMAGE_PENDING_PHRASES,
    FACTCHECK_MEDIA_ERROR_PHRASES,
    FACTCHECK_NO_CLAIM_PHRASES,
    LLM_ERROR_PHRASES,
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

factcheck_router = Router(name="factcheck")


def _temporal_on() -> bool:
    """MCA-20 K1 (мастер-рубильник envelope-пайплайна, default ON)."""
    try:
        from services import mca_gates
        return bool(mca_gates.temporal_factcheck_enabled())
    except Exception:      # pragma: no cover - гейт не бросает
        return False


def _pipeline_v2_enabled() -> bool:
    """CFG-06 W3: миграционный рубильник единого оркестратора (default OFF)."""
    try:
        from services import factcheck_orchestrator as orchestrator
        return orchestrator.pipeline_v2_enabled()
    except Exception:      # pragma: no cover — гейт не бросает
        return False


async def _factcheck_pipeline_v2(message: types.Message, bot: Bot,
                                 target: types.Message, target_text: str,
                                 user_hint: str | None,
                                 forward_source: str | None,
                                 publication=None, subject=None) -> str:
    """CFG-06 W3 (06H.2): все входы → один run_factcheck. Кулдаун/пустой
    таргет — выше по контракту; ошибки — те же семантики фраз внутри
    оркестратора.

    ASAP-FC-ADMISSION-01 (§2.1/§D): явная команда «фактчек» приходит сюда как
    ``kind=reply|command`` — оркестратор трактует это как явный запрос
    пользователя (сомнение классификатора не становится отказом); исход
    прогона возвращается handler'у — ранний отказ не должен съедать полный
    лимит.

    EVOL-REPLY-CONTEXT-INTEGRITY-01 §1.5/§10.3 (B1): уже разрешённая handler'ом
    публикация передаётся в v2. Повторный резолв ТОЛЬКО по ``target``
    (литеральное сообщение) терял объявленную contextual-подмену: v2 писал
    ``target_source=stored_reply``, ``claim_origin=target_text``, анкор и
    доставку — на пустую цель, и envelope не собирался. Цель, источник,
    происхождение и анкор объявляются ОДИН раз, там, где подмена произошла."""
    from services import factcheck_orchestrator as orchestrator
    chat_id = message.chat.id
    try:
        default_mode = await _cp_g(
            chat_id, "temporal.default_mode",
            getattr(settings, "TEMPORAL_DEFAULT_MODE", "contextual"))
    except Exception:
        default_mode = getattr(settings, "TEMPORAL_DEFAULT_MODE", "contextual")
    kind = "reply" if target is not message else "command"
    requester = getattr(message, "from_user", None)
    req = orchestrator.FactcheckRequest(
        chat_id=chat_id,
        trigger_tg_message_id=message.message_id,
        target_tg_message_id=target.message_id,
        target_text=target_text, user_hint=user_hint,
        forward_source=forward_source, kind=kind,
        # M11 (§1.5): те же данные, что получает handler v1 — иначе
        # `_same_author` при неизвестной личности считает «свой автор».
        requester_user_id=getattr(requester, "id", None),
        requester_name=str(getattr(requester, "first_name", "") or ""),
        default_mode=str(default_mode or "contextual"))
    return await orchestrator.run_factcheck(req, service=_service, db=_db,
                                            bot=bot, publication=publication,
                                            subject=subject)


async def _factcheck_temporal(message: types.Message, bot: Bot,
                              target: types.Message, target_text: str,
                              user_hint: str | None,
                              forward_source: str | None,
                              publication=None,
                              context_feed: str | None = None,
                              subject=None) -> str:
    """MCA-20 ON-путь (D3/D9): один resolver → TemporalClaimEnvelope →
    envelope-пайплайн единого сервиса. Кеш готовых вердиктов удалён
    (P0-FACTCHECK-CORRECTIVE §6): каждое обращение — актуальная проверка.
    Ответ — reply на ЦЕЛЕВОЕ (5.3/5.4b/5.5-контракт legacy сохранён).

    P0-FACTCHECK media (owner 25.10.2026 §3/§4): ``publication`` собран
    handler'ом (текст альбома + материал изображений). Собранный сверх
    сохранённой строки текст передаётся в envelope как claim_text (даты/
    origin по-прежнему из серверных метаданных); честная оговорка о
    недоступном изображении идёт в ответ, а не в тезис.

    ``context_feed`` (уточнение №2): готовый широкий фид, когда тезис найден
    в ОКРУЖЕНИИ пустой цели, — второй раз окно не собирается.

    Возврат (ASAP-FC-ADMISSION-01 §D): исход прогона — ``"verdict"`` /
    ``"no_claim"`` / ``"ambiguous"`` / ``"error"`` / ``"busy"``; handler по
    нему решает, снимать ли пользовательский кулдаун (ранний отказ не
    расходует полный лимит)."""
    from services import temporal_factcheck as tf

    chat_id = message.chat.id
    kind = "reply" if target is not message else "command"
    # M3 (§1.5, BD-2): envelope, план, поиск и вердикт обязаны идти по ОДНОМУ
    # тексту. Текст берётся из публикации после единственной законной
    # подмены (contextual), а не до неё. В claim он идёт, когда публикация
    # реально собрала тезис сверх буквальной цели (caption другого элемента
    # альбома/OCR/контекстный антецедент) — иначе прежний путь «текст из БД»
    # байт-в-байт, и маршрут ветки не меняется.
    assembled_claim = (publication.text
                       if publication is not None and publication.augmented
                       else None)
    eff_target_tg = (publication.target_tg_message_id
                     if publication is not None
                     and publication.target_tg_message_id not in (None, "", 0)
                     else target.message_id)
    delivery_reply_to = (message.message_id
                         if publication is not None
                         and publication.target_source == "contextual"
                         else target.message_id)
    ref = tf.InputRef(
        kind=kind, chat_id=chat_id,
        target_tg_message_id=eff_target_tg,
        trigger_tg_message_id=message.message_id,
        hint=user_hint, claim_text=assembled_claim,
        claim_anchor_tg_message_id=(
            publication.claim_anchor_tg_message_id
            if publication is not None else None),
        # S13: единый предмет проверки (уточнение уже учтено); обычный вызов
        # без уточнения — материал байт-в-байт.
        subject=subject)
    try:
        default_mode = await _cp_g(
            chat_id, "temporal.default_mode",
            getattr(settings, "TEMPORAL_DEFAULT_MODE", "contextual"))
    except Exception:
        default_mode = getattr(settings, "TEMPORAL_DEFAULT_MODE", "contextual")

    # P0-FACTCHECK-CORRECTIVE (§6, решение владельца 28.10.2026): кеш
    # готовых вердиктов (`factcheck_temporal`) удалён — каждое обращение
    # выполняет актуальную проверку; раннее завершение на cache-hit больше
    # не существует. Исторические записи прогонов сохраняются (§6.2).
    envelope, reject_reason = await tf.build_envelope(
        _db, ref, default_mode=str(default_mode or "contextual"))
    if envelope is None:
        # D2: невалидный target → отказ временного контура БЕЗ выдуманных
        # подстановок; пользователь получает ответ через легаси-вычисление.
        logger.info("[factcheck] temporal envelope rejected | chat=%s | "
                    "reason=%s", chat_id, reject_reason)
        tf.stage_event("target_resolve", "failed", reason_code=reject_reason,
                       chat_id=chat_id)
    _emit_target_trace(publication, chat_id=chat_id,
                       trigger_tg_message_id=message.message_id,
                       delivery_reply_to=delivery_reply_to,
                       envelope=envelope)

    # Раунд N (T-841): слот пула per-chat перед LLM (паритет legacy-пути).
    pool = get_smartmodule_concurrency_pool()
    permit = await pool.try_acquire(chat_id,
                                    timeout=smartmodule_wait_seconds())
    if permit is None:
        logger.warning("[factcheck] concurrency slot timeout | chat=%s",
                       chat_id)
        await _speak_reply(
            bot, chat_id, random.choice(SMARTMODULE_BUSY_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что сейчас "
                         "слишком много одновременных запросов и этот "
                         "запрос не запущен. Не выдумывай вердикт."),
            reply_to_message_id=message.message_id)
        return "busy"
    try:
        async with typing_active(bot, chat_id):
            if context_feed is not None:
                chat_context, gate_decision = context_feed, None
            else:
                chat_context, gate_decision = await _fetch_context_with_gate(
                    chat_id,
                    hot.get("limits.factcheck_context_before",
                            settings.FACTCHECK_CONTEXT_BEFORE),
                    hot.get("limits.factcheck_context_after",
                            settings.FACTCHECK_CONTEXT_AFTER),
                    target_tg_message_id=eff_target_tg,
                    trigger_message_id=message.message_id,
                    claim_text=(str(getattr(subject, "text", "") or "")
                                or target_text),
                    admission_text=target_text,
                    user_hint=user_hint,
                    explicit_request=True)
            # Review fix: визуальные описания — контекст к существующему
            # тезису (не доказательства); в тезис они не подмешиваются.
            if publication is not None:
                media_context = publication.material_context()
                if media_context:
                    chat_context = f"{chat_context}\n\n{media_context}".strip()
            # CFG-06 W2 (06B.3/06J.3): тезиса нет после изучения контекста —
            # короткая реплика БЕЗ псевдопроверки и БЕЗ платного поиска.
            if gate_decision is not None \
                    and gate_decision.decision == "no_claim_after_context":
                # P1 (§4.6, review-fix2): пока картинка читается, «нечего
                # проверять» запрещено — запрос откладывается и продолжится сам.
                pending_reply = await _pending_refusal(
                    message, target, user_hint, publication)
                if pending_reply is not None:
                    await send_chunked_reply(
                        bot, chat_id,
                        _with_publication_notice(pending_reply, publication),
                        delivery_reply_to)
                    return "pending"
                await send_chunked_reply(
                    bot, chat_id,
                    await _gate_refusal_speaking(
                        publication, FACTCHECK_NO_CLAIM_PHRASES,
                        chat_id=chat_id),
                    delivery_reply_to)
                return "no_claim"
            if gate_decision is not None \
                    and gate_decision.decision == "ambiguous_needs_clarification":
                pending_reply = await _pending_refusal(
                    message, target, user_hint, publication)
                if pending_reply is not None:
                    await send_chunked_reply(
                        bot, chat_id,
                        _with_publication_notice(pending_reply, publication),
                        delivery_reply_to)
                    return "pending"
                await send_chunked_reply(
                    bot, chat_id,
                    await _gate_refusal_speaking(
                        publication, FACTCHECK_CLARIFY_PHRASES,
                        chat_id=chat_id),
                    delivery_reply_to)
                return "ambiguous"
            run_id = None
            if envelope is not None:
                run = await _service.check_claim_envelope(
                    envelope, chat_context=chat_context or None)
                verdict_text = run.verdict_text
                # P0-FACTCHECK-CORRECTIVE (§6): кеш вердиктов удалён —
                # только историческая запись прогона (§6.2).
                run_id = await tf.record_temporal_run(
                    _db, run, scope=f"chat:{chat_id}", cache_hit=False)
                tf.stage_event("deliver", "success", chat_id=chat_id,
                               pipeline_run_id=run_id)
                if run.fallback_used:
                    tf.stage_event("verdict", "skipped",
                                   reason_code="temporal_fallback_mode",
                                   chat_id=chat_id, pipeline_run_id=run_id)
            else:
                # envelope_rejected: честное вычисление без кеша (легаси
                # сервис, временные метаданные не подставляются).
                # S13: проверяется установленный предмет, не «сырая» цель.
                verdict = await _service.check_claim(
                    (str(getattr(subject, "text", "") or "") or target_text),
                    user_hint, forward_source, chat_id=chat_id,
                    chat_context=chat_context or None)
                verdict_text = verdict
            delivered_text = _with_publication_notice(verdict_text,
                                                      publication)
            sent_ids: list = []
            await send_chunked_reply(bot, chat_id, delivered_text,
                                     delivery_reply_to, sent_ids=sent_ids)
            # UR-23.4 (UR-C): доставленный фактчек-ответ — в тот же durable
            # ledger `mca_bot_outputs`, что и другие прямые ответы (MCA-22
            # C2): без записи ответ невидим для «бот помнит свои ответы»
            # (UR-23) и duplicate/observability-логики. Только после
            # подтверждённой отправки (sent_ids непуст); форма записи и
            # маркер ветки (`source_feature='factcheck'`) — в
            # `record_factcheck_output`. Fail-open: запись не рвёт доставку;
            # verdict/content pipeline не затронут.
            if sent_ids:
                from services import bot_output_ledger as _bol
                from services import usage_events as _ue
                await _bol.record_factcheck_output(
                    _db, chat_id=chat_id,
                    tg_message_id=sent_ids[0], text=delivered_text,
                    bot_user_id=getattr(bot, "id", None),
                    parent_message_ref=(f"tg:{delivery_reply_to}"
                                        if delivery_reply_to is not None
                                        else None),
                    correlation_id=(run_id or _ue.new_correlation_id()))
                # FCT-S6 U1: deliver — фактическая стадия после отправки.
                if run_id:
                    await tf.record_delivery_stage(
                        _db, correlation_id=run_id)
        logger.info("[factcheck] temporal verdict sent | chat=%s", chat_id)
        return "verdict"
    except LLMBadResponseError as exc:
        logger.warning("[factcheck] temporal empty answer — silence | "
                       "chat=%s | error=%s", chat_id, exc)
        await react_moai(bot, chat_id, delivery_reply_to)
        return "error"
    except AllSearchEnginesFailedException:
        logger.exception("[factcheck] temporal search failed | chat=%s",
                         chat_id)
        _search_err = await _speak_template(
            chat_id, random.choice(FACTCHECK_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что поиск "
                         "недоступен и проверить факт не удалось. Не "
                         "выдумывай вердикт."),
            situation="Поисковые сервисы недоступны.")
        await _reply(bot, chat_id, _search_err,
                     delivery_reply_to)
        return "error"
    except LLMError as exc:
        logger.warning("[factcheck] temporal LLM failed | chat=%s | error=%s",
                       chat_id, exc)
        await _speak_reply(
            bot, chat_id, random.choice(LLM_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что модель "
                         "сейчас не ответила и проверка не завершена. Не "
                         "выдумывай вердикт."),
            reply_to_message_id=delivery_reply_to)
        return "error"
    except Exception:
        logger.exception("[factcheck] temporal unexpected error | chat=%s",
                         chat_id)
        await _speak_reply(
            bot, chat_id, random.choice(LLM_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что проверка "
                         "сорвалась по технической причине и вердикт не "
                         "получен. Не выдумывай вердикт."),
            reply_to_message_id=delivery_reply_to)
        return "error"
    finally:
        permit.release()


async def _fetch_context_with_gate(
        chat_id: int, before: int, after: int, *,
        target_tg_message_id=None, trigger_message_id=None,
        claim_text: str | None = None,
        admission_text: str | None = None,
        user_hint: str | None = None,
        explicit_request: bool = False):
    """Контекст + W2 suitability gate (06B.1: один гейт для обоих маршрутов).

    Гейт OFF (default) ИЛИ широкий контекст OFF → (прежний
    ``_fetch_chat_context``, None) — байт-паритет прод-пути. Гейт ON →
    протокол двух проходов (needs_context → одно ограниченное расширение,
    06J.1) на ConversationContext из W1; возврат (фид, решение).

    ``explicit_request`` (ASAP-FC-ADMISSION-01 §2.1) — явная команда
    «фактчек»: гейт не превращает сомнение классификатора в отказ.

    S13: ``claim_text`` — установленный предмет проверки (кэш-идентичность
    среза контекста), ``admission_text`` — материал для решения гейта. Это
    разные сущности: допуск оценивает материал/запрос, а verbatim-выбор
    контекста собирается под предмет."""
    from services import factcheck_context as _fcx
    from services import factcheck_suitability as _fsg
    if not (_fcx.wide_context_enabled()
            and _fsg.suitability_gate_enabled()):
        return (await _fetch_chat_context(
            chat_id, before, after, target_tg_message_id=target_tg_message_id,
            trigger_message_id=trigger_message_id, claim_text=claim_text),
            None)
    decision, ctx = await _fsg.evaluate_with_expansion(
        _db, chat_id, claim_text=admission_text or claim_text or "",
        user_hint=user_hint,
        target_tg_message_id=target_tg_message_id,
        trigger_tg_message_id=trigger_message_id,
        cache=get_smart_cache(),
        explicit_request=explicit_request,
        subject_text=claim_text)
    feed = ctx.render_feed() if ctx is not None else ""
    logger.info("[factcheck] suitability gate | chat=%s | decision=%s | "
                "type=%s | scope=%s | items=%d | conf=%.2f | reason=%s | "
                "admission=%s | explicit=%s", chat_id,
                decision.decision, decision.claim_type, decision.scope,
                len(decision.claim_items), decision.confidence,
                decision.reason_code, _fsg.admission_label(decision),
                explicit_request)
    return feed, decision


async def _fetch_chat_context(chat_id: int, before: int, after: int,
                              target_tg_message_id=None,
                              trigger_message_id=None,
                              claim_text: str | None = None) -> str:
    """Epic 65 + 10.23 (F2, ADR-1023-2): двунаправленное окно фактчека —
    ``before`` сообщений старше целевого + якорь + ``after`` новее (ASC),
    плюс программный граф реплаев вокруг якоря.

    CFG-06 W1 (06I.2): широкий адаптивный контекст 200–500. Решение владельца
    25.10.2026 — режим включён по умолчанию (hot-ключ
    ``flags.factcheck_wide_context`` остаётся откатом без рестарта).
    Гейт ON: успешный широкий фид заменяет окно, пустой/ошибка → fail-open в
    узкое окно ниже. Пустая цель проверяет окружение ВСЕГДА (уточнение №2),
    независимо от этого гейта.

    Fail-open: ЛЮБАЯ ошибка (БД/цепочка/рендер) → '' (R1023F2-03: рендер
    внутри общего try — прежнее поведение без контекста); цепочка — отдельный
    под-блок «не доказательства»."""
    from services.chat_context import build_chat_context     # локальный импорт — без циклов
    if _db is None:
        return ""
    # CFG-06 W1: широкий срез строго за флагом (OFF → прежний путь).
    from services import factcheck_context as _fcx
    if _fcx.wide_context_enabled():
        wide = await _fcx.build_factcheck_context(
            _db, chat_id, target_tg_message_id=target_tg_message_id,
            trigger_message_id=trigger_message_id, claim_text=claim_text)
        if wide:
            return wide
    b, a = _clamp_window(before, after)
    if b <= 0 and a <= 0:
        return ""
    try:
        rows = await _db.get_messages_around(
            chat_id, target_tg_message_id, b, a)
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§4.2 п.3, N1): у этого прогона
        # ОДНА проекция — узкое окно и под-блок цепочки адресуют сообщение
        # одной и той же меткой (широкий фид строит свою в
        # `factcheck_context.build_factcheck_context`). Рубильник OFF →
        # прежний сырой канон байт-в-байт.
        from services.canonical_context import (
            SpeechProjection,
            emit_speech_projection_event,
        )
        projection = SpeechProjection(
            run_id=f"factcheck:{int(chat_id)}:{target_tg_message_id}")
        reply_chains = await _build_reply_chains(
            chat_id, target_tg_message_id, projection=projection)
        # Rework R1 (H-2): прод-шов renderer'а D9 (гейт внутри — OFF →
        # байт-в-байт прежний контекст).
        block = await build_chat_context(
            _db, rows, chat_id=chat_id,
            trigger_message_id=trigger_message_id,
            reply_chains=reply_chains,
            anchor_message_id=target_tg_message_id,
            projection=projection)
        # Обратная карта прогона (§4.2 п.5, §7 «логи — ID, коды»): пары
        # «метка → реальный ID» остаются в защищённой трассе, без текстов.
        emit_speech_projection_event(
            projection, chat_id=chat_id, message_id=target_tg_message_id,
            run_id=projection.run_id)
        return block
    except Exception:
        logger.warning("[factcheck] chat context build failed | chat=%s",
                       chat_id, exc_info=True)
        return ""


def _clamp_window(before, after) -> tuple[int, int]:
    """Границы узкого окна: только неотрицательные int.

    SXR-C2-01 (SMART-EXECUTION-RELIABILITY-01 C2): код-кап
    ``FACTCHECK_CONTEXT_TOTAL_CAP = 40`` удалён — он обрывал достаточный
    набор контекста независимо от бюджетов. Настроенные оператором
    ``before/after`` (hot-ключи ``limits.factcheck_context_before/after``)
    действуют как есть; при реальном переполнении окна модели упаковку
    делает ёмкостный фид (`factcheck_context.render_feed`), а не скрытый
    потолок. Замена одного произвольного числа другим не вводится.
    Якорь БД добавляется сверх окна (R1023F2-06).
    """
    try:
        b = max(0, int(before or 0))
        a = max(0, int(after or 0))
    except (TypeError, ValueError):
        return 0, 0
    return b, a


async def _build_reply_chains(chat_id: int, target_tg_message_id,
                              projection=None) -> str:
    """Цепочка реплаев для якоря общим util (F2). Fail-open → '' (нет цепочки/
    ошибка БД → под-блок опускается, прежнее поведение).

    R1023F2-02: глубина резолвится per-chat (``get_chat_param``) — тот же
    контракт, что в ``direct_chat_service`` (паритет с direct, ADR-1023-2).
    ``projection`` (EVOL v5 §4.2 п.3): метки прогона вместо `tg:`/числового
    uid; ``None``/рубильник OFF → прежний сырой вид."""
    if _db is None or target_tg_message_id in (None, "", 0):
        return ""
    from services.thread_chain import (          # локальный импорт — без циклов
        alias_quote_author_resolver,
        collect_thread_chain,
        render_reply_chains,
    )
    try:
        depth = await _cp_g(
            chat_id, "limits.chat_thread_max_depth",
            hot.get("limits.chat_thread_max_depth",
                    settings.CHAT_THREAD_MAX_DEPTH))
        chain = await collect_thread_chain(
            _db, chat_id, int(target_tg_message_id), int(depth or 0),
            # EVOL v5 §8 п.4: автор цитаты — имя человека через тот же
            # alias-каскад (живой резолвер хода), а не голая `U`-метка.
            quote_author_resolver=alias_quote_author_resolver())
        return render_reply_chains(chain, projection=projection,
                                   chat_id=chat_id)
    except Exception:
        logger.warning("[factcheck] reply chain build failed | chat=%s",
                       chat_id, exc_info=True)
        return ""

_service = None                                   # FactCheckService (DI)
_db = None                                        # Database (Epic 65: chat_context DI)
_cooldown = CooldownTracker(settings.FACTCHECK_COOLDOWN_SECONDS)

# ASAP-FC-ADMISSION-01 §D: исходы, при которых полный пользовательский лимит
# НЕ расходуется (пустая цель, no_claim, уточнение, сбой, занятый пул).
# ASAP-VISION-SYNC-01 §4: сюда же «медиа ещё распознаётся» (pending) — это
# отложенный допуск, а не проверка, поэтому повтор не должен блокироваться.
# Значения совпадают с `services.factcheck_orchestrator.OUTCOME_*`
# (равенство проверяется тестом).
_EARLY_OUTCOMES = frozenset({"no_claim", "ambiguous", "unavailable", "error",
                             "busy", "pending"})
_VERDICT_OUTCOME = "verdict"

# ASAP-FC-ADMISSION-01 §3.E: метки ФАКТИЧЕСКОГО исхода кулдауна (не
# «early_refusal»/«not_applicable»). Словарь совпадает с
# `services.factcheck_orchestrator.cooldown_label` (равенство — в тесте):
#   refund:<outcome>        — слот снят после раннего отказа/сбоя;
#   refund_failed:<outcome> — снятие не удалось (fail-open: лимит остался);
#   kept:<outcome>          — слот сохранён (доставленный вердикт, антиспам).
_COOLDOWN_REFUND = "refund"
_COOLDOWN_REFUND_FAILED = "refund_failed"
_COOLDOWN_KEPT = "kept"

#: FCT-1001 (S4): занятый слот текущего handler-прогона. Отмена задачи
#: (`asyncio.CancelledError`) не доставляет вердикт, поэтому пользовательский
#: лимит не должен остаться израсходованным: публичный wrapper снимает слот.
#: Контекстная переменная — на задачу, между чатами не пересекается.
_ACTIVE_SLOT: contextvars.ContextVar = contextvars.ContextVar(
    "factcheck_active_slot", default=None)
_CANCELLED_OUTCOME = "cancelled"


async def _refund_cooldown(chat_id: int, user_id: int,
                           outcome: str = "early_refusal") -> bool:
    """Снять слот кулдауна после раннего отказа (политика §D).

    Кулдаун ставится ДО разрешения цели — это защита от параллельных дублей
    (single-flight) и антиспам. Если проверка так и не состоялась (пустая
    цель, ``no_claim``, уточнение, сбой), расходовать полный лимит нельзя:
    обоснованный повтор после раннего отказа не должен блокироваться, при
    этом антиспам для реальных проверок сохраняется (для доставленного
    вердикта слот остаётся). Fail-open: сбой снятия не роняет handler —
    лимит просто остаётся (прежнее поведение)."""
    tracker = _cooldown
    last = getattr(tracker, "_last", None)
    if isinstance(last, dict):                     # in-memory CooldownTracker
        last.pop((int(chat_id), int(user_id)), None)
        return True
    scope = getattr(tracker, "_scope", None)       # PersistentCooldownTracker
    db = getattr(tracker, "_db", None)
    if not scope or db is None:
        return False

    async def _body(conn):
        await conn.execute(
            "DELETE FROM throttle_state "
            "WHERE scope = ? AND chat_id = ? AND user_id = ?",
            (scope, int(chat_id), int(user_id)))

    try:
        tx = getattr(db, "write_transaction", None)
        if tx is not None:
            await tx(_body, op_name="throttle_refund", chat_id=chat_id)
        else:                                      # тестовый двойник без API
            await _body(db.db)
            await db.db.commit()
        logger.info("[factcheck] cooldown refunded | chat=%s user=%s | "
                    "outcome=%s", chat_id, user_id, outcome)
        return True
    except Exception:
        logger.warning("[factcheck] cooldown refund failed | chat=%s",
                       chat_id, exc_info=True)
        return False


def _emit_cooldown_outcome(chat_id: int, label: str,
                           outcome: str | None) -> None:
    """ASAP-FC-ADMISSION-01 §3.E: короткое событие фактического исхода
    кулдауна — ровно одна строка лога + mca-событие `factcheck_cooldown`.
    Только служебные поля: ни текстов сообщений, ни авторов, ни ссылок.
    Fail-open: телеметрия не рвёт handler."""
    logger.info("[factcheck_cooldown] chat=%s | cooldown=%s | outcome=%s",
                chat_id, label, outcome or "")
    try:
        from services import mca_events
        mca_events.emit_mca_event(
            "factcheck_cooldown", outcome="success", level="INFO",
            component="factcheck.cooldown", chat_id=chat_id,
            entity_ids={"cooldown_outcome": label,
                        "run_outcome": str(outcome or "")})
    except Exception:      # события не рвут прогон
        logger.debug("[factcheck_cooldown] event emit failed", exc_info=True)


async def _settle_cooldown(chat_id: int, user_id: int, outcome: str | None
                           ) -> str:
    """Ранний исход → слот снимается; вердикт/неизвестно → остаётся (§D).

    Возвращает фактическую метку исхода кулдауна (§3.E) и пишет её в
    телеметрию: ``refund:<outcome>`` | ``refund_failed:<outcome>`` |
    ``kept:<outcome>``. Отдельного «kept»-пути раньше не было вовсе —
    сохранение слота теперь видно аналитике так же, как снятие."""
    # Исход зафиксирован: отмена после этого места не должна возвращать слот
    # (вердикт уже доставлен / решение об исходе принято).
    _ACTIVE_SLOT.set(None)
    if outcome in _EARLY_OUTCOMES:
        refunded = await _refund_cooldown(chat_id, user_id, str(outcome))
        label = (f"{_COOLDOWN_REFUND}:{outcome}" if refunded
                 else f"{_COOLDOWN_REFUND_FAILED}:{outcome}")
    else:
        label = f"{_COOLDOWN_KEPT}:{outcome or 'unknown'}"
    _emit_cooldown_outcome(chat_id, label, outcome)
    return label


async def _settle_cancelled(chat_id: int, user_id: int) -> str:
    """Отмена прогона: слот возвращается (вердикт не доставлен).

    FCT-1001 (S4): отмена — технический исход, а не пользовательский отказ;
    расходовать полный лимит ей нельзя. Fail-open: сбой снятия виден как
    ``refund_failed:cancelled`` и не подменяет саму отмену."""
    refunded = await _refund_cooldown(chat_id, user_id, _CANCELLED_OUTCOME)
    label = (f"{_COOLDOWN_REFUND}:{_CANCELLED_OUTCOME}" if refunded
             else f"{_COOLDOWN_REFUND_FAILED}:{_CANCELLED_OUTCOME}")
    _emit_cooldown_outcome(chat_id, label, _CANCELLED_OUTCOME)
    return label


_FACTCHECK_TRIGGER_RE = re.compile(r"^фактчек\b", re.IGNORECASE)   # слово целиком («фактчекинг» НЕ матчится)
_HINT_LEAD_RE = re.compile(r"^[\s,:;]+")


def _material_author_name(target: types.Message, publication=None) -> str:
    """Имя автора ИСХОДНОГО материала (не автора запроса).

    Для subject-контракта важно не перепутать: пользовательский вопрос не
    становится цитатой автора материала. Здесь только уже известные поля
    Telegram/публикации, без догадок."""
    name = (str(getattr(publication, "claim_anchor_author", "") or "")
            if publication is not None else "")
    if not name and publication is not None:
        name = str(getattr(publication, "forward_source", "") or "")
    if not name and target is not None:
        sender = (getattr(target, "from_user", None)
                  or getattr(target, "sender_chat", None))
        name = (str(getattr(sender, "first_name", "") or "")
                or str(getattr(sender, "title", "") or "")
                or str(getattr(target, "author_signature", "") or ""))
    return name.strip()


async def _resolve_subject(message: types.Message, target: types.Message,
                           publication, target_text: str,
                           user_hint: str | None):
    """S13: один предмет проверки до всех стадий.

    Без текста после команды LLM-вызова нет (material байт-в-байт); с
    уточнением — существующая семантическая стадия. Никогда не бросает:
    ошибка резолвера даёт честный material-fallback с сохранённым запросом."""
    from services import factcheck_orchestrator as orchestrator
    try:
        return await orchestrator.resolve_check_subject(
            _service, material_text=str(target_text or ""),
            request_text=user_hint,
            material_author=_material_author_name(target, publication),
            request_author=str(getattr(getattr(message, "from_user", None),
                                       "first_name", "") or ""),
            material_tg_message_id=(
                getattr(publication, "target_tg_message_id", None)
                or getattr(target, "message_id", None)),
            request_tg_message_id=getattr(message, "message_id", None),
            chat_id=getattr(getattr(message, "chat", None), "id", None))
    except Exception:          # pragma: no cover — fail-open как в сервисе
        logger.warning("[factcheck] subject resolve wrapper failed",
                       exc_info=True)
        return orchestrator._material_subject(
            material_text=str(target_text or ""), request_text=user_hint,
            material_author=_material_author_name(target, publication),
            request_author=str(getattr(getattr(message, "from_user", None),
                                       "first_name", "") or ""),
            material_tg_message_id=(
                getattr(publication, "target_tg_message_id", None)
                or getattr(target, "message_id", None)),
            request_tg_message_id=getattr(message, "message_id", None),
            resolved_by="fallback", note="wrapper_error")


def setup_factcheck(service, db=None) -> None:
    """DI: FactCheckService. Вызывается из bot.py on_startup (42.8).
    Epic 60 (63.1): db + THROTTLE_PERSISTENT_ENABLED → персистентный кулдаун
    (throttle_state, scope='factcheck'). Epic 65: db → окно chat_context.
    ASAP-VISION-SYNC-01 §4.6 (review-fix2): рантайм-привязка для возобновления
    отложенного фактчека (durable-намерение → worker-sweep Vision)."""
    global _service, _cooldown, _db
    _service = service
    _db = db
    _cooldown = make_cooldown(
        "factcheck", settings.FACTCHECK_COOLDOWN_SECONDS, db)
    try:
        from services import factcheck_orchestrator as _orch
        _orch.bind_runtime(db=db, service=service)
    except Exception:      # pragma: no cover — привязка не рвёт старт
        logger.debug("[factcheck] runtime bind failed", exc_info=True)


def _parse_trigger(message: types.Message) -> tuple[types.Message | None, str | None]:
    """→ (target, user_hint) или (None, hint|None) если цели не нашлось.

    target = message.reply_to_message (основной кейс);
             или message (репост-вариант: forward_origin есть, триггер в caption/text).
    Цели нет, но хинт есть → возвращаем (None, hint): он может содержать
    собственный проверяемый тезис («фактчек: правда ли, что …»), и вызывающий
    решает это ДО необязательной медиа-ассоциации (§10.2)."""
    text = (message.text or message.caption or "").lstrip()
    match = _FACTCHECK_TRIGGER_RE.match(text)
    if not match:
        return None, None
    target = message.reply_to_message
    if target is None and getattr(message, "forward_origin", None) is not None:
        target = message
    hint = _HINT_LEAD_RE.sub("", text[match.end():]).strip() or None
    return target, hint


def _is_factcheck_command(message: types.Message) -> bool:
    """Текст сообщения — команда фактчека (даже без reply/forward-цели)."""
    text = (message.text or message.caption or "").lstrip()
    return bool(_FACTCHECK_TRIGGER_RE.match(text))


def _adjacent_target(message: types.Message, tg_id: int,
                     *, caption: str = "", media_group_id=None):
    """Минимальный адаптер найденного слабой связью фото.

    Отдельный ``types.Message`` не синтезируется (нечем заполнить
    file_id/chat-поля честно): публикация и OCR читаются из durable-реестра
    по `tg_id`, а адаптер даёт только идентификаторы/подпись. Ни один атрибут
    не выдумывает содержимое изображения."""
    return SimpleNamespace(
        message_id=int(tg_id), chat=message.chat, from_user=None,
        text="", caption=str(caption or ""),
        media_group_id=media_group_id, reply_to_message=None, quote=None,
        forward_origin=None, photo=None, document=None, sticker=None)


async def _adjacent_target_or_ambiguous(message: types.Message):
    """Фактчек без reply/forward: ищем фото того же автора рядом.

    Возвращает `(target, None)` при однозначной связи, `(None, True)` при
    неоднозначности (нужно уточнение) и `(None, False)` — цели нет вовсе
    (прежнее поведение: запрос уходит другим обработчикам)."""
    if _db is None or not _is_factcheck_command(message):
        return None, False
    try:
        from services import media_readiness
        requester = getattr(message, "from_user", None)
        resolved = await media_readiness.resolve_target_media(
            _db, chat_id=int(message.chat.id),
            message_id=int(getattr(message, "message_id", 0) or 0),
            allow_adjacent=True,
            author_user_id=getattr(requester, "id", None),
            author_name=str(getattr(requester, "first_name", "") or ""))
    except Exception:
        logger.warning("[factcheck] adjacent target resolve failed | chat=%s",
                       message.chat.id, exc_info=True)
        return None, False
    status = resolved.get("association_status")
    if status == media_readiness.ASSOC_AMBIGUOUS:
        return None, True
    if status != media_readiness.ASSOC_RESOLVED:
        return None, False
    ids = [int(v) for v in (resolved.get("source_message_ids") or ()) if v]
    if not ids:
        return None, False
    caption = ""
    media_group_id = str(resolved.get("media_group_id") or "") or None
    try:
        row = await _db.get_smart_message_by_tg_id(int(message.chat.id),
                                                   int(ids[0]))
        caption = str((row["caption"] if row is not None else "") or "")
    except Exception:
        caption = ""
    logger.info("[factcheck] adjacent media target resolved | chat=%s | "
                "tg=%s | kind=%s", message.chat.id, ids[0],
                resolved.get("association_kind"))
    return _adjacent_target(message, ids[0], caption=caption,
                            media_group_id=media_group_id), False


def _quoted_text(target: types.Message) -> str | None:
    try:
        quote = getattr(target, "quote", None)
        text = getattr(quote, "text", None)
    except Exception:      # pragma: no cover — защита от нестандартных типов
        return None
    if not isinstance(text, str):      # нет цитаты / тестовый дубль
        return None
    return text.strip() or None


def _extract_target_text(message: types.Message, target: types.Message) -> str | None:
    """Текст целевого сообщения. Приоритет: text/caption → буфер альбома (R36-1) → None (5.3).
    Репост-вариант (target is message): caption несёт триггер — берём только text,
    если он НЕ триггер; иначе None → 5.3 (D121: репост-вариант не меняется).

    ASAP-FC-ADMISSION-01 §2.2: если собственного текста/подписи нет, но в
    сообщении есть ЦИТАТА (``quote.text``), материал берётся оттуда — тезис
    может жить в связанном материале, а не в первой строке цели."""
    if target is not message:
        direct = (target.text or target.caption or "").strip()
        if direct:
            return direct
        mgid = getattr(target, "media_group_id", None)   # getattr: MagicMock-safe в тестах
        if mgid:
            caption = get_media_group_caption(mgid)      # caption с 1-го фото альбома
            if caption:
                return caption
        return _quoted_text(target)
    raw = (target.text or "").strip()
    if raw and not _FACTCHECK_TRIGGER_RE.match(raw):
        return raw
    return _quoted_text(target)


# ── P0-FACTCHECK MEDIA (owner 25.10.2026 §3–§7): публикация целиком ─────────

def _is_irrelevant_target(text: str) -> bool:
    """Консервативно нерелевантная непустая цель (review fix 25.10.2026).

    «лол»/«ага»/эмодзи — повод проверить окружение, а не готовый тезис.
    Список филлеров узкий: всё остальное идёт прежним путём."""
    try:
        from services.factcheck_suitability import (
            is_conservatively_irrelevant,
        )
        return is_conservatively_irrelevant(text)
    except Exception:      # pragma: no cover — предикат не роняет хендлер
        return False


def _is_referential_target(text: str) -> bool:
    """TP2 (FCT-103): текст цели — референциальный/эллиптичный намёк.

    Существующий предикат ``factcheck_suitability._is_referential`` (без новой
    семантики и без новых регулярок в ingress): непустой текст намёка не
    становится тезисом, если структурный антецедент разрешается."""
    if not str(text or "").strip():
        return False
    try:
        from services.factcheck_suitability import _is_referential
        return bool(_is_referential(text))
    except Exception:      # pragma: no cover — предикат не роняет хендлер
        return False


async def _resolve_publication(message: types.Message, target: types.Message,
                               user_hint: str | None = None):
    """Текст + все элементы альбома + материал изображений одной публикации.

    Базовый текст — прежний контракт ``_extract_target_text`` (text/caption →
    буфер альбома → None). Резолвер ``services.factcheck_service`` добавляет
    durable элементы группы из ``smart_messages`` (caption может быть на
    ЛЮБОМ элементе) и OCR/визуальное описание через существующий Vision-контур.

    `target is message` (репост-вариант / текстовая команда): подпись триггера
    командой не является, поэтому материал — собственный проверяемый текст
    («фактчек: правда ли, что …», §10.2) либо текст пересланного сообщения.

    Fail-open: любой сбой → прежний текстовый путь; честная «пустота»
    остаётся только там, где действительно нечего проверять."""
    from services.factcheck_service import (
        ClaimPublication,
        resolve_claim_publication,
    )
    command_route = target is message
    if command_route:
        base_text = (user_hint or "").strip() or _extract_target_text(
            message, target)
        source = ("forward"
                  if getattr(message, "forward_origin", None) is not None
                  else "command_text")
    else:
        base_text = _extract_target_text(message, target)
        source = "explicit_reply"
    requester = getattr(message, "from_user", None)
    try:
        publication = await resolve_claim_publication(
            _db, message.chat.id, target.message_id,
            base_text=base_text, target=target,
            # ASAP-VISION-SYNC-01 F2: «фото, затем отдельное «фактчек»» —
            # слабая связь ищется общим резолвером; авторство и ветка
            # передаются, чужое фото без структурной связи не приписывается.
            trigger_tg_message_id=getattr(message, "message_id", None),
            requester_user_id=getattr(requester, "id", None),
            requester_name=str(getattr(requester, "first_name", "") or ""),
            target_source=source,
            # Репост-вариант (target is message): caption триггера — команда
            # «фактчек», а не текст публикации (D121 не меняется).
            use_stored_target_text=target is not message)
    except Exception:
        logger.warning("[factcheck] publication resolve failed — text only",
                       exc_info=True)
        return ClaimPublication(text=base_text or "",
                                caption_text=base_text or "")
    # M7 (BD-7): происхождение тезиса фиксируется там, где он реально взят.
    if command_route:
        publication = dataclasses.replace(
            publication, claim_origin="command_text",
            claim_anchor_author=(str(getattr(requester, "first_name", "") or "")
                                 or None))
    return publication


async def _probe_context(message: types.Message, target: types.Message,
                         publication, user_hint: str | None = None):
    """Уточнение №2: обязательная проверка окружения пустой цели.

    Широкий контекст (окно 200–300 + reply-цепочка) выполняется НЕЗАВИСИМО
    от гейта `flags.factcheck_wide_context`: флаг — откат для НЕпустых
    целей, а не причина ответить «проверять нечего». Возврат ``None`` —
    окружение собрать не удалось (техническая причина)."""
    from services.factcheck_suitability import resolve_context_claim
    try:
        cache = get_smart_cache()
    except Exception:
        cache = None
    try:
        return await resolve_context_claim(
            _db, message.chat.id,
            target_tg_message_id=target.message_id,
            trigger_tg_message_id=message.message_id,
            reply_to_tg_id=publication.reply_to_tg_id,
            hint=user_hint,
            cache=cache)
    except Exception:
        logger.warning("[factcheck] context probe failed | chat=%s",
                       message.chat.id, exc_info=True)
        return None


def _empty_content_phrase(publication, probe=None) -> str:
    """Почему фактчек не может идти — по фактическому состоянию входа.

    Приоритет: техническая недоступность изображения → отдельная причина;
    затем — окружение проверено и тезиса нет → честный отказ с указанием
    окна (уточнение №2). «Пустота» без проверки окружения не выдаётся."""
    media = publication.media
    if getattr(publication, "media_ambiguous", False):
        # F2: несколько равнозначных кандидатов / чужое фото без структурной
        # связи — короткое уточнение, а не отказ «нечего проверять».
        return random.choice(FACTCHECK_CLARIFY_PHRASES)
    if _db is None:
        # DI-off (тесты/без БД): окружения нет — прежнее поведение.
        if publication.album_incomplete:
            return random.choice(FACTCHECK_MEDIA_ERROR_PHRASES)
        if publication.has_image:
            if media.vision_failed or publication.media_unchecked:
                # ASAP-VISION-SYNC-01 §4: терминальный отказ распознавания —
                # «содержимое картинки не проверено», а НЕ «нечего проверять».
                return random.choice(FACTCHECK_MEDIA_ERROR_PHRASES)
            if media.image_not_analyzed:
                return random.choice(FACTCHECK_IMAGE_PENDING_PHRASES)
            return random.choice(FACTCHECK_IMAGE_NO_CLAIM_PHRASES)
        return random.choice(FACTCHECK_EMPTY_CONTEXT_PHRASES)
    if publication.album_incomplete or (
            publication.has_image
            and (media.vision_failed or publication.media_unchecked)):
        # Альбом/изображение технически недоступны ИЛИ распознавание не
        # удалось — причина важнее окна и важнее «нет тезиса»: содержимое
        # картинки НЕ проверено (честная оговорка добавится ответу).
        return random.choice(FACTCHECK_MEDIA_ERROR_PHRASES)
    if publication.has_image and media.image_not_analyzed:
        return random.choice(FACTCHECK_IMAGE_PENDING_PHRASES)
    if publication.has_image:
        # Review fix: изображение разобрано, но ни подписи, ни OCR нет.
        # Описание модели — НЕ тезис; честный отказ §4/§7/§9.14 (а не
        # платная проверка собственного описания).
        return random.choice(FACTCHECK_IMAGE_NO_CLAIM_PHRASES)
    if probe is None:
        # Цель пуста, окружение прочитать не удалось — это не «фактов нет».
        return random.choice(FACTCHECK_CONTEXT_ERROR_PHRASES)
    scope = "цель с изображением" if publication.has_image else "цель"
    scope_of = "цели с изображением" if publication.has_image else "цели"
    window = max(0, int(probe.window_messages or 0))
    if window <= 0:
        return random.choice(FACTCHECK_EMPTY_CONTEXT_PHRASES)
    return random.choice(FACTCHECK_CONTEXT_EMPTY_PHRASES).format(
        scope=scope, scope_of=scope_of, window=window)


def _with_publication_notice(text: str, publication) -> str:
    """Честное ограничение входа — к готовому ответу, НЕ в тезис/поиск.

    R05-FC: одна и та же причина не повторяется, если уже есть в тексте."""
    if publication is None:
        return text
    notice = publication.notice()
    if not notice or notice in str(text or ""):
        return text
    return f"{text}\n\n{notice}"


def _emit_target_trace(publication, *, chat_id=None, trigger_tg_message_id=None,
                       delivery_reply_to=None, envelope=None,
                       extra: dict | None = None,
                       route: str = "handler_v1") -> dict:
    """§10.3/§11.3: трасса цели/медиа/claim (единая реализация в сервисе)."""
    from services.factcheck_service import emit_target_trace
    return emit_target_trace(
        publication, chat_id=chat_id,
        trigger_tg_message_id=trigger_tg_message_id,
        delivery_reply_to=delivery_reply_to, envelope=envelope,
        extra=extra, route=route, component="factcheck.target")


def _media_unverified(publication) -> bool:
    """R05-FC: тот же единый предикат, что у оркестратора (без дубля)."""
    from services.factcheck_orchestrator import _media_unverified as _canon
    return bool(_canon(publication))


async def _speak_template(chat_id: int, template: str, *,
                          instruction: str, situation: str = "",
                          run_id: str | None = None) -> str:
    try:
        from services import prompt_composer as _pc
        llm = getattr(_service, "llm", None) if _service is not None else None
        tpl = (template if isinstance(template, _pc.ProtectedText) else
               _pc.ProtectedText(str(template or ""),
                                 protected=(str(template or ""),)))
        return await _pc.authorial_template(
            chat_id=int(chat_id), llm=llm, template=tpl,
            instruction=instruction, situation=situation, run_id=run_id,
            task_id="factcheck.verbalize")
    except Exception:
        return template


async def _speak_reply(bot, chat_id: int, template: str, *,
                      instruction: str, situation: str = "",
                      reply_to_message_id: int | None = None,
                      run_id: str | None = None) -> None:
    """Speak a conversational status/error phrase in the current role then send."""
    spoken = await _speak_template(
        int(chat_id), template, instruction=instruction,
        situation=situation, run_id=run_id)
    await _reply(bot, chat_id, spoken, reply_to_message_id)


async def _gate_refusal_speaking(publication, phrases, *, chat_id: int,
                                 run_id: str | None = None) -> str:
    """Gate refusal first line in the active role (O keeps exact pool phrase)."""
    if _media_unverified(publication):
        base = random.choice(FACTCHECK_MEDIA_ERROR_PHRASES)
        instruction = ("Коротко сообщи в действующей роли, что содержимое "
                       "изображения не удалось распознать или проверить. "
                       "Не выдумывай вердикт.")
    else:
        base = random.choice(tuple(phrases))
        instruction = ("Коротко сообщи в действующей роли этот отказ без "
                       "выдуманного вердикта, сохранив его смысл.")
    spoken = await _speak_template(
        chat_id, base, instruction=instruction, situation=base, run_id=run_id)
    return _with_publication_notice(spoken, publication)


def _gate_refusal_text(publication, phrases) -> str:
    """Ранний отказ гейта с честной причиной и оговоркой о медиа.

    ASAP-VISION-SYNC-01 §4 (review-fix2, B1): если распознавание картинки
    завершилось отказом, отказ «нечего проверять» недопустим даже при непустой
    подписи («проверь скрин» — текст, но не тезис). Первая строка называет
    настоящую причину, оговорка `publication.notice()` говорит, что именно
    осталось непроверенным."""
    if _media_unverified(publication):
        text = random.choice(FACTCHECK_MEDIA_ERROR_PHRASES)
    else:
        text = random.choice(tuple(phrases))
    return _with_publication_notice(text, publication)


# ── P1 (ASAP-VISION-SYNC-01 §4.6, review-fix2): отложенный фактчек ──────────


def _media_still_reading(publication) -> bool:
    """Связанное изображение ЕЩЁ распознаётся (pending, НЕ терминальный отказ).

    Отличие от `_media_unverified`: там содержимое уже потеряно и нужна честная
    оговорка, здесь работа идёт — запрос имеет смысл отложить и продолжить
    самому, а не просить пользователя повторить. Неоднозначная привязка
    исключена: там ответ — уточнение, а не ожидание."""
    media = getattr(publication, "media", None)
    if getattr(publication, "media_ambiguous", False):
        return False
    if _media_unverified(publication):
        return False
    return bool(getattr(publication, "has_image", False)
                and getattr(media, "image_not_analyzed", False))


async def _supersede_deferred_factcheck(message, target) -> None:
    """Свежая просьба отменяет прежнее отложенное намерение (один ответ)."""
    if _db is None:
        return
    try:
        from services import factcheck_orchestrator as orchestrator
        await orchestrator.cancel_deferred_factcheck(
            _db, chat_id=int(message.chat.id),
            target_message_id=int(getattr(target, "message_id", 0) or 0))
    except Exception:      # pragma: no cover — отмена не рвёт ход
        logger.debug("[factcheck] supersede failed", exc_info=True)


async def _defer_pending_factcheck(message, target, user_hint,
                                   publication) -> dict:
    """Durable-намерение «продолжить фактчек, когда картинка прочитается».

    Регистрируется ТЕМ ЖЕ механизмом, что и у Direct (§4.6): запись
    `vision:intent:<chat>:<msg>` + возобновление worker-sweep'ом Vision через
    единый оркестратор (своего пути доставки нет). `{}` — намерение не создано
    (нет БД, анализ уже готов, сбой): ответ остаётся прежним честным pending."""
    if _db is None:
        return {}
    try:
        from services import factcheck_orchestrator as orchestrator
        kind = "reply" if target is not message else "command"
        req = orchestrator.FactcheckRequest(
            chat_id=int(message.chat.id),
            trigger_tg_message_id=int(message.message_id),
            target_tg_message_id=int(getattr(target, "message_id", 0) or 0),
            target_text="", user_hint=user_hint, kind=kind)
        return await orchestrator.defer_factcheck_until_media_ready(
            _db, req, publication=publication)
    except Exception:      # pragma: no cover — fail-open, ответ уже есть
        logger.warning("[factcheck] defer failed | chat=%s",
                       getattr(message.chat, "id", None), exc_info=True)
        return {}


def _pending_phrase(deferred: dict) -> str:
    """Фраза «ещё разбираю»: с зарегистрированным намерением — без просьбы
    повторять (иначе пользователь пришлёт запрос второй раз и получит два
    ответа), без него — прежняя честная просьба подождать."""
    return random.choice(FACTCHECK_IMAGE_PENDING_AUTO_PHRASES if deferred
                         else FACTCHECK_IMAGE_PENDING_PHRASES)


async def _pending_refusal(message, target, user_hint,
                           publication) -> str | None:
    """Пока картинка читается, отказ «нечего проверять» недопустим.

    Возврат ``None`` — ожидания нет (изображение не связано/готово/упало) и
    работает прежняя ветка отказа. Иначе запрос откладывается и возвращается
    фраза ожидания (первая строка — из пула pending)."""
    if not _media_still_reading(publication):
        return None
    deferred = await _defer_pending_factcheck(message, target, user_hint,
                                              publication)
    base = _pending_phrase(deferred)
    return await _speak_template(
        message.chat.id, base,
        instruction=("Коротко сообщи в действующей роли, что изображение "
                     "ещё обрабатывается. Сохрани факт: если запрос сохранён, "
                     "продолжу сам; иначе — стоит повторить позже."),
        situation=base)


# ── Epic 72 (74.C.3, D275): фактчек на расшифровку ───────────────────

_TRANSCRIPTION_CLAIM_RE = re.compile(r"🗣:\s?(.*)", re.DOTALL)


def _transcription_claim_text(target: types.Message) -> str | None:
    """Чистый клейм из текста расшифровки — всё после анкера «🗣:».
    Telegram хранит .text БЕЗ html-разметки и уже декодированным
    (&lt; → < при отправке), поэтому unescape не нужен. Нет анкера → None."""
    m = _TRANSCRIPTION_CLAIM_RE.search(target.text or "")
    claim = m.group(1).strip() if m else ""
    return claim or None


async def _transcription_forward_author(chat_id: int,
                                        target: types.Message) -> str | None:
    """Epic 72 (74.C.3, D275): автор оригинального голосового из smart_messages
    (цепочка расшифровка→reply_to_message).

    FCT-S2-TARGET (TP8, FCT-101/106): приоритет — структурная атрибуция
    ``forward_source`` (её пишет существующий origin-резолвер из
    ``forward_origin``). ``author_name`` — display-name участника чата, а не
    идентичность источника: из него forward_source НЕ выводится (имя не
    связывается с персоной/каналом). Fail-open: нет DI/нет цепочки/нет
    записи/ошибка БД → None (= клейм без атрибуции)."""
    orig_id = getattr(getattr(target, "reply_to_message", None),
                      "message_id", None)
    if _db is None or orig_id is None:
        return None
    try:
        row = await _db.get_smart_message_by_tg_id(chat_id, orig_id)
    except Exception:
        logger.warning("[factcheck] transcription author lookup failed",
                       exc_info=True)
        return None
    if row is None:
        return None
    try:
        return row["forward_source"] or None
    except (KeyError, IndexError, TypeError):
        return None


@factcheck_router.message()
async def factcheck_handler(message: types.Message, bot: Bot = None):
    """Публичная точка входа: исполнение + снятие слота при отмене.

    FCT-1001 (S4): отменённая проверка не доставляет вердикт, поэтому занятый
    ею пользовательский слот возвращается (`_settle_cancelled`). `CancelledError`
    пробрасывается дальше — семантика asyncio не ломается."""
    _ACTIVE_SLOT.set(None)
    try:
        return await _factcheck_handler_impl(message, bot=bot)
    except asyncio.CancelledError:
        slot = _ACTIVE_SLOT.get()
        _ACTIVE_SLOT.set(None)
        if slot is not None:
            await _settle_cancelled(*slot)
        raise


async def _factcheck_handler_impl(message: types.Message,
                                  bot: Bot = None) -> None:
    if _service is None or bot is None:
        return UNHANDLED
    # MOD-ACL-UX-01 M2.1: master-флаг решается per chat через канонический
    # резолвер (GLOBAL-дефолт → явный CHAT-override); глобальный hot.get
    # больше не игнорирует настройку этого чата.
    if not await feature_gates.module_enabled(
            message.chat.id, key="flags.factcheck_enabled",
            default=settings.FACTCHECK_ENABLED):
        return UNHANDLED
    user_id = message.from_user.id if message.from_user else 0
    target, user_hint = _parse_trigger(message)
    # FC-MEDIA-OPTIONAL-01 §10.2 (M12): текстовая команда с ЯВНЫМ тезисом
    # («фактчек: правда ли, что …») — самостоятельный предмет проверки;
    # случайное фото рядом не становится обязательной целью.
    command_claim = False
    if target is None:
        from services.factcheck_suitability import has_checkable_core
        command_claim = bool(user_hint and has_checkable_core(user_hint))
    if target is None and command_claim:
        target = message
    if target is None:
        # ASAP-VISION-SYNC-01 F2: «фото прислали, потом отдельно „фактчек“» —
        # слабая связь по автору/ветке. Неоднозначность → короткое уточнение
        # (не «нечего проверять»); цели нет вовсе → прежний UNHANDLED.
        target, ambiguous = await _adjacent_target_or_ambiguous(message)
        if target is None:
            if ambiguous:
                _clarify = await _speak_template(
                    message.chat.id, random.choice(FACTCHECK_CLARIFY_PHRASES),
                    instruction=("Коротко попроси в действующей роли уточнить "
                                 "тезис или цель проверки, сохранив смысл."))
                await _reply(bot, message.chat.id, _clarify,
                             message.message_id)
                return
            return UNHANDLED
    logger.info("[factcheck] triggered | chat=%s user=%s", message.chat.id, user_id)
    # T-619: кулдаун — горячая точка (ConfigCache → settings-фолбек)
    cooldown_refresh(_cooldown, hot.get("limits.factcheck_cooldown_seconds",
                                        settings.FACTCHECK_COOLDOWN_SECONDS))
    # FCT-1001 (S4): проверка и занятие слота — ОДНА операция. Раньше
    # `remaining` и `touch` были раздельными: при персистентном трекере два
    # одновременных одинаковых запроса оба читали «свободно» и оба запускали
    # платную проверку (двойной расход). `_ACTIVE_SLOT` — для возврата слота
    # при отмене задачи.
    _ACTIVE_SLOT.set((message.chat.id, user_id))
    claimed, remaining = await cooldown_claim(
        _cooldown, message.chat.id, user_id)
    if not claimed:                            # 5.1 → РЕПЛАЙ НА ВЫЗОВ (message.message_id)
        _ACTIVE_SLOT.set(None)                 # слот принадлежит другому прогону
        await _speak_reply(
            bot, message.chat.id, throttle_phrase(remaining),
            instruction=("Коротко передай в действующей роли, что запрос "
                         "фактчека слишком частый и нужно подождать "
                         "указанное время."),
            reply_to_message_id=message.message_id)
        return                                # консьюм (D107: троттлинг — на вызов)
    # P1 (§4.6, review-fix2): свежая просьба по тому же сообщению ВЫТЕСНЯЕТ
    # прежнее отложенное намерение — иначе ответ пришёл бы дважды (сейчас и из
    # sweep'а). Чужие намерения (Direct) не трогаются.
    await _supersede_deferred_factcheck(message, target)
    # P0-FACTCHECK MEDIA (owner 25.10.2026 §3–§7): публикация целиком —
    # текст/подпись (в т.ч. с другого элемента альбома) + все изображения
    # через существующий Vision-контур. Раньше здесь был только текст, и
    # фото/альбом/пересыл без caption упирались в «проверять пустоту».
    publication = await _resolve_publication(message, target, user_hint)
    target_text = publication.text
    # I5 (§1.5): Reply — реальный Telegram ID. Для contextual-цели цель как
    # сообщение = анкор (её выбрал резолвер), поэтому ответ адресуется
    # ТРИГГЕРУ, а не пустому сообщению, на которое отвечал пользователь.
    delivery_reply_to = (message.message_id
                         if publication.target_source == "contextual"
                         else target.message_id)
    context_feed = None
    irrelevant = bool(target_text) and _is_irrelevant_target(target_text)
    # TP2 (FCT-103): референциальный намёк с НЕПУСТЫМ текстом («ну и что там?»)
    # — тоже повод искать структурный оригинал. Непустой текст намёка не
    # становится тезисом, если антецедент реально разрешён. Поиск аддитивный:
    # неразрешённый намёк не превращается в отказ (FCT-102), а идёт прежним
    # путём собственного текста.
    referential = (target is not message) and bool(target_text) \
        and not irrelevant and _is_referential_target(target_text)
    if not target_text or irrelevant or referential:
        # Уточнения №2/№6 (owner 25.10.2026): пустая ИЛИ консервативно
        # нерелевантная цель («лол», «ага», эмодзи) — не отказ. Сначала
        # обязательный широкий контекст (цепочка ответов + окно 200–300) БЕЗ
        # учёта гейта; материал найден → фактчек идёт по нему.
        probe = await _probe_context(message, target, publication, user_hint)
        if probe is not None and probe.claim is not None:
            target_text = probe.claim.text
            context_feed = probe.feed
            # M2 (§1.5): ЕДИНСТВЕННАЯ разрешённая подмена цели — contextual,
            # и она объявляется: происхождение, анкор и автор едут в
            # публикации, а не только в лог. Цель-сообщение становится
            # анкором, доставка — на триггер.
            publication = dataclasses.replace(
                publication, text=target_text, caption_text=target_text,
                augmented=True, claim_origin="context_window",
                claim_anchor_tg_message_id=probe.claim.tg_message_id,
                claim_anchor_author=probe.claim.author,
                claim_anchor_source=(probe.claim.source or "window"),
                target_source="contextual",
                target_tg_message_id=probe.claim.tg_message_id,
                text_sufficient=True,
                association_attempted=False,
                association_status="not_attempted",
                association_reason="contextual_target",
                media_ambiguous=False,
                # TP2/TP5: чем разрешён антецедент — structural|topic|tiebreak.
                hint_resolution=str(probe.claim.basis
                                    or probe.claim_basis or "structural"))
            delivery_reply_to = message.message_id
            # Единственная поверхность трассы — исполняющая ветка (§6): одна
            # запись `factcheck_target` на (chat, цель, claim), без дубля из
            # ingress. Legacy-путь объявляет её перед своей проверкой ниже.
            logger.info(
                "[factcheck] claim from context | chat=%s | target=%s | "
                "source=%s | basis=%s | anchor=%s | author=%s | window=%d | "
                "chain=%d | target_irrelevant=%s",
                message.chat.id, target.message_id, probe.claim.source,
                probe.claim.basis or probe.claim_basis,
                probe.claim.tg_message_id, probe.claim.author,
                probe.window_messages, probe.chain_len, irrelevant)
        elif probe is not None and probe.ambiguous \
                and (not target_text or irrelevant):
            # §4.3: сопоставимые кандидаты — уточнение, а не вердикт по
            # угаданному тезису (выбор «ближайшего» запрещён). Для цели с
            # СВОИМ текстом (в т.ч. референциальным) уточнение не навязывается:
            # TP2 аддитивен и срабатывает только при реально разрешённом
            # антецеденте.
            _emit_target_trace(publication, chat_id=message.chat.id,
                               trigger_tg_message_id=message.message_id,
                               delivery_reply_to=delivery_reply_to,
                               extra={"claim_candidates": len(
                                   probe.candidates)})
            _clarify = await _speak_template(
                message.chat.id, random.choice(FACTCHECK_CLARIFY_PHRASES),
                instruction=("Коротко попроси в действующей роли уточнить "
                             "тезис или цель проверки, сохранив смысл."))
            await _reply(bot, message.chat.id, _clarify,
                         target.message_id)
            logger.info(
                "[factcheck] claim candidates ambiguous | chat=%s | target=%s "
                "| candidates=%s", message.chat.id, target.message_id,
                len(probe.candidates))
            await _settle_cooldown(message.chat.id, user_id, "ambiguous")
            return
        elif referential and target_text:
            # TP2 аддитивен: структурный/контекстный антецедент не разрешён —
            # собственный текст цели проверяется прежним путём. Отказа из-за
            # «референциальности» нет: сомнение не становится отказом
            # (FCT-102 / ASAP-FC-ADMISSION-01 §2.1).
            logger.info("[factcheck] referential target unresolved | chat=%s "
                        "| target=%s | hint_resolution=none",
                        message.chat.id, target.message_id)
        else:
            phrase = _empty_content_phrase(publication, probe)
            # P1 (§4.6, review-fix2): пока картинка читается, просьба «повтори
            # через минуту» заменяется durable-намерением — продолжение придёт
            # само, повторять запрос не нужно.
            deferred = {}
            if phrase in FACTCHECK_IMAGE_PENDING_PHRASES:
                deferred = await _defer_pending_factcheck(
                    message, target, user_hint, publication)
            # Отдельная оговорка `publication.notice()` здесь не дублируется:
            # `_empty_content_phrase` уже называет фактическое состояние входа
            # (технический сбой / ещё распознаётся / нет тезиса на картинке).
            _out_phrase = _pending_phrase(deferred) if deferred else phrase
            _out_phrase = await _speak_template(
                message.chat.id, _out_phrase,
                instruction=("Коротко сообщи в действующей роли причину, по "
                             "которой фактчек сейчас не может идти: что не "
                             "проверено или чего не хватает. Не выдумывай "
                             "вердикт."),
                situation=_out_phrase)
            await _reply(bot, message.chat.id, _out_phrase,
                         target.message_id)
            logger.info(
                "[factcheck] no claim in target/context | chat=%s | target=%s "
                "| group=%s | probed=%d | image=%s | vision_failed=%s | "
                "pending=%s | window=%s | chain=%s | target_irrelevant=%s",
                message.chat.id, target.message_id,
                publication.media_group_id, len(publication.message_ids),
                publication.has_image, publication.media.vision_failed,
                publication.media.image_not_analyzed,
                None if probe is None else probe.window_messages,
                None if probe is None else probe.chain_len, irrelevant)
            # ASAP-FC-ADMISSION-01 §D: пустая/недоступная цель — не повод
            # расходовать полный лимит: обоснованный повтор не блокируется
            # (антиспам для реальных проверок сохраняется).
            await _settle_cooldown(message.chat.id, user_id, "unavailable")
            return
    forward_source = None
    if getattr(target, "forward_origin", None) is not None:
        forward_source = _extract_forward_source(target.forward_origin)  # reuse handlers/summary.py
    # P0-FACTCHECK media §3.7/§3.8: пересланная публикация сохраняет
    # атрибуцию, даже если forward_origin есть только у элемента с caption.
    if forward_source is None and publication.forward_source and (
            publication.augmented or publication.media_group_id):
        forward_source = publication.forward_source
    # Epic 72 (74.C.3, D275): реплай на расшифровку → клейм адресуем автору
    # исходного ГС; явный user-forward цели имеет приоритет (не регрессируем
    # существующий репост-вариант). Fail-open: записи нет → без атрибуции.
    if forward_source is None and _is_transcription_target(target):
        claim = _transcription_claim_text(target)
        if claim:
            target_text = claim
            # M7 (BD-7): тезис взят из расшифровки — это законная
            # нормализация, но происхождение обязано быть в публикации/трассе.
            publication = dataclasses.replace(
                publication, text=target_text, claim_origin="target_transcript")
        author = await _transcription_forward_author(message.chat.id, target)
        if author:
            forward_source = author
    # S13 FACTCHECK-REQUEST-INTEGRITY: ОДИН предмет проверки до всех стадий.
    # Материал = финальный текст публикации (после законной contextual/
    # транскрипционной нормализации); запрос = текст после команды целиком.
    subject = await _resolve_subject(message, target, publication,
                                     target_text, user_hint)
    logger.info("[factcheck] subject | chat=%s | origin=%s | by=%s | "
                "request=%s | form=%s | fp=%s", message.chat.id,
                getattr(subject, "origin", ""),
                getattr(subject, "resolved_by", ""),
                bool(getattr(subject, "request_part", "")),
                bool(getattr(subject, "form_request", "")),
                str(getattr(subject, "fingerprint", ""))[:12])
    # P0-FACTCHECK-CORRECTIVE (§6, решение владельца 28.10.2026): legacy
    # Exact Match Cache (`factcheck`) удалён — повторный тезис запускает
    # новую актуальную проверку; защита от повторной отправки того же
    # Telegram update — кулдаун и однократная диспетчеризация aiogram.
    # MCA-20 (ADR-1028-20 D3/D9): K1 ON → единый resolver + envelope-
    # пайплайн; OFF → легаси-путь ниже (легаси вычисление, d298f1f).
    # CFG-06 W3 (06H.2): единый оркестратор run_factcheck за миграционным
    # флагом (default OFF → прежняя развилка байт-в-байт).
    if _pipeline_v2_enabled():
        # v2 сам восстанавливает публикацию (одна реализация): текстовый
        # случай получает прежний target_text (включая клейм расшифровки);
        # медиа-случай — текст публикации БЕЗ материала, чтобы оркестратор
        # не задвоил OCR/описание.
        # B1 (§1.5/§10.3): сама публикация (цель/источник/происхождение/
        # анкор/материал) передаётся как есть — второй резолв по литеральной
        # цели терял объявленную contextual-подмену.
        v2_text = (publication.caption_text
                   if (publication.has_image or publication.media_group_id)
                   else target_text)
        outcome = await _factcheck_pipeline_v2(message, bot, target, v2_text,
                                               user_hint, forward_source,
                                               publication=publication,
                                               subject=subject)
        await _settle_cooldown(message.chat.id, user_id, outcome)
        return
    if _temporal_on():
        outcome = await _factcheck_temporal(message, bot, target, target_text,
                                            user_hint, forward_source,
                                            publication=publication,
                                            context_feed=context_feed,
                                            subject=subject)
        await _settle_cooldown(message.chat.id, user_id, outcome)
        return
    # Раунд N (T-841): слот пула per-chat перед LLM-вызовом check_claim
    # (cache-hit и пустой-контекст выше — быстрые пути БЕЗ пула). Таймаут →
    # SMARTMODULE_BUSY_PHRASES (реплай на ВЫЗОВ, как 5.1).
    # FCT-S2-TARGET §6: legacy-ветка объявляет уже разрешённую цель/claim
    # ОДИН раз (temporal/v2 объявляют её внутри себя) — единственная трасса на
    # вход, без дубля и без собственных эвристик цели.
    _emit_target_trace(publication, chat_id=message.chat.id,
                       trigger_tg_message_id=message.message_id,
                       delivery_reply_to=delivery_reply_to, route="handler_legacy")
    pool = get_smartmodule_concurrency_pool()
    permit = await pool.try_acquire(message.chat.id,
                                    timeout=smartmodule_wait_seconds())
    if permit is None:
        logger.warning("[factcheck] concurrency slot timeout | chat=%s",
                       message.chat.id)
        await _speak_reply(
            bot, message.chat.id, random.choice(SMARTMODULE_BUSY_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что сейчас "
                         "слишком много одновременных запросов и проверка "
                         "не запущена. Не выдумывай вердикт."),
            reply_to_message_id=message.message_id)
        await _settle_cooldown(message.chat.id, user_id, "busy")
        return
    try:
        # Epic 60 (65.7, T-475): «печатает…» от контекста в ИИ до отправки.
        async with typing_active(bot, message.chat.id):
            if context_feed is not None:
                chat_context, gate_decision = context_feed, None
            else:
                chat_context, gate_decision = await _fetch_context_with_gate(
                    message.chat.id,
                    hot.get("limits.factcheck_context_before",
                            settings.FACTCHECK_CONTEXT_BEFORE),
                    hot.get("limits.factcheck_context_after",
                            settings.FACTCHECK_CONTEXT_AFTER),
                    target_tg_message_id=target.message_id,
                    trigger_message_id=message.message_id,
                    claim_text=(str(getattr(subject, "text", "") or "")
                                or target_text),
                    admission_text=target_text,
                    user_hint=user_hint,
                    explicit_request=True)
            # Review fix: описание изображения — контекст, не тезис.
            media_context = publication.material_context()
            if media_context:
                chat_context = f"{chat_context}\n\n{media_context}".strip()
            # CFG-06 W2 (06B.3/06J.3): короткая реплика без поиска —
            # без кеш-записи (идемпотентность 59.2 сохранена).
            if gate_decision is not None \
                    and gate_decision.decision == "no_claim_after_context":
                pending_reply = await _pending_refusal(
                    message, target, user_hint, publication)
                if pending_reply is not None:
                    await send_chunked_reply(
                        bot, message.chat.id,
                        _with_publication_notice(pending_reply, publication),
                        delivery_reply_to)
                    await _settle_cooldown(message.chat.id, user_id, "pending")
                    return
                await send_chunked_reply(
                    bot, message.chat.id,
                    await _gate_refusal_speaking(
                        publication, FACTCHECK_NO_CLAIM_PHRASES,
                        chat_id=message.chat.id),
                    delivery_reply_to)
                await _settle_cooldown(message.chat.id, user_id, "no_claim")
                return
            if gate_decision is not None \
                    and gate_decision.decision == "ambiguous_needs_clarification":
                pending_reply = await _pending_refusal(
                    message, target, user_hint, publication)
                if pending_reply is not None:
                    await send_chunked_reply(
                        bot, message.chat.id,
                        _with_publication_notice(pending_reply, publication),
                        delivery_reply_to)
                    await _settle_cooldown(message.chat.id, user_id, "pending")
                    return
                await send_chunked_reply(
                    bot, message.chat.id,
                    await _gate_refusal_speaking(
                        publication, FACTCHECK_CLARIFY_PHRASES,
                        chat_id=message.chat.id),
                    delivery_reply_to)
                await _settle_cooldown(message.chat.id, user_id, "ambiguous")
                return
            verdict = await _service.check_claim(
                (str(getattr(subject, "text", "") or "") or target_text),
                user_hint, forward_source, chat_id=message.chat.id,
                chat_context=chat_context or None,
            )
            delivered_text = _with_publication_notice(verdict, publication)
            sent_ids: list = []
            await send_chunked_reply(bot, message.chat.id, delivered_text,
                                     delivery_reply_to, sent_ids=sent_ids)
            # UR-23.4 (UR-C): ledger доставленного ответа — как в temporal
            # ветке выше (тот же `record_factcheck_output`); только после
            # подтверждённой отправки, fail-open. Здесь нет temporal run_id —
            # честный новый correlation_id доставки.
            if sent_ids:
                from services import bot_output_ledger as _bol
                from services import usage_events as _ue
                await _bol.record_factcheck_output(
                    _db, chat_id=message.chat.id,
                    tg_message_id=sent_ids[0], text=delivered_text,
                    bot_user_id=getattr(bot, "id", None),
                    parent_message_ref=(f"tg:{delivery_reply_to}"
                                        if delivery_reply_to is not None
                                        else None),
                    correlation_id=_ue.new_correlation_id())
        # P0-FACTCHECK-CORRECTIVE (§6): записи вердикт-кеша больше нет —
        # успешная генерация доставляется без кеширования (59.2-идемпотент-
        # ность одного запуска и защита от двойной отправки сохранены).
        logger.info("[factcheck] verdict sent | chat=%s", message.chat.id)
    except LLMBadResponseError as exc:
        # Epic 60 (65.1, T-469): пустой ответ модели → молчание + 🗿 (НЕ R13).
        logger.warning("[factcheck] empty answer — silence | chat=%s | error=%s",
                       message.chat.id, exc)
        await react_moai(bot, message.chat.id, delivery_reply_to)
        await _settle_cooldown(message.chat.id, user_id, "error")
    except AllSearchEnginesFailedException:
        logger.exception("[factcheck] search failed | chat=%s", message.chat.id)
        _search_err = await _speak_template(
            message.chat.id, random.choice(FACTCHECK_ERROR_PHRASES),
            instruction=("Коротко сообщи в действующей роли, что поиск "
                         "недоступен и проверить факт не удалось. Не "
                         "выдумывай вердикт."),
            situation="Поисковые сервисы недоступны.")
        await _reply(bot, message.chat.id, _search_err,  # 5.4b → ЦЕЛЕВОЕ
                     delivery_reply_to)
        await _settle_cooldown(message.chat.id, user_id, "error")
    except LLMError as exc:
        logger.warning("[factcheck] LLM failed | chat=%s | error=%s",   # Epic 47 (D190): WARNING без traceback
                       message.chat.id, exc)
        await _speak_reply(
            bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),  # 5.5
            instruction=("Коротко сообщи в действующей роли, что модель "
                         "сейчас не ответила и проверка не завершена. Не "
                         "выдумывай вердикт."),
            reply_to_message_id=delivery_reply_to)
        await _settle_cooldown(message.chat.id, user_id, "error")
    except Exception:
        logger.exception("[factcheck] unexpected error | chat=%s", message.chat.id)
        await _speak_reply(
            bot, message.chat.id, random.choice(LLM_ERROR_PHRASES),  # 5.5
            instruction=("Коротко сообщи в действующей роли, что проверка "
                         "сорвалась по технической причине и вердикт не "
                         "получен. Не выдумывай вердикт."),
            reply_to_message_id=delivery_reply_to)
        await _settle_cooldown(message.chat.id, user_id, "error")
    finally:
        permit.release()
