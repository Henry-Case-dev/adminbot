"""SHOP-AGENTIC-EXECUTION-01 — typed refs, behavior and loop steps.

Contract under test (real code; fake LLM/TG transports only):

* ``$ref`` is a whole-value typed binding with a closed source grammar; an
  unknown source, a forward index, a field a step never produces or an event
  ref on a non-event trigger is rejected before any side effect;
* event facts are projected from the durable event row: integer ids
  (chat/user/message) plus the matched event's whitelisted content/provenance
  (text, kind, media_kind, has_media, reply_to_bot), and ``deliver``/tool
  steps store real message ids so a later step can address them;
* ``behavior`` uses the existing chat-params overlay, supports participant
  scope via ``target_user_id``, refuses to overwrite another active overlay
  and never applies a participant style chat-wide;
* ``loop`` runs the existing ``tool_loop.chat_with_tools`` behind a gated
  router and delivers its final text exactly once;
* the compiler advertises and validates the same grammar.
"""
from __future__ import annotations

import json
import uuid

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services.database import DatabaseService
from services.llm_client import LLMChatResult, LLMToolCall

NOW = 1_700_000_000
CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501
TARGET = 505


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "agentic.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue(db, *, chat=CHAT, owner=USER, now=NOW, behavior=False):
    capabilities = (md.MANAGED_DIRECTIVE_CAPABILITY,)
    if behavior:
        capabilities += (md.MANAGED_BEHAVIOR_CAPABILITY,)
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat, capabilities=capabilities,
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-" + uuid.uuid4().hex,
        ttl_seconds=3600, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _behavior_grant(db, **kwargs):
    """A grant that explicitly names the protected personality effect."""
    return await _issue(db, behavior=True, **kwargs)


async def _create(db, grant, *, steps, trigger=None, chat=CHAT, owner=USER,
                  expires_at=NOW + 3600, limits=None, targets=None,
                  now=NOW):
    return await md.create_directive(
        db, owner_user_id=owner, chat_id=chat, steps=steps,
        trigger=trigger or {"kind": "at", "at": now - 10},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        expires_at=expires_at, limits=limits, targets=targets,
        source_text="поручение", now=now)


class Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, step, ctx):
        self.calls.append((ctx.step_index, dict(step), ctx))
        return {"ok": True, "result": {"noop": True}}


class FakeSender:
    def __init__(self, message_id: int = 9001):
        self.sent = []
        self.message_id = message_id

    async def __call__(self, chat_id, text, reply_to):
        self.sent.append((chat_id, text, reply_to))
        return self.message_id + len(self.sent)


class FakeRouter:
    def __init__(self, output="описание", receipt_message_id=None):
        self.output = output
        self.receipt_message_id = receipt_message_id
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, arguments, ctx))
        if self.receipt_message_id is not None:
            setattr(ctx, "action_delivery_receipt",
                    {"tg_message_id": int(self.receipt_message_id)})
        return self.output


class MemoryOverrides:
    """PersonalityOverrideStore test double (chat + participant keys)."""

    def __init__(self):
        self.chat = {}
        self.users = {}
        self.applied = []

    async def get(self, chat_id):
        return self.chat.get(int(chat_id))

    async def apply(self, chat_id, document):
        self.chat[int(chat_id)] = dict(document)
        self.applied.append(("chat", int(chat_id), dict(document)))
        return True

    async def clear(self, chat_id, *, order_id="", directive_id=""):
        current = self.chat.get(int(chat_id))
        if current is None:
            return True
        if order_id and str(current.get("order_id") or "") != str(order_id):
            return True
        if directive_id and current.get("directive_id") \
                and str(current.get("directive_id")) != str(directive_id):
            return True
        self.chat.pop(int(chat_id), None)
        return True

    async def get_for_user(self, chat_id, user_id):
        return self.users.get((int(chat_id), int(user_id)))

    async def apply_for_user(self, chat_id, user_id, document):
        self.users[(int(chat_id), int(user_id))] = dict(document)
        self.applied.append(("user", (int(chat_id), int(user_id)),
                             dict(document)))
        return True

    async def clear_for_user(self, chat_id, user_id, *, order_id="",
                             directive_id=""):
        key = (int(chat_id), int(user_id))
        current = self.users.get(key)
        if current is None:
            return True
        if order_id and str(current.get("order_id") or "") != str(order_id):
            return True
        if directive_id and current.get("directive_id") \
                and str(current.get("directive_id")) != str(directive_id):
            return True
        self.users.pop(key, None)
        return True


