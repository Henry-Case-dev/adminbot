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
* the reply is accepted only if it introduces no explicit financial/numeric
  claim (digit, or a word number in a money/sign/fraction/clause-tail/compound
  quantity role inside its own clause) absent from the trusted facts and no
  link; a single numeral word used as an idiom quantifier is not parsed as
  money;
* the LLM transport owns timeout, total budget, backoff and retries
  (``LLMClient.generate_background`` with ``None`` overrides).  This optional
  line adds no local budget; it is rendered after the deterministic report, so
  a slow or failed model never changes an order or delays required text.

Fail-open: any LLM/composer/transport problem returns ``sent=False`` and never
produces a substituted template.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, NamedTuple, Protocol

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
    r"★|⭐|(?<![а-яёa-z])(?:"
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


def _label_pattern(label: Any) -> re.Pattern[str] | None:
    """Regex for one trusted context label, tolerant of separators.

    The label's letters/digits must appear in order; whitespace, ``@``, ``_``
    or ``-`` may separate them.  This accepts ``user_5005``, ``@user-5005``,
    ``Иван 5005`` and ``У5005`` as the same trusted identity without accepting
    an arbitrary number glued to an unrelated word.
    """
    text = str(label or "").strip()
    if not any(char.isdigit() for char in text) \
            or not any(char.isalpha() for char in text):
        return None
    parts = [re.escape(char) for char in text if char.isalnum()]
    if len(parts) < 2:
        return None
    return re.compile(r"[\s@_-]*".join(parts), re.IGNORECASE | re.UNICODE)


#: Formal URL/host syntax (scheme, scheme-relative, www, bare domain, IPv4).
#: No domain blocklist and no semantic words: only what parses as a link/host.
_SCHEME_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_SCHEME_RELATIVE_RE = re.compile(r"(?<!:)//\S", re.IGNORECASE)
_WWW_RE = re.compile(r"(?<![a-z0-9])www\.", re.IGNORECASE)
#: One IDN/ASCII label: Unicode word characters without underscore, with
#: interior hyphens.  Using Unicode categories (``\w`` minus ``_``) is what
#: lets a natural Cyrillic host such as ``яндекс.рф`` parse as a link without
#: a blocklist; punycode (``xn--``) is just an ASCII label under the same rule.
_LABEL = r"(?:[^\W_](?:[^\W_]|-){0,61}[^\W_]|[^\W_])"
#: The TLD must contain a letter and be at least two characters, so dotted
#: abbreviations (``т.е.``, ``т.д.``) and numeric versions (``2.58.308``,
#: ``200.50``) are not hosts while ``рф``/``com``/``xn--p1ai`` are.
_TLD = r"(?:[^\W\d_](?:[^\W_]|-){0,61}[^\W_])"
_DOMAIN_RE = re.compile(
    rf"(?<![\w-])(?:{_LABEL}\.)+{_TLD}(?![\w-])",
    re.UNICODE)
_IPV4_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")


class ChatComposerPort(Protocol):
    async def __call__(self, **kwargs) -> tuple[str, Any]: ...


class BackgroundLLMPort(Protocol):
    async def generate_background(self, messages: list[dict[str, str]], *,
                                  purpose: str,
                                  deadline: float | None = None,
                                  max_attempts: int | None = None) -> str: ...


