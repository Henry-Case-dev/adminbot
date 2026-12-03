"""EPIC-LIVING-PERSONALITY §7 — семантический разбор и исполнение модерации.

Три обязанности, все серверные:

1. **Свободный текст → типизированное намерение.** Пользователь пишет как в
   живом разговоре («заткнуть Лёху на день», «удаляй каждое третье сообщение
   Алины два часа», «удали это»). LLM выбирает ОДНУ зарегистрированную
   moderation capability и аргументы; никакой таблицы фраз, regex-классификатора
   или списка ключевых слов здесь нет. Набор возможностей — это
   ``MODERATION_CAPABILITIES``: добавление нового инструмента расширяет выбор
   модели, а не словарь.
2. **Идентичность и права — только сервер.** Модель может назвать цель словами,
   но не является источником ``user_id``/``message_id``. Цель берётся из
   реального Telegram-объекта (reply на сообщение участника), проверяется
   членство, защита (бот/владелец/администратор/сам покупатель) и фактические
   права бота.
3. **Исполнение одобренной возможности.** ``execute_capability`` выполняет
   ровно утверждённое действие узким Telegram-вызовом и возвращает честный
   исход; длительное правило удаления новых сообщений создаётся durable-строкой
   ``shop_moderation_rules`` и исполняется событийным хуком.

Модуль не публикует опросы и не принимает решений по голосам — это
``services.shop_vote_lifecycle``.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from services import shop_votes as votes

logger = logging.getLogger(__name__)

# ── capability registry (единственный источник возможностей) ───────────────
CAP_MUTE = "mute"
CAP_KICK = "kick"
CAP_BAN = "ban"
CAP_DELETE_MESSAGE = "delete_message"
CAP_DELETE_NEW = "delete_new_messages"

#: Telegram документирует превращение слишком коротких/длинных ``until_date``
#: в бессрочное ограничение (менее 30 секунд или более 366 суток).
MIN_RESTRICTION_SECONDS = 30
MAX_RESTRICTION_SECONDS = 366 * 86400


@dataclass(frozen=True)
class ModerationCapability:
    key: str
    title: str
    description: str
    needs_target_user: bool = True
    needs_duration: bool = False
    needs_reply_message: bool = False
    allows_cadence: bool = False

    def as_prompt_row(self) -> dict:
        return {
            "capability": self.key,
            "title": self.title,
            "description": self.description,
            "requires": {
                "target_person": self.needs_target_user,
                "duration": self.needs_duration,
                "reply_message": self.needs_reply_message,
                "cadence": self.allows_cadence,
            },
        }


MODERATION_CAPABILITIES: dict[str, ModerationCapability] = {
    CAP_MUTE: ModerationCapability(
        key=CAP_MUTE,
        title="Временный мут",
        description=("Временно запретить участнику отправлять сообщения в этом "
                     "чате на указанный срок. Требует срока."),
        needs_duration=True,
    ),
    CAP_KICK: ModerationCapability(
        key=CAP_KICK,
        title="Кик",
        description=("Однократно исключить участника из чата с возможностью "
                     "вернуться. Срок не нужен; это не бан."),
    ),
    CAP_BAN: ModerationCapability(
        key=CAP_BAN,
        title="Бан на срок",
        description=("Запретить участнику вход в чат на указанный срок. "
                     "Требует срока."),
        needs_duration=True,
    ),
    CAP_DELETE_MESSAGE: ModerationCapability(
        key=CAP_DELETE_MESSAGE,
        title="Удалить одно сообщение",
        description=("Удалить конкретное сообщение, на которое отвечает "
                     "покупатель. Требует reply на это сообщение."),
        needs_target_user=False,
        needs_reply_message=True,
    ),
    CAP_DELETE_NEW: ModerationCapability(
        key=CAP_DELETE_NEW,
        title="Удалять новые сообщения",
        description=("В течение указанного срока удалять новые сообщения "
                     "участника: каждое подходящее (N=1) или каждое N-е. "
                     "Требует срока."),
        needs_duration=True,
        allows_cadence=True,
    ),
}

#: Плейсхолдеры, которыми пользуются люди, указывая на автора reply.
_DEICTIC_TARGETS = frozenset({
    "это", "этот", "эта", "этого", "этой", "его", "её", "ее", "ему", "ей",
    "этим", "этом", "тут", "здесь", "вот", "этот человек", "этот участник",
    "выше", "наверху",
})


class IntentError(ValueError):
    """Намерение не может быть построено; ``reason_code`` — машинный код."""

    def __init__(self, reason_code: str):
        super().__init__(str(reason_code))
        self.reason_code = str(reason_code or "intent_invalid")[:96]


@dataclass(frozen=True)
class IntentDraft:
    """Типизированное намерение после серверной проверки.

    ``target_user_id`` — только реальный Telegram id (из reply), не из текста
    и не из аргументов модели. ``revision`` — immutable отпечаток намерения.
    """

    capability: str
    target_user_id: int | None = None
    target_label: str = ""
    target_username: str = ""
    target_message_id: int | None = None
    duration_seconds: int | None = None
    cadence: int = 1
    reason: str = ""
    proposal_text: str = ""
    revision: str = ""

    def as_params(self) -> dict:
        """Плоские params для frozen quote (только JSON-примитивы)."""
        params: dict[str, Any] = {"capability": self.capability}
        if self.target_user_id is not None:
            params["target_user_id"] = int(self.target_user_id)
        if self.target_username:
            # Имя/username в заголовке опроса — из проверенного reply, не из
            # свободного текста и не из аргументов модели.
            params["target_username"] = str(self.target_username)[:64]
        if self.target_message_id is not None:
            params["message_id"] = int(self.target_message_id)
        if self.duration_seconds is not None:
            params["duration_seconds"] = int(self.duration_seconds)
        if self.capability == CAP_DELETE_NEW:
            params["cadence"] = int(self.cadence)
        if self.proposal_text:
            params["proposal"] = self.proposal_text[:256]
        if self.revision:
            params["proposal_revision"] = self.revision[:64]
        return params

    def as_intent(self) -> dict:
        data = self.as_params()
        data["target_label"] = self.target_label[:128]
        data["target_username"] = self.target_username[:64]
        if self.reason:
            data["reason"] = self.reason[:200]
        return data


# ── LLM parse ──────────────────────────────────────────────────────────────
_SYSTEM_PROMPT = (
    "Ты разбираешь просьбу о модерации чата. Верни СТРОГО один JSON-объект "
    "без пояснений и без markdown. Поля: capability (одна из перечисленных "
    "возможностей), duration_seconds (целое число секунд или null), cadence "
    "(целое N>=1 или null), target_mention (слова, которыми пользователь "
    "назвал участника, или null), reason (короткая причина по правилам чата "
    "или null), needs_clarification (true/false), question (один короткий "
    "вопрос, если не хватает обязательного параметра, иначе null). "
    "Не придумывай capability, не придумывай идентификаторы, не добавляй "
    "полей. Если просьба не про модерацию — needs_clarification=true и "
    "question с просьбой уточнить. Срок понимай буквально: «день»=86400, "
    "«час»=3600, «два часа»=7200, «неделя»=604800."
)


def _catalogue_text() -> str:
    rows = [cap.as_prompt_row() for cap in MODERATION_CAPABILITIES.values()]
    return json.dumps(rows, ensure_ascii=False, sort_keys=True)


def _context_block(*, chat_title: str, reply_author: Mapping | None,
                   buyer_is_reply_author: bool) -> str:
    lines = [f"Чат: {chat_title or 'без названия'}."]
    if reply_author:
        lines.append(
            "Пользователь ответил на сообщение участника: "
            f"имя={reply_author.get('name', '')!r}, "
            f"username={('@' + str(reply_author.get('username')))
                        if reply_author.get('username') else 'нет'}, "
            f"это сам покупатель={buyer_is_reply_author}.")
    else:
        lines.append("Пользователь НЕ ответил на сообщение участника.")
    lines.append("Доступные возможности: " + _catalogue_text())
    return "\n".join(lines)


def _extract_json(raw: str) -> dict:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise IntentError("parse_invalid")
    try:
        data = json.loads(text[start:end + 1])
    except (TypeError, ValueError) as exc:
        raise IntentError("parse_invalid") from exc
    if not isinstance(data, dict):
        raise IntentError("parse_invalid")
    return data


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = int(value)
    return number if number > 0 else None


@dataclass(frozen=True)
class ParsedIntent:
    capability: str = ""
    duration_seconds: int | None = None
    cadence: int | None = None
    target_mention: str = ""
    reason: str = ""
    needs_clarification: bool = False
    question: str = ""


def parse_llm_intent(raw: str) -> ParsedIntent:
    """Строгий разбор ответа модели; неизвестная capability не принимается."""
    data = _extract_json(raw)
    capability = _clean_text(data.get("capability"), 64).lower()
    if capability and capability not in MODERATION_CAPABILITIES:
        raise IntentError("unsupported_capability")
    needs = bool(data.get("needs_clarification"))
    question = _clean_text(data.get("question"), 300)
    if needs and not capability and not question:
        raise IntentError("parse_invalid")
    return ParsedIntent(
        capability=capability,
        duration_seconds=_positive_int(data.get("duration_seconds")),
        cadence=_positive_int(data.get("cadence")),
        target_mention=_clean_text(data.get("target_mention"), 128),
        reason=_clean_text(data.get("reason"), 200),
        needs_clarification=needs,
        question=question,
    )


async def parse_intent(llm, text: str, *, chat_title: str = "",
                       reply_author: Mapping | None = None,
                       buyer_is_reply_author: bool = False) -> ParsedIntent:
    """LLM-разбор свободного текста. Сбой модели — ``llm_unavailable``."""
    body = str(text or "").strip()
    if not body:
        raise IntentError("proposal_empty")
    if llm is None or not callable(getattr(llm, "generate_background", None)):
        raise IntentError("llm_unavailable")
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content":
            _context_block(chat_title=chat_title, reply_author=reply_author,
                           buyer_is_reply_author=buyer_is_reply_author)
            + "\nПросьба пользователя: " + body},
    ]
    try:
        raw = await llm.generate_background(
            messages, purpose="shop_moderation_intent",
            deadline=20.0, max_attempts=2)
    except Exception:      # noqa: BLE001 — модель недоступна = честный отказ
        logger.warning("[shop-moderation] intent LLM failed", exc_info=True)
        raise IntentError("llm_unavailable")
    return parse_llm_intent(raw)


_EDIT_SYSTEM_PROMPT = (
    "Ты редактируешь уже согласованное предложение модерации чата. Пользователь "
    "исправляет ровно одно поле. Верни СТРОГО один JSON-объект без пояснений и "
    "без markdown. Поля: capability (одна из перечисленных возможностей), "
    "duration_seconds (целое число секунд или null), cadence (целое N>=1 или "
    "null), target_mention (слова, которыми пользователь назвал участника, или "
    "null), reason (короткая причина по правилам чата или null), "
    "needs_clarification (true/false), question (один короткий вопрос, если без "
    "него исправление нельзя применить, иначе null). Сохрани остальные поля "
    "текущего предложения без изменений; меняй только названное поле и только "
    "если пользователь действительно просит это изменить. Не придумывай "
    "capability, не придумывай идентификаторы, не добавляй полей. Срок понимай "
    "буквально: «день»=86400, «час»=3600, «два часа»=7200, «неделя»=604800."
)


async def parse_edit_intent(llm, text: str, *, field: str,
                            current: Mapping[str, Any] | None = None,
                            chat_title: str = "",
                            reply_author: Mapping | None = None,
                            buyer_is_reply_author: bool = False
                            ) -> ParsedIntent:
    """LLM-разбор исправления одного поля уже показанного предложения.

    Смысл исправления понимает модель; код не сопоставляет фразы. Серверная
    сборка всё равно перепроверяет capability/срок/цель через ``build_intent``
    и ``resolve_target``. ``field`` — формальное имя поля (target/duration/
    action/proposal), а не пользовательская формулировка.
    """
    body = str(text or "").strip()
    if not body:
        raise IntentError("proposal_empty")
    if llm is None or not callable(getattr(llm, "generate_background", None)):
        raise IntentError("llm_unavailable")
    payload = json.dumps(dict(current or {}), ensure_ascii=False,
                         sort_keys=True, default=str)
    messages = [
        {"role": "system", "content": _EDIT_SYSTEM_PROMPT},
        {"role": "user", "content":
            _context_block(chat_title=chat_title, reply_author=reply_author,
                           buyer_is_reply_author=buyer_is_reply_author)
            + "\nТекущее предложение: " + payload
            + "\nИзменяемое поле: " + str(field or "")
            + "\nИсправление пользователя: " + body},
    ]
    try:
        raw = await llm.generate_background(
            messages, purpose="shop_moderation_intent",
            deadline=20.0, max_attempts=2)
    except Exception:      # noqa: BLE001 — модель недоступна = честный отказ
        logger.warning("[shop-moderation] intent edit LLM failed", exc_info=True)
        raise IntentError("llm_unavailable")
    return parse_llm_intent(raw)


# ── target resolution ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class ReplyTarget:
    """Реальный Telegram-объект reply, единственный источник identity."""

    user_id: int | None = None
    username: str = ""
    name: str = ""
    message_id: int | None = None
    is_bot: bool = False


def _mention_matches_reply(mention: str, reply: ReplyTarget) -> bool:
    token = str(mention or "").strip().lower().lstrip("@")
    if not token or token in _DEICTIC_TARGETS:
        return True
    candidates = {
        str(reply.username or "").strip().lower(),
        str(reply.name or "").strip().lower(),
        str(reply.name or "").strip().split(" ")[0].lower(),
    }
    candidates.discard("")
    if token in candidates:
        return True
    # «Лёху» → «Лёха»: сравниваем усечённые основы, не угадывая по созвучию.
    for candidate in candidates:
        if len(token) >= 3 and (candidate.startswith(token[:3])
                                or token.startswith(candidate[:3])):
            return True
    return False


def resolve_target(parsed: ParsedIntent, *, reply: ReplyTarget | None,
                   buyer_user_id: int) -> tuple[ReplyTarget, str]:
    """Вернуть цель из reply или причину уточнения.

    Идентичность никогда не выводится из текста: если покупатель не ответил
    на сообщение участника (или назвал другого человека), сервер просит reply,
    а не угадывает по имени.
    """
    capability = MODERATION_CAPABILITIES.get(parsed.capability)
    if capability is not None and capability.needs_reply_message:
        if reply is None or reply.message_id is None:
            return ReplyTarget(), "reply_required"
    if capability is not None and capability.needs_target_user:
        if reply is None or reply.user_id is None:
            return ReplyTarget(), "target_required"
        if reply.is_bot:
            return ReplyTarget(), "target_protected"
        if int(reply.user_id) == int(buyer_user_id):
            return ReplyTarget(), "target_self"
        if not _mention_matches_reply(parsed.target_mention, reply):
            return ReplyTarget(), "target_mismatch"
    if capability is not None and capability.needs_reply_message:
        if reply is None or reply.message_id is None:
            return ReplyTarget(), "reply_required"
        if reply.is_bot:
            return ReplyTarget(), "target_protected"
    return reply or ReplyTarget(), ""


def capability_duration(parsed: ParsedIntent, *, fallback_seconds: int | None,
                        max_seconds: int) -> tuple[int | None, str]:
    """Срок из текста/тарифа; обязательный срок без значения — уточнение."""
    capability = MODERATION_CAPABILITIES.get(parsed.capability)
    if capability is None or not capability.needs_duration:
        return None, ""
    value = parsed.duration_seconds or fallback_seconds
    if not value:
        return None, "duration_required"
    if value < MIN_RESTRICTION_SECONDS:
        return None, "duration_too_short"
    if value > min(MAX_RESTRICTION_SECONDS, int(max_seconds or 0) or
                   MAX_RESTRICTION_SECONDS):
        return None, "duration_too_long"
    return int(value), ""


def build_intent(parsed: ParsedIntent, *, reply: ReplyTarget | None,
                 buyer_user_id: int, fallback_seconds: int | None,
                 max_seconds: int, proposal_text: str) -> tuple[
                     IntentDraft | None, str, tuple[str, ...]]:
    """Серверная сборка намерения: (intent, reason, missing)."""
    if not parsed.capability:
        missing = ("capability",)
        return None, "capability_required", missing
    capability = MODERATION_CAPABILITIES[parsed.capability]
    missing: list[str] = []
    target, target_reason = resolve_target(
        parsed, reply=reply, buyer_user_id=buyer_user_id)
    if target_reason in ("target_required", "reply_required"):
        missing.append("target")
    elif target_reason:
        return None, target_reason, ()
    duration, duration_reason = capability_duration(
        parsed, fallback_seconds=fallback_seconds, max_seconds=max_seconds)
    if duration_reason == "duration_required":
        missing.append("duration")
    elif duration_reason:
        return None, duration_reason, ()
    cadence = 1
    if capability.allows_cadence:
        cadence = int(parsed.cadence or 1)
        if cadence < 1 or cadence > 1000:
            return None, "cadence_invalid", ()
    message_id = target.message_id if capability.needs_reply_message else None
    if capability.needs_reply_message and message_id is None:
        missing.append("target")
    if missing:
        return None, "missing_parameters", tuple(dict.fromkeys(missing))
    revision = _revision_of(parsed.capability, target.user_id, message_id,
                            duration, cadence, proposal_text)
    intent = IntentDraft(
        capability=parsed.capability,
        target_user_id=(int(target.user_id)
                        if capability.needs_target_user
                        and target.user_id is not None else None),
        target_label=(target.name or target.username or ""),
        target_username=str(target.username or ""),
        target_message_id=(int(message_id) if message_id is not None else None),
        duration_seconds=duration,
        cadence=cadence,
        reason=parsed.reason,
        proposal_text=str(proposal_text or "")[:256],
        revision=revision,
    )
    return intent, "", ()


def _revision_of(capability: str, user_id: int | None, message_id: int | None,
                 duration: int | None, cadence: int, proposal: str) -> str:
    import hashlib
    raw = "|".join([
        str(capability), str(user_id or ""), str(message_id or ""),
        str(duration or ""), str(cadence), str(proposal or "").strip(),
    ])
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


# ── человекочитаемые тексты (без имён в коде) ──────────────────────────────
def _human_duration(seconds: int | None) -> str:
    if not seconds:
        return "без срока"
    value = int(seconds)
    if value % 86400 == 0:
        return f"{value // 86400} дн."
    if value % 3600 == 0:
        return f"{value // 3600} ч"
    if value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def target_label(intent: IntentDraft) -> str:
    username = str(intent.target_username or "").strip().lstrip("@")
    if username:
        return "@" + username
    if intent.target_label:
        return str(intent.target_label)
    if intent.target_user_id is not None:
        return f"участник #{int(intent.target_user_id)}"
    if intent.target_message_id is not None:
        return f"сообщение #{int(intent.target_message_id)}"
    return "участник"


def build_question(intent: IntentDraft) -> str:
    """Вопрос опроса строится backend'ом из проверенного контракта."""
    who = target_label(intent)
    capability = intent.capability
    if capability == CAP_MUTE:
        return f"Ограничить {who} на {_human_duration(intent.duration_seconds)}?"
    if capability == CAP_KICK:
        return f"Исключить {who} из чата с возможностью вернуться?"
    if capability == CAP_BAN:
        return (f"Запретить {who} вход в чат на "
                f"{_human_duration(intent.duration_seconds)}?")
    if capability == CAP_DELETE_MESSAGE:
        return f"Удалить сообщение #{int(intent.target_message_id or 0)}?"
    if capability == CAP_DELETE_NEW:
        every = "каждое" if intent.cadence <= 1 else f"каждое {intent.cadence}-е"
        return (f"Удалять {every} новое сообщение {who} в течение "
                f"{_human_duration(intent.duration_seconds)}?")
    return "Применить предложенное действие?"


