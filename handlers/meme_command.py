"""MEME-PIPELINE-REFactor-01 §4 — админская диагностическая команда ``/meme``.

Ручной запуск СУЩЕСТВУЮЩЕГО мем-пайплайна
(``services.meme_initiative.consider_chat(..., manual=True)``): второй ветки
генерации нет (§6 ТЗ), меняется только слой вызова, прав и доставки.

Замороженный порядок обработчика (``arch/integration-decisions.md`` §10.1):

1. RBAC — существующий механизм ``services.roles.access_for`` плюс прямой
   ``settings.ADMIN_USER_ID`` (§4). Не-админу — полная тишина: ни ответа, ни
   удаления его сообщения, ни генерации.
2. Разбор команды (``Command("meme")``; аргументы не используются).
3. Удаление сообщения команды — ПЕРВОЕ сетевое действие обработчика, до
   любого этапа пайплайна: след исчезает сразу, даже если пайплайн идёт
   десятки секунд или падает (дополнение владельца 03.11.2026).
4. Маркер приоритета ``manual_priority_until`` ОДНИМ стейтментом — ДО
   генерации (INIT-COORD §6): с этого момента автоматический путь не может
   перейти в ``sending``, приоритет заявлен атомарно, а не «после отправки».
   P0IM-MM-MARKER: маркер СНИМАЕТСЯ в ``finally`` на ЛЮБОМ терминальном
   исходе (успех, отказ, ошибка, отмена запуска); TTL 600 с остаётся
   страховкой на случай падения процесса, а не механизмом. Неудачная запись
   маркера — факт журнала попытки, а не только WARNING.
5. Пайплайн: ``consider_chat(db, chat_id, manual=True, ...)``.
6. Доставка: успех — только изображение (путь ``sender`` не меняется), сбой —
   ровно одно короткое сообщение без кодов, промпта, выжимки и прикола.
7. Отмена процесса (рестарт сервиса) — тоже терминальный исход (P0IM-D7):
   ``asyncio.CancelledError`` ловится явно (это ``BaseException``, поэтому
   ``except Exception`` его не видит), пайплайн пишет терминальную строку с
   реальным этапом остановки, пользователь получает одно короткое сообщение
   о прерванном запуске — только если изображение не ушло. Чистый запуск
   такого сообщения не получает.

Автоудаление best-effort: ровно ОДИН ``message.delete()`` с ограниченным
ожиданием; любой исход (403, >48 ч, сеть, уже удалено, таймаут) переживаем,
сбой остаётся только в логе (WARNING без traceback), пайплайн от него не
зависит, добивающих фоновых задач нет. Ответ уходит НОВЫМ сообщением в тот же
чат без reply-цели, поэтому доставка не зависит от исхода удаления.

Команда нигде не рекламируется: в меню ``/`` и справку не добавляется
(``services/bot_commands.py`` не трогаем).
"""
import asyncio
import logging

from aiogram import Router, types
from aiogram.filters import Command

from config.settings import settings

logger = logging.getLogger(__name__)

meme_command_router = Router()

#: Предел ожидания удаления сообщения команды (arch §10.1): зависший сетевой
#: вызов не отодвигает старт пайплайна.
DELETE_TIMEOUT_SECONDS = 5.0

