"""IMG-ACTION-ROUTER-01 — F-1/F-2 of IMG-SIM-ACCEPT-01.

Review 24be091ab (independent live acceptance of the image-provider
simulator) found two Action Router defects that the simulator could not
mask:

* **F-1** — L1 planned ``image_generation`` / ``generate_image`` for the
  natural request «изобрази…», but ``derive_simple_steps`` treated the
  planned tool as a side effect and emitted no step.  The Writer ran with
  ``tools_count=0`` and answered «генератор не подключён», while the
  configured generator was available.
* **F-2** — an album (one ``media_group_id``, two photos), a reply to a
  photo and an explicit reference all reached ``edit_image`` with only one
  input image; the second photo was never passed as a reference.

These tests pin the product-side contract on the real Action Router
(``ToolRouter.dispatch``) and the unified execution runtime
(``direct_execution.run_simple_tools``) with controlled plans/media-group
rows and a controlled provider boundary.  No live Telegram or paid call is
used.  TEST-LIFECYCLE: CONTRACT owner=epic-living-personality/img-action-router-01
"""
from __future__ import annotations

import asyncio
import json
import types

import pytest

from services import direct_execution as dx
from services import direct_l1 as l1
from services import image_generation as ig
from services import mca_gates
from services import mca_vision
from services import media_readiness
from services import response_extent as rext
from services.tool_router import ToolContext
from tests.test_action_runtime_media import (
    CHAT,
    _CaptureAdapter,
    _MediaDb,
    _asset,
    _fake_send,
)
from tests.test_ar_c3_image_edit_capability import (
    _patch_provider,
    _patch_runtime,
    _router,
    _verified_from_catalog,
)
from tests.test_direct_execution_image_edit_derivation import (
    _RegistryDb,
    _direct_service,
    _photo_message,
)

SECOND = b"\x89PNG\r\n\x1a\nSECOND-PHOTO-401"
FIRST = b"\x89PNG\r\n\x1a\nFIRST-PHOTO-398"
FIRST_B = b"\x89PNG\r\n\x1a\nFIRST-PHOTO-399"


def _plan(*caps, **kwargs):
    return l1.L1Plan(capabilities_needed=tuple(caps), **kwargs)


def _ctx(**kwargs):
    query = kwargs.pop("query", "изобрази маяк")
    base = dict(bot=object(), user_id=7, correlation_id="img-router-1")
    base.update(kwargs)
    return ToolContext(CHAT, query, **base)


def _fake_download_map(monkeypatch, mapping):
    """Telegram download boundary with per-asset distinct bytes."""

    async def _download(_bot, file_id, **_kwargs):
        data = mapping[file_id]
        return mca_vision.DownloadedImage(
            data=data, mime="image/png", declared_mime="image/png",
            width=4, height=4, byte_size=len(data))

    monkeypatch.setattr(mca_vision, "download_telegram_file", _download)


# ── F-1: planned image_generation is an executable action ──────────────────


def test_planned_image_generation_derives_executable_tool_step():
    """RED on 533ec498e: branch produced only a 'side-effect' limitation."""
    steps, limitations = dx.derive_simple_steps(
        _plan("image_generation"), query="изобрази маяк", ctx=_ctx(),
        announced={"generate_image"})
    assert [step["tool"] for step in steps] == ["generate_image"]
    assert steps[0]["arguments"] == {"prompt": "изобрази маяк"}
    assert not [line for line in limitations if "side-effect" in line]