@dataclass(frozen=True)
class OutcomeFacts:
    """Structured server view handed to the model (never a user phrase).

    The effect term and the voting timer are deliberately separate fields: a
    one-time action (e.g. a kick) has no action duration, while the poll still
    runs for its own server-owned timer.  Conflating them made the bot say
    "управление чатом на час" for a single exclusion.
    """

    kind: str
    product_key: str
    product_title: str
    status: str
    amount_label: str = ""
    #: Term of the action/service itself (never the voting timer).
    duration_label: str = ""
    #: Specific known action name (e.g. "Кик"), not a generic category.
    action_label: str = ""
    #: Duration of the action itself ("" when the action is one-shot).
    action_duration_label: str = ""
    #: Server-owned voting timer for vote-stage products.
    vote_time_label: str = ""
    #: Participant the action is aimed at (when known).
    target_label: str = ""
    #: Who initiated the order (role, never a raw id).
    initiator_label: str = ""
    #: True when the action is applied once and has no effect duration.
    one_time: bool = False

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
        action: dict[str, Any] = {}
        if self.action_label:
            action["name"] = self.action_label
        if self.action_duration_label:
            action["duration_label"] = self.action_duration_label
        if self.one_time:
            action["one_time"] = True
        if action:
            payload["action"] = action
        if self.vote_time_label:
            payload["vote_time_label"] = self.vote_time_label
        if self.target_label:
            payload["target_label"] = self.target_label
        if self.initiator_label:
            payload["initiator_label"] = self.initiator_label
        return payload

    def context_texts(self) -> tuple[str, ...]:
        """Non-money trusted labels (status may contain dates/duration)."""
        return (self.product_title, self.status, self.duration_label,
                self.action_label, self.action_duration_label,
                self.vote_time_label, self.target_label)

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

    def context_values(self) -> frozenset[Decimal]:
        values: set[Decimal] = set()
        for number in self.context_numbers():
            try:
                values.add(Decimal(number))
            except InvalidOperation:
                continue
        return frozenset(values)

    def trusted_label_spans(self, text: str) -> tuple[tuple[int, int], ...]:
        """Spans of trusted context labels that contain letters and digits.

        A digit run inside one of these spans belongs to a server-owned label
        (target/status/duration), not to a standalone numeric claim.  The
        label match tolerates separators, so ``user_5005``, ``@user-5005``,
        ``Иван 5005`` and ``У5005`` are the same trusted identity.
        """
        source = str(text or "")
        spans: list[tuple[int, int]] = []
        for label in self.context_texts():
            pattern = _label_pattern(label)
            if pattern is None:
                continue
            for match in pattern.finditer(source):
                if match.end() > match.start():
                    spans.append((match.start(), match.end()))
        return tuple(spans)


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


def _amount_label(order: Order, kind: str = OUTCOME_PURCHASED) -> str:
    """Trusted amount only for a confirmed financial fact.

    An invoice awaiting payment is not a purchase; a refund-attention case has
    no settled amount to promise.  Both therefore expose no amount at all.
    """
    if kind == OUTCOME_REFUND_ATTENTION:
        return ""
    if order.payment is not None:
        return f"{int(order.payment.amount_xtr)} ★"
    if order.is_free_authorization:
        return "Бесплатно"
    return ""


def _human_duration(seconds: Any) -> str:
    """Compact server fact for a duration (no semantic wording)."""
    try:
        value = int(seconds or 0)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    if value % 86400 == 0:
        return f"{value // 86400} сут"
    if value % 3600 == 0:
        return f"{value // 3600} ч"
    return f"{max(1, (value + 59) // 60)} мин"


def _order_params(order: Order) -> Mapping[str, Any]:
    quote = order.quote
    terms = quote.terms if quote is not None else None
    if not isinstance(terms, Mapping):
        return {}
    params = terms.get("params")
    return params if isinstance(params, Mapping) else {}


def product_has_vote_stage(order: Order) -> bool:
    """True for a product whose real user-facing stage is the published vote."""
    spec = shop_catalog.PRODUCT_SPECS.get(order.product_key)
    return bool(spec is not None and spec.requires_vote)


def purchase_reaction_allowed(order: Order) -> bool:
    """A vote-stage purchase is confirmed by the mandatory order text.

    Its one in-character line belongs to the actual poll publication, so the
    confirmation step must not generate a second, near-identical reaction.
    """
    return not product_has_vote_stage(order)


