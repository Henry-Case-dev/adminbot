"""IDENTITY-MEDIA-DELIVERY-INCIDENT-01 focused regressions.

Covers the production identity incident (name/alias vs canonical Telegram
user_id, role separation, overlapping aliases, nickname change, third-person
quote/reply), the media delivery incident (HTML/JSON/corrupt bytes rejection,
real image delivered as photo even with .bin/no extension, valid document
preserved, truthful tool result) and the live 2.58.363 reply-link defect (user
reply to bot falls back to stale 1419 target).
"""
from __future__ import annotations

import base64
import json
import tempfile
import time
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.settings import Settings
from services import chat_delivery_decision as cdd
from services import direct_l1 as l1
from services import media_artifacts
from services import social_turn_frame as stf
from services import turn_message_refs as tmrefs
from services import universal_capabilities as uc
from services.summary_aliases import AliasResolver
from services.database import DatabaseService

CHAT = -1001234567890
USER_A = 42115912
USER_B = 138811255
USER_C = 155169707
BOT_ID = 8802473181

# Real 1x1 PNG (valid IHDR/IDAT/IEND and CRC).
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
HTML_STUB = (b'<!DOCTYPE html><html lang="en"><head><title>Just a moment...'
             b'</title><meta http-equiv="Content-Type" content="text/html;'
             b' charset=UTF-8"></head><body>challenge</body></html>')
JSON_AUTH = b'{"status":"error","error":"unauthorized","message":"auth required"}'
XML_STUB = b'<?xml version="1.0"?><error><code>denied</code></error>'
MP4 = bytes.fromhex(
    "0000001c6674797069736f6d0000020069736f6d69736f326d703431"
    "000000086d6f6f76000000186d64617400000000000000000000000000000000")
GIF = (b"GIF89a" + b"\x01\x00\x01\x00" + b"\x80\x00\x00"
       + b"\x00" * 6 + b";")


def _resolver(mapping: dict[int, str]) -> AliasResolver:
    return AliasResolver(json.dumps({str(k): v for k, v in mapping.items()}))


def _live_user(uid: int, first_name: str, username: str = ""):
    user = MagicMock()
    user.id = uid
    user.first_name = first_name
    user.last_name = ""
    user.username = username or None
    return user


def _live_message(*, tg_id: int, user_id: int, text: str = "текст",
                  first_name: str = "", username: str = "", reply=None,
                  quote_text=None, date: int | None = None):
    m = MagicMock()
    m.message_id = tg_id
    m.text = text
    m.caption = None
    m.photo = None
    m.chat = SimpleNamespace(id=CHAT, type="supergroup")
    m.from_user = _live_user(user_id, first_name or f"user{user_id}",
                             username)
    m.reply_to_message = reply
    m.quote = SimpleNamespace(text=quote_text) if quote_text else None
    m.date = date if date is not None else int(time.time())
    return m


async def _db(tmp_path) -> DatabaseService:
    db = DatabaseService(str(tmp_path / "incident364.db"))
    await db.initialize()
    return db


async def _insert(db, *, tg_id: int, user_id: int, author_name: str,
                  text: str = "текст", age_s: int = 10,
                  reply_to_id: int | None = None,
                  quote_author_id: int | None = None) -> int:
    cursor = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "media_type, author_name, is_forward, tg_message_id, reply_to_id, "
        "quote_author_id) VALUES (?, ?, ?, ?, 'text', ?, 0, ?, ?, ?)",
        (user_id, CHAT, text, int(time.time()) - int(age_s), author_name,
         tg_id, reply_to_id, quote_author_id))
    await db.db.commit()
    return int(cursor.lastrowid)


# ── 1. identity: canonical user_id, trusted names/aliases, distinct roles ───

