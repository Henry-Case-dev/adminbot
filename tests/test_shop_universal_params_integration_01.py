"""SHOP-UNIVERSAL-PARAMS-INTEGRATION-01 — cross-slice seam checks.

The approved params slice and the approved media/events slice share the
directive event watcher in ``services/managed_directives.py``.  These checks
exercise both together on the integrated product code: a condition-bound
temporary parameter directive and a regular media-event directive receive the
same real ``notify_event`` calls, keep independent matching, and restore the
parameter only when the condition is actually met.
"""
from __future__ import annotations

import json

import pytest

from services import action_grants as grants
from services import managed_directives as md
from services import param_overrides as po
from tests.test_shop_universal_params_01 import (  # approved slice helpers
    BUYER,
    CHAT,
    SLAVIK_UID,
    _db,
    _event,
    _latest_live_directive,
    _router,
    _set_params,
    _task_ctx,
    params_env as _approved_params_env,
)


@pytest.fixture
def params_env(_approved_params_env):
    return _approved_params_env


def _media_event(*, user_id=SLAVIK_UID, message_id=71, text="",
                 kind="photo", chat_id=CHAT):
    return {
        "event_key": "msg:%s:%s:%s" % (chat_id, message_id, kind),
        "kind": kind,
        "kinds": ["message", kind],
        "chat_id": chat_id,
        "user_id": user_id,
        "message_id": message_id,
        "has_media": True,
        "media_kind": kind,
        "reply_to_bot": False,
        "text": text,
        "source": "message",
        "media": {
            "kind": kind,
            "file_id": "seam-file-%s" % message_id,
            "file_unique_id": "seam-uniq-%s" % message_id,
            "mime": "image/png",
            "filename": "seam.png",
            "message_id": message_id,
        },
    }


async def _issue(db, now):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=BUYER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-seam-params-media",
        ttl_seconds=86400, now=now)
    assert result.issued and result.grant is not None
    return result.grant


@pytest.mark.asyncio
async def test_condition_parameter_and_media_event_directive_coexist(
        params_env):
    from services import summary_scheduler
    root = params_env.pg.root(CHAT)
    root["overrides"].pop("flags.summary_enabled", None)
    params_env.pg.update_profile(CHAT, root)
    db = await _db(params_env, "seam_condition_media.db")
    router = _router(db=db)
    now = params_env.clock["now"]

    # Temporary parameter bound to a media completion condition.  The
    # condition watcher and the regular media-event trigger both read the
    # same event stream.
    created = await _set_params(router, {
        "key": "flags.summary_enabled", "value": False, "scope": "chat",
        "ends_when": {
            "user_id": SLAVIK_UID, "has_media": True, "media_kind": "photo",
        },
    }, _task_ctx())
    assert created["status"] == "success", created
    assert created["temporary"] is True
    condition_directive = await _latest_live_directive(db)
    assert condition_directive.trigger["condition"]["has_media"] is True
    assert condition_directive.trigger["condition"]["media_kind"] == "photo"
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")
    assert po.holder_by_id(
        params_env.pg.root(CHAT), condition_directive.directive_id) is not None

    grant = await _issue(db, now)
    media_created = await md.create_directive(
        db, owner_user_id=BUYER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "медиа-событие"}],
        trigger={
            "kind": "event", "event": "photo",
            "has_media": True, "media_kind": "photo",
            "source": "message",
        },
        grant_id=grant.grant_id, grant_generation=grant.generation,
        limits={"max_runs": 10}, expires_at=now + 7200,
        source_text="поручение", now=now)
    assert media_created.ok and media_created.directive is not None
    media_directive = media_created.directive

    # A photo from another participant fires the regular directive but not
    # the author-bound condition.
    other_photo = _media_event(user_id=BUYER, message_id=70)
    first = await md.notify_event(db, other_photo, now=now + 1)
    assert media_directive.directive_id in first.scheduled
    assert condition_directive.directive_id not in first.completed
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (False, "chat")

    # A text-only message from the condition author satisfies neither.
    text_event = _event(user_id=SLAVIK_UID, message_id=72, text="без фото")
    second = await md.notify_event(db, text_event, now=now + 2)
    assert media_directive.directive_id not in second.scheduled
    assert condition_directive.directive_id not in second.completed

    # A photo from the condition author satisfies both: the condition
    # completes/restores the parameter and the regular trigger schedules its
    # own occurrence independently.
    matching = _media_event(user_id=SLAVIK_UID, message_id=73)
    third = await md.notify_event(db, matching, now=now + 3)
    assert condition_directive.directive_id in third.completed
    assert media_directive.directive_id in third.scheduled
    condition_final = await md.get_directive(
        db, condition_directive.directive_id)
    assert condition_final.state == md.STATE_COMPLETED
    assert condition_final.reason == "condition_met"
    assert po.holder_by_id(
        params_env.pg.root(CHAT), condition_directive.directive_id) is None
    assert await summary_scheduler.summary_effective_enabled(CHAT) \
        == (True, "global")
    media_final = await md.get_directive(db, media_directive.directive_id)
    assert media_final.state == md.STATE_ACTIVE
    assert media_final.event_counter == 2

    # Replaying the event cannot re-complete the condition or re-schedule the
    # regular occurrence.
    replay = await md.notify_event(db, matching, now=now + 4)
    assert condition_directive.directive_id not in replay.completed
    assert media_directive.directive_id not in replay.scheduled
    await db.close()


@pytest.mark.asyncio
async def test_condition_trigger_validation_keeps_media_filter_fields(
        params_env):
    """The combined event validator accepts the condition's media fields."""
    clean, reason = md._validate_trigger({
        "kind": "at", "at": 1_700_000_100,
        "condition": {
            "event": "message", "user_id": SLAVIK_UID,
            "has_media": True, "media_kind": "photo",
        },
    })
    assert reason == ""
    assert clean is not None
    condition = clean["condition"]
    assert condition["user_id"] == SLAVIK_UID
    assert condition["has_media"] is True
    assert condition["media_kind"] == "photo"
    assert json.loads(json.dumps(clean))["condition"]["media_kind"] == "photo"
