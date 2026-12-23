"""VIRTUAL-SEMANTIC-01 / P3 — a model ref must not beat the user's target.

Independent P3 review ``evidence/virtual-semantic-p3-review/REVIEW.md`` (F1):
the required phrase «Бот, снова разреши @u6003 отправлять медиа» passed on one
real-L1 shape but failed on another.  In ``journey14`` the real L1 planner
returned ``target_username=null``, ``target_ref="#6003"``,
``target_label="Сергей"``, and the specialized intake parse returned the
invented ``target_ref="p20"`` with ``target_mention="Сергея"``.  ``p20`` was a
real roster handle of a *former* participant, so the checkout reported
«Этот участник сейчас не в чате» (``target_not_member``) although 6003 was a
current member: no preview, no order, no invoice.

Two owning mechanisms are covered here with the exact recorded payloads:

* ``_materialize_target`` now reads the @username the user actually typed (an
  exact identity key, not a phrase) and resolves it through the same canonical
  directory, so a model-chosen roster ref cannot name a different person;
* ``_has_explicit_target`` only treats a ref as evidence when it is a real
  roster handle, so an invented ref no longer suppresses the first semantic
  read (L1) of the same message.

The negative case proves a truly unknown typed username still asks and never
creates an order/invoice.  Whole-media absorption, the primary P3 plan and the
P2 control have their own suites (``test_moderation_media_allow_filter_01.py``,
``test_moderation_media_condition_01.py``) and are re-run together with this
file; this file does not duplicate them.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import action_grants as grants
from services import addressee_resolution as addressees
from services import effect_authority
from services import obligation_model as obligations
from services import shop_grants
from services import shop_panel as panel
from services import shop_moderation_intent as mi
from services.shop_moderation_intake import _grounded_fresh_target
from services.database import DatabaseService
from services.direct_l1 import parse_l1_plan
from tests.test_moderation_natural_target_resolution import LightWorkerDb
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    FakeBot,
    FakeLLM,
    _close,
    _stack,
)
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    FakeMessage,
    _INTAKE_STORES,
    make_intake,
    make_stack,
)

P3_TEXT = "Бот, снова разреши @u6003 отправлять медиа"
TARGET = 6003
LEFT_USER = 999001

#: The exact specialized-intake payload recorded for journey14
#: (``evidence/virtual-semantic-p3-fixed/attempts/journey14/llm_raw.json``,
#: ``purpose=shop_moderation_intent``).
JOURNEY14_INTAKE_PAYLOAD = json.dumps({
    "capability": "media_allow", "duration_seconds": None,
    "indefinite": False, "cadence": None, "match_media": None,
    "effect_duration_seconds": None, "schedule": None,
    "target_ref": "p20", "target_username": None,
    "target_mention": "Сергея", "reason": None,
    "needs_clarification": False, "question": None,
})

#: The exact L1 ``service_params`` recorded for journey14.
JOURNEY14_L1_PARAMS = {
    "action": "unmute", "duration_seconds": None,
    "target_username": None, "target_label": "Сергей",
    "target_ref": "#6003", "relation": "new", "indefinite": False,
    "match_media": "media",
}


def _rows(*, exact_name=False):
    """20 identities so a model-invented ``p20`` collides with a real handle.

    ``p7`` is member 6003; ``p20`` is a known *former* participant.  This is
    the collision the live run hit: the invented ref was resolvable but named
    the wrong (absent) person.
    """
    target_name = "Сергей" if exact_name else "Сергей Орлов"
    rows = [{"user_id": 800000 + i, "first_name": f"F{i}", "last_name": "X",
             "username": f"f{i}", "membership_status": "member"}
            for i in range(1, 7)]
    rows.append({"user_id": TARGET, "first_name": "Сергей",
                 "last_name": ("" if exact_name else "Орлов"),
                 "username": "u6003", "membership_status": "member"})
    rows += [{"user_id": 800000 + i, "first_name": f"F{i}", "last_name": "X",
              "username": f"f{i}", "membership_status": "member"}
             for i in range(8, 20)]
    rows.append({"user_id": LEFT_USER, "first_name": "Ушедший",
                 "last_name": "", "username": "left_person",
                 "membership_status": "left"})
    assert target_name  # documents the fixture contract
    return rows


def _bot():
    return FakeBot(statuses={TARGET: "restricted", LEFT_USER: "left"})


def _lookup(bot):
    async def lookup(uid):
        return await bot.get_chat_member(CHAT, int(uid))
    return lookup


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['оскорбления', 'оскорбления @u6003'])
@pytest.mark.parametrize('selection,subject', [
    ({'target_ref': 'reply'}, 'его'),
    ({'target_ref': 'p1'}, 'Марка'),
    ({'target_mention': 'Марк'}, 'Марка'),
    ({'target_username': 'u800001'}, 'Марка'),
    ({'target_ref': 'p1', 'target_mention': 'Марка'}, 'Марка'),
    ({}, 'Марка'),
])
async def test_incidental_username_keeps_selected_target(tmp_path, selection, subject, reason):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    reply = (mi.ReplyTarget(user_id=800001, message_id=38, name='Марк')
             if selection.get('target_ref') == 'reply' else None)
    payload = json.dumps(dict(capability='mute', duration_seconds=3600,
                              reason=reason, **selection))
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=payload)
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=reply,
            text=f'Замуть {subject} на час за оскорбления @u6003',
            established=None if selection else {'target_label': 'Марк'})
        assert result.status == 'preview', result
        assert result.preview['intent']['target_user_id'] == 800001
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=result.session_id,
            expected_fingerprint=result.preview['fingerprint'])
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.terms['params']['target_user_id'] == 800001
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_conflicting_target_keys_suspend_preview_until_clarification(tmp_path):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    turns = iter([{'target_username': 'u6003', 'duration_seconds': 3600},
                  {'target_username': 'u6003', 'target_mention': 'Марк'},
                  {'duration_seconds': 7200}, {'target_username': 'u800001'}])
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=lambda messages:
                   json.dumps(dict(capability='mute', **next(turns))))
    try:
        async def describe(text, session_id=None):
            return await stack.intake.describe(
                user_id=BUYER, chat_id=CHAT, product_key='moderation',
                text=text, reply=None, session_id=session_id)

        first = await describe('Замуть @u6003 на час')
        assert first.status == 'preview'
        result = await describe('Хотя Марк или @u6003?', first.session_id)
        assert result.status == 'clarification' and result.question
        assert 'target_ambiguous' in result.missing
        stored = stack.vote_store.session(first.session_id)
        assert not stored.preview and not stored.intent.get('target_user_id')
        assert stored.intent['duration_seconds'] == 3600
        await stack.intake.confirm(user_id=BUYER, chat_id=CHAT,
                                   session_id=first.session_id,
                                   expected_fingerprint=first.preview['fingerprint'])
        assert not stack.orders.store.list_by_user(BUYER) and not stack.bot.invoices
        term = await describe('лучше на два часа', first.session_id)
        assert term.status == 'clarification' and 'target' in term.missing
        fixed = await describe('@u800001', first.session_id)
        assert fixed.preview['intent']['target_user_id'] == 800001
        assert fixed.preview['intent']['duration_seconds'] == 7200
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize('plan', [{'target_username': 'u6003'}, {'target_ref': 'p7'}])
async def test_roster_and_l1_disagreement_requires_choice(tmp_path, plan):
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600, 'target_ref': 'p1'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть F1 или @u6003 на час', established=plan)
        assert result.status == 'clarification' and result.question
        assert 'target_ambiguous' in result.missing
        assert not result.preview and not stack.orders.store.list_by_user(BUYER)
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize('plan,selection,text', [
    ({'target_ref': 'p1'}, {'target_username': 'u6003'}, 'за оскорбление @u6003'),
    ({}, {'target_username': 'u6003'}, 'Марк, жалоба от @u6003'),
    ({}, {'target_username': '6003'}, '@u800001, жалоба от 6003'),
    ({'target_ref': 'p1'}, {'target_username': 'u6003'}, 'Марк или @u6003'),
    ({'target_ref': 'p1'}, {'target_username': '6003'}, 'Марк или 6003'),
    ({'target_ref': 'p1'}, {'target_mention': 'Сергей Орлов'}, 'Марк или Сергей Орлов'),
    ({}, {'target_ref': 'p1', 'target_username': '6003'}, 'Марк или 6003'),
    ({}, {'target_ref': 'p20'}, 'Марк, за спам в адрес @u6003'),
    ({}, {'target_ref': 'p99'}, 'Марк, за спам в адрес @u6003'),
    ({}, {'target_ref': 'p20'}, 'Марка за спам в адрес @u6003'),
    ({}, {'target_ref': 'p99'}, 'виновника по жалобе @u6003'),
    ({}, {'target_ref': 'p20', 'target_mention': 'Марк'}, 'Марка за спам в адрес @u6003'),
    ({}, {'target_username': 'u6003'}, 'Марка по жалобе @u6003'),
    ({}, {'target_username': 'u6003', 'target_mention': 'Марка'}, 'Марка по жалобе @u6003'),
    ({'target_username': 'u6003'}, {}, 'Марка по жалобе @u6003'),
    ({}, {'target_username': '6003'}, 'Марк, жалоба от 6003'),
    ({}, {'target_ref': 'p20', 'target_username': '6003'}, 'Марк, жалоба от 6003'),
])
async def test_competing_current_identities_block_checkout(tmp_path, plan, selection, text):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600, **selection}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text=f'Мут на час. {text}', established=plan)
        assert result.status == 'clarification' and result.question
        stored = stack.vote_store.session(result.session_id)
        assert 'target' in stored.missing and not stored.preview
        assert not stored.intent.get('target_user_id') and not stored.intent.get('addressee')
        assert not stack.orders.store.list_by_user(BUYER) and not stack.bot.invoices
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unresolved_named_target_cannot_bind_mentioned_username(tmp_path):
    """F1: an unresolved named target is not replaced by an @username.

    The user names «Илью» (no such participant in the chat) and mentions
    ``@u6003`` only as the complainee: «Замуть Илью на час за оскорбление
    @u6003».  The directory cannot resolve «Илью», while ``u6003`` resolves to
    a *different* member.  The checkout must ask who is meant, not silently
    bind the incidentally mentioned account.
    """
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_username': 'u6003'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Илью на час за оскорбление @u6003',
            established={'action': 'mute', 'duration_seconds': 3600,
                         'target_label': 'Илью'})
        assert result.status == 'clarification', result
        assert 'target' in tuple(result.missing or ())
        stored = stack.vote_store.session(result.session_id)
        assert not stored.preview.get('intent')
        assert not stored.intent.get('target_user_id')
        assert not (stored.intent.get('params') or {}).get('target_user_id')
        assert stored.intent['duration_seconds'] == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['Сергей', 'Сергея'])
async def test_named_target_that_is_the_mentioned_owner_still_previews(
        tmp_path, label):
    """Control for F1: the same shape resolves when the name is that member.

    «Сергей»/«Сергея» names the owner of ``@u6003``, so the typed username and
    the named person agree and a real preview is built (no needless question).
    """
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_username': 'u6003'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Сергея на час за оскорбление @u6003',
            established={'action': 'mute', 'duration_seconds': 3600,
                         'target_label': label})
        assert result.status == 'preview', result
        assert result.preview['intent']['target_user_id'] == TARGET
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


def _target_edit_payload(turns):
    """Rejected-edit answers name nobody; every other turn uses *turns*."""
    def make(messages):
        content = str(messages[-1].get('content') or '')
        if 'Изменяемое поле: target' in content:
            return json.dumps({'target_mention': '',
                               'needs_clarification': False})
        return json.dumps(next(turns))
    return make


@pytest.mark.asyncio
async def test_rejected_participant_cannot_return_with_a_term_change(tmp_path):
    """F2: even a parser that repeats the rejected roster ref cannot revive it.

    The first checkout resolves «Сергея» to member 6003 through ref ``p7``.
    The admin then declines that person; the durable checkout keeps no target.
    A term-only turn still makes the specialized parser return ``p7`` again —
    that repeated handle is not fresh evidence: the participant is asked for,
    the chosen term is kept and nothing becomes confirmable.
    """
    turns = iter([
        {'capability': 'mute', 'duration_seconds': 3600, 'target_ref': 'p7'},
        {'capability': 'mute', 'duration_seconds': 7200, 'target_ref': 'p7'},
        {'capability': 'mute', 'duration_seconds': 7200,
         'target_username': 'u6003'},
    ])
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()),
                   llm_payload=_target_edit_payload(turns))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='Замуть Сергея на час')
        assert first.preview['intent']['target_user_id'] == TARGET
        assert first.preview['intent']['duration_seconds'] == 3600

        rejected = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field='target', text='не его')
        assert rejected.status == 'clarification', rejected
        assert 'target' in tuple(rejected.missing or ())

        term = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='тогда на два часа', session_id=first.session_id,
            established={'action': 'mute', 'duration_seconds': 7200})
        assert term.status == 'clarification', term
        assert 'target' in tuple(term.missing or ())
        stored = stack.vote_store.session(first.session_id)
        assert not stored.preview.get('intent')
        assert not stored.intent.get('target_user_id')
        assert stored.intent['duration_seconds'] == 7200
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        # The answer that really names the participant still works and keeps
        # the term chosen in the rejected attempt.
        chosen = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='@u6003', session_id=first.session_id,
            established={'action': 'mute', 'duration_seconds': 7200})
        assert chosen.status == 'preview', chosen
        assert chosen.preview['intent']['target_user_id'] == TARGET
        assert chosen.preview['intent']['duration_seconds'] == 7200
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_rejected_participant_cannot_return_from_an_echoed_plan(tmp_path):
    """F2b: the plan's own echoed target keys are not evidence either.

    The L1 plan of the term turn can carry the rejected participant back in
    ``target_username``.  Without the user naming that identity, those keys are
    stripped: the checkout still asks for the participant.
    """
    turns = iter([
        {'capability': 'mute', 'duration_seconds': 3600, 'target_ref': 'p7'},
        {'capability': 'mute', 'duration_seconds': 7200},
    ])
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()),
                   llm_payload=_target_edit_payload(turns))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='Замуть Сергея на час')
        rejected = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field='target', text='не его')
        assert rejected.status == 'clarification', rejected

        term = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='тогда на два часа', session_id=first.session_id,
            established={'action': 'mute', 'duration_seconds': 7200,
                         'target_username': 'u6003'})
        assert term.status == 'clarification', term
        assert 'target' in tuple(term.missing or ())
        stored = stack.vote_store.session(first.session_id)
        assert not stored.preview.get('intent')
        assert not stored.intent.get('target_user_id')
        assert stored.intent['duration_seconds'] == 7200
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize('echo,text', [
    ({'target_username': 'u6003'}, 'Тогда лучше @u6003'),
    ({'target_label': 'Сергей Орлов'}, 'Тогда лучше Сергея Орлова'),
])
async def test_named_choice_survives_when_the_parser_omits_it(
        tmp_path, echo, text):
    """F3: a real natural change of mind is not lost by an echoing plan.

    After the rejection the user names the person they now want («Тогда лучше
    @u6003»).  The specialized parser omits the identity; the plan echo carries
    it.  Because the current turn actually names that identity, the selection
    survives together with the chosen term.
    """
    turns = iter([
        {'capability': 'mute', 'duration_seconds': 3600, 'target_ref': 'p7'},
        {'capability': 'mute', 'duration_seconds': 7200},
    ])
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()),
                   llm_payload=_target_edit_payload(turns))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text='Замуть Сергея на час')
        assert first.preview['intent']['target_user_id'] == TARGET
        rejected = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field='target', text='не его')
        assert rejected.status == 'clarification', rejected
        assert 'target' in tuple(rejected.missing or ())

        changed = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation',
            text=text, session_id=first.session_id,
            established={'action': 'mute', 'duration_seconds': 7200, **echo})
        assert changed.status == 'preview', changed
        assert changed.preview['intent']['target_user_id'] == TARGET
        assert changed.preview['intent']['duration_seconds'] == 7200
        stored = stack.vote_store.session(first.session_id)
        assert 'target' not in set(stored.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_parser_named_unknown_target_does_not_bind_the_mentioned_username(
        tmp_path):
    """F1b: the specialized parser's own unresolved name is authoritative too.

    Here the parser understood the named target («Илью») but also filled the
    complaint's ``@u6003``.  Since «Илью» cannot be resolved and is a different
    person from ``u6003``, the checkout asks instead of charging that account.
    """
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_username': 'u6003', 'target_mention': 'Илью',
        'reason': 'оскорбление'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Илью на час за оскорбление @u6003')
        assert result.status == 'clarification', result
        assert 'target' in tuple(result.missing or ())
        stored = stack.vote_store.session(result.session_id)
        assert not stored.preview.get('intent')
        assert not stored.intent.get('target_user_id')
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


def test_fresh_target_grounding_accepts_a_typed_telegram_id():
    """A typed id is fresh evidence; an unmentioned stale selection is not."""
    parsed = mi.ParsedIntent(target_ref="", target_user_id=TARGET,
                             target_resolution="resolved")
    kept = _grounded_fresh_target(parsed, text="ID 6003", reply=None,
                                  roster=None)
    assert kept.target_user_id == TARGET
    assert kept.target_resolution == "resolved"
    dropped = _grounded_fresh_target(parsed, text="тогда на два часа",
                                     reply=None, roster=None)
    assert dropped.target_user_id is None
    assert dropped.target_resolution == ""


@pytest.mark.asyncio
@pytest.mark.parametrize('explicit,term_plan', [
    (False, None), (True, None), (True, {'target_ref': 'p1'}),
    (True, {'target_ref': 'p1', 'duration_seconds': 7200, 'target_username': 'u800001'}),
])
async def test_participant_question_revokes_previous_selection_until_new_choice(tmp_path, explicit, term_plan):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    question = {'needs_clarification': True, 'question': 'Кому ограничить доступ?'}
    if explicit:
        question.update(clarify_target=True, target_ref='p1')
    choice = {} if term_plan else {'target_username': 'u6003'}
    turns = iter([{'duration_seconds': 3600}, question,
                  {'duration_seconds': 7200}, choice])
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=lambda messages:
                   json.dumps(dict(capability='mute', **next(turns))))
    try:
        async def describe(text, session_id='', established=None):
            return await stack.intake.describe(
                user_id=BUYER, chat_id=CHAT, product_key='moderation',
                text=text, session_id=session_id, established=established)

        first = await describe('Мут Марку на час', established={'target_ref': 'p1'})
        assert first.preview['intent']['target_user_id'] == 800001
        sid = first.session_id
        echoed = {'target_ref': 'p1', 'duration_seconds': 3600} if explicit else None
        for text, plan in [('Нет, не ему', echoed), ('На два часа', term_plan)]:
            result = await describe(text, sid, plan)
            assert result.status == 'clarification' and 'target' in result.missing
            stored = stack.vote_store.session(sid)
            assert not stored.preview and not stored.intent.get('addressee')
            assert not stored.intent.get('target_user_id')
            await stack.intake.confirm(user_id=BUYER, chat_id=CHAT, session_id=sid,
                                       expected_fingerprint=first.preview['fingerprint'])
            assert not stack.orders.store.list_by_user(BUYER) and not stack.bot.invoices
        assert 'Мут Марку' not in stack.llm.calls[-1][-1]['content']
        fixed = await describe('@u6003', sid, {'target_ref': 'p7'})
        assert fixed.preview['intent']['target_user_id'] == 6003
        assert fixed.preview['intent']['duration_seconds'] == 7200
        for _ in range(2):
            await stack.intake.confirm(user_id=BUYER, chat_id=CHAT, session_id=sid,
                                       expected_fingerprint=fixed.preview['fingerprint'])
        order, = stack.orders.store.list_by_user(BUYER)
        assert order.quote.terms['params']['target_user_id'] == 6003
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_stale_roster_cannot_charge_incidental_account(tmp_path):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='Рыбаков', membership_status='left')
    turns = iter([{'target_username': 'u6003', 'duration_seconds': 3600},
                  {'duration_seconds': 7200}, {'target_ref': 'p2'}])
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=lambda messages:
                   json.dumps(dict(capability='mute', **next(turns))))
    session = panel.PanelSession('sample', CHAT, BUYER, panel.ProductKey.MODERATION,
                                 None, 'intake')
    try:
        sid = ''
        for text, plan, expected in [
            ('Замуть Марка на час за оскорбление @u6003', {}, None),
            ('Лучше на два часа', {'target_ref': 'p7'}, None),
            ('F2 X', {'target_ref': 'p2'}, 800002),
        ]:
            outcome = await stack.intake.describe(
                user_id=BUYER, chat_id=CHAT, product_key='moderation',
                text=text, session_id=sid, established=plan)
            sid = outcome.session_id
            stored = stack.vote_store.session(sid)
            view = panel.intake_view(session, outcome)
            print(text, view.text, [[b.text for b in row] for row in view.rows],
                  stored.intent.get('target_user_id'), sep='\n')
            assert stored.intent.get('target_user_id') == expected
            assert not stack.orders.store.list_by_user(BUYER) and not stack.bot.invoices
            if expected is None:
                assert 'target' in stored.missing and not stored.preview
                assert not any(':ic:' in b.data for row in view.rows for b in row)
        assert stored.preview['duration_seconds'] == 7200
        for _ in range(2):
            await stack.intake.confirm(user_id=BUYER, chat_id=CHAT, session_id=sid,
                                       expected_fingerprint=stored.preview['fingerprint'])
        order, = stack.orders.store.list_by_user(BUYER)
        params = order.quote.terms['params']
        print('order target, seconds, invoices', params['target_user_id'],
              params['duration_seconds'], len(stack.bot.invoices))
        assert params['target_user_id'] == 800002 and len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unrelated_username_cannot_override_live_target_ref(tmp_path):
    """The user's explicit @handle and the model's named target compete.

    Neither an explicit handle nor a display name silently overrides the other:
    the conflicting identifiers ask the buyer to choose and create nothing.
    """
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    bot = _bot()
    stack = _stack(tmp_path, db=LightWorkerDb(rows), bot=bot,
                   llm_payload=json.dumps({
                       'capability': 'mute', 'duration_seconds': 3600,
                       'target_ref': 'p7', 'target_username': 'u6003'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Сергея на час, Марк написал @u800001')
        assert result.status == 'clarification', result
        assert result.question
        assert 'target' in tuple(result.missing or ())
        assert not (result.preview or {}).get('intent')
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        stored = stack.vote_store.session(result.session_id)
        assert stored is not None and stored.intent['duration_seconds'] == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_resolved_username_conflicting_with_roster_ref_requires_choice(
        tmp_path):
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_ref': 'p1', 'target_username': 'u6003'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть участника на час')
        assert result.status == 'clarification' and result.question
        assert 'target_ambiguous' in result.missing
        assert not result.preview and not stack.orders.store.list_by_user(BUYER)
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_two_resolved_semantic_target_sources_require_choice(tmp_path):
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_mention': 'Марк'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Марка на час',
            established={'target_username': 'u6003', 'target_label': 'Сергей'})
        assert result.status == 'clarification' and result.question
        assert 'target_ambiguous' in result.missing
        stored = stack.vote_store.session(result.session_id)
        assert not stored.preview and not stored.intent.get('target_user_id')
        assert not stack.orders.store.list_by_user(BUYER)
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unresolved_intake_identity_conflicting_with_l1_asks(tmp_path):
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_username': 'unknown_person'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть кого-нибудь на час',
            established={'target_username': 'u6003', 'target_label': 'Сергей'})
        assert result.status == 'clarification' and result.question
        assert 'target_ambiguous' in result.missing
        stored = stack.vote_store.session(result.session_id)
        assert not stored.preview and not stored.intent.get('target_user_id')
        assert not stack.orders.store.list_by_user(BUYER)
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_same_typed_username_and_l1_target_remain_resolved(tmp_path):
    stack = _stack(tmp_path, db=LightWorkerDb(_rows()), llm_payload=json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_username': 'u6003'}))
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть участника на час',
            established={'target_username': 'u6003', 'target_label': 'Сергей'})
        assert result.status == 'preview', result
        assert result.preview['intent']['target_user_id'] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_valid_ref_and_unrelated_username_in_reason_keep_ref(tmp_path):
    db = LightWorkerDb(_rows())
    bot = _bot()
    roster = await addressees.build_roster(
        chat_id=CHAT, db=db, bot=bot, now_ts=1_800_000_000,
        full_identity=True)
    ref = next(item for item in roster.candidates if item.user_id == TARGET)
    parsed = mi.ParsedIntent(
        capability='mute', duration_seconds=3600, target_ref=ref.ref,
        reason='проверить @u404404')
    materialized = await mi._materialize_target(
        parsed, roster=roster, chat_id=CHAT, db=db, bot=bot,
        text='замуть Сергея на час: причина @u404404')
    assert materialized.target_resolution == ''
    target, reason = mi.resolve_target(
        materialized, reply=None, buyer_user_id=BUYER, roster=roster, bot=bot)
    assert reason == '' and target.user_id == TARGET


@pytest.mark.asyncio
async def test_named_target_is_not_replaced_by_username_in_the_message(tmp_path):
    """A typed @username is not bypassed by a display-name model target."""
    rows = _rows()
    rows[0].update(first_name='Марк', last_name='', username='u800001')
    payload = json.dumps({
        'capability': 'mute', 'duration_seconds': 3600,
        'target_mention': 'Марк', 'needs_clarification': False})
    stack = _stack(tmp_path, db=LightWorkerDb(rows), llm_payload=payload)
    try:
        result = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key='moderation', reply=None,
            text='Замуть Марка на час, он ответил @u6003')
        assert result.status == 'clarification', result
        assert result.question
        assert 'target' in tuple(result.missing or ())
        assert not (result.preview or {}).get('intent')
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        stored = stack.vote_store.session(result.session_id)
        assert stored is not None and stored.intent['duration_seconds'] == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_journey14_payload_resolves_the_typed_username_not_the_ref():
    """Exact journey14 L1/intake payloads: the target is the member 6003.

    ``p20`` is a real roster handle here, so the ref cannot simply be rejected
    as "not a handle": the user's own ``@u6003`` is the formal identity key
    that must win.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    roster = await addressees.build_roster(
        chat_id=CHAT, db=db, bot=bot, now_ts=1_800_000_000)
    assert roster.get("p20") is not None
    assert roster.get("p20").user_id == LEFT_USER

    parsed = await mi.parse_intent(
        FakeLLM(JOURNEY14_INTAKE_PAYLOAD), P3_TEXT, roster=roster,
        lookup_member=_lookup(bot), chat_id=CHAT, db=db, bot=bot)

    assert parsed.target_user_id == TARGET, parsed
    assert parsed.target_resolution == "resolved", parsed

    target, reason = mi.resolve_target(
        parsed, reply=None, buyer_user_id=BUYER, roster=roster, bot=bot)
    assert reason == "", reason
    assert target.user_id == TARGET

    intent, reason, missing = mi.build_intent(
        parsed, reply=None, buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=0, proposal_text=P3_TEXT, roster=roster, bot=bot)
    assert intent is not None, (reason, missing)
    assert intent.capability == mi.CAP_MEDIA_ALLOW
    assert intent.target_user_id == TARGET