@pytest.mark.asyncio
async def test_identity_roles_keep_names_bound_to_user_ids(tmp_path):
    db = await _db(tmp_path)
    try:
        parent_row = await _insert(db, tg_id=501, user_id=USER_B,
                                   author_name="Борис", text="родитель",
                                   age_s=30)
        current_row = await _insert(db, tg_id=502, user_id=USER_A,
                                    author_name="Алекс", text="бот, вопрос",
                                    age_s=10, reply_to_id=501,
                                    quote_author_id=USER_C)
        resolver = _resolver({USER_A: "Алекс", USER_B: "Борис",
                              USER_C: "Вера"})
        parent = _live_message(tg_id=501, user_id=USER_B, first_name="Борис")
        msg = _live_message(tg_id=502, user_id=USER_A, first_name="Алекс",
                            text="бот, вопрос", reply=parent,
                            quote_text="фраза Веры")
        window = [
            {"id": parent_row, "tg_message_id": 501, "user_id": USER_B,
             "author_name": "Борис", "text": "родитель",
             "timestamp": int(time.time()) - 30, "media_type": "text",
             "reply_to_id": None},
            {"id": current_row, "tg_message_id": 502, "user_id": USER_A,
             "author_name": "Алекс", "text": "бот, вопрос",
             "timestamp": int(time.time()) - 10, "media_type": "text",
             "reply_to_id": 501, "quote_author_id": USER_C},
        ]
        refs = await tmrefs.build_turn_message_refs(
            db, CHAT, msg, window=window, alias_resolver=resolver)
        assert refs.current.author_user_id == USER_A
        assert refs.current.display_name == "Алекс"
        assert refs.reply_parent.author_user_id == USER_B
        assert refs.reply_parent.display_name == "Борис"
        assert refs.quote_author_user_id == USER_C
        roles = tmrefs.render_roles_line(refs)
        assert f"[user:{USER_A}] Алекс" in roles
        assert f"[user:{USER_B}] Борис" in roles
        assert f"[user:{USER_C}] Вера" in roles

        frame = await stf.build_social_turn_frame(
            chat_id=CHAT, message=msg,
            bundle=SimpleNamespace(reply_addressee=str(USER_B),
                                   quoted_speaker=str(USER_C),
                                   ambiguities=(), branch=()),
            trusted_refs=refs, alias_resolver=resolver)
        assert frame.speaker_user_id == USER_A
        assert frame.reply_parent_author_user_id == USER_B
        assert frame.quote_author_user_id == USER_C
        assert frame.addressed_user_id is None
        hint = stf.render_writer_hint(frame)
        assert f"говорящий [user:{USER_A}]" in hint
        assert f"[user:{USER_A}] Алекс" in hint
        assert f"[user:{USER_B}] Борис" in hint
        assert f"[user:{USER_C}] Вера" in hint
        assert "смысловой адресат" not in hint

        # L1 context carries the same id↔name mapping and current target id.
        l1_text = l1.build_l1_context(
            query="бот, вопрос", current_question="бот, вопрос",
            reply_block="Борис: родитель", window=window,
            trigger_message_id=502, reply_to_message_id=501,
            with_ids=True, preallocated=False, budget_tokens=6000,
            trusted_refs=refs, alias_resolver=resolver)
        assert f"[user:{USER_A}] Алекс" in l1_text
        assert f"[user:{USER_B}] Борис" in l1_text
        assert f"[user:{USER_C}] Вера" in l1_text
        assert f"[msg:{current_row}]" in l1_text
        assert "Цель reply для ответа на входящее сообщение" in l1_text
        assert f"target_message_id={current_row}" in l1_text

        # Writer plan block receives the same social hint / role names.
        plan = l1.normalize_l1_plan({
            "action": "reply", "delivery": "reply",
            "target_message_id": current_row, "target_user_id": USER_A})
        block = l1.build_l2_plan_block(plan, social_hint=hint)
        assert f"[user:{USER_A}] Алекс" in block
        assert f"[user:{USER_B}] Борис" in block
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_identity_overlapping_alias_and_nickname_change(tmp_path):
    db = await _db(tmp_path)
    try:
        resolver_same = _resolver({USER_A: "Саша", USER_B: "Саша"})
        parent = _live_message(tg_id=601, user_id=USER_B, first_name="Саша")
        msg = _live_message(tg_id=602, user_id=USER_A, first_name="Саша",
                            reply=parent)
        frame = await stf.build_social_turn_frame(
            chat_id=CHAT, message=msg, alias_resolver=resolver_same)
        hint = stf.render_writer_hint(frame)
        assert "Саша" not in hint
        assert f"[user:{USER_A}]" in hint
        assert f"[user:{USER_B}]" in hint
        refs = await tmrefs.build_turn_message_refs(
            db, CHAT, msg, alias_resolver=resolver_same)
        roles = tmrefs.render_roles_line(refs)
        assert "Саша" not in roles
        assert f"[user:{USER_A}]" in roles
        assert f"[user:{USER_B}]" in roles

        # Nickname change: live current Telegram nick wins over old DB row.
        old_row = await _insert(db, tg_id=701, user_id=USER_A,
                                author_name="СтароеИмя", text="старое",
                                age_s=60)
        live = _live_message(tg_id=702, user_id=USER_A,
                             first_name="НовоеИмя", text="новое")
        refs2 = await tmrefs.build_turn_message_refs(
            db, CHAT, live, window=[{
                "id": old_row, "tg_message_id": 701, "user_id": USER_A,
                "author_name": "СтароеИмя", "text": "старое",
                "timestamp": int(time.time()) - 60, "media_type": "text",
                "reply_to_id": None}])
        assert refs2.current.display_name == "НовоеИмя"
        # Historical window row of the same uid receives current alias.
        assert refs2.ref_by_row_id(old_row).display_name == "НовоеИмя"
        assert "НовоеИмя" in tmrefs.render_roles_line(refs2)
        l1_stale = l1.build_l1_context(
            query="новое", current_question="новое",
            reply_block="", window=[{
                "id": old_row, "tg_message_id": 701, "user_id": USER_A,
                "author_name": "СтароеИмя", "text": "старое",
                "timestamp": int(time.time()) - 60, "media_type": "text",
                "reply_to_id": None}],
            trigger_message_id=702, reply_to_message_id=None, with_ids=True,
            preallocated=False, budget_tokens=4000, trusted_refs=refs2)
        assert "СтароеИмя" not in l1_stale
        assert "НовоеИмя" in l1_stale
        # Roster map uses live current name over old window author_name.
        from tests.test_direct_chat import _make_service
        svc = _make_service(memory=MagicMock(), db=db, llm=MagicMock())
        roster, _ = svc._participant_roster(
            [{"user_id": USER_A, "author_name": "СтароеИмя",
              "tg_message_id": 701}],
            participants=None, usernames={},
            live_names={USER_A: "НовоеИмя"})
        assert dict(roster)[USER_A] == "НовоеИмя"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_identity_production_case_generic_no_name_swap(tmp_path):
    """Production trace shape: speaker A replies to B; old history by A must
    not make Writer/plan map B's name onto A. Generic names only."""
    db = await _db(tmp_path)
    try:
        old_row = await _insert(db, tg_id=1101, user_id=USER_A,
                                author_name="Автор", text="старое сообщение",
                                age_s=50)
        parent_row = await _insert(db, tg_id=1102, user_id=USER_B,
                                   author_name="Сосед", text="исходная просьба",
                                   age_s=30)
        cur_row = await _insert(db, tg_id=1103, user_id=USER_A,
                                author_name="Автор", text="Бот, сделай",
                                age_s=10, reply_to_id=1102)
        resolver = _resolver({USER_A: "Автор", USER_B: "Сосед"})
        parent = _live_message(tg_id=1102, user_id=USER_B,
                               first_name="Сосед")
        msg = _live_message(tg_id=1103, user_id=USER_A, first_name="Автор",
                            text="Бот, сделай", reply=parent)
        window = [
            {"id": old_row, "tg_message_id": 1101, "user_id": USER_A,
             "author_name": "Автор", "text": "старое сообщение",
             "timestamp": int(time.time()) - 50, "media_type": "text",
             "reply_to_id": None},
            {"id": parent_row, "tg_message_id": 1102, "user_id": USER_B,
             "author_name": "Сосед", "text": "исходная просьба",
             "timestamp": int(time.time()) - 30, "media_type": "text",
             "reply_to_id": None},
            {"id": cur_row, "tg_message_id": 1103, "user_id": USER_A,
             "author_name": "Автор", "text": "Бот, сделай",
             "timestamp": int(time.time()) - 10, "media_type": "text",
             "reply_to_id": 1102},
        ]
        refs = await tmrefs.build_turn_message_refs(
            db, CHAT, msg, window=window, alias_resolver=resolver)
        assert refs.current.author_user_id == USER_A
        assert refs.current.display_name == "Автор"
        assert refs.reply_parent.author_user_id == USER_B
        assert refs.reply_parent.display_name == "Сосед"
        frame = await stf.build_social_turn_frame(
            chat_id=CHAT, message=msg, trusted_refs=refs,
            alias_resolver=resolver)
        hint = stf.render_writer_hint(frame)
        assert f"[user:{USER_A}] Автор" in hint
        assert f"[user:{USER_B}] Сосед" in hint
        # Speaker remains A/Автор; reply-parent B is not the speaker.
        speaker_part = hint.split("говорящий ", 1)[1].split(";", 1)[0]
        assert f"[user:{USER_A}]" in speaker_part
        assert f"[user:{USER_B}]" not in speaker_part
        plan = l1.normalize_l1_plan({
            "action": "reply", "delivery": "reply",
            "target_message_id": cur_row, "target_user_id": USER_A})
        resolved = await cdd.resolve_delivery(
            plan, refs, db=db, chat_id=CHAT, mode="reply",
            require_visible=True)
        assert resolved.is_resolved_reply
        assert resolved.target_tg_id == 1103
        assert resolved.semantic_addressee_user_id == USER_A
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_identity_third_person_discussion_not_addressee_or_speaker():
    """Talking about a third person while replying to someone else keeps all
    four role slots distinct and attaches names only to canonical ids."""
    parent = _live_message(tg_id=801, user_id=USER_B, first_name="Борис",
                            text="а что с Верой?")
    msg = _live_message(tg_id=802, user_id=USER_A, first_name="Алекс",
                        text="Борис, а Вера вообще в курсе?", reply=parent,
                        quote_text="реплика Веры")
    resolver = _resolver({USER_A: "Алекс", USER_B: "Борис", USER_C: "Вера"})
    frame = await stf.build_social_turn_frame(
        chat_id=CHAT, message=msg,
        bundle=SimpleNamespace(reply_addressee=str(USER_B),
                               quoted_speaker=str(USER_C),
                               ambiguities=(), branch=()),
        alias_resolver=resolver)
    assert frame.speaker_user_id == USER_A
    assert frame.reply_parent_author_user_id == USER_B
    assert frame.quote_author_user_id == USER_C
    assert frame.addressed_user_id is None
    hint = stf.render_writer_hint(frame)
    assert f"говорящий [user:{USER_A}]" in hint
    assert f"[user:{USER_A}] Алекс" in hint
    assert f"автор reply-родителя [user:{USER_B}]" in hint
    assert f"[user:{USER_B}] Борис" in hint
    assert f"автор цитаты [user:{USER_C}]" in hint
    assert f"[user:{USER_C}] Вера" in hint
    # No role is substituted for another.
    assert f"говорящий [user:{USER_B}]" not in hint
    assert f"говорящий [user:{USER_C}]" not in hint


