"""MODERATION-MEDIA-RELEASE-01 — P3 whole-media allow must reach the checkout.

Independent P2/P3 executor evidence ``virtual-semantic-executor-2.58.346``:
the required phrase «Бот, снова разреши @u6003 отправлять медиа» was read by
the real L1 planner as ``action=unmute`` + ``match_media="media"``, while the
specialized parser correctly named ``media_allow`` with no filter.  Intake
carries the L1 filter into ``media_allow``, which has no per-kind field, and
``build_intent`` refused every non-empty filter with
``condition_not_applicable``: the checkout dead-ended in ``collecting`` with
no ``sp:ic`` callback, price, order, invoice, vote or effect.

Authoritative semantics: ``media_allow`` restores exactly the media
permissions the shop's restriction removed.  A generic whole-media marker
(``media``/«медиа»/``all media``) names that same whole set, so it is already
honoured and has no field to store.  A narrower filter (only photos, or
photo+video) cannot be honoured by a whole-media restore without granting
media permissions the user did not ask for, so it stays refused instead of
silently widening.  A subset ``media_restrict`` filter keeps its named kinds
as the granular scope; the formal standing-delete filter is unchanged.

The handler-level cases use the real panel handler, the real durable intake and
the real rendered ``sp:ic`` callback; only the model output and the Telegram
transport boundary are simulated.  The addressee is supplied by the replied
message (the recorded L1 plan carried ``target_ref="reply"``); identity
resolution itself is covered by its own contract tests.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services.direct_l1 import parse_l1_plan
from tests.support.virtual_semantic_scenario import (
    SemanticCase,
    build_intake,
    run_semantic_case,
    seed_identity_directory,
)
from tests.support.virtual_telegram_log import load_run, start_run
from tests.support.virtual_telegram_sim import (
    DEFAULT_BUYER,
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack,
)
from tests.test_shop_natural_purchase import _effects
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeMessage,
    make_intake,
    make_stack,
)

CHAT_ID = CHAT

#: The exact L1 plan recorded for the required P3 phrase by the independent
#: executor on deployed 2.58.346 (``llm_raw.json`` line 51).
P3_L1_RAW = {
    "action": "reply",
    "delivery": "reply",
    "target_message_id": None,
    "target_user_id": 6003,
    "request_kind": "admin_action",
    "service_id": None,
    "service_params": {
        "description": "снять запрет на отправку медиа",
        "duration_seconds": None,
        "action": "unmute",
        "target_username": None,
        "target_label": "Сергей",
        "target_ref": "reply",
        "relation": "new",
        "indefinite": False,
        "schedule": None,
        "match_media": "media",
        "effect_duration_seconds": None,
    },
}

#: The specialized intake parse recorded for the same turn (already correct).
P3_INTAKE_PAYLOAD = json.dumps({
    "capability": "media_allow",
    "duration_seconds": None,
    "indefinite": False,
    "cadence": None,
    "match_media": None,
    "effect_duration_seconds": None,
    "schedule": None,
    "target_ref": None,
    "target_username": None,
    "target_mention": None,
    "reason": None,
    "needs_clarification": True,
    "question": "С кого снять запрет на медиа?",
})


def _values() -> dict:
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "1 день"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
            {"duration_seconds": 604800, "price_xtr": 100, "label": "7 дней"},
        ],
        # One-shot reverse action: its own payable price, independent of the
        # duration grid (the deployed scope priced it at 75 XTR).
        "shop.moderation.actions.media_allow.price_xtr": 75,
    }


def _setup(*, payload: str):
    stack = make_stack(effects=_effects(), values=_values(),
                       usernames={6003: "u6003"})
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    make_intake(stack, payload=payload)
    return stack


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _target_message(*, user_id: int = 6003, username: str = "u6003",
                    label: str = "Сергей", message_id: int = 301) -> FakeMessage:
    reply = FakeMessage("сообщение цели", user_id=user_id,
                        message_id=message_id, chat_id=CHAT_ID)
    reply.from_user.first_name = label
    reply.from_user.username = username
    return reply


def _plan(raw: dict):
    plan = parse_l1_plan(json.dumps(raw))
    assert plan is not None
    return plan


@pytest.mark.asyncio
async def test_required_p3_plan_reaches_the_live_state_check():
    """P3: the frozen L1 ``match_media="media"`` no longer dead-ends intent.

    The lightweight panel harness has no durable shop media restriction for
    the target, so the real intake stops at its independent live precondition
    («участник не ограничен»).  Before the fix the same plan stopped earlier
    with the model's ``condition_not_applicable`` question and no intent; that
    earlier stop is what this regression guards against.  The full
    preview/poll/effect journey is proven against the virtual Telegram stand
    below, where the preceding media restriction is a real applied effect.
    """
    stack = _setup(payload=P3_INTAKE_PAYLOAD)
    plan = _plan(P3_L1_RAW)
    message = FakeMessage(
        "Бот, снова разреши @u6003 отправлять медиа",
        bot=stack.bot, message_id=1009,
        reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    text = str(stack.bot.sent[-1]["text"]) if stack.bot.sent else ""
    assert "не ограничен" in text, text
    assert "С кого снять запрет" not in text
    assert "condition_not_applicable" not in text
    # Nothing was charged or executed by this turn.
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_narrow_media_filter_does_not_widen_media_allow():
    """Negative: a whole-media grant is not silently produced from "photo"."""
    stack = _setup(payload=P3_INTAKE_PAYLOAD)
    narrow = json.loads(json.dumps(P3_L1_RAW))
    narrow["service_params"]["match_media"] = "photo"
    plan = _plan(narrow)
    message = FakeMessage(
        "разреши @u6003 присылать только фото", bot=stack.bot,
        message_id=1013, reply_to_message=_target_message())

    assert await panel_handler.execute_service_request(plan, message) is True

    session = panel_handler._sessions.get(CHAT_ID, BUYER)
    assert session is not None
    stored = stack.intake_store.session(session.intake_session_id)
    assert stored.state == "collecting"
    assert "condition_not_applicable" in stored.missing
    assert not stored.preview
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


# ── virtual Telegram stand: full P3 journey with a shop origin ─────────────
POLL_SECONDS = 600
TARGET_MEDIA = 12
STAND_BOT_ID = 30000


def _stand_people():
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(11, "member", first_name="U11", username="u11"),
        VirtualParticipant(TARGET_MEDIA, "member", first_name="U12",
                           username="u12"),
        VirtualParticipant(13, "member", first_name="U13", username="u13"),
        VirtualParticipant(STAND_BOT_ID, "bot", first_name="Бот",
                           username="adminbot"),
    ]


def _stand_payload(capability, *, duration=None, mention):
    body = {"capability": capability, "target_mention": mention,
            "needs_clarification": False}
    if duration is not None:
        body["duration_seconds"] = int(duration)
    return json.dumps(body, ensure_ascii=False)


class _FrozenIntentLLM:
    """Model transport boundary only: returns pre-frozen typed decisions."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if not self.payloads:
            raise AssertionError("frozen LLM has no payload left")
        return self.payloads.pop(0)