def action_text(intent: IntentDraft) -> str:
    """Человекочитаемое действие без срока и цены (единый источник)."""
    if intent.capability == CAP_MUTE:
        return "ограничить отправку сообщений"
    if intent.capability == CAP_KICK:
        return "исключить из чата с возможностью вернуться"
    if intent.capability == CAP_BAN:
        return "запретить вход в чат"
    if intent.capability == CAP_DELETE_MESSAGE:
        return "удалить сообщение"
    if intent.capability == CAP_DELETE_NEW:
        return "удалять новые сообщения"
    return "модерационное действие"


def _action_details_lines(intent: IntentDraft) -> list[str]:
    if intent.capability == CAP_MUTE:
        return ["Действие: временный запрет отправлять сообщения."]
    if intent.capability == CAP_KICK:
        return ["Действие: однократное исключение; участник сможет "
                "вернуться сам. Это не бан."]
    if intent.capability == CAP_BAN:
        return ["Действие: запрет входа на указанный срок."]
    if intent.capability == CAP_DELETE_MESSAGE:
        return ["Действие: необратимое удаление одного сообщения."]
    if intent.capability == CAP_DELETE_NEW:
        lines = ["Действие: удаление только новых подходящих сообщений "
                 "после активации; прошлая история не затрагивается."]
        every = ("каждое" if int(intent.cadence or 1) <= 1
                 else f"каждое {int(intent.cadence)}-е")
        lines.append(f"Удалять: {every} новое сообщение.")
        return lines
    return []