@pytest.mark.asyncio
async def test_live_reply_to_bot_full_direct_turn_never_stale_1419(
        tmp_path, monkeypatch):
    """Full real DirectChatService turn for production shape 1419/1420/1421:
    the current user message must be the reply target; a stale target from the
    same author two steps back is rejected and never applied."""
    from tests.test_direct_chat import _make_service
    from tests.test_direct_chat_addressee_social_362 import (
        _Bot, _Memory, _ScriptLLM)
    from tests.test_direct_chat_addressee_social_362 import _run_direct

    db = await _db(tmp_path)
    try:
        old_row = await _insert(db, tg_id=1419, user_id=USER_A,
                                author_name="Собеседник",
                                text="Бот, привет! Как дела?", age_s=90)
        cur_row = await _insert(db, tg_id=1421, user_id=USER_A,
                                author_name="Собеседник",
                                text="А подробнее?", age_s=20,
                                reply_to_id=1420)
        bot_parent = MagicMock()
        bot_parent.message_id = 1420
        bot_parent.from_user = SimpleNamespace(
            id=BOT_ID, first_name="Бот", last_name="", username="bot")
        bot_parent.text = "Привет, дела нормально."
        bot_parent.caption = None
        bot_parent.date = int(time.time()) - 50
        rows = [
            {"id": old_row, "tg_message_id": 1419, "user_id": USER_A,
             "author_name": "Собеседник", "text": "Бот, привет! Как дела?",
             "timestamp": int(time.time()) - 90, "media_type": "text",
             "reply_to_id": None},
            {"id": cur_row, "tg_message_id": 1421, "user_id": USER_A,
             "author_name": "Собеседник", "text": "А подробнее?",
             "timestamp": int(time.time()) - 20, "media_type": "text",
             "reply_to_id": 1420},
        ]

        current_plan = json.dumps({
            "action": "reply", "response_act": "answer", "extent": "auto",
            "confidence": 0.9, "delivery": "reply",
            "target_message_id": cur_row, "target_user_id": USER_A},
            ensure_ascii=False)
        _svc, bot, _db2, _msg, llm = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[current_plan],
            db=db, mem_rows=rows, reply=bot_parent, tg_id=1421,
            user_id=USER_A)
        assert bot.sent and bot.sent[0].get("reply_to_message_id") == 1421
        writer_text = "".join(str(m.get("content"))
                              for m in llm.l2_messages[-1])
        assert f"[user:{USER_A}]" in writer_text
        assert "Цель reply для ответа на входящее сообщение" not in writer_text

        stale_plan = json.dumps({
            "action": "reply", "response_act": "answer", "extent": "auto",
            "confidence": 0.9, "delivery": "reply",
            "target_message_id": old_row, "target_user_id": USER_A},
            ensure_ascii=False)
        _svc2, bot2, _db3, _msg2, _llm2 = await _run_direct(
            tmp_path, monkeypatch, l1_texts=[stale_plan],
            db=db, mem_rows=rows, reply=bot_parent, tg_id=1421,
            user_id=USER_A)
        assert bot2.sent
        assert bot2.sent[0].get("reply_to_message_id") != 1419
    finally:
        await db.close()


