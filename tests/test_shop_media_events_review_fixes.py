"""Review follow-up contracts for SHOP-UNIVERSAL-MEDIA-EVENTS-01.

Covers B1 media clarification by photo, B2 explicit media mapping aliases,
B3 kind-first delivery routing, B4 active panel draft media protection and
the nonblocking media normalization / captionless semantic / fetch_media
context fixes. Only external Telegram/LLM edges are simulated; product
handlers, stores, planners and media layer are real.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.dispatcher.event.bases import SkipHandler

from handlers import shop as legacy_shop
from handlers import shop_panel as panel_handler
from services import action_grants as grants
from services import action_runtime as ar
from services import managed_directives as md
from services import media_artifacts as ma
from services import media_download
from services import media_references as mr
from services import media_send
from services import shop_panel as panel
from services import shop_task_plan as stp
from services.database import DatabaseService
from services.shop_catalog import (
    ProductKey, normalize_product_payload,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_task_plan import PlanClarification, PlanClarificationRequired
from tests.support.virtual_telegram_sim import VirtualTelegramSession
from tests.test_shop_panel import (
    BUYER, CHAT, NOW, PNG_BYTES, OTHER, FakeMessage, add_effect,
    make_stack, pending_answer, settings_values,
)

PNG = PNG_BYTES
NOW_TS = int(NOW.timestamp())
OTHER_CHAT = CHAT - 1


@pytest.fixture(autouse=True)
def _isolate_panel(monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    legacy_shop.setup_shop(None)
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    legacy_shop.setup_shop(None)


@pytest_asyncio.fixture()
async def db(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    service = DatabaseService(str(tmp_path / "media-events.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


# ── shared helpers ────────────────────────────────────────────────────────
def _task_stack():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = make_stack(effects=effects, values=settings_values())
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _valid_plan():
    return {
        "steps": [{"action": "deliver", "text": "ok"}],
        "trigger": {"kind": "event", "event": "message"},
        "limits": {"max_runs": 1},
        "expires_at": NOW_TS + 10 * 365 * 86400,
        "starts_at": None,
        "targets": {},
        "preview": {"what": "фото", "who": "в этом чате",
                    "when": "по событию", "end": "один запуск"},
    }


class MediaPlanner:
    def __init__(self, outputs=None):
        self.outputs = list(outputs or [])
        self.calls = []

    async def __call__(self, *, order, text):
        self.calls.append({
            "text": str(text or ""),
            "media_refs": [dict(item) for item in (
                getattr(order, "media_refs", None) or ())],
        })
        if self.outputs:
            item = self.outputs.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        return _valid_plan()


async def _create_media_clarification_session(
        *, chat_id=CHAT, user_id=BUYER, parameter="media",
        description="Отправь фото Славику", question="Какое фото отправить?",
        thread_id=None):
    session = await panel_handler._sessions.run_async(
        "create", chat_id=chat_id, user_id=user_id,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", panel_message_id=640,
        panel_message_from_bot=True, thread_id=thread_id)
    session.description = description
    session.session_message_id = 641
    panel.set_session_task_plan_error(
        session, kind="clarification", parameter=parameter, question=question)
    await panel_handler._sessions.run_async("save", session)
    return session


def _photo(file_id="clar-photo", unique="clar-u"):
    return [SimpleNamespace(file_id=file_id, file_unique_id=unique,
                            width=64, height=64)]


def _photo_message(bot, *, message_id=701, user_id=BUYER, chat_id=CHAT,
                   text=None, caption=None, reply_to=None,
                   file_id="clar-photo"):
    msg = FakeMessage(text, user_id=user_id, chat_id=chat_id, bot=bot,
                      message_id=message_id, photo=_photo(file_id))
    if caption is not None:
        msg.caption = caption
    if reply_to is not None:
        msg.reply_to_message = reply_to
    return msg


def _anchor(bot, session):
    return SimpleNamespace(
        message_id=session.session_message_id or session.panel_message_id,
        from_user=SimpleNamespace(id=bot.id, username="adminbot",
                                  first_name="Adminbot", is_bot=True))


@pytest.fixture()
def photo_download(monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    calls = []

    async def fake_download(bot_arg, file_id, destination, **kwargs):
        calls.append(str(file_id))
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download)
    return calls


# ── B1: media clarification answered by a photo ──────────────────────────
@pytest.mark.asyncio
async def test_b1_bare_photo_answers_media_clarification_once(photo_download):
    stack = _task_stack()
    planner = MediaPlanner()
    stack.service.set_task_planner(planner)
    try:
        session = await _create_media_clarification_session()
        token = session.token
        bare = _photo_message(stack.bot, message_id=701)
        assert panel_handler.pending_input_trigger(bare) == "pending_input"
        await panel_handler.shop_panel_pending_input(bare)

        fresh = panel_handler._sessions.by_token(token, CHAT, BUYER)
        assert fresh is not None and fresh.stage == "preview"
        assert fresh.description == "Отправь фото Славику"
        assert len(planner.calls) == 1
        refs = planner.calls[0]["media_refs"]
        assert refs and refs[0]["asset_id"].startswith("med_")
        assert refs[0]["stored"] is True
        assert "file_id" not in json.dumps(refs)
        assert "clar-photo" not in json.dumps(refs)
        artifact = ma.load_artifact(refs[0]["asset_id"], chat_id=CHAT)
        assert artifact is not None and artifact.path.read_bytes() == PNG
        assert panel.session_task_plan(fresh) is not None

        # The exact duplicate delivery is not consumed/recompiled again.
        with pytest.raises(SkipHandler):
            await panel_handler.shop_panel_pending_input(bare)
        assert len(planner.calls) == 1
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_b1_photo_caption_is_optional_and_reply_photo_works(
        photo_download):
    stack = _task_stack()
    planner = MediaPlanner()
    stack.service.set_task_planner(planner)
    try:
        # Caption is merged into the proposal; media ref is still attached.
        session = await _create_media_clarification_session()
        captioned = _photo_message(
            stack.bot, message_id=702,
            caption="Отправь именно это фото кота")
        await panel_handler.shop_panel_pending_input(captioned)
        fresh = panel_handler._sessions.by_token(
            session.token, CHAT, BUYER)
        assert fresh.stage == "preview"
        assert "Отправь именно это фото кота" in fresh.description
        assert "Отправь фото Славику" in fresh.description
        assert len(planner.calls) == 1
        assert planner.calls[0]["media_refs"]
        assert len(photo_download) >= 1
    finally:
        stack.store.close()

    stack2 = _task_stack()
    planner2 = MediaPlanner()
    stack2.service.set_task_planner(planner2)
    try:
        session2 = await _create_media_clarification_session(
            description="Пришли картинку")
        replied = _photo_message(
            stack2.bot, message_id=703,
            reply_to=_anchor(stack2.bot, session2))
        await panel_handler.shop_panel_pending_input(replied)
        fresh2 = panel_handler._sessions.by_token(
            session2.token, CHAT, BUYER)
        assert fresh2.stage == "preview"
        assert fresh2.description == "Пришли картинку"
        assert len(planner2.calls) == 1
        assert planner2.calls[0]["media_refs"]
    finally:
        stack2.store.close()


@pytest.mark.asyncio
async def test_b1_foreign_chat_user_and_non_media_clarification_not_captured(
        photo_download):
    stack = _task_stack()
    planner = MediaPlanner()
    stack.service.set_task_planner(planner)
    try:
        session = await _create_media_clarification_session()
        # Another participant's photo in the same chat.
        foreign = _photo_message(
            stack.bot, message_id=711, user_id=OTHER)
        assert panel_handler.pending_input_trigger(foreign) is None
        assert await panel_handler._shop_panel_pending_input(foreign) is False
        # Same owner in another chat.
        other_chat = _photo_message(
            stack.bot, message_id=712, chat_id=OTHER_CHAT)
        assert panel_handler.pending_input_trigger(other_chat) is None
        assert await panel_handler._shop_panel_pending_input(other_chat) is False
        current = panel_handler._sessions.by_token(
            session.token, CHAT, BUYER)
        assert current.stage == "awaiting_clarification"
        assert not (current.media_refs or [])
        assert planner.calls == []
    finally:
        stack.store.close()

    stack2 = _task_stack()
    planner2 = MediaPlanner()
    stack2.service.set_task_planner(planner2)
    try:
        # A non-media clarification still requires text, not a bare photo.
        session2 = await _create_media_clarification_session(
            parameter="time", question="На когда напомнить?")
        bare = _photo_message(stack2.bot, message_id=713)
        assert panel_handler.pending_input_trigger(bare) is None
        assert await panel_handler._shop_panel_pending_input(bare) is False
        fresh = panel_handler._sessions.by_token(
            session2.token, CHAT, BUYER)
        assert fresh.stage == "awaiting_clarification"
        assert planner2.calls == []
    finally:
        stack2.store.close()


def test_b1_clarification_card_copy_allows_photo_only_for_media():
    from services import shop_panel_store as sps
    media_session = sps.PanelSession(
        token="t1", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", description="Отправь фото")
    panel.set_session_task_plan_error(
        media_session, kind="clarification", parameter="media",
        question="Какое фото отправить?")
    media_view = panel.clarification_view(
        media_session, None, "Какое фото отправить?")
    assert "Пришлите фотографию" in media_view.text
    assert "Ответьте обычным сообщением" not in media_view.text

    time_session = sps.PanelSession(
        token="t2", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", description="Напомни")
    panel.set_session_task_plan_error(
        time_session, kind="clarification", parameter="time",
        question="На когда напомнить?")
    time_view = panel.clarification_view(
        time_session, None, "На когда напомнить?")
    assert "Ответьте обычным сообщением" in time_view.text
    assert "Пришлите фотографию" not in time_view.text


@pytest.mark.asyncio
async def test_b1_l1_continuation_uses_caption_and_photo_media(photo_download):
    stack = _task_stack()
    planner = MediaPlanner()
    stack.service.set_task_planner(planner)
    try:
        session = await _create_media_clarification_session()
        plan = SimpleNamespace(
            request_kind="managed_service", service_id="task",
            service_params=SimpleNamespace(
                relation="continue", description="", duration_seconds=None),
            service_action="", pending_checkout_binding=None)
        message = _photo_message(
            stack.bot, message_id=704, caption="фото кота")
        handled = await panel_handler.execute_service_request(plan, message)
        assert handled is True
        fresh = panel_handler._sessions.by_token(
            session.token, CHAT, BUYER)
        assert fresh.stage == "preview"
        assert "фото кота" in fresh.description
        assert len(planner.calls) == 1
        assert planner.calls[0]["media_refs"
                                 ][0]["asset_id"].startswith("med_")
    finally:
        stack.store.close()


# ── B2: explicit media mapping forms and validation ───────────────────────
@pytest.mark.asyncio
async def test_b2_explicit_media_mapping_forms_resolve_exact_artifact(db):
    first = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"first", kind="photo", mime="image/png",
        filename="first.png", db=db)
    second = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"second", kind="photo", mime="image/png",
        filename="second.png", db=db)
    saved = await mr.collect_saved_candidates_async(CHAT, db=db)
    assert {c["asset_id"] for c in saved} >= {first.asset_id, second.asset_id}
    ctx = SimpleNamespace(chat_id=CHAT, available_media_refs=saved)
    token = ar.encode_ref_token(first.media_ref())
    forms = (
        first.asset_id,
        {"asset_id": first.asset_id},
        {"media": first.asset_id},
        {"ref_id": first.asset_id},
        {"ref": first.asset_id},
        {"token": token},
        {"ref_id": token},
        {"token": first.asset_id},
    )
    for spec in forms:
        artifact = await mr.resolve_deliver_media(
            spec, ctx, chat_id=CHAT, db=db)
        assert artifact.asset_id == first.asset_id, spec
        assert artifact.path.read_bytes() == PNG + b"first"
    # Event candidate + another saved candidate still cannot hijack explicit.
    event_media = {"kind": "photo", "file_id": "fid-other",
                   "mime": "image/png", "filename": "event.png",
                   "message_id": 60}
    artifact = await mr.resolve_deliver_media(
        {"ref_id": second.asset_id}, ctx, chat_id=CHAT, db=db,
        event_media=event_media)
    assert artifact.asset_id == second.asset_id


def test_b2_media_spec_validation_rejects_unsupported_and_conflicting():
    good = "med_" + "a" * 32
    other = "med_" + "b" * 32
    assert md._validate_media_spec({"asset_id": good})[1] is True
    assert md._validate_media_spec({"media": good})[1] is True
    assert md._validate_media_spec({"ref_id": good})[1] is True
    assert md._validate_media_spec({"ref": good})[1] is True
    assert md._validate_media_spec({"token": good})[1] is True
    assert md._validate_media_spec({"token": "ar1:not-valid"})[1] is False
    assert md._validate_media_spec({"ref_id": "garbage"})[1] is False
    assert md._validate_media_spec(
        {"asset_id": good, "ref_id": other})[1] is False
    assert md._validate_media_spec(
        {"asset_id": good, "ref_id": good})[1] is True
    assert md._validate_media_spec(
        {"media": "saved"})[1] is True
    steps, reason = md._validate_steps([{
        "action": "deliver", "media": {"token": "ar1:not-valid"}}])
    assert steps is None and reason == md.REASON_DIRECTIVE_STEP_INVALID


@pytest.mark.asyncio
async def test_b2_explicit_reference_scope_expiry_and_forgery_never_substitute(
        db):
    mine = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"mine", kind="photo", mime="image/png",
        filename="mine.png", db=db)
    foreign = await ma.store_telegram_bytes_async(
        OTHER_CHAT, PNG + b"foreign", kind="photo", mime="image/png",
        filename="foreign.png", db=db)
    my_candidates = await mr.collect_saved_candidates_async(CHAT, db=db)
    other_candidates = await mr.collect_saved_candidates_async(
        OTHER_CHAT, db=db)
    ctx = SimpleNamespace(chat_id=CHAT, available_media_refs=my_candidates)
    other_ctx = SimpleNamespace(
        chat_id=OTHER_CHAT, available_media_refs=other_candidates)

    # Wrong-chat token is rejected by scope, never resolved to my/other file.
    token = ar.encode_ref_token(mine.media_ref())
    with pytest.raises(mr.MediaReferenceError) as wrong_chat:
        await mr.resolve_deliver_media(
            {"token": token}, other_ctx, chat_id=OTHER_CHAT, db=db)
    assert wrong_chat.value.reason == mr.REASON_OUT_OF_SCOPE

    # Expired token is rejected.
    expired = ar.encode_ref_token(ar.MediaRef(
        ref_id=mine.asset_id, chat_scope=CHAT, producer="media_store",
        revision=1, origin="photo", sha256=mine.sha256,
        expires_at=NOW_TS - 10))
    with pytest.raises(mr.MediaReferenceError) as expired_exc:
        await mr.resolve_deliver_media(
            {"token": expired}, ctx, chat_id=CHAT, db=db, )
    assert expired_exc.value.reason == mr.REASON_OUT_OF_SCOPE

    # Forged token rejected.
    with pytest.raises(mr.MediaReferenceError) as forged:
        await mr.resolve_deliver_media(
            {"token": "ar1:AAAA"}, ctx, chat_id=CHAT, db=db)
    assert forged.value.reason == mr.REASON_INVALID

    # Asset id of another chat cannot resolve and must not fall back to a
    # valid local candidate.
    with pytest.raises(mr.MediaReferenceError) as cross_chat:
        await mr.resolve_deliver_media(
            {"ref_id": foreign.asset_id}, ctx, chat_id=CHAT, db=db)
    assert cross_chat.value.reason == mr.REASON_UNAVAILABLE


# ── B3: explicit kind first delivery routing ──────────────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("kind,mime,expected_method,expected_kind,with_caption", [
    ("document", "image/png", "SendDocument", "document", True),
    ("animation", "image/gif", "SendAnimation", "animation", True),
    ("sticker", "image/webp", "SendSticker", "sticker", False),
    ("video_note", "video/mp4", "SendVideoNote", "video_note", False),
    ("voice", "audio/ogg", "SendVoice", "voice", True),
    ("audio", "audio/mpeg", "SendAudio", "audio", True),
    ("video", "video/mp4", "SendVideo", "video", True),
    ("photo", "image/png", "SendPhoto", "photo", True),
    ("document", "audio/mpeg", "SendDocument", "document", True),
    ("document", "video/mp4", "SendDocument", "document", True),
])
async def test_b3_explicit_kind_wins_over_mime_and_preserves_bytes(
        kind, mime, expected_method, expected_kind, with_caption):
    session = VirtualTelegramSession(
        chat_id=CHAT, owner_id=BUYER, member_count=2, strict=True)
    bot = Bot("42:MEDIA-ROUTING-SIMULATED", session=session)
    payload = b"payload-for-" + kind.encode()
    caption = "подпись"
    await media_send.send_media_asset(
        bot, CHAT, content=payload, mime=mime, kind=kind,
        filename="file.bin", reply_to=77, caption=caption)
    assert len(session.media_sent) == 1
    sent = session.media_sent[0]
    assert sent["method"] == expected_method
    assert sent["kind"] == expected_kind
    assert sent["data"] == payload
    assert sent["reply_to_message_id"] == 77
    if with_caption:
        assert sent["caption"] == caption


@pytest.mark.asyncio
async def test_b3_absent_kind_infers_from_mime_and_unsupported_is_honest():
    session = VirtualTelegramSession(
        chat_id=CHAT, owner_id=BUYER, member_count=2, strict=True)
    bot = Bot("42:MEDIA-ROUTING-SIMULATED", session=session)
    await media_send.send_media_asset(
        bot, CHAT, content=b"gif-bytes", mime="image/gif", kind="")
    assert session.media_sent[-1]["method"] == "SendAnimation"
    await media_send.send_media_asset(
        bot, CHAT, content=b"unknown", mime="application/x-unknown", kind="")
    assert session.media_sent[-1]["method"] == "SendDocument"

    with pytest.raises(ValueError) as exc:
        await media_send.send_media_asset(
            bot, CHAT, content=b"x", mime="image/png", kind="location")
    assert "unsupported media kind" in str(exc.value)
    assert len(session.media_sent) == 2


# ── B4: active panel draft refs protect durable media ────────────────────
async def _insert_panel_draft(db, *, token, chat_id, stage, media_refs,
                              expires_at, description="", user_id=BUYER):
    reply_blob = {"_media_refs": list(media_refs)}
    now = int(time.time())
    await db.db.execute(
        "INSERT INTO shop_panel_drafts (token, chat_id, user_id, "
        "product_key, duration_seconds, stage, description, image_file_id, "
        "reply_target_json, preview_text, order_id, intake_session_id, "
        "panel_message_id, session_message_id, revision, superseded, "
        "expires_at, created_at, updated_at) "
        "VALUES (?, ?, ?, 'task', 3600, ?, ?, NULL, ?, '', '', '', "
        "NULL, NULL, 1, 0, ?, ?, ?)",
        (token, int(chat_id), int(user_id), stage, description,
         json.dumps(reply_blob, ensure_ascii=False), int(expires_at),
         now, now))
    await db.db.commit()


@pytest.mark.asyncio
async def test_b4_active_panel_draft_protects_media_across_prune_and_restart(
        db, tmp_path):
    artifact = await ma.store_telegram_bytes_async(
        CHAT, PNG, kind="photo", mime="image/png", filename="draft.png",
        db=db)
    await _insert_panel_draft(
        db, token="active-draft", chat_id=CHAT, stage="preview",
        media_refs=[{"asset_id": artifact.asset_id, "kind": "photo",
                     "stored": True}],
        expires_at=int(time.time()) + 3600)
    # Other chat draft mentioning the same asset id must not protect it
    # (row/chat scope), while the active draft in CHAT must.
    for index in range(505):
        await ma.store_telegram_bytes_async(
            CHAT, b"noise-%d" % index, kind="photo",
            filename=f"n{index}.png", mime="image/png", db=db)
    removed_default = await ma.prune_artifacts(db=db)
    assert artifact.asset_id not in removed_default
    removed_zero = await ma.prune_artifacts(db=db, keep=0)
    assert artifact.asset_id not in removed_zero

    # Restart: durable draft row + artifact still protect and bytes intact.
    await db.close()
    reopened = DatabaseService(str(tmp_path / "media-events.db"))
    await reopened.initialize()
    try:
        removed = await ma.prune_artifacts(db=reopened, keep=0)
        assert artifact.asset_id not in removed
        loaded = ma.load_artifact(artifact.asset_id, chat_id=CHAT)
        assert loaded is not None and loaded.path.read_bytes() == PNG
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_b4_other_chat_terminal_cancelled_and_expired_drafts_cleanup(
        db):
    other_chat_artifact = await ma.store_telegram_bytes_async(
        CHAT + 5, PNG + b"other", kind="photo", mime="image/png",
        filename="other.png", db=db)
    # Draft in another chat cannot protect CHAT artifact.
    chat_artifact = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"chat", kind="photo", mime="image/png",
        filename="chat.png", db=db)
    await _insert_panel_draft(
        db, token="scope-draft", chat_id=CHAT + 5, stage="preview",
        media_refs=[
            {"asset_id": other_chat_artifact.asset_id, "kind": "photo"},
            {"asset_id": chat_artifact.asset_id, "kind": "photo"},
        ],
        expires_at=int(time.time()) + 3600)
    removed = await ma.prune_artifacts(db=db, keep=0)
    assert chat_artifact.asset_id in removed
    assert ma.load_artifact(chat_artifact.asset_id, chat_id=CHAT) is None
    assert other_chat_artifact.asset_id not in removed

    # Terminal/cancelled and expired drafts no longer protect.
    cancelled = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"cancel", kind="photo", mime="image/png",
        filename="cancel.png", db=db)
    await _insert_panel_draft(
        db, token="cancelled-draft", chat_id=CHAT, stage="cancelled",
        media_refs=[{"asset_id": cancelled.asset_id, "kind": "photo"}],
        expires_at=int(time.time()) + 3600)
    expired = await ma.store_telegram_bytes_async(
        CHAT, PNG + b"expired", kind="photo", mime="image/png",
        filename="expired.png", db=db)
    await _insert_panel_draft(
        db, token="expired-draft", chat_id=CHAT, stage="preview",
        media_refs=[{"asset_id": expired.asset_id, "kind": "photo"}],
        expires_at=int(time.time()) - 10)
    removed2 = await ma.prune_artifacts(db=db, keep=0)
    assert cancelled.asset_id in removed2
    assert expired.asset_id in removed2


# ── nonblocking follow-ups ────────────────────────────────────────────────
def test_nb_normalize_product_payload_preserves_public_media_refs():
    asset_id = "med_" + "c" * 32
    target = {
        "text": "Отправь фото",
        "media_refs": [{
            "asset_id": asset_id, "kind": "photo", "mime": "image/png",
            "filename": "cat.png", "source": "current", "message_id": 5,
            "stored": True, "file_id": "raw-telegram-id",
        }],
    }
    payload = normalize_product_payload(target, chat_id=CHAT)
    assert payload is not None
    assert payload["media_refs"] == [{
        "asset_id": asset_id, "kind": "photo", "mime": "image/png",
        "filename": "cat.png", "source": "current", "message_id": 5,
        "stored": True,
    }]
    assert "raw-telegram-id" not in json.dumps(payload)
    assert normalize_product_payload(
        {"text": "x", "media_refs": "bad"}, chat_id=CHAT) is None
    assert normalize_product_payload(
        {"text": "x", "media_refs": [{"kind": "photo"}]},
        chat_id=CHAT) is None


@pytest.mark.asyncio
async def test_nb_panel_session_target_media_refs_survive_quote_normalizer():
    session = panel_handler.panel.PanelSession(
        token="t", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="preview", description="Отправь фото")
    asset_id = "med_" + "d" * 32
    session.media_refs = [{
        "asset_id": asset_id, "kind": "photo", "mime": "image/png",
        "filename": "cat.png", "source": "current", "message_id": 5,
        "stored": True,
    }]
    target = panel.session_target(session)
    payload = normalize_product_payload(target, chat_id=CHAT)
    assert payload["media_refs"][0]["asset_id"] == asset_id


@pytest.mark.asyncio
async def test_nb_captionless_media_semantic_condition_calls_model(db):
    grant_result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=BUYER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="captionless-semantic",
        ttl_seconds=86400, now=NOW_TS)
    grant = grant_result.grant
    created = await md.create_directive(
        db, owner_user_id=BUYER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "event", "event": "photo", "has_media": True,
                 "media_kind": "photo", "semantic": "на фото кот"},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        limits={"max_runs": 2}, expires_at=NOW_TS + 7200,
        admin_verified=False, source_text="фото кота", now=NOW_TS)
    assert created.ok, created.reason_code

    class LLM:
        def __init__(self):
            self.calls = []

        async def generate_background(self, messages, *, purpose, **kwargs):
            self.calls.append((messages, purpose, kwargs))
            return json.dumps({"match": True})

    llm = LLM()
    event = {
        "event_key": "msg:%s:90:photo" % CHAT,
        "kind": "photo", "kinds": ["message", "photo"],
        "chat_id": CHAT, "user_id": BUYER,
        "message_id": 90, "has_media": True, "media_kind": "photo",
        "reply_to_bot": False, "text": "",
        "media": {"kind": "photo", "file_id": "fid-captionless",
                  "file_unique_id": "uniq-captionless",
                  "mime": "image/png", "filename": "cat.png",
                  "message_id": 90},
    }
    notified = await md.notify_event(
        db, event, now=NOW_TS, semantic_llm=llm)
    assert created.directive.directive_id in notified.scheduled
    assert len(llm.calls) == 1
    payload = json.loads(llm.calls[0][0][1]["content"])
    assert payload["condition"] == "на фото кот"
    assert payload["message"] == ""
    assert payload["has_media"] is True
    assert payload["media_kind"] == "photo"
    assert "file_id" not in json.dumps(payload)
    rows = await (await db.db.execute(
        "SELECT content_json FROM %s WHERE directive_id=?" %
        md.ACTION_DIRECTIVE_EVENTS_TABLE,
        (created.directive.directive_id,))).fetchall()
    stored = json.loads(rows[0]["content_json"])
    assert stored["media"]["asset_id"].startswith("med_")


@pytest.mark.asyncio
async def test_nb_fetch_media_resolves_saved_context_reference(
        db, monkeypatch, tmp_path):
    from services import universal_capabilities as uc
    from services.tool_router import ToolContext
    from tests.test_shop_universal_agency_01_followup import _FakeBot, _router

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    async def module_on(chat_id):
        return True

    monkeypatch.setattr(media_download, "module_enabled", module_on)
    artifact = await ma.store_telegram_bytes_async(
        CHAT, PNG, kind="photo", mime="image/png", filename="saved.png",
        db=db)
    bot = _FakeBot()
    router = _router(bot=bot, db=db)
    ctx = ToolContext(CHAT, "пришли сохранённое фото", bot=bot,
                      user_id=BUYER, run_id="fetch-saved")
    payload = json.loads(await router.dispatch("fetch_media", {}, ctx))
    assert payload["status"] == "ok", payload
    assert payload["source_kind"] == "context"
    assert payload["artifact"]["asset_id"] == artifact.asset_id
    assert payload["artifact"]["stored"] is True
    loaded = ma.load_artifact(artifact.asset_id, chat_id=CHAT)
    assert loaded is not None and loaded.path.read_bytes() == PNG
    # No direct url/reply/native source was present.
    assert not bot.sent_media
