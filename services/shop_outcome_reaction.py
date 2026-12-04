"""LP-SHOP-REACTION-01 — separate prompt contour for shop outcome reactions.

The shop already reports every order outcome from server state:
``services.shop_orders.order_outcome_text`` (support/status) and
``services.shop_panel.status_text``/``purchase_view`` (Telegram surface).  Those
deterministic texts stay the factual source of truth; this module only adds an
optional *personality* line next to an outcome event.

Why a dedicated block
---------------------
The generic Direct prompt is designed for a user turn (L1 plan, tools, context
window).  A shop outcome is a server event, not a user request, so feeding it
through the generic Direct personality prompt would both duplicate a semantic
contour and let the model reinterpret facts.  The contract here is:

* one registered prompt block (``shop.outcome.reaction``) is the *task*;
* Core / Expression / Style Policy arrive through the existing composer
  (``prompt_composer.compose_speech_system``), exactly like other public
  writers;
* the model receives one JSON object with structured server facts only — no
  user phrase, no order id, no links;
* the reply is accepted only if it introduces no number/amount/link that is
  absent from the trusted facts; otherwise nothing is sent and the existing
  deterministic report remains.

Fail-open: any LLM/composer/transport problem returns ``sent=False`` and never
produces a substituted template.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from services import shop_catalog
from services.shop_orders import Order, OrderStatus

logger = logging.getLogger(__name__)

OUTCOME_PURCHASED = "purchased"
OUTCOME_STARTED = "started"
OUTCOME_COMPLETED = "completed"
OUTCOME_REFUND_ATTENTION = "refund_attention"
OUTCOME_KINDS = frozenset({
    OUTCOME_PURCHASED,
    OUTCOME_STARTED,
    OUTCOME_COMPLETED,
    OUTCOME_REFUND_ATTENTION,
})

SYSTEM_PROMPT = """Ты — живой характер бота. Тебе дан структурированный исход \
заказа магазина. Ответь одной короткой естественной репликой в текущем \
характере, как продолжение разговора.

Опирайся ТОЛЬКО на поля JSON: вид исхода, товар, статус, сумму/цену и срок, \
если они переданы. Не добавляй факты, числа, даты, ссылки, имена, сроки или \
обещания, которых нет в JSON. Не повторяй JSON и не называй служебные поля.

Для kind="refund_attention" говори только то, что статус требует проверки или \
внимания. Не утверждай, что возврат уже выполнен, и не обещай возврат, срок \
или сумму.