# ── 2. media validation and real delivery path ──────────────────────────────

class _FakeBot:
    def __init__(self):
        self.photo: list = []
        self.document: list = []
        self.video: list = []
        self.animation: list = []
        self.text: list = []

    async def send_photo(self, chat_id, photo, **kwargs):
        data = Path(photo.path).read_bytes()
        self.photo.append((chat_id, data, kwargs))
        return SimpleNamespace(message_id=7001)

    async def send_document(self, chat_id, document, **kwargs):
        data = Path(document.path).read_bytes()
        self.document.append((chat_id, data, kwargs))
        return SimpleNamespace(message_id=7002)

    async def send_video(self, chat_id, video, **kwargs):
        data = Path(video.path).read_bytes()
        self.video.append((chat_id, data, kwargs))
        return SimpleNamespace(message_id=7004)

    async def send_animation(self, chat_id, animation, **kwargs):
        data = Path(animation.path).read_bytes()
        self.animation.append((chat_id, data, kwargs))
        return SimpleNamespace(message_id=7005)

    async def send_message(self, chat_id, text, **kwargs):
        self.text.append((chat_id, text))
        return SimpleNamespace(message_id=7003)


class _StreamFetcher:
    payload = PNG

    def __init__(self, *args, **kwargs):
        pass

    async def stream_to_file(self, url, dest_path, **kwargs):
        Path(dest_path).write_bytes(self.payload)
        return len(self.payload)


def _router():
    from services.tool_router import ToolDeps, ToolRouter
    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(), db=None))


def _ctx(bot):
    from services.tool_router import ToolContext
    return ToolContext(CHAT, "принеси файл", bot=bot, user_id=1, run_id="r")


@pytest.fixture
def media_env(monkeypatch, tmp_path):
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    async def _enabled(ctx):
        return True

    monkeypatch.setattr(uc, "_module_download_enabled", _enabled)
    monkeypatch.setattr("services.safe_fetch.SafeFetcher", _StreamFetcher)
    return tmp_path


