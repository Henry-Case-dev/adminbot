"""Regression checks at the background scheduler and post-L1 cancel boundaries."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from aiogram import Bot

from handlers import shop_panel, shop_service_cancel
from services import managed_directives as md, shop_task_effect
from services.shop_orders import FinancialState, OrderStatus
from tests.support.grant_clock import install_grant_clock, restore_grant_clock
from tests.support.virtual_telegram_sim import VirtualTelegramSession
from tests.support.vote_simulation import BOT_TOKEN
from tests.test_shop_cancel_intent import FakeMessage, _cancel_plan
from tests.test_shop_personality_task_effects import (
    BUYER, BUYER2, CHAT, CHAT2, NOW, Stack, _directive_id, _make_task,
    _task_plan, _worker_stack, settings_values,
)


@pytest.mark.asyncio
@pytest.mark.parametrize('oversleep', [0, 1])
@pytest.mark.parametrize('kind', ['calendar', 'interval'])
async def test_calendar_scheduler_restart_before_inclusive_end(tmp_path, monkeypatch, oversleep, kind):
    tomorrow = NOW.replace(hour=12, minute=0, second=0) + timedelta(days=1)
    first = int(tomorrow.timestamp())
    slots = [first, first + 86400, first + 172800]
    plan = _task_plan(
        steps=[{'action': 'deliver', 'text': 'Обед'}], limits={'max_runs': 3},
        trigger={'kind': 'calendar', 'freq': 'daily', 'tz': 'UTC', 'at': '12:00',
                 'anchor_date': tomorrow.date().isoformat(),
                 'until': slots[-1], 'misfire': 'skip'})
    if kind == 'interval':
        first = int(NOW.timestamp()) + 120
        slots = [first, first + 120, first + 240]
        plan.update(starts_at=first, expires_at=slots[-1], trigger={
            'kind': 'interval', 'every': 120, 'until': slots[-1], 'misfire': 'merge'})
    clock = {'now': NOW.timestamp()}
    session = VirtualTelegramSession(chat_id=CHAT, owner_id=None, member_count=3,
                                     strict=True, clock=clock)
    bot = Bot(BOT_TOKEN, session=session)
    sent_at = []

    async def sender(chat_id, text, reply_to):
        message = await bot.send_message(chat_id, text)
        sent_at.append(clock['now'])
        return message.message_id

    # Drive the scheduler's actual requested sleeps. Skip quiet hours only
    # after polling past the previous slot, never across the deadline.
    async def wait_for(waiter, timeout):
        if asyncio.current_task() is not md._scheduler_task:
            return await asyncio.wait_for(waiter, timeout)
        waiter.close()
        now = clock['now']
        if now >= stop_after:
            md._scheduler_stop.set()
            return
        assert timeout > 0
        if slots[0] + 1 <= now < slots[1] - 6:
            clock['now'] = slots[1] - 5.75
        else:
            clock['now'] += timeout + (oversleep if now == slots[-1] - 1 else 0)
        raise asyncio.TimeoutError

    stack = await Stack(tmp_path).init()
    install_grant_clock(clock)
    try:
        _, _, ref = await _make_task(stack, plan)
        monkeypatch.setattr(md, 'time', SimpleNamespace(time=lambda: clock['now']))
        monkeypatch.setattr(md, 'asyncio', SimpleNamespace(**{**vars(asyncio), 'wait_for': wait_for}))
        for start, stop_after in [(first - 1, slots[1] + 1),
                                  (slots[-1] - 1, slots[-1] + 5),
                                  (slots[-1] + 10, slots[-1] + 15)]:
            clock['now'] = start
            executor = md.build_tool_executor(None, bot, sender=sender, db=stack.db)
            assert md.start_scheduler(stack.db, executor=executor)
            await asyncio.wait_for(md._scheduler_task, timeout=10)
            await md.stop_scheduler()
        expected = slots[:-1] if oversleep else slots
        print(kind, slots, 'oversleep', oversleep, 'sent', sent_at)
        assert len(session.messages) == len(expected)
        assert [int(t) for t in sent_at] == expected
        assert [(m['chat_id'], m['text']) for m in session.messages] == [(CHAT, 'Обед')] * len(expected)
        row = await md.get_directive(stack.db, _directive_id(ref))
        assert row.expires_at == slots[-1] and row.next_due_at is None
        assert row.state == (md.STATE_EXPIRED if oversleep else md.STATE_COMPLETED)
    finally:
        await md.stop_scheduler()
        restore_grant_clock()
        await session.close()
        await stack.aclose()


@pytest.mark.asyncio
async def test_unreadable_paid_task_cannot_select_another(tmp_path, monkeypatch):
    stack = await Stack(tmp_path, values=settings_values(task=25)).init()
    monkeypatch.setattr(shop_panel, '_panel_service', stack.service)
    effect = shop_task_effect.TaskEffect(db=stack.db, now_fn=lambda: NOW)
    monkeypatch.setattr(shop_task_effect, '_DEFAULT_EFFECT', effect)
    try:
        orders = []
        for text in ('Обед', 'Прогулка'):
            plan = _task_plan(steps=[{'action': 'deliver', 'text': text}],
                              trigger={'kind': 'at', 'at': int(NOW.timestamp()) + 600})
            order, _, ref = await _make_task(stack, plan)
            orders.append(stack.orders.attach_execution_ref(
                order.order_id, expected_version=order.version,
                execution_ref=ref, idempotency_key='pending'))
        target, other = orders
        key = _directive_id(target.execution_ref)
        read = md.get_directive

        async def fail_one(db, directive_id):
            if directive_id == key:
                raise OSError('read failed')
            return await read(db, directive_id)

        async def cancel(user=BUYER, chat=CHAT, addressed=False):
            message = FakeMessage('Отмени обед' if addressed else 'Отмени поручение',
                                  user_id=user, chat_id=chat, bot=stack.bot)
            plan = _cancel_plan('task', cancel_target={'obligation_id': key} if addressed else {})
            before = len(stack.bot.sent)
            assert await shop_service_cancel.execute_service_request(plan, message)
            assert len(stack.bot.sent) == before + 1
            reply = stack.bot.sent[-1]
            assert int(reply["chat_id"]) == int(user)
            print(user, chat, message.text, reply["text"])
            return reply["text"]

        with monkeypatch.context() as fault:
            fault.setattr(md, 'get_directive', fail_one)
            answer = await cancel()
            assert await cancel(addressed=True) == answer
        with monkeypatch.context() as fault:
            def unreadable_orders(user):
                raise OSError('order store unavailable')

            fault.setattr(stack.orders, 'list_by_user', unreadable_orders)
            assert await cancel() == answer
        for order in orders:
            assert (await read(stack.db, _directive_id(order.execution_ref))).state == md.STATE_ACTIVE
            assert stack.store.get(order.order_id) == order
            assert order.financial_state == FinancialState.STARS_PAID
        assert 'Попробуй' in answer
        assert 'Уточни' in await cancel()
        assert 'нет' in await cancel(user=BUYER2, addressed=True)
        assert 'нет' in await cancel(chat=CHAT2, addressed=True)
        assert (await read(stack.db, key)).state == md.STATE_ACTIVE
        assert await cancel(addressed=True) == 'Поручение остановлено.'
        assert (await read(stack.db, key)).state == md.STATE_CANCELLED
        _, _, worker = await _worker_stack(stack)
        try:
            await worker.settle_task_orders()
            assert not await worker.settle_task_orders()
            stored = stack.store.get(target.order_id)
            assert stored.status == OrderStatus.FAILED
            assert stored.financial_state == FinancialState.REFUND_PENDING
            assert stack.store.get(other.order_id) == other
            assert (await read(stack.db, _directive_id(other.execution_ref))).state == md.STATE_ACTIVE
        finally:
            worker.close()
    finally:
        await stack.aclose()
