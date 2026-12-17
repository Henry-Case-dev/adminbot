"""EPIC-LIVING-PERSONALITY §7.2/§7.6 — семантический разбор модерации.

Никаких таблиц фраз: проверяем строгий JSON-контракт модели, серверную
резолюцию цели по reply, защиту целей и узкое исполнение возможности.
"""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from services import shop_moderation_intent as mi
from services.llm_client import LLMClient

CHAT = -1005778012842
BUYER = 7001
TARGET = 5005


class FakeLLM:
    def __init__(self, payload: str):
        self.payload = payload
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append({"messages": messages, "purpose": purpose,
                           "deadline": deadline, "attempts": max_attempts})
        return self.payload


class FakeBot:
    id = 42

    def __init__(self, *, chat_type="supergroup", bot_rights=None,
                 member_status="member", is_member=True,
                 member_is_bot=False):
        self.chat_type = chat_type
        self.bot_rights = bot_rights or {"can_restrict_members": True,
                                         "can_delete_messages": True}
        self.member_status = member_status
        self.is_member = is_member
        self.member_is_bot = member_is_bot
        self.calls = []
        self.restriction: dict[str, object] = {}

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type=self.chat_type)

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) == self.id:
            return SimpleNamespace(
                status="administrator",
                can_restrict_members=self.bot_rights.get(
                    "can_restrict_members", False),
                can_delete_messages=self.bot_rights.get(
                    "can_delete_messages", False))
        fields = dict(self.restriction.get("permissions") or {})
        return SimpleNamespace(
            status=self.member_status, is_member=self.is_member,
            until_date=int(self.restriction.get("until") or 0),
            user=SimpleNamespace(id=int(user_id), username="target",
                                 first_name="Лёха", last_name="",
                                 is_bot=self.member_is_bot),
            **fields)

    async def restrict_chat_member(self, **kwargs):
        self.calls.append(("restrict", kwargs))
        permissions = kwargs.get("permissions")
        fields = {}
        for name in mi.SEND_PERMISSION_FIELDS:
            value = getattr(permissions, name, None)
            if value is not None:
                fields[name] = bool(value)
        self.restriction = {"until": int(kwargs.get("until_date", 0) or 0),
                            "permissions": fields}
        if self.member_status in ("left", "kicked", "banned"):
            return
        self.member_status = "restricted"

    async def ban_chat_member(self, **kwargs):
        self.calls.append(("ban", kwargs))
        if self.member_status in ("left",):
            # Telegram may accept banChatMember for an absent user, but no
            # durable per-member state is observable until the return.
            return
        self.member_status = "kicked"
        self.is_member = False

    async def unban_chat_member(self, **kwargs):
        self.calls.append(("unban", kwargs))
        if self.member_status in ("kicked", "banned"):
            self.member_status = "left"
        self.is_member = self.member_status not in ("left", "kicked", "banned")

    async def delete_message(self, **kwargs):
        self.calls.append(("delete", kwargs))


# ── строгий разбор модели ─────────────────────────────────────────────────
def test_parse_llm_intent_accepts_fenced_json():
    parsed = mi.parse_llm_intent(
        "```json\n{\"capability\": \"mute\", \"duration_seconds\": 86400, "
        "\"target_mention\": \"Лёху\"}\n```")
    assert parsed.capability == mi.CAP_MUTE
    assert parsed.duration_seconds == 86400
    assert parsed.target_mention == "Лёху"


def test_parse_llm_intent_rejects_invented_capability():
    with pytest.raises(mi.IntentError) as exc:
        mi.parse_llm_intent('{"capability": "promote_admin"}')
    assert exc.value.reason_code == "unsupported_capability"


def test_parse_llm_intent_rejects_garbage():
    with pytest.raises(mi.IntentError):
        mi.parse_llm_intent("не JSON")
    with pytest.raises(mi.IntentError):
        mi.parse_llm_intent('{"needs_clarification": true}')


def test_parse_llm_intent_asks_only_for_missing_parameters():
    parsed = mi.parse_llm_intent(
        '{"capability": "mute", "needs_clarification": true, '
        '"question": "На какой срок?"}')
    assert parsed.needs_clarification is True
    assert parsed.duration_seconds is None
    assert parsed.question == "На какой срок?"