#: Код причины → одно короткое бытовое сообщение. Коды, промпт, выжимка и
#: прикол в чат не попадают (arch §4): только причина, понятная человеку.
_FAILURE_TEXT = {
    "image_module_off": "Генерация картинок выключена.",
    "image_provider_not_configured": "Провайдер картинок не настроен.",
    "image_provider_unhealthy": "Провайдер картинок сейчас недоступен.",
    "summary_failed": "Не получилось собрать выжимку из переписки.",
    "joke_generation_failed": "Не получилось придумать прикол.",
    "joke_empty": "Не получилось придумать прикол.",
    "no_joke_budget": "Шаблон картинки не оставил места для прикола.",
    "template_empty": "Шаблон промпта картинки не задан.",
    "image_generation_failed": "Провайдер картинок не отдал изображение.",
    "low_activity": "В чате слишком мало сообщений для мема.",
    "schema_absent": "Журнал мемов ещё не инициализирован.",
    "length_limit_unknown": "Не удалось определить лимит длины промпта.",
    "publish_blocked": "Отправка мема не удалась.",
    # INIT-COORD: координация с автоматическими публикациями.
    "publication_in_flight": ("В этом чате уже идёт отправка — "
                              "попробуйте через минуту."),
    "publication_conflict": ("Публикация не сделана: в чате одновременно "
                             "идёт другой инициативный пост."),
    "publication_expired": ("Бронь публикации истекла — попробуйте ещё раз."),
    # P0 03.11.2026: готовый мем больше НЕ отменяется из-за нового сообщения
    # в чате — этот текст остаётся только для исторического кода журнала.
    "publication_stale": ("Готовый мем не отправлен: результат потерял "
                          "актуальность."),
    "source_material_gone": ("Исходные сообщения этого мема удалены из чата — "
                             "отправлять нечего."),
    # B2 (P0 corrective): права отозваны после старта генерации.
    "rights_revoked": "Права на отправку мема в этом чате отозваны.",
}
#: Ничего конкретного сказать нельзя — общая короткая фраза без внутренностей.
_GENERIC_FAILURE = "Мем не получился. Попробуйте позже."
#: P0IM-D7: запуск ОБОРВАН (рестарт сервиса/отмена процесса). Короткая
#: честная фраза без кодов и внутренностей. Отправляется ТОЛЬКО когда прогон
#: реально прерван и изображение не ушло; чистый запуск её не получает.
_INTERRUPTED_TEXT = "Мем не успел: запуск прервался. Попробуйте ещё раз."

_db = None
_llm = None
_bot = None
_pipeline_seams: dict = {}


def setup_meme_command(db, llm, bot, *, pipeline_seams: dict | None = None) -> None:
    """DI из ``bot.py``: БД, LLM-клиент, бот.

    ``pipeline_seams`` — швы ``consider_chat`` для тестов (продакшн передаёт
    пусто, значения по умолчанию берёт сам пайплайн).
    """
    global _db, _llm, _bot, _pipeline_seams
    _db = db
    _llm = llm
    _bot = bot
    _pipeline_seams = dict(pipeline_seams or {})


async def is_meme_admin(user_id, chat_id) -> bool:
    """RBAC команды: ``is_global_admin`` / ``is_local_admin`` / ADMIN_USER_ID.

    Права НЕ обходятся: это тот же ``roles.access_for``, что у остальных
    админских точек. Ошибка проверки доступа = отказ (не 500 в чат).
    """
    try:
        uid = int(user_id or 0)
    except (TypeError, ValueError):
        return False
    if not uid:
        return False
    admin_id = int(getattr(settings, "ADMIN_USER_ID", 0) or 0)
    if admin_id and uid == admin_id:
        return True
    try:
        from services import roles
        ctx = await roles.access_for(
            uid, int(chat_id) if chat_id is not None else None)
    except Exception:
        logger.warning("[/meme] access check failed | user=%s chat=%s",
                       uid, chat_id)
        return False
    return bool(getattr(ctx, "is_global_admin", False)
                or getattr(ctx, "is_local_admin", False))


async def delete_command_message(message) -> bool:
    """Одно best-effort удаление сообщения команды.

    Исключение не выходит наружу, повторных попыток и добивающих задач нет:
    сбой виден в логе ОДНИМ WARNING с типом исключения и без traceback.
    """
    chat_id = int(getattr(message.chat, "id", 0) or 0)
    message_id = int(getattr(message, "message_id", 0) or 0)
    try:
        await asyncio.wait_for(message.delete(), DELETE_TIMEOUT_SECONDS)
    except Exception as exc:
        logger.warning("[/meme] command delete failed (%s) | chat=%s msg=%s",
                       type(exc).__name__, chat_id, message_id)
        return False
    logger.info("[/meme] command deleted | chat=%s msg=%s", chat_id, message_id)
    return True