@pytest.mark.asyncio
async def test_journey14_intake_never_reports_not_member_for_a_member(tmp_path):
    """The same payloads through the real intake/checkout, not just the parser.

    The lightweight harness has no stored shop media restriction, so the order
    correctly stops at the reverse precondition (``not_restricted``).  What
    matters here is that it *reached* that check with target 6003 instead of
    answering «Этот участник сейчас не в чате».
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    stack = _stack(tmp_path, db=db, bot=bot,
                   llm_payload=JOURNEY14_INTAKE_PAYLOAD)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=P3_TEXT, reply=None, established=JOURNEY14_L1_PARAMS)
        assert outcome.reason == "not_restricted", outcome
        assert "не в чате" not in (outcome.text or "")
        assert "не в чате" not in (outcome.question or "")
        assert "target_not_member" not in (outcome.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_invented_unresolvable_ref_falls_back_to_the_l1_named_target(
        tmp_path):
    """A ref that is not a roster handle does not suppress the L1 target.

    ``p99`` matches nothing.  The L1 label «Сергей» resolves through the
    canonical directory (exact display name); the fallback must use it rather
    than dead-end on the invented handle.
    """
    db = LightWorkerDb(_rows(exact_name=True))
    bot = _bot()
    payload = json.dumps({
        "capability": "media_allow", "duration_seconds": None,
        "indefinite": False, "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": "p99", "target_username": None,
        "target_mention": "Сергея", "reason": None,
        "needs_clarification": False, "question": None,
    })
    stack = _stack(tmp_path, db=db, bot=bot, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, снова разреши Сергею отправлять медиа", reply=None,
            established=JOURNEY14_L1_PARAMS)
        assert outcome.reason == "not_restricted", outcome
        assert "не в чате" not in (outcome.text or "")
        assert "target_not_member" not in (outcome.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_repeated_typed_username_is_not_requeried_after_outage(tmp_path):
    """A typed @username already typed as unavailable is not looked up twice.

    The new message-text cross-check must keep the existing contract: a
    clarification that repeats the same name does not re-query an unavailable
    source, and the honest reason survives.
    """
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha", "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_mention": "Леха", "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert first.status == "clarification", first
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="ну да, @leha", reply=None, session_id=first.session_id)
        assert second.status == "clarification", second
        asked = second.question or second.text or ""
        assert "не удалось проверить" in asked
        assert "Не нашёл" not in asked
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_message_only_action_keeps_the_reply_reference():
    """A mentioned @username does not replace the replied message.

    ``delete_message`` is addressed by the message, not by a person; the new
    typed-username cross-check must not turn it into a user identity and lose
    the only concrete reference.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    roster = await addressees.build_roster(
        chat_id=CHAT, db=db, bot=bot, now_ts=1_800_000_000)
    payload = json.dumps({
        "capability": "delete_message", "target_ref": "reply",
        "target_username": None, "target_mention": None,
        "needs_clarification": False})
    text = "удали это сообщение, писал @u6003"
    parsed = await mi.parse_intent(
        FakeLLM(payload), text, roster=roster, lookup_member=_lookup(bot),
        chat_id=CHAT, db=db, bot=bot)

    intent, reason, missing = mi.build_intent(
        parsed, reply=mi.ReplyTarget(message_id=321, user_id=TARGET),
        buyer_user_id=BUYER, fallback_seconds=None, max_seconds=0,
        proposal_text=text, roster=roster, bot=bot)
    assert intent is not None, (reason, missing)
    assert intent.target_message_id == 321
    assert intent.target_user_id is None