@pytest.mark.asyncio
async def test_parse_intent_uses_interactive_deadline_and_transport_retries():
    """Interactive parse is bounded by the named setting, not by attempts."""
    llm = FakeLLM('{"capability": "kick"}')
    parsed = await mi.parse_intent(llm, "исключи Лёху")
    assert parsed.capability == mi.CAP_KICK
    call = llm.calls[0]
    assert call["purpose"] == "shop_moderation_intent"
    assert call["deadline"] == pytest.approx(
        mi.settings.SHOP_MODERATION_INTENT_DEADLINE_SECONDS)
    assert call["attempts"] is None      # retries/backoff stay transport-owned


@pytest.mark.asyncio
async def test_parse_edit_intent_uses_interactive_deadline_and_transport_retries():
    llm = FakeLLM('{"capability": "mute", "duration_seconds": 3600}')
    parsed = await mi.parse_edit_intent(llm, "на час", field="duration")
    assert parsed.capability == mi.CAP_MUTE
    assert parsed.duration_seconds == 3600
    call = llm.calls[0]
    assert call["deadline"] == pytest.approx(
        mi.settings.SHOP_MODERATION_INTENT_DEADLINE_SECONDS)
    assert call["attempts"] is None


@pytest.mark.asyncio
async def test_interactive_deadline_is_configurable(monkeypatch):
    """The bound is a documented setting, not a magic constant."""
    monkeypatch.setattr(mi, "settings", type(mi.settings)(
        SHOP_MODERATION_INTENT_DEADLINE_SECONDS=3.5))
    llm = FakeLLM('{"capability": "kick"}')
    await mi.parse_intent(llm, "исключи Лёху")
    assert llm.calls[0]["deadline"] == pytest.approx(3.5)


@pytest.mark.asyncio
async def test_stalled_transport_is_bounded_by_interactive_deadline(monkeypatch):
    """A stalled provider ends as `llm_unavailable`, not the 360 s total budget.

    Real ``LLMClient``/``_post`` path with the default 2 retries and 180 s
    per-request timeout; only the interactive deadline is scaled down.
    """
    attempts = {"n": 0}

    async def handler(request):
        attempts["n"] += 1
        await asyncio.sleep(5.0)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "{}"}}]},
            request=request)

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient

    def factory(**kwargs):
        return original(transport=transport, **kwargs)

    monkeypatch.setattr("services.llm_client.httpx.AsyncClient", factory)
    monkeypatch.setattr(mi, "settings", type(mi.settings)(
        SHOP_MODERATION_INTENT_DEADLINE_SECONDS=0.15))
    client = LLMClient("https://api.test/v1", "test-key", "chat-model",
                       "embed-model")
    client.backoff_base = 0

    started = time.monotonic()
    with pytest.raises(mi.IntentError) as exc:
        await mi.parse_intent(client, "заткни Лёху на час")
    elapsed = time.monotonic() - started

    assert exc.value.reason_code == "llm_unavailable"
    assert elapsed < 2.0, f"waited {elapsed:.2f}s (total budget is 360s)"
    # The deadline interrupts the first stalled request; there is no point
    # starting the configured retries after the interactive budget is gone.
    assert attempts["n"] == 1


# ── цель только из reply ──────────────────────────────────────────────────
def _reply(user_id=TARGET, message_id=77, username="target", name="Лёха"):
    return mi.ReplyTarget(user_id=user_id, username=username, name=name,
                          message_id=message_id)


def test_build_intent_uses_model_ref_over_inflected_mention():
    # The model resolved the reply candidate; an inflected mention is
    # semantic evidence, not an exact surface-name key.
    parsed = mi.ParsedIntent(capability=mi.CAP_MUTE, duration_seconds=86400,
                             target_ref="reply", target_mention="Лёху")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="заткнуть Лёху на день")
    assert reason == "" and missing == ()
    assert intent.target_user_id == TARGET
    assert intent.duration_seconds == 86400
    assert intent.revision.startswith("sha256:")
    params = intent.as_params()
    assert params["target_user_id"] == TARGET
    assert params["chat_id"] if "chat_id" in params else True


def test_build_intent_without_any_target_asks_and_never_guesses():
    parsed = mi.ParsedIntent(capability=mi.CAP_MUTE, duration_seconds=86400,
                             target_mention="Лёху")
    intent, reason, _ = mi.build_intent(
        parsed, reply=None, buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="заткнуть Лёху на день")
    assert intent is None
    assert reason == "target_unresolved_reply"

    parsed = mi.ParsedIntent(capability=mi.CAP_MUTE, duration_seconds=86400)
    intent, reason, missing = mi.build_intent(
        parsed, reply=None, buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="заткнуть кого-то на день")
    assert intent is None
    assert "target" in missing