def _event(message_id=777, user_id=TARGET, chat_id=CHAT, kinds=("photo",)):
    return {"event_key": "evt-%s" % message_id, "kind": "photo",
            "kinds": list(kinds), "chat_id": chat_id, "user_id": user_id,
            "message_id": message_id, "has_media": True,
            "media_kind": "photo"}


# ---------------------------------------------------------------------------
# 1. typed $ref grammar
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ref_grammar_rejects_unknown_forward_and_never_produced(db):
    grant = await _issue(db)
    cases = [
        [{"action": "deliver", "text": {"$ref": "bogus.value"}}],
        [{"action": "deliver", "text": "a"},
         {"action": "deliver", "text": {"$ref": "steps.1.text"}}],
        [{"action": "deliver", "text": "a"},
         {"action": "tool", "tool": "execute_web_search",
          "arguments": {"query": {"$ref": "steps.0.output"}}}],
        [{"action": "tool", "tool": "execute_web_search",
          "arguments": {"query": "x"}},
         {"action": "deliver", "text": {"$ref": "steps.0.text"}}],
        [{"action": "deliver", "text": {"$ref": "event.message_id"}}],
        [{"action": "behavior", "mode": "set", "text": "x",
          "expires_at": NOW + 60,
          "target_user_id": {"$ref": "directive.order_id"}}],
        [{"action": "loop", "goal": "найди", "tools": ["prompt_readback"]}],
    ]
    for steps in cases:
        result = await _create(db, grant, steps=steps)
        assert not result.ok, steps
        assert result.reason_code in (
            md.REASON_DIRECTIVE_STEP_INVALID, md.REASON_DIRECTIVE_INVALID,
            md.REASON_DIRECTIVE_REF_INVALID)


@pytest.mark.asyncio
async def test_photo_event_feeds_recognize_image_and_reply_refs(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[
            {"action": "tool", "tool": "recognize_image",
             "arguments": {"target": {
                 "chat_id": {"$ref": "event.chat_id"},
                 "message_id": {"$ref": "event.message_id"}}}},
            {"action": "deliver", "text": "готово",
             "reply_to": {"$ref": "event.message_id"}},
        ],
        trigger={"kind": "event", "event": "photo", "has_media": True,
                 "media_kind": "photo"})
    assert created.ok, created.reason_code

    router = FakeRouter("на фото кот")
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, overrides=MemoryOverrides(), now_fn=lambda: NOW)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    notified = await md.notify_event(db, _event(message_id=777), now=NOW)
    assert created.directive.directive_id in notified.scheduled
    result = await runner.run_once(now=NOW)
    assert result.ok

    name, arguments, ctx = router.calls[0]
    assert name == "recognize_image"
    assert arguments == {"target": {"chat_id": CHAT, "message_id": 777}}
    assert ctx.chat_id == CHAT
    assert sender.sent and sender.sent[0][0] == CHAT
    assert sender.sent[0][2] == 777

    # The durable event row keeps the matched occurrence's media provenance
    # and no invented text for a captionless photo.
    cursor = await db.db.execute(
        "SELECT * FROM %s" % md.ACTION_DIRECTIVE_EVENTS_TABLE)
    row = dict(await cursor.fetchone())
    assert row["chat_id"] == CHAT and row["user_id"] == TARGET
    assert row["message_id"] == 777
    content = json.loads(row["content_json"])
    assert content == {
        "kind": "photo", "media_kind": "photo", "has_media": True,
    }
    assert "text" not in content
    # The raw event key/text are not logged in audit or structured events.
    audit_cursor = await db.db.execute(
        "SELECT detail_json FROM %s" % md.ACTION_DIRECTIVE_AUDIT_TABLE)
    details = " ".join(str(r["detail_json"] or "")
                       for r in await audit_cursor.fetchall())
    assert "на фото кот" not in details


