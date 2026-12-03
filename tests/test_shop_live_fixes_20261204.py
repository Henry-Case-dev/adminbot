"""Live shop defects 2.58.305 (2026-12-04): purchased image credits and
@mention image addressing.

F2 — a purchased generation pack is consumed once per successful generation
independently of ``flags.budgets_enabled`` (legacy reserve mode), refunded on
generation/delivery failure or cancellation, and cannot overspend.

F3 — the bot's own leading @mention is a real address, so a plain
``@bot Нарисуй …`` request reaches the existing explicit image fast-path.
Other mentions and ordinary text stay ordinary chat.
"""
from __future__ import annotations

import asyncio
import types

import pytest

from services import image_credits, image_generation, worker_budget
from services.database import DatabaseService

CHAT = -1005778012842
USER = 7001
BOT_USERNAME = "permsoc_bot"


class _FakeBot:
    id = 9191771888


async def _db(tmp_path) -> DatabaseService:
    db = DatabaseService(str(tmp_path / "live-fixes.db"))
    await db.initialize()
    return db


def _legacy_stack(tmp_path, monkeypatch, *, generate_ok=True, send_ok=True,
                  cancel_generate=False, cancel_send=False):
    calls = {"generate": 0, "send": 0, "prompts": []}

    async def fake_generate(prompt, *, chat_id=None, correlation_id=None,
                            timeout=None, consume_budget=True, retry=True):
        calls["generate"] += 1
        calls["prompts"].append(prompt)
        if cancel_generate:
            raise asyncio.CancelledError()
        if not generate_ok:
            return image_generation.GenerationResult(
                ok=False, reason="provider_unavailable")
        return image_generation.GenerationResult(
            ok=True, content=b"\x89PNG\r\n\x1a\n" + b"0" * 32,
            filename="x.png")

    async def fake_send(bot, chat_id, photo, reply_to_message_id=None):
        calls["send"] += 1
        if cancel_send:
            raise asyncio.CancelledError()
        if not send_ok:
            raise RuntimeError("send failed")
        return 200 + calls["send"]

    async def no_freq(chat_id, user_id):
        return image_generation.ImageFreqDecision(
            applied=False, allowed=True, limits=None, remaining_seconds=0)

    async def legacy_mode(chat_id):
        # Effective production config for the test chat: budgets master OFF.
        return "legacy", "budgets_off"

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(image_generation, "generate", fake_generate)
    monkeypatch.setattr(image_generation, "image_freq_state", no_freq)
    monkeypatch.setattr(image_generation, "image_reserve_mode", legacy_mode)
    monkeypatch.setattr("services.telegram_send.send_photo_with_id", fake_send)
    return calls


async def _lot_row(db, order_id: str) -> dict:
    return await image_credits.lot_for_order(db, order_id)


async def _reservation_rows(db, status: str | None = None) -> list[dict]:
    sql = f"SELECT * FROM {image_credits.RESERVATIONS_TABLE}"
    params: tuple = ()
    if status is not None:
        sql += " WHERE status = ?"
        params = (status,)
    cur = await db.db.execute(sql, params)
    rows = [dict(row) for row in await cur.fetchall()]
    await cur.close()
    return rows