def test_build_intent_explicit_name_is_not_replaced_by_reply():
    parsed = mi.ParsedIntent(capability=mi.CAP_MUTE, duration_seconds=86400,
                             target_mention="Алину")
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(name="Лёха", username="target"),
        buyer_user_id=BUYER, fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="заткнуть Алину")
    assert intent is None
    assert reason == "target_unresolved_reply"


def test_build_intent_never_targets_self_or_bot():
    parsed = mi.ParsedIntent(capability=mi.CAP_KICK)
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(user_id=BUYER), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="кикни меня")
    assert intent is None and reason == "target_self"
    # A reply to a bot's own question is not a target; ask whom instead of
    # silently moderating the bot.
    intent, reason, missing = mi.build_intent(
        parsed, reply=mi.ReplyTarget(user_id=42, message_id=1, is_bot=True),
        buyer_user_id=BUYER, fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="кикни бота")
    assert intent is None and "target" in missing
    # An explicit bot target is a meaningful server prohibition.
    explicit = mi.ParsedIntent(capability=mi.CAP_KICK,
                               target_username="permsoc_bot")
    bot = type("Bot", (), {"id": 42, "username": "PERMsoc_bot"})()
    intent, reason, _ = mi.build_intent(
        explicit, reply=None, buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="кикни @PERMsoc_bot", bot=bot)
    assert intent is None and reason == "target_own_bot"


def test_delete_message_uses_reply_message_id():
    parsed = mi.ParsedIntent(capability=mi.CAP_DELETE_MESSAGE)
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(message_id=321), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="удали это")
    assert reason == ""
    assert intent.target_message_id == 321
    assert intent.target_user_id is None


def test_kick_ignores_model_indefinite_and_builds_a_one_shot():
    # Live 2.58.322: the model filled the generic `indefinite` field for a
    # kick; the capability has no term, so it must not become a requirement.
    parsed = mi.ParsedIntent(
        capability=mi.CAP_KICK, indefinite=True, target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="кикни Лёху")
    assert reason == "" and missing == ()
    assert intent is not None
    assert intent.capability == mi.CAP_KICK
    assert intent.indefinite is False
    assert intent.duration_seconds is None


def test_finite_mute_ignores_effect_duration_without_schedule():
    # Live 2.58.322: a plain finite mute arrived with
    # effect_duration_seconds=21600 and no schedule; that is not a periodic
    # request and must not ask "how often to repeat".
    parsed = mi.ParsedIntent(
        capability=mi.CAP_MUTE, duration_seconds=21600,
        effect_duration_seconds=21600, target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="замуть Лёху на 6 часов")
    assert reason == "" and missing == ()
    assert intent is not None
    assert intent.duration_seconds == 21600
    assert intent.schedule is None
    assert intent.effect_duration_seconds is None


def test_periodic_mute_with_real_schedule_still_requires_and_keeps_effect():
    parsed = mi.ParsedIntent(
        capability=mi.CAP_MUTE, duration_seconds=86400,
        schedule={"kind": "interval", "every": 3600}, target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="каждый час мут")
    assert intent is None and reason == "effect_duration_required"

    parsed = mi.ParsedIntent(
        capability=mi.CAP_MUTE, duration_seconds=86400,
        schedule={"kind": "interval", "every": 3600},
        effect_duration_seconds=1800, target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="каждый час мут на полчаса")
    assert reason == "" and missing == ()
    assert intent.schedule == {"kind": "interval", "every": 3600}
    assert intent.effect_duration_seconds == 1800


def test_one_shot_capabilities_ignore_indefinite_and_effect_artifacts():
    for capability in (mi.CAP_KICK, mi.CAP_DELETE_MESSAGE,
                       mi.CAP_UNMUTE, mi.CAP_UNBAN):
        parsed = mi.ParsedIntent(
            capability=capability, indefinite=True,
            effect_duration_seconds=3600,
            target_ref="reply")
        reply = _reply(message_id=321)
        intent, reason, missing = mi.build_intent(
            parsed, reply=reply, buyer_user_id=BUYER, fallback_seconds=None,
            max_seconds=7 * 86400, proposal_text="действие")
        assert reason == "" and missing == (), (capability, reason, missing)
        assert intent is not None and intent.indefinite is False
        assert intent.duration_seconds is None
        assert intent.schedule is None
        assert intent.effect_duration_seconds is None