def _moderation_action_facts(order: Order) -> tuple[str, str, bool]:
    """(specific action label, action duration label, one_time) from order."""
    params = _order_params(order)
    capability = str(params.get("capability") or "").strip().lower()
    action_key = str(shop_catalog.moderation_action_key(params) or "").strip()
    spec = None
    if capability:
        from services import shop_moderation_intent as moderation
        spec = moderation.MODERATION_CAPABILITIES.get(capability)
    label = (shop_catalog.MODERATION_ACTION_TITLES.get(action_key, "").strip()
             or (spec.title if spec is not None else ""))
    quote = order.quote
    indefinite = (bool(params.get("indefinite"))
                  or bool(getattr(quote, "indefinite", False)))
    if indefinite and spec is not None:
        # A permanent ban is not the finite "Временный бан" action title.
        label = spec.title or label
    if spec is None or not spec.needs_duration:
        # A one-time exclusion / deletion / reverse action has no effect term.
        return label, "", bool(spec is not None)
    if indefinite:
        return label, "бессрочно", False
    seconds = params.get("effect_duration_seconds")
    if seconds is None:
        seconds = params.get("duration_seconds")
    if seconds is None and quote is not None:
        seconds = quote.duration_seconds
    duration = _human_duration(seconds)
    tier_label = str(getattr(quote, "tier_label", "") or "").strip()
    if (tier_label and quote is not None
            and _same_positive_int(seconds, quote.duration_seconds)):
        duration = tier_label
    return label, duration, False


def _same_positive_int(left: Any, right: Any) -> bool:
    try:
        value = int(left or 0)
        other = int(right or 0)
    except (TypeError, ValueError):
        return False
    return value > 0 and value == other


def _vote_time_label(order: Order) -> str:
    """Server-owned voting timer captured for this order, else live policy."""
    quote = order.quote
    terms = quote.terms if quote is not None else None
    snapshot = terms.get("vote_policy_snapshot") if isinstance(
        terms, Mapping) else None
    if isinstance(snapshot, Mapping):
        try:
            from services import shop_vote_conditions as conditions
            if conditions.verify_policy(snapshot):
                label = _human_duration(
                    conditions.limits_from_policy(snapshot).get("poll_seconds"))
                if label:
                    return label
        except Exception:      # noqa: BLE001 — fall back to live policy
            pass
    from services import shop_votes as votes
    return _human_duration(votes.vote_policy().poll_seconds)