def _sender(bot):
    """Доставка — тот же binding, что у авто-инициативы (§6): только фото.

    Переиспользуется существующий путь вместо копии: правило «успех = только
    изображение, без caption и без follow-up» остаётся в одном месте.
    """
    from services.initiative_observer import InitiativeObserverRunner
    return InitiativeObserverRunner(None, bot=bot)._meme_sender()


async def claim_manual_priority(chat_id: int) -> dict:
    """Маркер приоритета ручного запуска ДО генерации (INIT-COORD §6).

    Один стейтмент по таблице брони: автоматический путь в этом чате не сможет
    перейти ``claimed → sending``, пока маркер жив (``MANUAL_PRIORITY_SECONDS``).

    Возвращается ЗАПИСЬ о фактической записи маркера (``ok``/``until``/
    ``detail``), а не голое число: P0IM-MM-MARKER требует, чтобы неудачная
    запись была видна в записи попытки, а не только WARNING-ом в логе.
    ``until`` — ровно то значение, которое поставил ЭТОТ запуск: по нему же
    маркер снимается в терминальном исходе (чужой маркер не гасится).
    """
    if _db is None:
        return {"ok": False, "until": 0, "detail": "no_db"}
    try:
        from services import publication_coordination as pub
        coordinator = pub.PublicationCoordinator(_db)
        until = await coordinator.claim_manual_priority(int(chat_id))
    except Exception as exc:
        logger.warning("[/meme] manual priority marker failed | chat=%s",
                       chat_id, exc_info=True)
        return {"ok": False, "until": 0,
                "detail": f"exception:{type(exc).__name__}"}
    if not until:
        logger.warning("[/meme] manual priority marker not written | chat=%s",
                       chat_id)
        return {"ok": False, "until": 0, "detail": "marker_not_written"}
    return {"ok": True, "until": int(until), "detail": ""}


async def release_manual_priority(chat_id: int, until, *,
                                  job_id: str = "") -> bool:
    """Снять СВОЙ маркер приоритета в терминальном исходе (P0IM-MM-MARKER).

    Вызывается из ``finally`` обработчика, поэтому снимает маркер и при успехе,
    и при отказе, и при ошибке, и при отмене запуска. ``MANUAL_PRIORITY_SECONDS``
    остаётся СТРАХОВКОЙ на случай падения процесса, а не механизмом снятия.

    ``job_id`` (P0IM-PB-MANUAL): после фактического снятия факт ``{released,
    until}`` дописывается в ТЕРМИНАЛЬНУЮ строку этой же попытки (существующее
    поле ``detail``), чтобы освобождение маркера было видно в трассе. Второй
    строки/схемы нет; повторное снятие ничего не перезаписывает.
    """
    try:
        mark = int(until or 0)
    except (TypeError, ValueError):
        mark = 0
    if _db is None or not mark:
        return False
    try:
        from services import publication_coordination as pub
        coordinator = pub.PublicationCoordinator(_db)
        cleared = await coordinator.release_manual_priority(int(chat_id),
                                                           until=mark)
    except Exception:
        logger.warning("[/meme] manual priority clear failed | chat=%s",
                       chat_id, exc_info=True)
        return False
    if not cleared:
        logger.warning("[/meme] manual priority not cleared | chat=%s "
                       "until=%s", chat_id, mark)
    elif str(job_id or "").strip():
        # Факт снятия — аддитивно в терминальную строку ТОЙ ЖЕ попытки.
        # Сбой записи не отменяет снятие и не меняет исход запуска.
        try:
            from services import meme_initiative as meme
            ledger = await asyncio.to_thread(meme.open_ledger, _db)
            if ledger is not None:
                await asyncio.to_thread(
                    ledger.merge_terminal_facts,
                    int(chat_id), str(job_id),
                    {"manual_priority_release": {"released": True,
                                                 "until": mark}})
        except Exception:
            logger.warning("[/meme] manual priority release not recorded | "
                           "chat=%s", chat_id, exc_info=True)
    return bool(cleared)