@pytest.mark.asyncio
async def test_planned_image_generation_executes_real_tool_once_and_delivers(
        monkeypatch):
    """RED on 533ec498e: no dispatch -> Writer told the user "not connected".

    GREEN contract: the real ToolRouter runs ``generate_image`` exactly
    once through the existing generator boundary; the turn is recognised
    as media delivery (Writer-suppressing), not a text fallback.
    """
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    calls: list = []

    async def _run(request, **_kwargs):
        calls.append(request)
        return types.SimpleNamespace(
            ok=True, reason="ok", media_artifact=None, tg_message_id=901)

    monkeypatch.setattr(ig, "unified_image_request_enabled", lambda: True)
    monkeypatch.setattr(ig, "image_context_memory_enabled", lambda: False)
    monkeypatch.setattr(ig, "run_image_request", _run)

    plan = _plan("image_generation")
    ctx = _ctx(query="изобрази маяк")
    result = await dx.run_simple_tools(
        plan=plan, router=_router(_MediaDb()), ctx=ctx,
        query="изобрази маяк", chat_id=CHAT, correlation_id="img-gen-1",
        announced={"generate_image"})

    assert result is not None
    assert [src.tool for src in result.evidence_sources] == ["generate_image"]
    assert result.evidence_sources[0].status in ("ok", "empty")
    assert len(calls) == 1
    assert ctx.image_delivered is True
    assert not any("не подключ" in line.lower()
                   for line in result.chain_meta.get("limitations", ()))
    assert rext.media_writer_needed(plan.to_response_plan(), result) is False


def _active_tool_names(*, image_generation: bool) -> set:
    from services import tool_schemas
    return {schema["function"]["name"]
            for schema in tool_schemas.active_tools(
                True, image_generation) if schema.get("function")}


def test_missing_generate_image_is_typed_unsupported():
    """R-2 RED on previous candidate: a bare limitation instead of a typed
    ``unsupported`` entry made ``run_simple_tools`` return None."""
    plan = _plan("image_generation")
    steps, limitations = dx.derive_simple_steps(
        plan, query="изобрази маяк", ctx=_ctx(), announced=set())

    assert steps == []
    entries = [item for item in limitations.unsupported
               if item.get("tool") == "generate_image"]
    assert entries, limitations.unsupported
    assert entries[0]["reason"] == "tool_absent"
    assert entries[0]["capability"] == "image_generation"
    assert "инструмент не активен" in entries[0]["message"]


def test_disabled_generate_image_is_typed_unsupported():
    """When the image module is off, generate_image is absent from the
    announced set; the plan must still surface the factual reason."""
    announced = _active_tool_names(image_generation=False)
    assert "generate_image" not in announced

    plan = _plan("image_generation")
    steps, limitations = dx.derive_simple_steps(
        plan, query="изобрази маяк", ctx=_ctx(), announced=announced)

    assert steps == []
    entries = [item for item in limitations.unsupported
               if item.get("tool") == "generate_image"]
    assert entries, limitations.unsupported
    assert entries[0]["reason"] == "tool_absent"


@pytest.mark.asyncio
async def test_missing_generate_image_reaches_writer_as_typed_unsupported(
        monkeypatch):
    calls: list = []

    async def _run(*_args, **_kwargs):
        calls.append(True)
        raise AssertionError("generate_image must not execute when absent")

    monkeypatch.setattr(ig, "run_image_request", _run)
    plan = _plan("image_generation")
    result = await dx.run_simple_tools(
        plan=plan, router=_router(_MediaDb()), ctx=_ctx(query="изобрази маяк"),
        query="изобрази маяк", chat_id=CHAT, correlation_id="img-gen-missing",
        announced=set())

    assert result is not None
    src = result.evidence_sources[0]
    assert src.tool == "generate_image"
    assert src.status == "unsupported"
    assert src.error_code == "tool_absent"
    assert calls == []
    pack = dx.build_evidence_pack(result, plan)
    assert any("generate_image" in line and "tool_absent" in line
               for line in pack.limitations), pack.limitations


@pytest.mark.asyncio
async def test_disabled_generate_image_reaches_writer_as_module_disabled(
        monkeypatch):
    async def _disabled(_chat_id=None):
        return False

    monkeypatch.setattr(ig, "resolve_module_enabled", _disabled)
    announced = _active_tool_names(image_generation=False)
    plan = _plan("image_generation")
    result = await dx.run_simple_tools(
        plan=plan, router=_router(_MediaDb()), ctx=_ctx(query="изобрази маяк"),
        query="изобрази маяк", chat_id=CHAT, correlation_id="img-gen-off",
        announced=announced)

    assert result is not None
    src = result.evidence_sources[0]
    assert src.tool == "generate_image"
    assert src.status == "unsupported"
    assert src.error_code == "module_disabled"
    assert "модуль изображений выключен" in src.content