def _stand_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda *a, **k: policy)


@pytest.mark.asyncio
async def test_p3_established_whole_media_filter_completes_the_stand_journey(
        tmp_path, monkeypatch):
    """P3 journey: L1 handoff filter -> preview -> poll -> applied media allow.

    The stand runs the real intake, pricing, order, native vote lifecycle,
    moderation effect and ledger against an independent virtual Telegram chat.
    A real applied ``media_restrict`` supplies the shop origin the reverse
    action requires; the ``media_allow`` turn then receives the same
    structured ``match_media="media"`` handoff the panel passes from the L1
    plan.  Only the model transport is frozen.
    """
    _stand_policy(monkeypatch)
    people = _stand_people()
    run = start_run(
        scenario="moderation-media-allow-l1-filter", seed=23,
        config={"chat_size": len(people), "mode": "deterministic",
                "poll_seconds": POLL_SECONDS,
                "participants": [p.__dict__ for p in people]},
        expected=("media_allow with an established whole-media filter reaches "
                  "preview, vote, applied effect and ledger"),
        root=tmp_path / "evidence")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(
            tmp_path, price=0, member_count=len(people),
            participants=people, seed=23, strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        await seed_identity_directory(stack, people)
        llm = _FrozenIntentLLM([
            _stand_payload("media_restrict", duration=604800, mention="U12"),
            _stand_payload("media_allow", mention="U12"),
        ])
        intake = build_intake(stack, llm)
        shop_votes_handler.setup_shop_votes(intake=intake,
                                            lifecycle=stack.lifecycle)

        restrict = await run_semantic_case(stack, intake, run, SemanticCase(
            case_id="media_restrict_origin",
            text="запрети U12 отправлять медиа на неделю",
            actor=DEFAULT_BUYER, capability="media_restrict",
            duration_seconds=604800, target_user_id=TARGET_MEDIA,
            final_status="restricted",
            permissions={"can_send_messages": True,
                         "can_send_photos": False,
                         "can_send_videos": False},
            yes_voters=(DEFAULT_BUYER, 11, 13)))
        assert restrict.ok, restrict.record

        allow = await run_semantic_case(
            stack, intake, run, SemanticCase(
                case_id="media_allow_l1_filter",
                text="Бот, снова разреши U12 отправлять медиа",
                actor=DEFAULT_BUYER, capability="media_allow",
                target_user_id=TARGET_MEDIA, final_status="member",
                permissions={"can_send_messages": True,
                             "can_send_photos": True,
                             "can_send_videos": True},
                yes_voters=(DEFAULT_BUYER, 11, 13)),
            established={"match_media": "media"})
        assert allow.ok, allow.record
        # The filter is a whole-media marker, so the preview is a media_allow
        # card, not an inapplicable-condition clarification.
        assert allow.record["describe"]["status"] == "preview", \
            allow.record["describe"]
        assert "condition_not_applicable" not in allow.record["describe"][
            "missing"]
        assert allow.record["preview"]["capability"] == "media_allow"

        verdict = ("PASS" if all(check["ok"] for check in run.checks)
                   else "FAIL")
    finally:
        run.finish(verdict, virtual_state=(
            stack.session.export_state() if stack else None))
        if stack is not None:
            await stack.close()

    loaded = load_run(run.run_id, root=tmp_path / "evidence")
    assert loaded.summary["verdict"] == "PASS"



def _target():
    return mi.ReplyTarget(user_id=6003, name="Сергей", username="u6003")


def _build(capability: str, *, match_media: str = "",
           duration: int | None = None):
    return mi.build_intent(
        mi.ParsedIntent(capability=capability, duration_seconds=duration,
                        match_media=match_media),
        reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="test", target=_target())


#: Formal structured-plan spellings of the complete media set.  Both the
#: English marker the real L1 plan emitted and the Russian noun the
#: specialized prompt uses are the same whole-media scope.
WHOLE_MEDIA_MARKERS = (
    "media", "all", "all_media", "all media", "all-media", "media_all",
    "медиа", "все", "всё", "все медиа", "все-медиа",
)


@pytest.mark.parametrize("raw", WHOLE_MEDIA_MARKERS)
def test_intent_builder_absorbs_whole_media_marker_on_media_allow(raw):
    intent, reason, missing = _build("media_allow", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_allow"
    assert intent.match_media == ""
    assert missing == ()


@pytest.mark.parametrize("raw", ["photo", "video", "photo,video",
                                 "photo_video", "video_note",
                                 "photo,text", "text", "poll",
                                 "media,photo", "photos-with-cats",
                                 "photo,video,document,animation,audio,voice,"
                                 "video_note,sticker,text"])
def test_intent_builder_refuses_narrow_or_unknown_allow_filter(raw):
    """A partial/unknown filter is not widened into an allow-all grant."""
    intent, reason, missing = _build("media_allow", match_media=raw)
    assert intent is None
    assert reason == "condition_not_applicable"
    assert missing == ()


def test_intent_builder_accepts_a_filter_naming_the_whole_blocked_set():
    """A filter that names exactly every blocked kind is the whole set."""
    raw = "photo,video,document,animation,audio,voice,video_note,sticker"
    intent, reason, _missing = _build("media_allow", match_media=raw)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_allow"
    assert intent.match_media == ""



def test_media_allow_without_filter_is_unchanged():
    intent, reason, _missing = _build("media_allow", match_media="")
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_allow"
    assert intent.match_media == ""


@pytest.mark.parametrize("raw", ["photo_video", "photo,video"])
def test_media_restrict_preserves_the_p2_subset_filter(raw):
    """P2 regression: the named subset stays the actual restriction scope."""
    intent, reason, _missing = _build("media_restrict", match_media=raw,
                                      duration=172800)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == "photo,video"
    assert intent.duration_seconds == 172800


@pytest.mark.parametrize("raw", ["media", "медиа"])
def test_media_restrict_absorbs_generic_whole_media_marker(raw):
    """The same whole-media marker cannot dead-end the restrict action."""
    intent, reason, _missing = _build("media_restrict", match_media=raw,
                                      duration=172800)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == ""


def test_generic_whole_media_mute_resolves_to_media_restrict():
    """A finite mute narrowed to whole media is a media restriction."""
    intent, reason, _missing = _build("mute", match_media="media",
                                      duration=172800)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "media_restrict"
    assert intent.match_media == ""


def test_media_allow_does_not_expand_a_standing_delete_filter():
    """The standing-delete contract keeps its formal single-kind filter."""
    intent, reason, _missing = _build("delete_new_messages",
                                      match_media="photo", duration=3600)
    assert reason == ""
    assert intent is not None
    assert intent.capability == "delete_new_messages"
    assert intent.match_media == "photo"