def build_owner_confirmation_text(intent: IntentDraft, *, price_text: str,
                                  free: bool,
                                  initiator_is_owner: bool) -> str:
    """Условия микрогруппы: решение принимает фактический владелец.

    Ни срок действия, ни цена не подменяются тарифом или длительностью
    голосования: опроса здесь нет.
    """
    lines = ["Предложение действия", *_action_details_lines(intent),
             f"Участник: {target_label(intent)}."]
    if intent.duration_seconds:
        lines.append(f"Срок: {_human_duration(intent.duration_seconds)}.")
    lines.append(f"Стоимость: {price_text}.")
    if initiator_is_owner:
        lines.append("Решение подтверждает владелец группы.")
    else:
        lines.append("Решение подтверждает владелец группы: он может "
                     "подтвердить или отклонить действие в этом чате.")
    if free:
        lines.append("Оплата не списывалась.")
    else:
        lines.append("Оплата уже авторизована; при отклонении вернётся.")
    if intent.reason:
        lines.append(f"Причина по правилам чата: {intent.reason}")
    return "\n".join(lines)


def build_personality_owner_confirmation_text(*, proposal_text: str,
                                              duration_seconds: int | None,
                                              price_text: str, free: bool,
                                              initiator_is_owner: bool) -> str:
    lines = [
        "Предложение новой личности",
        f"Личность: {str(proposal_text or '')[:1500]}",
        "Область: этот чат.",
    ]
    if duration_seconds:
        lines.append(f"Срок роли: {_human_duration(duration_seconds)}.")
    lines.append(f"Стоимость: {price_text}.")
    if initiator_is_owner:
        lines.append("Решение подтверждает владелец группы.")
    else:
        lines.append("Решение подтверждает владелец группы: он может "
                     "подтвердить или отклонить действие в этом чате.")
    lines.append("Оплата не списывалась." if free else
                 "Оплата уже авторизована; при отклонении она не "
                 "возвращается по условиям товара.")
    return "\n".join(lines)


