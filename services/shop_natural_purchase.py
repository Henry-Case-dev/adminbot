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

# ── LP-REQUEST-KIND-01 (owner: free ordinary work ≠ paid managed service) ──
# The model, not code, decides what kind of request this is.  The category is a
# closed enum the model emits in the same structured detection object as the
# product; code only validates it and routes.  There is deliberately no phrase
# table/keyword list: a new wording is a new model decision, never a code edit.
REQUEST_KIND_ORDINARY_TASK = "ordinary_task"
REQUEST_KIND_DEFERRED_SELF = "deferred_self"
REQUEST_KIND_MANAGED_SERVICE = "managed_service"
REQUEST_KINDS = frozenset({
    REQUEST_KIND_ORDINARY_TASK,
    REQUEST_KIND_DEFERRED_SELF,
    REQUEST_KIND_MANAGED_SERVICE,
})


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
    "request_kind (одно из: ordinary_task, deferred_self, managed_service), "
    "purchase (true/false — просит ли пользователь платную управляемую "
    "возможность бота), product (одно из: personality, task, moderation, "
    "image_generation, либо null), description (строка — суть просьбы "
    "словами пользователя), duration_seconds (целое число секунд или null), "
    "explicit (true/false — просьба явно адресована боту/исполнению, а не "
    "рассуждение), confidence (high/medium/low), reason (короткая причина "
    "для диагностики). "
    "request_kind — главное решение о категории запроса. "
    "ordinary_task — обычное поручение, вопрос или разовая просьба, которую "
    "бот выполняет сразу в разговоре своими инструментами; бесплатно, без "
    "покупки. "
    "deferred_self — обычное разовое напоминание или отложенное разовое "
    "действие, которое бот выполняет сам в рамках обычного общения; "
    "бесплатно, без покупки. "
    "managed_service — платная управляемая услуга магазина: длительное или "
    "периодическое управление поведением бота, временная смена характера, "
    "модерация участника, покупка пакета генераций изображений. "
    "purchase=true ТОЛЬКО при request_kind=managed_service и только если "
    "пользователь действительно просит такую управляемую услугу. "
    "purchase=false для ordinary_task и deferred_self, а также для обычных "
    "вопросов, объяснений, поиска, анализа, перевода, разовой генерации "
    "изображения в рамках обычного запроса, флирта, шуток, обсуждения "
    "возможностей и любого использования инструментов без длительного "
    "управления поведением. "
    "product называй только для managed_service; для ordinary_task и "
    "deferred_self product=null. "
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
    #: Closed category chosen by the model (``managed_service`` only may buy).
    request_kind: str = ""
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

    Категория ``request_kind`` — решение модели, но не разрешение: покупка
    принимается только при одновременном ``request_kind=managed_service``,
    ``purchase=true``, ``explicit=true`` и ``confidence=high``. Обычное
    поручение/напоминание (``ordinary_task``/``deferred_self``), отсутствующая
    или неизвестная категория — не покупка (fail-closed, без оплаты).
    """
    data = _extract_json(raw)
    if data is None:
        return None
    kind = _clean(data.get("request_kind"), 32).lower()
    if kind not in REQUEST_KINDS:
        # Missing/unknown category is never treated as paid: no accidental
        # charge for a free request, and an unknown protocol fails closed.
        return None
    if kind != REQUEST_KIND_MANAGED_SERVICE:
        # Ordinary work and self-handled deferred reminders are free; the shop
        # must not turn them into a paid order even if a stale product leaks.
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
        request_kind=kind,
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
        logger.info(
            "[shop-natural] intent detected | kind=%s | product=%s | reason=%s",
            detected.request_kind, detected.product_key, detected.reason)
    return detected


__all__ = [
    "CONFIDENCE_HIGH",
    "DetectedPurchase",
    "NATURAL_PRODUCTS",
    "PRODUCT_IMAGE_GENERATION",
    "PRODUCT_MODERATION",
    "PRODUCT_PERSONALITY",
    "PRODUCT_TASK",
    "REQUEST_KINDS",
    "REQUEST_KIND_DEFERRED_SELF",
    "REQUEST_KIND_MANAGED_SERVICE",
    "REQUEST_KIND_ORDINARY_TASK",
    "detect_purchase",
    "enabled",
    "parse_detection",
]