@pytest.mark.asyncio
async def test_tool_receipt_message_id_is_ref_for_later_step(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[
            {"action": "tool", "tool": "download_media",
             "arguments": {"message_id": 1}},
            {"action": "deliver", "text": "файл",
             "reply_to": {"$ref": "steps.0.message_id"}},
        ])
    router = FakeRouter("ok", receipt_message_id=4242)
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, overrides=MemoryOverrides(), now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok
    assert sender.sent == [(CHAT, "файл", 4242)]


@pytest.mark.asyncio
async def test_missing_ref_fails_before_delivery_side_effect(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "x",
                "reply_to": {"$ref": "targets.reply_to_message_id"}}])
    assert created.ok
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, overrides=MemoryOverrides(),
        now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.last_error == md.REASON_DIRECTIVE_REF_UNAVAILABLE
    assert sender.sent == []


@pytest.mark.asyncio
async def test_chat_id_ref_never_crosses_chat(tmp_path):
    """A fabricated context with a foreign directive chat fails the step."""
    service = DatabaseService(str(tmp_path / "cross.db"))
    await service.initialize()
    try:
        grant = await _issue(service)
        created = await _create(
            service, grant,
            steps=[{"action": "deliver", "text": {"$ref": "directive.chat_id"}}])
        ctx = md.DirectiveStepContext(
            directive_id=created.directive.directive_id,
            revision=1, occurrence=0, step_index=0, scope_key="chat:%d" % CHAT,
            chat_id=OTHER_CHAT, owner_user_id=USER,
            grant_id=grant.grant_id, action_key="k", targets={},
            source_text="", directive_chat_id=CHAT)
        sender = FakeSender()
        executor = md.build_tool_executor(
            FakeRouter(), None, sender=sender, db=service,
            now_fn=lambda: NOW)
        outcome = await executor(created.directive.steps[0], ctx)
        assert outcome["ok"] is False
        assert outcome["reason"] == md.REASON_DIRECTIVE_REF_CHAT_MISMATCH
        assert sender.sent == []
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# 2. behavior
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_behavior_set_is_idempotent_and_expires_by_reader(db):
    grant = await _behavior_grant(db)
    step = {"action": "behavior", "mode": "set", "text": "пират",
            "expires_at": NOW + 60}
    created = await _create(db, grant, steps=[step, dict(step)])
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok and result.steps_run == 2
    doc = store.chat[CHAT]
    assert doc["core_text"] == "пират"
    assert doc["directive_id"] == created.directive.directive_id
    from services.shop_personality_session import active_personality
    assert active_personality(doc, now=NOW + 59) is not None
    assert active_personality(doc, now=NOW + 61) is None


@pytest.mark.asyncio
async def test_behavior_set_then_clear_in_same_directive(db):
    grant = await _behavior_grant(db)
    created = await _create(
        db, grant,
        steps=[
            {"action": "behavior", "mode": "set", "text": "капс",
             "expires_at": NOW + 600},
            {"action": "behavior", "mode": "clear"},
        ])
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok, result.reason_code
    assert store.chat.get(CHAT) is None
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_COMPLETED