# ---------------------------------------------------------------------------
# F2 — purchased credits are consumed under legacy budget mode
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_legacy_mode_consumes_purchased_lot_once_per_generation(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    calls = _legacy_stack(tmp_path, monkeypatch)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=2)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "закат над морем", user_id=USER, db=db,
            correlation_id="live-1", source="direct")
        assert production.deliverable is True
        result = await image_generation.deliver_artifact(
            _FakeBot(), production, db=db)
        assert result.ok is True
        assert calls["generate"] == 1 and calls["send"] == 1

        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 1 and lot["reserved"] == 0
        reservations = await _reservation_rows(db, "committed")
        assert len(reservations) == 1
        assert reservations[0]["source"] == image_credits.SOURCE_PAID
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 1

        # A second successful generation consumes the second unit exactly once.
        second = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "второй кадр", user_id=USER, db=db,
            correlation_id="live-2", source="direct")
        assert (await image_generation.deliver_artifact(
            _FakeBot(), second, db=db)).ok is True
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 2 and lot["reserved"] == 0
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 0
        assert calls["generate"] == 2 and calls["send"] == 2
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_exhaustion_never_overspends_or_fabricates_a_debit(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    calls = _legacy_stack(tmp_path, monkeypatch)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=1)
        first = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "первый", user_id=USER, db=db,
            correlation_id="ex-1", source="direct")
        assert (await image_generation.deliver_artifact(
            _FakeBot(), first, db=db)).ok is True

        # Exhausted lot: the legacy path stays legacy (no paid unit exists),
        # does not consume below zero and does not write a phantom paid row.
        second = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "второй", user_id=USER, db=db,
            correlation_id="ex-2", source="direct")
        assert (await image_generation.deliver_artifact(
            _FakeBot(), second, db=db)).ok is True

        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 1 and lot["reserved"] == 0
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 0
        paid_rows = [r for r in await _reservation_rows(db)
                     if r["source"] == image_credits.SOURCE_PAID]
        assert len(paid_rows) == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_failed_generation_refunds_purchased_lot(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    calls = _legacy_stack(tmp_path, monkeypatch, generate_ok=False)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=2)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "сломалось", user_id=USER, db=db,
            correlation_id="fail-1", source="direct")
        assert production.deliverable is False
        assert calls["generate"] == 1 and calls["send"] == 0
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 0 and lot["reserved"] == 0
        released = await _reservation_rows(db, image_credits.STATUS_RELEASED)
        assert len(released) == 1
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 2
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_failed_delivery_refunds_purchased_lot(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    _legacy_stack(tmp_path, monkeypatch, send_ok=False)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=1)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "не дошло", user_id=USER, db=db,
            correlation_id="fail-2", source="direct")
        result = await image_generation.deliver_artifact(
            _FakeBot(), production, db=db)
        assert result.ok is False and result.reason == "send_failed"
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 0 and lot["reserved"] == 0
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_cancelled_generation_refunds_purchased_lot(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    _legacy_stack(tmp_path, monkeypatch, cancel_generate=True)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=1)
        with pytest.raises(asyncio.CancelledError):
            await image_generation.produce_artifact(
                _FakeBot(), CHAT, "отмена", user_id=USER, db=db,
                correlation_id="cancel-1", source="direct")
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 0 and lot["reserved"] == 0
        released = await _reservation_rows(db, image_credits.STATUS_RELEASED)
        assert len(released) == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_cancelled_delivery_refunds_purchased_lot(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    _legacy_stack(tmp_path, monkeypatch, cancel_send=True)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=1)
        production = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "отмена доставки", user_id=USER, db=db,
            correlation_id="cancel-2", source="direct")
        with pytest.raises(asyncio.CancelledError):
            await image_generation.deliver_artifact(
                _FakeBot(), production, db=db)
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 0 and lot["reserved"] == 0
        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=worker_budget.image_day(CHAT))
        assert balance["paid_available"] == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_legacy_reserve_is_idempotent_for_the_same_request(
        tmp_path, monkeypatch):
    db = await _db(tmp_path)
    calls = _legacy_stack(tmp_path, monkeypatch)
    image_generation.set_entitlement_db(db)
    try:
        await image_credits.grant_pack(
            db, order_id="pack-1", chat_id=CHAT, user_id=USER, quantity=2)
        first = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "повтор", user_id=USER, db=db,
            correlation_id="idem-1", source="direct")
        assert (await image_generation.deliver_artifact(
            _FakeBot(), first, db=db)).ok is True
        # Same correlation/reply identity → durable replay, not a second debit.
        replay = await image_generation.produce_artifact(
            _FakeBot(), CHAT, "повтор", user_id=USER, db=db,
            correlation_id="idem-1", source="direct")
        assert replay.deliverable is False
        assert replay.result.reason == "already"
        lot = await _lot_row(db, "pack-1")
        assert lot["consumed"] == 1
        assert calls["generate"] == 1
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


# ---------------------------------------------------------------------------
# F3 — the bot's own @mention is a genuine address for the image command
# ---------------------------------------------------------------------------

def _pre_gate_service(db):
    return types.SimpleNamespace(
        bot_username=BOT_USERNAME, db=db, aliases=None, memory=None)


def _patch_image_path(monkeypatch, tmp_path):
    calls = {"generate": 0, "send": 0, "prompts": []}

    async def fake_generate(prompt, *, chat_id=None, correlation_id=None,
                            timeout=None, consume_budget=True, retry=True):
        calls["generate"] += 1
        calls["prompts"].append(prompt)
        return image_generation.GenerationResult(
            ok=True, content=b"\x89PNG\r\n\x1a\n" + b"1" * 32,
            filename="x.png")

    async def fake_send(bot, chat_id, photo, reply_to_message_id=None):
        calls["send"] += 1
        return 300 + calls["send"]

    async def no_freq(chat_id, user_id):
        return image_generation.ImageFreqDecision(
            applied=False, allowed=True, limits=None, remaining_seconds=0)

    async def legacy_mode(chat_id):
        return "legacy", "budgets_off"

    async def module_on(chat_id=None):
        return True

    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(image_generation, "generate", fake_generate)
    monkeypatch.setattr(image_generation, "image_freq_state", no_freq)
    monkeypatch.setattr(image_generation, "image_reserve_mode", legacy_mode)
    monkeypatch.setattr(image_generation, "resolve_module_enabled", module_on)
    monkeypatch.setattr(image_generation, "image_context_memory_enabled",
                        lambda: False)
    monkeypatch.setattr("services.telegram_send.send_photo_with_id", fake_send)
    return calls