def test_term_required_capability_treats_indefinite_artifact_as_finite():
    # A model artifact on a rule capability must not dead-end: with an explicit
    # duration it becomes a finite rule; without one it asks only for the term.
    parsed = mi.ParsedIntent(
        capability=mi.CAP_DELETE_NEW, duration_seconds=3600, indefinite=True,
        target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(message_id=321), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="удалять новые сообщения час")
    assert reason == "" and missing == ()
    assert intent is not None and intent.indefinite is False
    assert intent.duration_seconds == 3600

    parsed = mi.ParsedIntent(
        capability=mi.CAP_DELETE_NEW, indefinite=True, target_ref="reply")
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(message_id=321), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="удалять новые сообщения")
    assert reason == "" and missing == ()
    assert intent is not None and intent.indefinite is True
    assert intent.duration_seconds is None


def test_explicit_indefinite_on_standing_delete_rule_is_supported():
    parsed = mi.ParsedIntent(
        capability=mi.CAP_DELETE_NEW, target_ref="reply")
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="удалять новое навсегда",
        indefinite=True)
    assert reason == ""
    assert intent is not None
    assert intent.capability == mi.CAP_DELETE_NEW
    assert intent.indefinite is True
    assert intent.duration_seconds is None


def test_duration_bounds_follow_telegram_semantics():
    parsed = mi.ParsedIntent(capability=mi.CAP_MUTE, duration_seconds=5)
    _, reason, _ = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="мут 5 секунд")
    assert reason == "duration_too_short"
    parsed = mi.ParsedIntent(capability=mi.CAP_BAN,
                             duration_seconds=400 * 86400)
    _, reason, _ = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=7 * 86400, proposal_text="бан на 400 дней")
    assert reason == "duration_too_long"


def test_sanitize_target_label_strips_mentions():
    assert mi.sanitize_target_label("@legit_handle") == "legit_handle"
    assert mi.sanitize_target_label("@a @b") == "a b"
    assert mi.sanitize_target_label("Light Night") == "Light Night"


def test_question_states_action_target_and_term():
    intent = mi.IntentDraft(
        capability=mi.CAP_MUTE, target_user_id=TARGET,
        target_username="target", duration_seconds=86400)
    question = mi.build_question(intent)
    assert "target" in question
    assert "@target" not in question
    assert "1 день" in question
    assert len(question) <= 300
    # Compact terms: one rule, no repeated question/quorum/timer noise.
    terms = mi.build_terms_text(
        intent, quorum=3, poll_seconds=600, price_text="Бесплатно",
        cleanup_guaranteed=True, initiator="Иван")
    assert terms.startswith("Инициатор: Иван\n\n")
    assert "Бесплатно" in terms
    assert "«За» больше «Против»" in terms
    assert "кворум" not in terms.lower()
    assert "опрос" not in terms.lower()
    paid = mi.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="75 ★",
        cleanup_guaranteed=True, free=False)
    assert "Оплачено: 75 ★" in paid
    assert "При отклонении — возврат" in paid


def test_media_question_states_action_target_and_term():
    restrict = mi.IntentDraft(
        capability=mi.CAP_MEDIA_RESTRICT, target_user_id=TARGET,
        target_username="target", duration_seconds=86400)
    question = mi.build_question(restrict)
    assert "Запретить target отправлять медиа" in question
    assert "1 день" in question
    assert "@target" not in question
    indefinite = mi.IntentDraft(
        capability=mi.CAP_MEDIA_RESTRICT, target_user_id=TARGET,
        target_username="target", indefinite=True)
    assert mi.build_question(indefinite) == (
        "Запретить target отправлять медиа бессрочно?")
    allow = mi.IntentDraft(
        capability=mi.CAP_MEDIA_ALLOW, target_user_id=TARGET,
        target_username="target")
    assert mi.build_question(allow) == "Снять запрет медиа с target?"


def test_typed_username_status_is_reported_without_reasking():
    parsed = mi.ParsedIntent(
        capability=mi.CAP_MUTE, target_username="old_name",
        target_resolution="username_changed")
    target, reason = mi.resolve_target(
        parsed, reply=None, buyer_user_id=BUYER, roster=None)
    assert target.user_id is None
    assert reason == "target_identity_changed"