def test_media_validate_bytes_real_image_and_bad_payloads(tmp_path):
    d = tmp_path
    p_png = d / "pic.png"
    p_png.write_bytes(PNG)
    assert media_artifacts.validate_media_file(
        p_png, filename="pic.png") == ("image/png", "photo")
    p_bin = d / "fetch_media_ezex4_95.bin"
    p_bin.write_bytes(PNG)
    assert media_artifacts.validate_media_file(
        p_bin, filename="fetch_media_ezex4_95.bin") == ("image/png", "photo")
    p_corrupt = d / "corrupt.bin"
    p_corrupt.write_bytes(PNG[:24] + b"broken")
    with pytest.raises(media_artifacts.MediaContentError) as exc:
        media_artifacts.validate_media_file(
            p_corrupt, filename="corrupt.bin")
    assert exc.value.reason == "corrupt_media"
    p_html = d / "page.png"
    p_html.write_bytes(HTML_STUB)
    with pytest.raises(media_artifacts.MediaContentError) as exc:
        media_artifacts.validate_media_file(
            p_html, filename="page.png", declared_mime="image/png")
    assert exc.value.reason == "html_not_media"
    p_json = d / "auth.png"
    p_json.write_bytes(JSON_AUTH)
    with pytest.raises(media_artifacts.MediaContentError) as exc:
        media_artifacts.validate_media_file(
            p_json, filename="auth.png", declared_mime="image/png")
    assert exc.value.reason == "json_not_media"
    p_xml = d / "feed.xml"
    p_xml.write_bytes(XML_STUB)
    with pytest.raises(media_artifacts.MediaContentError) as exc:
        media_artifacts.validate_media_file(
            p_xml, filename="feed.png", declared_mime="image/png")
    assert exc.value.reason == "xml_not_media"
    p_pdf = d / "doc.pdf"
    p_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    assert media_artifacts.validate_media_file(
        p_pdf, filename="doc.pdf") == ("application/pdf", "document")
    # Video/GIF bytes are structurally validated; wrong extension cannot turn
    # HTML/JSON/XML/text/corrupt bytes into a media attachment.
    p_mp4 = d / "clip.mp4"
    p_mp4.write_bytes(MP4)
    assert media_artifacts.validate_media_file(
        p_mp4, filename="clip.mp4") == ("video/mp4", "video")
    p_gif = d / "clip.gif"
    p_gif.write_bytes(GIF)
    assert media_artifacts.validate_media_file(
        p_gif, filename="clip.gif") == ("image/gif", "animation")
    for suffix in (".mp4", ".gif"):
        for idx, payload in enumerate((HTML_STUB, JSON_AUTH, XML_STUB,
                                       b"not a media file",
                                       MP4[:20], GIF[:10])):
            p_bad = d / f"bad{idx}{suffix}"
            p_bad.write_bytes(payload)
            with pytest.raises(media_artifacts.MediaContentError):
                media_artifacts.validate_media_file(
                    p_bad, filename=p_bad.name,
                    trust_media_extension=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("url,expected_photo", [
    ("https://example.com/pic.png", True),
    ("https://example.com/download/fetch_media_abc.bin", True),
    ("https://example.com/image-without-extension", True),
])
async def test_media_real_image_delivered_as_photo_even_bin(
        media_env, monkeypatch, url, expected_photo):
    _StreamFetcher.payload = PNG
    bot = _FakeBot()
    out = json.loads(await uc.send_media(
        _router(), {"source": "link", "media": url}, _ctx(bot)))
    assert out["status"] == "success"
    assert out["kind"] == "photo"
    assert out["mime"] == "image/png"
    assert bot.photo and not bot.document
    assert bot.photo[0][1] == PNG
    # Telegram filename is normalized to the real format, not temp .bin.
    sent_file = bot.photo[0]
    assert sent_file[1] == PNG


@pytest.mark.asyncio
@pytest.mark.parametrize("payload,reason", [
    (PNG[:24] + b"broken", "corrupt_media"),
    (HTML_STUB, "html_not_media"),
    (JSON_AUTH, "json_not_media"),
])
async def test_media_rejected_payload_never_delivered_and_truthful_error(
        media_env, payload, reason):
    _StreamFetcher.payload = payload
    bot = _FakeBot()
    out = json.loads(await uc.send_media(
        _router(),
        {"source": "link", "media": "https://example.com/pic.png"},
        _ctx(bot)))
    assert out["status"] == "error"
    assert out["reason"] == reason
    assert out.get("message")
    assert "message_id" not in out
    assert bot.photo == [] and bot.document == [] and bot.text == []
    # fetch_media also rejects and persists no artifact.
    fetched = json.loads(await uc.fetch_media(
        _router(), {"url": "https://example.com/pic.png"}, _ctx(bot)))
    assert fetched["status"] == "error"
    assert fetched["reason"] == reason
    assert "artifact" not in fetched


@pytest.mark.asyncio
async def test_media_valid_document_preserved(media_env):
    _StreamFetcher.payload = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
    bot = _FakeBot()
    out = json.loads(await uc.send_media(
        _router(),
        {"source": "link", "media": "https://example.com/report.pdf"},
        _ctx(bot)))
    assert out["status"] == "success"
    assert out["kind"] == "document"
    assert out["mime"] == "application/pdf"
    assert bot.document and not bot.photo


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix,payload", [
    (".mp4", HTML_STUB),
    (".mp4", JSON_AUTH),
    (".mp4", XML_STUB),
    (".mp4", b"plain text garbage"),
    (".mp4", MP4[:20]),
    (".gif", HTML_STUB),
    (".gif", JSON_AUTH),
    (".gif", b"GIF89a" + b"\x01\x00\x01\x00" + b"\x00" * 4),
])
async def test_download_media_rejects_invalid_bytes_not_document(
        media_env, monkeypatch, tmp_path, suffix, payload):
    """Legacy download_media validates canonical bytes before any send."""
    from services import media_download
    from services.tool_router import ToolDeps, ToolContext, ToolRouter

    async def _enabled(chat_id):
        return True

    monkeypatch.setattr(media_download, "module_enabled", _enabled)
    path = tmp_path / f"clip{suffix}"
    path.write_bytes(payload)

    class _Downloader:
        async def download(self, url, quality=None):
            return path

    bot = _FakeBot()
    router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                 db=None, downloader=_Downloader()))
    out = json.loads(await router.dispatch(
        "download_media", {"url": f"https://example.com/clip{suffix}"},
        ToolContext(CHAT, "скачай файл", bot=bot, user_id=1)))
    assert out["status"] == "error"
    assert out.get("message")
    assert bot.document == [] and bot.video == []
    assert bot.photo == [] and bot.animation == []
    assert not path.exists()
    # media_send legacy wrapper raises typed validation error before sending.
    path.write_bytes(payload)
    from services import media_send
    with pytest.raises(media_artifacts.MediaContentError) as exc:
        await media_send.send_media(bot, CHAT, path)
    assert exc.value.reason in ("html_not_media", "json_not_media",
                                "xml_not_media", "not_media", "corrupt_media")
    assert bot.document == [] and bot.video == []
    path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_download_media_valid_video_and_gif_delivered_by_type(
        media_env, monkeypatch, tmp_path):
    from services import media_download
    from services.tool_router import ToolDeps, ToolContext, ToolRouter

    async def _enabled(chat_id):
        return True

    monkeypatch.setattr(media_download, "module_enabled", _enabled)
    for suffix, payload, attr in ((".mp4", MP4, "video"),
                                   (".gif", GIF, "animation")):
        path = tmp_path / f"good{suffix}"
        path.write_bytes(payload)

        class _Downloader:
            def __init__(self, p):
                self.p = p

            async def download(self, url, quality=None):
                return self.p

        bot = _FakeBot()
        router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                     db=None, downloader=_Downloader(path)))
        out = json.loads(await router.dispatch(
            "download_media", {"url": f"https://example.com/good{suffix}"},
            ToolContext(CHAT, "скачай файл", bot=bot, user_id=1)))
        assert out["status"] == "success", out
        assert len(getattr(bot, attr)) == 1
        assert getattr(bot, attr)[0][1] == payload
        assert bot.document == []
        assert not path.exists()
    # Valid explicit documents remain documents in the legacy wrapper.
    from services import media_send
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    bot2 = _FakeBot()
    await media_send.send_media(bot2, CHAT, pdf)
    assert bot2.document and bot2.document[0][1] == pdf.read_bytes()


# ── 3. live 2.58.363 stale reply-target regression ─────────────────────────