async def run_manual_pipeline(chat_id: int, bot, *, request_ref: str = "",
                              permission_check=None, manual_priority=None,
                              trace=None):
    """Один ручной проход существующего пайплайна (``manual=True``).

    ``manual=True`` обходит суточную квоту, кулдаун, минимум сообщений,
    случайный триггер, тихие часы, in-flight и гейт публикации; НЕ обходит
    RBAC, готовность image-модуля/провайдера, наличие журнала, разрешимость
    бюджета и контракт доставки (arch §4).

    ``permission_check`` — РЕАЛЬНАЯ перепроверка прав автора ПЕРЕД публикацией
    (B2): обработчик передаёт сюда тот же ``is_meme_admin``, что и на входе.
    Права, отозванные за время генерации, дают свой код ``rights_revoked``, а
    не общий «publish blocked».

    ``manual_priority`` — факт записи маркера приоритета (P0IM-MM-MARKER):
    попадает в журнал попытки, поэтому неудачная запись маркера — видимая
    запись, а не только WARNING в логе.

    ``trace`` — ``meme_initiative.RunTrace`` этого запуска: обработчик по нему
    узнаёт реальный этап остановки и факт доставки, если прогон оборвётся.

    ``request_ref`` — id сообщения ``/meme``: попадает в снапшот источника и
    в события попытки (run/correlation). Сам мем уходит НОВЫМ сообщением:
    сообщение команды удаляется до генерации (arch §10.1), поэтому reply-цели
    у доставки нет — это ограничение существующего транспорта, а не отказ от
    доставки готового мема.

    ``prompt_override`` не передаётся: шаблон берётся из слоёв настроек, иначе
    ``L`` считался бы без потолка модели (ревью P1, п.5).
    """
    from services import meme_initiative as meme
    params: dict = {
        "manual": True,
        "llm": _llm,
        "sender": _sender(bot),
        "ledger": (await asyncio.to_thread(meme.open_ledger, _db)
                   if _db is not None else None),
        "request_ref": str(request_ref or ""),
        "permission_check": permission_check,
        "manual_priority": manual_priority,
        "trace": trace,
    }
    params.update(_pipeline_seams)
    return await meme.consider_chat(_db, int(chat_id), **params)


async def _report_failure(bot, chat_id: int, reason: str = "") -> None:
    """Ровно одно короткое сообщение об ошибке новым сообщением, без reply."""
    text = _FAILURE_TEXT.get(str(reason or ""), _GENERIC_FAILURE)
    if bot is None:
        logger.warning("[/meme] no bot to report failure | chat=%s", chat_id)
        return
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception as exc:
        logger.warning("[/meme] failure notice not delivered (%s) | chat=%s",
                       type(exc).__name__, chat_id)


async def _report_interrupted(bot, chat_id: int) -> None:
    """Одно короткое сообщение о ПРЕРВАННОМ запуске (P0IM-D7).

    Пользователь не должен остаться в тишине после того, как его ``/meme``
    убил рестарт сервиса. Фраза бытовая, без кодов, промпта и выжимки; сбой
    доставки (сессия бота уже закрывается) остаётся одним WARNING.
    """
    if bot is None:
        logger.warning("[/meme] no bot to report interruption | chat=%s",
                       chat_id)
        return
    try:
        await bot.send_message(chat_id=chat_id, text=_INTERRUPTED_TEXT)
    except Exception as exc:
        logger.warning("[/meme] interruption notice not delivered (%s) | "
                       "chat=%s", type(exc).__name__, chat_id)