@pytest.mark.asyncio
async def test_unknown_typed_username_still_asks_and_creates_nothing(
        tmp_path):
    """Negative: a truly unknown @username asks; no order/invoice is created.

    The invented ``p20`` (a known former member) must not be silently used as
    a substitute for the account the user typed.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    unknown = "u404404"
    payload = json.dumps({
        "capability": "media_allow", "duration_seconds": None,
        "indefinite": False, "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": "p20", "target_username": None,
        "target_mention": "Ноунейма", "reason": None,
        "needs_clarification": False, "question": None,
    })
    stack = _stack(tmp_path, db=db, bot=bot, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, снова разреши @{unknown} отправлять медиа",
            reply=None, established=JOURNEY14_L1_PARAMS)
        assert outcome.status == "clarification", outcome
        asked = outcome.question or outcome.text or ""
        assert asked, outcome
        # The unknown typed account is asked about (or reported as not
        # verifiable); the invented ref's absent participant is never named
        # and never becomes the target.
        assert unknown in asked or "проверить" in asked, outcome
        assert "Ушедший" not in asked and "left_person" not in asked
        assert "не в чате" not in asked
        assert outcome.preview in ({}, None)
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


# ---------------------------------------------------------------------------
# The real panel entrypoint: the L1 description omits the typed @u6003
# ---------------------------------------------------------------------------
#: The exact L1 ``service_params`` of P3 attempt 2: the description is a
#: paraphrase that names the person only as «Сергея» (inflected), and the
#: structured fields carry the display label, not the typed username.
ATTEMPT2_L1_PARAMS = {
    "action": "unmute", "duration_seconds": None,
    "target_username": None, "target_label": "Сергей",
    "target_ref": "#6003", "relation": "new", "indefinite": False,
    "match_media": "",
}
ATTEMPT2_DESCRIPTION = (
    "снять ограничение на отправку медиа с Сергея, действует до снятия "
    "или окончания срока")


def _panel_values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
        ],
        "shop.moderation.actions.media_allow.price_xtr": 75,
    }


async def _seed_panel_directory(db) -> None:
    """20 identities whose ``p20`` is a former member, as in the live chat.

    The target's display name is «Сергей Орлов», so the inflected «Сергея»
    in the L1 description is not an exact roster name: only the typed
    ``@u6003`` in the raw turn can identify the current member.
    """
    members = [(7000 + i, f"Иван{i}", "", f"u{7000 + i}") for i in range(19)]
    members[0] = (TARGET, "Сергей", "Орлов", "u6003")
    for uid, first_name, last_name, username in members:
        await db.upsert_tg_identity(
            uid, username=username, first_name=first_name,
            last_name=last_name, source="mtproto_full_sync")
        await db.upsert_tg_membership(
            CHAT, uid, status="member", is_member=True,
            source="mtproto_full_sync")
    await db.upsert_tg_identity(
        LEFT_USER, username="left_person", first_name="Яков",
        source="mtproto_full_sync")
    await db.upsert_tg_membership(
        CHAT, LEFT_USER, status="left", is_member=False,
        source="mtproto_full_sync")
    await db.upsert_tg_chat_sync_state(
        CHAT, telegram_count=len(members) + 1,
        known_count=len(members) + 1, completeness="full",
        source="mtproto_full_sync", last_sync_at=1800000000,
        now=1800000000)


async def _apply_panel_media_restriction(stack, db) -> None:
    """A real shop-journaled media restriction, so the restore can preview."""
    shop_grants.install_shop_capabilities()
    moment = 1_800_000_000
    until = moment + 172800
    issued = await grants.issue_grant(
        db, kind=grants.KIND_MODERATION, owner_user_id=BUYER, chat_id=CHAT,
        capabilities=("shop_moderation_action",),
        scope={"params": {"capability": "media_restrict",
                          "target_user_id": TARGET, "chat_id": CHAT}},
        source_kind=grants.SOURCE_SYSTEM, ttl_seconds=30 * 24 * 3600,
        now=moment)
    assert issued.issued and issued.grant is not None, issued
    authority = effect_authority.AuthorityContext(
        obligation_id=obligations.new_obligation_id(),
        grant_id=issued.grant.grant_id,
        grant_generation=issued.grant.generation,
        scope_key=grants.scope_key_for(CHAT),
        capability="shop_moderation_action",
        target={"capability": "media_restrict",
                "target_user_id": TARGET, "chat_id": CHAT},
        operation_key="target-fallback-panel-origin",
        actor_user_id=BUYER, basis="system")
    original = stack.bot.get_chat_member

    async def _member(chat_id, user_id):
        uid = int(user_id)
        if uid == TARGET:
            return SimpleNamespace(
                status="restricted", is_member=True, until_date=until,
                can_send_messages=True, can_send_photos=False,
                can_send_videos=False, can_send_documents=False,
                can_send_audios=False, can_send_voice_notes=False,
                can_send_video_notes=False, can_send_polls=True,
                can_send_other_messages=False,
                can_add_web_page_previews=True)
        if uid == LEFT_USER:
            return SimpleNamespace(status="left", is_member=False,
                                   until_date=0)
        return await original(chat_id, user_id)

    async def _restrict(**_kwargs):
        return True

    stack.bot.get_chat_member = _member
    stack.bot.restrict_chat_member = _restrict
    origin = await mi.execute_capability(
        stack.bot, chat_id=CHAT,
        intent={"capability": "media_restrict", "target_user_id": TARGET,
                "duration_seconds": 172800},
        until_ts=until, authority=authority, db=db, now=moment)
    assert origin.ok, origin.reason


def _attempt2_plan():
    plan = parse_l1_plan(json.dumps({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "moderation", "service_action": "start",
        "service_params": {"description": ATTEMPT2_DESCRIPTION,
                           **ATTEMPT2_L1_PARAMS},
    }))
    assert plan is not None
    return plan


@pytest.fixture
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_panel_description_payload_reaches_the_typed_member(
        tmp_path, _isolate_panel):
    """The live panel shape must not lose the typed ``@u6003``.

    ``execute_service_request`` receives the L1 description (no ``@u6003``)
    and the raw turn text.  The specialized parse names the real former
    roster handle ``p20``; the panel must pass the raw text so the typed
    identity wins and a genuine 75 XTR ``media_allow`` preview is built for
    the current member — not «Этот участник сейчас не в чате».

    Reverting only the panel ``user_text`` handoff reproduces
    ``target_not_member`` with no preview; reverting only the intake target
    rule reproduces it as well.  Both are the same contract: a model-chosen
    handle never outranks the account the user typed.
    """
    stack = make_stack(effects=_effects(), values=_panel_values(),
                       usernames={TARGET: "u6003"})
    db = DatabaseService(str(tmp_path / "panel.db"))
    await db.initialize()
    await _seed_panel_directory(db)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    intake = make_intake(stack, payload=JOURNEY14_INTAKE_PAYLOAD)
    intake._db = db
    try:
        await _apply_panel_media_restriction(stack, db)
        message = FakeMessage(P3_TEXT, bot=stack.bot, message_id=1600)
        assert await panel_handler.execute_service_request(
            _attempt2_plan(), message) is True

        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.stage == "intake_preview", \
            getattr(session, "stage", None)
        stored = stack.intake_store.session(session.intake_session_id)
        assert stored is not None
        assert stored.state == "preview", stored
        assert "target_not_member" not in stored.missing, stored.missing
        assert stored.intent["capability"] == "media_allow", stored.intent
        assert stored.intent["target_user_id"] == TARGET, stored.intent
        assert stored.preview.get("price_xtr") == 75, stored.preview
        text = str((stack.bot.sent or [{}])[-1].get("text") or "")
        assert "не в чате" not in text
        # Nothing was charged, ordered or executed before confirmation.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        await db.close()
