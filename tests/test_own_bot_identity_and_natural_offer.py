"""OWN-BOT-TARGET-01 / identity-resolution deterministic acceptance.

Covers the owner directives of 2026-12-09:
* own-bot identity is a real refused target, not "unknown participant";
* explicit identities resolve through the full canonical roster/aliases;
* explicit Telegram id is accepted in the identity clarification context;
* a missing term shows real server tariffs (incl. indefinite);
* a fixed-only action gets its fixed price without a term question;
* independent checkouts stay isolated.

These are server/contract tests (real shop services, fake Telegram transport).
"""
from __future__ import annotations

import json

import pytest

from services import shop_moderation_intent as mi
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_panel_store import PanelSession
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
)
from services import shop_votes as votes
from services import participant_directory as pd
from types import SimpleNamespace
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    OTHER,
    TARGET,
    FakeBot,
    _close,
    _reply,
    _stack,
    _tier,
)


class RichParticipantsDb:
    """Minimal canonical-directory fake used by the roster/identity seams."""

    def __init__(self, rows, *, active=None):
        self.rows = [dict(row) for row in rows]
        self.active = [dict(row) for row in (rows if active is None else active)]

    async def get_active_participants(self, chat_id, since_ts, cap):
        return [
            {"user_id": int(row["user_id"]),
             "author_name": row.get("first_name", ""), "cnt": 1}
            for row in self.active
        ][:cap]

    async def list_tg_identity_chat_rows(self, chat_id, limit=None):
        rows = list(self.rows)
        return rows[:limit] if limit is not None else rows

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        return []

    async def find_tg_chat_identities_by_name(self, chat_id, name):
        norm = " ".join(str(name or "").split()).casefold()
        out = []
        for row in self.rows:
            full = " ".join((str(row.get("first_name") or "") + " "
                             + str(row.get("last_name") or "")).split())
            if full.casefold() == norm:
                out.append(dict(row))
        return out

    async def find_tg_identities_by_username(self, username):
        norm = str(username or "").lstrip("@").casefold()
        return [dict(row) for row in self.rows
                if str(row.get("username") or "").casefold() == norm]

    async def find_tg_identities_by_username_history(self, username):
        return []

    async def get_tg_membership(self, chat_id, user_id):
        for row in self.rows:
            if int(row["user_id"]) == int(user_id):
                return {"chat_id": int(chat_id), "user_id": int(user_id),
                        "status": row.get("membership_status", "member"),
                        "is_member": True, "source": "test", "generation": 0,
                        "updated_at": 0}
        return None

    async def get_tg_identity(self, user_id):
        for row in self.rows:
            if int(row["user_id"]) == int(user_id):
                return dict(row)
        return None

    async def upsert_tg_identity(self, *args, **kwargs):
        return None

    async def upsert_tg_membership(self, *args, **kwargs):
        return True


# ── canonical directory: historical name and explicit id ─────────────────
class _DirBot:
    def __init__(self, users):
        self.users = {int(key): value for key, value in users.items()}

    async def get_chat_member(self, chat_id, user_id):
        user = self.users.get(int(user_id))
        if user is None:
            return SimpleNamespace(
                status="left", is_member=False,
                user=SimpleNamespace(id=int(user_id), first_name="",
                                     last_name="", username="", is_bot=False),
                permissions=None)
        return SimpleNamespace(
            status=user.get("status", "member"),
            is_member=user.get("status", "member") != "left",
            user=SimpleNamespace(
                id=int(user_id), first_name=user.get("first_name", ""),
                last_name=user.get("last_name", ""),
                username=user.get("username", ""), is_bot=False),
            permissions=None)


@pytest.mark.asyncio
async def test_directory_resolves_confirmed_historical_name_by_id():
    db = RichParticipantsDb([{
        "user_id": TARGET, "first_name": "Старое", "last_name": "",
        "username": "leha", "membership_status": "member"}])
    directory = pd.ParticipantDirectory(
        db, bot=_DirBot({TARGET: {"first_name": "Новое"}}))
    result = await directory.resolve_display_name("Старое", CHAT)
    assert result.status == pd.RESOLVED
    assert result.match is not None and result.match.user_id == TARGET
    assert result.match.name == "Новое"


@pytest.mark.asyncio
async def test_directory_resolves_explicit_telegram_id_with_chat_check():
    db = RichParticipantsDb([{
        "user_id": TARGET, "first_name": "Лёха", "username": "leha",
        "membership_status": "member"}])
    directory = pd.ParticipantDirectory(
        db, bot=_DirBot({TARGET: {"first_name": "Лёха",
                                  "username": "leha"}}))
    result = await directory.resolve_user_id(str(TARGET), CHAT)
    assert result.status == pd.RESOLVED
    assert result.match is not None and result.match.user_id == TARGET

    not_member = await directory.resolve_user_id("777777", CHAT)
    assert not_member.status == pd.NOT_MEMBER
    assert (await directory.resolve_user_id("not-a-number", CHAT)).status \
        == pd.UNKNOWN_USER


