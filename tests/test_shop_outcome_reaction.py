"""LP-SHOP-REACTION-01 — personality reaction to a shop outcome.

The contract under test is deliberately narrow:

* every outcome event (``purchased`` / ``started`` / ``completed`` /
  ``refund_attention``) is rendered through its own registered prompt block and
  the existing speech composer, not through the generic Direct personality
  prompt;
* the model receives only structured server facts (kind, product id/title,
  status, optional amount and duration labels) — never the user's phrase;
* a reply that invents a number (or an amount symbol when no amount is
  trusted) is rejected and nothing is sent; the deterministic shop panel/report
  remains the source of truth;
* the normal dialog and payment paths are untouched (covered by the existing
  Direct/shop suites; this file only exercises the new seam).

RED on the base tree: ``services.shop_outcome_reaction`` and the
``shop.outcome.reaction`` registry block do not exist.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from services import prompt_registry as pr
from services import shop_outcome_reaction as reaction
from services.shop_catalog import AuthorizationSource, ProductKey, ProductScope
from services.shop_orders import (
    FinancialState,
    Order,
    OrderStatus,
    PaymentRecord,
    Quote,
)

NOW = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)


def _quote(product: ProductKey, *, price: int = 0, duration: int = 0,
           tier_label: str | None = None) -> Quote:
    return Quote(
        quote_id="q1", revision=1, product_key=product,
        scope=ProductScope.CHAT, chat_id=100, origin_chat_id=100,
        duration_seconds=duration, directives=(), list_price_xtr=price,
        actual_price_xtr=price, currency="XTR",
        authorization_source=(AuthorizationSource.STARS if price
                              else AuthorizationSource.ZERO_PRICE),
        pricing_revision="r1", nonce="n1", terms={}, frozen_at=NOW,
        tier_label=tier_label)


def _order(*, product=ProductKey.TASK, status=OrderStatus.EXECUTING,
           financial=FinancialState.NONE, price: int = 0,
           duration: int = 0, tier_label: str | None = None,
           payment: PaymentRecord | None = None) -> Order:
    return Order(
        order_id="ord-1", product_key=product, buyer_user_id=7,
        chat_id=100, origin_chat_id=100, status=status,
        quote=_quote(product, price=price, duration=duration,
                     tier_label=tier_label),
        draft_revision=1, created_at=NOW, updated_at=NOW, version=2,
        financial_state=financial, payment=payment)


def _paid(amount: int = 200) -> PaymentRecord:
    return PaymentRecord(
        charge_id="ch1", amount_xtr=amount, currency="XTR", payer_user_id=7,
        payload_nonce="n1", paid_at=NOW)


class FakeLLM:
    def __init__(self, reply: str | Exception):
        self.reply = reply
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(dict(purpose=purpose, deadline=deadline,
                               max_attempts=max_attempts, messages=messages))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeComposer:
    def __init__(self):
        self.calls = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return "COMPOSED PERSONALITY SYSTEM", None


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, **kwargs):
        self.sent.append(dict(kwargs))
        return object()


def _json_reply(text: str) -> str:
    return json.dumps({"reply": text}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Registry contract
# ---------------------------------------------------------------------------
def test_outcome_reaction_block_is_registered_and_sealed():
    spec = pr.block("shop.outcome.reaction")
    assert spec is not None
    assert spec.code_source == (
        "services.shop_outcome_reaction.SYSTEM_PROMPT")
    assert spec.speech is True
    assert spec.scope == "code"
    label, seal = pr.FACTORY_REVISION_SEALS["shop.outcome.reaction"]
    assert label == pr.FACTORY_REVISION_LABELS["shop.outcome.reaction"]
    assert seal == pr.sha12(reaction.SYSTEM_PROMPT)
    assert pr.seal_integrity() == {}


# ---------------------------------------------------------------------------
# Structured facts (server-owned)
# ---------------------------------------------------------------------------
def test_purchased_facts_are_structured_and_contain_no_user_text():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    payload = facts.as_payload()

    assert payload["kind"] == "purchased"
    assert payload["product"] == {
        "id": "personality",
        "title": "Переписать личность",
    }
    assert payload["status"] == "Оплачено"
    assert payload["amount_label"] == "200 ★"
    assert payload["duration_label"] == "24 часа"
    assert "text" not in payload and "prompt" not in payload
    assert "ord-1" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.parametrize("kind,status,financial", [
    ("started", OrderStatus.EXECUTING, FinancialState.NONE),
    ("completed", OrderStatus.DELIVERED, FinancialState.NONE),
    ("refund_attention", OrderStatus.FAILED, FinancialState.REFUND_ATTENTION),
])
def test_each_outcome_kind_builds_structured_facts(kind, status, financial):
    order = _order(status=status, financial=financial, price=50,
                   payment=_paid(50))
    facts = reaction.facts_for_order(order, kind)
    payload = facts.as_payload()
    assert payload["kind"] == kind
    assert payload["product"]["id"] == "task"
    assert payload["status"]


def test_completed_task_uses_settled_status_not_the_quote_window():
    """N2: a delivered TASK is settled after its directive stopped; the quote
    term must not contradict kind=completed with "Действует до …"."""
    order = _order(product=ProductKey.TASK, status=OrderStatus.DELIVERED,
                   duration=86400)
    # The quote term is still in the future, as in the panel helper.
    future = _quote(ProductKey.TASK, duration=86400)
    order = Order(**{**order.__dict__,
                     "quote": future,
                     "created_at": NOW,
                     "updated_at": NOW})
    facts = reaction.facts_for_order(order, reaction.OUTCOME_COMPLETED)
    assert facts.status == "Выполнено"


def test_refund_attention_never_exposes_an_amount_to_the_model():
    order = _order(status=OrderStatus.FAILED,
                   financial=FinancialState.REFUND_ATTENTION,
                   price=50, payment=_paid(50))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_REFUND_ATTENTION)
    payload = facts.as_payload()
    assert "amount_label" not in payload
    assert facts.amount_label == ""


# ---------------------------------------------------------------------------
# Dedicated prompt contour
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("kind,order_kwargs", [
    ("purchased", dict(status=OrderStatus.PAID, price=200,
                       payment=_paid(200))),
    ("started", dict(status=OrderStatus.EXECUTING)),
    ("completed", dict(status=OrderStatus.DELIVERED)),
    ("refund_attention", dict(status=OrderStatus.FAILED,
                              financial=FinancialState.REFUND_ATTENTION,
                              price=50, payment=_paid(50))),
])
@pytest.mark.asyncio
async def test_every_kind_goes_through_the_dedicated_contour(kind,
                                                             order_kwargs):
    order = _order(**order_kwargs)
    llm = FakeLLM(_json_reply("Ну ладно."))
    composer = FakeComposer()
    bot = FakeBot()

    result = await reaction.react_to_outcome(
        bot, order, kind, llm=llm, composer=composer)

    assert result.sent is True
    assert result.text == "Ну ладно."
    assert len(bot.sent) == 1
    assert bot.sent[0]["chat_id"] == 100
    assert bot.sent[0]["text"] == "Ну ладно."

    # The dedicated block is the base task; personality comes from the
    # existing composer (Core/Expression/Style), never from Direct L1/L2.
    assert composer.calls[0]["writer"] == "shop_outcome"
    assert composer.calls[0]["base_prompt"] == reaction.SYSTEM_PROMPT
    assert composer.calls[0]["profile"] == "speech_plain"
    assert composer.calls[0]["include_speech_base"] is True
    assert llm.calls[0]["purpose"] == "shop_outcome_reaction"
    assert llm.calls[0]["messages"][0]["content"] == \
        "COMPOSED PERSONALITY SYSTEM"

    payload = json.loads(llm.calls[0]["messages"][1]["content"])
    assert payload["kind"] == kind
    assert payload["product"]["id"] == "task"


@pytest.mark.asyncio
async def test_reaction_defers_timeout_and_retries_to_transport_policy():
    """No local LLM budget: the transport owns timeout/backoff/retries.

    The optional line is rendered after the deterministic report, so it must
    not override ``models.llm_timeout``/``llm_total_budget``/``llm_max_retries``
    with a local constant (audit 2026-12-05 §3).
    """
    order = _order(status=OrderStatus.EXECUTING)
    llm = FakeLLM(_json_reply("Принял."))
    await reaction.react_to_outcome(
        FakeBot(), order, reaction.OUTCOME_STARTED, llm=llm,
        composer=FakeComposer())
    assert llm.calls[0]["deadline"] is None
    assert llm.calls[0]["max_attempts"] is None


@pytest.mark.asyncio
async def test_model_receives_only_structured_payload_not_user_text():
    order = _order(status=OrderStatus.EXECUTING)
    llm = FakeLLM(_json_reply("Принял."))
    await reaction.react_to_outcome(
        FakeBot(), order, reaction.OUTCOME_STARTED, llm=llm,
        composer=FakeComposer())
    user_content = llm.calls[0]["messages"][1]["content"]
    payload = json.loads(user_content)
    assert set(payload) <= {"kind", "product", "status", "amount_label",
                            "duration_label"}
    assert "query" not in user_content and "message" not in payload


# ---------------------------------------------------------------------------
# Fact integrity (deterministic validation, no semantic regexes)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_invented_number_is_rejected_and_nothing_is_sent():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    llm = FakeLLM(_json_reply("Купил за 999 ★, отличная сделка."))
    bot = FakeBot()

    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())

    assert result.sent is False
    assert result.text == ""
    assert result.reason == "untrusted_amount"
    assert bot.sent == []


@pytest.mark.asyncio
async def test_trusted_amount_is_allowed():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    llm = FakeLLM(_json_reply("Списано 200 ★."))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is True
    assert bot.sent[0]["text"] == "Списано 200 ★."


def test_legacy_star_glyph_is_still_a_trusted_money_marker():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply("Списано 200 ⭐.", facts) == ""


@pytest.mark.asyncio
async def test_duration_number_cannot_stand_in_for_the_paid_amount():
    """F1 regression: 24 is the duration, not the 200 ★ amount."""
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert facts.amount_numbers() == {"200"}
    assert "24" in facts.context_numbers()
    assert reaction.validate_reply("Списано 24 ★.", facts) == \
        "untrusted_amount"

    llm = FakeLLM(_json_reply("Списано 24 ★."))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == "untrusted_amount"
    assert bot.sent == []


def test_duration_number_outside_money_role_stays_allowed():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply("Действует 24 часа.", facts) == ""
    assert reaction.validate_reply("Списано 200 ★, действует 24 часа.",
                                   facts) == ""
    assert reaction.validate_reply("Списано 24 ★, действует 24 часа.",
                                   facts) == "untrusted_amount"


def test_word_form_amount_is_normalised_by_role():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    # Correct word-form sum normalises to the trusted 200.
    assert reaction.validate_reply("Списано двести звёзд.", facts) == ""
    # The word-form duration used as money is still rejected.
    assert reaction.validate_reply("Списано двадцать четыре звезды.",
                                   facts) == "untrusted_amount"
    # Word-form duration in its own role is valid.
    assert reaction.validate_reply("Действует двадцать четыре часа.",
                                   facts) == ""
    # A word-form amount without a money marker is still a standalone numeric
    # claim when it is clause-final; the normalised value must match the
    # trusted labels.  Trusted 200 is accepted, a duration value used as the
    # sum is not (24 follows no time unit here).
    assert reaction.validate_reply("Списано двести.", facts) == ""
    assert reaction.validate_reply("Списано двадцать четыре.", facts) == \
        "untrusted_number"
    assert reaction.validate_reply("Списано двести пятьдесят.", facts) == \
        "untrusted_number"


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [
    # F1-LIMITBASIS-r2: the numeral is followed by another phrase/emoji.
    "Списано двести пятьдесят 🙂",
    "Списано двести пятьдесят, спасибо.",
    "Списано двести пятьдесят — спасибо.",
    "Списано двести пятьдесят (спасибо).",
    "Списано двести пятьдесят. Спасибо!",
    "Списано двести пятьдесят. Всё готово.",
    "Списано двести пятьдесят, но это дорого.",
    "Списано двести пятьдесят, долларов.",
    "Списано двести пятьдесят (долларов).",
    # Previous word-only forms.
    "Списано двести пятьдесят.",
    "Списано двести пятьдесят",
    "Списано двести пятьдесят долларов.",
    "Списано двести пятьдесят долларов",
    "Списано двадцать четыре.",
    "Списано двести пятьдесят звёзд.",
    "Списано двести пятьдесят рублей.",
    # Digit / sign / fraction / link forms.
    "Списано 250.",
    "Списано 250 ★.",
    "Списано 24.",
    "Списано 24 ★.",
    "Списано -200.",
    "Списано 200 с половиной.",
    "См. example.com",
])
async def test_wrong_numeric_form_is_not_sent_end_to_end(reply):
    """F1 invariant: an untrusted numeric claim never reaches the chat.

    Runs through the real ``react_to_outcome`` route (composer + transport
    fake + bot fake).  A claim is judged inside its own clause, so a trailing
    emoji, comma, dash, bracket or next sentence cannot turn a wrong sum into
    ordinary speech.
    """
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    llm = FakeLLM(_json_reply(reply))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason in ("untrusted_number", "untrusted_amount",
                            "untrusted_link")
    assert result.text == ""
    assert bot.sent == []


@pytest.mark.parametrize("reply", [
    "Один момент, всё готово.",
    "Одно место осталось.",
    "Сто раз спасибо!",
    "Тысяча извинений.",
    "Ноль проблем.",
    "Держи, всё на месте.",
    "Спасибо, что выбрал нас!",
])
def test_free_personality_speech_is_not_treated_as_a_numeric_claim(reply):
    """Ordinary speech numerals are not financial facts.

    The model already receives structured server facts; the validator must
    guard explicit money syntax, not attempt to parse every word of a free
    reaction.
    """
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [
    "Один момент, всё готово.",
    "Одно место осталось.",
    "Сто раз спасибо!",
    "Тысяча извинений.",
    "Ноль проблем.",
    "Держи, всё на месте.",
    "Спасибо, что выбрал нас!",
    "Подожди минуту.",
    "Спасибо, сто раз выручил.",
])
async def test_free_speech_and_idiom_is_sent_end_to_end(reply):
    """The idiom exception: a quantifier word is ordinary speech.

    These are the explicitly allowed exception to the numeric-claim invariant;
    the rest of the free reaction path stays intact.
    """
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    llm = FakeLLM(_json_reply(reply))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is True
    assert bot.sent[0]["text"] == reply


@pytest.mark.parametrize("reply", [
    "Списано триста звёзд.",
    "Списано двести с половиной.",
    "Списано минус двести ★.",
    "Списано двести с четвертью.",
])
def test_explicit_money_claim_is_still_rejected(reply):
    """The narrowed guard keeps blocking explicit money/amount claims."""
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == "untrusted_amount"


@pytest.mark.parametrize("reply", [
    "Списано -200 ★.",
    "Списано −200 ★.",
    "Списано –200 ★.",
    "Списано минус 200 ★.",
    "Списано минус двести ★.",
    "Списано 200 с половиной ★.",
    "Списано двести с половиной ★.",
    "Списано 200,5 ★.",
    "Списано 200.5 ★.",
    "Списано 200 с четвертью ★.",
    "Списано 200 целых 5 десятых ★.",
    "Списано 200 ★ (минус).",
])
def test_signed_or_fractional_amount_is_rejected(reply):
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == "untrusted_amount"


def test_positive_and_zero_fraction_equivalent_amount_is_allowed():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply("Списано +200 ★.", facts) == ""
    assert reaction.validate_reply("Списано 200,0 ★.", facts) == ""
    assert reaction.validate_reply("Списано 200.00 ★.", facts) == ""


@pytest.mark.parametrize("reply", [
    "Списано -200.",
    "Списано −200.",
    "Списано –200.",
    "Списано минус 200.",
    "Списано 200 с половиной.",
    "Списано двести с половиной.",
    "Списано 200 с четвертью.",
    "Списано 200 ★ с половиной.",
    "Списано 200 ★,5.",
    "Списано 200 ★ ,5.",
    "Списано 200 целых 5 десятых.",
    "−200",
    "–200",
    "минус 200",
    "200 с половиной",
    "двести с половиной",
    "200 с четвертью",
])
def test_sign_or_fraction_without_marker_is_rejected(reply):
    """F1-r3a: sign/fraction is one numeric value even without a marker."""
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) in (
        "untrusted_amount", "untrusted_number")


@pytest.mark.parametrize("reply", [
    "Списано +200.",
    "Списано 200,0.",
    "Списано 200.00.",
    "Списано 200 ★.",
    "Списано 200.",
    "Действует 24 часа.",
    "Списано 200, действует 24 часа.",
    "Списано 200 ★, 24 часа.",
])
def test_plain_or_zero_fraction_without_marker_is_allowed(reply):
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == ""


@pytest.mark.parametrize("reply", [
    "См. example.com",
    "См. evil.ru",
    "См. www.evil.com",
    "См. //evil.com",
    "См. tg://resolve?domain=x",
    "См. http://evil.com",
    "См. 127.0.0.1",
])
def test_link_and_host_syntax_is_rejected(reply):
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == "untrusted_link"


@pytest.mark.asyncio
@pytest.mark.parametrize("reply,reason", [
    ("Списано -200 ★.", "untrusted_amount"),
    ("Списано двести с половиной ★.", "untrusted_amount"),
    ("См. example.com", "untrusted_link"),
])
async def test_sign_fraction_and_link_are_not_sent_end_to_end(reply, reason):
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    llm = FakeLLM(_json_reply(reply))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == reason
    assert bot.sent == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [
    "Списано -200.",
    "Списано минус 200.",
    "Списано 200 с половиной.",
    "Списано двести с половиной.",
    "Списано 200 с четвертью.",
    "Списано 200 ★ с половиной.",
    "−200",
    "минус 200",
    "200 с половиной",
])
async def test_sign_or_fraction_without_marker_is_not_sent_end_to_end(reply):
    """F1-r3a end-to-end: the tampered amount must never reach the chat."""
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    llm = FakeLLM(_json_reply(reply))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason in ("untrusted_amount", "untrusted_number")
    assert bot.sent == []


@pytest.mark.parametrize("reply", [
    "См. яндекс.рф",
    "См. президент.рф",
    "См. Яндекс.РФ",
    "яндекс.рф",
])
def test_unicode_idn_domain_is_rejected(reply):
    """F2-r3a: a bare Unicode/IDN host is still a clickable link."""
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply(reply, facts) == "untrusted_link"


@pytest.mark.asyncio
async def test_unicode_idn_domain_is_not_sent_end_to_end():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, duration=86400, tier_label="24 часа",
                   payment=_paid(200))
    llm = FakeLLM(_json_reply("См. яндекс.рф"))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == "untrusted_link"
    assert bot.sent == []


@pytest.mark.parametrize("reply", [
    "т.е. всё готово.",
    "и т.д.",
    "Цена 200.50.",
    "Версия 2.58.308.",
])
def test_abbreviation_and_version_are_not_links(reply):
    assert reaction._contains_link(reply) is False


def test_money_marker_without_number_is_not_a_numeric_claim():
    order = _order(product=ProductKey.PERSONALITY, status=OrderStatus.PAID,
                   price=200, payment=_paid(200))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert reaction.validate_reply("Списано ★.", facts) == ""


def test_free_purchase_can_say_stars_were_not_charged():
    order = _order(product=ProductKey.PERSONALITY,
                   status=OrderStatus.AUTHORIZED_UNPAID, price=0,
                   duration=86400, tier_label="24 часа")
    facts = reaction.facts_for_order(order, reaction.OUTCOME_PURCHASED)
    assert facts.amount_label == "Бесплатно"
    assert reaction.validate_reply(
        "Звёзды не списаны, действует 24 часа.", facts) == ""


@pytest.mark.asyncio
async def test_refund_attention_cannot_promise_or_invent_an_amount():
    order = _order(status=OrderStatus.FAILED,
                   financial=FinancialState.REFUND_ATTENTION,
                   price=50, payment=_paid(50))
    llm = FakeLLM(_json_reply("Верну 50 ★ сегодня."))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_REFUND_ATTENTION, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason in ("untrusted_number", "untrusted_amount")
    assert bot.sent == []


# ---------------------------------------------------------------------------
# Fail-open, no degraded text
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_llm_failure_sends_no_reaction():
    order = _order(status=OrderStatus.EXECUTING)
    llm = FakeLLM(RuntimeError("provider down"))
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_STARTED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == "llm_unavailable"
    assert bot.sent == []


@pytest.mark.asyncio
async def test_missing_llm_sends_no_reaction():
    order = _order(status=OrderStatus.EXECUTING)
    bot = FakeBot()
    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_STARTED, llm=None,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == "llm_unavailable"
    assert bot.sent == []


@pytest.mark.asyncio
async def test_invalid_json_sends_no_reaction():
    order = _order(status=OrderStatus.EXECUTING)
    llm = FakeLLM("не json")
    result = await reaction.react_to_outcome(
        FakeBot(), order, reaction.OUTCOME_STARTED, llm=llm,
        composer=FakeComposer())
    assert result.sent is False
    assert result.reason == "bad_response"


@pytest.mark.asyncio
async def test_panel_purchase_hook_only_calls_the_contour_after_confirmation(
        monkeypatch):
    from handlers import shop_panel as panel_handler

    calls = []

    async def fake_react(bot, order, kind, *, llm, composer=None):
        calls.append((order.order_id, kind, llm))
        return reaction.OutcomeReaction(sent=True, text="ок")

    monkeypatch.setattr(
        panel_handler.outcome_reaction, "react_to_outcome", fake_react)
    monkeypatch.setattr(panel_handler, "_natural_llm", object())
    bot = FakeBot()

    await panel_handler._react_to_purchase(
        bot, _order(status=OrderStatus.AWAITING_PAYMENT, price=50))
    assert calls == []

    paid = _order(status=OrderStatus.PAID, price=50, payment=_paid(50))
    await panel_handler._react_to_purchase(bot, paid)
    assert calls and calls[0][0] == paid.order_id
    assert calls[0][1] == reaction.OUTCOME_PURCHASED


def test_delivery_kind_never_claims_completion_for_an_active_session():
    from services.shop_execution import ShopOrderExecuteWorker

    assert ShopOrderExecuteWorker._delivery_outcome_kind(
        _order(product=ProductKey.PERSONALITY,
               status=OrderStatus.DELIVERED)) == ""
    assert ShopOrderExecuteWorker._delivery_outcome_kind(
        _order(product=ProductKey.AVATAR,
               status=OrderStatus.DELIVERED)) == ""
    assert ShopOrderExecuteWorker._delivery_outcome_kind(
        _order(product=ProductKey.TASK,
               status=OrderStatus.DELIVERED)) == reaction.OUTCOME_COMPLETED
    assert ShopOrderExecuteWorker._delivery_outcome_kind(
        _order(product=ProductKey.IMAGE_GENERATION,
               status=OrderStatus.DELIVERED)) == reaction.OUTCOME_COMPLETED


@pytest.mark.asyncio
async def test_worker_close_cancels_pending_outcome_reactions():
    from services.shop_execution import ShopOrderExecuteWorker

    async def never() -> None:
        await asyncio.Event().wait()

    task = asyncio.create_task(never())
    worker = object.__new__(ShopOrderExecuteWorker)
    worker._outcome_tasks = {task}
    worker.close()
    await asyncio.sleep(0)
    assert worker._outcome_tasks == set()
    assert task.cancelled()


@pytest.mark.asyncio
async def test_worker_notifier_schedules_every_outcome_kind():
    from services.shop_execution import ShopOrderExecuteWorker

    seen = []

    async def notifier(order, kind):
        seen.append((order.order_id, kind))

    worker = object.__new__(ShopOrderExecuteWorker)
    worker._outcome_notifier = notifier
    worker._outcome_tasks = set()
    order = _order(status=OrderStatus.EXECUTING)
    for kind in (reaction.OUTCOME_STARTED, reaction.OUTCOME_COMPLETED,
                 reaction.OUTCOME_REFUND_ATTENTION):
        worker._notify_outcome(order, kind)
    await worker.flush_outcome_notifications()
    assert seen == [(order.order_id, reaction.OUTCOME_STARTED),
                    (order.order_id, reaction.OUTCOME_COMPLETED),
                    (order.order_id, reaction.OUTCOME_REFUND_ATTENTION)]


def test_purchase_confirmed_only_after_payment_or_free_authorization():
    assert not reaction.purchase_confirmed(
        _order(status=OrderStatus.AWAITING_PAYMENT, price=50))
    assert reaction.purchase_confirmed(
        _order(status=OrderStatus.AUTHORIZED_UNPAID, price=0))
    assert reaction.purchase_confirmed(
        _order(status=OrderStatus.PAID, price=50, payment=_paid(50)))
