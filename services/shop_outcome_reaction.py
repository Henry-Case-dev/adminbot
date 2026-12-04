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
from decimal import Decimal, InvalidOperation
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

#: Formal URL/host syntax (scheme, scheme-relative, www, bare domain, IPv4).
#: No domain blocklist and no semantic words: only what parses as a link/host.
_SCHEME_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_SCHEME_RELATIVE_RE = re.compile(r"(?<!:)//\S", re.IGNORECASE)
_WWW_RE = re.compile(r"(?<![a-z0-9])www\.", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"(?<![a-z0-9-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})(?![a-z0-9-])",
    re.IGNORECASE)
_IPV4_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")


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

    def amount_values(self) -> frozenset[Decimal]:
        """Signed/decimal values of the trusted money label."""
        values: set[Decimal] = set()
        for number in self.amount_numbers():
            try:
                values.add(Decimal(number))
            except InvalidOperation:
                continue
        return frozenset(values)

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

#: Formal sign/fraction operators of a money expression.
_SIGN_PREFIX_RE = re.compile(
    r"(?:(?P<sym>[-−–+])\s*|(?<![а-яё])(?P<word>минус|плюс)\s*)$",
    re.IGNORECASE)
_TRAILING_MINUS_RE = re.compile(r"^\s*\(\s*минус\s*\)", re.IGNORECASE)
_DECIMAL_FRACTION_RE = re.compile(r"^\s*[,.]\s*(?P<digits>\d+)")
_WORD_FRACTION_RE = re.compile(
    r"^\s+с\s+(?P<part>половиной|четвертью)", re.IGNORECASE)
_TENTH_FRACTION_RE = re.compile(
    r"^\s+целых\s+(?P<num>\d+)\s+(?P<scale>десятых|сотых|тысячных)",
    re.IGNORECASE)


def _expand_money_expression(text: str, match: re.Match
                             ) -> tuple[int, int, Decimal]:
    """Expand one digit into a signed/decimal money expression.

    ``-200``, ``−200``, ``–200``, ``минус 200``, ``+200``, ``200,5``,
    ``200.5``, ``200 с половиной``, ``200 с четвертью`` and
    ``200 целых 5 десятых`` are one formal expression.  The comparison is a
    Decimal value, so no extra numeric fact can hide in a sign/fraction.
    """
    start, end = match.start(), match.end()
    integer = Decimal(match.group(0))
    sign = Decimal(1)
    prefix = text[:start]
    sign_match = _SIGN_PREFIX_RE.search(prefix)
    if sign_match is not None:
        start = sign_match.start()
        token = (sign_match.group("sym") or sign_match.group("word")
                 or "").lower()
        if token in ("-", "−", "–", "минус"):
            sign = Decimal(-1)
    fraction = Decimal(0)
    rest = text[end:]
    decimal_match = _DECIMAL_FRACTION_RE.match(rest)
    if decimal_match is not None:
        fraction = Decimal("0." + decimal_match.group("digits"))
        end += decimal_match.end()
    else:
        word_match = _WORD_FRACTION_RE.match(rest)
        if word_match is not None:
            fraction = (Decimal("0.5")
                        if word_match.group("part").lower() == "половиной"
                        else Decimal("0.25"))
            end += word_match.end()
        else:
            tenth_match = _TENTH_FRACTION_RE.match(rest)
            if tenth_match is not None:
                scale = {"десятых": 10, "сотых": 100,
                         "тысячных": 1000}[tenth_match.group("scale").lower()]
                fraction = Decimal(int(tenth_match.group("num"))) / scale
                end += tenth_match.end()
    trailing = _TRAILING_MINUS_RE.match(text[end:])
    if trailing is not None:
        sign = Decimal(-1)
        end += trailing.end()
    return start, end, (integer + fraction) * sign


def _is_money_integer_start(text: str, match: re.Match) -> bool:
    """True if this digit begins a money integer, not a fraction component."""
    prefix = text[:match.start()]
    if prefix and (prefix[-1].isdigit() or prefix[-1] in ".,"):
        return False
    # Digits inside "200 целых 5 десятых" belong to the same expression.
    if re.search(r"(?<![а-яё])(?:целых|с)\s+$", prefix, re.IGNORECASE):
        return False
    return True


def _money_expressions(text: str) -> list[tuple[int, int, Decimal]]:
    """Money-role expressions adjacent to a currency marker.

    A number is in the money role only when it is genuinely adjacent to a
    currency marker (spaces or one currency word between, not an arbitrary
    clause).  Numbers elsewhere are context (duration/status) and are checked
    separately, so "действует 24 часа" stays valid while "Списано 24 ★" for a
    200 ★ purchase is rejected.
    """
    expressions: dict[tuple[int, int], Decimal] = {}
    markers = list(_MONEY_MARKER_RE.finditer(text))
    for marker in markers:
        before = [candidate for candidate in
                  _TRUSTED_NUMBER_RE.finditer(text[:marker.start()])
                  if _is_money_integer_start(text, candidate)]
        after = _TRUSTED_NUMBER_RE.search(text[marker.end():])
        chosen = None
        if before:
            candidate = before[-1]
            start, end, value = _expand_money_expression(text, candidate)
            if _ADJACENT_GAP_RE.match(text[end:marker.start()]):
                chosen = (start, end, value)
        if chosen is None and after is not None:
            candidate = _TRUSTED_NUMBER_RE.match(
                text, marker.end() + after.start())
            if candidate is not None:
                start, end, value = _expand_money_expression(text, candidate)
                if _ADJACENT_GAP_RE.match(text[marker.end():start]):
                    chosen = (start, end, value)
        if chosen is not None:
            # "200 ★ (минус)" — a sign written after the amount is the same
            # formal negative value, not a harmless aside.
            trailing = _TRAILING_MINUS_RE.match(text[marker.end():])
            if trailing is not None:
                chosen = (chosen[0], marker.end() + trailing.end(),
                          -chosen[2])
            expressions[(chosen[0], chosen[1])] = chosen[2]
    return [(start, end, value)
            for (start, end), value in expressions.items()]


def _contains_link(text: str) -> bool:
    """Formal URL/host syntax check (no semantic words/blocklist)."""
    return bool(_SCHEME_RE.search(text)
                or _SCHEME_RELATIVE_RE.search(text)
                or _WWW_RE.search(text)
                or _DOMAIN_RE.search(text)
                or _IPV4_RE.search(text))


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
    if _contains_link(text):
        return "untrusted_link"
    text = normalize_numeral_words(text)
    amount_numbers = facts.amount_numbers()
    amount_values = facts.amount_values()
    context_numbers = facts.context_numbers()
    money_expressions = _money_expressions(text)
    money_spans = [(start, end) for start, end, _value in money_expressions]
    for _start, _end, value in money_expressions:
        if not amount_values or value not in amount_values:
            return "untrusted_amount"
    for match in _TRUSTED_NUMBER_RE.finditer(text):
        if any(start <= match.start() and match.end() <= end
               for start, end in money_spans):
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