def _ref_payload(capability, **extra):
    payload = {"capability": capability, "needs_clarification": False}
    payload.update(extra)
    return json.dumps(payload)


# ── own bot identity ──────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_own_bot_username_target_is_refused_without_financial_effect(
        tmp_path):
    bot = FakeBot()
    bot.username = "PERMsoc_bot"
    stack = _stack(tmp_path, llm_payload=_ref_payload(
        "kick", target_username="PERMsoc_bot"), bot=bot)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни @PERMsoc_bot", reply=None)
        assert outcome.status == STATUS_UNAVAILABLE, outcome
        assert outcome.reason == "target_own_bot"
        assert "боту" in outcome.text.lower()
        assert "не найден" not in outcome.text.lower()
        assert "не нашёл" not in outcome.text.lower()
        assert outcome.preview == {}
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_own_bot_display_name_target_is_refused(tmp_path):
    bot = FakeBot()
    bot.first_name = "Админбот"
    stack = _stack(tmp_path, llm_payload=_ref_payload(
        "mute", duration_seconds=3600, target_mention="Админбот"), bot=bot)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Админбота на час", reply=None)
        assert outcome.status == STATUS_UNAVAILABLE
        assert outcome.reason == "target_own_bot"
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_changing_human_target_to_bot_is_refused_not_restored(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        assert preview.preview["intent"]["target_user_id"] == TARGET
        bot_reply = mi.ReplyTarget(
            user_id=mi._bot_identity(stack.bot)[1],
            username="permsoc_bot", name="Бот", is_bot=True)
        edit = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", reply=bot_reply)
        assert edit.status == STATUS_UNAVAILABLE, edit
        assert edit.reason == "target_own_bot"
        # No order/invoice; the open draft is finished, not silently restored
        # to the previous human target.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.vote_store.session(preview.session_id).state \
            == votes.SESSION_CANCELLED
    finally:
        _close(stack)


# ── full roster / alias / explicit id ─────────────────────────────────────
@pytest.mark.asyncio
async def test_inactive_participant_resolves_from_full_roster(tmp_path):
    inactive = {"user_id": 6006, "first_name": "Далёкий",
                "last_name": "Участник", "membership_status": "member"}
    db = RichParticipantsDb(
        [{"user_id": TARGET, "first_name": "Лёха",
          "membership_status": "member"}, inactive],
        active=[{"user_id": TARGET, "first_name": "Лёха",
                 "membership_status": "member"}])
    stack = _stack(
        tmp_path, db=db,
        llm_payload=_ref_payload("kick", target_mention="Далёкий Участник"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни Далёкого Участника", reply=None)
        assert outcome.status == STATUS_PREVIEW, outcome
        assert outcome.preview["intent"]["target_user_id"] == 6006
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_confirmed_alias_resolves_even_when_current_name_differs(
        tmp_path):
    db = RichParticipantsDb([{
        "user_id": TARGET, "first_name": "Текущее", "last_name": "Имя",
        "membership_status": "member"}])
    stack = _stack(
        tmp_path, db=db, aliases={str(TARGET): "Лёха"},
        llm_payload=_ref_payload("kick", target_mention="Лёха"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни Лёху", reply=None)
        assert outcome.status == STATUS_PREVIEW, outcome
        assert outcome.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_ambiguous_same_name_asks_which_participant(tmp_path):
    db = RichParticipantsDb([
        {"user_id": 5005, "first_name": "Тёзка", "membership_status": "member"},
        {"user_id": 6006, "first_name": "Тёзка", "membership_status": "member"},
    ])
    stack = _stack(
        tmp_path, db=db,
        llm_payload=_ref_payload("kick", target_mention="Тёзка"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни Тёзку", reply=None)
        assert outcome.status == STATUS_CLARIFICATION, outcome
        assert "несколько участников" in outcome.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_explicit_telegram_id_continues_the_same_order(tmp_path):
    db = RichParticipantsDb([{
        "user_id": TARGET, "first_name": "Лёха", "username": "leha",
        "membership_status": "member"}])
    stack = _stack(
        tmp_path, db=db,
        llm_payload=_ref_payload("mute", duration_seconds=3600,
                                 target_mention="Неизвестный"))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Неизвестного на час", reply=None)
        assert first.status == STATUS_CLARIFICATION, first
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=str(TARGET), session_id=first.session_id)
        assert second.status == STATUS_PREVIEW, second
        assert second.preview["intent"]["target_user_id"] == TARGET
        # Action and term survive the identity clarification.
        assert second.preview["intent"]["capability"] == "mute"
        assert second.preview["intent"]["duration_seconds"] == 3600
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


# ── natural offer: fixed price / tariffs / indefinite ─────────────────────
@pytest.mark.asyncio
async def test_fixed_kick_price_needs_no_duration_question(tmp_path):
    stack = _stack(
        tmp_path, llm_payload=_ref_payload("kick", target_ref="reply"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни Лёху", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, outcome
        assert outcome.preview["duration_seconds"] is None
        assert outcome.preview["price_xtr"] == 75
        assert "75" in outcome.text
        assert "На какой срок" not in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_missing_term_shows_real_tariffs_with_prices(tmp_path):
    stack = _stack(
        tmp_path, moderation_mode="tiers",
        tiers=[_tier(3600, 50), _tier(7200, 90)],
        llm_payload=_ref_payload("mute", target_ref="reply"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION, outcome
        options = outcome.preview.get("duration_options") or []
        by_seconds = {int(item["seconds"]): item for item in options}
        assert set(by_seconds) >= {3600, 7200}
        assert "50" in by_seconds[3600]["price_text"]
        assert "90" in by_seconds[7200]["price_text"]
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_indefinite_tariff_is_offered_and_rendered(tmp_path):
    stack = _stack(
        tmp_path, moderation_mode="tiers",
        tiers=[{"indefinite": True, "price_xtr": 200, "tier_id": "inf",
                "label": "бессрочно"}, _tier(3600, 50)],
        llm_payload=_ref_payload("mute", target_ref="reply"))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху бессрочно", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION, outcome
        options = outcome.preview.get("duration_options") or []
        indefinite = [item for item in options if item.get("indefinite")]
        assert indefinite, options
        assert int(indefinite[0]["seconds"]) == 0
        assert "200" in indefinite[0]["price_text"]

        session = PanelSession(
            token="a" * 16, chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.MODERATION, duration_seconds=None,
            stage="awaiting_edit_duration")
        view = panel.intake_view(session, outcome)
        buttons = [button for row in view.rows for button in row]
        labels = [button.text for button in buttons]
        assert any("бессрочно" in label.lower() and "200" in label
                   for label in labels), labels
        assert any(":0:inf" in (button.data or "") for button in buttons)
    finally:
        _close(stack)


# ── parallel isolation / paid cycle ───────────────────────────────────────
@pytest.mark.asyncio
async def test_paid_moderation_offer_completes_virtual_payment_cycle(tmp_path):
    """A normal payer gets the actual paid offer and the full virtual cycle."""
    from services.stars_payments import encode_invoice_payload

    stack = _stack(
        tmp_path, llm_payload=_ref_payload(
            "mute", duration_seconds=3600, target_ref="reply"))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW, preview
        assert preview.preview["price_xtr"] == 75
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "purchased", confirmed
        assert confirmed.invoice_sent is True
        assert stack.bot.invoices, "no Stars invoice was sent"
        order = stack.orders.store.get(confirmed.order_id)
        assert order is not None
        quote = order.quote
        payload = encode_invoice_payload(
            order_id=order.order_id, nonce=quote.nonce,
            amount_xtr=quote.actual_price_xtr, secret=b"x" * 32)
        pre = await stack.service.handle_pre_checkout(
            query_id="pcq-moderation", payer_user_id=BUYER, currency="XTR",
            total_amount=quote.actual_price_xtr, invoice_payload=payload)
        assert pre.approved is True, pre
        paid = await stack.service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
            total_amount=quote.actual_price_xtr, invoice_payload=payload,
            charge_id="charge-moderation-1")
        assert paid.enqueued is True, paid
        assert stack.service.execution_queue.jobs, "grant/job was not queued"
    finally:
        _close(stack)


# ── wrong-target correction / parallel isolation ──────────────────────────
@pytest.mark.asyncio
async def test_wrong_target_correction_keeps_action_and_term(tmp_path):
    stack = _stack(tmp_path)
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час", reply=_reply())
        assert first.status == STATUS_PREVIEW
        stored_duration = first.preview["intent"]["duration_seconds"]
        corrected = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field="target",
            reply=_reply(user_id=6006, username="other", name="Другой"))
        assert corrected.status == STATUS_PREVIEW, corrected
        assert corrected.preview["intent"]["target_user_id"] == 6006
        assert corrected.preview["intent"]["capability"] == "mute"
        assert corrected.preview["intent"]["duration_seconds"] \
            == stored_duration
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_parallel_checkouts_are_independent(tmp_path):
    stack = _stack(tmp_path)
    try:
        a = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть Лёху на час",
            reply=_reply(user_id=5005, username="a", name="А"))
        b = await stack.intake.describe(
            user_id=OTHER, chat_id=CHAT, product_key="moderation",
            text="замуть Бориса на час",
            reply=_reply(user_id=6006, username="b", name="Б"))
        assert a.status == STATUS_PREVIEW and b.status == STATUS_PREVIEW
        assert a.session_id != b.session_id
        assert a.preview["intent"]["target_user_id"] == 5005
        assert b.preview["intent"]["target_user_id"] == 6006
        # A's durable order is not touched by B's checkout.
        stored_a = stack.vote_store.session(a.session_id)
        stored_b = stack.vote_store.session(b.session_id)
        assert stored_a.intent["params"]["target_user_id"] == 5005
        assert stored_b.intent["params"]["target_user_id"] == 6006
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.orders.store.list_by_user(OTHER) == []
    finally:
        _close(stack)