@pytest.mark.asyncio
async def test_behavior_conflict_with_another_active_overlay(db):
    grant = await _behavior_grant(db)
    store = MemoryOverrides()
    store.chat[CHAT] = {"status": "active", "enabled": True,
                        "directive_id": "md1_other", "order_id": "o-other",
                        "core_text": "чужой", "expires_at": NOW + 600}
    await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "мой",
                "expires_at": NOW + 60}])
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.state == md.STATE_FAILED
    directive = await md.get_directive(db, result.directive_id)
    assert directive.state == md.STATE_FAILED
    assert directive.last_error == md.REASON_BEHAVIOR_CONFLICT
    assert store.chat[CHAT]["core_text"] == "чужой"


@pytest.mark.asyncio
async def test_terminal_behavior_overlay_cleaned_by_maintain(db):
    from datetime import datetime, timezone

    from services.shop_personality_effect import PersonalityEffect

    grant = await _behavior_grant(db)
    created = await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                "expires_at": NOW + 600,
                "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        targets={"addressed_user_id": TARGET})
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store,
        now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert store.users[(CHAT, TARGET)] is not None
    await md.cancel_directive(
        db, created.directive.directive_id, reason="test", now=NOW + 1)
    effect = PersonalityEffect(
        db=db, overrides=store,
        now_fn=lambda: datetime.fromtimestamp(NOW + 2, tz=timezone.utc))
    assert await effect.maintain(limit=10)
    assert store.users.get((CHAT, TARGET)) is None


@pytest.mark.asyncio
async def test_loop_consumed_step_is_not_replayed_after_restart(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ищи",
                "tools": ["execute_web_search"]}])
    directive = created.directive
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, directive.run_count, 0)
    consumed = await grants.consume_for_action(
        db, grant.grant_id, action_key, now=NOW)
    assert consumed.ok and not consumed.already_consumed
    sender = FakeSender()
    called = []

    async def executor(step, ctx):
        called.append(ctx.step_index)
        return {"ok": True, "result": {"tool": "loop"}}

    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert called == []
    assert sender.sent == []
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, directive.directive_id)
    assert final.last_error == md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN


@pytest.mark.asyncio
async def test_participant_behavior_never_applies_chat_wide(db):
    grant = await _behavior_grant(db)
    await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "латиница",
                "expires_at": NOW + 60,
                "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        targets={"addressed_user_id": TARGET})
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok, result.reason_code
    assert store.chat == {}
    doc = store.users[(CHAT, TARGET)]
    assert doc["core_text"] == "латиница"
    assert doc["target_user_id"] == TARGET


@pytest.mark.asyncio
async def test_participant_behavior_fails_without_user_scope(db):
    grant = await _behavior_grant(db)
    await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "латиница",
                "expires_at": NOW + 60,
                "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        targets={"addressed_user_id": TARGET})

    class ChatOnlyStore:
        def __init__(self):
            self.chat = {}

        async def get(self, chat_id):
            return self.chat.get(int(chat_id))

        async def apply(self, chat_id, document):
            self.chat[int(chat_id)] = dict(document)
            return True

        async def clear(self, chat_id, *, order_id="", directive_id=""):
            self.chat.pop(int(chat_id), None)
            return True

    store = ChatOnlyStore()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.state == md.STATE_FAILED
    assert store.chat == {}


@pytest.mark.asyncio
async def test_participant_overlay_resolves_per_speaker(monkeypatch):
    from services import chat_params
    from services import prompt_composer as pc
    from services.shop_personality_session import (
        PERSONALITY_OVERRIDE_KEY, build_override, personality_user_key,
    )

    class Cache:
        def __init__(self, root):
            self.root = root

        async def get_chat_params(self, chat_id):
            return dict(self.root)

    doc = build_override(order_id="o1", directive_id="md1_x",
                         core_text="только этому", expires_at=2 ** 40,
                         revision=1, chat_id=CHAT)
    chat_doc = build_override(order_id="o2", directive_id="md1_chat",
                              core_text="всему чату", expires_at=2 ** 40,
                              revision=1, chat_id=CHAT)
    cache = Cache({"overrides": {personality_user_key(TARGET): doc,
                                 PERSONALITY_OVERRIDE_KEY: chat_doc}})
    previous = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    try:
        # R06 rev2 P04: while the shared paid chat personality is active it
        # is authoritative regardless of the addressed participant; a
        # participant overlay neither replaces nor appends a second persona.
        addressed = await pc.resolve_core_ref(CHAT, speaker_user_id=TARGET)
        other = await pc.resolve_core_ref(CHAT, speaker_user_id=USER)
        assert addressed.text == "всему чату"
        assert other.text == "всему чату"
    finally:
        chat_params.set_chat_params_cache(previous)