def _target_label(order: Order) -> str:
    params = _order_params(order)
    label = str(params.get("target_label") or "").strip()
    if not label:
        username = str(params.get("target_username") or "").strip()
        label = f"@{username}" if username else ""
    return label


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
    amount = _amount_label(order, kind)
    duration = ""
    action_label = ""
    action_duration = ""
    vote_time = ""
    target = ""
    initiator = ""
    one_time = False
    if product_has_vote_stage(order):
        # The purchase term and the poll timer are different facts.  A
        # one-time action has no effect duration; the poll has its own timer.
        vote_time = _vote_time_label(order)
        if order.product_key is shop_catalog.ProductKey.MODERATION:
            action_label, action_duration, one_time = \
                _moderation_action_facts(order)
            target = _target_label(order)
        elif order.product_key is shop_catalog.ProductKey.PERSONALITY_VOTE:
            # The collective decision changes the bot personality.  Its own
            # term comes from the frozen quote; the poll timer stays separate.
            action_label = shop_catalog.PRODUCT_SPECS[
                shop_catalog.ProductKey.PERSONALITY].title
            quote = order.quote
            action_duration = ("бессрочно"
                               if bool(getattr(quote, "indefinite", False))
                               else _duration_label(order))
        initiator = "покупатель"
        duration = action_duration
    else:
        duration = _duration_label(order)
    return OutcomeFacts(
        kind=kind,
        product_key=str(getattr(order.product_key, "value",
                                order.product_key) or ""),
        product_title=_product_title(order),
        status=_status_text(order, kind),
        amount_label=amount,
        duration_label=duration,
        action_label=action_label,
        action_duration_label=action_duration,
        vote_time_label=vote_time,
        target_label=target,
        initiator_label=initiator,
        one_time=one_time,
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


#: Sentence terminators for the formal clause scan.  A numeral is judged inside
#: its own clause, so a following sentence cannot turn a wrong sum into speech.
_CLAUSE_TERMINATORS = frozenset(".!?…;:\n")

#: Unicode letter word (no digits/underscore): used only to find the next word
#: after a numeral.  It is a character-class predicate, not a word list.
_LETTER_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _clause_bounds(text: str, at: int) -> tuple[int, int]:
    """Offsets of the sentence clause containing ``at`` (terminator included)."""
    start = 0
    for index in range(at - 1, -1, -1):
        if text[index] in _CLAUSE_TERMINATORS:
            start = index + 1
            break
    end = len(text)
    for index in range(at, len(text)):
        if text[index] in _CLAUSE_TERMINATORS:
            end = index + 1
            break
    return start, end


def _next_word_in_clause(text: str, at: int, clause_end: int
                         ) -> re.Match | None:
    """First letter word after ``at`` within the clause.

    Skips any non-letter (punctuation, emoji, spaces, brackets, digits), so
    ``двести пятьдесят, долларов`` and ``двести пятьдесят (долларов)`` reach
    the same compound rule.
    """
    cursor = at
    while cursor < clause_end and not text[cursor].isalpha():
        cursor += 1
    if cursor >= clause_end:
        return None
    return _LETTER_WORD_RE.match(text, cursor)


def _numeral_run_is_explicit_expression(text: str, start: int, end: int,
                                        markers: list[re.Match],
                                        token_count: int) -> bool:
    """True when a word-form number is an explicit numeric expression.

    A numeral in ordinary speech ("один момент", "сто раз спасибо") is not a
    numeric claim and must not be validated as money.  Explicit numeric roles
    use the same formal grammar as the digit path below, evaluated inside the
    numeral's own clause:

    * an adjacent currency marker (money role);
    * a sign word before it or a trailing "(минус)";
    * a formal fraction after it (``с половиной``/``с четвертью``/decimal);
    * a clause tail — only non-alphanumeric characters follow (punctuation,
      emoji, spaces, brackets), e.g. ``Списано двести пятьдесят 🙂``;
    * a compound numeral (two or more numeral words) followed by a word that
      is not a time unit, e.g. ``двести пятьдесят, долларов``.

    A single numeral word followed by a noun stays ordinary speech ("тысяча
    извинений", "ноль проблем").  No word lists, currency tables or meaning
    are involved: a new phrasing needs no code change.
    """
    clause_start, clause_end = _clause_bounds(text, start)
    if _SIGN_PREFIX_RE.search(text[clause_start:start]) is not None:
        return True
    if _TRAILING_MINUS_RE.match(text[end:clause_end]) is not None:
        return True
    if _fraction_after(text[:clause_end], end) is not None:
        return True
    if all(not char.isalnum() for char in text[end:clause_end]):
        return True
    if token_count >= 2:
        following = _next_word_in_clause(text, end, clause_end)
        if following is not None and _TIME_UNIT_RE.match(
                text[following.start():clause_end]) is None:
            return True
    for marker in markers:
        if marker.start() < clause_start or marker.end() > clause_end:
            continue
        if start <= marker.start() and marker.end() <= end:
            return True
        if marker.end() <= start \
                and _ADJACENT_GAP_RE.match(text[marker.end():start]):
            return True
        if end <= marker.start() \
                and _ADJACENT_GAP_RE.match(text[end:marker.start()]):
            return True
    return False


def normalize_numeral_words(text: str) -> str:
    """Replace word-form Russian cardinals with their digit value.

    Only explicit numeric expressions are converted (money marker, sign,
    formal fraction); a plain numeral in free speech stays a word.  This keeps
    the money role check without treating ordinary reactions as financial
    claims.  Digits are always checked by ``validate_reply`` independently.
    """
    tokens = list(_WORD_RE.finditer(text))
    if not tokens:
        return text
    markers = list(_MONEY_MARKER_RE.finditer(text))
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
        if not _numeral_run_is_explicit_expression(
                text, first.start(), final.end(), markers,
                next_index - index):
            # Ordinary speech numeral: leave it untouched.
            index = next_index
            continue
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


class _NumberExpression(NamedTuple):
    """One formal numeric claim: optional sign, integer and fraction."""

    start: int
    end: int
    value: Decimal
    money_role: bool
    signed_or_fractional: bool


def _fraction_after(text: str, at: int, *,
                    tight_decimal: bool = False
                    ) -> tuple[Decimal, int] | None:
    """Parse a formal fraction (decimal, half/quarter, tenths) at ``at``.

    Returns ``(fraction, consumed)`` or ``None``.  A second separator followed
    by digits is a date/version group (``2.58.308``), not one decimal number.
    ``tight_decimal`` requires the comma/dot to touch the digits, which keeps a
    marker bridge (``200 ★ с половиной``) from swallowing a following clause
    (``Списано 200 ★, 24 часа.``).
    """
    rest = text[at:]
    decimal_match = _DECIMAL_FRACTION_RE.match(rest)
    if decimal_match is not None:
        if tight_decimal and not re.match(r"\s*[,.]\d", rest):
            decimal_match = None
        if decimal_match is not None \
                and re.match(r"\s*[,.]\s*\d", rest[decimal_match.end():]):
            return None
    if decimal_match is not None:
        return (Decimal("0." + decimal_match.group("digits")),
                decimal_match.end())
    word_match = _WORD_FRACTION_RE.match(rest)
    if word_match is not None:
        fraction = (Decimal("0.5")
                    if word_match.group("part").lower() == "половиной"
                    else Decimal("0.25"))
        return fraction, word_match.end()
    tenth_match = _TENTH_FRACTION_RE.match(rest)
    if tenth_match is not None:
        scale = {"десятых": 10, "сотых": 100,
                 "тысячных": 1000}[tenth_match.group("scale").lower()]
        return (Decimal(int(tenth_match.group("num"))) / scale,
                tenth_match.end())
    return None


def _expand_number_expression(text: str, match: re.Match
                              ) -> tuple[int, int, Decimal, bool]:
    """Expand one digit into a signed/fractional numeric expression.

    ``-200``, ``−200``, ``–200``, ``минус 200``, ``+200``, ``200,5``,
    ``200.5``, ``200 с половиной``, ``200 с четвертью``,
    ``200 целых 5 десятых`` and ``200 ★ с половиной`` are one formal
    expression (the currency marker may sit between the integer and its
    fraction).  The comparison is a Decimal value, so no extra numeric fact
    can hide in a sign/fraction.  ``signed_or_fractional`` is true when the
    claim is not a plain unsigned integer, which selects the rejection code.
    """
    start, end = match.start(), match.end()
    integer = Decimal(match.group(0))
    sign = Decimal(1)
    signed_or_fractional = False
    sign_match = _SIGN_PREFIX_RE.search(text[:start])
    if sign_match is not None:
        start = sign_match.start()
        token = (sign_match.group("sym") or sign_match.group("word")
                 or "").lower()
        if token in ("-", "−", "–", "минус"):
            sign = Decimal(-1)
        signed_or_fractional = True
    fraction = Decimal(0)
    parsed = _fraction_after(text, end)
    if parsed is not None:
        fraction, consumed = parsed
        end += consumed
    else:
        # "200 ★ с половиной": the marker is part of the same numeric claim.
        marker = _MONEY_MARKER_RE.search(text, end)
        if marker is not None and text[end:marker.start()].strip() == "":
            parsed = _fraction_after(text, marker.end(), tight_decimal=True)
            if parsed is not None:
                fraction, consumed = parsed
                end = marker.end() + consumed
    if fraction:
        signed_or_fractional = True
    trailing = _TRAILING_MINUS_RE.match(text[end:])
    if trailing is not None:
        sign = Decimal(-1)
        signed_or_fractional = True
        end += trailing.end()
    return start, end, (integer + fraction) * sign, signed_or_fractional


def _is_number_start(text: str, match: re.Match) -> bool:
    """True if this digit begins a number, not a fraction/version component."""
    prefix = text[:match.start()]
    if prefix and (prefix[-1].isdigit() or prefix[-1] in ".,"):
        return False
    # Digits inside "200 целых 5 десятых" belong to the same expression.
    if re.search(r"(?<![а-яё])(?:целых|с)\s+$", prefix, re.IGNORECASE):
        return False
    return True


def _digit_in_trusted_span(text: str, start: int, end: int,
                           trusted_spans: tuple[tuple[int, int], ...]) -> bool:
    """True only when this digit run lies inside a trusted label span."""
    for span_start, span_end in trusted_spans:
        if span_start <= start and end <= span_end:
            return True
    return False


def _money_role(text: str, start: int, end: int, markers: list[re.Match]
                ) -> bool:
    """True if this expression is genuinely adjacent to a currency marker.

    Spaces or one currency word may separate them, but not an arbitrary
    clause.  The marker may also sit inside the expression
    (``200 ★ с половиной``).
    """
    for marker in markers:
        if start <= marker.start() and marker.end() <= end:
            return True
        if marker.end() <= start \
                and _ADJACENT_GAP_RE.match(text[marker.end():start]):
            return True
        if end <= marker.start() \
                and _ADJACENT_GAP_RE.match(text[end:marker.start()]):
            return True
    return False


def _number_expressions(
        text: str,
        trusted_spans: tuple[tuple[int, int], ...] = (),
) -> list[_NumberExpression]:
    """Every standalone numeric claim, with or without a money marker.

    Sign and fraction are parsed independently of the marker, so
    ``Списано -200.`` / ``200 с половиной`` cannot bypass the guard by
    dropping ``★``.  Marker adjacency only selects the money role; the value
    is always compared with the trusted facts.  A digit run inside a trusted
    context label span is not a standalone claim.
    """
    markers = list(_MONEY_MARKER_RE.finditer(text))
    expressions: list[_NumberExpression] = []
    seen: set[tuple[int, int]] = set()
    for match in _TRUSTED_NUMBER_RE.finditer(text):
        if _digit_in_trusted_span(text, match.start(), match.end(),
                                  trusted_spans):
            continue
        if not _is_number_start(text, match):
            continue
        start, end, value, varied = _expand_number_expression(text, match)
        if (start, end) in seen:
            continue
        seen.add((start, end))
        money_role = _money_role(text, start, end, markers)
        if money_role:
            # "200 ★ (минус)": a sign written after the amount is the same
            # formal negative value, not a harmless aside.
            for marker in markers:
                if end <= marker.start() \
                        and _ADJACENT_GAP_RE.match(text[end:marker.start()]):
                    trailing = _TRAILING_MINUS_RE.match(text[marker.end():])
                    if trailing is not None:
                        value = -value
                        varied = True
                        end = marker.end() + trailing.end()
                    break
        expressions.append(_NumberExpression(
            start, end, value, money_role, varied))
    return expressions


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
    recognition.  Word-form cardinals are normalised inside an explicit numeric
    role (currency marker, sign, formal fraction, clause-tail standalone number,
    compound numeral + noun), judged inside the numeral's own clause; a single
    idiom quantifier ("тысяча извинений") stays ordinary speech.  Digits are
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
    amount_values = facts.amount_values()
    context_values = facts.context_values()
    trusted_spans = facts.trusted_label_spans(text)
    for expression in _number_expressions(text, trusted_spans):
        if expression.money_role:
            if not amount_values or expression.value not in amount_values:
                return "untrusted_amount"
            continue
        # A plain number equal to the trusted amount is allowed even without
        # a marker ("Списано 200."); a context number is allowed only in its
        # own formal role (a time unit follows), so a duration/status digit
        # cannot stand in for the amount.
        if expression.value in amount_values:
            continue
        if (not expression.signed_or_fractional
                and expression.value in context_values
                and _TIME_UNIT_RE.match(text[expression.end:])):
            continue
        if expression.signed_or_fractional:
            return "untrusted_amount"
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
        # Transport policy owns timeout/total budget/backoff/attempts
        # (generate_background: None → hot-config models.llm_*).  This optional
        # line sets no local budget; it runs after the deterministic report.
        raw = await llm.generate_background(
            messages, purpose="shop_outcome_reaction",
            deadline=None, max_attempts=None)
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
    if kind == OUTCOME_PURCHASED and not purchase_reaction_allowed(order):
        # A vote-stage order's single in-character line is tied to the actual
        # poll publication, not to the checkout confirmation.
        return OutcomeReaction(reason="vote_stage", facts=facts)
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
    "product_has_vote_stage",
    "purchase_confirmed",
    "purchase_reaction_allowed",
    "react_to_outcome",
    "validate_reply",
]
