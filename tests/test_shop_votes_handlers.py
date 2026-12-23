"""EPIC-LIVING-PERSONALITY §7.1-§7.3 — транспортный слой handlers/shop_votes.

Проверяем реальные entrypoints (без aiogram dispatcher): команду/свободный
текст, inline-кнопки, ответы нативного опроса и событийное правило. Сервисы
подменены заглушками: здесь проверяется транспорт, а не бизнес-логика.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from aiogram.dispatcher.event.bases import UNHANDLED

from handlers import shop_votes as hv


class FakeMessage:
    def __init__(self, *, chat_id=-1005778012842, user_id=7001,
                 text="", reply_to=None):
        self.chat = SimpleNamespace(id=chat_id)
        self.from_user = SimpleNamespace(id=user_id, is_bot=False)
        self.text = text
        self.message_id = 10
        self.reply_to_message = reply_to
        self.replies = []
        self.edits = []
        message = self

        class _Bot:
            id = 4242

            async def get_chat_member(self, chat, uid):
                return SimpleNamespace(status="member", is_member=True)

            async def send_message(self, **kwargs):
                message.replies.append((str(kwargs.get("text") or ""), kwargs))
                return SimpleNamespace(message_id=900 + len(message.replies))

            async def edit_message_text(self, **kwargs):
                message.edits.append(dict(kwargs))
                return True

            async def me(self):
                return SimpleNamespace(id=self.id, username="test_bot",
                                       first_name="Бот")

        self.bot = _Bot()

    async def reply(self, text, **kwargs):
        self.replies.append((text, kwargs))
        return SimpleNamespace(message_id=900 + len(self.replies))

    async def edit_reply_markup(self, **kwargs):
        self.edited = kwargs


class FakeCallback:
    def __init__(self, data, *, user_id=7001, chat_id=-1005778012842):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.message = FakeMessage(chat_id=chat_id, user_id=user_id)
        self.answers = []

    async def answer(self, text="", **kwargs):
        self.answers.append((text, kwargs))


class StubIntake:
    def __init__(self, outcome=None):
        self.outcome = outcome
        self.calls = []
        self.prompts = {}
        self.store = SimpleNamespace(update_session=self._update)

    def _update(self, *args, **kwargs):
        self.calls.append(("update", args, kwargs))
        return True

    async def describe(self, **kwargs):
        self.calls.append(("describe", kwargs))
        return self.outcome

    async def confirm(self, **kwargs):
        self.calls.append(("confirm", kwargs))
        return self.outcome

    async def cancel(self, **kwargs):
        self.calls.append(("cancel", kwargs))
        return self.outcome

    async def begin_edit(self, **kwargs):
        self.calls.append(("begin_edit", kwargs))
        return self.outcome

    async def continue_reply(self, **kwargs):
        self.calls.append(("continue_reply", kwargs))
        return self.outcome

    async def set_prompt_message(self, session_id, message_id):
        self.prompts[session_id] = message_id

    def session_view(self, **kwargs):
        return self.outcome


class StubLifecycle:
    def __init__(self, *, ok=True, reason="", vote_status=""):
        self.ok = ok
        self.reason = reason
        self.vote_status = vote_status
        self.calls = []

    def vote_status_for_order(self, order_id):
        self.calls.append(("status", order_id))
        return self.vote_status

    async def cancel(self, vote_id, *, actor_user_id):
        self.calls.append(("cancel", vote_id, actor_user_id))
        return SimpleNamespace(ok=self.ok, reason=self.reason)

    def record_ballot(self, poll_id, *, user_id, option_ids, update_order):
        self.calls.append(("ballot", poll_id, user_id, tuple(option_ids)))
        return True

    def record_poll_closed(self, poll_id, *, native_total):
        self.calls.append(("closed", poll_id, native_total))
        return True

    async def handle_message(self, *, chat_id, user_id, message_id,
                             media_kind=None):
        self.calls.append(("rule", chat_id, user_id, message_id, media_kind))
        return True


def _outcome(status, **kwargs):
    from services.shop_moderation_intake import IntakeOutcome
    return IntakeOutcome(status, **kwargs)


@pytest.fixture(autouse=True)
def _reset():
    hv.setup_shop_votes(intake=None, lifecycle=None)
    yield
    hv.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_shop_command_routes_free_text_to_semantic_intake():
    intake = StubIntake(_outcome("preview", session_id="s1",
                                 text="Предложение", preview={}))
    hv.setup_shop_votes(intake=intake, lifecycle=None)
    message = FakeMessage(text="/shop buy moderation заткнуть Лёху на день")
    handled = await hv.handle_shop_command(
        message, ["moderation", "заткнуть", "Лёху", "на", "день"])
    assert handled is True
    call = intake.calls[0]
    assert call[0] == "describe"
    assert call[1]["product_key"] == "moderation"
    assert "заткнуть Лёху" in call[1]["text"]
    text, kwargs = message.replies[0]
    assert text == "Предложение"
    assert kwargs["reply_markup"] is not None
    # Не технический товар — прежний путь не перехватывается.
    assert await hv.handle_shop_command(FakeMessage(), ["personality"]) is False


@pytest.mark.asyncio
async def test_clarification_sets_prompt_for_reply_continuation():
    intake = StubIntake(_outcome("clarification", session_id="s2",
                                 question="Ответьте на сообщение участника"))
    hv.setup_shop_votes(intake=intake, lifecycle=None)
    message = FakeMessage()
    await hv.handle_shop_command(message, ["модерация", "заткнуть"])
    assert message.replies[0][0] == "Ответьте на сообщение участника"
    assert intake.prompts["s2"] >= 901


@pytest.mark.asyncio
async def test_cancel_callback_is_owner_only_and_private():
    lifecycle = StubLifecycle(ok=False, reason="not_owner")
    hv.setup_shop_votes(intake=None, lifecycle=lifecycle)
    stranger = FakeCallback("shopmod:cancel:v1", user_id=9999)
    await hv.shopmod_callback(stranger)
    assert lifecycle.calls[0][2] == 9999
    assert "только покупатель" in stranger.answers[0][0]
    assert stranger.answers[0][1].get("show_alert") is True

    lifecycle.ok = True
    owner = FakeCallback("shopmod:cancel:v1", user_id=7001)
    await hv.shopmod_callback(owner)
    assert owner.answers[0][0] == "Предложение отменено."


@pytest.mark.asyncio
async def test_confirm_cancel_edit_callbacks_go_through_intake():
    hv.setup_shop_votes(
        intake=StubIntake(_outcome("purchased", session_id="s3",
                                   order_id="o1", text="Ожидаю оплату.")),
        lifecycle=None)
    ok = FakeCallback("shopmod:ok:s3")
    await hv.shopmod_callback(ok)
    assert ok.answers[0][0] == "Ожидаю оплату."

    hv.setup_shop_votes(
        intake=StubIntake(_outcome("cancelled", session_id="s3",
                                   text="Отменено.")),
        lifecycle=None)
    no = FakeCallback("shopmod:no:s3")
    await hv.shopmod_callback(no)
    assert no.answers[0][0] == "Отменено."

    intake = StubIntake(_outcome("clarification", session_id="s3",
                                 question="Опишите заново"))
    hv.setup_shop_votes(intake=intake, lifecycle=None)
    edit = FakeCallback("shopmod:edit:s3")
    await hv.shopmod_callback(edit)
    assert any(call[0] == "begin_edit" for call in intake.calls)
    assert edit.message.replies[0][0].startswith("Опиши действие заново")


@pytest.mark.asyncio
async def test_legacy_confirm_passes_material_fingerprint():
    intake = StubIntake(_outcome("purchased", session_id="s3",
                                 order_id="o1", text="Ожидаю оплату."))
    hv.setup_shop_votes(intake=intake, lifecycle=None)
    callback = FakeCallback("shopmod:ok:s3:deadbeef1234")
    await hv.shopmod_callback(callback)
    assert intake.calls[0][0] == "confirm"
    assert intake.calls[0][1]["expected_fingerprint"] == "deadbeef1234"


@pytest.mark.asyncio
async def test_poll_answer_and_closed_update_are_durable():
    lifecycle = StubLifecycle()
    hv.setup_shop_votes(intake=None, lifecycle=lifecycle)
    await hv.shop_vote_answer(SimpleNamespace(
        poll_id="p1", user=SimpleNamespace(id=11), option_ids=[0],
        voter_chat=None))
    assert lifecycle.calls[0][0] == "ballot"
    assert lifecycle.calls[0][1] == "p1"
    # Голос от имени чата/канала не принимается.
    await hv.shop_vote_answer(SimpleNamespace(
        poll_id="p1", user=None, option_ids=[0],
        voter_chat=SimpleNamespace(id=-100)))
    assert len(lifecycle.calls) == 1
    await hv.shop_vote_closed(SimpleNamespace(
        id="p1", is_closed=True, total_voter_count=3))
    assert lifecycle.calls[-1] == ("closed", "p1", 3)
    # Открытый poll update не фиксируется как итог.
    await hv.shop_vote_closed(SimpleNamespace(
        id="p1", is_closed=False, total_voter_count=1))
    assert lifecycle.calls[-1][0] == "closed"


@pytest.mark.asyncio
async def test_message_observer_continues_prompt_and_rules_without_consuming():
    intake = StubIntake(_outcome("preview", session_id="s4",
                                 text="Предложение", preview={}))
    lifecycle = StubLifecycle()
    hv.setup_shop_votes(intake=intake, lifecycle=lifecycle)
    prompt = SimpleNamespace(message_id=77, from_user=SimpleNamespace(id=42))
    message = FakeMessage(text="на два часа", reply_to=prompt)
    result = await hv.shop_vote_message(message)
    assert result is None            # уточнение потреблено
    assert intake.calls[0][0] == "continue_reply"
    assert message.replies[0][0] == "Предложение"

    plain = FakeMessage(text="обычная реплика")
    result = await hv.shop_vote_message(plain)
    assert result is UNHANDLED
    assert lifecycle.calls[-1][0] == "rule"


def test_web_order_status_prefers_active_vote_status():
    from services.shop_catalog import ProductKey
    from services.shop_orders import FinancialState, OrderStatus
    from web.api import shop as api

    lifecycle = StubLifecycle(vote_status="vote_open")
    hv.setup_shop_votes(intake=None, lifecycle=lifecycle)
    order = SimpleNamespace(order_id="o1", product_key=ProductKey.MODERATION,
                            status=OrderStatus.EXECUTING,
                            financial_state=FinancialState.NONE,
                            payment=None, refund=None)
    assert api._order_display_status(order, []) == "vote_open"
    assert lifecycle.calls[-1] == ("status", "o1")
    # Оплата ещё не началась — голосование не подменяет статус оплаты.
    pending = SimpleNamespace(order_id="o1",
                              product_key=ProductKey.MODERATION,
                              status=OrderStatus.AWAITING_PAYMENT,
                              financial_state=FinancialState.AWAITING_PAYMENT,
                              payment=None, refund=None)
    assert api._order_display_status(pending, []) == "awaiting_payment"


def test_web_refund_state_comes_from_financial_state():
    from services.shop_orders import FinancialState, OrderStatus
    from web.api import shop as api

    pending = SimpleNamespace(financial_state=FinancialState.REFUND_PENDING,
                              refund=None, status=OrderStatus.EXECUTING)
    assert api._refund_state(pending, []) == "pending"
    attention = SimpleNamespace(financial_state=FinancialState.STARS_PAID,
                                refund=None, status=OrderStatus.FAILED)
    # failed-статус сам по себе НЕ означает attention-возврат.
    assert api._refund_state(attention, []) == "none"
    attention = SimpleNamespace(
        financial_state=FinancialState.REFUND_ATTENTION,
        refund=None, status=OrderStatus.FAILED)
    assert api._refund_state(attention, []) == "attention"