@pytest.mark.asyncio
async def test_history_image_edit_reply_through_generic_loop(db):
    grant = await _issue(db)
    await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "найди недавнее фото и измени его",
                "tools": ["get_recent_history", "edit_image"]}])
    llm = LoopLLM([
        _tool_call("h1", "get_recent_history", {"limit": 10}),
        _tool_call("e1", "edit_image", {"target": {
            "chat_id": CHAT, "message_id": 321}}),
        _final("готово"),
    ])
    router = FakeRouter("ok", receipt_message_id=654)
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok
    assert [name for name, _args, _ctx in router.calls] == [
        "get_recent_history", "edit_image"]
    assert router.calls[1][1]["target"]["message_id"] == 321
    # The final text replies to the edited image produced inside the loop.
    assert sender.sent == [(CHAT, "готово", 654)]


@pytest.mark.asyncio
async def test_every_n_event_runs_only_the_third_with_event_ref(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "третье",
                "reply_to": {"$ref": "event.message_id"}}],
        trigger={"kind": "event", "event": "message", "every_n": 3})
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, overrides=MemoryOverrides(),
        now_fn=lambda: NOW)
    runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
    for message_id in (1, 2, 3):
        await md.notify_event(
            db, {"event_key": "m-%s" % message_id, "kind": "message",
                 "chat_id": CHAT, "user_id": USER,
                 "message_id": message_id}, now=NOW)
        await runner.run_once(now=NOW)
        if message_id < 3:
            assert sender.sent == []
    assert sender.sent == [(CHAT, "третье", 3)]
    assert created.ok


@pytest.mark.asyncio
async def test_two_participants_get_independent_behavior_overlays(db):
    grant = await _behavior_grant(db)
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store,
        now_fn=lambda: NOW)
    for target, style in ((TARGET, "латиница"), (USER, "пират")):
        await _create(
            db, grant,
            steps=[{"action": "behavior", "mode": "set", "text": style,
                    "expires_at": NOW + 600,
                    "target_user_id": {"$ref": "targets.addressed_user_id"}}],
            targets={"addressed_user_id": target})
        await md.DirectiveRunner(
            db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert store.users[(CHAT, TARGET)]["core_text"] == "латиница"
    assert store.users[(CHAT, USER)]["core_text"] == "пират"
    assert store.chat == {}
    from datetime import datetime, timezone

    from services.shop_personality_effect import PersonalityEffect

    grant = await _behavior_grant(db)
    await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                "expires_at": NOW + 600}])
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store, now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert store.chat.get(CHAT) is not None
    await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), admin_verified=True,
        now=NOW)
    effect = PersonalityEffect(
        db=db, overrides=store,
        now_fn=lambda: datetime.fromtimestamp(NOW + 1, tz=timezone.utc))
    cleaned = await effect.maintain(limit=10)
    assert cleaned
    assert store.chat.get(CHAT) is None


@pytest.mark.asyncio
async def test_loop_cannot_call_a_tool_the_plan_did_not_declare(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ищи",
                "tools": ["execute_web_search"]}])
    llm = LoopLLM([
        _tool_call("p1", "recognize_image", {"target": {"chat_id": CHAT,
                                                        "message_id": 1}}),
        _final("не должно дойти"),
    ])
    router = FakeRouter("ok")
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert router.calls == []
    assert sender.sent == []
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.last_error == md.REASON_LOOP_TOOL_FORBIDDEN