def build_terms_text(intent: IntentDraft, *, quorum: int,
                     poll_seconds: int, price_text: str,
                     cleanup_guaranteed: bool, free: bool | None = None,
                     effective_quorum: int | None = None,
                     eligible_voters: int | None = None) -> str:
    """Полные неизменяемые условия в связанном сообщении (§7.3/§7.4)."""
    who = target_label(intent)
    lines = [f"Предложение: {build_question(intent)}"]
    lines.extend(_action_details_lines(intent))
    lines.append(f"Цена: {price_text}")
    lines.append(f"Голосование открытое (видно, кто как голосовал), "
                 f"один голос на участника, голос можно изменить.")
    effective = int(quorum if effective_quorum is None else effective_quorum)
    if eligible_voters is None:
        quorum_text = (f"Кворум: {effective} действительных голоса, решение "
                       f"— строгое большинство «За».")
    else:
        quorum_text = (f"Кворум: {effective} из "
                       f"{int(eligible_voters)} участников с правом голоса, "
                       f"решение — строгое большинство «За».")
    lines.append(f"{quorum_text} Длительность голосования: "
                 f"{_human_duration(poll_seconds)}.")
    is_free = (price_text.strip().lower() in ("бесплатно", "0 ★")
               if free is None else bool(free))
    if is_free:
        lines.append("Оплата не списывалась: возврат Stars не требуется.")
    else:
        lines.append("Отмена покупателем до финализации возвращает оплату; "
                     "проигранное голосование по модерации возвращает оплату.")
    if not cleanup_guaranteed:
        lines.append("Внимание: опрос длиннее 48 часов — Telegram может не "
                     "позволить удалить сообщение опроса; предложение всё "
                     "равно деактивируется на сервере.")
    if intent.reason:
        lines.append(f"Причина по правилам чата: {intent.reason}")
    return "\n".join(lines)


