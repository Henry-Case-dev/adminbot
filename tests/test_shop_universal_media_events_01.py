"""SHOP-UNIVERSAL-MEDIA-EVENTS-01 — durable multimodal references and events.

Focused contracts on the real product code (SQLite durable stores, directive
runner, media artifact layer, task planner). Only external Telegram/LLM edges
are simulated.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.types import Chat, Message, PhotoSize, User

from services import action_grants as grants
from services import action_runtime as ar
from services import managed_directives as md
from services import media_artifacts as ma
from services import media_references as mr
from services import native_media
from services import shop_task_plan as stp
from services.database import DatabaseService
from tests.support.virtual_telegram_sim import VirtualTelegramSession

CHAT = -1001234567890
USER = 501
OTHER_USER = 7002
BOT_ID = 12345
NOW = 1_760_000_000
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000"
    "b51c0c020000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082")
# Monday 2026-12-14 10:00 UTC
MONDAY_10 = int(datetime(2026, 12, 14, 10, 0,
                         tzinfo=timezone.utc).timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    service = DatabaseService(str(tmp_path / "media-events.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue(db, *, chat=CHAT, owner=USER, now=NOW):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-" + uuid.uuid4().hex,
        ttl_seconds=86400, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _create(db, grant, *, steps, trigger=None, limits=None, now=NOW,
                  expires_at=None, chat=CHAT, owner=USER):
    return await md.create_directive(
        db, owner_user_id=owner, chat_id=chat, steps=steps,
        trigger=trigger or {"kind": "event", "event": "message"},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        limits=limits if limits is not None else {"max_runs": 10},
        expires_at=(expires_at if expires_at is not None else now + 7200),
        admin_verified=(chat is None), source_text="поручение", now=now)


def _virtual_bot(chat_id=CHAT, owner_id=USER):
    session = VirtualTelegramSession(
        chat_id=chat_id, owner_id=owner_id, member_count=2, strict=True)
    bot = Bot("42:MEDIA-EVENTS-SIMULATED", session=session)
    return bot, session


def _media_event(*, message_id=60, file_id="fid-1", unique="uniq-1",
                 kind="photo", text="", user_id=USER, chat_id=CHAT,
                 media_kind=None, extra_media=None, client=None):
    media_kind = media_kind or kind
    media = {
        "kind": kind, "file_id": file_id, "file_unique_id": unique,
        "mime": "image/png" if kind == "photo" else "video/mp4",
        "filename": "event.png" if kind == "photo" else "event.mp4",
        "message_id": message_id,
    }
    if extra_media:
        media.update(extra_media)
    return {
        "event_key": "msg:%s:%s:%s" % (chat_id, message_id, media_kind),
        "kind": media_kind,
        "kinds": ["message", media_kind],
        "chat_id": chat_id,
        "user_id": user_id,
        "message_id": message_id,
        "has_media": True,
        "media_kind": media_kind,
        "reply_to_bot": False,
        "text": text,
        "media": media,
    }


# ── 1. durable media layer ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_remote_reference_hydrates_durably_and_prunes_only_unused(
        db, tmp_path):
    ref = ma.register_telegram_reference(
        CHAT, kind="photo", file_id="fid-durable", file_unique_id="uniq-d",
        mime="image/png", filename="dur.png", message_id=77)
    assert ref.stored is False and ref.telegram_file_id == "fid-durable"
    loaded = ma.load_reference(ref.asset_id, chat_id=CHAT)
    assert loaded is not None and loaded.stored is False
    assert loaded.telegram_file_id == "fid-durable"
    # chat scoping
    assert ma.load_reference(ref.asset_id, chat_id=CHAT + 1) is None
    # Hydrate the actual bytes through the simulated external Telegram edge.
    bot, session = _virtual_bot()
    session.register_file("fid-durable", PNG, file_path="photos/dur.png",
                          mime="image/png")
    hydrated = await ma.hydrate_telegram_reference(
        ref.asset_id, chat_id=CHAT, bot=bot, db=db)
    assert hydrated is not None and hydrated.stored is True
    assert hydrated.path.read_bytes() == PNG
    assert hydrated.telegram_file_id == "fid-durable"
    # Simulate restart: open reference from disk sidecar/file only.
    again = ma.load_artifact(ref.asset_id, chat_id=CHAT)
    assert again is not None and again.path.read_bytes() == PNG
    # Active reference protects even with keep=0 and >500 newer artifacts.
    assert ma.track_reference(ref.asset_id, CHAT, ref_kind="obligation",
                              ref_id="ob-live")
    for index in range(510):
        await ma.persist_bytes_async(
            CHAT, b"noise-%d" % index, filename=f"n{index}.png",
            mime="image/png", db=db)
    removed = await ma.prune_artifacts(db=db, keep=0)
    assert ref.asset_id not in removed
    assert ma.load_artifact(ref.asset_id, chat_id=CHAT) is not None
    assert ma.release_reference(ref.asset_id, CHAT, ref_kind="obligation",
                                ref_id="ob-live")
    removed2 = await ma.prune_artifacts(db=db, keep=0)
    assert ref.asset_id in removed2
    assert ma.load_artifact(ref.asset_id, chat_id=CHAT) is None
    assert ma.load_reference(ref.asset_id, chat_id=CHAT) is None


@pytest.mark.asyncio
async def test_pending_event_row_protects_event_media_until_processed(db):
    grant = await _issue(db)
    created = await _create(
        db, grant, steps=[{"action": "noop"}],
        trigger={"kind": "event", "event": "photo",
                 "has_media": True, "media_kind": "photo"})
    assert created.ok
    event = _media_event(file_id="fid-event-protect", unique="uniq-protect")
    await md.notify_event(db, event, now=NOW)
    rows = await (await db.db.execute(
        "SELECT content_json FROM %s WHERE directive_id=?" %
        md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (created.directive.directive_id,))).fetchall()
    content = json.loads(rows[0]["content_json"])
    asset_id = content["media"]["asset_id"]
    # The raw file id is durable in the event row, public projection omits it.
    assert content["media"]["file_id"] == "fid-event-protect"
    # Materialize the descriptor as a stored artifact; active pending event
    # row must protect it from keep=0 cleanup.
    artifact = await ma.store_telegram_bytes_async(
        CHAT, PNG, kind="photo", mime="image/png", filename="event.png",
        file_id="fid-event-protect", file_unique_id="uniq-protect",
        asset_id=asset_id, db=db)
    assert artifact.asset_id == asset_id
    removed = await ma.prune_artifacts(db=db, keep=0)
    assert asset_id not in removed
    # Process the occurrence; once terminal/unreferenced, cleanup removes it.
    executor = lambda step, ctx: _noop(step, ctx)
    result = await md.DirectiveRunner(db, executor=executor,
                                      worker_id="ev-prot").run_once(now=NOW)
    assert result.ok
    await md.prune_event_dedup(db, now=NOW + 30 * 24 * 3600)
    removed2 = await ma.prune_artifacts(db=db, keep=0)
    assert asset_id in removed2


async def _noop(step, ctx):
    return {"ok": True, "result": {"noop": True, "ok": True}}


# ── 2. media reference resolution ──────────────────────────────────────────
def test_extract_descriptor_all_supported_kinds_and_public_no_file_id():
    msg = SimpleNamespace(
        message_id=12,
        photo=[PhotoSize(file_id="p-small", file_unique_id="u1",
                         width=10, height=10),
               PhotoSize(file_id="p-big", file_unique_id="u1",
                         width=100, height=100)],
        video=None, animation=None, voice=None, video_note=None,
        audio=None, document=None, sticker=None)
    desc = mr.extract_media_descriptor(msg)
    assert desc["kind"] == "photo" and desc["file_id"] == "p-big"
    for attr, kind in (("video", "video"), ("voice", "voice"),
                       ("video_note", "video_note"), ("audio", "audio"),
                       ("document", "document"),
                       ("animation", "animation")):
        obj = SimpleNamespace(
            message_id=13, photo=None, video=None, animation=None,
            voice=None, video_note=None, audio=None, document=None,
            sticker=None)
        setattr(obj, attr, SimpleNamespace(
            file_id=f"fid-{kind}", file_unique_id=f"u-{kind}",
            mime_type="", file_name=f"f.{kind}"))
        got = mr.extract_media_descriptor(obj)
        assert got and got["kind"] == kind and got["file_id"] == f"fid-{kind}"
    candidate = mr.collect_turn_media_candidates(CHAT, msg)[0]
    public = mr.public_candidate(candidate)
    assert public["asset_id"].startswith("med_")
    assert "file_id" not in public and "p-big" not in json.dumps(public)
    assert "p-big" not in mr.render_media_references_block([candidate])


def test_candidate_resolution_prefers_unique_and_reports_ambiguity(tmp_path,
                                                                 monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    refs = [
        {"asset_id": "med_" + "1" * 32, "kind": "photo", "source": "saved"},
        {"asset_id": "med_" + "2" * 32, "kind": "photo", "source": "saved"},
    ]
    with pytest.raises(mr.MediaReferenceError) as amb:
        mr.resolve_candidates(refs)
    assert amb.value.reason == mr.REASON_AMBIGUOUS
    assert len(amb.value.candidates) == 2
    one = mr.resolve_candidates(refs, asset_id="med_" + "2" * 32)
    assert one["asset_id"] == "med_" + "2" * 32
    with pytest.raises(mr.MediaReferenceError) as missing:
        mr.resolve_candidates(refs, asset_id="med_" + "3" * 32)
    assert missing.value.reason == mr.REASON_UNAVAILABLE
    token = ar.encode_ref_token(ar.ArtifactRef(
        ref_id="med_" + "1" * 32, chat_scope=CHAT, origin="photo",
        producer="media_store"))
    assert mr.resolve_candidates(
        refs, token=token, chat_id=CHAT)["asset_id"] == "med_" + "1" * 32
    with pytest.raises(mr.MediaReferenceError) as scope:
        mr.resolve_candidates(refs, token=token, chat_id=CHAT + 1)
    assert scope.value.reason == mr.REASON_OUT_OF_SCOPE


def test_native_media_resolver_includes_photo_and_keeps_strict_video():
    msg = SimpleNamespace(
        message_id=14,
        photo=[PhotoSize(file_id="p-fid", file_unique_id="u-p",
                         width=64, height=64)],
        video=None, animation=None, voice=None, video_note=None,
        audio=None, document=None, sticker=None,
        reply_to_message=None)
    resolved = native_media.resolve_message_media(msg)
    assert resolved is not None and resolved.kind == "photo"
    assert native_media.media_suffix(resolved) == ".jpg"
    # Existing strict video resolver remains unchanged for other callers.
    assert native_media.resolve_reply_video(msg) is None


# ── 3. directive deliver media + event execution ───────────────────────────
@pytest.mark.asyncio
async def test_deliver_media_from_saved_reference_actual_bytes_and_restart(
        db, tmp_path):
    artifact = await ma.store_telegram_bytes_async(
        CHAT, PNG, kind="photo", mime="image/png", filename="saved.png",
        db=db)
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "держи",
                "media": {"asset_id": artifact.asset_id}, "reply_to": 55}],
        trigger={"kind": "at", "at": NOW + 1})
    assert created.ok, created.reason_code
    directive_id = created.directive.directive_id
    await db.close()
    # Reopen the durable DB and prune with keep=0 while the directive lives.
    reopened = DatabaseService(str(tmp_path / "media-events.db"))
    await reopened.initialize()
    try:
        removed = await ma.prune_artifacts(db=reopened, keep=0)
        assert artifact.asset_id not in removed
        bot, session = _virtual_bot()
        ex = md.build_tool_executor(None, bot, db=reopened,
                                    now_fn=lambda: NOW + 1)
        result = await md.DirectiveRunner(
            reopened, executor=ex, worker_id="deliver").run_once(now=NOW + 1)
        assert result.ok and result.state == md.STATE_COMPLETED
        assert len(session.media_sent) == 1
        sent = session.media_sent[0]
        assert sent["kind"] == "photo"
        assert sent["data"] == PNG
        assert sent["reply_to_message_id"] == 55
        # The actual effect exists; not a text placeholder.
        assert sent["sha256"] == artifact.sha256
        final = await md.get_directive(reopened, directive_id)
        assert final.run_count == 1
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_event_media_delivered_to_executor_and_sent_after_restart(
        db, tmp_path):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": "ответ на фото",
                "media": {"source": "event"},
                "reply_to": {"$ref": "event.message_id"}}],
        trigger={"kind": "event", "event": "photo",
                 "has_media": True, "media_kind": "photo"})
    assert created.ok, created.reason_code
    event = _media_event(
        message_id=61, file_id="fid-event-send",
        unique="uniq-event-send", text="Вот кот")
    notified = await md.notify_event(db, event, now=NOW)
    assert created.directive.directive_id in notified.scheduled
    # Event remains durable across a restart before execution.
    await db.close()
    reopened = DatabaseService(str(tmp_path / "media-events.db"))
    await reopened.initialize()
    try:
        bot, session = _virtual_bot()
        session.register_file("fid-event-send", PNG,
                              file_path="photos/cat.png", mime="image/png")
        ex = md.build_tool_executor(None, bot, db=reopened,
                                    now_fn=lambda: NOW + 1)
        result = await md.DirectiveRunner(
            reopened, executor=ex, worker_id="event-media").run_once(
                now=NOW + 1)
        assert result.ok
        assert len(session.media_sent) == 1
        sent = session.media_sent[0]
        assert sent["kind"] == "photo" and sent["data"] == PNG
        assert sent["reply_to_message_id"] == 61
        # Hydrated durable resource now exists in the media layer under the
        # event's asset id.
        rows = await (await reopened.db.execute(
            "SELECT content_json FROM %s WHERE directive_id=?" %
            md.ACTION_DIRECTIVE_EVENTS_TABLE,
            (created.directive.directive_id,))).fetchall()
        asset_id = json.loads(rows[0]["content_json"])["media"]["asset_id"]
        loaded = ma.load_artifact(asset_id, chat_id=CHAT)
        assert loaded is not None and loaded.path.read_bytes() == PNG
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_event_media_in_loop_prompt_without_raw_file_id_and_tool_step(
        db):
    class CaptureLLM:
        def __init__(self):
            self.prompts = []

        async def generate_chat(self, messages, *, temperature=None, tools=None,
                                tool_choice="auto", chat_id=None, **kwargs):
            self.prompts.append("\n".join(
                str(m.get("content") or "") for m in messages or ()))
            from services.llm_client import LLMChatResult
            return LLMChatResult(content="Вижу фото кота.", tool_calls=None,
                                 finish_reason="stop")

        async def generate(self, messages, **kwargs):
            return "ok"

    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "loop", "goal": "Разбери фото события.",
                "tools": ["execute_web_search"]}],
        trigger={"kind": "event", "event": "photo",
                 "has_media": True, "media_kind": "photo"})
    assert created.ok
    event = _media_event(file_id="fid-loop-secret", unique="uniq-loop",
                         text="Подпись")
    await md.notify_event(db, event, now=NOW)
    bot, session = _virtual_bot()
    sent = []

    async def sender(chat_id, text, reply_to=None):
        sent.append((chat_id, text, reply_to))
        return 9001

    class _Router:
        async def dispatch(self, name, arguments, ctx):
            return "{}"

    llm = CaptureLLM()
    ex = md.build_tool_executor(_Router(), bot, sender=sender, db=db, llm=llm,
                                now_fn=lambda: NOW + 1)
    result = await md.DirectiveRunner(db, executor=ex,
                                      worker_id="loop-media").run_once(
        now=NOW + 1)
    assert result.ok
    prompt = llm.prompts[0]
    assert "Подпись" in prompt
    assert "[медиа: photo tg:60]" in prompt
    assert "Медиа-ссылка события:" in prompt
    assert "asset_id=med_" in prompt
    assert "fid-loop-secret" not in prompt
    assert sent and sent[0][1] == "Вижу фото кота."


@pytest.mark.asyncio
async def test_tool_step_media_reference_previous_result_and_event_ref(
        db):
    store_asset = await ma.store_telegram_bytes_async(
        CHAT, PNG, kind="photo", mime="image/png", filename="stored.png",
        db=db)

    class FakeRouter:
        def __init__(self):
            self.calls = []

        async def dispatch(self, name, arguments, ctx):
            self.calls.append((name, arguments, ctx))
            return json.dumps({
                "status": "ok",
                "artifact": {"asset_id": store_asset.asset_id,
                             "kind": "photo",
                             "sha256": store_asset.sha256},
            })

    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[
            {"action": "tool", "tool": "fetch_media", "arguments": {}},
            {"action": "deliver",
             "media": {"$ref": "steps.0.artifact"},
             "reply_to": {"$ref": "event.message_id"}},
        ],
        trigger={"kind": "event", "event": "message", "user_id": USER})
    assert created.ok, created.reason_code
    await md.notify_event(db, {
        "event_key": "msg:%s:70:message" % CHAT, "kind": "message",
        "kinds": ["message"], "chat_id": CHAT, "user_id": USER,
        "message_id": 70, "has_media": False, "media_kind": "",
        "reply_to_bot": False, "text": "отправь это"},
        now=NOW)
    bot, session = _virtual_bot()
    ex = md.build_tool_executor(FakeRouter(), bot, db=db,
                                now_fn=lambda: NOW + 1)
    result = await md.DirectiveRunner(db, executor=ex,
                                      worker_id="tool-media").run_once(
        now=NOW + 1)
    assert result.ok and result.steps_run == 2
    assert len(session.media_sent) == 1
    sent = session.media_sent[0]
    assert sent["kind"] == "photo" and sent["data"] == PNG
    assert sent["reply_to_message_id"] == 70


@pytest.mark.asyncio
async def test_deliver_media_unavailable_is_honest_failure_not_fake_success(db):
    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{"action": "deliver",
                "media": {"asset_id": "med_" + "9" * 32}}],
        trigger={"kind": "at", "at": NOW + 1})
    assert created.ok
    bot, session = _virtual_bot()
    ex = md.build_tool_executor(None, bot, db=db, now_fn=lambda: NOW + 1)
    result = await md.DirectiveRunner(db, executor=ex,
                                      worker_id="missing-media").run_once(
        now=NOW + 1)
    assert result.state == md.STATE_FAILED
    assert session.media_sent == []
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.run_count == 0 and final.last_error


# ── 4. event conditions, dedupe, self-trigger, concurrency ────────────────
def test_event_time_window_weekdays_and_source_filters():
    trigger = {
        "kind": "event", "event": "message", "weekdays": [0, 1, 2, 3, 4],
        "tz": "UTC", "time_window": {"start": "09:00", "end": "18:00"},
        "source": "message",
    }
    event = {"kind": "message", "kinds": ["message"], "chat_id": CHAT,
             "user_id": USER, "message_id": 1, "text": "привет"}
    assert md.event_matches(trigger, event, now=MONDAY_10) is True
    assert md.event_matches(trigger, dict(event, source="callback"),
                            now=MONDAY_10) is False
    # Monday 18:00 is outside [09:00, 18:00); the weekend is outside weekdays.
    monday_18 = MONDAY_10 + 8 * 3600
    assert md.event_matches(trigger, event, now=monday_18) is False
    saturday_10 = MONDAY_10 + 5 * 24 * 3600
    assert md.event_matches(trigger, event, now=saturday_10) is False
    # Overnight window (22:00-02:00) wraps midnight.
    night = {
        "kind": "event", "event": "message", "tz": "UTC",
        "time_window": {"start": "22:00", "end": "02:00"},
    }
    monday_23 = int(datetime(2026, 12, 14, 23, 0,
                             tzinfo=timezone.utc).timestamp())
    tuesday_01 = int(datetime(2026, 12, 15, 1, 0,
                              tzinfo=timezone.utc).timestamp())
    tuesday_03 = int(datetime(2026, 12, 15, 3, 0,
                              tzinfo=timezone.utc).timestamp())
    assert md.event_matches(night, event, now=monday_23) is True
    assert md.event_matches(night, event, now=tuesday_01) is True
    assert md.event_matches(night, event, now=tuesday_03) is False


@pytest.mark.asyncio
async def test_event_notify_dedupes_concurrent_updates_and_ignores_bot(db):
    grant = await _issue(db)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": "ок"}],
        trigger={"kind": "event", "event": "message"})
    event = {
        "event_key": "msg:%s:88:message" % CHAT, "kind": "message",
        "kinds": ["message"], "chat_id": CHAT, "user_id": USER,
        "message_id": 88, "has_media": False, "media_kind": "",
        "reply_to_bot": False, "text": "один update"}
    results = await asyncio.gather(*[
        md.notify_event(db, event, now=NOW + i) for i in range(5)])
    scheduled = sum(1 for item in results if created.directive.directive_id
                    in item.scheduled)
    duplicates = sum(1 for item in results if created.directive.directive_id
                     in item.duplicates)
    assert scheduled == 1 and duplicates == 4
    rows = await (await db.db.execute(
        "SELECT event_key, content_json FROM %s WHERE directive_id=?" %
        md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (created.directive.directive_id,))).fetchall()
    assert len(rows) == 1
    # Self-trigger: a bot-authored event can never schedule the obligation.
    bot_event = dict(event, event_key="msg:%s:89:message" % CHAT,
                     message_id=89, is_bot=True, text="ответ бота")
    ignored = await md.notify_event(db, bot_event, now=NOW + 10)
    assert ignored.scheduled == ()
    rows_after = await (await db.db.execute(
        "SELECT event_key FROM %s WHERE directive_id=?" %
        md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (created.directive.directive_id,))).fetchall()
    assert len(rows_after) == 1
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.event_counter == 1


@pytest.mark.asyncio
async def test_event_participant_filter_and_other_participant_isolation(db):
    grant = await _issue(db)
    silent = await _create(
        db, grant, steps=[{"action": "deliver", "text": "своему"}],
        trigger={"kind": "event", "event": "message", "user_id": USER})
    everyone = await _create(
        db, grant, steps=[{"action": "deliver", "text": "всем"}],
        trigger={"kind": "event", "event": "message"})
    other = {
        "event_key": "msg:%s:91:message" % CHAT, "kind": "message",
        "kinds": ["message"], "chat_id": CHAT, "user_id": OTHER_USER,
        "message_id": 91, "has_media": False, "media_kind": "",
        "reply_to_bot": False, "text": "чужое"}
    res = await md.notify_event(db, other, now=NOW)
    assert silent.directive.directive_id not in res.scheduled
    assert everyone.directive.directive_id in res.scheduled
    own = dict(other, event_key="msg:%s:92:message" % CHAT,
               message_id=92, user_id=USER, text="своё")
    res2 = await md.notify_event(db, own, now=NOW + 1)
    assert silent.directive.directive_id in res2.scheduled
    assert everyone.directive.directive_id in res2.scheduled


# ── 5. task planner media/event contract ───────────────────────────────────
class _PlanLLM:
    def __init__(self, answer):
        self.answer = answer
        self.messages = []

    async def generate(self, messages, **kwargs):
        self.messages.append(messages)
        return self.answer


@pytest.mark.asyncio
async def test_planner_prompt_offers_media_only_by_asset_id_and_validates():
    asset_id = "med_" + "a" * 32
    media_refs = [{
        "asset_id": asset_id, "kind": "photo", "mime": "image/png",
        "filename": "cat.png", "source": "current", "message_id": 61,
        "stored": True, "_file_id": "secret-raw-file-id",
    }]
    answer = json.dumps({
        "steps": [
            {"action": "deliver", "text": "держи фото",
             "media": {"asset_id": asset_id},
             "reply_to": {"$ref": "event.message_id"}}
        ],
        "trigger": {"kind": "event", "event": "message",
                    "weekdays": [0, 1, 2, 3, 4],
                    "time_window": {"start": "09:00", "end": "18:00"}},
        "limits": {"max_runs": 5},
        "expires_at": MONDAY_10 + 7200,
        "preview": {"what": "отправлять фото", "who": "в чат",
                    "when": "по будням", "end": "5 раз"},
    })
    llm = _PlanLLM(answer)
    outcome = await stp.compile_plan_outcome(
        llm=llm, order=SimpleNamespace(chat_id=CHAT, buyer_user_id=USER,
                                       quote=None),
        text="отправляй эту фотографию по будням",
        tools=[{"type": "function", "function": {
            "name": "send_media", "parameters": {
                "type": "object", "properties": {"media": {"type": "string"}}}}}],
        now=MONDAY_10, timezone="Europe/Moscow", media_refs=media_refs)
    assert outcome.ok, (outcome.reason, outcome.detail)
    plan = outcome.plan
    assert plan["trigger"]["weekdays"] == [0, 1, 2, 3, 4]
    assert plan["trigger"]["tz"] == "Europe/Moscow"
    assert plan["trigger"]["time_window"] == {
        "start": "09:00", "end": "18:00"}
    assert plan["steps"][0]["media"] == {"asset_id": asset_id}
    prompt = "\n".join(str(m.get("content") or "")
                       for m in llm.messages[0])
    assert asset_id in prompt
    assert "secret-raw-file-id" not in prompt
    # Invented asset id is rejected with a repairable error.
    invented = json.dumps({
        "steps": [{"action": "deliver",
                   "media": {"asset_id": "med_" + "b" * 32}}],
        "trigger": {"kind": "event", "event": "message"},
        "limits": {"max_runs": 2}, "expires_at": MONDAY_10 + 7200,
    })
    validation = stp.validate_plan(
        invented, allowed_tools=[], now=MONDAY_10,
        timezone="Europe/Moscow", media_refs=media_refs)
    assert validation.plan is None and validation.repairable
    assert "asset_id" in validation.detail
    # Missing media reference is a first-class clarification, not a guess.
    needs = json.dumps({
        "needs": {"parameter": "media",
                  "question": "Пришлите нужное фото или уточните, какое."}
    })
    val_needs = stp.validate_plan(needs, allowed_tools=[], now=MONDAY_10,
                                  timezone="Europe/Moscow",
                                  media_refs=media_refs)
    assert val_needs.plan is None and val_needs.clarification is not None
    assert val_needs.clarification.parameter == "media"


class _Roster:
    def __init__(self):
        self.candidates = (
            SimpleNamespace(ref="u7002", user_id=7002, name="Славик",
                            username="slav_test", aliases=("Славик",),
                            is_bot=False, membership_status="member"),
            SimpleNamespace(ref="u7003", user_id=7003, name="Алексей",
                            username="alex_test", aliases=("Лёха",),
                            is_bot=False, membership_status="member"),
        )

    def prompt_block(self, schema: str = "task_plan") -> str:
        return "\n".join(f"- {c.ref}: {c.name} @{c.username}"
                         for c in self.candidates)

    def get(self, ref):
        return next((c for c in self.candidates if c.ref == ref), None)

    def find_exact(self, value):
        needle = str(value or "").casefold()
        return tuple(c for c in self.candidates
                     if needle in {c.name.casefold(),
                                   str(c.username).casefold(),
                                   *(a.casefold() for a in c.aliases)})


def test_planner_event_author_resolves_roster_ref_and_rejects_invented():
    plan = {
        "steps": [{"action": "deliver", "text": "ответ"}],
        "trigger": {"kind": "event", "event": "message",
                    "author_mention": "@slav_test"},
        "limits": {"max_runs": 3},
        "expires_at": MONDAY_10 + 7 * 86400,
        "targets": {"addressed_user_id": 7002},
    }
    val = stp.validate_plan(
        plan, allowed_tools=[], now=MONDAY_10,
        timezone="Europe/Moscow", roster=_Roster(),
        request_text="отвечай на сообщения @slav_test",
        selected_addressee_user_id=7002)
    assert val.ok, val.detail
    assert val.plan["trigger"]["user_id"] == 7002
    assert "author_mention" not in val.plan["trigger"]
    by_ref = json.loads(json.dumps(plan))
    by_ref["trigger"] = {"kind": "event", "event": "message",
                         "author_mention": "@alex_test"}
    val2 = stp.validate_plan(
        by_ref, allowed_tools=[], now=MONDAY_10,
        timezone="Europe/Moscow", roster=_Roster(),
        request_text="отвечай на сообщения @alex_test",
        selected_addressee_user_id=7002)
    assert val2.ok and val2.plan["trigger"]["user_id"] == 7003
    unknown = json.loads(json.dumps(plan))
    unknown["trigger"] = {"kind": "event", "event": "message",
                          "author_mention": "@nobody_here"}
    val3 = stp.validate_plan(
        unknown, allowed_tools=[], now=MONDAY_10,
        timezone="Europe/Moscow", roster=_Roster(),
        request_text="отвечай на сообщения @nobody_here",
        selected_addressee_user_id=7002)
    assert val3.plan is None and val3.clarification is not None


def test_planner_event_time_condition_requires_chat_timezone():
    plan = {
        "steps": [{"action": "deliver", "text": "ответ"}],
        "trigger": {"kind": "event", "event": "message",
                    "weekdays": [0, 1, 2, 3, 4]},
        "limits": {"max_runs": 3}, "expires_at": MONDAY_10 + 7200,
    }
    val = stp.validate_plan(plan, allowed_tools=[], now=MONDAY_10,
                            timezone="")
    assert val.plan is None
    assert val.reason == stp.REASON_TIMEZONE_MISSING


# ── 6. tool path current/reply/context media actual send + ambiguity ───────
@pytest.mark.asyncio
async def test_send_media_current_photo_actual_send_and_ambiguous_context(
        db, monkeypatch, tmp_path):
    from services import media_download
    from services.tool_router import ToolContext, ToolDeps, ToolRouter
    from tests.test_shop_universal_agency_01_followup import _FakeBot, _router

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    async def fake_download(bot_arg, file_id, destination, **kwargs):
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download)
    bot = _FakeBot()
    router = _router(bot=bot)
    message = Message(
        message_id=61,
        date=datetime.fromtimestamp(NOW, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="П"),
        photo=[PhotoSize(file_id="photo-current", file_unique_id="up",
                         width=10, height=10)],
    )
    ctx = ToolContext(
        CHAT, "отправь эту фотографию", bot=bot, user_id=USER,
        native_media=native_media.resolve_message_media(message))
    payload = json.loads(await router.dispatch(
        "send_media", {"source": "reply"}, ctx))
    assert payload["status"] == "success", payload
    assert payload["kind"] == "photo"
    assert bot.sent_media and bot.sent_media[0][1] == PNG

    # Two saved photos without an explicit choice: ambiguity -> clarification
    # error, never an arbitrary file.
    first = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"1", kind="photo", mime="image/png", filename="1.png")
    second = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"2", kind="photo", mime="image/png", filename="2.png")
    saved = mr.collect_saved_candidates(CHAT)
    assert len(saved) >= 2
    ctx2 = ToolContext(CHAT, "отправь ту фотографию", bot=bot, user_id=USER)
    setattr(ctx2, "available_media_refs", saved)
    amb = json.loads(await router.dispatch("send_media", {"source": "auto"},
                                           ctx2))
    assert amb["status"] == "error"
    assert amb["reason"] == mr.REASON_AMBIGUOUS
    assert len(bot.sent_media) == 1
    # Explicit asset id sends the selected saved resource.
    chosen = json.loads(await router.dispatch(
        "send_media", {"source": "auto", "media": second.asset_id}, ctx2))
    assert chosen["status"] == "success", chosen
    assert len(bot.sent_media) == 2
    assert bot.sent_media[1][1] == PNG + b"2"


@pytest.mark.asyncio
async def test_tool_step_send_media_event_reference_actual_bytes(db):
    from services import universal_capabilities as uc

    grant = await _issue(db)
    created = await _create(
        db, grant,
        steps=[{
            "action": "tool", "tool": "send_media",
            "arguments": {
                "source": "auto",
                "media": {"$ref": "event.media_asset_id"},
                "reply_to_message_id": {"$ref": "event.message_id"},
            },
        }],
        trigger={"kind": "event", "event": "photo",
                 "has_media": True, "media_kind": "photo"},
        limits={"max_runs": 1})
    assert created.ok, created.reason_code
    event = _media_event(file_id="fid-tool-event", unique="uniq-tool-event")
    await md.notify_event(db, event, now=NOW)

    class DelegatingRouter:
        def __init__(self):
            self.deps = SimpleNamespace(db=db)
            self.calls = []

        async def dispatch(self, name, arguments, ctx):
            self.calls.append((name, dict(arguments)))
            if name == "send_media":
                return await uc.send_media(self, arguments, ctx)
            return json.dumps({"status": "error", "reason": "unsupported"})

    bot, session = _virtual_bot()
    session.register_file("fid-tool-event", PNG,
                          file_path="photos/tool_event.png", mime="image/png")
    router = DelegatingRouter()
    ex = md.build_tool_executor(router, bot, db=db,
                                now_fn=lambda: NOW + 1)
    result = await md.DirectiveRunner(db, executor=ex,
                                      worker_id="tool-event").run_once(
        now=NOW + 1)
    assert result.ok and result.state == md.STATE_COMPLETED
    assert len(session.media_sent) == 1
    sent = session.media_sent[0]
    assert sent["kind"] == "photo" and sent["data"] == PNG
    assert sent["reply_to_message_id"] == 60


@pytest.mark.asyncio
async def test_panel_task_checkout_persists_media_refs_for_planner(
        db, monkeypatch, tmp_path):
    from handlers import shop_panel as panel_handler
    from services import media_download
    from services import shop_panel as panel_module
    from services.shop_catalog import ProductKey
    from tests.test_shop_panel import (
        BUYER as PANEL_BUYER, CHAT as PANEL_CHAT, FakeMessage,
        make_stack, setup,
    )

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    async def fake_download(bot_arg, file_id, destination, **kwargs):
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download)
    stack = setup(make_stack())
    try:
        session = await panel_handler._sessions.run_async(
            "create", chat_id=PANEL_CHAT, user_id=PANEL_BUYER,
            product_key=ProductKey.TASK,
            duration_seconds=3600, stage="awaiting_description")
        session.description = "Отправляй эту фотографию по будням"
        message = FakeMessage(
            "Отправляй эту фотографию по будням", user_id=PANEL_BUYER,
            chat_id=PANEL_CHAT, bot=stack.bot, message_id=501,
            photo=[SimpleNamespace(file_id="panel-photo",
                                   file_unique_id="panel-u",
                                   width=64, height=64)])
        refs = await panel_handler._collect_task_media_refs(
            message, session=session, service=stack.service)
        assert refs and refs[0]["asset_id"].startswith("med_")
        assert refs[0]["stored"] is True
        assert "file_id" not in refs[0]
        artifact = ma.load_artifact(refs[0]["asset_id"], chat_id=PANEL_CHAT)
        assert artifact is not None and artifact.path.read_bytes() == PNG
        # Session target/draft carries the durable reference.
        target = panel_module.session_target(session)
        assert target["media_refs"][0]["asset_id"] == refs[0]["asset_id"]
        # Planner seam receives the exact media refs (not raw file id).
        captured = {}

        async def planner(*, order, text):
            captured["media_refs"] = list(getattr(order, "media_refs", ()))
            return {"steps": [{"action": "deliver", "text": "ok"}],
                    "trigger": {"kind": "event", "event": "message"},
                    "limits": {"max_runs": 1},
                    "expires_at": 1_760_100_000}

        stack.service.set_task_planner(planner)
        await stack.service.compile_task_plan(
            chat_id=PANEL_CHAT, text=session.description,
            duration_seconds=3600, buyer_user_id=PANEL_BUYER,
            media_refs=session.media_refs)
        assert captured["media_refs"][0]["asset_id"] == refs[0]["asset_id"]
        assert "panel-photo" not in json.dumps(captured["media_refs"])
    finally:
        panel_handler._panel_service = None
        panel_handler._sessions = panel_module.SessionStore()
        panel_handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_direct_chat_event_entry_photo_reaches_media_send(
        db, monkeypatch):
    from aiogram.dispatcher.event.bases import UNHANDLED
    from handlers import direct_chat as dc_mod

    real_now = int(time.time())
    grant = await _issue(db, now=real_now)
    created = await _create(
        db, grant, now=real_now,
        steps=[{"action": "deliver", "media": {"source": "event"}}],
        trigger={"kind": "event", "event": "photo",
                 "has_media": True, "media_kind": "photo"})
    assert created.ok
    service = SimpleNamespace(db=db, llm=None, handle=lambda *a, **kw: None)
    dc_mod.setup_direct_chat(service, BOT_ID, "test_bot")

    async def _module_off(*args, **kwargs):
        return False

    monkeypatch.setattr(dc_mod.feature_gates, "module_enabled", _module_off)
    message = Message(
        message_id=77,
        date=datetime.fromtimestamp(real_now, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="Покупатель"),
        caption="кот",
        photo=[PhotoSize(file_id="fid-direct", file_unique_id="uniq-direct",
                         width=128, height=128)],
    )
    try:
        outcome = await dc_mod.direct_chat_handler(message, bot=object())
    finally:
        dc_mod.setup_direct_chat(None, None, None)
    assert outcome is UNHANDLED
    rows = await (await db.db.execute(
        "SELECT content_json FROM %s WHERE directive_id=?" %
        md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (created.directive.directive_id,))).fetchall()
    assert len(rows) == 1
    content = json.loads(rows[0]["content_json"])
    assert content["text"] == "кот"
    assert content["media"]["file_id"] == "fid-direct"
    bot, session = _virtual_bot()
    session.register_file("fid-direct", PNG, file_path="photos/direct.png",
                          mime="image/png")
    ex = md.build_tool_executor(None, bot, db=db,
                                now_fn=lambda: real_now + 1)
    result = await md.DirectiveRunner(db, executor=ex,
                                      worker_id="direct-ev").run_once(
        now=real_now + 1)
    assert result.ok
    assert len(session.media_sent) == 1
    sent = session.media_sent[0]
    assert sent["kind"] == "photo" and sent["data"] == PNG


@pytest.mark.asyncio
async def test_previous_chat_attachment_is_available_as_context_after_restart(
        db, monkeypatch, tmp_path):
    from handlers import direct_chat as dc_mod
    from services import media_download

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    service = SimpleNamespace(db=db, llm=None, handle=lambda *a, **kw: None)
    dc_mod.setup_direct_chat(service, BOT_ID, "test_bot")

    async def _module_off(*args, **kwargs):
        return False

    monkeypatch.setattr(dc_mod.feature_gates, "module_enabled", _module_off)
    photo_message = Message(
        message_id=120,
        date=datetime.fromtimestamp(NOW, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="П"),
        caption="фото для памяти",
        photo=[PhotoSize(file_id="fid-context", file_unique_id="uniq-ctx",
                         width=64, height=64)])
    later = Message(
        message_id=121,
        date=datetime.fromtimestamp(NOW + 1, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="П"),
        text="отправь ту фотографию")
    try:
        await dc_mod.direct_chat_handler(photo_message, bot=object())
    finally:
        dc_mod.setup_direct_chat(None, None, None)
    candidates = await mr.collect_turn_media_candidates_async(
        CHAT, later, db=db)
    context = [item for item in candidates if item.get("source") == "context"]
    assert context, candidates
    assert any(item.get("kind") == "photo" for item in context)
    asset_id = context[0]["asset_id"]
    assert "fid-context" not in json.dumps(
        [mr.public_candidate(item) for item in candidates])
    # A later send_media auto resolves the single context photo and hydrates
    # the actual bytes via the simulated Telegram transport.
    async def fake_download(bot_arg, file_id, destination, **kwargs):
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download)
    from services.tool_router import ToolContext
    from tests.test_shop_universal_agency_01_followup import _FakeBot, _router

    bot = _FakeBot()
    router = _router(bot=bot, db=db)
    ctx = ToolContext(CHAT, "отправь ту фотографию", bot=bot, user_id=USER)
    setattr(ctx, "available_media_refs", candidates)
    out = json.loads(await router.dispatch("send_media", {"source": "auto"},
                                           ctx))
    assert out["status"] == "success", out
    assert bot.sent_media and bot.sent_media[0][1] == PNG
    loaded = ma.load_artifact(asset_id, chat_id=CHAT)
    assert loaded is not None and loaded.path.read_bytes() == PNG


def test_panel_draft_store_roundtrips_media_refs_without_ddl(tmp_path):
    from services.shop_catalog import ProductKey
    from services.shop_panel_store import SQLitePanelDraftStore

    path = str(tmp_path / "panel-media-refs.db")
    store = SQLitePanelDraftStore(path)
    session = store.create(
        chat_id=CHAT, user_id=USER, product_key=ProductKey.TASK,
        duration_seconds=3600, stage="awaiting_description")
    session.media_refs = [{
        "asset_id": "med_" + "c" * 32, "kind": "photo",
        "mime": "image/png", "filename": "cat.png",
        "source": "current", "message_id": 61, "stored": True,
    }]
    assert store.save(session) is not None
    store.close()
    reopened = SQLitePanelDraftStore(path)
    try:
        loaded = reopened.by_token(session.token, CHAT, USER)
        assert loaded is not None
        assert loaded.media_refs == session.media_refs
        target = __import__("services.shop_panel", fromlist=["session_target"]
                            ).session_target(loaded)
        assert target["media_refs"] == session.media_refs
    finally:
        reopened.close()


def test_direct_l1_media_context_is_data_and_empty_is_unchanged():
    from services import direct_l1 as l1
    empty = l1.build_l1_context(query="привет", current_question="привет")
    added = l1.build_l1_context(
        query="привет", current_question="привет",
        media_references="<MediaReferences>\n- asset_id=med_x\n</MediaReferences>")
    assert "[МЕДИА]" not in empty
    assert "[МЕДИА]" in added and "med_x" in added


@pytest.mark.asyncio
async def test_media_context_is_scoped_to_conversation_window(db):
    """P0 2026-12-16: old registry media must not enter every prompt.

    The media registry holds all attachments ever ingested for a chat.  The
    model-visible candidate list is limited to the actual conversation window
    (plus the current/replied message), not the entire chat history.
    """
    anchor = int(time.time())
    old_ts = anchor - 30 * 24 * 3600
    smart_rows = []
    asset_rows = []
    for index in range(1, 301):
        mid = 1000 + index
        smart_rows.append((USER, CHAT, f"old {index}", old_ts + index,
                           "photo", mid))
        asset_rows.append((
            f"old-asset-{index}", f"old-key-{index}", CHAT, mid, "photo",
            f"old-file-{index}", f"old-unique-{index}", "", f"old-hash-{index}",
            "image/jpeg", 100, 1, old_ts + index, old_ts + index))
    smart_rows.append((USER, CHAT, "recent photo", anchor, "photo", 5000))
    asset_rows.append((
        "recent-asset", "recent-key", CHAT, 5000, "photo",
        "recent-file-id", "recent-unique", "", "recent-hash",
        "image/jpeg", 100, 1, anchor, anchor))
    smart_rows.append((USER, CHAT, "current text", anchor + 1, "text", 5001))
    await db.db.executemany(
        "INSERT INTO smart_messages "
        "(user_id, chat_id, text, timestamp, media_type, tg_message_id) "
        "VALUES (?,?,?,?,?,?)", smart_rows)
    await db.db.executemany(
        "INSERT INTO mca_media_assets "
        "(asset_id, message_key, chat_id, tg_message_id, asset_kind, file_id, "
        "file_unique_id, size_variant, content_hash, mime, byte_size, "
        "revision, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", asset_rows)
    await db.db.commit()
    current = Message(
        message_id=5001,
        date=datetime.fromtimestamp(anchor + 1, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="П"),
        text="что на фото?")
    candidates = await mr.collect_turn_media_candidates_async(
        CHAT, current, db=db)
    context = [item for item in candidates if item.get("source") == "context"]
    assert len(context) == 1, context
    assert context[0]["_descriptor"]["file_id"] == "recent-file-id"
    block = mr.render_media_references_block(candidates)
    assert len(block) < 2000
    assert "old-file-" not in block
    # The Direct path passes the already-built window ids explicitly.
    explicit = await mr.collect_turn_media_candidates_async(
        CHAT, current, db=db, context_message_ids={5000, 5001})
    explicit_context = [
        item for item in explicit if item.get("source") == "context"]
    assert [item["_descriptor"]["file_id"]
            for item in explicit_context] == ["recent-file-id"]


@pytest.mark.asyncio
async def test_explicit_old_registry_asset_resolves_outside_window(
        db, monkeypatch):
    """P0 2026-12-16 review fix: explicit resolver is not window-scoped.

    A registry-only attachment older than the prompt window without a sidecar
    must still resolve by its chat-scoped asset_id (and explicit message_id),
    while ordinary prompt candidate collection continues to exclude it.
    """
    from services import media_download
    anchor = int(time.time())
    old_ts = anchor - 30 * 24 * 3600
    old_mid = 900001
    file_id = "old-registry-file-id"
    unique_id = "old-registry-unique-id"
    asset_id = ma.telegram_asset_id(
        CHAT, "photo", file_unique_id=unique_id, file_id=file_id)
    await db.db.executemany(
        "INSERT INTO smart_messages "
        "(user_id, chat_id, text, timestamp, media_type, tg_message_id) "
        "VALUES (?,?,?,?,?,?)",
        [(USER, CHAT, "старое фото", old_ts, "photo", old_mid),
         (USER, CHAT, "текущее сообщение", anchor, "text", 9999)])
    await db.db.execute(
        "INSERT INTO mca_media_assets "
        "(asset_id, message_key, chat_id, tg_message_id, asset_kind, file_id, "
        "file_unique_id, size_variant, content_hash, mime, byte_size, "
        "revision, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (asset_id, "old-registry-key", CHAT, old_mid, "photo", file_id,
         unique_id, "", "old-registry-hash", "image/jpeg", 100, 1,
         old_ts, old_ts))
    await db.db.commit()

    current = Message(
        message_id=9999,
        date=datetime.fromtimestamp(anchor, tz=timezone.utc),
        chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
        from_user=User(id=USER, is_bot=False, first_name="П"),
        text="что было на старом фото?")
    candidates = await mr.collect_turn_media_candidates_async(
        CHAT, current, db=db)
    assert all(str(item.get("asset_id") or "") != asset_id
               for item in candidates)

    async def fake_download(bot_arg, requested_file_id, destination, **kwargs):
        assert requested_file_id == file_id
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download)
    ctx = SimpleNamespace(chat_id=CHAT, available_media_refs=[],
                          step_results={})
    artifact = await mr.resolve_deliver_media(
        {"asset_id": asset_id}, ctx, chat_id=CHAT,
        bot=SimpleNamespace(id=BOT_ID), db=db)
    assert artifact is not None and artifact.asset_id == asset_id
    assert artifact.stored and Path(artifact.path).read_bytes() == PNG

    # Explicit message_id resolves the same old registry attachment without a
    # sidecar in the explicit resolver path.
    by_message = await mr.ensure_artifact_for_reference(
        {"message_id": old_mid}, ctx, chat_id=CHAT,
        bot=SimpleNamespace(id=BOT_ID), db=db)
    assert by_message is not None and by_message.asset_id == asset_id