@pytest.mark.asyncio
async def test_live_reply_to_bot_targets_current_not_stale_1419(tmp_path):
    db = await _db(tmp_path)
    try:
        old_row = await _insert(db, tg_id=1419, user_id=USER_A,
                                author_name="Собеседник",
                                text="Бот, привет! Как дела?", age_s=80)
        cur_row = await _insert(db, tg_id=1421, user_id=USER_A,
                                author_name="Собеседник",
                                text="А подробнее?", age_s=20,
                                reply_to_id=1420)
        bot_parent = _live_message(tg_id=1420, user_id=BOT_ID,
                                   first_name="Бот",
                                   text="Привет, дела нормально...",
                                   date=int(time.time()) - 50)
        msg = _live_message(tg_id=1421, user_id=USER_A,
                            first_name="Собеседник", text="А подробнее?",
                            reply=bot_parent, date=int(time.time()) - 20)
        window = [
            {"id": old_row, "tg_message_id": 1419, "user_id": USER_A,
             "author_name": "Собеседник",
             "text": "Бот, привет! Как дела?",
             "timestamp": int(time.time()) - 80, "media_type": "text",
             "reply_to_id": None},
            {"id": cur_row, "tg_message_id": 1421, "user_id": USER_A,
             "author_name": "Собеседник", "text": "А подробнее?",
             "timestamp": int(time.time()) - 20, "media_type": "text",
             "reply_to_id": 1420},
        ]
        refs = await tmrefs.build_turn_message_refs(
            db, CHAT, msg, window=window)
        assert refs.current.row_id == cur_row
        assert refs.current.tg_message_id == 1421
        assert refs.reply_parent.tg_message_id == 1420

        stale_plan = l1.normalize_l1_plan({
            "action": "reply", "delivery": "reply",
            "target_message_id": old_row, "target_user_id": USER_A})
        stale = await cdd.resolve_delivery(
            stale_plan, refs, db=db, chat_id=CHAT, mode="reply",
            require_visible=True)
        assert stale.status == cdd.ST_REJECTED
        assert stale.reason == cdd.R_TARGET_STALE
        assert stale.effective_form == cdd.FORM_PLAIN
        assert stale.target_tg_id is None and stale.reply_to_tg_id is None

        current_plan = l1.normalize_l1_plan({
            "action": "reply", "delivery": "reply",
            "target_message_id": cur_row, "target_user_id": USER_A})
        current = await cdd.resolve_delivery(
            current_plan, refs, db=db, chat_id=CHAT, mode="reply",
            require_visible=True)
        assert current.is_resolved_reply
        assert current.target_tg_id == 1421
        assert current.semantic_addressee_user_id == USER_A

        # L1 context makes the current incoming [msg:] target explicit.
        l1_text = l1.build_l1_context(
            query="А подробнее?", current_question="А подробнее?",
            reply_block="Базовичок: Привет, дела нормально...",
            window=window, trigger_message_id=1421,
            reply_to_message_id=1420, with_ids=True,
            preallocated=False, budget_tokens=6000, trusted_refs=refs)
        assert f"[msg:{cur_row}]" in l1_text
        assert "Цель reply для ответа на входящее сообщение" in l1_text
        assert f"target_message_id={cur_row}" in l1_text
    finally:
        await db.close()


# ── 4. MEDIA-SOURCE-GROUNDING-01: origin preserved / no history substitute ──

@pytest.mark.asyncio
async def test_source_grounding_external_request_rejects_history_asset(
        media_env, tmp_path):
    from services import media_references as mr
    from services.tool_router import ToolContext

    history = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="history.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    saved = mr.collect_saved_candidates(CHAT)
    assert any(c["asset_id"] == history.asset_id
               and c.get("origin") == media_artifacts.ORIGIN_CHAT_HISTORY
               for c in saved)

    bot = _FakeBot()
    ctx = ToolContext(CHAT, "найди в интернете и пришли фото", bot=bot,
                      user_id=1, external_media_required=True)
    setattr(ctx, "available_media_refs", saved)
    out = json.loads(await uc.send_media(
        _router(), {"asset_id": history.asset_id}, ctx))
    assert out["status"] == "error"
    assert out["reason"] == "source_mismatch"
    assert "истории" in out.get("message", "")
    assert bot.photo == [] and bot.document == []


@pytest.mark.asyncio
async def test_source_grounding_external_fetch_works_and_auto_does_not_substitute(
        media_env, monkeypatch):
    from services import media_references as mr
    from services.tool_router import ToolContext

    history = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="history.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    saved = mr.collect_saved_candidates(CHAT)
    bot = _FakeBot()
    ctx = ToolContext(CHAT, "найди фото кота в интернете и пришли", bot=bot,
                      user_id=1, external_media_required=True)
    setattr(ctx, "available_media_refs", saved)
    _StreamFetcher.payload = PNG
    fetched = json.loads(await uc.fetch_media(
        _router(), {"url": "https://example.com/cat.png"}, ctx))
    assert fetched["status"] == "ok", fetched
    assert fetched["origin"] == media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD
    assert (fetched["artifact"]["origin"]
            == media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD)
    # Missing external result never falls back to the history artifact.
    for args, reasons in (
            ({"url": "https://example.com/missing", "source": "auto"},
             ("not_media", "corrupt_media")),
            ({"source": "auto"}, ("source_mismatch",))):
        if args.get("url"):
            _StreamFetcher.payload = b"not-a-picture"
        bad = json.loads(await uc.fetch_media(_router(), args, ctx))
        assert bad["status"] == "error"
        assert bad["reason"] in reasons
        assert bad.get("artifact") is None
    auto = json.loads(await uc.send_media(
        _router(), {"source": "auto"}, ctx))
    assert auto["status"] == "error"
    assert auto["reason"] == "source_mismatch"
    assert bot.photo == [] and bot.document == []
    # External downloaded artifact can be delivered.
    sent = json.loads(await uc.send_media(
        _router(), {"asset_id": fetched["artifact"]["asset_id"]}, ctx))
    assert sent["status"] == "success", sent
    assert sent["origin"] == media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD
    assert bot.photo and bot.photo[0][1] == PNG