@pytest.mark.asyncio
async def test_terminated_behavior_sweep_skips_expired_terms(db):
    grant = await _behavior_grant(db)
    live = await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "a",
                "expires_at": NOW + 600}], expires_at=NOW + 600)
    dead = await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "b",
                "expires_at": NOW + 60}], expires_at=NOW + 60)
    await md.cancel_directive(db, live.directive.directive_id,
                              reason="test", now=NOW + 1)
    await md.cancel_directive(db, dead.directive.directive_id,
                              reason="test", now=NOW + 1)
    rows = await md.list_directives(
        db, states={md.STATE_CANCELLED}, step_action="behavior",
        not_expired_before=NOW + 120)
    ids = {row.directive_id for row in rows}
    assert live.directive.directive_id in ids
    assert dead.directive.directive_id not in ids


@pytest.mark.asyncio
async def test_cancelled_behavior_overlay_cleared_by_terminated_sweep(db):
    """Regression: the terminated-behavior query produced invalid SQL, so a
    cancelled participant overlay was never restored by maintenance."""
    from datetime import datetime, timezone

    from services.shop_personality_effect import PersonalityEffect

    grant = await _behavior_grant(db)
    created = await _create(
        db, grant,
        steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                "expires_at": NOW + 600,
                "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        trigger={"kind": "interval", "every": 60, "until": NOW + 600},
        expires_at=NOW + 600,
        targets={"addressed_user_id": TARGET})
    store = MemoryOverrides()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FakeSender(), db=db, overrides=store,
        now_fn=lambda: NOW + 60)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW + 60)
    assert store.users[(CHAT, TARGET)] is not None
    await md.cancel_directive(
        db, created.directive.directive_id, reason="test", now=NOW + 61)
    effect = PersonalityEffect(
        db=db, overrides=store,
        now_fn=lambda: datetime.fromtimestamp(NOW + 62, tz=timezone.utc))
    assert created.directive.directive_id in await effect.maintain(limit=10)
    assert store.users.get((CHAT, TARGET)) is None


# ---------------------------------------------------------------------------
# 3. loop
# ---------------------------------------------------------------------------

class LoopLLM:
    def __init__(self, answers, plain_text="итог"):
        self.answers = list(answers)
        self.plain_text = plain_text
        self.chat_calls = 0
        self.plain_calls = 0

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None, **kwargs):
        self.chat_calls += 1
        if not self.answers:
            return LLMChatResult(content=self.plain_text, tool_calls=None,
                                 finish_reason="stop")
        return self.answers.pop(0)

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.plain_calls += 1
        return self.plain_text


def _tool_call(call_id, name, arguments):
    return LLMChatResult(
        content=None,
        tool_calls=[LLMToolCall(id=call_id, name=name,
                                arguments=json.dumps(arguments))],
        finish_reason="tool_calls")


def _final(text):
    return LLMChatResult(content=text, tool_calls=None, finish_reason="stop")


@pytest.mark.asyncio
async def test_loop_final_text_delivered_once_and_not_after_restart(db):
    grant = await _issue(db)
    await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ответь кратко",
                "tools": ["execute_web_search"]}])
    llm = LoopLLM([_final("финальный ответ")])
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    assert await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert sender.sent == [(CHAT, "финальный ответ", None)]
    # A restart / second tick sees no due work and does not send again.
    assert await md.DirectiveRunner(
        db, executor=executor, worker_id="r2").run_once(now=NOW + 1)
    assert len(sender.sent) == 1


class RacingLLM:
    """Perform a durable mutation inside the final generation, then answer."""

    def __init__(self, race):
        self._race = race
        self.chat_calls = 0

    async def generate_chat(self, messages, **kwargs):
        self.chat_calls += 1
        await self._race()
        return LLMChatResult(content="ФИНАЛ", tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, **kwargs):
        return "x"