# ── F-2: every album frame / reply image is passed to the edit tool ────────


@pytest.mark.asyncio
async def test_reply_to_photo_own_media_passes_replied_album_as_references(
        monkeypatch):
    """RED on 533ec498e: base=401 only, replied album 398/399 dropped.

    Contract: base is the turn's own photo; the replied media message and
    all its album frames are references.  One provider call, both photos in
    the input bytes, no double send/debit.
    """
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download_map(monkeypatch, {
        "fid_a_second": SECOND,
        "fid_a_first": FIRST,
        "fid_a_first_b": FIRST_B,
    })
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    sends = _fake_send(monkeypatch)
    group = "album-398-399"
    db = _MediaDb({
        (CHAT, 401): [_asset("a_second", 401)],
        (CHAT, 398): [_asset("a_first", 398, group=group)],
        (CHAT, 399): [_asset("a_first_b", 399, group=group)],
    })
    ctx = _ctx(query="объедини эти две фотографии", media_target_message_id=401,
               reply_source_message_id=398, reply_to_message_id=403)

    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини эти две фотографии"}, ctx)
    payload = json.loads(out)

    assert payload["status"] == "success", out
    assert payload["references"] == 2
    assert len(adapter.calls) == 1
    sent_bytes = adapter.calls[0]["bytes"]
    assert len(sent_bytes) == 3
    assert SECOND in sent_bytes and FIRST in sent_bytes and FIRST_B in sent_bytes
    assert len(sends) == 1


@pytest.mark.asyncio
async def test_explicit_earlier_reference_in_reply_chain_is_passed(
        monkeypatch):
    """RED on 533ec498e: «используй фото из 398» while replying to 401 sent
    only 401; the photo 398 (parent of the replied message) was dropped.

    Contract: the immediate media parent of the replied message is a real
    reference, resolved from the durable reply chain (not from phrase
    matching).  Both photos reach the provider.
    """
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download_map(monkeypatch, {
        "fid_a_second": SECOND,
        "fid_a_first": FIRST,
        "fid_a_first_b": FIRST_B,
    })
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send(monkeypatch)
    group = "album-398-399"

    class _ChainDb(_MediaDb):
        async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
            if int(tg_message_id) == 401:
                return {"reply_to_id": 398}
            return None

    db = _ChainDb({
        (CHAT, 401): [_asset("a_second", 401)],
        (CHAT, 398): [_asset("a_first", 398, group=group)],
        (CHAT, 399): [_asset("a_first_b", 399, group=group)],
    })
    ctx = _ctx(query="объедини это фото с фотографией из сообщения 398",
               media_target_message_id=401, reply_source_message_id=401,
               reply_to_message_id=403)

    out = await _router(db).dispatch(
        "edit_image", {"prompt": "объедини это фото с фотографией из 398"},
        ctx)
    payload = json.loads(out)

    assert payload["status"] == "success", out
    assert payload["references"] == 2
    sent_bytes = adapter.calls[0]["bytes"]
    assert SECOND in sent_bytes and FIRST in sent_bytes and FIRST_B in sent_bytes


@pytest.mark.asyncio
async def test_single_photo_edit_still_sends_exactly_one_input(monkeypatch):
    """The fix must not turn a single-photo edit into a multi-image one."""
    _patch_runtime(monkeypatch, discovery=_verified_from_catalog())
    _fake_download_map(monkeypatch, {"fid_a_base": SECOND})
    adapter = _patch_provider(monkeypatch, _CaptureAdapter())
    _fake_send(monkeypatch)
    db = _MediaDb({(CHAT, 501): [_asset("a_base", 501)]})
    ctx = _ctx(query="добавь шляпу", media_target_message_id=501,
               reply_source_message_id=501, reply_to_message_id=501)

    out = await _router(db).dispatch(
        "edit_image", {"prompt": "добавь шляпу"}, ctx)
    payload = json.loads(out)

    assert payload["status"] == "success", out
    assert payload["references"] == 0
    assert adapter.calls[0]["bytes"] == [SECOND]