@pytest.mark.asyncio
async def test_source_grounding_intentional_history_resend_still_works(
        media_env):
    from services import media_references as mr
    from services.tool_router import ToolContext

    history = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="history.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    saved = mr.collect_saved_candidates(CHAT)
    bot = _FakeBot()
    ctx = ToolContext(CHAT, "перешли вчерашнее фото из истории", bot=bot,
                      user_id=1, external_media_required=False)
    setattr(ctx, "available_media_refs", saved)
    out = json.loads(await uc.send_media(
        _router(), {"asset_id": history.asset_id}, ctx))
    assert out["status"] == "success", out
    assert out["origin"] == media_artifacts.ORIGIN_CHAT_HISTORY
    assert bot.photo and bot.photo[0][1] == PNG
    # Auto context resolution also intentionally resends the single history
    # candidate when the turn is not external.
    bot2 = _FakeBot()
    ctx2 = ToolContext(CHAT, "перешли вчерашнее фото из истории", bot=bot2,
                       user_id=1, external_media_required=False)
    setattr(ctx2, "available_media_refs", saved)
    auto = json.loads(await uc.send_media(
        _router(), {"source": "auto"}, ctx2))
    assert auto["status"] == "success", auto
    assert auto["origin"] == media_artifacts.ORIGIN_CHAT_HISTORY
    assert bot2.photo and bot2.photo[0][1] == PNG


@pytest.mark.asyncio
async def test_source_grounding_prior_external_artifact_not_substituted(
        media_env):
    """An external artifact from an earlier turn is not a fresh result for a
    new external request; only this turn's fetched external media is."""
    from services import media_references as mr
    from services.tool_router import ToolContext

    prior = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="old-external.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD)
    saved = mr.collect_saved_candidates(CHAT)
    bot = _FakeBot()
    ctx = ToolContext(CHAT, "найди новую фотку в интернете", bot=bot,
                      user_id=1, external_media_required=True)
    setattr(ctx, "available_media_refs", saved)
    rejected = json.loads(await uc.send_media(
        _router(), {"asset_id": prior.asset_id}, ctx))
    assert rejected["status"] == "error"
    assert rejected["reason"] == "source_mismatch"
    assert bot.photo == [] and bot.document == []
    _StreamFetcher.payload = PNG
    fetched = json.loads(await uc.fetch_media(
        _router(), {"url": "https://example.com/fresh.png"}, ctx))
    assert fetched["status"] == "ok", fetched
    sent = json.loads(await uc.send_media(
        _router(), {"asset_id": fetched["artifact"]["asset_id"]}, ctx))
    assert sent["status"] == "success", sent
    assert sent["origin"] == media_artifacts.ORIGIN_EXTERNAL_DOWNLOAD
    assert bot.photo and bot.photo[0][1] == PNG


def test_source_grounding_plan_helper_distinguishes_external_and_history():
    from services import direct_l1 as l1
    external = l1.L1Plan(
        capabilities_needed=("web_search", "media_fetch", "send_media"))
    assert l1.plan_requires_external_media(external) is True
    history = l1.L1Plan(capabilities_needed=("send_media",))
    assert l1.plan_requires_external_media(history) is False
    # media_fetch+send_media alone is not external: it can resend current/
    # reply media via source=reply/current within the same turn.
    reply = l1.L1Plan(
        capabilities_needed=("media_fetch", "send_media"),
        knowledge_origin="conversation_only",
        search_intent="not_applicable")
    assert l1.plan_requires_external_media(reply) is False
    open_world = l1.L1Plan(
        capabilities_needed=("media_fetch", "send_media"),
        knowledge_origin="open_world")
    assert l1.plan_requires_external_media(open_world) is True
    mixed = l1.L1Plan(
        capabilities_needed=("media_fetch", "send_media"),
        knowledge_origin="mixed")
    assert l1.plan_requires_external_media(mixed) is True
    required = l1.L1Plan(
        capabilities_needed=("media_fetch", "send_media"),
        search_intent="required")
    assert l1.plan_requires_external_media(required) is True
    beneficial = l1.L1Plan(
        capabilities_needed=("media_fetch", "send_media"),
        search_intent="beneficial")
    assert l1.plan_requires_external_media(beneficial) is True
    link = l1.L1Plan(capabilities_needed=("media_fetch", "send_media"))
    assert l1.plan_requires_external_media(
        link, resolved_url="https://example.com/x.png") is True
    assert l1.plan_requires_external_media(
        reply, previous_external=True) is True
    info_only = l1.L1Plan(capabilities_needed=("web_search",))
    assert l1.plan_requires_external_media(info_only) is False