def _log_interruption(chat_id: int, run) -> None:
    """След обрыва в логе: чат, реальный этап, идентичность запуска."""
    logger.warning("[/meme] run interrupted | chat=%s | stage=%s | run=%s | "
                   "delivered=%s", chat_id, getattr(run, "stage", ""),
                   getattr(run, "job_id", ""), bool(getattr(run, "delivered",
                                                            False)))


@meme_command_router.message(Command("meme"))
async def cmd_meme(message: types.Message) -> None:
    """``/meme`` — ручная диагностика мем-пайплайна (только админ)."""
    chat_id = int(getattr(getattr(message, "chat", None), "id", 0) or 0)
    if not chat_id:
        return
    user = getattr(message, "from_user", None)
    user_id = int(getattr(user, "id", 0) or 0)
    if not await is_meme_admin(user_id, chat_id):
        # Полная тишина: чужое сообщение не трогаем и не подтверждаем, что
        # такая команда вообще существует.
        logger.debug("[/meme] non-admin rejected | user=%s chat=%s",
                     user_id, chat_id)
        return

    # Первое сетевое действие: след команды исчезает до любого этапа.
    await delete_command_message(message)

    # Приоритет заявлен ДО генерации: автоматический путь уже не сможет
    # перейти в `sending`, пока маркер жив (INIT-COORD §6). Запись о факте
    # записи маркера (в т.ч. неудачной) уходит в журнал попытки.
    from services import meme_initiative as meme
    marker = await claim_manual_priority(chat_id)
    marker_until = marker.get("until") if isinstance(marker, dict) else marker

    bot = _bot if _bot is not None else getattr(message, "bot", None)
    request_ref = str(getattr(message, "message_id", 0) or "")
    # B2: та же проверка прав, что и на входе, но уже ПЕРЕД публикацией —
    # отозванные за время генерации права дают свой код, а не общий гейт.
    async def _permission_check() -> bool:
        return await is_meme_admin(user_id, chat_id)

    # P0IM-D7: трасса ЭТОГО запуска — по ней видно реальный этап остановки и
    # факт доставки, если прогон оборвётся отменой.
    run = meme.RunTrace(chat_id=chat_id)
    try:
        result = await run_manual_pipeline(chat_id, bot,
                                           request_ref=request_ref,
                                           permission_check=_permission_check,
                                           manual_priority=marker,
                                           trace=run)
    except asyncio.CancelledError:
        # Отмена (рестарт сервиса) — ТЕРМИНАЛЬНЫЙ исход, а не тишина:
        # терминальную строку с реальным этапом уже записал пайплайн, а
        # пользователь получает одно короткое честное сообщение — только если
        # картинка действительно не ушла. Отмену пробрасываем дальше: это
        # остановка процесса.
        _log_interruption(chat_id, run)
        if not bool(getattr(run, "delivered", False)):
            await _report_interrupted(bot, chat_id)
        raise
    except Exception as exc:
        # Пайплайн обязан деградировать сам; сюда приходит только сбой моста
        # (журнал/БД) — в чат уходит одно короткое сообщение, без внутренностей.
        logger.warning("[/meme] manual run raised (%s) | chat=%s",
                       type(exc).__name__, chat_id)
        await _report_failure(bot, chat_id)
        return
    finally:
        # P0IM-MM-MARKER: маркер приоритета снимается на КАЖДОМ терминальном
        # исходе (успех/отказ/ошибка/отмена). TTL 600 с — страховка на случай
        # падения процесса, а не механизм снятия. P0IM-PB-MANUAL: факт снятия
        # дописывается в терминальную строку этой же попытки.
        await release_manual_priority(chat_id, marker_until,
                                      job_id=str(getattr(run, "job_id", "") or ""))

    if result is not None and bool(getattr(result, "published", False)):
        return  # успех = только изображение, отправленное sender'ом пайплайна

    reason = str(getattr(result, "reason", "") or "")
    logger.info("[/meme] not published | chat=%s | stage=%s | reason=%s",
                chat_id, str(getattr(result, "stage", "") or ""), reason)
    await _report_failure(bot, chat_id, reason)