# ── validation against the live chat ───────────────────────────────────────
@dataclass(frozen=True)
class TargetFacts:
    ok: bool
    reason: str = ""
    status: str = ""
    username: str = ""
    name: str = ""
    chat_type: str = ""


async def verify_target(bot, *, chat_id: int, user_id: int | None,
                        needs_restrict: bool, needs_delete: bool,
                        buyer_user_id: int) -> TargetFacts:
    """Проверить фактический тип чата, членство цели и права бота."""
    try:
        chat = await bot.get_chat(chat_id=int(chat_id))
    except Exception:      # noqa: BLE001 — нет чата = отказ
        logger.warning("[shop-moderation] get_chat failed | chat=%s", chat_id,
                       exc_info=True)
        return TargetFacts(False, "chat_unavailable")
    chat_type = str(getattr(chat, "type", "") or "")
    if chat_type not in ("supergroup", "group"):
        return TargetFacts(False, "chat_not_group", chat_type=chat_type)
    if needs_restrict and chat_type != "supergroup":
        return TargetFacts(False, "chat_not_supergroup", chat_type=chat_type)
    bot_id = getattr(bot, "id", None)
    if bot_id is None:
        me = getattr(bot, "me", None)
        bot_id = getattr(me, "id", None)
    if bot_id is None:
        try:
            me = await bot.get_me()
            bot_id = getattr(me, "id", None)
        except Exception:      # noqa: BLE001 — неизвестный бот = отказ
            return TargetFacts(False, "bot_unavailable", chat_type=chat_type)
    try:
        rights = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(bot_id))
    except Exception:      # noqa: BLE001 — нет прав = отказ
        logger.warning("[shop-moderation] bot rights check failed | chat=%s",
                       chat_id, exc_info=True)
        return TargetFacts(False, "bot_rights_unavailable", chat_type=chat_type)
    if needs_restrict and not bool(getattr(rights, "can_restrict_members",
                                          False)):
        return TargetFacts(False, "bot_cannot_restrict", chat_type=chat_type)
    if needs_delete and not bool(getattr(rights, "can_delete_messages", False)):
        return TargetFacts(False, "bot_cannot_delete", chat_type=chat_type)
    if user_id is None:
        return TargetFacts(True, chat_type=chat_type)
    try:
        member = await bot.get_chat_member(chat_id=int(chat_id),
                                           user_id=int(user_id))
    except Exception:      # noqa: BLE001 — цель не проверена = отказ
        logger.warning("[shop-moderation] target member check failed | "
                       "chat=%s", chat_id, exc_info=True)
        return TargetFacts(False, "target_unavailable", chat_type=chat_type)
    status = str(getattr(getattr(member, "status", ""), "value",
                         getattr(member, "status", "")) or "")
    user = getattr(member, "user", None)
    username = str(getattr(user, "username", "") or "")
    name = " ".join(filter(None, [
        str(getattr(user, "first_name", "") or ""),
        str(getattr(user, "last_name", "") or "")])).strip()
    if status in ("creator", "administrator"):
        return TargetFacts(False, "target_protected", status=status,
                           username=username, name=name, chat_type=chat_type)
    if status == "restricted":
        if not bool(getattr(member, "is_member", False)):
            return TargetFacts(False, "target_not_member", status=status,
                               username=username, name=name,
                               chat_type=chat_type)
    elif status not in ("member",):
        return TargetFacts(False, "target_not_member", status=status,
                           username=username, name=name, chat_type=chat_type)
    if int(user_id) == int(buyer_user_id):
        return TargetFacts(False, "target_self", status=status,
                           username=username, name=name, chat_type=chat_type)
    return TargetFacts(True, status=status, username=username, name=name,
                       chat_type=chat_type)