# ── live validation ───────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_verify_target_checks_rights_membership_and_protection():
    ok = await mi.verify_target(
        FakeBot(), chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER)
    assert ok.ok and ok.username == "target"

    no_rights = await mi.verify_target(
        FakeBot(bot_rights={"can_restrict_members": False}),
        chat_id=CHAT, user_id=TARGET, needs_restrict=True,
        needs_delete=False, buyer_user_id=BUYER)
    assert not no_rights.ok and no_rights.reason == "bot_cannot_restrict"

    admin = await mi.verify_target(
        FakeBot(member_status="administrator"), chat_id=CHAT,
        user_id=TARGET, needs_restrict=True, needs_delete=False,
        buyer_user_id=BUYER)
    assert not admin.ok and admin.reason == "target_protected"

    gone = await mi.verify_target(
        FakeBot(member_status="left"), chat_id=CHAT, user_id=TARGET,
        needs_restrict=True, needs_delete=False, buyer_user_id=BUYER)
    assert not gone.ok and gone.reason == "target_not_member"

    group = await mi.verify_target(
        FakeBot(chat_type="group"), chat_id=CHAT, user_id=TARGET,
        needs_restrict=True, needs_delete=False, buyer_user_id=BUYER)
    assert not group.ok and group.reason == "chat_not_supergroup"

    # A name-resolved bot member is protected even without administrator
    # status (roster candidates do not carry an is_bot flag).
    bot_member = await mi.verify_target(
        FakeBot(member_is_bot=True), chat_id=CHAT, user_id=TARGET,
        needs_restrict=True, needs_delete=False, buyer_user_id=BUYER)
    assert not bot_member.ok and bot_member.reason == "target_protected"


# ── execution ─────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_execute_mute_uses_exact_until_date_and_independent_rights():
    bot = FakeBot()
    outcome = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": mi.CAP_MUTE, "target_user_id": TARGET},
        until_ts=1_800_000_000)
    assert outcome.ok
    kind, kwargs = bot.calls[0]
    assert kind == "restrict"
    assert kwargs["until_date"] == 1_800_000_000
    assert kwargs["use_independent_chat_permissions"] is True
    assert kwargs["permissions"].can_send_messages is False
    # Мут не расширяется до бана.
    assert all(call[0] != "ban" for call in bot.calls)


@pytest.mark.asyncio
async def test_execute_kick_is_one_shot_removal_without_revoke():
    bot = FakeBot()
    outcome = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": mi.CAP_KICK, "target_user_id": TARGET},
        until_ts=None)
    assert outcome.ok
    assert [call[0] for call in bot.calls] == ["ban", "unban"]
    assert bot.calls[0][1]["revoke_messages"] is False
    assert bot.calls[1][1]["only_if_banned"] is True


@pytest.mark.asyncio
async def test_execute_delete_one_message_and_report_failure():
    bot = FakeBot()
    outcome = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": mi.CAP_DELETE_MESSAGE, "message_id": 321},
        until_ts=None)
    assert outcome.ok and bot.calls[0] == ("delete", {"chat_id": CHAT,
                                                     "message_id": 321})

    class Broken(FakeBot):
        async def delete_message(self, **kwargs):
            raise RuntimeError("message to delete not found")

    failed = await mi.execute_capability(
        Broken(), chat_id=CHAT,
        intent={"capability": mi.CAP_DELETE_MESSAGE, "message_id": 321},
        until_ts=None)
    assert not failed.ok and failed.reason == "telegram_failed"


def test_validate_frozen_intent_rejects_widened_scope():
    with pytest.raises(mi.IntentError):
        mi.validate_frozen_intent({"capability": "promote_admin"})
    with pytest.raises(mi.IntentError):
        mi.validate_frozen_intent({"capability": mi.CAP_MUTE})
    ok = mi.validate_frozen_intent({
        "capability": mi.CAP_MUTE, "target_user_id": TARGET,
        "duration_seconds": 3600})
    assert ok.target_user_id == TARGET


# ── cadence boundary (no arbitrary upper bound) ───────────────────────────
def _delete_new(cadence):
    return mi.ParsedIntent(capability=mi.CAP_DELETE_NEW,
                           duration_seconds=3600, cadence=cadence)