Верни ровно один JSON-объект: {"reply": "<одна реплика без markdown>"}.
"""

_TRUSTED_NUMBER_RE = re.compile(r"\d+")

#: Formal currency markers of the shop contract.  This is a closed set of
#: commercial tokens (Stars/XTR), not a semantic detector: it only tells the
#: validator which digit is used in the money role.  A word numeral in that
#: role is normalised by the formal cardinal parser below.
_MONEY_MARKER_RE = re.compile(
    r"★|(?<![а-яёa-z])(?:"
    r"зв[её]зд(?:а|ы|е|у|ой|ою|ам|ами|ах)?"
    r"|xtr|₽"
    r"|рубл(?:ь|я|ей|ю|ем|е|ах|ами|и)?"
    r")(?![а-яёa-z])",
    re.IGNORECASE)

#: Russian cardinal numerals (nominative/accusative forms used with "звёзд").
#: This is formal grammar, not a meaning dictionary: it lets the guard compare
#: a word-form number with the same trusted numeric roles as digits.
_NUMERAL_UNITS = {
    "ноль": 0, "нуль": 0, "один": 1, "одна": 1, "одно": 1, "два": 2,
    "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
    "восемь": 8, "девять": 9,
}
_NUMERAL_TEENS = {
    "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13,
    "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
    "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
}
_NUMERAL_TENS = {
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
}
_NUMERAL_HUNDREDS = {
    "сто": 100, "двести": 200, "триста": 300, "четыреста": 400,
    "пятьсот": 500, "шестьсот": 600, "семьсот": 700, "восемьсот": 800,
    "девятьсот": 900,
}
_NUMERAL_SCALES = {
    "тысяча": 1000, "тысячи": 1000, "тысяч": 1000,
    "миллион": 10 ** 6, "миллиона": 10 ** 6, "миллионов": 10 ** 6,
    "миллиард": 10 ** 9, "миллиарда": 10 ** 9, "миллиардов": 10 ** 9,
}
_WORD_RE = re.compile(r"[а-яё]+", re.IGNORECASE)


class ChatComposerPort(Protocol):
    async def __call__(self, **kwargs) -> tuple[str, Any]: ...


class BackgroundLLMPort(Protocol):
    async def generate_background(self, messages: list[dict[str, str]], *,
                                  purpose: str, deadline: float,
                                  max_attempts: int) -> str: ...


@dataclass(frozen=True)
class OutcomeFacts:
    """Structured server view handed to the model (never a user phrase)."""

    kind: str
    product_key: str
    product_title: str
    status: str
    amount_label: str = ""
    duration_label: str = ""

    def as_payload(self) -> dict:
        payload: dict[str, Any] = {
            "kind": self.kind,
            "product": {
                "id": self.product_key,
                "title": self.product_title,
            },
            "status": self.status,
        }
        if self.amount_label:
            payload["amount_label"] = self.amount_label
        if self.duration_label:
            payload["duration_label"] = self.duration_label
        return payload

    def context_texts(self) -> tuple[str, ...]:
        """Non-money trusted labels (status may contain dates/duration)."""
        return (self.product_title, self.status, self.duration_label)

    def amount_numbers(self) -> frozenset[str]:
        """Digits of the trusted money label only (empty for no amount)."""
        return frozenset(_TRUSTED_NUMBER_RE.findall(self.amount_label))

    def context_numbers(self) -> frozenset[str]:
        return frozenset(_TRUSTED_NUMBER_RE.findall(
            " ".join(self.context_texts())))


@dataclass(frozen=True)
class OutcomeReaction:
    text: str = ""
    reason: str = ""
    sent: bool = False
    facts: OutcomeFacts | None = None


def _product_title(order: Order) -> str:
    spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
    if spec is not None:
        return spec.title
    value = getattr(order.product_key, "value", order.product_key)
    return str(value or "")


def _duration_label(order: Order) -> str:
    quote = order.quote
    if quote is None or not int(quote.duration_seconds or 0):
        return ""
    label = str(getattr(quote, "tier_label", "") or "").strip()
    if label:
        return label
    seconds = int(quote.duration_seconds)
    if seconds % 3600 == 0:
        return f"{seconds // 3600} ч"
    return f"{max(1, seconds // 60)} мин"


def _amount_label(order: Order) -> str:
    """Trusted amount only for a confirmed purchase event.

    An invoice awaiting payment is not a purchase; a refund-attention case has
    no settled amount to promise.  Both therefore expose no amount at all.
    """
    if order.payment is not None:
        return f"{int(order.payment.amount_xtr)} ★"
    if order.is_free_authorization:
        return "Бесплатно"
    return ""


def _status_text(order: Order, kind: str = "") -> str:
    from services import shop_panel

    # A delivered TASK is settled only after its directive is no longer live
    # and every planned run has completed (shop_execution.settle_directive).
    # The quote term is a purchase window, not evidence of a running task, so
    # the panel's "Действует до …" must not contradict kind="completed".
    if (kind == OUTCOME_COMPLETED
            and order.status is OrderStatus.DELIVERED
            and order.product_key is shop_catalog.ProductKey.TASK):
        return "Выполнено"
    return shop_panel.status_text(order)


def facts_for_order(order: Order, kind: str) -> OutcomeFacts:
    """Project one order into the closed structured outcome contract."""
    if kind not in OUTCOME_KINDS:
        raise ValueError(f"unknown shop outcome kind: {kind!r}")
    amount = _amount_label(order) if kind == OUTCOME_PURCHASED else ""
    return OutcomeFacts(
        kind=kind,
        product_key=str(getattr(order.product_key, "value",
                                order.product_key) or ""),
        product_title=_product_title(order),
        status=_status_text(order, kind),
        amount_label=amount,
        duration_label=_duration_label(order),
    )


def purchase_confirmed(order: Order) -> bool:
    """True only after a real payment fact or a free authorization.

    An invoice awaiting payment is a checkout, not a confirmed purchase, so the
    handler must not emit a "purchased" reaction before the payment event.
    """
    if order.status in (OrderStatus.DRAFT, OrderStatus.QUOTED,
                        OrderStatus.AWAITING_PAYMENT):
        return False
    return order.payment is not None or order.is_free_authorization


def parse_reply(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if text.startswith("```"):
        # Formal fence removal only; the payload itself stays strict JSON.
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].lstrip()
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return ""
    if not isinstance(data, Mapping):
        return ""
    reply = data.get("reply")
    return reply.strip() if isinstance(reply, str) else ""


def _parse_numeral_run(tokens: list[re.Match], start: int):
    """Parse a maximal Russian-cardinal run starting at ``tokens[start]``.

    Returns ``(value, next_index)`` or ``(None, start)``.  Supports units,
    teens, tens, hundreds and thousand/million/billion scales in the nominative
    forms used for amounts/durations.
    """
    total = 0
    current = 0
    index = start
    consumed = 0
    while index < len(tokens):
        word = tokens[index].group(0).lower()
        if word in _NUMERAL_UNITS:
            current += _NUMERAL_UNITS[word]
        elif word in _NUMERAL_TEENS:
            current += _NUMERAL_TEENS[word]
        elif word in _NUMERAL_TENS:
            current += _NUMERAL_TENS[word]
        elif word in _NUMERAL_HUNDREDS:
            current += _NUMERAL_HUNDREDS[word]
        elif word in _NUMERAL_SCALES:
            total += (current or 1) * _NUMERAL_SCALES[word]
            current = 0
        else:
            break
        consumed += 1
        index += 1
    if not consumed:
        return None, start
    return total + current, index


def normalize_numeral_words(text: str) -> str:
    """Replace word-form Russian cardinals with their digit value.

    Formal grammar only; this is the same numeric role check as digits.  It
    prevents a word-form amount from bypassing the money guard without adding
    any semantic phrase matching.
    """
    tokens = list(_WORD_RE.finditer(text))
    if not tokens:
        return text
    out: list[str] = []
    last = 0
    index = 0
    while index < len(tokens):
        value, next_index = _parse_numeral_run(tokens, index)
        if value is None:
            index += 1
            continue
        first = tokens[index]
        final = tokens[next_index - 1]
        out.append(text[last:first.start()])
        out.append(str(value))
        last = final.end()
        index = next_index
    out.append(text[last:])
    return "".join(out)


_ADJACENT_GAP_RE = re.compile(r"^[\s]*(?:[а-яё]+\s*){0,1}$", re.IGNORECASE)

#: Formal time units/abbreviations (date/schedule arithmetic, not semantics).
_TIME_UNIT_RE = re.compile(
    r"^\s*(?:ч|час|часа|часов|мин|минута|минуты|минут|"
    r"день|дня|дней|сутки|суток|неделя|недели|недель|"
    r"месяц|месяца|месяцев|год|года|лет)(?![а-яёa-z])",
    re.IGNORECASE)


def _money_adjacent_numbers(text: str) -> tuple[set[tuple[int, int]], str]:
    """Return validated money-number spans and a rejection reason.

    A number is in the money role only when it is genuinely adjacent to a
    currency marker (spaces or one currency word between, not an arbitrary
    clause).  Numbers elsewhere are context (duration/status) and are checked
    separately, so "действует 24 часа" stays valid while "Списано 24 ★" for a
    200 ★ purchase is rejected.
    """
    spans: set[tuple[int, int]] = set()
    markers = list(_MONEY_MARKER_RE.finditer(text))
    if not markers:
        return spans, ""
    for marker in markers:
        before = list(_TRUSTED_NUMBER_RE.finditer(text[:marker.start()]))
        after = _TRUSTED_NUMBER_RE.search(text[marker.end():])
        chosen = None
        chosen_start = chosen_end = 0
        if before:
            candidate = before[-1]
            gap = text[candidate.end():marker.start()]
            if _ADJACENT_GAP_RE.match(gap):
                chosen = candidate
                chosen_start, chosen_end = candidate.start(), candidate.end()
        if chosen is None and after is not None:
            candidate = after
            gap = text[marker.end():marker.end() + candidate.start()]
            if _ADJACENT_GAP_RE.match(gap):
                chosen = candidate
                chosen_start = marker.end() + candidate.start()
                chosen_end = marker.end() + candidate.end()
        if chosen is None:
            # A bare currency symbol is not a numeric claim; digits elsewhere
            # still go through the context/amount check below.
            continue
        spans.add((chosen_start, chosen_end))
    return spans, ""


def validate_reply(reply: str, facts: OutcomeFacts) -> str:
    """Empty string = accepted; otherwise a typed rejection reason.

    This is deterministic validation of structured output, not semantic
    recognition.  Word-form cardinals are normalised by formal grammar, then
    checked by role:

    * a number next to a currency marker (``★``/Stars/XTR/rouble) must equal
      the trusted ``amount_label``; duration/status digits can never stand in
      for the amount;
    * all other digits must exist in trusted context/amount labels (so
      "действует 24 часа" is allowed);
    * links are rejected.
    """
    text = str(reply or "").strip()
    if not text:
        return "empty_reply"
    if "\n" in text or "\r" in text:
        return "multiline_reply"
    lowered = text.lower()
    if "http://" in lowered or "https://" in lowered or "t.me/" in lowered:
        return "untrusted_link"
    text = normalize_numeral_words(text)
    amount_numbers = facts.amount_numbers()
    context_numbers = facts.context_numbers()
    money_spans, money_reason = _money_adjacent_numbers(text)
    if money_reason:
        return money_reason
    for match in _TRUSTED_NUMBER_RE.finditer(text):
        span = (match.start(), match.end())
        if span in money_spans:
            if match.group(0) not in amount_numbers:
                return "untrusted_amount"
            continue
        if match.group(0) in amount_numbers:
            continue
        # A context number is allowed only in its own formal role (a time
        # unit follows); otherwise a duration/status digit could still be
        # read as an implicit amount.  This closes "Списано 24." without
        # resorting to semantic verb matching.
        if match.group(0) in context_numbers \
                and _TIME_UNIT_RE.match(text[match.end():]):
            continue
        return "untrusted_number"
    return ""


async def compose_outcome(chat_id: int, facts: OutcomeFacts, *,
                          llm: BackgroundLLMPort | None,
                          composer: ChatComposerPort | None = None
                          ) -> OutcomeReaction:
    if llm is None:
        return OutcomeReaction(reason="llm_unavailable", facts=facts)
    if composer is None:
        from services import prompt_composer

        composer = prompt_composer.compose_speech_system
        profile = prompt_composer.PROFILE_SPEECH_PLAIN
    else:
        profile = "speech_plain"
    try:
        system, _manifest = await composer(
            chat_id=int(chat_id),
            writer="shop_outcome",
            base_prompt=SYSTEM_PROMPT,
            profile=profile,
            include_speech_base=True,
        )
    except Exception:      # noqa: BLE001 — no character = no reaction
        logger.warning("[shop-reaction] speech composer failed | chat=%s",
                       chat_id, exc_info=True)
        return OutcomeReaction(reason="composer_unavailable", facts=facts)
    if not isinstance(system, str) or not system.strip():
        return OutcomeReaction(reason="composer_unavailable", facts=facts)
    messages = [
        {"role": "system", "content": system},
        {"role": "user",
         "content": json.dumps(facts.as_payload(), ensure_ascii=False)},
    ]
    try:
        raw = await llm.generate_background(
            messages, purpose="shop_outcome_reaction",
            deadline=8.0, max_attempts=1)
    except Exception:      # noqa: BLE001 — fail-open, no substituted text
        logger.info("[shop-reaction] outcome LLM unavailable | kind=%s",
                    facts.kind, exc_info=True)
        return OutcomeReaction(reason="llm_unavailable", facts=facts)
    reply = parse_reply(raw)
    if not reply:
        return OutcomeReaction(reason="bad_response", facts=facts)
    rejection = validate_reply(reply, facts)
    if rejection:
        logger.info("[shop-reaction] reply rejected | kind=%s | reason=%s",
                    facts.kind, rejection)
        return OutcomeReaction(reason=rejection, facts=facts)
    return OutcomeReaction(text=reply, facts=facts)


async def react_to_outcome(bot, order: Order, kind: str, *,
                           llm: BackgroundLLMPort | None,
                           composer: ChatComposerPort | None = None
                           ) -> OutcomeReaction:
    """Compose and deliver one in-character outcome line.

    ``bot`` is duck-typed (``send_message(chat_id=..., text=...)``).  The
    deterministic panel/report text is never replaced; a failure here merely
    skips the optional reaction.
    """
    facts = facts_for_order(order, kind)
    chat_id = order.chat_id if order.chat_id is not None \
        else order.origin_chat_id
    if chat_id is None:
        return OutcomeReaction(reason="no_chat", facts=facts)
    composed = await compose_outcome(
        int(chat_id), facts, llm=llm, composer=composer)
    if not composed.text:
        return composed
    if bot is None or not callable(getattr(bot, "send_message", None)):
        return OutcomeReaction(reason="send_unavailable", facts=facts)
    try:
        await bot.send_message(chat_id=int(chat_id), text=composed.text)
    except Exception:      # noqa: BLE001 — optional reaction never breaks flow
        logger.warning("[shop-reaction] send failed | chat=%s | kind=%s",
                       chat_id, kind, exc_info=True)
        return OutcomeReaction(reason="send_failed", facts=facts)
    return OutcomeReaction(text=composed.text, sent=True, facts=facts)


__all__ = [
    "OUTCOME_COMPLETED",
    "OUTCOME_KINDS",
    "OUTCOME_PURCHASED",
    "OUTCOME_REFUND_ATTENTION",
    "OUTCOME_STARTED",
    "OutcomeFacts",
    "OutcomeReaction",
    "SYSTEM_PROMPT",
    "compose_outcome",
    "facts_for_order",
    "parse_reply",
    "purchase_confirmed",
    "react_to_outcome",
    "validate_reply",
]
