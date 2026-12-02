"""SHOP-NATURAL-PURCHASE-01 — семантическое начало покупки в обычном диалоге.

Пользователь просит обычными словами («стань злым на час», «весь день
отвечай Лёхе на латинском», «заткни Лёху на день», «купи ещё генераций»).
Этот модуль ТОЛЬКО распознаёт, к какому уже утверждённому товару относится
просьба, и извлекает свободные параметры (описание, срок).

Границы (важно):
  * здесь нет цен, счёта, grant'ов, заказов и исполнения — всё это остаётся
    в существующих ``ShopPaymentService`` / ``shop_moderation_intake`` /
    ``shop_panel``; новая платёжная ветка не создаётся;
  * распознавание не является разрешением: предложение checkout'а
    показывается до покупки, а чувствительное действие выполняется только
    после подтверждения и штатной авторизации;
  * обычные вопросы, объяснения, разовый поиск/анализ/перевод, обычная
    генерация изображения и любое использование инструментов без
    длительного управления — НЕ покупка;
  * никаких захардкоженных примеров-фраз и словарей триггеров: только
    семантическое решение модели в закрытой схеме.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Mapping

logger = logging.getLogger(__name__)

PRODUCT_PERSONALITY = "personality"
PRODUCT_TASK = "task"
PRODUCT_MODERATION = "moderation"
PRODUCT_IMAGE_GENERATION = "image_generation"

#: Товары, которые контракт разрешает начать из обычного диалога. Остальные
#: (персональное решение конфы, аватар) остаются в явной панели магазина:
#: коллективное голосование и глобальный профиль не должны запускаться
#: случайной репликой.
NATURAL_PRODUCTS = frozenset({
    PRODUCT_PERSONALITY,
    PRODUCT_TASK,
    PRODUCT_MODERATION,
    PRODUCT_IMAGE_GENERATION,
})

CONFIDENCE_HIGH = "high"
_ENV_FLAG = "SHOP_NATURAL_PURCHASE_ENABLED"

_SYSTEM_PROMPT = (
    "Ты — классификатор намерения покупки в переписке с Telegram-ботом. "
    "Верни СТРОГО один JSON-объект без markdown и пояснений. Поля: "
    "purchase (true/false — просит ли пользователь управляемую/платную "
    "возможность бота), product (одно из: personality, task, moderation, "
    "image_generation, либо null), description (строка — суть просьбы "
    "словами пользователя), duration_seconds (целое число секунд или null), "
    "explicit (true/false — просьба явно адресована боту/исполнению, а не "
    "рассуждение), confidence (high/medium/low), reason (короткая причина "
    "для диагностики). "
    "purchase=true ТОЛЬКО если пользователь просит: временно изменить "
    "характер или поведение бота; дать продолжительное, отложенное или "
    "периодическое поручение; предложить административное действие против "
    "участника; явно купить/пополнить пакет генераций изображений. "
    "purchase=false для обычных вопросов, объяснений, поиска, анализа, "
    "перевода, разовой генерации изображения в рамках обычного запроса, "
    "флирта, шуток, обсуждения возможностей и любого использования "
    "инструментов без длительного управления поведением. "
    "Не выдумывай параметры: если срок не назван — duration_seconds=null. "
    "description для personality — только желаемый характер без слов "
    "«сделай/стань» и без срока; для task — полная формулировка поручения "
    "с адресатом и сроком; для moderation — что именно сделать с "
    "участником; для image_generation — пустая строка. "
    "explicit=true только когда это просьба к боту, а не вопрос о том, "
    "умеет ли он такое. confidence=high только при однозначном намерении."
)


@dataclass(frozen=True)
class DetectedPurchase:
    """Распознанное намерение без цены/заказа/авторизации."""

    product_key: str
    description: str = ""
    duration_seconds: int | None = None
    confidence: str = ""
    explicit: bool = False
    reason: str = ""

    @property
    def is_moderation(self) -> bool:
        return self.product_key == PRODUCT_MODERATION

    @property
    def is_image_pack(self) -> bool:
        return self.product_key == PRODUCT_IMAGE_GENERATION


def enabled() -> bool:
    """Аварийный выключатель распознавания; заводское состояние — включено.

    Это не пользовательский флаг и не способ «спрятать» готовую функцию:
    значение по умолчанию ``1``; выключение допустимо только как явная
    эксплуатационная мера при инциденте.
    """
    raw = str(os.environ.get(_ENV_FLAG, "1") or "").strip().lower()
    return raw not in ("0", "false", "off", "no")


def _clean(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _extract_json(raw: Any) -> dict | None:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def parse_detection(raw: Any) -> DetectedPurchase | None:
    """Строгий разбор ответа модели; сомнительное намерение отбрасывается.

    Покупка принимается только при одновременном ``purchase=true``,
    ``explicit=true`` и ``confidence=high``. Это защита от превращения
    обычного разговора в платное предложение.
    """
    data = _extract_json(raw)
    if data is None:
        return None
    if data.get("purchase") is not True:
        return None
    if data.get("explicit") is not True:
        return None
    confidence = _clean(data.get("confidence"), 16).lower()
    if confidence != CONFIDENCE_HIGH:
        return None
    product = _clean(data.get("product"), 32).lower()
    if product not in NATURAL_PRODUCTS:
        return None
    description = _clean(data.get("description"), 4000)
    # Для personality/task описание — обязательный смысловой параметр. Если
    # модель его не извлекла, предложение всё равно возвращается: UI задаст
    # один уточняющий вопрос, а не выдумает характер/поручение.
    if product in (PRODUCT_PERSONALITY, PRODUCT_TASK) and not description:
        description = ""
    return DetectedPurchase(
        product_key=product,
        description=description,
        duration_seconds=_positive_int(data.get("duration_seconds")),
        confidence=confidence,
        explicit=True,
        reason=_clean(data.get("reason"), 200),
    )


def _context_block(*, chat_is_group: bool, has_reply: bool,
                   reply_author: Mapping | None) -> str:
    lines = [f"Тип чата: {'групповой' if chat_is_group else 'личный'}."]
    if has_reply and reply_author:
        name = str(reply_author.get("name") or "").strip()
        username = str(reply_author.get("username") or "").strip()
        lines.append(
            "Пользователь ответил на сообщение участника: "
            f"имя={name or '—'}, username="
            f"{('@' + username) if username else '—'}.")
    else:
        lines.append("Пользователь не отвечал на сообщение участника.")
    return "\n".join(lines)


async def detect_purchase(llm, text: str, *, chat_is_group: bool,
                          has_reply: bool = False,
                          reply_author: Mapping | None = None
                          ) -> DetectedPurchase | None:
    """Один семантический вызов; любая ошибка = «не покупка» (fail-open)."""
    body = str(text or "").strip()
    if not body or not enabled():
        return None
    if llm is None or not callable(getattr(llm, "generate_background", None)):
        return None
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content":
            _context_block(chat_is_group=chat_is_group, has_reply=has_reply,
                           reply_author=reply_author)
            + "\nСообщение пользователя: " + body},
    ]
    try:
        raw = await llm.generate_background(
            messages, purpose="shop_natural_purchase", deadline=8.0,
            max_attempts=1)
    except Exception:      # noqa: BLE001 — распознавание не рвёт диалог
        logger.info("[shop-natural] intent LLM unavailable", exc_info=True)
        return None
    detected = parse_detection(raw)
    if detected is not None:
        logger.info("[shop-natural] intent detected | product=%s | reason=%s",
                    detected.product_key, detected.reason)
    return detected


__all__ = [
    "CONFIDENCE_HIGH",
    "DetectedPurchase",
    "NATURAL_PRODUCTS",
    "PRODUCT_IMAGE_GENERATION",
    "PRODUCT_MODERATION",
    "PRODUCT_PERSONALITY",
    "PRODUCT_TASK",
    "detect_purchase",
    "enabled",
    "parse_detection",
]