@pytest.mark.asyncio
async def test_loop_cancel_during_final_generation_sends_nothing(db):
    """F1: a cancel committed while the final text is generated must win."""
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ответь",
                "tools": ["execute_web_search"]}])
    sender = FakeSender()

    async def cancel_inside_generation():
        result = await md.cancel_directive(
            db, created.directive.directive_id, reason="test_cancel",
            now=NOW)
        assert result.ok

    llm = RacingLLM(cancel_inside_generation)
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert sender.sent == []
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_CANCELLED
    assert final.reason == "test_cancel"


@pytest.mark.asyncio
async def test_loop_emergency_stop_during_final_generation_sends_nothing(db):
    """F1: an emergency stop committed during the final generation wins."""
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ответь",
                "tools": ["execute_web_search"]}])
    sender = FakeSender()

    async def stop_inside_generation():
        await grants.engage_emergency_stop(
            db, scope_key=grants.scope_key_for(CHAT), admin_verified=True,
            now=NOW)

    llm = RacingLLM(stop_inside_generation)
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert sender.sent == []
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_FAILED
    assert final.last_error == md.REASON_LOOP_DELIVERY_BLOCKED


@pytest.mark.asyncio
async def test_loop_clean_final_delivery_after_gate_sends_once(db):
    """The new pre-send gate must not suppress a still-authorized loop."""
    grant = await _issue(db)
    await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ответь",
                "tools": ["execute_web_search"]}])
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        llm=LoopLLM([_final("финальный ответ")]),
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok
    assert sender.sent == [(CHAT, "финальный ответ", None)]


@pytest.mark.asyncio
async def test_loop_gated_proxy_stops_on_emergency_stop(db):
    grant = await _issue(db)
    await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ищи",
                "tools": ["execute_web_search"]}])
    llm = LoopLLM([
        _tool_call("c1", "execute_web_search", {"query": "a"}),
        _tool_call("c2", "execute_web_search", {"query": "b"}),
        _final("не должно дойти"),
    ])

    class StoppingRouter:
        def __init__(self):
            self.calls = 0

        async def dispatch(self, name, arguments, ctx):
            self.calls += 1
            await grants.engage_emergency_stop(
                db, scope_key=grants.scope_key_for(CHAT),
                admin_verified=True, now=NOW)
            return "ok"

    router = StoppingRouter()
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert router.calls == 1
    assert sender.sent == []


@pytest.mark.asyncio
async def test_loop_gated_proxy_stops_on_directive_cancel(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ищи",
                "tools": ["execute_web_search"]}])
    llm = LoopLLM([
        _tool_call("c1", "execute_web_search", {"query": "a"}),
        _tool_call("c2", "execute_web_search", {"query": "b"}),
        _final("не должно дойти"),
    ])
    directive_id = created.directive.directive_id

    class CancellingRouter:
        def __init__(self):
            self.calls = 0

        async def dispatch(self, name, arguments, ctx):
            self.calls += 1
            await md.cancel_directive(
                db, directive_id, reason="test_cancel", now=NOW)
            return "ok"

    router = CancellingRouter()
    sender = FakeSender()
    executor = md.build_tool_executor(
        router, None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert router.calls == 1
    assert sender.sent == []
    final = await md.get_directive(db, directive_id)
    assert final.state == md.STATE_CANCELLED


@pytest.mark.asyncio
async def test_loop_no_progress_uses_existing_policy_and_delivers_final(db):
    grant = await _issue(db)
    await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "ищи",
                "tools": ["execute_web_search"]}])
    # The same call repeats: the existing loop suppresses duplicates, reaches
    # no_progress and finalizes via the existing LLM path (no new limit).
    llm = LoopLLM([
        _tool_call("c1", "execute_web_search", {"query": "a"}),
        _tool_call("c2", "execute_web_search", {"query": "a"}),
        _tool_call("c3", "execute_web_search", {"query": "a"}),
        _tool_call("c4", "execute_web_search", {"query": "a"}),
    ], plain_text="финал по данным")
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter("данные"), None, sender=sender, db=db, llm=llm,
        overrides=MemoryOverrides(), now_fn=lambda: NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="r1").run_once(now=NOW)
    assert result.ok
    assert sender.sent == [(CHAT, "финал по данным", None)]