def _status_value(member: Any) -> str:
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status) or "")


async def _bot_user_id(bot) -> int | None:
    value = getattr(bot, "id", None)
    if value is None:
        me = getattr(bot, "me", None)
        value = getattr(me, "id", None)
    if value is None:
        get_me = getattr(bot, "get_me", None)
        if callable(get_me):
            try:
                me = await get_me()
                value = getattr(me, "id", None)
            except Exception:      # noqa: BLE001 — неизвестный бот = None
                value = None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


async def _participant_count(bot, chat_id: int) -> int | None:
    getter = getattr(bot, "get_chat_member_count", None)
    if not callable(getter):
        return None
    try:
        value = await getter(chat_id=int(chat_id))
        number = int(value)
    except Exception:      # noqa: BLE001 — нет данных = None (не угадываем)
        logger.warning("[shop-moderation] member count unavailable | chat=%s",
                       chat_id, exc_info=True)
        return None
    return number if number >= 0 else None


async def count_eligible_voters(bot, *, chat_id: int) -> int | None:
    """Фактическое число избирателей: участники без этого бота.

    ``None`` — Telegram не дал достоверного числа; вызывающий код обязан
    сохранить настроенный кворум, а не понижать его произвольно.
    """
    total = await _participant_count(bot, chat_id=int(chat_id))
    if total is None:
        return None
    bot_id = await _bot_user_id(bot)
    if bot_id is None:
        # Бот не идентифицирован: не вычитаем «на глаз», оставляем верхнюю
        # оценку — она не ослабляет кворум.
        return total
    return max(0, int(total) - 1)