@pytest.mark.asyncio
async def test_bot_mention_request_reaches_image_path(tmp_path, monkeypatch):
    from services.direct_chat_service import DirectChatService

    db = await _db(tmp_path)
    calls = _patch_image_path(monkeypatch, tmp_path)
    image_generation.set_entitlement_db(db)
    try:
        block = await DirectChatService._image_pre_gate_block(
            _pre_gate_service(db), CHAT,
            "@PERMsoc_bot Нарисуй изображение: закат над морем", _FakeBot(),
            types.SimpleNamespace(message_id=251), USER)
        assert block.startswith('<image_result status="ok"')
        assert calls["generate"] == 1 and calls["send"] == 1
        prompt = calls["prompts"][0]
        assert prompt == "закат над морем"
        assert "@" not in prompt and "PERMsoc" not in prompt

        # The same demand in the existing no-mention form still works.
        block = await DirectChatService._image_pre_gate_block(
            _pre_gate_service(db), CHAT, "Бот, нарисуй зимний лес",
            _FakeBot(), types.SimpleNamespace(message_id=258), USER)
        assert block.startswith('<image_result status="ok"')
        assert calls["generate"] == 2 and calls["send"] == 2
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


@pytest.mark.asyncio
async def test_other_mention_and_ordinary_text_stay_text(tmp_path, monkeypatch):
    from services.direct_chat_service import DirectChatService

    db = await _db(tmp_path)
    calls = _patch_image_path(monkeypatch, tmp_path)
    image_generation.set_entitlement_db(db)
    try:
        service = _pre_gate_service(db)
        other = await DirectChatService._image_pre_gate_block(
            service, CHAT, "@other_bot Нарисуй кота", _FakeBot(),
            types.SimpleNamespace(message_id=1), USER)
        assert other == ""
        ordinary = await DirectChatService._image_pre_gate_block(
            service, CHAT, "@PERMsoc_bot расскажи про кота", _FakeBot(),
            types.SimpleNamespace(message_id=2), USER)
        assert ordinary == ""
        no_command = await DirectChatService._image_pre_gate_block(
            service, CHAT, "@PERMsoc_bot сгенерируй отчёт", _FakeBot(),
            types.SimpleNamespace(message_id=3), USER)
        assert no_command == ""
        assert calls["generate"] == 0 and calls["send"] == 0
    finally:
        image_generation.set_entitlement_db(None)
        await db.close()


def test_image_address_text_only_rewrites_own_mention_with_imperative():
    normalize = image_generation.image_address_text
    assert normalize("@PERMsoc_bot Нарисуй кота", BOT_USERNAME) == \
        "бот, Нарисуй кота"
    assert normalize("@permsoc_bot, создай картинку моря", BOT_USERNAME) == \
        "бот, создай картинку моря"
    assert normalize("@PERMsoc_bot расскажи про кота", BOT_USERNAME) == \
        "@PERMsoc_bot расскажи про кота"
    assert normalize("@other_bot Нарисуй кота", BOT_USERNAME) == \
        "@other_bot Нарисуй кота"
    assert normalize("Нарисуй кота", BOT_USERNAME) == "Нарисуй кота"
    assert normalize("@PERMsoc_bot Нарисуй кота", "") == \
        "@PERMsoc_bot Нарисуй кота"


def test_extract_prompt_handles_live_object_colon_form():
    assert image_generation.extract_prompt(
        "бот, Нарисуй изображение: закат над морем") == "закат над морем"
    assert image_generation.extract_prompt(
        "Бот, создай картинку: море") == "море"
    assert image_generation.extract_prompt("Бот, нарисуй мем") == "мем"
    # Object at the end is the prompt itself, even with sentence punctuation.
    assert image_generation.extract_prompt("Бот, нарисуй мем.") == "мем."
    assert image_generation.extract_prompt("Бот, создай арт!") == "арт!"