# ---------------------------------------------------------------------------
# 4. compiler and pins
# ---------------------------------------------------------------------------

def test_compiler_accepts_full_event_surface_and_typed_steps():
    from services import shop_task_plan as planner

    plan = {
        "steps": [
            {"action": "tool", "tool": "recognize_image",
             "arguments": {"target": {
                 "chat_id": {"$ref": "event.chat_id"},
                 "message_id": {"$ref": "event.message_id"}}}},
            {"action": "behavior", "mode": "set", "text": "латиница",
             "expires_at": NOW + 600,
             "target_user_id": {"$ref": "event.user_id"}},
            {"action": "loop", "goal": "разбери фото",
             "tools": ["execute_web_search"]},
            {"action": "deliver", "text": "итог",
             "reply_to": {"$ref": "event.message_id"}},
        ],
        "trigger": {"kind": "event", "event": "photo", "chat_id": CHAT,
                    "user_id": TARGET, "message_id": 777,
                    "reply_to_bot": True, "has_media": True,
                    "media_kind": "photo", "text_contains": "смотри",
                    "every_n": 3},
        "expires_at": NOW + 3600,
        "targets": {"addressed_user_id": TARGET},
    }
    parsed = planner.parse_plan(
        plan, allowed_tools={"recognize_image", "execute_web_search"},
        now=NOW)
    assert parsed is not None
    assert parsed["trigger"]["every_n"] == 3
    assert parsed["trigger"]["media_kind"] == "photo"
    assert [step["action"] for step in parsed["steps"]] == [
        "tool", "behavior", "loop", "deliver"]


def test_compiler_rejects_privileged_tool_and_unknown_loop_tool():
    from services import shop_task_plan as planner

    base = {"trigger": {"kind": "at", "at": NOW + 60},
            "expires_at": NOW + 600}
    privileged = dict(base, steps=[
        {"action": "tool", "tool": "get_bot_health", "arguments": {}}])
    assert planner.parse_plan(
        privileged, allowed_tools={"get_bot_health", "execute_web_search"},
        now=NOW) is None
    unknown_loop = dict(base, steps=[
        {"action": "loop", "goal": "x", "tools": ["made_up_tool"]}])
    # The loop tool must be in the chat's announced allowlist; an invented
    # name is refused at compile time.
    assert planner.parse_plan(
        unknown_loop, allowed_tools={"execute_web_search"}, now=NOW) is None


def test_compiler_tool_allowlist_uses_capability_metadata():
    from services import managed_directives as directives
    from services import tool_schemas

    names = directives.safe_loop_tool_names(tool_schemas.TOOL_CALLING_TOOLS)
    assert "execute_web_search" in names
    assert "recognize_image" in names
    assert "get_bot_health" not in names
    assert "inspect_runtime" not in names
    assert "read_source_code" in names
    assert "prompt_readback" not in names


def test_task_plan_prompt_pins_match_registry():
    from services import prompt_registry as pr

    pr.reset_cache()
    spec = pr.block("shop.task_plan")
    assert spec is not None
    assert spec.code_source == \
        "services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT"
    text = pr.factory_text("shop.task_plan")
    label, seal = pr.FACTORY_REVISION_SEALS["shop.task_plan"]
    assert pr.FACTORY_REVISION_LABELS["shop.task_plan"] == label
    assert seal == pr.sha12(text)
    assert pr.factory_set_fingerprint() == pr.FACTORY_SET_SHA256_12