def test_cadence_accepts_every_positive_step():
    for cadence in (1, 2, 999, 1000, 1001, 5000, 1_000_000):
        intent, reason, _ = mi.build_intent(
            _delete_new(cadence), reply=_reply(), buyer_user_id=BUYER,
            fallback_seconds=None, max_seconds=7 * 86400,
            proposal_text=f"удаляй каждое {cadence}-е сообщение")
        assert reason == "", (cadence, reason)
        assert intent.cadence == cadence
        frozen = mi.validate_frozen_intent(intent.as_params())
        assert frozen.cadence == cadence


def test_cadence_accepts_storage_limit_and_rejects_overflow():
    # SQLite stores INTEGER as signed 64-bit; a larger step would raise
    # OverflowError in shop_moderation_rules *after* payment.
    limit = mi.MAX_CADENCE
    assert limit == 2 ** 63 - 1
    intent, reason, _ = mi.build_intent(
        _delete_new(limit), reply=_reply(), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="удаляй каждое N-е сообщение")
    assert reason == "" and intent.cadence == limit
    assert mi.validate_frozen_intent(intent.as_params()).cadence == limit
    # The preview stays a normal Telegram message at the accepted maximum.
    assert len(mi.build_question(intent)) < 300

    for cadence in (limit + 1, 2 ** 63, 10 ** 30):
        intent, reason, _ = mi.build_intent(
            _delete_new(cadence), reply=_reply(), buyer_user_id=BUYER,
            fallback_seconds=None, max_seconds=7 * 86400,
            proposal_text="удаляй каждое N-е сообщение")
        assert intent is None and reason == "cadence_too_large", cadence
        with pytest.raises(mi.IntentError) as exc:
            mi.validate_frozen_intent({
                "capability": mi.CAP_DELETE_NEW, "target_user_id": TARGET,
                "duration_seconds": 3600, "cadence": cadence})
        assert exc.value.reason_code == "cadence_too_large"


def test_cadence_rejects_non_positive_step():
    for cadence in (0, -1):
        intent, reason, _ = mi.build_intent(
            _delete_new(cadence), reply=_reply(), buyer_user_id=BUYER,
            fallback_seconds=None, max_seconds=7 * 86400,
            proposal_text="удаляй сообщения")
        assert intent is None and reason == "cadence_invalid"
    with pytest.raises(mi.IntentError):
        mi.validate_frozen_intent({
            "capability": mi.CAP_DELETE_NEW, "target_user_id": TARGET,
            "duration_seconds": 3600, "cadence": 0})

def test_media_filter_is_typed_only_for_standing_delete():
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_DELETE_NEW, "duration_seconds": 3600,
        "cadence": 1, "match_media": "photo",
        "target_ref": "reply", "needs_clarification": False}))
    assert parsed.match_media == "photo"
    with pytest.raises(mi.IntentError):
        mi.parse_llm_intent(json.dumps({
            "capability": mi.CAP_DELETE_NEW, "duration_seconds": 3600,
            "match_media": "photos-with-cats"}))
    # A media filter cannot silently attach to a one-shot mute.
    with pytest.raises(mi.IntentError):
        mi.validate_frozen_intent({
            "capability": mi.CAP_MUTE, "target_user_id": TARGET,
            "duration_seconds": 3600, "match_media": "photo"})
    frozen = mi.validate_frozen_intent({
        "capability": mi.CAP_DELETE_NEW, "target_user_id": TARGET,
        "duration_seconds": 3600, "cadence": 1, "match_media": "photo"})
    assert frozen.match_media == "photo"
    assert frozen.as_params()["match_media"] == "photo"
    assert "фото" in mi.build_question(frozen)

def test_periodic_moderation_keeps_term_effect_and_schedule_separate():
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_MUTE,
        "duration_seconds": 2 * 86400,
        "schedule": {"kind": "interval", "every": 86400},
        "effect_duration_seconds": 8 * 3600,
        "target_ref": "reply", "needs_clarification": False}))
    assert parsed.schedule == {"kind": "interval", "every": 86400}
    assert parsed.effect_duration_seconds == 8 * 3600
    intent, reason, missing = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="каждый вечер мут на ночь")
    assert reason == "" and not missing
    assert intent is not None
    assert intent.duration_seconds == 2 * 86400        # obligation term
    assert intent.effect_duration_seconds == 8 * 3600  # one occurrence
    assert intent.schedule == {"kind": "interval", "every": 86400}
    frozen = mi.validate_frozen_intent(intent.as_params())
    assert frozen.schedule == intent.schedule
    assert frozen.effect_duration_seconds == intent.effect_duration_seconds
    assert "каждые 1 ч (сут.)" not in mi.build_question(frozen)
    assert "Мутить" in mi.build_question(frozen)