# ── Album registration: wait for the same media group before resolving ─────


@pytest.mark.asyncio
async def test_await_album_registration_waits_for_late_group_frames():
    """RED on 533ec498e: only the caption frame was registered when the
    direct turn resolved the album, so the second photo disappeared.

    The helper waits for the same-turn group members known by the media
    group buffer (or at least a second frame) to become durable.  It is a
    bounded reliability window, not a product quota.
    """
    group = "late-album"
    db = _MediaDb({(CHAT, 398): [_asset("a_first", 398, group=group)]})

    async def _add_late():
        await asyncio.sleep(0.03)
        db.assets[(CHAT, 399)] = [_asset("a_first_b", 399, group=group)]

    task = asyncio.create_task(_add_late())
    rows = await media_readiness.await_album_registration(
        db, chat_id=CHAT, media_group_id=group, wait_seconds=0.3)
    await task

    seen = {int(row["tg_message_id"]) for row in rows}
    assert seen == {398, 399}


@pytest.mark.asyncio
async def test_await_album_registration_returns_immediately_when_complete():
    group = "ready-album"
    db = _MediaDb({
        (CHAT, 398): [_asset("a_first", 398, group=group)],
        (CHAT, 399): [_asset("a_first_b", 399, group=group)],
    })
    rows = await media_readiness.await_album_registration(
        db, chat_id=CHAT, media_group_id=group, wait_seconds=1.0)
    assert {int(row["tg_message_id"]) for row in rows} == {398, 399}


@pytest.mark.asyncio
async def test_direct_turn_waits_for_album_before_media_resolution(
        monkeypatch):
    """The real direct intake seam must resolve the full album, not one photo.

    RED on 533ec498e: the caption frame's turn resolved readiness before the
    second group frame was durable, so L1/Writer saw a single photo.
    """
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)
    group = "direct-album"
    db = _RegistryDb()
    seen: dict = {}

    async def _prepare(*_args, **_kwargs):
        seen["late"] = list(db.assets.get((CHAT, 399), []))
        return None

    monkeypatch.setattr(media_readiness, "prepare_media_evidence", _prepare)

    message = _photo_message(398, caption="объедини эти две фотографии")
    message.media_group_id = group
    message.reply_to_message = None

    async def _add_late():
        await asyncio.sleep(0.03)
        db.assets[(CHAT, 399)] = [_asset("a_first_b", 399, group=group)]

    task = asyncio.create_task(_add_late())
    await _direct_service(db)._prepare_turn_media_evidence(
        CHAT, message, query="объедини эти две фотографии")
    await task

    assert db.assets.get((CHAT, 398)), "caption frame not registered"
    assert db.assets.get((CHAT, 399)), "second album frame not registered"
    assert seen["late"], "readiness ran before the second album frame"


@pytest.mark.asyncio
async def test_non_string_media_group_id_never_triggers_album_wait(
        monkeypatch):
    """R-1 regression: a truthy non-str test double is not a Telegram album.

    The previous candidate stringified ``MagicMock.media_group_id`` and
    waited up to 1 s before lock/LLM, breaking 5 direct-chat and 4
    concurrency tests.  Only the real Bot API ``str`` is an album.
    """
    monkeypatch.setattr(mca_gates, "vision_enabled", lambda: True)
    waited: list = []

    async def _wait(*_args, **_kwargs):
        waited.append(True)

    async def _prepare(*_args, **_kwargs):
        return None

    monkeypatch.setattr(media_readiness, "await_album_registration", _wait)
    monkeypatch.setattr(media_readiness, "prepare_media_evidence", _prepare)

    message = _photo_message(501, caption="что на фото?")
    message.media_group_id = object()          # truthy, but not a str
    message.reply_to_message = None

    await _direct_service(_RegistryDb())._prepare_turn_media_evidence(
        CHAT, message, query="что на фото?")

    assert waited == [], "non-str media_group_id must not be treated as album"