async def fetch_chat_owner(bot, *, chat_id: int) -> tuple[int | None, str]:
    """Фактический владелец группы из Telegram (status=creator)."""
    getter = getattr(bot, "get_chat_administrators", None)
    if not callable(getter):
        return None, ""
    try:
        members = await getter(chat_id=int(chat_id))
    except Exception:      # noqa: BLE001 — права/транспорт недоступны
        logger.warning("[shop-moderation] chat administrators unavailable | "
                       "chat=%s", chat_id, exc_info=True)
        return None, ""
    for member in members or ():
        if _status_value(member) != "creator":
            continue
        user = getattr(member, "user", None)
        try:
            user_id = int(getattr(user, "id", 0) or 0)
        except (TypeError, ValueError):
            user_id = 0
        if user_id:
            return user_id, str(getattr(user, "username", "") or "")
    return None, ""


@dataclass(frozen=True)
class ChatDecisionFacts:
    """Фактические данные для выбора способа решения.

    ``participant_count`` включает этого бота; ``eligible_voters`` — уже без
    него. Любое поле может быть ``None``: отсутствие данных не является
    разрешением и не понижает кворум само по себе.
    """

    participant_count: int | None = None
    eligible_voters: int | None = None
    owner_user_id: int | None = None
    owner_username: str = ""
    initiator_user_id: int | None = None

    @property
    def initiator_is_owner(self) -> bool:
        return (self.owner_user_id is not None
                and self.initiator_user_id is not None
                and int(self.owner_user_id) == int(self.initiator_user_id))

    @property
    def microgroup(self) -> bool:
        return votes.is_microgroup(self.participant_count)

    @property
    def owner_known(self) -> bool:
        return self.owner_user_id is not None


async def inspect_chat_decision(bot, *, chat_id: int,
                                initiator_user_id: int | None = None
                                ) -> ChatDecisionFacts:
    """Собрать фактическое число участников и владельца группы.

    Это чтение, а не решение: способ принятия выбирает lifecycle по
    настройкам. Ошибки Telegram не превращаются в «маленькая группа».
    """
    total = await _participant_count(bot, chat_id=int(chat_id))
    bot_id = await _bot_user_id(bot)
    eligible = (None if total is None
                else max(0, int(total) - 1) if bot_id is not None else total)
    owner_id, owner_username = await fetch_chat_owner(bot,
                                                      chat_id=int(chat_id))
    return ChatDecisionFacts(
        participant_count=total, eligible_voters=eligible,
        owner_user_id=owner_id, owner_username=owner_username,
        initiator_user_id=(int(initiator_user_id)
                           if initiator_user_id is not None else None))


def capability_needs(capability: str) -> tuple[bool, bool]:
    """(нужен restrict, нужно delete) для проверки прав бота."""
    if capability in (CAP_MUTE, CAP_KICK, CAP_BAN):
        return True, False
    if capability in (CAP_DELETE_MESSAGE, CAP_DELETE_NEW):
        return False, True
    return False, False


# ── execution of one approved capability ───────────────────────────────────
@dataclass(frozen=True)
class ExecutionOutcome:
    ok: bool
    ref: str = ""
    reason: str = ""
    rule_id: str = ""


def _mute_permissions():
    """Только отправка сообщений запрещена; остальные права не трогаются."""
    from aiogram import types
    return types.ChatPermissions(
        can_send_messages=False,
        can_send_audios=False,
        can_send_documents=False,
        can_send_photos=False,
        can_send_videos=False,
        can_send_video_notes=False,
        can_send_voice_notes=False,
        can_send_polls=False,
        can_send_other_messages=False,
        can_add_web_page_previews=False,
        can_change_info=False,
        can_invite_users=False,
        can_pin_messages=False,
    )