def test_periodic_schedule_requires_effect_and_finite_term():
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_MUTE, "duration_seconds": 86400,
        "schedule": {"kind": "interval", "every": 3600},
        "target_ref": "reply", "needs_clarification": False}))
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=7 * 86400,
        proposal_text="каждый час мут")
    assert intent is None and reason == "effect_duration_required"
    with pytest.raises(mi.IntentError):
        mi.validate_frozen_intent({
            "capability": mi.CAP_MUTE, "target_user_id": TARGET,
            "duration_seconds": 86400,
            "schedule": {"kind": "interval", "every": 3600}})

@pytest.mark.asyncio
async def test_calendar_schedule_resolves_server_zone_not_model_utc():
    resolved = await mi.resolve_schedule(
        CHAT, {"kind": "calendar", "freq": "daily", "at": "19:00"})
    assert resolved is not None
    assert resolved["kind"] == "calendar"
    assert resolved["freq"] == "daily" and resolved["at"] == "19:00"
    assert resolved["tz"] and resolved["anchor_date"]
    # Already-resolved schedules are idempotent and never drift.
    again = await mi.resolve_schedule(CHAT, resolved)
    assert again == resolved

def test_45s_is_rejected_before_purchase_while_60s_is_sellable():
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_MUTE, "duration_seconds": 45,
        "target_ref": "reply", "needs_clarification": False}))
    intent, reason, _ = mi.build_intent(
        parsed, reply=_reply(), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=86400,
        proposal_text="мут на 45 секунд")
    assert intent is None and reason == "duration_too_short"
    with pytest.raises(mi.IntentError) as exc:
        mi.validate_frozen_intent({
            "capability": mi.CAP_MUTE, "target_user_id": TARGET,
            "duration_seconds": 45})
    assert exc.value.reason_code == "duration_too_short"
    parsed60 = mi.parse_llm_intent(json.dumps({
        "capability": mi.CAP_MUTE, "duration_seconds": 60,
        "target_ref": "reply", "needs_clarification": False}))
    intent60, reason60, _ = mi.build_intent(
        parsed60, reply=_reply(), buyer_user_id=BUYER,
        fallback_seconds=None, max_seconds=86400,
        proposal_text="мут на минуту")
    assert reason60 == "" and intent60 is not None
    assert mi.validate_frozen_intent(intent60.as_params()).duration_seconds == 60


@pytest.mark.asyncio
async def test_executor_rejects_45s_and_applies_60s():
    bot = FakeBot()
    short = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": mi.CAP_MUTE, "target_user_id": TARGET},
        until_ts=int(time.time()) + 45)
    assert short.ok is False and short.reason == "term_too_short"
    assert bot.calls == []
    ok = await mi.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": mi.CAP_MUTE, "target_user_id": TARGET},
        until_ts=int(time.time()) + 60)
    assert ok.ok is True
    assert [call[0] for call in bot.calls] == ["restrict"]

def test_real_telegram_exceptions_map_to_permanent_or_transient():
    from aiogram.exceptions import (
        TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError,
        TelegramRetryAfter, TelegramUnauthorizedError,
    )

    def kind(exc):
        return mi.classify_telegram_failure(exc, mi.CAP_MUTE)

    assert kind(TelegramForbiddenError(
        method=None, message="Forbidden: bot is not an administrator")
    ) == "bot_cannot_restrict"
    assert kind(TelegramBadRequest(
        method=None, message="Bad Request: USER_NOT_PARTICIPANT")
    ) == "target_not_member"
    assert kind(TelegramBadRequest(
        method=None, message="Bad Request: CHAT_ADMIN_REQUIRED")
    ) == "bot_cannot_restrict"
    assert kind(TelegramBadRequest(
        method=None, message="Bad Request: chat not found")
    ) == "chat_unavailable"
    assert kind(TelegramBadRequest(
        method=None, message="Bad Request: MESSAGE_ID_INVALID")
    ) == "message_already_deleted"
    assert kind(TelegramUnauthorizedError(
        method=None, message="Unauthorized")) == "bot_unavailable"
    assert kind(TelegramNetworkError(
        method=None, message="timeout")) == "telegram_failed"
    assert kind(TelegramRetryAfter(
        method=None, message="Too Many Requests", retry_after=2)
    ) == "telegram_failed"