@pytest.mark.asyncio
async def test_source_grounding_reply_current_photo_resend_not_external(
        media_env, monkeypatch, tmp_path):
    """Natural reply/current photo resend with media_fetch+send_media is not
    an external turn; a valid .bin image from current/reply stays allowed."""
    from services import direct_l1 as l1
    from services import media_download
    from services import media_references as mr
    from services.tool_router import ToolDeps, ToolContext, ToolRouter

    async def _enabled(chat_id):
        return True

    monkeypatch.setattr(media_download, "module_enabled", _enabled)

    async def fake_download_api(bot_arg, file_id, destination, **kwargs):
        Path(destination).write_bytes(PNG)

    monkeypatch.setattr(media_download, "download_api_file_to_path",
                        fake_download_api)

    class _Db:
        async def get_media_assets_for_message(self, chat_id, message_id):
            return [{"file_id": "fid-reply-bin",
                     "mime": "application/octet-stream",
                     "asset_kind": "document",
                     "filename": "fetch_media_demo.bin"}]

    plan = l1.normalize_l1_plan({
        "action": "reply", "response_act": "answer", "extent": "auto",
        "confidence": 0.9, "delivery": "reply",
        "capabilities_needed": ["media_fetch", "send_media"],
        "knowledge_origin": "conversation_only",
        "search_intent": "not_applicable"})
    assert plan is not None
    # Natural request wording is not consulted: only the structured plan.
    external = l1.plan_requires_external_media(plan)
    assert external is False
    router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                 db=_Db(), downloader=None))
    bot = _FakeBot()
    reply_ctx = ToolContext(
        CHAT, "перешли это фото", bot=bot, user_id=1,
        reply_to_message_id=100, reply_source_message_id=55,
        media_target_message_id=55, external_media_required=external)
    fetched = json.loads(await uc.fetch_media(
        router, {"source": "reply"}, reply_ctx))
    assert fetched["status"] == "ok", fetched
    assert fetched["origin"] == media_artifacts.ORIGIN_REPLY
    assert fetched["artifact"]["mime"] == "image/png"
    assert fetched["artifact"]["kind"] == "photo"
    sent = json.loads(await uc.send_media(
        router, {"source": "reply"}, reply_ctx))
    assert sent["status"] == "success", sent
    assert sent["kind"] == "photo" and sent["mime"] == "image/png"
    assert sent["origin"] == media_artifacts.ORIGIN_REPLY
    assert bot.photo and bot.photo[-1][1] == PNG and not bot.document

    current_ctx = ToolContext(
        CHAT, "пришли это фото", bot=bot, user_id=1,
        reply_to_message_id=100, media_target_message_id=100,
        external_media_required=external)
    auto = json.loads(await uc.send_media(
        router, {"source": "auto"}, current_ctx))
    assert auto["status"] == "success", auto
    assert auto["origin"] == media_artifacts.ORIGIN_CURRENT
    assert auto["kind"] == "photo"
    assert bot.photo[-1][1] == PNG and not bot.document

    # The same media on an actual external-search plan is still blocked when
    # chat history is offered instead of a fresh external result.
    ext_plan = l1.normalize_l1_plan({
        "action": "reply", "response_act": "answer", "extent": "auto",
        "confidence": 0.9, "capabilities_needed": [
            "web_search", "media_fetch", "send_media"],
        "knowledge_origin": "open_world", "search_intent": "required"})
    assert l1.plan_requires_external_media(ext_plan) is True
    history = await media_artifacts.persist_bytes_async(
        CHAT, PNG, filename="history.png", mime="image/png",
        kind="photo", origin=media_artifacts.ORIGIN_CHAT_HISTORY)
    saved = mr.collect_saved_candidates(CHAT)
    ext_ctx = ToolContext(
        CHAT, "найди в интернете и пришли фото", bot=bot, user_id=1,
        external_media_required=True)
    setattr(ext_ctx, "available_media_refs", saved)
    blocked = json.loads(await uc.send_media(
        router, {"asset_id": history.asset_id}, ext_ctx))
    assert blocked["status"] == "error"
    assert blocked["reason"] == "source_mismatch"


@pytest.mark.asyncio
async def test_source_grounding_natural_reply_photo_direct_turn_no_external(
        tmp_path, monkeypatch):
    """Full DirectChatService natural turn: reply photo resend plan with
    media_fetch+send_media must not set external_media_required."""
    from config.settings import Settings
    from services import direct_chat_service as dcs_mod
    from tests.test_direct_chat import _make_service
    from tests.test_direct_chat_addressee_social_362 import (
        _Bot, _Memory, _ScriptLLM)

    monkeypatch.setattr(Settings, "DIRECT_L1_ENABLED", True)
    monkeypatch.setattr(Settings, "DIRECT_DECISION_MAKING_ENABLED", True)
    monkeypatch.setattr(Settings, "PERSONA_ENABLED", False)
    db = await _db(tmp_path)
    try:
        parent_row = await _insert(db, tg_id=9501, user_id=USER_B,
                                   author_name="Сосед", text="вот фото",
                                   age_s=30)
        cur_row = await _insert(db, tg_id=9502, user_id=USER_A,
                                author_name="Автор", text="перешли это фото",
                                age_s=10, reply_to_id=9501)
        rows = [
            {"id": parent_row, "tg_message_id": 9501, "user_id": USER_B,
             "author_name": "Сосед", "text": "вот фото",
             "timestamp": int(time.time()) - 30, "media_type": "text",
             "reply_to_id": None},
            {"id": cur_row, "tg_message_id": 9502, "user_id": USER_A,
             "author_name": "Автор", "text": "перешли это фото",
             "timestamp": int(time.time()) - 10, "media_type": "text",
             "reply_to_id": 9501},
        ]
        plan_json = json.dumps({
            "action": "reply", "response_act": "answer", "extent": "auto",
            "confidence": 0.9, "delivery": "reply",
            "target_message_id": cur_row, "target_user_id": USER_A,
            "capabilities_needed": ["media_fetch", "send_media"],
            "knowledge_origin": "conversation_only",
            "search_intent": "not_applicable"}, ensure_ascii=False)
        llm = _ScriptLLM([plan_json], l2="Готово")
        captured = {}

        async def fake_tool_phase(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(raw=None)

        monkeypatch.setattr(dcs_mod._dx, "run_tool_phase",
                            fake_tool_phase)
        svc = _make_service(memory=_Memory(rows), db=db, llm=llm,
                            tool_router=MagicMock())
        svc._build_user_content = AsyncMock(return_value=[])
        svc._image_pre_gate_block = AsyncMock(return_value=None)
        svc._dig_pre_gate_block = AsyncMock(return_value=None)
        bot = _Bot()
        parent = _live_message(tg_id=9501, user_id=USER_B,
                               first_name="Сосед", text="вот фото")
        parent.photo = [SimpleNamespace(
            file_id="fid-reply-photo", file_unique_id="u-reply-photo",
            width=1, height=1)]
        msg = _live_message(tg_id=9502, user_id=USER_A,
                            first_name="Автор",
                            text="перешли это фото", reply=parent)
        await svc.handle(bot, msg, SimpleNamespace(id=USER_A))
        ctx = captured.get("ctx")
        assert ctx is not None
        assert ctx.external_media_required is False
        assert "media_fetch" in captured["plan"].capabilities_needed
        assert "send_media" in captured["plan"].capabilities_needed
    finally:
        await db.close()