async def execute_capability(bot, *, chat_id: int, intent: Mapping[str, Any],
                             until_ts: int | None) -> ExecutionOutcome:
    """Выполнить ровно утверждённую возможность узким Telegram-вызовом.

    Не расширяет согласованный эффект: мут не становится баном, кик не
    становится ban+revoke, удаление — только конкретный подтверждённый id.
    """
    capability = str(intent.get("capability") or "")
    user_id = intent.get("target_user_id")
    message_id = intent.get("message_id")
    try:
        if capability == CAP_MUTE:
            if not isinstance(user_id, int) or until_ts is None:
                return ExecutionOutcome(False, reason="intent_invalid")
            await bot.restrict_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                permissions=_mute_permissions(), until_date=int(until_ts),
                use_independent_chat_permissions=True)
            return ExecutionOutcome(
                True, ref=f"mute:{int(user_id)}:{int(until_ts)}")
        if capability == CAP_KICK:
            if not isinstance(user_id, int):
                return ExecutionOutcome(False, reason="intent_invalid")
            # Одноразовое исключение: ban + немедленный unban. Без revoke и
            # без удаления истории — это не бан.
            await bot.ban_chat_member(chat_id=int(chat_id),
                                      user_id=int(user_id),
                                      revoke_messages=False)
            await bot.unban_chat_member(chat_id=int(chat_id),
                                        user_id=int(user_id),
                                        only_if_banned=True)
            return ExecutionOutcome(True, ref=f"kick:{int(user_id)}")
        if capability == CAP_BAN:
            if not isinstance(user_id, int):
                return ExecutionOutcome(False, reason="intent_invalid")
            await bot.ban_chat_member(
                chat_id=int(chat_id), user_id=int(user_id),
                revoke_messages=False,
                **({"until_date": int(until_ts)} if until_ts else {}))
            return ExecutionOutcome(
                True, ref=f"ban:{int(user_id)}:{int(until_ts or 0)}")
        if capability == CAP_DELETE_MESSAGE:
            if not isinstance(message_id, int):
                return ExecutionOutcome(False, reason="intent_invalid")
            await bot.delete_message(chat_id=int(chat_id),
                                     message_id=int(message_id))
            return ExecutionOutcome(True, ref=f"delete:{int(message_id)}")
        if capability == CAP_DELETE_NEW:
            if not isinstance(user_id, int):
                return ExecutionOutcome(False, reason="intent_invalid")
            return ExecutionOutcome(True, ref=f"rule:{int(user_id)}")
    except Exception as exc:      # noqa: BLE001 — честный исход, без текста
        logger.warning("[shop-moderation] capability failed | capability=%s | "
                       "chat=%s | error=%s", capability, chat_id,
                       exc.__class__.__name__)
        return ExecutionOutcome(False, reason="telegram_failed")
    return ExecutionOutcome(False, reason="unsupported_capability")


def validate_frozen_intent(intent: Mapping[str, Any]) -> IntentDraft:
    """Проверить уже замороженный typed intent (replay/чужой payload)."""
    if not isinstance(intent, Mapping):
        raise IntentError("intent_invalid")
    capability = str(intent.get("capability") or "").strip().lower()
    if capability not in MODERATION_CAPABILITIES:
        raise IntentError("unsupported_capability")
    spec = MODERATION_CAPABILITIES[capability]

    def _opt_int(key: str) -> int | None:
        raw = intent.get(key)
        if raw is None or isinstance(raw, bool):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise IntentError("intent_invalid")

    user_id = _opt_int("target_user_id")
    message_id = _opt_int("message_id")
    duration = _opt_int("duration_seconds")
    cadence = _opt_int("cadence") or 1
    if spec.needs_target_user and user_id is None:
        raise IntentError("target_required")
    if spec.needs_reply_message and message_id is None:
        raise IntentError("reply_required")
    if spec.needs_duration and (duration is None
                                or duration < MIN_RESTRICTION_SECONDS):
        raise IntentError("duration_required")
    if duration is not None and duration > MAX_RESTRICTION_SECONDS:
        raise IntentError("duration_too_long")
    if spec.allows_cadence and not (1 <= cadence <= 1000):
        raise IntentError("cadence_invalid")
    return IntentDraft(
        capability=capability, target_user_id=user_id,
        target_label=str(intent.get("target_label") or ""),
        target_username=str(intent.get("target_username") or ""),
        target_message_id=message_id, duration_seconds=duration,
        cadence=cadence, reason=str(intent.get("reason") or ""),
        proposal_text=str(intent.get("proposal") or ""),
        revision=str(intent.get("proposal_revision") or ""),
    )


__all__ = [
    "CAP_BAN", "CAP_DELETE_MESSAGE", "CAP_DELETE_NEW", "CAP_KICK", "CAP_MUTE",
    "ChatDecisionFacts", "ExecutionOutcome", "IntentDraft", "IntentError",
    "MODERATION_CAPABILITIES", "ModerationCapability", "ParsedIntent",
    "ReplyTarget", "TargetFacts", "action_text", "build_intent",
    "build_owner_confirmation_text", "build_personality_owner_confirmation_text",
    "build_question", "build_terms_text", "capability_needs",
    "capability_duration", "count_eligible_voters", "execute_capability",
    "fetch_chat_owner", "inspect_chat_decision", "parse_edit_intent",
    "parse_intent", "parse_llm_intent", "resolve_target", "target_label",
    "validate_frozen_intent", "verify_target",
]
